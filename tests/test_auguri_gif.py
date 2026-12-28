"""La GIF degli auguri (auguri_gif.py): solo dall'1 al 14 gennaio 2027, mai bloccante."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import auguri_gif
import config as cfg
import instagram
import podcast

nr = podcast.nr
GIF = "auguri/capodanno.gif"
ART = {"titolo": "Titolo", "titolo_it": "Titolo", "rivista": "Chest", "data": "2026", "autori": "Rossi",
       "url": "https://pubmed.ncbi.nlm.nih.gov/1/", "pmid": "1", "doi": "", "abstract": "", "sintesi_it": "S.",
       "rilevanza": "R.", "limite": "", "tipo": None, "origine": "niv"}


def mail():
    if hasattr(nr, "build_tg_header"):
        return nr.build_html([ART], {"n_niv": 1, "n_em": 0, "filtro_ko": False})
    return nr.build_html([ART])


class TestPeriodo(unittest.TestCase):
    def test_date(self):
        f = cfg.periodo_auguri
        self.assertEqual(f(date(2026, 12, 31))[1:], ("🎄", ""))
        self.assertTrue(f(date(2026, 12, 31))[0].startswith("Buone feste"))
        for g in (1, 6, 14):
            testo, emoji, gif = f(date(2027, 1, g))
            self.assertTrue(testo.startswith("Buon 2027 da parte della"))
            self.assertEqual((emoji, gif), ("🎆", GIF))
        self.assertEqual(f(date(2027, 1, 15)), ("", "", ""))
        self.assertTrue(os.path.exists(os.path.join(cfg.DIR_BASE, GIF)))


class TestGif(unittest.TestCase):
    def test_mail(self):
        with mock.patch.object(cfg, "AUGURI_GIF", GIF):
            m = mail()
            self.assertIn(cfg.URL_RAW_REPO + GIF, m)
            self.assertLess(m.index(GIF), m.index("<h1"))
        with mock.patch.object(cfg, "AUGURI_GIF", ""):
            self.assertNotIn(".gif", mail())

    def test_fuori_periodo_nulla(self):
        with mock.patch.object(cfg, "AUGURI_GIF", ""):
            self.assertIsNone(auguri_gif.immagine(cfg, "/tmp/x.png"))
            self.assertFalse(auguri_gif.apri_video(__file__, cfg))
            self.assertFalse(auguri_gif.invia_telegram("t", "c", cfg))

    def test_file_mancante_non_blocca(self):
        with mock.patch.object(cfg, "AUGURI_GIF", "auguri/non-esiste.gif"):
            self.assertIsNone(auguri_gif.immagine(cfg, "/tmp/x.png"))
            self.assertFalse(auguri_gif.apri_video(__file__, cfg))

    def test_prima_nel_carosello_entro_dieci(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "a.png")
            open(f, "wb").close()
            voci = [(f, "#fff", "copertina")] + [(f, "#fff", "scheda")] * 8 + [(f, "#fff", "loghi")]
            with mock.patch.object(auguri_gif, "immagine", return_value=f), \
                    mock.patch.object(cfg, "AUGURI_GIF", GIF):
                tipi = [t for _, _, t in instagram.limita_diapositive(instagram.con_auguri(voci, cfg))]
            self.assertEqual((tipi[0], tipi[-1], len(tipi)), ("auguri", "loghi", 10))
            with mock.patch.object(cfg, "AUGURI_GIF", ""):
                self.assertEqual(instagram.con_auguri(voci, cfg), voci)
        self.assertEqual(instagram.durate_reel(["auguri", "copertina"])[0], instagram.REEL_AUGURI_S)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "serve ffmpeg")
    def test_apertura_video(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cfg, "AUGURI_GIF", GIF):
            v = os.path.join(d, "v.mp4")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                            "color=white:s=216x270:r=25:d=5", "-f", "lavfi", "-i", "sine=d=5", "-pix_fmt",
                            "yuv420p", "-shortest", v], check=True)
            self.assertTrue(auguri_gif.apri_video(v, cfg))
            info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration",
                                   "-of", "csv=p=0", v], capture_output=True, text=True).stdout
            self.assertIn("audio", info)
            self.assertAlmostEqual(float(re.findall(r"\d+\.\d+", info)[-1]), 5.0, delta=0.1)

            def luce(t):
                return subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", t, "-i", v, "-frames:v", "1", "-vf",
                                       "scale=1:1", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                                      capture_output=True).stdout[0]
            self.assertLess(luce("1"), 150)
            self.assertGreater(luce("3.5"), 240)


if __name__ == "__main__":
    unittest.main()
