"""Controllo dei numeri della sintesi contro l'abstract."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402


class Intervalli(unittest.TestCase):
    ABSTRACT = "AUC 0.775 (95% CI 0.748,0.803); n=12,450; OR 1·28; cost 1,234.5"

    def test_intervallo_attaccato(self):
        self.assertEqual(cfg.numeri_non_verificati("AUC 0,775 (IC 95% 0,748-0,803)", self.ABSTRACT), [])

    def test_migliaia_e_punto_in_alto_come_prima(self):
        self.assertEqual(cfg.numeri_non_verificati("12450 pazienti, OR 1,28, costo 1.234,5",
                                                   self.ABSTRACT), [])

    def test_migliaia_scritte_all_italiana(self):
        self.assertEqual(cfg.numeri_non_verificati("12.450 pazienti", self.ABSTRACT), [])

    def test_numero_inventato_resta_segnalato(self):
        self.assertEqual(cfg.numeri_non_verificati("AUC 0,912", self.ABSTRACT), ["0.912"])


if __name__ == "__main__":
    unittest.main()
