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


class SoloExtra(unittest.TestCase):
    AMB = {"DESTINATARI": "a@x.it, b@x.it", "DESTINATARI_EXTRA": "c@x.it, A@x.it"}

    def test_senza_flag_si_sommano(self):
        self.assertEqual(cfg.lista_destinatari(self.AMB), ["a@x.it", "b@x.it", "c@x.it"])

    def test_con_flag_solo_extra(self):
        self.assertEqual(cfg.lista_destinatari({**self.AMB, "SOLO_EXTRA": "1"}), ["c@x.it", "A@x.it"])

    def test_con_flag_e_extra_vuoto_la_lista_resta_vuota(self):
        # mai ripiegare su tutti i destinatari
        self.assertEqual(cfg.lista_destinatari({"DESTINATARI": "a@x.it", "SOLO_EXTRA": "1"}), [])

    def test_flag_spento(self):
        self.assertEqual(cfg.lista_destinatari({**self.AMB, "SOLO_EXTRA": ""}),
                         ["a@x.it", "b@x.it", "c@x.it"])


class RinviaEmail(unittest.TestCase):
    WL = {"settimana": 52, "anno": 2026}

    def _esegui(self, destinatari, solo_extra, dry_run=False):
        import os
        import tempfile
        from unittest import mock
        import newsletter_rss as nr
        chiamate = []
        with tempfile.TemporaryDirectory() as t, \
                mock.patch.object(cfg, "DESTINATARI", destinatari), \
                mock.patch.object(cfg, "SOLO_EXTRA", solo_extra), \
                mock.patch.object(cfg, "DRY_RUN", dry_run), \
                mock.patch.object(cfg, "DRY_RUN_FILE", os.path.join(t, "a.html")), \
                mock.patch.object(cfg, "IMG_DIR", t), \
                mock.patch.object(cfg, "PODCAST_ESITO", os.path.join(t, "nessuno.json")), \
                mock.patch.object(nr.avvisi, "carica_corsi", return_value=[]), \
                mock.patch.object(nr, "build_html", return_value="<p>x</p>"), \
                mock.patch.object(nr, "invia_email",
                                  side_effect=lambda *a, **k: chiamate.append(list(cfg.DESTINATARI)) or True):
            ok = nr.rinvia_email([], self.WL)
        return ok, chiamate

    def test_manda_ai_soli_extra(self):
        ok, chiamate = self._esegui(["c@x.it", "d@x.it"], True)
        self.assertTrue(ok)
        self.assertEqual(chiamate, [["c@x.it", "d@x.it"]])

    def test_senza_destinatari_non_manda_nulla(self):
        ok, chiamate = self._esegui([], True)
        self.assertFalse(ok)
        self.assertEqual(chiamate, [])

    def test_prova_a_vuoto_non_manda(self):
        ok, chiamate = self._esegui(["c@x.it"], True, dry_run=True)
        self.assertTrue(ok)
        self.assertEqual(chiamate, [])
