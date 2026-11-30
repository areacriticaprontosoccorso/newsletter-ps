"""Controllo del video del podcast su Facebook dopo il caricamento (podcast.py)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import podcast  # noqa: E402


class FintaGraph:
    """Facebook finto: tiene i video caricati e risponde alle chiamate di podcast._graph_json."""

    def __init__(self, lunghezze, stati=None):
        self.lunghezze = list(lunghezze)    # durata che Facebook "vede" per il 1o, 2o... video
        self.stati = list(stati or [])
        self.chiamate = []
        self.eliminati = []
        self.caricati = 0

    def __call__(self, metodo, url, corpo=None, intestazioni=None, timeout=None):
        self.chiamate.append((metodo, url))
        if metodo == "GET":
            n = int(url.split("/")[-1].split("?")[0].replace("V", "")) - 1
            stato = self.stati.pop(0) if self.stati else "ready"
            return {"length": self.lunghezze[n], "status": {"video_status": stato}}
        if metodo == "DELETE":
            self.eliminati.append(url)
            return {"success": True}
        testo = (corpo or b"")[:600].decode("latin-1")
        if "upload_phase=start" in testo:
            self.caricati += 1
            return {"upload_session_id": "S", "video_id": f"V{self.caricati + 1}",
                    "start_offset": "0", "end_offset": "10"}
        if "upload_phase" in testo and "transfer" in testo:
            return {"start_offset": "10", "end_offset": "10"}
        if "upload_phase=finish" in testo:
            return {"success": True}
        raise AssertionError(url)


def _prova(lunghezze, stati=None, durata=144.0):
    finta = FintaGraph(lunghezze, stati)
    with mock.patch.object(podcast, "_graph_json", finta), \
            mock.patch.object(podcast, "_durata_file", return_value=durata), \
            mock.patch.object(podcast.time, "sleep"), \
            mock.patch.object(podcast.os.path, "getsize", return_value=10), \
            mock.patch("builtins.open", mock.mock_open(read_data=b"0123456789")):
        yield finta


class TestVerifica(unittest.TestCase):
    def test_completo(self):
        for finta in _prova([144.0]):
            self.assertEqual(podcast.verifica_video_facebook("V1", 144.0)[0], "ok")

    def test_corto(self):
        for finta in _prova([71.0]):
            esito, lung = podcast.verifica_video_facebook("V1", 144.0)
            self.assertEqual((esito, lung), ("corto", 71.0))

    def test_piccola_differenza_tollerata(self):
        for finta in _prova([141.0]):
            self.assertEqual(podcast.verifica_video_facebook("V1", 144.0)[0], "ok")

    def test_aspetta_l_elaborazione(self):
        for finta in _prova([144.0], stati=["processing", "processing", "ready"]):
            self.assertEqual(podcast.verifica_video_facebook("V1", 144.0)[0], "ok")
            self.assertEqual(len([c for c in finta.chiamate if c[0] == "GET"]), 3)

    def test_elaborazione_fallita(self):
        for finta in _prova([0], stati=["error"]):
            self.assertEqual(podcast.verifica_video_facebook("V1", 144.0)[0], "errore")

    def test_non_leggibile_non_giudica(self):
        with mock.patch.object(podcast, "_graph_json", side_effect=OSError("rete")):
            self.assertEqual(podcast.verifica_video_facebook("V1", 144.0)[0], "illeggibile")

    def test_ancora_in_elaborazione_alla_fine_dell_attesa(self):
        for finta in _prova([144.0], stati=["processing"] * 50):
            with mock.patch.object(podcast.time, "time", side_effect=[0, 0, 1000, 1000, 1000]):
                self.assertEqual(podcast.verifica_video_facebook("V1", 144.0, attesa_max=100)[0], "illeggibile")


class TestVerificaORicarica(unittest.TestCase):
    def _va(self, finta):
        return podcast.verifica_o_ricarica("V1", "x.mp4", "testo", "titolo", None)

    def test_completo_non_si_tocca(self):
        for finta in _prova([144.0]):
            self.assertEqual(self._va(finta), "V1")
            self.assertEqual(finta.eliminati, [])

    def test_tagliato_si_elimina_e_si_ricarica(self):
        for finta in _prova([71.0, 144.0]):
            with mock.patch.object(podcast, "carica_video_a_blocchi", return_value={"id": "V2"}) as c:
                with self.assertLogs(podcast.log, "WARNING") as lg:
                    self.assertEqual(self._va(finta), "V2")
            self.assertEqual(len(finta.eliminati), 1)
            self.assertIn("V1", finta.eliminati[0])
            c.assert_called_once()
            self.assertTrue(any("tagliato" in r for r in lg.output))

    def test_illeggibile_non_ricarica(self):
        with mock.patch.object(podcast, "_graph_json", side_effect=OSError("rete")), \
                mock.patch.object(podcast, "_durata_file", return_value=144.0), \
                mock.patch.object(podcast, "carica_video_a_blocchi") as c:
            self.assertEqual(podcast.verifica_o_ricarica("V1", "x.mp4", "t", "t", None), "V1")
            c.assert_not_called()

    def test_se_non_si_elimina_non_si_ricarica_e_si_avvisa(self):
        for finta in _prova([71.0]):
            with mock.patch.object(podcast, "elimina_video_facebook", return_value=False), \
                    mock.patch.object(podcast, "carica_video_a_blocchi") as c:
                with self.assertLogs(podcast.log, "ERROR"):
                    self.assertEqual(self._va(finta), "V1")
                c.assert_not_called()

    def test_ricaricamento_fallito_segnala_errore(self):
        for finta in _prova([71.0]):
            with mock.patch.object(podcast, "carica_video_a_blocchi", side_effect=RuntimeError("boom")):
                with self.assertLogs(podcast.log, "ERROR") as lg:
                    self.assertIsNone(self._va(finta))
                self.assertTrue(any("ricaricamento" in r for r in lg.output))

    def test_ancora_corto_dopo_il_ricaricamento_segnala_errore(self):
        for finta in _prova([71.0, 70.0]):
            with mock.patch.object(podcast, "carica_video_a_blocchi", return_value={"id": "V2"}):
                with self.assertLogs(podcast.log, "ERROR"):
                    self.assertEqual(self._va(finta), "V2")


class TestCaricaABlocchi(unittest.TestCase):
    def test_start_transfer_finish(self):
        passi = []

        def finta(metodo, url, corpo=None, intestazioni=None, timeout=None):
            testo = corpo[:700].decode("latin-1")
            if "upload_phase=start" in testo:
                passi.append("start")
                return {"upload_session_id": "S", "video_id": "V9", "start_offset": "0", "end_offset": "6"}
            if "transfer" in testo:
                passi.append("transfer")
                n_transfer = passi.count("transfer")
                return {"start_offset": "6", "end_offset": "10"} if n_transfer == 1 \
                    else {"start_offset": "10", "end_offset": "10"}
            if "upload_phase=finish" in testo:
                passi.append("finish")
                self.assertIn("scheduled_publish_time", testo + corpo.decode("latin-1"))
                return {"success": True}
            raise AssertionError(testo)

        from datetime import datetime
        with mock.patch.object(podcast, "_graph_json", finta), \
                mock.patch.object(podcast.os.path, "getsize", return_value=10), \
                mock.patch("builtins.open", mock.mock_open(read_data=b"0123456789")):
            r = podcast.carica_video_a_blocchi("x.mp4", "d", "t", datetime(2026, 12, 7, 11, 0))
        self.assertEqual(r, {"id": "V9"})
        self.assertEqual(passi, ["start", "transfer", "transfer", "finish"])


if __name__ == "__main__":
    unittest.main()
