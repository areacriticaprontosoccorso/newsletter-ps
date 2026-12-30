"""Strada di riserva dei Reel: il video su un indirizzo pubblico (allegato temporaneo di una release)."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import instagram as ig  # noqa: E402


class C:
    IG_USER_ID, IG_PAGE_TOKEN, FB_PAGE_TOKEN, FB_API_VERSION = "IG", "TOK", "FBT", "v21.0"


class DaGithub(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.video = os.path.join(self.d, "reel.mp4")
        with open(self.video, "wb") as f:
            f.write(b"video")
        self.comandi = []
        self.env = {"GITHUB_REPOSITORY": "org/repo", "GH_TOKEN": "T"}

    def run_finto(self, *a, **k):
        self.comandi.append(a[0])
        return subprocess.CompletedProcess(a[0], 0, "", "")

    def test_senza_permessi_non_fa_nulla(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(ig.subprocess, "run") as r:
            self.assertIsNone(ig._reel_instagram_da_github(self.video, "x", C))
        r.assert_not_called()

    def test_si_puo_spegnere(self):
        with mock.patch.dict(os.environ, {**self.env, "REEL_URL_GITHUB": "0"}, clear=True), \
             mock.patch.object(ig.subprocess, "run") as r:
            self.assertIsNone(ig._reel_instagram_da_github(self.video, "x", C))
        r.assert_not_called()

    def test_carica_pubblica_e_cancella(self):
        with mock.patch.dict(os.environ, self.env, clear=True), \
             mock.patch.object(ig.subprocess, "run", self.run_finto), \
             mock.patch.object(ig, "pubblica_reel", return_value="REEL9") as pr:
            r = ig._reel_instagram_da_github(self.video, "Ciao", C)
        self.assertEqual(r, "REEL9")
        url = pr.call_args.kwargs["video_url"]
        self.assertRegex(url, r"^https://github\.com/org/repo/releases/download/reel-temp-[^/]+/reel-[0-9a-f]+\.mp4$")
        self.assertIsNone(pr.call_args.args[0])                       # nessun caricamento diretto
        self.assertEqual([c[:3] for c in self.comandi], [["gh", "release", "create"], ["gh", "release", "delete"]])
        self.assertIn("--cleanup-tag", self.comandi[1])
        self.assertEqual(self.comandi[0][3], self.comandi[1][3])      # stessa release
        self.assertFalse([n for n in os.listdir(self.d) if n.startswith(".reel-temp")])

    def test_se_instagram_rifiuta_la_release_sparisce_comunque(self):
        with mock.patch.dict(os.environ, self.env, clear=True), \
             mock.patch.object(ig.subprocess, "run", self.run_finto), \
             mock.patch.object(ig, "pubblica_reel", return_value=None):
            self.assertIsNone(ig._reel_instagram_da_github(self.video, "x", C))
        self.assertEqual(self.comandi[-1][:3], ["gh", "release", "delete"])

    def test_se_la_release_non_si_crea_non_c_nulla_da_cancellare(self):
        def rotto(*a, **k):
            self.comandi.append(a[0])
            raise subprocess.CalledProcessError(1, a[0], "", "HTTP 403: Resource not accessible")
        with mock.patch.dict(os.environ, self.env, clear=True), \
             mock.patch.object(ig.subprocess, "run", rotto), \
             mock.patch.object(ig, "pubblica_reel") as pr:
            self.assertIsNone(ig._reel_instagram_da_github(self.video, "x", C))
        pr.assert_not_called()
        self.assertEqual(len(self.comandi), 1)


class PodcastIntero(unittest.TestCase):
    """Il podcast intero parte da GitHub; il caricamento diretto e' la riserva."""

    def _pubblica(self, github="GH1", diretto="DIR1", disponibile=True, intero=True):
        ordine = []

        def finto_github(video, did, cfg, prima=False):
            ordine.append(("github", prima))
            return github

        def finto_diretto(video, *a, **k):
            ordine.append(("diretto", k["riserva"]))
            return diretto

        def crea(src, dest, *a):
            open(dest, "wb").close()
            return dest, 150.0
        with tempfile.TemporaryDirectory() as d:
            mp4 = os.path.join(d, "p.mp4")
            open(mp4, "wb").close()

            class Cfg(C):
                IG_DIR, FB_PAGE_ID, IG_PODCAST_INTERO, SOLO_REEL = d, "p", intero, {"ig_podcast"}
            with mock.patch.object(ig, "crea_podcast_verticale", side_effect=crea), \
                    mock.patch.object(ig, "crea_estratto_podcast", side_effect=crea), \
                    mock.patch.object(ig, "_github_disponibile", return_value=disponibile), \
                    mock.patch.object(ig, "_reel_instagram_da_github", side_effect=finto_github), \
                    mock.patch.object(ig, "pubblica_reel", side_effect=finto_diretto):
                return ig.pubblica_reel_podcast(mp4, [], "d", Cfg), ordine

    def test_prima_github_e_basta(self):
        self.assertEqual(self._pubblica(), ("GH1", [("github", True)]))

    def test_se_github_fallisce_caricamento_diretto(self):
        self.assertEqual(self._pubblica(github=None), ("DIR1", [("github", True), ("diretto", False)]))

    def test_github_non_si_prova_due_volte(self):
        self.assertEqual(self._pubblica(github=None, diretto=None),
                         (None, [("github", True), ("diretto", False)]))

    def test_senza_github_come_prima(self):
        self.assertEqual(self._pubblica(disponibile=False), ("DIR1", [("diretto", False)]))

    def test_l_estratto_resta_col_caricamento_diretto(self):
        self.assertEqual(self._pubblica(intero=False), ("DIR1", [("diretto", True)]))

    def test_github_fallito_per_primo_e_solo_un_avviso(self):
        import avviso
        rotto = subprocess.CalledProcessError(1, "gh", "", "HTTP 403")
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r", "GH_TOKEN": "T"}, clear=True), \
                mock.patch.object(ig.subprocess, "run", side_effect=rotto):
            video = os.path.join(d, "v.mp4")
            open(video, "wb").close()
            with self.assertLogs(ig.log, "WARNING") as lg:
                self.assertIsNone(ig._reel_instagram_da_github(video, "x", C, prima=True))
            self.assertEqual([r.levelname for r in lg.records], ["WARNING"])
            self.assertTrue(avviso.WARNING_RUMORE.search(lg.output[0]))    # niente email di avviso
            with self.assertLogs(ig.log, "ERROR"):
                self.assertIsNone(ig._reel_instagram_da_github(video, "x", C))


class Avvisi(unittest.TestCase):
    """Se dopo il caricamento diretto c'e' la strada di riserva, il rifiuto e' un avviso, non un errore."""

    def prova(self, riserva):
        def finto(metodo, url, campi, file_path=None, timeout=60):
            if url.endswith("/media"):
                return {"id": "C1"}
            raise RuntimeError("HTTP 400: ProcessingFailedError")
        with mock.patch.object(ig, "_chiama", finto), mock.patch.object(ig, "_carica_video",
                                                                          side_effect=RuntimeError("ProcessingFailedError")), \
             mock.patch.object(ig.time, "sleep"):
            with self.assertLogs(ig.log, level="DEBUG") as lg:
                r = ig.pubblica_reel("v.mp4", "x", "IG", "TOK", riserva=riserva)
        self.assertIsNone(r)
        return [x.levelname for x in lg.records if "Reel non pubblicato" in x.getMessage()]

    def test_con_riserva_e_solo_un_avviso(self):
        self.assertEqual(self.prova(True), ["WARNING"])

    def test_senza_riserva_e_un_errore(self):
        self.assertEqual(self.prova(False), ["ERROR"])


if __name__ == "__main__":
    unittest.main()
