"""La GIF degli auguri nelle uscite del periodo (config.AUGURI_GIF): modulo identico in EM, POCUS e NIV.

  - prima immagine del carosello di Instagram (ferma, con la scritta) e apertura del Reel delle schede;
  - primi AUGURI_GIF_SEC secondi del video del podcast, sopra la copertina e durante la sigla: durata,
    voce e sottotitoli non si spostano;
  - animazione sul canale Telegram prima della newsletter (POCUS e NIV).
Nella mail la GIF e' un'immagine presa dal repository (build_html di ogni newsletter).

Fuori dal periodo AUGURI_GIF e' "" e qui non succede nulla. Mai eccezioni: se qualcosa non va,
l'uscita prosegue senza GIF, con un avviso nel log.
"""
import logging
import os
import subprocess

log = logging.getLogger(__name__)

# Immagine intera in larghezza, su un fondo dello stesso formato del video fatto con la GIF sfocata.
FILTRO = ("split[a][b];[a]scale={l}:{a}:force_original_aspect_ratio=increase,crop={l}:{a},"
          "boxblur=30:3,eq=brightness=-0.08[s];[b]scale={l}:-2:flags=lanczos[g];"
          "[s][g]overlay=(W-w)/2:(H-h)/2,setsar=1")


def file_gif(cfg):
    """Il file della GIF di oggi, o None fuori dal periodo (o se il file manca)."""
    nome = getattr(cfg, "AUGURI_GIF", "")
    if not nome:
        return None
    f = os.path.join(os.path.dirname(os.path.abspath(__file__)), nome)
    if os.path.exists(f):
        return f
    log.warning(f"Auguri: manca {nome}, l'uscita prosegue senza GIF")
    return None


def _ffmpeg(*args):
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise RuntimeError((e.stderr or b"").decode("utf-8", "replace")[-300:] or "ffmpeg") from None


def immagine(cfg, dest, larghezza=1080, altezza=1350):
    """Il fotogramma con la scritta, nel formato richiesto (PNG). Percorso o None."""
    gif = file_gif(cfg)
    if not gif:
        return None
    try:
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        _ffmpeg("-ss", str(getattr(cfg, "AUGURI_GIF_FERMO", 2.0)), "-i", gif, "-vf",
                FILTRO.format(l=larghezza, a=altezza), "-frames:v", "1", dest)
        return dest if os.path.exists(dest) else None
    except Exception as e:
        log.warning(f"Auguri: immagine non generata ({e})")
        return None


def apri_video(mp4, cfg):
    """Mette la GIF animata sui primi secondi di `mp4` (stesso file, stessa durata, audio intatto).
    True se fatto; in caso di errore il video resta com'era."""
    gif = file_gif(cfg)
    if not gif or not mp4 or not os.path.exists(mp4):
        return False
    tmp = mp4 + ".auguri.mp4"
    try:
        l, a = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "csv=p=0:s=x", mp4], check=True, capture_output=True, text=True).stdout.strip().split("x")[:2]
        sec = float(getattr(cfg, "AUGURI_GIF_SEC", 3))
        _ffmpeg("-i", mp4, "-ignore_loop", "0", "-t", f"{sec:.2f}", "-i", gif, "-filter_complex",
                f"[1:v]{FILTRO.format(l=l, a=a)},scale=out_range=tv:out_color_matrix=bt709,format=yuv420p[g];"
                f"[0:v][g]overlay=0:0:eof_action=pass:enable='lt(t,{sec:.2f})',format=yuv420p[v]",
                "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-profile:v", "high", "-c:a", "copy", "-movflags", "+faststart", tmp)
        os.replace(tmp, mp4)
        log.info(f"Auguri: GIF in apertura di {os.path.basename(mp4)}")
        return True
    except Exception as e:
        log.warning(f"Auguri: GIF non aggiunta a {os.path.basename(mp4)} ({e})")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def invia_telegram(token, chat_id, cfg):
    """La GIF animata sul canale, prima dell'intestazione. True se inviata."""
    gif = file_gif(cfg)
    if not gif or not token or not chat_id:
        return False
    try:
        import telegram_podcast
        telegram_podcast._invia(token, "sendAnimation", {"chat_id": chat_id}, "animation", gif, "image/gif")
        log.info("Telegram: GIF degli auguri inviata")
        return True
    except Exception as e:
        log.warning(f"Telegram: GIF degli auguri non inviata ({str(e)[:160]})")
        return False
