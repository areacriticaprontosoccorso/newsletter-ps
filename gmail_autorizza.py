"""
Ottiene il refresh token per spedire con l'API di Gmail (da eseguire UNA VOLTA, sul tuo computer,
non in GitHub). Solo libreria standard: basta Python, niente da installare.

Prima, nella Google Cloud Console (va bene lo stesso progetto di YouTube/Gmail di EM):
  1. «API e servizi» -> «Libreria» -> abilita «Gmail API»;
  2. «Schermata consenso OAuth»: stato «In produzione» (in «Test» il token scade dopo 7 giorni).
     Non serve la verifica di Google: l'app resta «non verificata» e al primo accesso si sceglie
     «Avanzate» -> «Vai a ... (non sicura)»; e' normale, l'app e' tua;
  3. «Credenziali» -> «Crea credenziali» -> «ID client OAuth» -> tipo «App desktop»; scarica il JSON
     (se hai gia' quello usato per YouTube, va bene lo stesso).

Poi, sul computer:
    python gmail_autorizza.py client_secret.json
    python gmail_autorizza.py client_secret.json altro.indirizzo@gmail.com    # mittente diverso

Si apre il browser: accedi con l'account che DEVE spedire (di default
areacriticaprontosoccorso@gmail.com) e consenti «Inviare email a tuo nome». Lo script controlla
che l'account sia quello atteso (altrimenti si ferma senza stampare nulla) e stampa i tre valori da
salvare come secret del repository (Settings -> Secrets and variables -> Actions):
GMAIL_OAUTH_CLIENT_ID, GMAIL_OAUTH_CLIENT_SECRET, GMAIL_OAUTH_REFRESH_TOKEN.
Se la scheda del browser non si apre, copia l'indirizzo stampato nel terminale.

Se Google non restituisce il refresh token, revoca l'accesso dell'app da
https://myaccount.google.com/permissions e rifai la procedura.

Copia identica nei tre repo.
"""
import base64
import hashlib
import http.server
import json
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

MITTENTE_PREDEFINITO = "areacriticaprontosoccorso@gmail.com"
SCOPE = ("https://www.googleapis.com/auth/gmail.send "
         "https://www.googleapis.com/auth/userinfo.email openid")
URL_AUTORIZZA = "https://accounts.google.com/o/oauth2/v2/auth"
URL_TOKEN = "https://oauth2.googleapis.com/token"
URL_UTENTE = "https://openidconnect.googleapis.com/v1/userinfo"


def leggi_client(percorso):
    """(client_id, client_secret) dal JSON scaricato dalla Cloud Console (tipo «App desktop»)."""
    with open(percorso, encoding="utf-8") as f:
        dati = json.load(f)
    c = dati.get("installed")
    if not c:
        raise ValueError("il JSON non e' di tipo «App desktop» (manca la chiave 'installed'): "
                         "crea un ID client OAuth di tipo «App desktop»")
    return c["client_id"], c["client_secret"]


def crea_pkce():
    """(verifier, challenge) per PKCE: il codice di autorizzazione non basta a chi lo intercetta."""
    verifier = secrets.token_urlsafe(64)
    sha = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(sha).rstrip(b"=").decode("ascii")


def url_autorizzazione(client_id, redirect, stato, challenge, mittente=None):
    parametri = {
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": stato,
        "code_challenge": challenge, "code_challenge_method": "S256",
    }
    if mittente:
        parametri["login_hint"] = mittente
    return URL_AUTORIZZA + "?" + urllib.parse.urlencode(parametri)


class _Gestore(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if "code" in q or "error" in q:
            self.server.risultato = {k: v[0] for k, v in q.items()}
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("<p>Fatto: puoi chiudere questa scheda e tornare al terminale.</p>"
                         .encode("utf-8"))

    def log_message(self, *args):       # niente righe di log nel terminale
        pass


def attendi_codice(server, stato, timeout=300):
    """Aspetta il ritorno del browser (ignora richieste estranee, come l'icona della scheda).
    Restituisce il codice; solleva se negato, alterato o scaduto il tempo."""
    server.risultato = None
    fine = time.monotonic() + timeout
    while server.risultato is None:
        resto = fine - time.monotonic()
        if resto <= 0:
            raise TimeoutError("nessuna risposta dal browser entro il tempo concesso")
        server.timeout = resto
        server.handle_request()
    r = server.risultato
    if r.get("error"):
        raise PermissionError(f"autorizzazione negata: {r['error']}")
    if r.get("state") != stato:
        raise PermissionError("risposta non attesa dal browser (state diverso): riprova")
    return r["code"]


def _post(url, campi):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(campi).encode(), method="POST",
                                headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Google ha risposto {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from None


def scambia_codice(client_id, client_secret, codice, redirect, verifier):
    return _post(URL_TOKEN, {
        "client_id": client_id, "client_secret": client_secret, "code": codice,
        "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier})


def email_dell_account(access_token):
    req = urllib.request.Request(URL_UTENTE, headers={"Authorization": f"Bearer {access_token}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8")).get("email", "")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) not in (1, 2):
        print(__doc__)
        return 1
    mittente = (argv[1] if len(argv) == 2 else MITTENTE_PREDEFINITO).strip().lower()
    try:
        client_id, client_secret = leggi_client(argv[0])
    except (OSError, ValueError, KeyError) as e:
        print(f"File del client non valido: {e}")
        return 1

    server = http.server.HTTPServer(("127.0.0.1", 0), _Gestore)
    redirect = f"http://127.0.0.1:{server.server_port}"
    verifier, challenge = crea_pkce()
    stato = secrets.token_urlsafe(16)
    url = url_autorizzazione(client_id, redirect, stato, challenge, mittente)
    print(f"Accedi come {mittente} e consenti. Se il browser non si apre, vai a:\n\n{url}\n")
    webbrowser.open(url)
    try:
        codice = attendi_codice(server, stato)
        token = scambia_codice(client_id, client_secret, codice, redirect, verifier)
        if not token.get("refresh_token"):
            print("Google non ha restituito il refresh token: revoca l'accesso dell'app da "
                  "https://myaccount.google.com/permissions e rifai la procedura.")
            return 1
        account = email_dell_account(token["access_token"]).lower()
    except (TimeoutError, PermissionError, RuntimeError, OSError) as e:
        print(f"Non riuscito: {e}")
        return 1
    finally:
        server.server_close()
    if account != mittente:
        print(f"Hai acceduto come {account or '(sconosciuto)'}, ma il mittente atteso e' {mittente}: "
              "non stampo nulla. Rifai la procedura scegliendo l'account giusto.")
        return 1
    print(f"Account verificato: {account}\n\nSalva questi tre secret nel repository:\n")
    print(f"GMAIL_OAUTH_CLIENT_ID     = {client_id}")
    print(f"GMAIL_OAUTH_CLIENT_SECRET = {client_secret}")
    print(f"GMAIL_OAUTH_REFRESH_TOKEN = {token['refresh_token']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
