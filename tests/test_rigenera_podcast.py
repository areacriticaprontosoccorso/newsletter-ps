"""EM: podcast rifatto per una corsa gia' uscita (workflow: rigenera_podcast)."""
import inspect
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

RADICE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))

import newsletter_rss as nr  # noqa: E402


class GeneraPodcast(unittest.TestCase):
    def _comando(self, *args, **kw):
        with tempfile.TemporaryDirectory() as d:
            esito, mp3 = os.path.join(d, "esito.json"), os.path.join(d, "a.mp3")

            def finto(comando, **_):
                finto.comando = comando
                open(mp3, "w").close()
                with open(esito, "w", encoding="utf-8") as f:
                    json.dump({"ok": True, "mp3": mp3}, f)
            with mock.patch.multiple(nr.cfg, PODCAST_ABILITATO=True, PODCAST_DIPENDENZE_OK=True,
                                     PODCAST_ESITO=esito), \
                    mock.patch.object(nr.subprocess, "run", side_effect=finto):
                self.assertEqual(nr.genera_podcast(*args, **kw), {"mp3": mp3})
        return finto.comando[2:]

    def test_corsa_normale_invariata(self):
        self.assertEqual(self._comando("archivio/x.json"), ["genera", "--archivio", "archivio/x.json"])

    def test_da_ripubblica(self):
        atteso = ["genera", "--archivio", os.path.join("archivio", "digest-s53-2026.json")]
        wl = {"settimana": 53, "anno": 2026}
        self.assertEqual(self._comando([{"pmid": "1"}], wl), atteso)
        self.assertEqual(self._comando([{"pmid": "1"}], wl, copione_file="c.json"),
                         atteso + ["--copione", "c.json"])
        self.assertIn("copione_file", inspect.signature(nr.genera_podcast).parameters)


class Workflow(unittest.TestCase):
    def test_ffmpeg_ha_un_ripiego_e_un_tempo_massimo(self):
        testo = (RADICE / ".github/workflows/newsletter.yml").read_text(encoding="utf-8")
        self.assertNotIn("apt-get", testo)
        self.assertIn("bash installa_ffmpeg.sh", testo)
        script = (RADICE / "installa_ffmpeg.sh").read_text(encoding="utf-8")
        for pezzo in ("--download-only", "sha256sum -c", "--max-time"):
            self.assertIn(pezzo, script)


if __name__ == "__main__":
    unittest.main()
