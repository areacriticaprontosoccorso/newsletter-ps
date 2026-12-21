"""DESTINATARI_EXTRA: secret facoltativo che si somma a DESTINATARI senza toccarlo."""
import unittest

import config as cfg


class UnisciDestinatari(unittest.TestCase):
    def test_somma_e_ordine(self):
        r = cfg.unisci_destinatari("a@x.it, b@x.it", "c@x.it")
        self.assertEqual(r, ["a@x.it", "b@x.it", "c@x.it"])

    def test_doppioni_anche_con_maiuscole(self):
        r = cfg.unisci_destinatari("a@x.it, B@x.it", "b@X.it, c@x.it,,")
        self.assertEqual(r, ["a@x.it", "B@x.it", "c@x.it"])

    def test_extra_assente_o_vuoto(self):
        self.assertEqual(cfg.unisci_destinatari("a@x.it", ""), ["a@x.it"])
        self.assertEqual(cfg.unisci_destinatari("a@x.it", None), ["a@x.it"])

    def test_solo_extra(self):
        self.assertEqual(cfg.unisci_destinatari("", "c@x.it"), ["c@x.it"])

    def test_nessuno(self):
        self.assertEqual(cfg.unisci_destinatari("", ""), [])


if __name__ == "__main__":
    unittest.main()
