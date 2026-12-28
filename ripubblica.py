"""
Ripubblica solo i Reel falliti di una corsa gia' fatta, senza rimandare mail, Telegram, carosello
o post di Facebook gia' usciti.

Workflow di EM, POCUS e NIV (file identico nei tre repository), opzione `ripubblica_reel`
(con `ripubblica_cosa` e, facoltativo, `run_id`):
  1. scarica l'artifact digest-N della corsa (quella indicata, oppure l'ultima corsa vera riuscita
     di questa settimana: si riconosce dall'archivio, che ha "dry_run": false);
  2. rimette nella cartella del repo archivio/, immagini/ e podcast/ di quella corsa;
  3. rigenera le schede e i Reel con il codice attuale (codifica compresa) e pubblica solo le voci
     di RIPUBBLICA_COSA: ig_schede, fb_schede, x, yt_schede, ig_podcast, fb_podcast, yt_podcast, yt_completo, li_podcast (carosello: 'carosello'). La voce 'email' (POCUS e NIV)
     rimanda la sola mail ai destinatari, se e' fallita: va usata solo in quel caso.
     La voce 'podcast_email' rifa' la voce del podcast dal copione GIA' SCRITTO della corsa
     (podcast/esito.json: niente Claude) e, se riesce, rimanda la mail con il podcast a tutti i
     destinatari; se la voce viene scartata di nuovo non parte nessuna mail. Se la corsa non e'
     arrivata a scrivere il copione (dipendenze non installate) lo scrive Claude: serve run_id.

Gli articoli, il podcast e le didascalie sono quelli della corsa originale: nessuna chiamata a
Claude o a Gemini. Con DRY_RUN=1 prepara i file senza pubblicare.

Uso: python ripubblica.py   (servono GH_TOKEN e GITHUB_REPOSITORY, come nel workflow)
"""
import glob
import inspect
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from datetime import date

import config as cfg

try:                                       # EM, POCUS o NIV: in ogni repository c'e' un solo modulo
    import newsletter_rss as nr
except ImportError:
    try:
        import newsletter_pocus as nr
    except ImportError:
        import newsletter_NIV as nr

log = logging.getLogger("ripubblica")

VOCI = ("carosello", "ig_schede", "fb_schede", "x", "yt_schede", "ig_podcast", "fb_podcast", "yt_podcast", "yt_completo", "li_podcast", "email", "podcast_email")
# Voci predefinite: quelle che di solito falliscono. In config.py (RIPUBBLICA_PREDEFINITE) si adattano
# al repository (POCUS non ha il podcast). fb_podcast non e' predefinito: ripubblicarlo crea doppioni.
PREDEFINITE = getattr(cfg, "RIPUBBLICA_PREDEFINITE", "ig_schede,ig_podcast")
CARTELLE = ("archivio", "immagini", "podcast")


def voci_da_ripubblicare(testo):
    """L'insieme delle voci valide in `testo` (separate da virgole o spazi). Solleva se ne manca una."""
    voci = {v.strip().lower() for v in (testo or PREDEFINITE).replace(",", " ").split() if v.strip()}
    sconosciute = voci - set(VOCI)
    if sconosciute or not voci:
        raise ValueError(f"voci non valide: {', '.join(sorted(sconosciute)) or '(nessuna)'} "
                         f"(ammesse: {', '.join(VOCI)})")
    return voci


def nome_workflow():
    """File del workflow in corso (dal GITHUB_WORKFLOW_REF), per cercarne le corse passate."""
    ref = os.environ.get("GITHUB_WORKFLOW_REF", "")
    nome = os.path.basename(ref.split("@")[0]) if "@" in ref else ""
    return nome if nome.endswith((".yml", ".yaml")) else "newsletter.yml"


def _gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def archivio_della_corsa(cartella):
    """(percorso, dati) dell'archivio JSON nella cartella di un artifact, o (None, None)."""
    for p in sorted(glob.glob(os.path.join(cartella, "**", "archivio", "digest-s*.json"), recursive=True)):
        try:
            with open(p, encoding="utf-8") as f:
                return p, json.load(f)
        except (OSError, ValueError):
            continue
    return None, None


def corsa_valida(dati, settimana=None):
    """True se l'archivio e' di una corsa vera (non di prova) e, se indicata, della settimana giusta."""
    if not dati or dati.get("dry_run", True) or not dati.get("pubblicati"):
        return False
    return settimana is None or int(dati.get("settimana", -1)) == int(settimana)


def email_fallita(radice):
    """True se nel log della corsa l'ultima riga '=== Email: ...' dice FALLITO; False se dice OK;
    None se il log o la riga non ci sono."""
    esito = None
    for percorso in glob.glob(os.path.join(radice, "*.log")):
        try:
            with open(percorso, encoding="utf-8", errors="replace") as f:
                for riga in f:
                    if "=== Email: FALLITO ===" in riga:
                        esito = True
                    elif "=== Email: OK ===" in riga:
                        esito = False
        except OSError:
            continue
    return esito


def podcast_da_rifare(radice):
    """True se la corsa ha un copione salvato (podcast/esito.json) ma il podcast non e' riuscito;
    False se il podcast e' riuscito; None se l'esito o il copione non ci sono."""
    try:
        with open(os.path.join(radice, "podcast", "esito.json"), encoding="utf-8") as f:
            esito = json.load(f)
    except (OSError, ValueError):
        return None
    if esito.get("ok"):
        return False
    return True if esito.get("copione") else None


def scarica(run_id=None, repo=None, base=None, solo_email=False, solo_podcast=False):
    """Scarica l'artifact della corsa da ripubblicare. Restituisce la radice dell'artifact (la
    cartella che contiene archivio/). Con run_id usa quella corsa; senza, cerca fra le ultime
    corse riuscite quella vera di questa settimana. Con `solo_email` cerca la corsa con la mail
    FALLITA (che di solito e' una corsa rossa) e salta quelle in cui la mail e' partita: cosi' non si
    rimanda a chi l'ha gia' ricevuta. Con `solo_podcast` fa lo stesso cercando la corsa con il
    copione salvato e il podcast non riuscito."""
    repo = repo or os.environ["GITHUB_REPOSITORY"]
    base = base or tempfile.mkdtemp(prefix="ripubblica-")
    if run_id:
        candidati, settimana = [str(run_id)], None
    else:
        argomenti = ["run", "list", "-R", repo, "--workflow", nome_workflow(), "-L", "20",
                     "--json", "databaseId,conclusion"]
        if not (solo_email or solo_podcast):
            argomenti += ["--status", "success"]
        corse = json.loads(_gh(*argomenti))
        attuale = os.environ.get("GITHUB_RUN_ID", "")
        candidati = [str(c["databaseId"]) for c in corse if str(c["databaseId"]) != attuale
                     and (not (solo_email or solo_podcast)
                          or c.get("conclusion") in ("success", "failure"))]
        settimana = date.today().isocalendar()[1]
    for rid in candidati:
        dest = os.path.join(base, rid)
        try:
            _gh("run", "download", rid, "-R", repo, "-D", dest)
        except subprocess.CalledProcessError as e:
            log.info(f"  corsa {rid}: artifact non scaricabile ({(e.stderr or '').strip()[:120]})")
            continue
        percorso, dati = archivio_della_corsa(dest)
        radice = os.path.dirname(os.path.dirname(percorso)) if percorso else dest
        if solo_email and corsa_valida(dati, settimana):
            fallita = email_fallita(radice)
            if run_id and fallita is False:
                log.warning(f"Corsa {rid}: nel log la mail risulta GIA' PARTITA; la rimando perche' hai "
                            "indicato tu il numero del run")
            elif not run_id and not fallita:
                log.info(f"  corsa {rid}: la mail "
                         + ("e' gia' partita" if fallita is False else "non risulta fallita") + ", la salto")
                shutil.rmtree(dest, ignore_errors=True)
                continue
        if solo_podcast and corsa_valida(dati, settimana):
            da_rifare = podcast_da_rifare(radice)
            if run_id and da_rifare is not True:
                log.warning(f"Corsa {rid}: " + ("il podcast risulta GIA' RIUSCITO" if da_rifare is False
                                                 else "nessun copione salvato") + "; procedo perche' hai "
                            "indicato tu il numero del run")
            elif not run_id and not da_rifare:
                log.info(f"  corsa {rid}: " + ("il podcast e' gia' riuscito" if da_rifare is False
                                                else "nessun copione salvato (per rifarlo indica run_id)") + ", la salto")
                shutil.rmtree(dest, ignore_errors=True)
                continue
        if corsa_valida(dati, settimana):
            log.info(f"Corsa da ripubblicare: {rid} (settimana {dati['settimana']}/{dati['anno']}, "
                     f"{len(dati['pubblicati'])} articoli)")
            return os.path.dirname(os.path.dirname(percorso))
        log.info(f"  corsa {rid}: " + ("prova o altra settimana, la salto" if dati else "senza archivio"))
        shutil.rmtree(dest, ignore_errors=True)
    raise RuntimeError("nessuna corsa vera di questa settimana " +
                       ("con la mail fallita " if solo_email else
                        "con il podcast da rifare " if solo_podcast else "") + "da ripubblicare"
                       + (f" (run {run_id})" if run_id else ""))


def rimetti_file(radice, dest="."):
    """Copia archivio/, immagini/ e podcast/ della corsa nella cartella del repo. I file del podcast
    diventano 'recenti' (la copertina vale solo se ha meno di 6 ore)."""
    for c in CARTELLE:
        src = os.path.join(radice, c)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dest, c), dirs_exist_ok=True)
    adesso = time.time()
    for p in glob.glob(os.path.join(dest, "podcast", "*")):
        os.utime(p, (adesso, adesso))


def file_copione(articoli, percorso):
    """Scrive in `percorso` il copione salvato dalla corsa (podcast/esito.json) nel formato che
    'podcast.py genera --copione' accetta: array JSON {pmid, testo}, piu' la frase d'apertura.
    Solleva ValueError se il copione manca o non corrisponde agli articoli."""
    try:
        with open(cfg.PODCAST_ESITO, encoding="utf-8") as f:
            esito = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"esito del podcast non leggibile ({e})") from None
    testi, apertura = esito.get("copione") or [], esito.get("apertura")
    try:                                     # gli articoli nell'ordine con cui il podcast li ha letti
        with open(cfg.PODCAST_ARCHIVIO, encoding="utf-8") as f:
            ordine = json.load(f).get("pubblicati") or articoli
    except (OSError, ValueError):
        ordine = articoli
    if not testi or len(testi) != len(ordine):
        raise ValueError(f"copione salvato non utilizzabile ({len(testi)} testi per {len(ordine)} articoli)")
    voci = [{"pmid": str(a["pmid"]), "testo": t} for a, t in zip(ordine, testi)]
    if apertura:
        voci.insert(0, {"pmid": "apertura", "testo": apertura})
    with open(percorso, "w", encoding="utf-8") as f:
        json.dump(voci, f, ensure_ascii=False)
    return len(testi)


def copione_mancante():
    """True se la corsa non ha lasciato nessun copione: il podcast non era nemmeno partito."""
    try:
        with open(cfg.PODCAST_ESITO, encoding="utf-8") as f:
            return not json.load(f).get("copione")
    except (OSError, ValueError):
        return True


def podcast_e_mail(articoli, wl):
    """Voce 'podcast_email': rifa' la voce dal copione salvato (nessuna chiamata a Claude) e, solo se
    il podcast riesce, rimanda la mail con il podcast. Se il copione non e' mai stato scritto e c'e'
    la chiave di Claude, lo scrive ora. 0 se tutto e' andato, 1 altrimenti."""
    genera = getattr(nr, "genera_podcast", None)
    rinvia = getattr(nr, "rinvia_email", None)
    if rinvia is None or genera is None or "copione_file" not in inspect.signature(genera).parameters:
        log.error("Podcast: la voce 'podcast_email' non e' disponibile in questo repository")
        return 1
    try:
        if copione_mancante() and getattr(cfg, "ANTHROPIC_API_KEY", ""):
            log.info("Podcast: nella corsa non c'e' un copione salvato, lo scrive Claude")
            podcast = genera(articoli, wl)
        else:
            with tempfile.TemporaryDirectory(prefix="copione-") as d:
                percorso = os.path.join(d, "copione.json")
                n = file_copione(articoli, percorso)
                log.info(f"Podcast: rifaccio la voce dal copione salvato ({n} articoli), senza chiamare Claude")
                podcast = genera(articoli, wl, copione_file=percorso)
    except Exception as e:
        log.error(f"Podcast: non rigenerato ({e})")
        return 1
    if not podcast:
        log.error("Podcast: non rigenerato (vedi le righe sopra): la mail NON e' stata rimandata")
        return 1
    try:
        return 0 if rinvia(articoli, wl) else 1
    except Exception as e:
        log.error(f"Email: non rimandata ({e})")
        return 1


def main():
    # il log (schermo e newsletter.log) e' gia' impostato da newsletter_rss
    voci = voci_da_ripubblicare(os.environ.get("RIPUBBLICA_COSA", ""))
    log.info(f"=== Ripubblicazione: {', '.join(sorted(voci))}"
             f"{' (prova a vuoto)' if cfg.DRY_RUN else ''} ===")
    radice = scarica(os.environ.get("RUN_ID", "").strip() or None, solo_email=(voci == {"email"}),
                     solo_podcast=("podcast_email" in voci))
    rimetti_file(radice)
    _, dati = archivio_della_corsa(".")
    articoli = dati["pubblicati"]
    wl = dati.get("wl") or {"settimana": dati["settimana"], "anno": dati["anno"]}
    esito = 0
    if "podcast_email" in voci:
        esito = podcast_e_mail(articoli, wl)
        voci = voci - {"email"}              # la mail col podcast e' gia' partita (o no): una sola volta
    if "email" in voci:
        rinvia = getattr(nr, "rinvia_email", None)
        if rinvia is None:
            log.error("Email: la voce 'email' non e' disponibile in questo repository")
            esito = 1
        else:
            try:
                if not rinvia(articoli, wl):
                    esito = 1
            except Exception as e:
                log.error(f"Email: non rimandata ({e})")
                esito = 1
    voci = voci - {"email", "podcast_email"}
    if voci:
        cfg.SOLO_REEL = voci
        parametri = inspect.signature(nr.pubblica_instagram).parameters
        if "immagini" in parametri:                # EM e POCUS: le schede della mail; NIV non le ha
            immagini = sorted(glob.glob(os.path.join(cfg.IMG_DIR,
                                                     f"digest-s{str(wl['settimana']).zfill(2)}-*.png")))
            nr.pubblica_instagram(articoli, immagini, wl, dry_run=cfg.DRY_RUN)
        else:
            nr.pubblica_instagram(articoli, wl, dry_run=cfg.DRY_RUN)
    log.info("=== Ripubblicazione finita ===")
    return esito


if __name__ == "__main__":
    raise SystemExit(main())
