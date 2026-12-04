"""
Invio della newsletter con l'API di Gmail (OAuth), al posto dell'SMTP con la password app.

PREPARATO MA NON ATTIVO: nessuna newsletter lo importa ancora. Serve se Google continua a chiudere
il login SMTP dai server di GitHub (o se si vuole spedire da un altro account, come
areacriticaprontosoccorso@gmail.com). Solo libreria standard, nessuna dipendenza da installare.

Come funziona
  - OAuth con un refresh token che non scade (a patto che la schermata di consenso del progetto
    Google sia in «Produzione»: in «Test» scade dopo 7 giorni). Ambito minimo: gmail.send, cioe'
    solo INVIARE, mai leggere la posta. Si aggiunge userinfo.email per verificare l'account.
  - Il messaggio e' lo stesso MIME che oggi va all'SMTP; i destinatari entrano nell'intestazione
    Bcc (Gmail la toglie prima di consegnare, nessuno vede gli altri).
  - Caricamento «media» (endpoint /upload, message/rfc822): regge anche il video del podcast
    (il campo JSON 'raw' arriva solo a pochi MB).

Secret (tre, ottenuti con gmail_autorizza.py):

    GMAIL_OAUTH_CLIENT_ID, GMAIL_OAUTH_CLIENT_SECRET, GMAIL_OAUTH_REFRESH_TOKEN

Non toccano GMAIL_TOKEN (il JSON che usa la newsletter EM) ne' GMAIL_APP_PASSWORD (SMTP).

Limiti da conoscere
  - un account @gmail.com spedisce al massimo ~500 destinatari al giorno e 500 per messaggio: con
    128-220 iscritti a corsa va bene, ma un rinvio lo stesso giorno li somma;
  - il mittente e' l'account che ha autorizzato (Gmail riscrive il From): la casella cambia per gli
    iscritti, e all'inizio le mail possono finire in spam finche' il nuovo mittente non e' noto;
  - se cambia la password dell'account, Google revoca i token con ambiti Gmail: va rifatto
    gmail_autorizza.py (l'errore e' «invalid_grant» e il log lo dice).

Come si integrera' (da fare, non fatto): in invia_email, dopo aver costruito il messaggio,
    if gmail_api.configurato():
        if gmail_api.invia(msg, destinatari): return True      # altrimenti prosegue con l'SMTP
e i tre secret nel workflow. Mai eccezioni: un errore finisce nel log (ERROR), la funzione
restituisce False.

Prova da riga di comando (con i tre secret nell'ambiente):
    python gmail_api.py                      # controlla il token e stampa l'account che spedisce
    python gmail_api.py --prova a@b.it       # manda una mail di prova a quell'indirizzo

Copia identica nei tre repo (newsletter-ps, newsletter-pocus, Newsletter-NIV).
"""
import copy
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("gmail_api")

URL_TOKEN = "https://oauth2.googleapis.com/token"
URL_INVIA = "https://gmail.googleapis.com/upload/gmail/v1/users/me/messages/send?uploadType=media"
URL_UTENTE = "https://openidconnect.googleapis.com/v1/userinfo"
SCOPE_INVIO = "https://www.googleapis.com/auth/gmail.send"
VARIABILI = ("GMAIL_OAUTH_CLIENT_ID", "GMAIL_OAUTH_CLIENT_SECRET", "GMAIL_OAUTH_REFRESH_TOKEN")
MAX_DESTINATARI = 500           # tetto di Gmail per un account @gmail.com (per messaggio e al giorno)
TENTATIVI = 3
PAUSA_S = 30


class ErroreGmail(RuntimeError):
    """Errore dell'API o della rete. `codice` e' il codice HTTP (None se la rete non risponde)."""

    def __init__(self, messaggio, codice=None):
        super().__init__(messaggio)
        self.codice = codice

    @property
    def ripetibile(self):
        return self.codice is None or self.codice in (429, 500, 502, 503, 504)


def configurato():
    return all(os.environ.get(k, "").strip() for k in VARIABILI)


def _http(metodo, url, intestazioni=None, dati=None, timeout=120):
    """(codice, corpo come testo). Solleva ErroreGmail con il motivo dato da Google."""
    req = urllib.request.Request(url, data=dati, method=metodo, headers=intestazioni or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        corpo = e.read().decode("utf-8", "replace")
        raise ErroreGmail(f"HTTP {e.code}: {_motivo(corpo)}", e.code) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise ErroreGmail(f"rete: {getattr(e, 'reason', e)}") from None


def _motivo(corpo):
    """Il messaggio di errore di Google in poche parole (con il 'reason' se c'e')."""
    try:
        dati = json.loads(corpo)
        e = dati.get("error", {})
        if isinstance(e, str):
            return f"{e}: {dati.get('error_description', '')}"[:300]
        motivi = ",".join(x.get("reason", "") for x in e.get("errors", []) if x.get("reason"))
        return f"{e.get('message', '')} [{motivi}]"[:300]
    except Exception:
        return corpo[:300]


def _access_token():
    """Scambia il refresh token con un access token (valido ~1 ora)."""
    corpo = urllib.parse.urlencode({
        "client_id": os.environ["GMAIL_OAUTH_CLIENT_ID"].strip(),
        "client_secret": os.environ["GMAIL_OAUTH_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ["GMAIL_OAUTH_REFRESH_TOKEN"].strip(),
        "grant_type": "refresh_token",
    }).encode()
    try:
        _, r = _http("POST", URL_TOKEN, {"Content-Type": "application/x-www-form-urlencoded"}, corpo, 30)
    except ErroreGmail as e:
        if "invalid_grant" in str(e):
            raise ErroreGmail("il token di Gmail non vale piu' (revocato, per esempio dopo un cambio "
                              "password, o scaduto se la schermata di consenso e' in «Test»): rifare "
                              "gmail_autorizza.py e aggiornare GMAIL_OAUTH_REFRESH_TOKEN", 400) from None
        raise
    dati = json.loads(r)
    if SCOPE_INVIO not in dati.get("scope", SCOPE_INVIO):
        raise ErroreGmail("il token non ha l'ambito gmail.send: rifare gmail_autorizza.py", 403)
    return dati["access_token"]


def account(token=None):
    """L'indirizzo che spedisce (serve l'ambito userinfo.email). None se non si riesce a leggerlo."""
    try:
        token = token or _access_token()
        _, r = _http("GET", URL_UTENTE, {"Authorization": f"Bearer {token}"}, None, 30)
        return json.loads(r).get("email")
    except Exception as e:
        log.warning(f"Account Gmail non leggibile: {e}")
        return None


def invia(msg, destinatari, tentativi=TENTATIVI, pausa=PAUSA_S):
    """Spedisce `msg` (email.message.Message gia' costruito: oggetto, From, corpo, allegati) ai
    `destinatari` in Bcc. True se Gmail l'ha accettata. Il messaggio passato non viene modificato."""
    try:
        if not configurato():
            log.error("Invio via API di Gmail impossibile: mancano " + ", ".join(
                k for k in VARIABILI if not os.environ.get(k, "").strip()))
            return False
        destinatari = [d.strip() for d in destinatari or [] if d and d.strip()]
        if not destinatari:
            log.error("Invio via API di Gmail: nessun destinatario")
            return False
        if len(destinatari) > MAX_DESTINATARI:
            log.error(f"Invio via API di Gmail: {len(destinatari)} destinatari, il tetto di Gmail e' "
                      f"{MAX_DESTINATARI} (per messaggio e al giorno)")
            return False
        copia = copy.deepcopy(msg)
        del copia["Bcc"]
        copia["Bcc"] = ", ".join(destinatari)
        dati = copia.as_bytes()
        mb = len(dati) / 1e6

        token = _access_token()
        intestazioni = {"Authorization": f"Bearer {token}", "Content-Type": "message/rfc822"}
        for n in range(1, tentativi + 1):
            try:
                _, r = _http("POST", URL_INVIA, intestazioni, dati, 300)
                log.info(f"Email inviata via API di Gmail a {len(destinatari)} destinatari (Bcc), "
                         f"{mb:.1f} MB, id {json.loads(r).get('id', '?')}")
                return True
            except ErroreGmail as e:
                if not e.ripetibile or n == tentativi:
                    raise
                log.warning(f"Invio via API di Gmail (tentativo {n}/{tentativi}): {e} - riprovo tra {pausa} s")
                time.sleep(pausa)
    except ErroreGmail as e:
        log.error(f"Invio via API di Gmail fallito: {e}")
    except Exception as e:
        log.error(f"Invio via API di Gmail fallito: {type(e).__name__}: {e}")
    return False


def _main(argv):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    if not configurato():
        print("Mancano le variabili d'ambiente: " + ", ".join(VARIABILI))
        return 1
    try:
        token = _access_token()
    except ErroreGmail as e:
        print(f"Token non valido: {e}")
        return 1
    print(f"Token valido. Spedisce come: {account(token) or '(indirizzo non leggibile)'}")
    if len(argv) == 2 and argv[0] == "--prova":
        from email.mime.text import MIMEText
        msg = MIMEText("Prova dell'invio via API di Gmail: se leggi questa mail, funziona.", "plain", "utf-8")
        msg["Subject"] = "Prova invio via API di Gmail"
        msg["To"] = argv[1]
        return 0 if invia(msg, [argv[1]]) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
