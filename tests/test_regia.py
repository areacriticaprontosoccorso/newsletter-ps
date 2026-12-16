"""Voce Gemini: le note di regia lette ad alta voce si riconoscono e la voce si scarta."""
import os
import sys
import unittest

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RADICE)
import config as cfg  # noqa: E402
import podcast  # noqa: E402

try:
    import numpy  # noqa: F401
    NUMPY = True
except ImportError:
    NUMPY = False


class Regia(unittest.TestCase):
    def test_note_lette_riconosciute(self):
        sentito = ("Secondo studio, come un medico d'urgenza che presenta i colleghi la rassegna settimanale "
                   "della letteratura. Tono professionale, caldo e naturale, ritmo sostenuto ma ben scandito.")
        self.assertTrue(podcast.regia_letta(sentito, "Secondo studio, su BMC Pulmonary Medicine."))

    def test_copione_letto_bene(self):
        testo = "Secondo studio, su BMC Pulmonary Medicine: ventisette pazienti con riacutizzazione grave."
        self.assertFalse(podcast.regia_letta(testo, testo))

    def test_parole_comuni_non_bastano(self):
        # una sola sequenza in comune con le note (es. «stesso ritmo dall») non basta
        self.assertFalse(podcast.regia_letta("con lo stesso timbro e via", "altro testo"))

    def test_soglia_minima_e_pulizia_configurate(self):
        self.assertLess(cfg.PODCAST_SOGLIA_MINIMA, cfg.PODCAST_SOGLIA_WHISPER)
        self.assertTrue(cfg.PODCAST_PULIZIA)


@unittest.skipUnless(NUMPY, "serve numpy")
class Rumori(unittest.TestCase):
    SR = 16000

    def _voce(self, secondi):
        import numpy as np
        t = np.arange(int(secondi * self.SR)) / self.SR
        # una «voce»: armoniche di 110 Hz modulate, spettro tutt'altro che piatto
        return (0.2 * sum(np.sin(2 * np.pi * 110 * h * t) / h for h in range(1, 8))
                * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))).astype(np.float32)

    def test_lampo_di_rumore_tolto_voce_intatta(self):
        import numpy as np
        rng = np.random.default_rng(0)
        voce, silenzio = self._voce(2.0), np.zeros(int(0.4 * self.SR), dtype=np.float32)
        lampo = (0.3 * rng.standard_normal(int(0.2 * self.SR))).astype(np.float32)
        a = np.concatenate([voce, silenzio, lampo, silenzio, voce])
        out, trovati = podcast.silenzia_rumori(a, self.SR)
        self.assertEqual(len(out), len(a))
        self.assertEqual(len(trovati), 1)
        i0 = len(voce) + len(silenzio)
        self.assertLess(np.abs(out[i0 + 400:i0 + len(lampo) - 400]).max(), 1e-6)
        np.testing.assert_array_equal(out[:len(voce) - 2000], a[:len(voce) - 2000])
        np.testing.assert_array_equal(out[-len(voce) + 2000:], a[-len(voce) + 2000:])

    def test_schiocco_fra_due_silenzi_tolto(self):
        import numpy as np
        silenzio = np.zeros(int(0.3 * self.SR), dtype=np.float32)
        schiocco = np.full(int(0.01 * self.SR), 0.8, dtype=np.float32)
        a = np.concatenate([self._voce(1.0), silenzio, schiocco, silenzio, self._voce(1.0)])
        out, trovati = podcast.silenzia_rumori(a, self.SR)
        self.assertTrue(trovati)
        self.assertLess(np.abs(out[len(a) // 2 - 2000:len(a) // 2 + 2000]).max(), 1e-6)

    def test_solo_voce_nulla_cambia(self):
        a = self._voce(3.0)
        out, trovati = podcast.silenzia_rumori(a, self.SR)
        self.assertEqual(trovati, [])
        self.assertTrue((out == a).all())


@unittest.skipUnless(NUMPY, "serve numpy")
class PunteggioComplessivo(unittest.TestCase):
    """Il punteggio complessivo e' la media pesata dei blocchi (il 13/11 il confronto sull'intero
    copione dava 0,27 con blocchi da 0,85-0,97 e scartava un podcast buono)."""

    def _voce(self, punteggi, parole_tutte_in_testa=False):
        import numpy as np
        from unittest import mock
        v = podcast.VoceGemini.__new__(podcast.VoceGemini)
        v.np, v.sr = np, 16000
        sezioni = [f"Sezione numero {k} con un testo di prova abbastanza lungo." for k in range(6)]
        gruppi = [[0, 1], [2, 3], [4, 5]]
        v.blocchi = lambda vis: gruppi
        def blocco(p, g):
            parole = " ".join(sezioni[g[0]:g[-1] + 1]).split()
            # audio lungo quanto le parole (0,1 s l'una), come un blocco vero
            return (np.zeros(int(16000 * 0.1 * len(parole)), dtype=np.float32), p,
                    [(" " + w, 0.1 * i, 0.1 * i + 0.05) for i, w in enumerate(parole)])
        risposte = iter([blocco(p, g) for p, g in zip(punteggi, gruppi)])
        v._blocco = lambda sez, modello: next(risposte)
        v._allinea = ((lambda parole, sez: [0.0] + [0.1] * (len(sez) - 1)) if parole_tutte_in_testa
                      else (lambda parole, sez: [0.0] + [None] * (len(sez) - 1)))
        with mock.patch.object(podcast.cfg, "PODCAST_GEMINI_UNIFORMA", False), \
                mock.patch.object(podcast.cfg, "PODCAST_GEMINI_MODELLI", ["m"]):
            return v.podcast_verificato(sezioni)

    def test_blocchi_buoni_podcast_buono(self):
        _, _, _, punti, _ = self._voce([0.96, 0.97, 0.85])
        self.assertAlmostEqual(punti, (0.96 + 0.97 + 0.85) / 3, places=2)

    def test_blocchi_scarsi_podcast_scartato(self):
        with self.assertRaises(RuntimeError):
            self._voce([0.5, 0.6, 0.7])


@unittest.skipUnless(NUMPY, "serve numpy")
class TagliaPrimaDelTesto(unittest.TestCase):
    """13/11: Gemini ha letto «Leggi ad alta voce in italiano...» prima della chiusura."""

    def _v(self):
        import numpy as np
        v = podcast.VoceGemini.__new__(podcast.VoceGemini)
        v.np, v.sr = np, 100
        return v

    def _parole(self, testo, t0=0.0):
        return [(" " + w, t0 + i, t0 + i + 0.8) for i, w in enumerate(testo.split())]

    def test_istruzione_iniziale_tolta(self):
        import numpy as np
        v = self._v()
        parole = self._parole("Leggi ad alta voce in italiano con tono professionale. Sintesi generate con l'intelligenza")
        a = np.ones(len(parole) * 100, dtype=np.float32)
        b, p2, tolti = v.taglia_prima_del_testo(a, parole, "Sintesi generate con l'intelligenza artificiale.")
        self.assertAlmostEqual(tolti, 9 - 0.2, places=2)
        self.assertEqual(p2[0][0].strip(), "Sintesi")
        self.assertAlmostEqual(p2[0][1], 0.2, places=2)
        self.assertEqual(len(b), len(a) - int(tolti * 100))

    def test_testo_che_inizia_subito_non_si_tocca(self):
        import numpy as np
        v = self._v()
        parole = self._parole("Sintesi generate con l'intelligenza artificiale.")
        a = np.ones(600, dtype=np.float32)
        b, p2, tolti = v.taglia_prima_del_testo(a, parole, "Sintesi generate con l'intelligenza artificiale.")
        self.assertEqual(tolti, 0.0)
        self.assertIs(b, a)

    def test_blocco_cattivo_non_si_nasconde_nella_media(self):
        with self.assertRaises(RuntimeError):
            PunteggioComplessivo._voce(self, [0.98, 0.98, 0.72])


@unittest.skipUnless(NUMPY, "serve numpy")
class SezioniNelBlocco(unittest.TestCase):
    """14/12: una sezione a 0,50 in un blocco da 0,85 scartava tutta la voce Gemini senza riprovare.
    Ora il controllo per sezione si fa dentro il blocco e un tentativo con una sezione cattiva si ripete."""
    SEZ = ["Primo, su JAMA: uno studio di prova con molte parole diverse fra loro.",
           "Terzo, su Stroke: registro con pazienti e risultati chiari per tutti."]

    def _voce(self, confini):
        """`confini`: per ogni tentativo, l'inizio stimato della seconda sezione (secondi)."""
        import numpy as np
        from unittest import mock
        v = podcast.VoceGemini.__new__(podcast.VoceGemini)
        v.np, v.sr = np, 100
        parole = [(" " + w, 0.1 * i, 0.1 * i + 0.05) for i, w in enumerate(" ".join(self.SEZ).split())]
        v._chiama = mock.Mock(return_value=np.zeros(int(100 * 0.1 * len(parole)), dtype=np.float32))
        v.rifila = lambda a: a
        v.trascrivi_parole = lambda a: list(parole)
        v.taglia_dopo_ultima_parola = lambda a, p: (a, p)
        v.taglia_prima_del_testo = lambda a, p, primo: (a, p, 0.0)
        tentativi = iter(confini)
        v._allinea = lambda p, sez: [0.0, next(tentativi)]
        return v

    def test_sezione_cattiva_si_riprova_e_si_tiene_il_tentativo_buono(self):
        n1 = len(self.SEZ[0].split())
        # tentativo 1: la seconda sezione «comincia» quasi alla fine (resta vuota); tentativo 2: giusto
        v = self._voce([0.1 * (len(" ".join(self.SEZ).split()) - 1), 0.1 * n1])
        with self.assertLogs(podcast.log, level="WARNING") as lg:
            a, punti, parole = v._blocco(self.SEZ, "m")
        self.assertEqual(v._chiama.call_count, 2)
        self.assertTrue(any("sezione letta male" in x and "riprovo" in x for x in lg.output))
        self.assertGreater(punti, 0.9)

    def test_tutto_buono_un_solo_tentativo(self):
        v = self._voce([0.1 * len(self.SEZ[0].split())])
        v._blocco(self.SEZ, "m")
        self.assertEqual(v._chiama.call_count, 1)

    def test_sempre_cattiva_si_tiene_il_migliore_e_la_verifica_finale_decide(self):
        fine = 0.1 * (len(" ".join(self.SEZ).split()) - 1)
        v = self._voce([fine, fine, fine])
        a, punti, parole = v._blocco(self.SEZ, "m")
        self.assertEqual(v._chiama.call_count, podcast.cfg.PODCAST_TENTATIVI)
        self.assertGreater(punti, 0.9)          # il blocco intero e' letto bene: solo i confini sono sbagliati

    def test_sezione_cattiva_il_log_dice_atteso_e_sentito(self):
        fine = 0.1 * (len(" ".join(self.SEZ).split()) - 1)
        v = self._voce([fine] * podcast.cfg.PODCAST_TENTATIVI)
        with self.assertLogs(podcast.log, level="INFO") as lg:
            v._blocco(self.SEZ, "m")
        righe = [x for x in lg.output if "atteso:" in x and "sentito:" in x]
        self.assertTrue(righe)
        self.assertIn("sezione 2", righe[0])
        self.assertIn("Terzo, su Stroke", righe[0])

    def test_punteggi_sezioni(self):
        v = self._voce([0.1 * len(self.SEZ[0].split())])
        parole = v.trascrivi_parole(None)
        p = v.punteggi_sezioni(parole, self.SEZ, 0.1 * len(parole))
        self.assertEqual(len(p), 2)
        self.assertGreater(min(p), 0.9)


@unittest.skipUnless(NUMPY, "serve numpy")
class TestiLunghi(unittest.TestCase):
    """16/12: sezioni da 400 caratteri lette quasi bene (Whisper: «Pediatrics» per «Paediatrics»)
    prendevano 0,30-0,35, perche' difflib con autojunk scarta le lettere frequenti sopra i 200 caratteri.
    Con autojunk=False lo stesso testo prende 0,98-0,99."""
    ATTESO = ("Secondo studio, su Paediatrics & Child Health, osservazionale prospettico multicentrico su "
              "87 bambini in pronto soccorso pediatrico. Il punteggio HEM-POCUS ha mostrato area sotto la "
              "curva di 0,97 e 0,94, sensibilita' 93% e 90%, specificita' 92% e 86%. Risultati preliminari, "
              "serve validazione esterna.")
    SENTITO = ("Secondo studio, su Pediatrics and Child Health, osservazionale prospettico-multicentrico su "
               "87 bambini in pronto soccorso pediatrico. Il punteggio M-Pocus ha mostrato area sotto la "
               "curva di 0,97 e 0,94, sensibilita' 93% e 90%, specificita' 92% e 86%. Risultati preliminari, "
               "serve validazione esterna.")

    def _voce(self):
        import numpy as np
        v = podcast.VoceGemini.__new__(podcast.VoceGemini)
        v.np, v.sr = np, 100
        v._allinea = lambda p, sez: [0.0]
        return v

    def test_sezione_lunga_quasi_giusta_non_e_scartata(self):
        v = self._voce()
        parole = [(" " + w, 0.1 * i, 0.1 * i + 0.05) for i, w in enumerate(self.SENTITO.split())]
        p = v.punteggi_sezioni(parole, [self.ATTESO], 0.1 * len(parole))
        self.assertGreater(p[0], cfg.PODCAST_SOGLIA_WHISPER)

    def test_sezione_lunga_davvero_sbagliata_resta_bassa(self):
        v = self._voce()
        altro = ("Il terzo lavoro riguarda un registro di pazienti con ictus ischemico trattati con "
                 "trombolisi endovenosa, con tempi porta ago e esiti funzionali a novanta giorni nei "
                 "centri partecipanti, senza alcuna analisi di sottogruppo prespecificata.")
        parole = [(" " + w, 0.1 * i, 0.1 * i + 0.05) for i, w in enumerate(altro.split())]
        p = v.punteggi_sezioni(parole, [self.ATTESO], 0.1 * len(parole))
        self.assertLess(p[0], cfg.PODCAST_SOGLIA_SEZIONE)


class ProtezioniEM(unittest.TestCase):
    """Le protezioni della voce valgono anche per EM (stesso podcast.py)."""

    def test_intestazioni_del_prompt_lette_riconosciute(self):
        sentito = "Trascrizione, leggi ad alta voce solo questo testo. Benvenuti!"
        self.assertTrue(podcast.regia_letta(sentito, "Benvenuti!"))

    def test_soglia_di_sezione_configurata(self):
        self.assertLess(cfg.PODCAST_SOGLIA_SEZIONE, cfg.PODCAST_SOGLIA_MINIMA)

    @unittest.skipUnless(NUMPY, "serve numpy")
    def test_sezione_letta_male_scarta_la_voce(self):
        # blocchi buoni in media, ma la prima sezione di ogni blocco risulta quasi vuota
        with self.assertRaises(RuntimeError) as c:
            PunteggioComplessivo._voce(self, [0.9, 0.9, 0.9], parole_tutte_in_testa=True)
        self.assertIn("sezione letta male", str(c.exception))


if __name__ == "__main__":
    unittest.main()
