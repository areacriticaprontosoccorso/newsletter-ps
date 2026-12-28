"""Auguri una tantum (ora: Capodanno 2027): mail agli iscritti di EM, POCUS e NIV, Facebook e Instagram.
Il repository e' pubblico: nei log solo conteggi, mai indirizzi."""
import ast, base64, json, logging, os, re, subprocess, sys, time, urllib.request
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OGGETTO = "Buon 2027 dalla Medicina d'Emergenza-Urgenza"
GIF = "capodanno.gif"
ALT, EMOJI = "Buon 2027", "\U0001F386"
TESTO = ["Cari colleghi e amici,",
         "grazie per continuare a leggerci e ascoltarci. A Voi e alle Vostre famiglie, "
         "i nostri auguri di un sereno e felice 2027.",
         "Un augurio speciale a chi è di turno."]
FIRMA = ["L'équipe della Medicina d'Emergenza-Urgenza", "Ospedale San Giovanni Bosco, Torino"]
RAW = "https://raw.githubusercontent.com/areacriticaprontosoccorso/{}/main/{}"
BLOCCO = 90
EMAIL = re.compile(r"^[^@\s,<>]+@[^@\s,<>]+\.[^@\s,<>]+$")


def scarica(repo, nome):
    with urllib.request.urlopen(RAW.format(repo, nome), timeout=60) as r:
        return r.read().decode("utf-8")


def fissi(sorgente):
    """Indirizzi fissi scritti negli script (DESTINATARI_FISSI o `fisso`)."""
    for n in ast.walk(ast.parse(sorgente)):
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("DESTINATARI_FISSI", "fisso"):
            v = ast.literal_eval(n.value)
            return [v] if isinstance(v, str) else list(v)
    raise RuntimeError("indirizzi fissi non trovati")


def unisci(*liste):
    visti = {}
    for lista in liste:
        for e in lista:
            e = e.strip()
            if EMAIL.match(e):
                visti.setdefault(e.lower(), e)
    return list(visti.values())


def destinatari():
    em = (os.environ.get("DESTINATARI", "") + "," + os.environ.get("DESTINATARI_EXTRA", "")).split(",")
    liste = {"EM": unisci(em)}
    for nome, repo, script in (("POCUS", "newsletter-pocus", "newsletter_pocus.py"),
                               ("NIV", "Newsletter-NIV", "newsletter_NIV.py")):
        iscritti = [s.get("email", "") for s in json.loads(scarica(repo, "subscribers.json"))]
        liste[nome] = unisci(fissi(scarica(repo, script)), iscritti)
    for nome, lista in liste.items():
        if not lista:
            sys.exit(f"Lista {nome} vuota: non invio nulla")
        print(f"{nome}: {len(lista)}")
    tutti = unisci(*liste.values())
    print(f"Totale senza doppioni: {len(tutti)}")
    return tutti


def corpo_html(img_src):
    p = "".join(f'<p style="margin:0 0 14px">{t}</p>' for t in TESTO)
    return ('<div style="max-width:640px;margin:auto;font-family:Arial,sans-serif;font-size:16px;'
            'line-height:1.5;color:#1d2b4f">'
            f'<img src="{img_src}" alt="{ALT}" style="width:100%;height:auto;display:block">'
            f'<div style="padding:20px 8px">{p}<p style="margin:20px 0 0"><b>{FIRMA[0]}</b><br>{FIRMA[1]}</p>'
            '</div></div>')


def messaggio(mittente, bcc):
    msg = MIMEMultipart("related")
    msg["Subject"], msg["From"], msg["To"] = OGGETTO, f"Medicina d'Emergenza-Urgenza <{mittente}>", mittente
    msg["Bcc"] = ", ".join(bcc)
    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText("\n\n".join(TESTO + ["\n".join(FIRMA)]), "plain", "utf-8"))
    alt.attach(MIMEText(corpo_html("cid:auguri"), "html", "utf-8"))
    msg.attach(alt)
    img = MIMEImage(Path(__file__).with_name(GIF).read_bytes(), _subtype="gif")
    img.add_header("Content-ID", "<auguri>")
    img.add_header("Content-Disposition", "inline", filename="buon_2027.gif")
    msg.attach(img)
    return msg


def crea_video(dest, larghezza, altezza):
    """La GIF (16:9) in MP4 di 12 secondi, intera su un fondo sfocato del formato richiesto."""
    filtro = (f"[0:v]split[a][b];[a]scale={larghezza}:{altezza}:force_original_aspect_ratio=increase,"
              f"crop={larghezza}:{altezza},gblur=sigma=30,eq=brightness=-0.1[s];"
              f"[b]scale={larghezza}:-2:flags=lanczos[g];[s][g]overlay=(W-w)/2:(H-h)/2,fps=30,format=yuv420p[v]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ignore_loop", "0",
                    "-i", str(Path(__file__).with_name(GIF)),
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-filter_complex", filtro,
                    "-map", "[v]", "-map", "1:a", "-t", "12", "-c:v", "libx264", "-c:a", "aac",
                    "-movflags", "+faststart", dest], check=True)


def social(canali, invio):
    """Facebook (video sulla Pagina) e Instagram (Reel), con i secret della newsletter EM."""
    import instagram
    pagina, token = os.environ.get("FB_PAGE_ID", ""), os.environ.get("FB_PAGE_TOKEN", "")
    ig, ig_token = os.environ.get("IG_USER_ID", "").strip(), os.environ.get("IG_PAGE_TOKEN", "").strip() or token
    crea_video("auguri_facebook.mp4", 1280, 720)
    crea_video("auguri_instagram.mp4", 1080, 1920)
    testo = "\n\n".join([OGGETTO + " " + EMOJI, *TESTO[1:], "\n".join(FIRMA)])
    base = "https://graph.facebook.com/v21.0"
    ok = True
    if "facebook" in canali:
        nome = instagram._chiama("GET", f"{base}/{pagina}", {"fields": "name", "access_token": token})["name"]
        print(f"Pagina Facebook: {nome}")
        if invio:
            instagram._chiama("POST", f"https://graph-video.facebook.com/v21.0/{pagina}/videos",
                              {"description": testo, "access_token": token},
                              file_path="auguri_facebook.mp4", timeout=300)
            print("Facebook: video pubblicato")
    if "instagram" in canali:
        nome = instagram._chiama("GET", f"{base}/{ig}", {"fields": "username", "access_token": ig_token})["username"]
        print(f"Account Instagram: {nome}")
        if invio:
            ok = bool(instagram.pubblica_reel("auguri_instagram.mp4", testo, ig, ig_token))
            print("Instagram: Reel pubblicato" if ok else "Instagram: Reel NON pubblicato")
    return ok


def mail(invio):
    mittente = os.environ["GMAIL_USER"]
    tutti = destinatari()
    if not invio:
        tutti = [os.environ.get("AVVISI_EMAIL") or mittente]
        print("PROVA: invio solo all'indirizzo degli avvisi")

    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    t = json.loads(os.environ["GMAIL_TOKEN"])
    creds = Credentials(**{k: t[k] for k in ("token", "refresh_token", "token_uri",
                                             "client_id", "client_secret", "scopes")})
    service = build("gmail", "v1", credentials=creds)
    blocchi = [tutti[i:i + BLOCCO] for i in range(0, len(tutti), BLOCCO)]
    primo = int(os.environ.get("DA_BLOCCO") or 1)
    for n, blocco in enumerate(blocchi[primo - 1:], primo):
        raw = base64.urlsafe_b64encode(messaggio(mittente, blocco).as_bytes()).decode()
        try:
            from googleapiclient.http import MediaInMemoryUpload
            media = MediaInMemoryUpload(base64.urlsafe_b64decode(raw), mimetype="message/rfc822")
            service.users().messages().send(userId="me", body={}, media_body=media).execute()
        except Exception as e:
            sys.exit(f"Errore al blocco {n}/{len(blocchi)} ({type(e).__name__}): "
                     f"controllare la posta inviata, poi rilanciare con da_blocco={n}")
        print(f"Blocco {n}/{len(blocchi)} inviato ({len(blocco)} destinatari)")
        time.sleep(5)


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    invio = os.environ.get("MODALITA") == "invio"
    scelta = os.environ.get("CANALI") or "tutti"
    canali = ("mail", "facebook", "instagram") if scelta == "tutti" else (scelta,)
    errori = []
    if "mail" in canali:
        try:
            mail(invio)
        except (Exception, SystemExit) as e:
            print(f"Mail: {e if isinstance(e, SystemExit) else type(e).__name__}")
            errori.append("mail")
    for c in ("facebook", "instagram"):
        if c in canali:
            try:
                if not social((c,), invio):
                    errori.append(c)
            except Exception as e:
                print(f"{c}: {str(e)[:300]}")
                errori.append(c)
    if errori:
        sys.exit("Non riusciti: " + ", ".join(errori))


if __name__ == "__main__":
    main()
