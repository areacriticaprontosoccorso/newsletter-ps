"""Invio con l'API di Gmail (gmail_api.py) e script di autorizzazione (gmail_autorizza.py).
Nessuna chiamata di rete vera: le risposte di Google sono simulate. Valori finti generati a caso."""
import base64
import hashlib
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
import uuid
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from unittest import mock

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADICE)
import gmail_api as ga  # noqa: E402
import gmail_autorizza as au  # noqa: E402


def _ambiente():
    return {nome: uuid.uuid4().hex for nome in ga.VARIABILI}


def _messaggio():
    msg = MIMEMultipart("mixed")
    msg["Subject"] = "Oggetto"
    msg["From"] = "Digest <areacriticaprontosoccorso@gmail.com>"
    msg["To"] = "areacriticaprontosoccorso@gmail.com"
    msg["Bcc"] = "vecchio@example.org"
    msg.attach(MIMEText("ciao", "plain", "utf-8"))
    return msg


class FintaRete:
    """Sostituisce gmail_api._http: registra le chiamate e risponde con la lista data."""

    def __init__(self, *risposte):
        self.risposte = list(risposte)
        self.chiamate = []

    def __call__(self, metodo, url, intestazioni=None, dati=None, timeout=120):
        self.chiamate.append({"metodo": metodo, "url": url, "intestazioni": intestazioni or {}, "dati": dati})
        r = self.risposte.pop(0)
        if isinstance(r, Exception):
            raise r
        return 200, json.dumps(r)


TOKEN_OK = {"access_token": "tok-" + uuid.uuid4().hex, "scope": ga.SCOPE_INVIO + " openid"}


class Configurazione(unittest.TestCase):
    def test_configurato_solo_con_tutte_e_tre(self):
        amb = _ambiente()
        with mock.patch.dict(os.environ, amb):
            self.assertTrue(ga.configurato())
        for manca in ga.VARIABILI:
            parziale = {k: v for k, v in amb.items() if k != manca}
            with self.subTest(manca=manca), mock.patch.dict(os.environ, parziale, clear=True):
                self.assertFalse(ga.configurato())

    def test_senza_credenziali_non_chiama_la_rete_e_dice_cosa_manca(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(ga, "_http") as rete, \
                self.assertLogs("gmail_api", level="ERROR") as reg:
            self.assertFalse(ga.invia(_messaggio(), ["a@example.org"]))
        rete.assert_not_called()
        self.assertIn("GMAIL_OAUTH_REFRESH_TOKEN", " ".join(reg.output))


class Invio(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, _ambiente())
        p.start()
        self.addCleanup(p.stop)
        s = mock.patch.object(ga.time, "sleep")
        self.pausa = s.start()
        self.addCleanup(s.stop)

    def _invia(self, *risposte, destinatari=("a@example.org", "b@example.org"), msg=None):
        rete = FintaRete(*risposte)
        with mock.patch.object(ga, "_http", rete):
            ok = ga.invia(msg or _messaggio(), list(destinatari))
        return ok, rete

    def test_invio_riuscito(self):
        ok, rete = self._invia(TOKEN_OK, {"id": "m1"})
        self.assertTrue(ok)
        token, invio = rete.chiamate
        self.assertEqual(token["url"], ga.URL_TOKEN)
        campi = urllib.parse.parse_qs(token["dati"].decode())
        self.assertEqual(campi["grant_type"], ["refresh_token"])
        self.assertEqual(invio["url"], ga.URL_INVIA)
        self.assertEqual(invio["intestazioni"]["Authorization"], "Bearer " + TOKEN_OK["access_token"])
        self.assertEqual(invio["intestazioni"]["Content-Type"], "message/rfc822")

    def test_i_destinatari_vanno_in_bcc_e_il_vecchio_bcc_sparisce(self):
        _, rete = self._invia(TOKEN_OK, {"id": "m1"})
        testo = rete.chiamate[1]["dati"].decode()
        self.assertIn("Bcc: a@example.org, b@example.org", testo)
        self.assertNotIn("vecchio@example.org", testo)
        self.assertEqual(testo.count("Bcc:"), 1)

    def test_il_messaggio_passato_non_viene_modificato(self):
        msg = _messaggio()
        self._invia(TOKEN_OK, {"id": "m1"}, msg=msg)
        self.assertEqual(msg["Bcc"], "vecchio@example.org")

    def test_riprova_su_503_e_poi_riesce(self):
        ok, rete = self._invia(TOKEN_OK, ga.ErroreGmail("HTTP 503: giu'", 503), {"id": "m1"})
        self.assertTrue(ok)
        self.assertEqual(len(rete.chiamate), 3)
        self.pausa.assert_called_once_with(ga.PAUSA_S)

    def test_riprova_se_la_rete_non_risponde(self):
        ok, _ = self._invia(TOKEN_OK, ga.ErroreGmail("rete: timeout"), {"id": "m1"})
        self.assertTrue(ok)

    def test_non_riprova_su_errore_del_client(self):
        with self.assertLogs("gmail_api", level="ERROR") as reg:
            ok, rete = self._invia(TOKEN_OK, ga.ErroreGmail("HTTP 400: richiesta errata", 400))
        self.assertFalse(ok)
        self.assertEqual(len(rete.chiamate), 2)
        self.pausa.assert_not_called()
        self.assertIn("richiesta errata", " ".join(reg.output))

    def test_dopo_tutti_i_tentativi_restituisce_false(self):
        with self.assertLogs("gmail_api", level="ERROR"):
            ok, rete = self._invia(TOKEN_OK, *[ga.ErroreGmail("HTTP 503: giu'", 503)] * ga.TENTATIVI)
        self.assertFalse(ok)
        self.assertEqual(len(rete.chiamate), 1 + ga.TENTATIVI)

    def test_token_revocato_dice_come_rimediare(self):
        errore = ga.ErroreGmail('HTTP 400: invalid_grant: Token has been expired or revoked.', 400)
        with self.assertLogs("gmail_api", level="ERROR") as reg:
            ok, rete = self._invia(errore)
        self.assertFalse(ok)
        self.assertEqual(len(rete.chiamate), 1)
        self.assertIn("gmail_autorizza.py", " ".join(reg.output))

    def test_token_senza_ambito_di_invio_e_rifiutato(self):
        with self.assertLogs("gmail_api", level="ERROR") as reg:
            ok, rete = self._invia({"access_token": "x", "scope": "openid"})
        self.assertFalse(ok)
        self.assertEqual(len(rete.chiamate), 1)
        self.assertIn("gmail.send", " ".join(reg.output))

    def test_troppi_destinatari_senza_toccare_la_rete(self):
        troppi = [f"u{i}@example.org" for i in range(ga.MAX_DESTINATARI + 1)]
        with mock.patch.object(ga, "_http") as rete, self.assertLogs("gmail_api", level="ERROR"):
            self.assertFalse(ga.invia(_messaggio(), troppi))
        rete.assert_not_called()

    def test_nessun_destinatario(self):
        with mock.patch.object(ga, "_http") as rete, self.assertLogs("gmail_api", level="ERROR"):
            self.assertFalse(ga.invia(_messaggio(), ["", "  ", None]))
        rete.assert_not_called()

    def test_non_solleva_mai(self):
        with mock.patch.object(ga, "_http", side_effect=ValueError("boom")), \
                self.assertLogs("gmail_api", level="ERROR") as reg:
            self.assertFalse(ga.invia(_messaggio(), ["a@example.org"]))
        self.assertIn("boom", " ".join(reg.output))

    def test_regge_un_allegato_grande(self):
        msg = _messaggio()
        from email.mime.base import MIMEBase
        from email import encoders
        parte = MIMEBase("video", "mp4")
        parte.set_payload(os.urandom(3_000_000))
        encoders.encode_base64(parte)
        msg.attach(parte)
        ok, rete = self._invia(TOKEN_OK, {"id": "m1"}, msg=msg)
        self.assertTrue(ok)
        self.assertGreater(len(rete.chiamate[1]["dati"]), 3_000_000)


class Account(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, _ambiente())
        p.start()
        self.addCleanup(p.stop)

    def test_legge_l_indirizzo_che_spedisce(self):
        rete = FintaRete(TOKEN_OK, {"email": "areacriticaprontosoccorso@gmail.com"})
        with mock.patch.object(ga, "_http", rete):
            self.assertEqual(ga.account(), "areacriticaprontosoccorso@gmail.com")
        self.assertEqual(rete.chiamate[1]["url"], ga.URL_UTENTE)

    def test_none_se_non_riesce(self):
        with mock.patch.object(ga, "_http", FintaRete(ga.ErroreGmail("HTTP 403: no", 403))), \
                self.assertLogs("gmail_api", level="WARNING"):
            self.assertIsNone(ga.account("t"))

    def test_motivo_degli_errori_di_google(self):
        self.assertIn("quotaExceeded", ga._motivo(json.dumps(
            {"error": {"message": "Quota", "errors": [{"reason": "quotaExceeded"}]}})))
        self.assertIn("invalid_grant", ga._motivo(json.dumps(
            {"error": "invalid_grant", "error_description": "Token revoked"})))
        self.assertEqual(ga._motivo("non json"), "non json")


class RigaDiComando(unittest.TestCase):
    def test_senza_variabili_esce_con_errore(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(ga._main([]), 1)

    def test_prova_manda_una_mail(self):
        # controllo: token + account; poi invia(): di nuovo token + invio
        rete = FintaRete(TOKEN_OK, {"email": "areacriticaprontosoccorso@gmail.com"}, TOKEN_OK, {"id": "m1"})
        with mock.patch.dict(os.environ, _ambiente()), mock.patch.object(ga, "_http", rete):
            self.assertEqual(ga._main(["--prova", "me@example.org"]), 0)
        self.assertIn("Bcc: me@example.org", rete.chiamate[-1]["dati"].decode())


class Autorizzazione(unittest.TestCase):
    def _json(self, contenuto):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(contenuto, f)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_legge_il_client_desktop(self):
        cid, csec = uuid.uuid4().hex, uuid.uuid4().hex
        percorso = self._json({"installed": {"client_id": cid, "client_secret": csec}})
        self.assertEqual(au.leggi_client(percorso), (cid, csec))

    def test_rifiuta_un_client_di_tipo_web(self):
        percorso = self._json({"web": {"client_id": "x", "client_secret": "y"}})
        with self.assertRaisesRegex(ValueError, "App desktop"):
            au.leggi_client(percorso)

    def test_pkce_challenge_e_lo_sha256_del_verifier(self):
        verifier, challenge = au.crea_pkce()
        atteso = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(challenge, atteso)
        self.assertGreaterEqual(len(verifier), 43)

    def test_url_di_autorizzazione(self):
        url = au.url_autorizzazione("cid", "http://127.0.0.1:5555", "st", "ch", "me@example.org")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["access_type"], ["offline"])
        self.assertEqual(q["prompt"], ["consent"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(q["login_hint"], ["me@example.org"])
        self.assertIn("gmail.send", q["scope"][0])
        self.assertNotIn("gmail.readonly", q["scope"][0])        # niente lettura della posta

    def _server_con_browser(self, query):
        server = http.server.HTTPServer(("127.0.0.1", 0), au._Gestore)
        self.addCleanup(server.server_close)

        def browser():
            for percorso in ("/favicon.ico", "/?" + query):
                urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{percorso}", timeout=5).read()
        threading.Thread(target=browser, daemon=True).start()
        return server

    def test_cattura_il_codice_ignorando_la_favicon(self):
        server = self._server_con_browser("code=abc123&state=giusto")
        self.assertEqual(au.attendi_codice(server, "giusto", timeout=10), "abc123")

    def test_state_diverso_e_rifiutato(self):
        server = self._server_con_browser("code=abc123&state=altro")
        with self.assertRaises(PermissionError):
            au.attendi_codice(server, "giusto", timeout=10)

    def test_accesso_negato(self):
        server = self._server_con_browser("error=access_denied&state=giusto")
        with self.assertRaisesRegex(PermissionError, "access_denied"):
            au.attendi_codice(server, "giusto", timeout=10)

    def test_tempo_scaduto(self):
        server = http.server.HTTPServer(("127.0.0.1", 0), au._Gestore)
        self.addCleanup(server.server_close)
        with self.assertRaises(TimeoutError):
            au.attendi_codice(server, "x", timeout=0.2)

    def test_scambio_del_codice(self):
        with mock.patch.object(au, "_post", return_value={"refresh_token": "r"}) as post:
            au.scambia_codice("cid", "csec", "cod", "http://127.0.0.1:1", "ver")
        url, campi = post.call_args[0]
        self.assertEqual(url, au.URL_TOKEN)
        self.assertEqual(campi["grant_type"], "authorization_code")
        self.assertEqual(campi["code_verifier"], "ver")

    def _esegui(self, account, refresh="r-" + uuid.uuid4().hex):
        percorso = self._json({"installed": {"client_id": "cid", "client_secret": uuid.uuid4().hex}})
        token = {"access_token": "a", "refresh_token": refresh} if refresh else {"access_token": "a"}
        with mock.patch.object(au.webbrowser, "open"), \
                mock.patch.object(au, "attendi_codice", return_value="cod"), \
                mock.patch.object(au, "scambia_codice", return_value=token), \
                mock.patch.object(au, "email_dell_account", return_value=account), \
                mock.patch("builtins.print") as stampa:
            esito = au.main([percorso])
        return esito, "\n".join(str(c.args[0]) for c in stampa.call_args_list if c.args), refresh

    def test_account_giusto_stampa_i_tre_secret(self):
        esito, uscita, refresh = self._esegui(au.MITTENTE_PREDEFINITO)
        self.assertEqual(esito, 0)
        for nome in ga.VARIABILI:
            self.assertIn(nome, uscita)
        self.assertIn(refresh, uscita)

    def test_account_sbagliato_non_stampa_nulla_di_segreto(self):
        esito, uscita, refresh = self._esegui("altro@example.org")
        self.assertEqual(esito, 1)
        self.assertNotIn(refresh, uscita)
        self.assertIn("altro@example.org", uscita)

    def test_senza_refresh_token_spiega_come_fare(self):
        esito, uscita, _ = self._esegui(au.MITTENTE_PREDEFINITO, refresh=None)
        self.assertEqual(esito, 1)
        self.assertIn("permissions", uscita)


if __name__ == "__main__":
    unittest.main()
