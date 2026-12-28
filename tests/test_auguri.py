"""Auguri a tempo (config.AUGURI): attivi solo nel periodo, in voce, copertine, mail e didascalie.
I test valgono in qualunque giorno: girano anche dentro la corsa che spedisce."""
import os
import re
import sys
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config as cfg
import instagram
import podcast
import x_social

nr = podcast.nr
TESTO = ("Buone feste da parte della Medicina di Emergenza-Urgenza 2 "
         "dell'Ospedale San Giovanni Bosco di Torino")
ART = {"titolo": "Titolo", "titolo_it": "Titolo", "rivista": "Chest", "data": "2026", "autori": "Rossi",
       "url": "https://pubmed.ncbi.nlm.nih.gov/1/", "pmid": "1", "doi": "", "abstract": "", "sintesi_it": "S.",
       "rilevanza": "R.", "limite": "", "tipo": None, "origine": "niv"}


def config_con(dal, al):
    """config.py rieseguito con testo e periodo fissati qui: cambiarli in config.py non rompe i test."""
    with open(cfg.__file__, encoding="utf-8") as f:
        src = f.read()
    src = re.sub(r'(?ms)^AUGURI_TESTO = .*?(?=^AUGURI_DAL )', lambda m: f"AUGURI_TESTO = {TESTO!r}\n", src)
    src = re.sub(r'(?m)^AUGURI_DAL .*$', f'AUGURI_DAL = "{dal}"', src)
    src = re.sub(r'(?m)^AUGURI_AL .*$', f'AUGURI_AL = "{al}"', src)
    src = re.sub(r'(?ms)^AUGURI_ALTRI = \[.*?^\]', 'AUGURI_ALTRI = []', src)      # solo il periodo di prova
    ns = {"__file__": cfg.__file__, "__name__": "config_prova"}
    exec(compile(src, cfg.__file__, "exec"), ns)
    return ns


ACCESI = config_con("2000-01-01", "2999-01-01")
SPENTI = config_con("2000-01-01", "2000-01-02")


def con(ns):
    chiavi = [k for k in ns if k.isupper() and hasattr(cfg, k)]
    return mock.patch.multiple(cfg, **{k: ns[k] for k in chiavi})


class TestPeriodo(unittest.TestCase):
    def test_solo_nei_giorni_indicati(self):
        attivi_il = config_con("2026-12-22", "2026-12-27")["auguri_del_giorno"]
        for g, atteso in ((21, ""), (22, TESTO), (23, TESTO), (25, TESTO), (27, TESTO), (28, ""), (30, "")):
            self.assertEqual(attivi_il(date(2026, 12, g)), atteso, g)

    def test_spenti_tutto_come_prima(self):
        for k in ("PODCAST_INTRO", "PODCAST_CHIUSURA_SALUTI", "IG_INTESTAZIONE", "IG_PODCAST_INTESTAZIONE"):
            self.assertNotIn("Buone feste", SPENTI[k])
        self.assertIn("San Giovanni Bosco", SPENTI["PODCAST_INTRO"])


class TestVoce(unittest.TestCase):
    def test_apertura_e_chiusura(self):
        with con(ACCESI), mock.patch.object(podcast, "_num_it", return_value="tre"):    # senza num2words
            t = podcast.intro(3, "Questa settimana: prova")
            self.assertTrue(t.startswith(f"Benvenuti! {TESTO}! Questa è la newsletter"))
            self.assertEqual(t.count("San Giovanni Bosco"), 1)
            chiusura, _, n_saluti = podcast.chiusura_podcast(True)
            self.assertTrue(chiusura.endswith(f"{TESTO}! Alla prossima."))
            self.assertEqual(n_saluti, len(f"{TESTO}! Alla prossima.".split()))

    def test_i_saluti_con_gli_auguri_entrano_nell_estratto(self):
        self.assertIsNotNone(instagram.coda_saluti([100.0, 126.0]))


class TestScritte(unittest.TestCase):
    def html_mail(self):
        return nr.build_html([ART])

    def test_mail_e_copertine(self):
        wl, e = {"settimana": 52, "anno": 2026}, nr.esc(TESTO)
        with con(ACCESI):
            mail = self.html_mail()
            self.assertLess(mail.index(e), mail.index("<h1"))
            self.assertIn(e, podcast.html_copertina([ART], wl))
            self.assertIn("Buone feste", instagram.html_copertina_iscrizione("QUJD", cfg))
        with con(SPENTI):
            for t in (self.html_mail(), podcast.html_copertina([ART], wl),
                      instagram.html_copertina_iscrizione("QUJD", cfg)):
                self.assertNotIn("Buone feste", t)

    def test_didascalie(self):
        with con(ACCESI):
            d = instagram.componi_didascalia(cfg.IG_INTESTAZIONE.format(settimana=52, anno=2026), ["A"], None,
                                             cfg.IG_CHIUSURA, cfg.IG_HASHTAG)
            self.assertTrue(d.startswith(TESTO + "\n\n"))
            self.assertTrue(instagram.descrizione_reel_facebook(d, cfg).startswith(TESTO))
            p = cfg.IG_PODCAST_INTESTAZIONE.format(settimana=52, anno=2026)
            self.assertTrue(instagram.didascalia_intera(p, cfg).startswith(TESTO))
            x = x_social.testo_post(d, cfg)
            self.assertIn("Settimana 52/2026", x)
            self.assertTrue(x.startswith(TESTO))
            self.assertLessEqual(len(x), 280)

    def test_post_facebook_del_podcast(self):
        with con(ACCESI):
            testa = cfg.PODCAST_FB_TESTA_ELENCO.format(n=5)
            elenco = nr.testo_post_facebook([ART], {"settimana": 53, "anno": 2026})
            self.assertTrue(testa.startswith(TESTO))
            self.assertEqual((testa + elenco).count("Buone feste"), 1)      # una sola volta nel post


if __name__ == "__main__":
    unittest.main()
