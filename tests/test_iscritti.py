"""Iscrizione EM: scarico degli iscritti dal Worker, unione ai fissi, import iniziale, prova del Worker."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADICE)
sys.path.insert(0, os.path.join(RADICE, "worker"))
import iscritti  # noqa: E402
import prepara_import  # noqa: E402


class Risposta:
    def __init__(self, dati):
        self._b = json.dumps(dati).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(codice):
    return urllib.error.HTTPError("http://w", codice, "x", {}, io.BytesIO(b""))


class Scarico(unittest.TestCase):
    def test_elenco_pulito_e_richiesta_con_token(self):
        visto = {}

        def finto(req, timeout=0):
            visto["url"], visto["auth"], visto["ua"] = req.full_url, req.get_header("Authorization"), req.get_header("User-agent")
            return Risposta({"count": 5, "emails": ["B@x.it", "a@x.it", "b@x.it", "non-valida", " c@x.it "]})
        with mock.patch("urllib.request.urlopen", finto):
            r = iscritti.scarica_iscritti("https://w.example/", "tok")
        self.assertEqual(r, ["b@x.it", "a@x.it", "c@x.it"])
        self.assertEqual(visto["url"], "https://w.example/export")
        self.assertEqual(visto["auth"], "Bearer tok")
        self.assertIn("EM-Weekly-Digest", visto["ua"])

    def test_riprova_su_errore_di_rete_poi_riesce(self):
        chiamate = []

        def finto(req, timeout=0):
            chiamate.append(1)
            if len(chiamate) < 3:
                raise urllib.error.URLError("giu'")
            return Risposta({"emails": ["a@x.it"]})
        with mock.patch("urllib.request.urlopen", finto), mock.patch("time.sleep"):
            self.assertEqual(iscritti.scarica_iscritti("https://w", "t"), ["a@x.it"])
        self.assertEqual(len(chiamate), 3)

    def test_token_sbagliato_non_si_riprova(self):
        chiamate = []

        def finto(req, timeout=0):
            chiamate.append(1)
            raise http_error(401)
        with mock.patch("urllib.request.urlopen", finto), mock.patch("time.sleep"):
            with self.assertRaises(iscritti.IscrittiNonDisponibili):
                iscritti.scarica_iscritti("https://w", "t")
        self.assertEqual(len(chiamate), 1)

    def test_risposta_senza_elenco(self):
        with mock.patch("urllib.request.urlopen", lambda req, timeout=0: Risposta({"x": 1})), mock.patch("time.sleep"):
            with self.assertRaises(iscritti.IscrittiNonDisponibili):
                iscritti.scarica_iscritti("https://w", "t")

    def test_senza_indirizzo_o_token(self):
        with self.assertRaises(iscritti.IscrittiNonDisponibili):
            iscritti.scarica_iscritti("", "t")
        with self.assertRaises(iscritti.IscrittiNonDisponibili):
            iscritti.scarica_iscritti("https://w", "")


class Unione(unittest.TestCase):
    AMB = {"ISCRITTI_URL": "https://w", "ISCRITTI_TOKEN": "t"}

    def test_iscrizione_spenta_solo_i_fissi(self):
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("non va chiamato")):
            self.assertEqual(iscritti.destinatari_completi(["a@x.it"], {}), ["a@x.it"])

    def test_unione_senza_doppioni_maiuscole_ignorate(self):
        with mock.patch("urllib.request.urlopen", lambda req, timeout=0: Risposta({"emails": ["a@x.it", "n1@x.it", "n2@x.it"]})):
            r = iscritti.destinatari_completi(["A@x.it", "f2@x.it"], self.AMB)
        self.assertEqual(r, ["A@x.it", "f2@x.it", "n1@x.it", "n2@x.it"])

    def test_scarico_fallito_solo_i_fissi_e_un_error_nel_log(self):
        with mock.patch("urllib.request.urlopen", side_effect=http_error(500)), mock.patch("time.sleep"):
            with self.assertLogs("iscritti", level="ERROR") as cm:
                r = iscritti.destinatari_completi(["a@x.it"], self.AMB)
        self.assertEqual(r, ["a@x.it"])
        self.assertTrue(any("Iscritti non scaricati" in m for m in cm.output))

    def test_il_log_non_contiene_indirizzi(self):
        with mock.patch("urllib.request.urlopen", lambda req, timeout=0: Risposta({"emails": ["segreto@x.it"]})):
            with self.assertLogs("iscritti", level="INFO") as cm:
                iscritti.destinatari_completi(["fisso@x.it"], self.AMB)
        testo = "\n".join(cm.output)
        self.assertNotIn("segreto@x.it", testo)
        self.assertNotIn("fisso@x.it", testo)
        self.assertIn("1 fissi + 1 iscritti", testo)


class Importazione(unittest.TestCase):
    def test_lettura_con_separatori_vari_e_scarti(self):
        ok, scartati = prepara_import.leggi("A@x.it, b@x.it;\nA@X.IT  non-valida\tc@x.it")
        self.assertEqual(ok, ["a@x.it", "b@x.it", "c@x.it"])
        self.assertEqual(scartati, 1)

    def test_righe_per_il_kv(self):
        righe = prepara_import.righe_kv(["a@x.it"])
        self.assertEqual(righe[0]["key"], "e:a@x.it")
        self.assertEqual(righe[0]["value"], "1")
        self.assertRegex(righe[0]["metadata"]["t"], r"^\d{4}-\d\d-\d\dT")

    def test_main_scrive_il_file_e_non_stampa_indirizzi(self):
        with tempfile.TemporaryDirectory() as d:
            elenco = os.path.join(d, "iscritti.txt")
            with open(elenco, "w") as f:
                f.write("mario@x.it\nluisa@x.it")
            vecchia = os.getcwd()
            os.chdir(d)
            try:
                with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                    self.assertEqual(prepara_import.main(["x", elenco]), 0)
                with open("kv-bulk.json") as f:
                    self.assertEqual(len(json.load(f)), 2)
            finally:
                os.chdir(vecchia)
        self.assertNotIn("mario", out.getvalue())
        self.assertIn("2 indirizzi", out.getvalue())

    def test_file_vuoto(self):
        with tempfile.TemporaryDirectory() as d:
            elenco = os.path.join(d, "v.txt")
            open(elenco, "w").close()
            self.assertEqual(prepara_import.main(["x", elenco]), 1)


class ProvaDelWorker(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "serve node")
    def test_node_test(self):
        r = subprocess.run(["node", "--test", os.path.join(RADICE, "worker", "worker.test.mjs")],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-500:])


class Pagina(unittest.TestCase):
    def test_pagina_e_worker_coerenti(self):
        with open(os.path.join(RADICE, "index.html"), encoding="utf-8") as f:
            html = f.read()
        with open(os.path.join(RADICE, "worker", "wrangler.toml"), encoding="utf-8") as f:
            toml = f.read()
        nome = [r.split('"')[1] for r in toml.splitlines() if r.startswith("name =")][0]
        self.assertIn(f"https://{nome}.areacriticaprontosoccorso.workers.dev", html)
        self.assertNotIn("subscribers.json", html)
        self.assertIn("EM Weekly Digest", html)
        self.assertNotIn("NIV", html)


if __name__ == "__main__":
    unittest.main()
