"""Ripubblicazione dei soli Reel falliti (ripubblica.py e cfg.SOLO_REEL in instagram.py)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADICE)
import instagram as ig  # noqa: E402
import ripubblica as rp  # noqa: E402


class Voci(unittest.TestCase):
    def test_predefinite_e_valide(self):
        self.assertEqual(rp.voci_da_ripubblicare(""), set(rp.PREDEFINITE.split(",")))
        self.assertNotIn("fb_podcast", rp.PREDEFINITE)
        self.assertEqual(rp.voci_da_ripubblicare("IG_schede, x"), {"ig_schede", "x"})

    def test_voce_sconosciuta(self):
        with self.assertRaises(ValueError):
            rp.voci_da_ripubblicare("ig_schede,mail")

    def test_fa(self):
        class C:
            pass
        self.assertTrue(ig._fa(C, "carosello"))                 # senza SOLO_REEL: tutto
        C.SOLO_REEL = {"ig_podcast"}
        self.assertTrue(ig._fa(C, "ig_podcast"))
        self.assertFalse(ig._fa(C, "carosello"))


class Esecuzione(unittest.TestCase):
    """main(): voci, firma di pubblica_instagram del repository e archivio della corsa."""

    def test_nome_workflow(self):
        with mock.patch.dict(os.environ, {"GITHUB_WORKFLOW_REF": "o/r/.github/workflows/newsletter_NIV.yml@refs/heads/main"}):
            self.assertEqual(rp.nome_workflow(), "newsletter_NIV.yml")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(rp.nome_workflow(), "newsletter.yml")

    def test_main_passa_voci_e_articoli(self):
        import inspect
        visto = {}

        def finto(*args, **kw):
            visto["args"], visto["voci"] = args, set(rp.cfg.SOLO_REEL)
        firma = inspect.signature(rp.nr.pubblica_instagram)
        finto.__signature__ = firma                  # main() sceglie gli argomenti dalla firma reale
        parametri = list(firma.parameters)
        with tempfile.TemporaryDirectory() as d:
            vecchia = os.getcwd()
            os.makedirs(os.path.join(d, "archivio"))
            with open(os.path.join(d, "archivio", "digest-s47-2026.json"), "w", encoding="utf-8") as f:
                json.dump({"settimana": 47, "anno": 2026, "wl": {"settimana": 47, "anno": 2026, "mese": "Novembre"},
                           "dry_run": False, "pubblicati": [{"pmid": "1"}]}, f)
            os.chdir(d)
            try:
                with mock.patch.dict(os.environ, {"RIPUBBLICA_COSA": "ig_schede"}), \
                        mock.patch.object(rp, "scarica", return_value=d), \
                        mock.patch.object(rp, "rimetti_file"), \
                        mock.patch.object(rp.nr, "pubblica_instagram", finto):
                    self.assertEqual(rp.main(), 0)
            finally:
                os.chdir(vecchia)
                rp.cfg.SOLO_REEL = None
        self.assertEqual(visto["voci"], {"ig_schede"})
        self.assertEqual(visto["args"][0], [{"pmid": "1"}])
        self.assertEqual(len(visto["args"]), 3 if "immagini" in parametri else 2)
        self.assertEqual(visto["args"][-1]["mese"], "Novembre")      # wl completo dall'archivio


class Corsa(unittest.TestCase):
    def test_solo_corse_vere_della_settimana(self):
        dati = {"dry_run": False, "settimana": 47, "anno": 2026, "pubblicati": [{"pmid": "1"}]}
        self.assertTrue(rp.corsa_valida(dati, 47))
        self.assertFalse(rp.corsa_valida(dati, 46))
        self.assertFalse(rp.corsa_valida(dict(dati, dry_run=True), 47))
        self.assertFalse(rp.corsa_valida(dict(dati, pubblicati=[]), 47))
        self.assertTrue(rp.corsa_valida(dati, None))             # run_id indicato: nessun vincolo

    def _artifact(self, base, rid, dry):
        d = os.path.join(base, rid, "digest-73", "archivio")
        os.makedirs(d)
        with open(os.path.join(d, "digest-s47-2026.json"), "w") as f:
            json.dump({"dry_run": dry, "settimana": 47, "anno": 2026, "pubblicati": [{"pmid": "1"}]}, f)

    def test_scarica_salta_le_prove_e_prende_la_corsa_vera(self):
        with tempfile.TemporaryDirectory() as base:
            def finto_gh(*args):
                if args[:2] == ("run", "list"):
                    return json.dumps([{"databaseId": 3}, {"databaseId": 2}, {"databaseId": 1}])
                rid = args[2]
                self._artifact(base, rid, dry=(rid == "3"))       # la piu' recente e' una prova
                return ""
            with mock.patch.object(rp, "_gh", side_effect=finto_gh), \
                    mock.patch.object(rp, "date") as d, \
                    mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "99"}):
                d.today.return_value.isocalendar.return_value = (2026, 47, 1)
                radice = rp.scarica(repo="o/r", base=base)
            self.assertEqual(radice, os.path.join(base, "2", "digest-73"))
            self.assertFalse(os.path.exists(os.path.join(base, "3")))   # la prova e' stata tolta

    def test_nessuna_corsa(self):
        with tempfile.TemporaryDirectory() as base, \
                mock.patch.object(rp, "_gh", return_value="[]"):
            with self.assertRaises(RuntimeError):
                rp.scarica(repo="o/r", base=base)

    def test_rimetti_file(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dest:
            for c in ("archivio", "immagini", "podcast", "instagram"):
                os.makedirs(os.path.join(src, c))
                open(os.path.join(src, c, "f"), "w").close()
            os.utime(os.path.join(src, "podcast", "f"), (0, 0))
            rp.rimetti_file(src, dest)
            self.assertTrue(os.path.exists(os.path.join(dest, "podcast", "f")))
            self.assertFalse(os.path.exists(os.path.join(dest, "instagram")))
            self.assertGreater(os.path.getmtime(os.path.join(dest, "podcast", "f")), 1e9)


class SoloEmail(unittest.TestCase):
    """Opzione 'rimanda_email': sceglie la corsa con la mail FALLITA, mai quella a cui e' arrivata."""

    def _artifact(self, base, rid, esito_mail):
        radice = os.path.join(base, rid, "digest-73")
        os.makedirs(os.path.join(radice, "archivio"))
        with open(os.path.join(radice, "archivio", "digest-s47-2026.json"), "w") as f:
            json.dump({"dry_run": False, "settimana": 47, "anno": 2026, "pubblicati": [{"pmid": "1"}]}, f)
        if esito_mail is not None:
            with open(os.path.join(radice, "newsletter.log"), "w") as f:
                f.write("=== Email: OK ===\nrighe dei test\n"          # righe di test piu' vecchie
                        + (f"=== Email: {esito_mail} ===\n"))

    def _scarica(self, base, corse, esiti, run_id=None):
        visti = []

        def finto_gh(*args):
            if args[:2] == ("run", "list"):
                visti.append(args)
                return json.dumps(corse)
            self._artifact(base, args[2], esiti[args[2]])
            return ""
        with mock.patch.object(rp, "_gh", side_effect=finto_gh), mock.patch.object(rp, "date") as d, \
                mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "99"}):
            d.today.return_value.isocalendar.return_value = (2026, 47, 1)
            return rp.scarica(run_id, repo="o/r", base=base, solo_email=True), visti[0] if visti else None

    def test_email_fallita_legge_l_ultima_riga(self):
        with tempfile.TemporaryDirectory() as d:
            for esito, atteso in (("FALLITO", True), ("OK", False)):
                self._artifact(d, esito, esito)
                self.assertEqual(rp.email_fallita(os.path.join(d, esito, "digest-73")), atteso)
            self._artifact(d, "x", None)
            self.assertIsNone(rp.email_fallita(os.path.join(d, "x", "digest-73")))

    def test_prende_la_corsa_rossa_con_la_mail_fallita(self):
        corse = [{"databaseId": 3, "conclusion": "success"}, {"databaseId": 2, "conclusion": "failure"},
                 {"databaseId": 1, "conclusion": "failure"}]
        with tempfile.TemporaryDirectory() as base:
            radice, richiesta = self._scarica(base, corse, {"3": "OK", "2": "FALLITO", "1": "FALLITO"})
            self.assertEqual(radice, os.path.join(base, "2", "digest-73"))
            self.assertNotIn("--status", richiesta)          # le corse rosse vanno incluse
            self.assertFalse(os.path.exists(os.path.join(base, "3")))

    def test_salta_le_corse_in_corso_e_annullate(self):
        corse = [{"databaseId": 5, "conclusion": ""}, {"databaseId": 4, "conclusion": "cancelled"},
                 {"databaseId": 2, "conclusion": "failure"}]
        with tempfile.TemporaryDirectory() as base:
            radice, _ = self._scarica(base, corse, {"2": "FALLITO"})
            self.assertEqual(radice, os.path.join(base, "2", "digest-73"))

    def test_se_la_mail_e_partita_non_rimanda(self):
        with tempfile.TemporaryDirectory() as base:
            with self.assertRaises(RuntimeError) as c:
                self._scarica(base, [{"databaseId": 3, "conclusion": "success"}], {"3": "OK"})
        self.assertIn("mail fallita", str(c.exception))

    def test_con_run_id_rimanda_comunque_ma_avvisa(self):
        with tempfile.TemporaryDirectory() as base:
            with self.assertLogs(rp.log, "WARNING") as lg:
                radice, _ = self._scarica(base, [], {"7": "OK"}, run_id="7")
            self.assertEqual(radice, os.path.join(base, "7", "digest-73"))
        self.assertTrue(any("GIA' PARTITA" in r for r in lg.output))


class PodcastEmail(unittest.TestCase):
    """Voce 'podcast_email': voce rifatta dal copione GIA' salvato (niente Claude), poi la mail."""

    ART = [{"pmid": "11"}, {"pmid": "22"}]
    WL = {"settimana": 49, "anno": 2026}

    def _repo(self, d, esito, digest_pubblicati="default"):
        """Cartella di lavoro con podcast/esito.json (e podcast/digest.json) come li lascia la corsa."""
        os.makedirs(os.path.join(d, "podcast"))
        if esito is not None:
            with open(os.path.join(d, "podcast", "esito.json"), "w", encoding="utf-8") as f:
                json.dump(esito, f)
        if digest_pubblicati is not None:
            with open(os.path.join(d, "podcast", "digest.json"), "w", encoding="utf-8") as f:
                json.dump({"pubblicati": self.ART if digest_pubblicati == "default" else digest_pubblicati}, f)

    def _cfg(self, d):
        return mock.patch.multiple(rp.cfg, PODCAST_ESITO=os.path.join(d, "podcast", "esito.json"),
                                   PODCAST_ARCHIVIO=os.path.join(d, "podcast", "digest.json"), create=True)

    def test_podcast_da_rifare(self):
        with tempfile.TemporaryDirectory() as d:
            for nome, esito, atteso in (("a", {"ok": False, "copione": ["x"]}, True),
                                        ("b", {"ok": True, "copione": ["x"]}, False),
                                        ("c", {"ok": False}, None), ("d", None, None)):
                self._repo(os.path.join(d, nome), esito)
                self.assertIs(rp.podcast_da_rifare(os.path.join(d, nome)), atteso, nome)

    def test_file_copione_formato_per_podcast_py(self):
        with tempfile.TemporaryDirectory() as d:
            self._repo(d, {"ok": False, "copione": ["testo uno", "testo due"], "apertura": "Buongiorno"})
            percorso = os.path.join(d, "copione.json")
            with self._cfg(d):
                self.assertEqual(rp.file_copione(self.ART, percorso), 2)
            with open(percorso, encoding="utf-8") as f:
                voci = json.load(f)
        self.assertEqual(voci, [{"pmid": "apertura", "testo": "Buongiorno"},
                                {"pmid": "11", "testo": "testo uno"}, {"pmid": "22", "testo": "testo due"}])

    def test_file_copione_usa_l_ordine_del_podcast(self):
        with tempfile.TemporaryDirectory() as d:
            self._repo(d, {"copione": ["uno", "due"]}, digest_pubblicati=[{"pmid": "22"}, {"pmid": "11"}])
            with self._cfg(d):
                rp.file_copione(self.ART, os.path.join(d, "c.json"))
            with open(os.path.join(d, "c.json"), encoding="utf-8") as f:
                self.assertEqual([v["pmid"] for v in json.load(f)], ["22", "11"])

    def test_file_copione_senza_apertura_e_senza_digest(self):
        with tempfile.TemporaryDirectory() as d:
            self._repo(d, {"copione": ["uno", "due"], "apertura": None}, digest_pubblicati=None)
            with self._cfg(d):
                rp.file_copione(self.ART, os.path.join(d, "c.json"))
            with open(os.path.join(d, "c.json"), encoding="utf-8") as f:
                self.assertEqual([v["pmid"] for v in json.load(f)], ["11", "22"])

    def test_file_copione_non_utilizzabile(self):
        for esito in ({"copione": []}, {"copione": ["solo uno"]}, None):
            with self.subTest(esito=esito), tempfile.TemporaryDirectory() as d:
                self._repo(d, esito)
                with self._cfg(d), self.assertRaises(ValueError):
                    rp.file_copione(self.ART, os.path.join(d, "c.json"))

    def _finto_nr(self, podcast, mail_ok=True, con_copione=True):
        chiamate = {"mail": 0, "copione": None}

        def genera(articoli, wl, copione_file=None):
            if copione_file:
                with open(copione_file, encoding="utf-8") as f:
                    chiamate["copione"] = json.load(f)
            return podcast

        def genera_vecchio(articoli, wl):          # repo senza il parametro: voce non disponibile
            return podcast

        def rinvia(articoli, wl):
            chiamate["mail"] += 1
            return mail_ok
        import types
        return types.SimpleNamespace(genera_podcast=genera if con_copione else genera_vecchio,
                                     rinvia_email=rinvia), chiamate

    def test_podcast_riuscito_rimanda_la_mail(self):
        nr, chiamate = self._finto_nr({"mp4": "x.mp4"})
        with tempfile.TemporaryDirectory() as d:
            self._repo(d, {"copione": ["uno", "due"], "apertura": "Ciao"})
            with self._cfg(d), mock.patch.object(rp, "nr", nr):
                self.assertEqual(rp.podcast_e_mail(self.ART, self.WL), 0)
        self.assertEqual(chiamate["mail"], 1)
        self.assertEqual(chiamate["copione"][1]["testo"], "uno")       # il copione salvato, non uno nuovo

    def test_voce_scartata_di_nuovo_nessuna_mail(self):
        nr, chiamate = self._finto_nr(None)
        with tempfile.TemporaryDirectory() as d:
            self._repo(d, {"copione": ["uno", "due"]})
            with self._cfg(d), mock.patch.object(rp, "nr", nr), self.assertLogs(rp.log, "ERROR") as lg:
                self.assertEqual(rp.podcast_e_mail(self.ART, self.WL), 1)
        self.assertEqual(chiamate["mail"], 0)
        self.assertTrue(any("NON e' stata rimandata" in r for r in lg.output))

    def test_mail_fallita_esito_1(self):
        nr, chiamate = self._finto_nr({"mp4": "x.mp4"}, mail_ok=False)
        with tempfile.TemporaryDirectory() as d:
            self._repo(d, {"copione": ["uno", "due"]})
            with self._cfg(d), mock.patch.object(rp, "nr", nr):
                self.assertEqual(rp.podcast_e_mail(self.ART, self.WL), 1)

    def test_copione_mancante_non_chiama_la_voce(self):
        nr, chiamate = self._finto_nr({"mp4": "x.mp4"})
        with tempfile.TemporaryDirectory() as d:
            self._repo(d, {"ok": False})
            with self._cfg(d), mock.patch.object(rp, "nr", nr), self.assertLogs(rp.log, "ERROR"), \
                    mock.patch.object(rp.cfg, "ANTHROPIC_API_KEY", ""):
                self.assertEqual(rp.podcast_e_mail(self.ART, self.WL), 1)
        self.assertEqual(chiamate["mail"], 0)

    def test_podcast_mai_partito_il_copione_lo_scrive_claude(self):
        for esito in (None, {"ok": False}):
            nr, chiamate = self._finto_nr({"mp4": "x.mp4"})
            with self.subTest(esito=esito), tempfile.TemporaryDirectory() as d:
                self._repo(d, esito)
                with self._cfg(d), mock.patch.object(rp, "nr", nr), \
                        mock.patch.object(rp.cfg, "ANTHROPIC_API_KEY", "k"):
                    self.assertEqual(rp.podcast_e_mail(self.ART, self.WL), 0)
            self.assertIsNone(chiamate["copione"])
            self.assertEqual(chiamate["mail"], 1)

    def test_copione_salvato_ma_sbagliato_non_chiama_claude(self):
        nr, chiamate = self._finto_nr({"mp4": "x.mp4"})
        with tempfile.TemporaryDirectory() as d:
            self._repo(d, {"copione": ["solo uno"]})
            with self._cfg(d), mock.patch.object(rp, "nr", nr), self.assertLogs(rp.log, "ERROR"), \
                    mock.patch.object(rp.cfg, "ANTHROPIC_API_KEY", "k"):
                self.assertEqual(rp.podcast_e_mail(self.ART, self.WL), 1)
        self.assertEqual(chiamate["mail"], 0)

    def test_repository_senza_la_voce(self):
        nr, chiamate = self._finto_nr({"mp4": "x.mp4"}, con_copione=False)
        with mock.patch.object(rp, "nr", nr), self.assertLogs(rp.log, "ERROR") as lg:
            self.assertEqual(rp.podcast_e_mail(self.ART, self.WL), 1)
        self.assertIn("non e' disponibile", " ".join(lg.output))
        self.assertEqual(chiamate["mail"], 0)

    def _artifact(self, base, rid, esito):
        radice = os.path.join(base, rid, "digest-73")
        os.makedirs(os.path.join(radice, "archivio"))
        os.makedirs(os.path.join(radice, "podcast"))
        with open(os.path.join(radice, "archivio", "digest-s47-2026.json"), "w") as f:
            json.dump({"dry_run": False, "settimana": 47, "anno": 2026, "pubblicati": [{"pmid": "1"}]}, f)
        if esito is not None:
            with open(os.path.join(radice, "podcast", "esito.json"), "w") as f:
                json.dump(esito, f)

    def _scarica(self, base, corse, esiti, run_id=None):
        def finto_gh(*args):
            if args[:2] == ("run", "list"):
                finto_gh.richiesta = args
                return json.dumps(corse)
            self._artifact(base, args[2], esiti[args[2]])
            return ""
        with mock.patch.object(rp, "_gh", side_effect=finto_gh), mock.patch.object(rp, "date") as d, \
                mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "99"}):
            d.today.return_value.isocalendar.return_value = (2026, 47, 1)
            return rp.scarica(run_id, repo="o/r", base=base, solo_podcast=True), getattr(finto_gh, "richiesta", None)

    def test_sceglie_la_corsa_con_il_podcast_da_rifare(self):
        corse = [{"databaseId": 5, "conclusion": "success"}, {"databaseId": 4, "conclusion": "success"},
                 {"databaseId": 3, "conclusion": "failure"}]
        esiti = {"5": {"ok": True, "copione": ["x"]}, "4": None, "3": {"ok": False, "copione": ["x"]}}
        with tempfile.TemporaryDirectory() as base:
            radice, richiesta = self._scarica(base, corse, esiti)
            self.assertEqual(radice, os.path.join(base, "3", "digest-73"))
            self.assertNotIn("--status", richiesta)           # anche le corse rosse
            self.assertFalse(os.path.exists(os.path.join(base, "5")))

    def test_se_il_podcast_e_riuscito_non_rifa(self):
        with tempfile.TemporaryDirectory() as base:
            with self.assertRaises(RuntimeError) as c:
                self._scarica(base, [{"databaseId": 5, "conclusion": "success"}],
                              {"5": {"ok": True, "copione": ["x"]}})
        self.assertIn("podcast da rifare", str(c.exception))

    def test_con_run_id_procede_ma_avvisa(self):
        with tempfile.TemporaryDirectory() as base:
            with self.assertLogs(rp.log, "WARNING") as lg:
                radice, _ = self._scarica(base, [], {"7": {"ok": True, "copione": ["x"]}}, run_id="7")
            self.assertEqual(radice, os.path.join(base, "7", "digest-73"))
        self.assertTrue(any("GIA' RIUSCITO" in r for r in lg.output))

    def test_main_non_rimanda_due_volte_la_mail(self):
        """podcast_email insieme a email: la mail parte una volta sola (dentro podcast_email)."""
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "archivio"))
            with open(os.path.join(d, "archivio", "digest-s47-2026.json"), "w", encoding="utf-8") as f:
                json.dump({"settimana": 47, "anno": 2026, "dry_run": False, "pubblicati": [{"pmid": "1"}]}, f)
            vecchia = os.getcwd()
            os.chdir(d)
            try:
                nr, chiamate = self._finto_nr({"mp4": "x.mp4"})
                with mock.patch.dict(os.environ, {"RIPUBBLICA_COSA": "podcast_email,email"}), \
                        mock.patch.object(rp, "scarica", return_value=d), mock.patch.object(rp, "rimetti_file"), \
                        mock.patch.object(rp, "file_copione", side_effect=lambda a, p: open(p, "w").write("[]") and 1), \
                        mock.patch.object(rp, "nr", nr):
                    self.assertEqual(rp.main(), 0)
            finally:
                os.chdir(vecchia)
        self.assertEqual(chiamate["mail"], 1)

    def test_voce_valida(self):
        self.assertEqual(rp.voci_da_ripubblicare("podcast_email"), {"podcast_email"})


class SoloReel(unittest.TestCase):
    """Con SOLO_REEL si pubblica solo cio' che e' indicato."""

    def _cfg(self, d, solo):
        class C:
            IG_DIR = d
            IG_USER_ID, FB_PAGE_ID, IG_PAGE_TOKEN = "u", "p", "t"
            SOLO_REEL = solo
        return C

    def test_reel_schede_solo_instagram(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = self._cfg(d, {"ig_schede"})
            with mock.patch.object(ig, "crea_reel", side_effect=lambda f, du, dest, *a: open(dest, "wb").close()), \
                    mock.patch.object(ig, "pubblica_reel", return_value="IG1") as reel, \
                    mock.patch.object(ig, "_reel_facebook") as fb, \
                    mock.patch.object(ig, "_reel_x") as x:
                self.assertEqual(ig._reel_schede(["a.jpg"], ["scheda"], None, "d", cfg, False), "IG1")
            reel.assert_called_once()
            fb.assert_not_called()
            x.assert_not_called()

    def test_reel_podcast_solo_facebook(self):
        with tempfile.TemporaryDirectory() as d:
            mp4 = os.path.join(d, "p.mp4")
            open(mp4, "wb").close()
            cfg = self._cfg(d, {"fb_podcast"})

            def estratto(src, dest, *a, **k):
                open(dest, "wb").close()
                return dest, 80.0
            with mock.patch.object(ig, "crea_estratto_podcast", side_effect=estratto), \
                    mock.patch.object(ig, "pubblica_reel") as reel, \
                    mock.patch.object(ig, "_reel_facebook", return_value="FB1") as fb:
                ig.pubblica_reel_podcast(mp4, [], "d", cfg)
            reel.assert_not_called()
            fb.assert_called_once()

    def test_niente_podcast_richiesto_niente_estratto(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(ig, "crea_estratto_podcast") as estratto:
                ig.pubblica_reel_podcast("x.mp4", [], "d", self._cfg(d, {"ig_schede"}))
            estratto.assert_not_called()


if __name__ == "__main__":
    unittest.main()
