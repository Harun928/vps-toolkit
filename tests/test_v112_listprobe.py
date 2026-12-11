import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import vps_toolkit.cli as cli
from vps_toolkit.probe import ProbeResult

CFG = "Host vps1\nHostName 203.0.113.1\nUser ubuntu\n"


class ListProbeTests(unittest.TestCase):
    def run_list(self, td, as_json=False):
        cfg = Path(td) / "config"
        cfg.write_text(CFG, encoding="utf-8")
        args = SimpleNamespace(config=str(cfg), tags=None, json=as_json, probe=True, probe_timeout=1.0)
        fake = ProbeResult(alias="vps1", hostname="203.0.113.1", port=22, ok=True, latency_ms=12.0)
        out = io.StringIO()
        with mock.patch.object(cli, "probe_entry", return_value=fake):
            with contextlib.redirect_stdout(out):
                code = cli.cmd_list(args)
        return code, out.getvalue()

    def test_text_probe_column(self):
        with tempfile.TemporaryDirectory() as td:
            code, out = self.run_list(td)
            self.assertEqual(code, 0)
            self.assertIn("PROBE", out)
            self.assertIn("UP 12.0ms", out)

    def test_json_probe_field(self):
        with tempfile.TemporaryDirectory() as td:
            code, out = self.run_list(td, as_json=True)
            self.assertEqual(code, 0)
            rows = json.loads(out)
            self.assertTrue(rows[0]["probe"]["ok"])
            self.assertNotIn("_probe_text", rows[0])


if __name__ == "__main__":
    unittest.main()
