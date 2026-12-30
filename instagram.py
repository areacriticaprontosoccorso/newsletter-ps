"""Pubblicazione su Instagram: un carosello per ogni uscita (modulo condiviso EM/POCUS/NIV).

Il carosello e' fatto di diapositive 4:5 (1080x1350, JPEG: l'API di Instagram non accetta
PNG): copertina del podcast (EM) o schermata della pagina di iscrizione (POCUS e NIV), schede degli articoli, locandine dei corsi.
Le schede hanno altezze diverse e le locandine sono verticali (1:1,41): ognuna viene
messa per intero, senza ritagli, su un fondo 4:5 (bande ai lati).

L'API vuole indirizzi pubblici per le immagini. Le diapositive si caricano quindi come foto
NON pubblicate sulla Pagina Facebook collegata (stesso token delle altre pubblicazioni) e si
usa l'indirizzo che Facebook restituisce. Nulla compare sulla Pagina.

Oltre al carosello escono due Reel (video 9:16, senza musica salvo un file facoltativo):
  - il Reel delle schede: le stesse diapositive del carosello, una dopo l'altra, ognuna per il
    tempo di leggerla (le schede in un riquadro 4:5 nella zona sicura, fuori dai pulsanti);
  - il Reel del podcast: su Instagram il podcast INTERO (fino a 15 minuti, limite dell'API), su
    Facebook e negli Short di YouTube un estratto di 60-90 s (Facebook non accetta Reel oltre 90 s).
Le schede di Instagram sono essenziali (titolo + «perche' conta»), diverse da quelle della
mail e di Facebook.

Principi:
  - non solleva mai eccezioni e non blocca mai l'invio della newsletter;
  - senza IG_USER_ID (o senza token della Pagina) non fa nulla e lo dice nel log;
  - in prova a vuoto (dry run) non chiama nessuna API: salva le diapositive e la didascalia.
"""
import base64
import html
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import auguri_gif

log = logging.getLogger(__name__)

LARGHEZZA, ALTEZZA = 1080, 1350        # 4:5, il formato verticale massimo del feed
MAX_DIAPOSITIVE = 10                   # limite di Instagram per un carosello
MAX_DIDASCALIA = 2200                  # caratteri
MAX_HASHTAG = 30
SFONDO_SCHEDE = "#ffffff"
SFONDO_LOCANDINE = "#ffffff"
ATTESA_MAX_S = 90                      # attesa massima che Instagram elabori un contenitore
PAUSA_S = 3
ATTESA_REEL_S = 300                    # un video si elabora piu' lentamente di una foto
ATTESA_RECUPERO_S = 60                 # dopo un caricamento in errore: «In Progress» non prova che il video sia arrivato

REEL_L, REEL_A = 1080, 1920            # 9:16
REEL_Y = 240                           # sopra il riquadro 4:5: la zona che l'app copre col profilo
REEL_COPERTINA_S = 4.0                 # durata delle diapositive nel Reel, in secondi
REEL_LOCANDINA_S = 4.0
REEL_AUGURI_S = 3.0                    # la GIF degli auguri in apertura (auguri_gif.py)
REEL_LOGHI_S = 3.0                     # diapositiva finale con i loghi
REEL_SCHEDA_MIN_S, REEL_SCHEDA_MAX_S = 5.0, 8.0
REEL_PAROLE_AL_SEC = 4.0               # lettura veloce: 3 s fissi + parole / 4
ESTRATTO_MIN_S, ESTRATTO_STANDARD_S, ESTRATTO_MAX_S = 45.0, 75.0, 87.0   # + 3 s di loghi = 90 s al massimo
FB_REEL_MIN_S, FB_REEL_MAX_S = 3.0, 90.0   # durata ammessa per i Reel di Facebook
IG_REEL_MAX_S = 900.0                      # Reel di Instagram via API: da 3 s a 15 minuti
# Nella didascalia del Reel INTERO la frase sull'estratto (in IG_PODCAST_INTESTAZIONE) diventa questa.
FRASE_ESTRATTO = "Un estratto: il podcast completo arriva con la newsletter."
FRASE_INTERO = "Le sintesi scritte e i link agli articoli sono nella newsletter."


# ─────────────────────────────── diapositive ───────────────────────────────

def prepara_diapositive(voci, cartella, prefisso="ig"):
    """voci: [(percorso_immagine, sfondo_css), ...]. Restituisce i percorsi dei JPEG 1080x1350,
    nello stesso ordine; una voce che non si converte viene saltata. Con Chromium (Playwright),
    gia' presente nei workflow per le schede, quindi senza dipendenze nuove."""
    voci = [(p, s) for p, s in voci if p and os.path.exists(p)]
    if not voci:
        return []
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log.error("Instagram: Playwright non installato, nessuna diapositiva")
        return []
    os.makedirs(cartella, exist_ok=True)
    fatte = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            pagina = browser.new_page(viewport={"width": LARGHEZZA, "height": ALTEZZA},
                                      device_scale_factor=1)
            for k, (src, sfondo) in enumerate(voci, 1):
                try:
                    mime = mimetypes.guess_type(src)[0] or "image/png"
                    with open(src, "rb") as f:
                        b64 = base64.b64encode(f.read()).decode("ascii")
                    pagina.set_content(
                        f'<html><body style="margin:0;width:{LARGHEZZA}px;height:{ALTEZZA}px;'
                        f'background:{sfondo};overflow:hidden"><img src="data:{mime};base64,{b64}" '
                        'style="display:block;width:100%;height:100%;object-fit:contain"></body></html>',
                        wait_until="load")
                    dest = os.path.join(cartella, f"{prefisso}-{k:02d}.jpg")
                    pagina.screenshot(path=dest, type="jpeg", quality=92)
                    fatte.append(dest)
                except Exception as e:
                    log.warning(f"Instagram: diapositiva {os.path.basename(src)} saltata ({e})")
            browser.close()
    except Exception as e:
        log.error(f"Instagram: preparazione diapositive interrotta ({e})")
    return fatte


def con_auguri(voci, cfg):
    """Le voci con in testa l'immagine degli auguri, se oggi e' nel periodo della GIF."""
    if not getattr(cfg, "AUGURI_GIF", ""):
        return voci
    f = auguri_gif.immagine(cfg, os.path.join(cfg.IG_DIR, "auguri.png"), LARGHEZZA, ALTEZZA)
    return [(f, SFONDO_SCHEDE, "auguri")] + list(voci) if f else voci


def limita_diapositive(voci, massimo=MAX_DIAPOSITIVE):
    """voci: [(percorso, sfondo, tipo)] con tipo in 'copertina' | 'scheda' | 'locandina' | 'loghi'.
    Oltre il massimo si tolgono le ultime schede: copertina, locandine e loghi restano."""
    voci = list(voci)
    while len(voci) > massimo:
        for i in range(len(voci) - 1, -1, -1):
            if voci[i][2] == "scheda":
                del voci[i]
                break
        else:
            # niente schede da togliere: si tolgono le prime locandine, i loghi restano
            for i, v in enumerate(voci):
                if v[2] == "locandina":
                    del voci[i]
                    break
            else:
                del voci[massimo:]
    return voci



# ───────────────────────────── schede essenziali ─────────────────────────────

MAX_TITOLO = 260                       # caratteri: oltre, il titolo si accorcia
MAX_PRATICA = 260


def _taglia_parole(t, massimo):
    t = re.sub(r"\s+", " ", (t or "")).strip()
    if len(t) <= massimo:
        return t
    return t[:massimo].rsplit(" ", 1)[0].rstrip(",;:. ") + "…"


def _prima_frase(t, massimo=MAX_PRATICA):
    t = re.sub(r"\s+", " ", (t or "")).strip()
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    return _taglia_parole(m.group(1) if m else t, massimo)


def dati_scheda(a, cfg):
    """Dati essenziali di un articolo: titolo (in italiano se c'e'), tipo di studio, rivista e data,
    il «perche' conta» (la rilevanza; in mancanza, la prima frase della sintesi) e il PubMed ID."""
    tipo = (getattr(cfg, "TIPI_ARTICOLO", {}) or {}).get(a.get("tipo") or "")
    colore = getattr(cfg, "COLOR_ACCENT", "#c41e3a")
    if a.get("origine") == "em" and getattr(cfg, "COLOR_EM", None):
        colore = cfg.COLOR_EM
    pratica = (a.get("rilevanza") or "").strip() or _prima_frase(a.get("sintesi_it"))
    return {
        "titolo": _taglia_parole(a.get("titolo_it") or a.get("titolo") or "", MAX_TITOLO),
        "pratica": _taglia_parole(pratica, MAX_PRATICA),
        "rivista": a.get("rivista") or "",
        "data": a.get("data") or "",
        "tipo": tipo["label"] if tipo else "",
        "tipo_colore": tipo["colore"] if tipo else "",
        "pmid": a.get("pmid") or "",
        "colore": colore,
    }


def _e(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def html_scheda(d, indice, wl, cfg, larghezza=LARGHEZZA, altezza=ALTEZZA):
    """Scheda essenziale 4:5 per lo screenshot. I caratteri si adattano da soli all'altezza
    (script in pagina): un titolo lungo come quelli dei consensus non esce dal riquadro."""
    colore = d["colore"]
    scuro = getattr(cfg, "COLOR_DARK", "#1a1a1a")
    badge = (f'<span style="font:700 20px monospace;letter-spacing:2px;text-transform:uppercase;'
             f'color:#fff;background:{_e(d["tipo_colore"])};padding:7px 14px;border-radius:4px;'
             f'margin-left:18px;">{_e(d["tipo"])}</span>') if d["tipo"] else ""
    pratica = (f'<div style="margin-top:46px;background:#f7f4ef;border-left:10px solid {colore};'
               f'padding:34px 40px 38px;"><div style="font:700 20px monospace;letter-spacing:3px;'
               f'text-transform:uppercase;color:{colore};margin-bottom:16px;">Perché conta</div>'
               f'<div id="r" style="font-family:Georgia,\'Times New Roman\',serif;font-weight:700;'
               f'font-size:46px;line-height:1.3;color:#1a1a1a;">{_e(d["pratica"])}</div></div>'
               ) if d["pratica"] else ""
    fonte = " · ".join(x for x in (d["rivista"], d["data"]) if x)
    pmid = f'PubMed {_e(d["pmid"])}' if d["pmid"] else ""
    return f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="UTF-8"></head>
<body style="margin:0;width:{larghezza}px;height:{altezza}px;background:#ffffff;overflow:hidden;position:relative;">
  <div style="background:{colore};height:10px;"></div>
  <div style="background:{scuro};padding:26px 64px 28px;">
    <div style="font:20px monospace;color:#9a9a9a;letter-spacing:3px;text-transform:uppercase;">{_e(getattr(cfg, "NOME_SERVIZIO", ""))}</div>
    <div style="font:22px monospace;color:#e2e2e2;margin-top:10px;white-space:nowrap;">{_e(getattr(cfg, "NOME_NEWSLETTER", ""))} &middot; Settimana {_e(wl["settimana"])}/{_e(wl["anno"])}</div>
  </div>
  <div id="c" style="position:absolute;left:64px;right:64px;top:170px;bottom:110px;overflow:hidden;">
    <div id="i">
      <div style="margin-bottom:30px;white-space:nowrap;">
        <span style="font:700 54px monospace;color:{colore};">{indice:02d}</span>{badge}
      </div>
      <div style="font:22px monospace;color:#888;margin-bottom:26px;">{_e(fonte)}</div>
      <div id="t" style="font-family:Georgia,'Times New Roman',serif;font-weight:700;font-size:70px;line-height:1.2;color:#1a1a1a;">{_e(d["titolo"])}</div>
      {pratica}
    </div>
  </div>
  <div style="position:absolute;left:64px;right:64px;bottom:34px;border-top:2px solid #e8e3db;padding-top:18px;font:20px monospace;color:#0a4d68;">{pmid}</div>
<script>
(function () {{
  var c = document.getElementById('c'), i = document.getElementById('i');
  var t = document.getElementById('t'), r = document.getElementById('r');
  var ft = 70, fr = 46;
  function applica() {{ t.style.fontSize = ft + 'px'; if (r) r.style.fontSize = fr + 'px'; }}
  applica();
  while (i.offsetHeight > c.clientHeight && (ft > 34 || fr > 26)) {{
    if (ft > 34) ft -= 2;
    if (fr > 26) fr -= 1;
    applica();
  }}
  var libero = c.clientHeight - i.offsetHeight;
  if (libero > 0) c.style.top = (170 + Math.floor(libero * 0.35)) + 'px';
}})();
</script>
</body></html>"""


def genera_schede(articoli, wl, cfg, cartella):
    """Una scheda essenziale PNG 1080x1350 per articolo. Restituisce (percorsi, parole): le parole
    di ogni scheda servono a calcolarne la durata nel Reel. Mai eccezioni (in caso di problemi
    restituisce quello che e' riuscito a fare)."""
    percorsi, parole = [], []
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log.error("Instagram: Playwright non installato, nessuna scheda")
        return percorsi, parole
    try:
        os.makedirs(cartella, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            pagina = browser.new_page(viewport={"width": LARGHEZZA, "height": ALTEZZA},
                                      device_scale_factor=1)
            for i, a in enumerate(articoli, 1):
                try:
                    d = dati_scheda(a, cfg)
                    pagina.set_content(html_scheda(d, i, wl, cfg), wait_until="load")
                    dest = os.path.join(cartella, f"scheda-{i:02d}.png")
                    pagina.screenshot(path=dest, type="png")
                    percorsi.append(dest)
                    parole.append(len((d["titolo"] + " " + d["pratica"]).split()))
                except Exception as e:
                    log.warning(f"Instagram: scheda {i} non generata ({e})")
            browser.close()
    except Exception as e:
        log.error(f"Instagram: generazione schede interrotta ({e})")
    return percorsi, parole


# ───────────────────────── prima diapositiva: pagina di iscrizione ─────────────────────────

def html_copertina_iscrizione(schermata_b64, cfg, larghezza=LARGHEZZA, altezza=ALTEZZA):
    """Prima diapositiva 4:5: titolo di presentazione, schermata della pagina di iscrizione in una
    finestra di browser (con l'indirizzo vero) e invito a iscriversi."""
    scuro = getattr(cfg, "COLOR_DARK", "#1a1a1a")
    colore = getattr(cfg, "COLOR_ACCENT", "#0a6e8a")
    titolo = getattr(cfg, "IG_COPERTINA_TITOLO", "") or getattr(cfg, "NOME_NEWSLETTER", "")
    sotto = getattr(cfg, "IG_COPERTINA_SOTTOTITOLO", "")
    invito = getattr(cfg, "IG_COPERTINA_INVITO", "Iscriviti alla newsletter")
    servizio = getattr(cfg, "NOME_SERVIZIO", "")
    indirizzo = re.sub(r"^https?://", "", getattr(cfg, "NEWSLETTER_PAGE_URL", "")).rstrip("/")
    # Auguri (a tempo, config.AUGURI): fascia in testa; la schermata scende e si accorcia di altrettanto.
    auguri, alto = getattr(cfg, "AUGURI", ""), 0
    fascia = ""
    if auguri:
        alto = 104
        fascia = (f'<div style="background:{_e(getattr(cfg, "AUGURI_COLORE", "#a3202a"))};height:{alto}px;'
                  'display:flex;align-items:center;justify-content:center;text-align:center;box-sizing:border-box;'
                  f'padding:0 60px;color:#fff;font-weight:700;font-size:31px;line-height:1.25;"><span>{_e(auguri)}</span></div>')
    return f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="UTF-8"></head>
<body style="margin:0;width:{larghezza}px;height:{altezza}px;background:{_e(scuro)};overflow:hidden;position:relative;font-family:Georgia,'Times New Roman',serif;">
  <div style="background:{_e(colore)};height:10px;"></div>{fascia}
  <div style="text-align:center;padding:34px 60px 0;">
    <div style="font:20px monospace;color:#9fb0b5;letter-spacing:3px;text-transform:uppercase;">{_e(servizio)}</div>
    <div id="t" style="font-weight:700;font-size:82px;line-height:1.05;color:#fff;margin-top:22px;">{_e(titolo)}</div>
    <div id="s" style="font-size:34px;line-height:1.25;color:#d8e0e2;margin-top:16px;font-style:italic;">{_e(sotto)}</div>
  </div>
  <div style="position:absolute;left:50%;top:{336 + alto}px;max-height:{812 - alto}px;margin-left:-280px;width:560px;border-radius:16px;overflow:hidden;box-shadow:0 18px 50px rgba(0,0,0,.55);background:#111;">
    <div style="height:44px;background:#e9ebec;display:flex;align-items:center;padding:0 16px;box-sizing:border-box;">
      <span style="width:12px;height:12px;border-radius:50%;background:#ff5f57;margin-right:8px;"></span>
      <span style="width:12px;height:12px;border-radius:50%;background:#febc2e;margin-right:8px;"></span>
      <span style="width:12px;height:12px;border-radius:50%;background:#28c840;margin-right:16px;"></span>
      <span style="flex:1;background:#fff;border-radius:14px;height:26px;line-height:26px;font:13px monospace;color:#555;padding:0 14px;white-space:nowrap;overflow:hidden;">{_e(indirizzo)}</span>
    </div>
    <img src="data:image/png;base64,{schermata_b64}" style="display:block;width:560px;height:auto;">
  </div>
  <div style="position:absolute;left:0;right:0;top:1184px;text-align:center;">
    <div style="display:inline-block;background:#e02020;color:#fff;font:700 40px Georgia,serif;padding:18px 48px;border-radius:50px;">{_e(invito)} &rarr;</div>
    <div style="font:22px monospace;color:#9fb0b5;margin-top:14px;letter-spacing:1px;">link in bio</div>
  </div>
<script>
(function () {{
  var t = document.getElementById('t'), s = document.getElementById('s');
  var ft = 82, fs = 34;
  function applica() {{ t.style.fontSize = ft + 'px'; s.style.fontSize = fs + 'px'; }}
  while ((t.scrollHeight > ft * 2.3 || s.scrollHeight > fs * 2.6) && ft > 44) {{ ft -= 2; fs = Math.max(26, fs - 0.5); applica(); }}
}})();
</script>
</body></html>"""


def genera_copertina_iscrizione(cfg, dest, pagina="index.html"):
    """Schermata della pagina di iscrizione del repo (`pagina`, gia' nel checkout: e' la stessa che
    GitHub Pages pubblica) montata in una diapositiva 1080x1350 PNG in `dest`. Mai eccezioni:
    senza Playwright o senza la pagina restituisce None (il carosello esce senza prima immagine)."""
    try:
        if not getattr(cfg, "IG_COPERTINA_ISCRIZIONE", True):
            return None
        if not os.path.exists(pagina):
            log.warning(f"Instagram: pagina di iscrizione '{pagina}' non trovata - niente prima immagine")
            return None
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            log.warning("Instagram: Playwright non installato - niente prima immagine")
            return None
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            try:
                vista = browser.new_page(viewport={"width": 600, "height": 820}, device_scale_factor=2)
                vista.goto("file://" + os.path.abspath(pagina), wait_until="load", timeout=20000)
                vista.wait_for_timeout(700)          # il tempo ai caratteri web di caricarsi
                schermata = vista.screenshot(type="png")
                diap = browser.new_page(viewport={"width": LARGHEZZA, "height": ALTEZZA},
                                        device_scale_factor=1)
                diap.set_content(html_copertina_iscrizione(
                    base64.b64encode(schermata).decode("ascii"), cfg), wait_until="load")
                diap.screenshot(path=dest, type="png")
            finally:
                browser.close()
        log.info(f"Instagram: prima immagine con la pagina di iscrizione ({os.path.getsize(dest) // 1024} KB)")
        return dest
    except Exception as e:
        log.warning(f"Instagram: prima immagine non generata ({e})")
        return None


# ──────────────────────────────────── Reel ────────────────────────────────────

def durate_reel(tipi, parole=None):
    """Secondi di ogni diapositiva nel Reel. `tipi`: 'copertina' | 'scheda' | 'locandina' nell'ordine
    delle diapositive; `parole`: parole di ogni scheda, nell'ordine delle schede."""
    parole = list(parole or [])
    durate, k = [], 0
    for t in tipi:
        if t == "scheda":
            n = parole[k] if k < len(parole) else 40
            k += 1
            durate.append(round(min(REEL_SCHEDA_MAX_S,
                                    max(REEL_SCHEDA_MIN_S, 3.0 + n / REEL_PAROLE_AL_SEC)), 2))
        elif t == "copertina":
            durate.append(REEL_COPERTINA_S)
        elif t == "auguri":
            durate.append(REEL_AUGURI_S)
        elif t == "loghi":
            durate.append(REEL_LOGHI_S)
        else:
            durate.append(REEL_LOCANDINA_S)
    return durate


def _colore_ffmpeg(c):
    c = (c or "").strip().lstrip("#")
    return "0x" + c if re.fullmatch(r"[0-9a-fA-F]{6}", c) else "0x1a1a1a"


def crea_reel(diapositive, durate, dest, sfondo="#1a1a1a", musica=None):
    """Video 9:16 dalle diapositive 4:5 (JPEG 1080x1350): ognuna per la sua durata, nel riquadro
    sotto la zona coperta dall'app. Traccia audio sempre presente: silenziosa, oppure `musica`
    (file facoltativo, ripetuto e con dissolvenza finale) a volume basso. Solleva se ffmpeg fallisce."""
    if not diapositive or len(diapositive) != len(durate):
        raise ValueError("diapositive e durate non corrispondono")
    os.makedirs(os.path.dirname(os.path.abspath(dest)) or ".", exist_ok=True)
    n = len(diapositive)
    totale = sum(durate)
    ingressi = []
    for img, d in zip(diapositive, durate):
        ingressi += ["-loop", "1", "-framerate", "30", "-t", f"{d:.3f}", "-i", os.path.abspath(img)]
    colore = _colore_ffmpeg(sfondo)
    parti = [f"[{k}:v]scale={LARGHEZZA}:{ALTEZZA},setsar=1,pad={REEL_L}:{REEL_A}:0:{REEL_Y}:color={colore}[v{k}]"
             for k in range(n)]
    graf = (";".join(parti) + ";" + "".join(f"[v{k}]" for k in range(n))
            + f"concat=n={n}:v=1:a=0,fps=30,fade=t=out:st={max(0.0, totale - 0.5):.2f}:d=0.5,"
            f"{GAMMA_TV}[v]")
    if musica and os.path.exists(musica):
        ingressi += ["-stream_loop", "-1", "-i", musica]
        graf += (f";[{n}:a]volume=0.35,atrim=0:{totale:.3f},"
                 f"afade=t=out:st={max(0.0, totale - 1.5):.2f}:d=1.5[a]")
    else:
        ingressi += ["-f", "lavfi", "-t", f"{totale:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        graf += f";[{n}:a]anull[a]"
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *ingressi, "-filter_complex", graf,
                        "-map", "[v]", "-map", "[a]", "-tune", "stillimage", *VIDEO_REEL,
                        "-t", f"{totale:.3f}", dest],
                       check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise RuntimeError((e.stderr or b"").decode("utf-8", "replace")[-300:] or "ffmpeg") from None
    return dest


def punto_di_taglio(sezioni, massimo=None):
    """Dove tagliare l'estratto del podcast: la fine della sezione (intro, articoli...) che cade fra
    ESTRATTO_MIN_S e `massimo` (predefinito ESTRATTO_MAX_S), la piu' vicina a ESTRATTO_STANDARD_S;
    senza, ESTRATTO_STANDARD_S (o `massimo`, se e' minore)."""
    massimo = ESTRATTO_MAX_S if massimo is None else min(massimo, ESTRATTO_MAX_S)
    fini = [float(f) for _, f in (sezioni or []) if ESTRATTO_MIN_S <= float(f) <= massimo]
    if not fini:
        return min(ESTRATTO_STANDARD_S, massimo)
    return min(fini, key=lambda x: abs(x - ESTRATTO_STANDARD_S))


SALUTI_MAX_S = 32.0        # oltre, i saluti non entrano nel Reel (qualcosa non torna nei tempi)


def coda_saluti(saluti):
    """(inizio, durata) dei saluti finali del podcast da mettere sui loghi, o None se mancano o non
    sono plausibili. `saluti`: [inizio, fine] in secondi del video."""
    try:
        ini, fin = float(saluti[0]), float(saluti[1])
    except (TypeError, ValueError, IndexError):
        return None
    return (ini, fin - ini) if 0.5 <= fin - ini <= SALUTI_MAX_S and ini > 0 else None


def crea_estratto_podcast(mp4, dest, sezioni=None, chiusura=None, sfondo="#1a1a1a", saluti=None):
    """Estratto del video del podcast, in 9:16: il video 4:5 nel riquadro sotto la zona coperta
    dall'app, sopra e sotto lo stesso fotogramma sfocato; dissolvenza finale di immagine e voce.
    Con `chiusura` (immagine 4:5, i loghi) in coda quella: con `saluti` ([inizio, fine] nel video)
    sopra i loghi si sentono i saluti finali del podcast (invito ai corsi, «Alla prossima», sigla) e
    i loghi durano quanto loro; senza, REEL_LOGHI_S secondi in silenzio. Il Reel resta entro 90 s.
    Restituisce (dest, durata dell'estratto, senza la chiusura). Solleva se ffmpeg fallisce."""
    coda = coda_saluti(saluti) if chiusura and os.path.exists(chiusura) else None
    dur_loghi = max(REEL_LOGHI_S, coda[1] + 0.3) if coda else REEL_LOGHI_S
    massimo = ESTRATTO_MAX_S + REEL_LOGHI_S - dur_loghi
    durata = punto_di_taglio(sezioni, min(massimo, coda[0]) if coda else massimo)   # mai dentro i saluti
    try:
        lung = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp4],
            check=True, capture_output=True, text=True).stdout.strip())
        durata = min(durata, lung)
    except (subprocess.CalledProcessError, ValueError, OSError):
        pass
    st = max(0.0, durata - 0.8)
    graf = (f"[0:v]split=2[a][b];"
            f"[b]scale={REEL_L}:{REEL_A}:force_original_aspect_ratio=increase,crop={REEL_L}:{REEL_A},"
            f"boxblur=40:5[bg];[a]scale={LARGHEZZA}:{ALTEZZA}[fg];"
            f"[bg][fg]overlay=0:{REEL_Y},fade=t=out:st={st:.2f}:d=0.8,fps=30,setsar=1,{GAMMA_TV}[v0];"
            f"[0:a]afade=t=out:st={st:.2f}:d=0.8,aformat=sample_rates=48000:channel_layouts=stereo[a0]")
    ingressi = ["-i", mp4]
    if chiusura and os.path.exists(chiusura):
        ingressi += ["-loop", "1", "-framerate", "30", "-t", f"{dur_loghi:.3f}", "-i",
                     os.path.abspath(chiusura)]
        if coda:           # la voce dei saluti, presa dallo stesso video
            ingressi += ["-ss", f"{coda[0]:.3f}", "-t", f"{coda[1]:.3f}", "-vn", "-i", mp4]
            audio_coda = f"[2:a]apad=whole_dur={dur_loghi:.3f},atrim=0:{dur_loghi:.3f},"
        else:
            ingressi += ["-f", "lavfi", "-t", f"{dur_loghi:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            audio_coda = "[2:a]"
        graf += (f";[1:v]scale={LARGHEZZA}:{ALTEZZA},setsar=1,"
                 f"pad={REEL_L}:{REEL_A}:0:{REEL_Y}:color={_colore_ffmpeg(sfondo)},fps=30,{GAMMA_TV}[v1];"
                 f"{audio_coda}aformat=sample_rates=48000:channel_layouts=stereo[a1];"
                 "[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][au]")
    else:
        graf += ";[v0]null[v];[a0]anull[au]"
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-t", f"{durata:.3f}", *ingressi,
                        "-filter_complex", graf, "-map", "[v]", "-map", "[au]", *VIDEO_REEL, dest],
                       check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise RuntimeError((e.stderr or b"").decode("utf-8", "replace")[-300:] or "ffmpeg") from None
    return dest, durata


def crea_podcast_verticale(mp4, dest, sfondo="#1a1a1a"):
    """Il podcast INTERO in 9:16 per il Reel di Instagram: il video 4:5 nel riquadro sotto la zona
    coperta dall'app, sopra e sotto lo stesso fotogramma sfocato (come l'estratto). Il video del
    podcast ha gia' in coda locandine e loghi: non si aggiunge nulla. Restituisce (dest, durata).
    Solleva se ffmpeg fallisce o se il video supera IG_REEL_MAX_S."""
    durata = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp4],
        check=True, capture_output=True, text=True).stdout.strip())
    if not 3.0 <= durata <= IG_REEL_MAX_S:
        raise RuntimeError(f"podcast di {durata:.0f} s, fuori dai limiti di Instagram (3-{IG_REEL_MAX_S:.0f} s)")
    graf = (f"[0:v]split=2[a][b];"
            f"[b]scale={REEL_L}:{REEL_A}:force_original_aspect_ratio=increase,crop={REEL_L}:{REEL_A},"
            f"boxblur=40:5[bg];[a]scale={LARGHEZZA}:{ALTEZZA}[fg];"
            f"[bg][fg]overlay=0:{REEL_Y},fps=30,setsar=1,{GAMMA_TV}[v];"
            f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo[au]")
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-filter_complex", graf,
                        "-map", "[v]", "-map", "[au]", *VIDEO_REEL, dest], check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise RuntimeError((e.stderr or b"").decode("utf-8", "replace")[-300:] or "ffmpeg") from None
    return dest, durata


def didascalia_intera(didascalia, cfg=None):
    """La didascalia del Reel con il podcast intero: la frase «Un estratto: ...» diventa FRASE_INTERO."""
    vecchia = getattr(cfg, "IG_PODCAST_FRASE_ESTRATTO", FRASE_ESTRATTO)
    nuova = getattr(cfg, "IG_PODCAST_FRASE_INTERO", FRASE_INTERO)
    return (didascalia or "").replace(vecchia, nuova)


# ──────────────────────────────── didascalia ───────────────────────────────

def taglia_didascalia(testo, massimo=MAX_DIDASCALIA, max_hashtag=MAX_HASHTAG):
    """Rispetta i limiti di Instagram: 2200 caratteri e 30 hashtag al massimo."""
    testo = (testo or "").strip()
    visti, cont = [], 0

    def tieni(m):
        nonlocal cont
        cont += 1
        return m.group(0) if cont <= max_hashtag else ""
    testo = re.sub(r"#\w+", tieni, testo)
    testo = re.sub(r"[ \t]+\n", "\n", testo)
    if len(testo) > massimo:
        testo = testo[:massimo - 1].rstrip() + "…"
    return testo


def assembla(copertina, schede, corsi, chiusura=None):
    """Mette in ordine le diapositive: copertina (se c'e'), schede degli articoli, locandine
    dei corsi (una sola volta per file) e, sempre per ultima, la diapositiva dei loghi
    (`chiusura`, se il file esiste). `corsi`: voci di corsi.carica_corsi()."""
    voci = []
    if copertina and os.path.exists(copertina):
        voci.append((copertina, SFONDO_SCHEDE, "copertina"))
    voci += [(p, SFONDO_SCHEDE, "scheda") for p in (schede or []) if p and os.path.exists(p)]
    viste = set()
    for c in corsi or []:
        f = c.get("immagine_file")
        if f and f not in viste and os.path.exists(f):
            viste.add(f)
            voci.append((f, SFONDO_LOCANDINE, "locandina"))
    if chiusura and os.path.exists(chiusura):
        voci.append((chiusura, SFONDO_LOCANDINE, "loghi"))
    return voci


def componi_didascalia(intestazione, titoli, corsi=None, chiusura="", hashtag="", data_leggibile=None):
    """Didascalia: intestazione, elenco numerato degli articoli, corsi in programma, chiusura,
    hashtag. Su Instagram i link nel testo non sono cliccabili: l'indirizzo va scritto in chiaro."""
    parti = [intestazione.strip()]
    if titoli:
        parti.append("\n".join(f"{i:02d} {t.strip()}" for i, t in enumerate(titoli, 1)))
    if corsi:
        righe = ["Corsi in programma:"]
        for c in corsi:
            d = f" ({data_leggibile(c)})" if data_leggibile else ""
            righe.append(f"- {c['titolo']}{d}")
        link = next((c.get("link") for c in corsi if c.get("link")), "")
        if link:
            righe.append("Iscrizioni: " + re.sub(r"^https?://", "", link).rstrip("/"))
        parti.append("\n".join(righe))
    if chiusura:
        parti.append(chiusura.strip())
    if hashtag:
        parti.append(hashtag.strip())
    return taglia_didascalia("\n\n".join(parti))


# ─────────────────────────────────── API ───────────────────────────────────

def _multipart(campi, file_campo, file_path):
    conf = uuid.uuid4().hex
    parti = [f'--{conf}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8")
             for k, v in campi.items()]
    with open(file_path, "rb") as f:
        dati = f.read()
    parti.append(f'--{conf}\r\nContent-Disposition: form-data; name="{file_campo}"; '
                 f'filename="{os.path.basename(file_path)}"\r\nContent-Type: image/jpeg\r\n\r\n'
                 .encode("utf-8"))
    parti.append(dati)
    parti.append(b"\r\n")
    parti.append(f"--{conf}--\r\n".encode("utf-8"))
    return b"".join(parti), f"multipart/form-data; boundary={conf}"


def _chiama(metodo, url, campi, file_path=None, timeout=60):
    """Una chiamata alla Graph API; restituisce il JSON. Solleva in caso di errore HTTP."""
    if metodo == "GET":
        req = urllib.request.Request(url + "?" + urllib.parse.urlencode(campi), method="GET")
    elif file_path:
        corpo, ctype = _multipart(campi, "source", file_path)
        req = urllib.request.Request(url, data=corpo, headers={"Content-Type": ctype}, method="POST")
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(campi).encode("utf-8"),
                                     headers={"Content-Type": "application/x-www-form-urlencoded"},
                                     method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        corpo = e.read().decode("utf-8", "replace")[:400]
        raise RuntimeError(f"HTTP {e.code}: {corpo}") from None


def url_pubblico(percorso, page_id, token, versione):
    """Carica la diapositiva come foto non pubblicata sulla Pagina e ne restituisce
    l'indirizzo pubblico (quello che l'API di Instagram puo' scaricare)."""
    base = f"https://graph.facebook.com/{versione}"
    foto = _chiama("POST", f"{base}/{page_id}/photos",
                   {"published": "false", "access_token": token}, file_path=percorso)
    info = _chiama("GET", f"{base}/{foto['id']}", {"fields": "images", "access_token": token})
    immagini = info.get("images") or []
    if not immagini:
        raise RuntimeError("Facebook non ha restituito l'indirizzo dell'immagine")
    return max(immagini, key=lambda i: i.get("width", 0))["source"]


def _attendi(contenitore, token, versione, attesa_max=ATTESA_MAX_S):
    """Aspetta che Instagram finisca di elaborare il contenitore (status_code FINISHED)."""
    base = f"https://graph.facebook.com/{versione}/{contenitore}"
    inizio = time.time()
    stato = ""
    while time.time() - inizio <= attesa_max:
        info = _chiama("GET", base, {"fields": "status_code,status", "access_token": token})
        stato = info.get("status_code", "")
        if stato in ("FINISHED", "PUBLISHED"):
            return True
        if stato in ("ERROR", "EXPIRED"):
            # `status` e' il motivo dettagliato di Meta (es. "Error: ... codice 2207026"), se c'e'
            motivo = str(info.get("status") or "").strip()
            raise RuntimeError(f"Instagram ha rifiutato il contenuto ({stato}{': ' + motivo[:200] if motivo else ''})")
        time.sleep(PAUSA_S)
    raise RuntimeError(f"Instagram non ha finito di elaborare entro {attesa_max} s (stato: {stato or '?'})")


PAUSA_NON_PRONTO_S = 20
TENTATIVI_PUBBLICAZIONE = 4


def _non_ancora_pronto(e):
    """Instagram dice che il contenuto non e' ancora pronto (codice 9007 / 2207027): capita anche
    con il contenitore gia' FINISHED. Il post NON e' stato creato: si puo' riprovare senza doppioni."""
    t = str(e)
    return "2207027" in t or "Media ID is not available" in t


def _pubblica_contenitore(base, contenitore, token):
    """media_publish; se Instagram risponde «non ancora pronto» aspetta e riprova (fino a
    TENTATIVI_PUBBLICAZIONE volte). Ogni altro errore si solleva subito: mai ripetere una
    pubblicazione che potrebbe essere riuscita."""
    for tentativo in range(1, TENTATIVI_PUBBLICAZIONE + 1):
        try:
            return _chiama("POST", f"{base}/media_publish",
                           {"creation_id": contenitore, "access_token": token})["id"]
        except Exception as e:
            if tentativo == TENTATIVI_PUBBLICAZIONE or not _non_ancora_pronto(e):
                raise
            log.warning(f"Instagram: contenuto non ancora pronto - tentativo {tentativo}, "
                        f"riprovo tra {PAUSA_NON_PRONTO_S} s")
            time.sleep(PAUSA_NON_PRONTO_S)


def pubblica_carosello(file_diapositive, didascalia, ig_user_id, page_id, token, versione="v21.0"):
    """Pubblica le diapositive: con una sola, un post con immagine; con due o piu', un carosello.
    Restituisce l'id del post, o None se qualcosa non va (l'errore resta nel log)."""
    try:
        file_diapositive = file_diapositive[:MAX_DIAPOSITIVE]
        if not file_diapositive:
            return None
        base = f"https://graph.facebook.com/{versione}/{ig_user_id}"
        didascalia = taglia_didascalia(didascalia)
        urls = [url_pubblico(f, page_id, token, versione) for f in file_diapositive]
        if len(urls) == 1:
            c = _chiama("POST", f"{base}/media",
                        {"image_url": urls[0], "caption": didascalia, "access_token": token})["id"]
        else:
            figli = []
            for u in urls:
                fid = _chiama("POST", f"{base}/media",
                              {"image_url": u, "is_carousel_item": "true", "access_token": token})["id"]
                _attendi(fid, token, versione)
                figli.append(fid)
            c = _chiama("POST", f"{base}/media",
                        {"media_type": "CAROUSEL", "children": ",".join(figli),
                         "caption": didascalia, "access_token": token})["id"]
        _attendi(c, token, versione)
        post = _pubblica_contenitore(base, c, token)
        log.info(f"Instagram: pubblicato ({len(urls)} diapositive) -> {post}")
        return post
    except Exception as e:
        log.error(f"Instagram: pubblicazione fallita ({e})")
        return None


# Codifica dei Reel nel formato piu' standard possibile per Instagram: 4:2:0 a gamma limitata
# ("tv", BT.709) - le slide JPEG/PNG davano yuvj420p a gamma piena, che Instagram puo' rifiutare -,
# H.264 High 4.1, GOP chiuso di 2 s, 30 fps costanti, AAC 48 kHz stereo 128 kbps, moov in testa.
VIDEO_REEL = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-profile:v", "high", "-level:v", "4.1",
              "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
              "-color_trc", "bt709", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-r", "30",
              "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart"]
# Conversione esplicita alla gamma limitata (le immagini sono a gamma piena).
GAMMA_TV = "scale=out_range=tv:out_color_matrix=bt709,format=yuv420p"


def _carica_video(contenitore, percorso, token, versione, url=None):
    """Carico del file nel contenitore di un Reel (upload 'resumable': niente indirizzo pubblico).
    `url`: l'indirizzo di upload; per Instagram e' quello del contenitore, per Facebook quello
    restituito all'avvio della sessione."""
    with open(percorso, "rb") as f:
        dati = f.read()
    req = urllib.request.Request(
        url or f"https://rupload.facebook.com/ig-api-upload/{versione}/{contenitore}", data=dati,
        headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(dati)),
                 "Content-Type": "application/octet-stream"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            esito = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        # x-fb-trace-id serve a Meta per risalire al motivo del rifiuto
        traccia = (e.headers.get("x-fb-trace-id") or "") if getattr(e, "headers", None) else ""
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:600]}"
                           f"{' [trace ' + traccia + ']' if traccia else ''}") from None
    if esito.get("success") is False:
        raise RuntimeError(f"caricamento del video rifiutato: {str(esito)[:200]}")
    return esito


PAUSE_RIPROVA_S = (30, 90)        # pause prima del secondo e del terzo tentativo
PAUSA_RIPROVA_S = PAUSE_RIPROVA_S[0]


def _errore_di_elaborazione(e):
    """Instagram non e' riuscito a elaborare il video (puo' essere un intoppo passeggero)."""
    return any(k in str(e) for k in ("ProcessingFailed", "Request processing failed", "rifiutato il contenuto"))


def _diagnosi_contenitore(contenitore, token, versione):
    """Dopo un rifiuto, chiede a Meta lo stato dettagliato del contenitore e lo scrive nel log
    (per capire il motivo). Restituisce lo status_code ('' se illeggibile). Mai eccezioni."""
    try:
        info = _chiama("GET", f"https://graph.facebook.com/{versione}/{contenitore}",
                       {"fields": "status_code,status", "access_token": token})
        log.warning(f"Instagram: stato del contenitore {contenitore}: {str(info)[:300]}")
        return str(info.get("status_code") or "")
    except Exception as e:
        log.warning(f"Instagram: stato del contenitore non leggibile ({str(e)[:150]})")
        return ""


def pubblica_reel(video, didascalia, ig_user_id, token, versione="v21.0", video_url=None, riserva=False):
    """Pubblica un Reel. Restituisce l'id del post, o None se qualcosa non va (errore nel log).
    Se il caricamento risponde «ProcessingFailedError» ma il contenitore risulta in elaborazione
    (o gia' pronto), il video potrebbe essere arrivato: si aspetta fino a ATTESA_RECUPERO_S secondi la
    fine dell'elaborazione invece di ricominciare; se non finisce, nuovo contenitore (poi, se serve,
    la strada da GitHub).
    Se Instagram non riesce a elaborare il video, riprova (tre tentativi in tutto) con un
    contenitore nuovo: non c'e' ancora nessun post, quindi niente doppioni. La pubblicazione si
    ripete solo se Instagram dice «non ancora pronto».
    Con `video_url` Instagram scarica il video da quell'indirizzo pubblico invece di riceverlo
    da qui: e' la strada di riserva quando il caricamento diretto fallisce.
    `riserva`: dopo questo tentativo ce n'e' un altro (indirizzo pubblico): se fallisce e' solo
    un avviso nel log, non un errore (l'avviso per email scatta solo sugli errori)."""
    base = f"https://graph.facebook.com/{versione}/{ig_user_id}"
    c, fase = None, ""
    tentativi = len(PAUSE_RIPROVA_S) + 1
    for tentativo in range(1, tentativi + 1):
        recuperato = False
        try:
            fase = "creazione del contenitore"
            campi = {"media_type": "REELS", "share_to_feed": "true",
                     "caption": taglia_didascalia(didascalia), "access_token": token}
            campi.update({"video_url": video_url} if video_url else {"upload_type": "resumable"})
            c = _chiama("POST", f"{base}/media", campi)["id"]
            if not video_url:
                fase = "caricamento del video"
                try:
                    _carica_video(c, video, token, versione)
                except Exception as e_car:
                    if not _errore_di_elaborazione(e_car) or \
                            _diagnosi_contenitore(c, token, versione) not in ("IN_PROGRESS", "FINISHED"):
                        raise
                    recuperato = True
                    # 16/12: «In Progress» e' anche lo stato di un contenitore a cui il video non e' mai
                    # arrivato: 15 minuti di attesa su tre contenitori, poi il limite di chiamate di Meta
                    # (#4) bloccava anche la strada da GitHub. Si aspetta poco e, se non finisce, si ricomincia.
                    log.info("Instagram: il caricamento risponde con un errore ma il contenitore e' in "
                             f"elaborazione - aspetto invece di ricominciare (al massimo {ATTESA_RECUPERO_S} s)")
            fase = "elaborazione"
            _attendi(c, token, versione, attesa_max=ATTESA_RECUPERO_S if recuperato else ATTESA_REEL_S)
            break
        except Exception as e:
            if c and _errore_di_elaborazione(e):
                _diagnosi_contenitore(c, token, versione)
            # un contenitore recuperato che poi non si chiude (rifiuto o attesa scaduta): se ne fa uno nuovo
            if tentativo < tentativi and (_errore_di_elaborazione(e) or recuperato):
                pausa = PAUSE_RIPROVA_S[tentativo - 1]
                log.warning(f"Instagram: Reel, {fase} non riuscita ({e}) - tentativo {tentativo}, "
                            f"riprovo tra {pausa} s")
                time.sleep(pausa)
                continue
            if riserva and fase != "creazione del contenitore":
                log.warning(f"Instagram: Reel non pubblicato ({fase}: {e}) - provo un'altra strada")
            else:
                log.error(f"Instagram: Reel non pubblicato ({fase}: {e})")
            return None
    try:
        post = _pubblica_contenitore(base, c, token)
        log.info(f"Instagram: Reel pubblicato -> {post}")
        return post
    except Exception as e:
        log.error(f"Instagram: Reel non pubblicato (pubblicazione: {e})")
        return None


def _github_disponibile():
    """True se la strada di riserva da GitHub puo' partire (token, repository, non spenta)."""
    return bool(os.environ.get("GITHUB_REPOSITORY") and (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))
                and os.environ.get("REEL_URL_GITHUB", "1") != "0")


def _reel_instagram_da_github(video, didascalia, cfg, prima=False):
    """Pubblica il Reel facendolo scaricare a Instagram da GitHub. Per il podcast intero e' la PRIMA
    strada (`prima=True`): il caricamento diretto falliva ogni volta (14, 16, 28 e 30/12/2026) e faceva
    perdere circa 7 minuti. Per gli altri Reel e' la riserva se il caricamento diretto fallisce.
    Con `prima` un fallimento e' solo un avviso nel log, perche' segue il caricamento diretto.
    Il file viene messo per qualche minuto come allegato di una release del repository (pubblico) e
    Instagram lo scarica da quell'indirizzo. La release si cancella sempre a fine tentativo.
    Serve GH_TOKEN con permesso contents: write (nel workflow); senza, o con REEL_URL_GITHUB=0,
    non fa nulla. Mai eccezioni. Id o None."""
    repo, tok = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not video or not _github_disponibile():
        return None
    tag = f"reel-temp-{int(time.time())}-{uuid.uuid4().hex[:6]}"
    nome = f"reel-{uuid.uuid4().hex[:8]}.mp4"
    cartella = os.path.join(os.path.dirname(os.path.abspath(video)), f".{tag}")
    env = {**os.environ, "GH_TOKEN": tok}
    creata = False
    try:
        os.makedirs(cartella, exist_ok=True)
        file = os.path.join(cartella, nome)
        shutil.copyfile(video, file)
        subprocess.run(["gh", "release", "create", tag, file, "-R", repo, "--title", "Reel temporaneo",
                        "--notes", "File temporaneo per la pubblicazione su Instagram: si cancella da solo."],
                       check=True, capture_output=True, text=True, env=env, timeout=300)
        creata = True
        url = f"https://github.com/{repo}/releases/download/{tag}/{nome}"
        log.info(f"Instagram: {'pubblico' if prima else 'riprovo'} il Reel facendo scaricare il video da un "
                 "indirizzo pubblico (GitHub)")
        return pubblica_reel(None, didascalia, cfg.IG_USER_ID, token_instagram(cfg),
                             getattr(cfg, "FB_API_VERSION", "v21.0"), video_url=url, riserva=prima)
    except Exception as e:
        motivo = (e.stderr or "") if isinstance(e, subprocess.CalledProcessError) else str(e)
        testo = f"Instagram: Reel non pubblicato (dal video su GitHub: {motivo[:200].strip()})"
        if prima:
            log.warning(testo + " - provo un'altra strada")
        else:
            log.error(testo)
    finally:
        shutil.rmtree(cartella, ignore_errors=True)
        if creata:
            subprocess.run(["gh", "release", "delete", tag, "-R", repo, "--cleanup-tag", "-y"],
                           capture_output=True, text=True, env=env, timeout=120, check=False)
    return None


def _reel_instagram_da_facebook(video_fb, didascalia, cfg):
    """Strada di riserva: se il Reel non e' entrato su Instagram ma e' uscito su Facebook, si chiede a
    Instagram di prenderlo dall'indirizzo del video di Facebook. Mai eccezioni. Id o None."""
    try:
        if not video_fb or video_fb == "dry-run":
            return None
        versione = getattr(cfg, "FB_API_VERSION", "v21.0")
        url = _chiama("GET", f"https://graph.facebook.com/{versione}/{video_fb}",
                      {"fields": "source", "access_token": cfg.FB_PAGE_TOKEN}).get("source")
        if not url:
            log.warning("Instagram: Reel non recuperabile da Facebook (indirizzo del video non disponibile)")
            return None
        log.info("Instagram: riprovo il Reel prendendo il video da Facebook")
        return pubblica_reel(None, didascalia, cfg.IG_USER_ID, token_instagram(cfg), versione, video_url=url)
    except Exception as e:
        log.error(f"Instagram: Reel non pubblicato (dal video di Facebook: {e})")
        return None


# ───────────────────────────── Reel su Facebook ─────────────────────────────

def descrizione_reel_facebook(didascalia, cfg):
    """La didascalia di Instagram adattata a Facebook: dove dice «dal link in bio» (qui non c'e')
    mette l'invito FB_REEL_INVITO con l'indirizzo vero, oppure toglie la frase."""
    invito = (getattr(cfg, "FB_REEL_INVITO", "") or "").strip()
    testo = re.sub(r"[^.\n]*link in bio\.?", (" " + invito) if invito else "", didascalia)
    testo = re.sub(r"[ \t]+\n", "\n", testo)
    return taglia_didascalia(re.sub(r"[ \t]{2,}", " ", testo).strip())


def _durata_video(percorso):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                              "default=nw=1:nk=1", percorso], check=True, capture_output=True, text=True)
        return float(out.stdout.strip())
    except Exception:
        return None


def _attendi_video_facebook(video_id, token, versione, attesa_max=ATTESA_REEL_S):
    """Aspetta che Facebook finisca di elaborare il Reel. Solleva se lo rifiuta; se allo scadere
    non e' ancora pronto lo dice nel log e prosegue (il Reel di solito esce comunque)."""
    scadenza = time.time() + attesa_max
    stato = ""
    illeggibile = 0
    while time.time() < scadenza:
        try:
            s = _chiama("GET", f"https://graph.facebook.com/{versione}/{video_id}",
                        {"fields": "status", "access_token": token}).get("status", {})
        except RuntimeError as e:
            # Subito dopo «finish» Facebook a volte non conosce ancora il video (codice 100, subcode 33):
            # la pubblicazione e' gia' stata accettata, si riprova a leggere lo stato.
            if '"error_subcode":33' not in str(e) and "does not exist" not in str(e):
                raise
            illeggibile += 1
            time.sleep(5)
            continue
        stato = s.get("video_status", "")
        if stato == "ready":
            return stato
        if stato in ("error", "upload_failed", "expired"):
            errori = [str(s.get(f, {}).get("error", "")) for f in ("processing_phase", "publishing_phase")]
            raise RuntimeError(f"Facebook ha rifiutato il video (stato {stato}) {' '.join(e for e in errori if e)[:200]}")
        time.sleep(5)
    if illeggibile and not stato:
        log.warning(f"Facebook: Reel inviato, ma Facebook non ne rende leggibile lo stato dopo {attesa_max} s "
                    f"(video {video_id}): controllare sulla Pagina")
    else:
        log.warning(f"Facebook: Reel ancora in elaborazione dopo {attesa_max} s (stato '{stato}'): controllare sulla Pagina")
    return stato


def pubblica_reel_facebook(video, descrizione, page_id, token, versione="v21.0", ai=False):
    """Pubblica un Reel sulla Pagina Facebook (3 passi: avvio, caricamento, pubblicazione).
    `ai`: dichiara che il contenuto e' generato con l'IA (la voce del podcast). Restituisce
    l'id del video, o None se qualcosa non va (errore nel log). Mai eccezioni."""
    try:
        durata = _durata_video(video)
        if durata is not None and not FB_REEL_MIN_S <= durata <= FB_REEL_MAX_S:
            log.warning(f"Facebook: Reel di {durata:.0f} s fuori dai limiti ({FB_REEL_MIN_S:.0f}-"
                        f"{FB_REEL_MAX_S:.0f} s) - non pubblicato")
            return None
        base = f"https://graph.facebook.com/{versione}/{page_id}/video_reels"
        avvio = _chiama("POST", base, {"upload_phase": "start", "access_token": token})
        video_id = avvio["video_id"]
        _carica_video(video_id, video, token, versione,
                      url=avvio.get("upload_url") or f"https://rupload.facebook.com/video-upload/{video_id}")
        campi = {"upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED",
                 "description": descrizione, "access_token": token}
        if ai:
            campi["is_ai_generated"] = "true"
        _chiama("POST", base, campi)
        _attendi_video_facebook(video_id, token, versione)
        log.info(f"Facebook: Reel pubblicato -> {video_id}")
        return video_id
    except Exception as e:
        log.error(f"Facebook: Reel non pubblicato ({e})")
        return None


def _reel_facebook(video, didascalia, cfg, dry_run, nome, ai=False):
    """Lo stesso video del Reel di Instagram, anche su Facebook (FB_REEL = True). Non nelle prove
    «solo Instagram». Mai eccezioni. Id, 'dry-run' o None."""
    try:
        if not getattr(cfg, "FB_REEL", False) or getattr(cfg, "SOLO_INSTAGRAM", False):
            return None
        testo = descrizione_reel_facebook(didascalia, cfg)
        if dry_run:
            with open(os.path.join(cfg.IG_DIR, f"descrizione-reel-facebook-{nome}.txt"), "w", encoding="utf-8") as f:
                f.write(testo + "\n")
            log.info(f"Facebook (prova a vuoto): Reel {nome}, stesso video di Instagram; descrizione in {cfg.IG_DIR}/")
            return "dry-run"
        page, token = getattr(cfg, "FB_PAGE_ID", ""), getattr(cfg, "FB_PAGE_TOKEN", "")
        if not page or not token:
            log.warning("Facebook: FB_PAGE_ID o FB_PAGE_TOKEN mancanti - Reel non pubblicato")
            return None
        return pubblica_reel_facebook(video, testo, page, token, getattr(cfg, "FB_API_VERSION", "v21.0"), ai)
    except Exception as e:
        log.error(f"Facebook: Reel non pubblicato ({e})")
        return None


def _reel_youtube(video, didascalia, cfg, dry_run, nome, ai=False, shorts=True):
    """Lo stesso video anche su YouTube (youtube.py; Short per i Reel, video normale per il podcast
    completo). `nome`: 'schede', 'podcast' o 'completo' (titoli in cfg.YT_TITOLI). Non nelle prove
    «solo Instagram». Mai eccezioni. Id, 'dry-run' o None."""
    try:
        if not getattr(cfg, "YT_ABILITATO", False) or getattr(cfg, "SOLO_INSTAGRAM", False):
            return None
        base = (getattr(cfg, "YT_TITOLI", {}) or {}).get(nome)
        if not base:
            return None
        titolo = f"{base} del {datetime.now(ZoneInfo('Europe/Rome')):%d/%m/%Y}"
        testo = descrizione_reel_facebook(didascalia, cfg)
        if ai:
            testo += "\n\nVoce generata con intelligenza artificiale."
        if dry_run:
            with open(os.path.join(cfg.IG_DIR, f"descrizione-youtube-{nome}.txt"), "w", encoding="utf-8") as f:
                f.write(titolo + "\n\n" + testo + "\n")
            log.info(f"YouTube (prova a vuoto): {nome}, stesso video di Instagram; titolo e descrizione in {cfg.IG_DIR}/")
            return "dry-run"
        import youtube
        if not youtube.configurato():
            return None
        return youtube.pubblica_video(video, titolo, testo, getattr(cfg, "YT_PRIVACY", "public"),
                                      getattr(cfg, "YT_TAGS", None), getattr(cfg, "YT_CATEGORIA", "27"),
                                      sintetico=ai, shorts=shorts)
    except Exception as e:
        log.error(f"YouTube: video non pubblicato ({e})")
        return None


def _linkedin(video, didascalia, cfg, dry_run):
    """Il podcast completo anche sul profilo LinkedIn (linkedin.py). Non nelle prove «solo
    Instagram». Mai eccezioni. Id del post, 'dry-run' o None."""
    try:
        if not getattr(cfg, "LI_ABILITATO", False) or getattr(cfg, "SOLO_INSTAGRAM", False):
            return None
        base = (getattr(cfg, "YT_TITOLI", {}) or {}).get("completo") or getattr(cfg, "PODCAST_TITOLO", "Podcast")
        titolo = f"{base} del {datetime.now(ZoneInfo('Europe/Rome')):%d/%m/%Y}"
        testo = descrizione_reel_facebook(didascalia, cfg) + "\n\nVoce generata con intelligenza artificiale."
        if dry_run:
            with open(os.path.join(cfg.IG_DIR, "testo-linkedin.txt"), "w", encoding="utf-8") as f:
                f.write(titolo + "\n\n" + testo + "\n")
            log.info(f"LinkedIn (prova a vuoto): podcast completo; titolo e testo in {cfg.IG_DIR}/")
            return "dry-run"
        import linkedin
        if not linkedin.configurato():
            return None
        return linkedin.pubblica_video(video, titolo, testo)
    except Exception as e:
        log.error(f"LinkedIn: video non pubblicato ({e})")
        return None


def _reel_x(video, didascalia, cfg, dry_run):
    """Il Reel delle schede anche su X (X_REEL = True, chiavi X_*): vedi x_social.py. Mai eccezioni."""
    try:
        import x_social
        return x_social.pubblica_reel(video, didascalia, cfg, dry_run)
    except Exception as e:
        log.error(f"X: post non pubblicato ({e})")
        return None


# ─────────────────────────── punto d'ingresso unico ───────────────────────────

def token_instagram(cfg):
    """Token della Pagina per Instagram: IG_PAGE_TOKEN se c'e' (cosi' FB_PAGE_TOKEN, dei post
    Facebook, non si tocca), altrimenti FB_PAGE_TOKEN."""
    return getattr(cfg, "IG_PAGE_TOKEN", "") or getattr(cfg, "FB_PAGE_TOKEN", "")


def configurato(cfg):
    """True se ci sono IG_USER_ID, FB_PAGE_ID e un token: solo allora si pubblica davvero."""
    return bool(getattr(cfg, "IG_ABILITATO", True) and getattr(cfg, "IG_USER_ID", "")
                and getattr(cfg, "FB_PAGE_ID", "") and token_instagram(cfg))


def html_locandina_invito(locandina_b64, mime, invito, sotto, sfondo, accento):
    """Diapositiva 4:5 per il Reel: l'invito in testa (con una riga sotto), la locandina intera sotto."""
    return (f'<html><body style="margin:0;width:{LARGHEZZA}px;height:{ALTEZZA}px;background:{sfondo};'
            'overflow:hidden;display:flex;flex-direction:column;align-items:center">'
            f'<div style="background:{accento};height:12px;width:100%;flex:none"></div>'
            '<div style="height:176px;flex:none;display:flex;flex-direction:column;justify-content:center;'
            'align-items:center;gap:8px;text-align:center">'
            '<div style="font-family:Georgia,serif;font-size:37px;font-weight:700;color:#fff;'
            f'line-height:1.15;padding:0 40px">{html.escape(invito)}</div>'
            + (f'<div style="font-family:monospace;font-size:24px;color:#d8d8d8;letter-spacing:1px">'
               f'{html.escape(sotto)}</div>' if sotto else "")
            + '</div>'
            f'<img src="data:{mime};base64,{locandina_b64}" '
            'style="height:1090px;flex:none;border-radius:4px"></body></html>')


def diapositive_reel(file, voci, cfg, cartella):
    """Le diapositive del Reel: quelle del carosello, ma con la scritta d'invito in testa alle
    locandine se `REEL_INVITO_LOCANDINA` e' impostato. Una locandina che non si compone resta
    com'e'. Il carosello non cambia. `file` e `voci` hanno lo stesso ordine e la stessa lunghezza."""
    invito = (getattr(cfg, "REEL_INVITO_LOCANDINA", "") or "").strip()
    if not invito or len(file) != len(voci) or not any(t == "locandina" for _, _, t in voci):
        return list(file)
    sotto = getattr(cfg, "REEL_INVITO_SOTTO", "Date, sede e iscrizioni nella newsletter")
    risultato = list(file)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            pagina = browser.new_page(viewport={"width": LARGHEZZA, "height": ALTEZZA}, device_scale_factor=1)
            for k, (src, _, tipo) in enumerate(voci):
                if tipo != "locandina" or not src or not os.path.exists(src):
                    continue
                try:
                    mime = mimetypes.guess_type(src)[0] or "image/png"
                    with open(src, "rb") as f:
                        b64 = base64.b64encode(f.read()).decode("ascii")
                    pagina.set_content(html_locandina_invito(
                        b64, mime, invito, sotto, getattr(cfg, "COLOR_DARK", "#1a1a1a"),
                        getattr(cfg, "COLOR_ACCENT", "#c41e3a")), wait_until="load")
                    dest = os.path.join(cartella, f"reel-locandina-{k + 1:02d}.jpg")
                    pagina.screenshot(path=dest, type="jpeg", quality=92)
                    risultato[k] = dest
                except Exception as e:
                    log.warning(f"Instagram: invito sulla locandina {os.path.basename(src)} non aggiunto ({e})")
            browser.close()
    except Exception as e:
        log.warning(f"Instagram: inviti sulle locandine del Reel non aggiunti ({e})")
    return risultato


def con_credito_musica(didascalia, cfg, chiave_file="IG_MUSICA", chiave_credito="IG_MUSICA_CREDITO"):
    """La didascalia con in fondo il credito della musica (licenze CC BY: l'autore va citato), se il
    file della musica esiste e il credito e' impostato; altrimenti la didascalia com'e'."""
    musica = getattr(cfg, chiave_file, None)
    credito = (getattr(cfg, chiave_credito, "") or "").strip()
    if not credito or not musica or not os.path.exists(musica):
        return didascalia
    return f"{(didascalia or '').rstrip()}\n\n{credito}"


def _fa(cfg, cosa):
    """True se in questa corsa si pubblica `cosa`. cfg.SOLO_REEL (un insieme fra 'carosello',
    'ig_schede', 'fb_schede', 'x', 'yt_schede', 'ig_podcast', 'fb_podcast', 'yt_podcast', 'yt_completo', 'li_podcast') limita la corsa a quelle voci: serve a
    ripubblicare solo cio' che e' fallito (ripubblica.py). Vuoto o assente: tutto."""
    solo = getattr(cfg, "SOLO_REEL", None)
    return not solo or cosa in solo


def _reel_schede(file, tipi, parole, didascalia, cfg, dry_run):
    """Reel con le stesse diapositive del carosello. Mai eccezioni. Restituisce id, 'dry-run' o None."""
    try:
        if not getattr(cfg, "IG_REEL_SCHEDE", True):
            return None
        if not (_fa(cfg, "ig_schede") or _fa(cfg, "fb_schede") or _fa(cfg, "x") or _fa(cfg, "yt_schede")):
            return None
        dest = os.path.join(cfg.IG_DIR, "reel-schede.mp4")
        didascalia = con_credito_musica(didascalia, cfg)
        crea_reel(file, durate_reel(tipi, parole), dest, getattr(cfg, "COLOR_DARK", "#1a1a1a"),
                  getattr(cfg, "IG_MUSICA", None))
        if tipi and tipi[0] == "auguri":
            auguri_gif.apri_video(dest, cfg)
        mb = os.path.getsize(dest) / 1e6
        if dry_run:
            log.info(f"Instagram (prova a vuoto): Reel delle schede {mb:.1f} MB in {dest}")
            _reel_facebook(dest, didascalia, cfg, dry_run, "schede")
            _reel_x(dest, didascalia, cfg, dry_run)
            _reel_youtube(dest, didascalia, cfg, dry_run, "schede")
            return "dry-run"
        log.info(f"Instagram: Reel delle schede pronto ({mb:.1f} MB)")
        ig = fb = None
        if _fa(cfg, "ig_schede"):
            ig = pubblica_reel(dest, didascalia, cfg.IG_USER_ID, token_instagram(cfg),
                               getattr(cfg, "FB_API_VERSION", "v21.0"), riserva=_github_disponibile())
        if _fa(cfg, "fb_schede"):
            fb = _reel_facebook(dest, didascalia, cfg, dry_run, "schede")
        if _fa(cfg, "ig_schede"):
            ig = ig or _reel_instagram_da_github(dest, didascalia, cfg) or _reel_instagram_da_facebook(fb, didascalia, cfg)
        if _fa(cfg, "x"):
            _reel_x(dest, didascalia, cfg, dry_run)
        if _fa(cfg, "yt_schede"):
            _reel_youtube(dest, didascalia, cfg, dry_run, "schede")
        return ig
    except Exception as e:
        log.error(f"Instagram: Reel delle schede non creato ({e})")
        return None


def pubblica(voci, didascalia, cfg, dry_run=False, parole=None):
    """voci: [(percorso, sfondo, tipo)] come in `limita_diapositive`. Prepara le diapositive e le
    pubblica come carosello e come Reel (o, in prova a vuoto, le salva in cfg.IG_DIR con la
    didascalia). `parole`: parole di ogni scheda, per la durata nel Reel. Mai eccezioni.
    Restituisce l'id del carosello, 'dry-run' oppure None."""
    try:
        if not getattr(cfg, "IG_ABILITATO", True):
            return None
        voci = limita_diapositive(con_auguri(voci, cfg) if voci else voci)
        if not voci:
            log.info("Instagram: niente da pubblicare")
            return None
        if not dry_run and not configurato(cfg):
            log.warning("Instagram: IG_USER_ID, FB_PAGE_ID o token (IG_PAGE_TOKEN / FB_PAGE_TOKEN) "
                        "mancanti - non pubblico")
            return None
        file = prepara_diapositive([(p, s) for p, s, _ in voci], cfg.IG_DIR)
        if not file:
            log.warning("Instagram: nessuna diapositiva pronta - non pubblico")
            return None
        versione = getattr(cfg, "FB_API_VERSION", "v21.0")
        if not _fa(cfg, "carosello"):
            post = None
            log.info("Instagram: carosello non ripubblicato (solo i Reel)")
        elif dry_run:
            with open(os.path.join(cfg.IG_DIR, "didascalia.txt"), "w", encoding="utf-8") as f:
                f.write(taglia_didascalia(didascalia) + "\n")
            log.info(f"Instagram (prova a vuoto): {len(file)} diapositive e didascalia in {cfg.IG_DIR}/")
            post = "dry-run"
        else:
            post = pubblica_carosello(file, didascalia, cfg.IG_USER_ID, cfg.FB_PAGE_ID,
                                      token_instagram(cfg), versione)
        # Se qualche diapositiva e' stata saltata nella conversione, i tipi non coincidono:
        # in quel caso il Reel usa durate di scheda per tutte (meglio di nessun Reel).
        tipi = [t for _, _, t in voci]
        file_reel = file
        if len(tipi) != len(file):
            tipi = ["scheda"] * len(file)
        else:
            file_reel = diapositive_reel(file, voci, cfg, cfg.IG_DIR)
        _reel_schede(file_reel, tipi, parole, didascalia, cfg, dry_run)
        return post
    except Exception as e:
        log.error(f"Instagram: errore inatteso ({e})")
        return None


def pubblica_reel_podcast(mp4, sezioni, didascalia, cfg, dry_run=False, saluti=None):
    """Reel del podcast: su Instagram il podcast INTERO in 9:16 (IG_PODCAST_INTERO=False torna
    all'estratto), su Facebook e negli Short di YouTube l'estratto di 60-90 s; se YouTube e' attivo,
    anche il podcast completo come video normale. Mai eccezioni. Id di Instagram, 'dry-run' o None."""
    try:
        if mp4 and os.path.exists(mp4) and _fa(cfg, "yt_completo") and getattr(cfg, "YT_PODCAST_COMPLETO", True):
            os.makedirs(cfg.IG_DIR, exist_ok=True)
            _reel_youtube(mp4, didascalia, cfg, dry_run, "completo", ai=True, shorts=False)
        if mp4 and os.path.exists(mp4) and _fa(cfg, "li_podcast"):
            os.makedirs(cfg.IG_DIR, exist_ok=True)
            _linkedin(mp4, didascalia, cfg, dry_run)
        if not getattr(cfg, "IG_ABILITATO", True) or not getattr(cfg, "IG_REEL_PODCAST", True):
            return None
        fb_si = _fa(cfg, "fb_podcast") and getattr(cfg, "FB_REEL_PODCAST", True)
        yt_si = _fa(cfg, "yt_podcast")
        if not (_fa(cfg, "ig_podcast") or fb_si or yt_si):
            return None
        if not mp4 or not os.path.exists(mp4):
            log.info("Instagram: nessun video del podcast, niente Reel del podcast")
            return None
        if not dry_run and not configurato(cfg):
            return None
        os.makedirs(cfg.IG_DIR, exist_ok=True)
        ig_dest, ig_testo = None, didascalia
        if _fa(cfg, "ig_podcast") and getattr(cfg, "IG_PODCAST_INTERO", True):
            try:
                ig_dest, dur_i = crea_podcast_verticale(mp4, os.path.join(cfg.IG_DIR, "reel-podcast-intero.mp4"),
                                                        getattr(cfg, "COLOR_DARK", "#1a1a1a"))
                ig_testo = didascalia_intera(didascalia, cfg)
                log.info(f"Instagram: Reel del podcast intero pronto ({dur_i:.0f} s, "
                         f"{os.path.getsize(ig_dest) / 1e6:.1f} MB)")
            except Exception as e:
                log.warning(f"Instagram: podcast intero non preparato ({e}): su Instagram va l'estratto")
        dest = None
        if ig_dest is None or fb_si or yt_si:       # l'estratto: Facebook, YouTube, o Instagram di riserva
            dest, durata = crea_estratto_podcast(mp4, os.path.join(cfg.IG_DIR, "reel-podcast.mp4"), sezioni,
                                                 getattr(cfg, "IG_LOGHI", None),
                                                 getattr(cfg, "COLOR_DARK", "#1a1a1a"), saluti)
            log.info(f"Estratto del podcast pronto ({durata:.0f} s, {os.path.getsize(dest) / 1e6:.1f} MB)")
        intero = ig_dest is not None
        if not intero:
            ig_dest = dest
        if dry_run:
            with open(os.path.join(cfg.IG_DIR, "didascalia-podcast.txt"), "w", encoding="utf-8") as f:
                f.write(taglia_didascalia(ig_testo) + "\n")
            log.info(f"Instagram (prova a vuoto): Reel del podcast in {ig_dest}")
            if fb_si:
                _reel_facebook(dest, didascalia, cfg, dry_run, "podcast", ai=True)
            if yt_si:
                _reel_youtube(dest, didascalia, cfg, dry_run, "podcast", ai=True)
            return "dry-run"
        ig = fb = None
        da_github = intero and _github_disponibile()     # il podcast intero parte da GitHub
        if _fa(cfg, "ig_podcast"):
            if da_github:
                ig = _reel_instagram_da_github(ig_dest, ig_testo, cfg, prima=True)
            if not ig:
                ig = pubblica_reel(ig_dest, ig_testo, cfg.IG_USER_ID, token_instagram(cfg),
                                   getattr(cfg, "FB_API_VERSION", "v21.0"),
                                   riserva=_github_disponibile() and not da_github)
        if fb_si:
            fb = _reel_facebook(dest, didascalia, cfg, dry_run, "podcast", ai=True)  # la voce e' sintetica
        if _fa(cfg, "ig_podcast") and not ig:
            if not da_github:       # altrimenti GitHub e' gia' stato provato per primo
                ig = _reel_instagram_da_github(ig_dest, ig_testo, cfg)
            if not ig and fb:       # ultima strada: il video di Facebook, che e' l'estratto
                ig = _reel_instagram_da_facebook(fb, didascalia, cfg)
        if yt_si:
            _reel_youtube(dest, didascalia, cfg, dry_run, "podcast", ai=True)
        return ig
    except Exception as e:
        log.error(f"Instagram: Reel del podcast non creato ({e})")
        return None
