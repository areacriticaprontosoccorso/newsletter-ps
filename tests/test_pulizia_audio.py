"""Podcast: pulizia sul suono finito (scatti, lampi) e pause lunghe accorciate."""
import os
import sys
import unittest

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADICE)
import podcast  # noqa: E402

try:
    import numpy  # noqa: F401
    NUMPY = True
except ImportError:
    NUMPY = False

SR = 44100


def voce(secondi, ampiezza=0.25):
    import numpy as np
    t = np.arange(int(secondi * SR)) / SR
    return (ampiezza * sum(np.sin(2 * np.pi * 120 * h * t) / h for h in range(1, 8))
            * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))).astype(np.float32)


def silenzio(secondi):
    import numpy as np
    return np.zeros(int(secondi * SR), dtype=np.float32)


@unittest.skipUnless(NUMPY, "serve numpy")
class TogliScatti(unittest.TestCase):
    def test_lampo_isolato_di_100ms_tolto(self):
        import numpy as np
        rng = np.random.default_rng(1)
        lampo = (0.3 * rng.standard_normal(int(0.1 * SR))).astype(np.float32)
        a = np.concatenate([voce(1.5), silenzio(0.12), lampo, silenzio(0.6), voce(1.5)])
        out, trovati = podcast.togli_scatti(a, SR)
        self.assertEqual(len(out), len(a))
        self.assertEqual(len(trovati), 1)
        i0 = len(voce(1.5)) + len(silenzio(0.12))
        self.assertLess(np.abs(out[i0 + 300:i0 + len(lampo) - 300]).max(), 1e-6)
        np.testing.assert_array_equal(out[:i0 - 2000], a[:i0 - 2000])      # la voce prima e' intatta
        np.testing.assert_array_equal(out[-len(voce(1.5)):], a[-len(voce(1.5)):])

    def test_scoppio_iniziale_di_una_parola_resta(self):
        """Il «b» di «Benvenuti» o il «qu» di «Quarto»: uno scoppio forte (picco alto, spettro piatto)
        attaccato alla sua vocale, dopo un silenzio. E' voce: non si toglie (sulla s49 la prima
        versione della pulizia li toglieva e le parole perdevano l'iniziale)."""
        import numpy as np
        rng = np.random.default_rng(2)
        scoppio = (0.7 * rng.standard_normal(int(0.02 * SR))).astype(np.float32)
        aspirazione = (0.01 * rng.standard_normal(int(0.03 * SR))).astype(np.float32)
        a = np.concatenate([voce(1.5), silenzio(0.8), scoppio, aspirazione, voce(1.5)])
        out, trovati = podcast.togli_scatti(a, SR)
        self.assertEqual(trovati, [])
        self.assertTrue((out == a).all())

    def test_sibilante_iniziale_attaccata_alla_vocale_resta(self):
        import numpy as np
        rng = np.random.default_rng(4)
        s_ = (0.2 * rng.standard_normal(int(0.1 * SR))).astype(np.float32)     # una «s» lunga e piatta
        a = np.concatenate([voce(1.0), silenzio(0.6), s_, voce(1.5)])
        out, trovati = podcast.togli_scatti(a, SR)
        self.assertEqual(trovati, [])

    def test_attacco_normale_di_una_parola_resta(self):
        """Una «s» o una «t» dopo la pausa (rumorosa ma piu' bassa della voce, seguita dalla voce) non si tocca."""
        import numpy as np
        rng = np.random.default_rng(3)
        sibilo = (0.03 * rng.standard_normal(int(0.04 * SR))).astype(np.float32)    # circa -32 dB
        a = np.concatenate([voce(1.0), silenzio(0.5), sibilo, voce(1.5)])
        out, trovati = podcast.togli_scatti(a, SR)
        self.assertEqual(trovati, [])
        self.assertTrue((out == a).all())

    def test_solo_voce_nulla_cambia(self):
        a = voce(4.0)
        out, trovati = podcast.togli_scatti(a, SR)
        self.assertEqual(trovati, [])
        self.assertTrue((out == a).all())

    def test_audio_troppo_corto(self):
        import numpy as np
        a = np.zeros(100, dtype=np.float32)
        out, trovati = podcast.togli_scatti(a, SR)
        self.assertEqual(trovati, [])


@unittest.skipUnless(NUMPY, "serve numpy")
class AccorciaPause(unittest.TestCase):
    def test_pausa_lunga_accorciata_al_target(self):
        import numpy as np
        a = np.concatenate([voce(2.0), silenzio(1.7), voce(2.0)])
        out, tolti = podcast.accorcia_pause(a, SR, max_s=0.8, target_s=0.6)
        self.assertEqual(len(tolti), 1)
        inizio, tolto = tolti[0]
        self.assertAlmostEqual(len(a) / SR - len(out) / SR, tolto, places=2)
        self.assertAlmostEqual(1.7 - tolto, 0.6, delta=0.03)
        self.assertGreaterEqual(inizio, 2.0)                  # dentro la pausa, mai sulla voce
        self.assertLessEqual(inizio + tolto, 3.7)
        np.testing.assert_array_equal(out[:int(2.0 * SR)], a[:int(2.0 * SR)])    # la voce prima non cambia
        np.testing.assert_array_equal(out[-int(2.0 * SR):], a[-int(2.0 * SR):])

    def test_pausa_normale_resta(self):
        import numpy as np
        a = np.concatenate([voce(2.0), silenzio(0.74), voce(2.0)])
        out, tolti = podcast.accorcia_pause(a, SR)
        self.assertEqual(tolti, [])
        self.assertTrue((out == a).all())

    def test_silenzio_a_inizio_e_fine_non_si_tocca(self):
        import numpy as np
        a = np.concatenate([silenzio(2.0), voce(2.0), silenzio(3.0)])
        out, tolti = podcast.accorcia_pause(a, SR)
        self.assertEqual(tolti, [])
        self.assertEqual(len(out), len(a))

    def test_piu_pause_gli_inizi_sono_nel_tempo_originale(self):
        import numpy as np
        a = np.concatenate([voce(1.0), silenzio(2.0), voce(1.0), silenzio(1.5), voce(1.0)])
        out, tolti = podcast.accorcia_pause(a, SR)
        self.assertEqual(len(tolti), 2)
        self.assertLess(tolti[0][0] + tolti[0][1], tolti[1][0])
        self.assertAlmostEqual(len(a) / SR - len(out) / SR, sum(d for _, d in tolti), places=2)


@unittest.skipUnless(NUMPY, "serve numpy")
class TestFruscioInCoda(unittest.TestCase):
    """s52: un colpo doppio di fruscio alla fine di ogni blocco, attaccato all'ultima parola."""

    def colpo(self):
        import numpy as np
        rng = np.random.default_rng(5)
        return np.concatenate([(0.6 * rng.standard_normal(int(d * SR))).astype(np.float32) if forte
                               else silenzio(d) for d, forte in ((0.05, True), (0.02, False), (0.09, True))])

    def test_colpo_attaccato_alla_parola_tolto(self):
        import numpy as np
        prima, colpo = voce(2.0), self.colpo()
        a = np.concatenate([prima, colpo, silenzio(0.2)]).astype(np.float32)
        out, trovati = podcast.togli_fruscio_in_coda(a, SR)
        self.assertEqual(len(trovati), 1)
        self.assertEqual(len(out), len(a))
        self.assertTrue(np.abs(out[len(prima):len(prima) + len(colpo)]).max() == 0)
        fine = len(prima) - int(0.03 * SR)
        self.assertTrue((out[:fine] == a[:fine]).all())

    def test_fuori_dalla_coda_non_si_tocca(self):
        import numpy as np
        a = np.concatenate([voce(1.0), self.colpo(), voce(3.0)]).astype(np.float32)
        out, trovati = podcast.togli_fruscio_in_coda(a, SR)
        self.assertEqual(trovati, [])
        self.assertTrue((out == a).all())

    def test_consonante_debole_in_coda_resta(self):
        import numpy as np
        rng = np.random.default_rng(6)
        s_finale = (0.02 * rng.standard_normal(int(0.1 * SR))).astype(np.float32)
        a = np.concatenate([voce(2.0), s_finale, silenzio(0.2)]).astype(np.float32)
        out, trovati = podcast.togli_fruscio_in_coda(a, SR)
        self.assertEqual(trovati, [])


if __name__ == "__main__":
    unittest.main()
