"""Sonnet 5.6: ragionamento adattivo, effort, lettura della risposta, troncamenti e rifiuti."""
import io
import json
import sys
import unittest
import pathlib
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import config as cfg  # noqa: E402
import newsletter_rss as nr  # noqa: E402


def risposta(testo="ok", fine="end_turn", pensiero=True):
    blocchi = [{"type": "thinking", "thinking": ""}] if pensiero else []
    if testo:
        blocchi.append({"type": "text", "text": testo})
    r = mock.MagicMock()
    r.__enter__.return_value = io.BytesIO(json.dumps(
        {"content": blocchi, "stop_reason": fine, "usage": {}}).encode())
    return r


class Modello(unittest.TestCase):
    def test_richiesta(self):
        with mock.patch.object(nr.urllib.request, "urlopen", return_value=risposta()) as u:
            self.assertEqual(nr.chiama_claude("x", max_tokens=1000), "ok")
        corpo = json.loads(u.call_args[0][0].data)
        self.assertEqual(corpo["model"], "claude-sonnet-5-6")
        self.assertEqual(corpo["thinking"], {"type": "adaptive"})
        self.assertEqual(corpo["output_config"], {"effort": cfg.EFFORT_CLAUDE})
        self.assertEqual(corpo["max_tokens"], 3500)
        for chiave in ("temperature", "top_p", "top_k"):
            self.assertNotIn(chiave, corpo)

    def test_troncata_riprova_col_tetto(self):
        with mock.patch.object(nr.urllib.request, "urlopen",
                               side_effect=[risposta("[{", "max_tokens"), risposta("intera")]) as u:
            self.assertEqual(nr.chiama_claude("x"), "intera")
        self.assertEqual(json.loads(u.call_args[0][0].data)["max_tokens"], nr.MAX_TOKENS_TETTO)

    def test_rifiuto(self):
        with mock.patch.object(nr.urllib.request, "urlopen", return_value=risposta("", "refusal")):
            with self.assertRaisesRegex(RuntimeError, "rifiutato"):
                nr.chiama_claude("x")

    def test_intervallo_attaccato_non_blocca_il_podcast(self):
        import podcast
        trovati = podcast.numeri_fonte({"abstract": "AUC 0.775 (95% CI 0.748,0.803)"})
        self.assertTrue({0.775, 0.748, 0.803} <= trovati)


if __name__ == "__main__":
    unittest.main()
