"""Podcast: sigle e tappeto presi da un brano (musica/podcast.mp3)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADICE)
import config as cfg  # noqa: E402
import podcast  # noqa: E402

try:
    import numpy as np
    import soundfile  # noqa: F401
    LIBRERIE = True
except ImportError:
    LIBRERIE = False

SR = 44100


@unittest.skipUnless(shutil.which("ffmpeg") and LIBRERIE, "serve ffmpeg, numpy e soundfile")
class SiglaMusica(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.brano = os.path.join(self.d.name, "brano.mp3")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=30", "-ac", "2", self.brano], check=True)

    def _cfg(self, **kw):
        base = dict(PODCAST_MUSICA=self.brano,
                    PODCAST_SIGLA_MUSICA={"ini": (2.0, 3.0, 0.02, 0.5), "fin": (10.0, 4.0, 0.3, 1.0)})
        base.update(kw)
        for k, v in base.items():
            p = mock.patch.object(cfg, k, v, create=True)
            p.start()
            self.addCleanup(p.stop)

    def test_sigle_dal_brano_con_dissolvenze(self):
        self._cfg()
        ini, fin = podcast.sigla(SR), podcast.sigla(SR, finale=True)
        self.assertAlmostEqual(len(ini) / SR, 3.0, delta=0.05)
        self.assertAlmostEqual(len(fin) / SR, 4.0, delta=0.05)
        for a in (ini, fin):
            self.assertAlmostEqual(float(np.abs(a).max()), 1.0, places=3)
            self.assertLess(abs(float(a[-1])), 0.01)           # finisce in dissolvenza
            self.assertGreater(float(np.abs(a[len(a) // 2 - 500:len(a) // 2 + 500]).max()), 0.5)
        self.assertLess(abs(float(fin[0])), 0.05)              # e inizia piano

    def test_senza_brano_sigla_sintetizzata(self):
        self._cfg(PODCAST_MUSICA=os.path.join(self.d.name, "manca.mp3"))
        self.assertAlmostEqual(len(podcast.sigla(SR)) / SR, 3.2, delta=0.01)
        self.assertAlmostEqual(len(podcast.sigla(SR, finale=True)) / SR, 2.0, delta=0.01)

    def test_senza_impostazione_sigla_sintetizzata(self):
        self._cfg(PODCAST_SIGLA_MUSICA=None)
        self.assertAlmostEqual(len(podcast.sigla(SR)) / SR, 3.2, delta=0.01)

    def test_pezzo_in_ciclo_si_attacca(self):
        c = podcast.pezzo_in_ciclo(self.brano, 5.0, 25.0, SR, 2.0)
        self.assertAlmostEqual(len(c) / SR, 18.0, delta=0.05)     # 20 s meno la sovrapposizione
        salto = np.abs(np.diff(np.concatenate([c[-200:], c[:200]]))).max()
        self.assertLess(salto, 0.1)                               # fine -> inizio senza scatto

    def test_tappeto_solo_nel_tratto_scelto_durata_invariata(self):
        self._cfg()
        mp3 = os.path.join(self.d.name, "voce.mp3")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                        "-t", "20", "-b:a", "128k", mp3], check=True)
        prima = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                      "csv=p=0", mp3], capture_output=True, text=True).stdout)
        self.assertTrue(podcast.aggiungi_tappeto(mp3, self.brano, -6, tappeto=(3.0, 20.0), da=4.0, a=16.0))
        dopo = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                     "csv=p=0", mp3], capture_output=True, text=True).stdout)
        self.assertAlmostEqual(prima, dopo, delta=0.1)
        wav = os.path.join(self.d.name, "v.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, wav], check=True)
        a, sr = soundfile.read(wav)
        livello = lambda t0, t1: float(np.abs(a[int(t0 * sr):int(t1 * sr)]).max())   # noqa: E731
        self.assertLess(livello(0.5, 3.5), 0.002)        # prima: niente musica (la sigla sta fuori)
        self.assertGreater(livello(8.0, 12.0), 0.01)     # sotto la voce: musica
        self.assertLess(livello(17.5, 19.5), 0.002)      # dopo: niente

    def test_file_assente_non_tocca_l_mp3(self):
        mp3 = os.path.join(self.d.name, "voce.mp3")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=5",
                        mp3], check=True)
        with open(mp3, "rb") as f:
            prima = f.read()
        self.assertFalse(podcast.aggiungi_tappeto(mp3, os.path.join(self.d.name, "manca.mp3"),
                                                  tappeto=(1.0, 4.0), da=1.0, a=4.0))
        with open(mp3, "rb") as f:
            self.assertEqual(f.read(), prima)


if __name__ == "__main__":
    unittest.main()
