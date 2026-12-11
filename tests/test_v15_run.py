import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import vps_toolkit.cli as cli


def fake_run(cmd, **kwargs):
    alias = cmd[-2] if len(cmd) >= 2 else ""
    # cmd is [..., alias, remote command tokens...]; find the alias after -F value
    idx = cmd.index("-F") + 2
    alias = cmd[idx]
    if alias == "vpsbad":
        return SimpleNamespace(returncode=3, stdout="", stderr="boom\n")
    return SimpleNamespace(returncode=0, stdout="ok from %s\n" % alias, stderr="")


class RunTests(unittest.TestCase):
    def make_cfg(self, td):
        cfg = Path(td) / "config"
        cfg.write_text("Host vps1\nHostName 203.0.113.1\n\nHost vpsbad\nHostName 203.0.113.2\n", encoding="utf-8")
        return cfg

    def test_run_mixed_results(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self.make_cfg(td)
            args = SimpleNamespace(config=str(cfg), hosts=["vps1,vpsbad"], tags=None, timeout=10, json=False, command=["--", "uptime"])
            out = io.StringIO()
            with mock.patch.object(cli.subprocess, "run", side_effect=fake_run):
                with contextlib.redirect_stdout(out):
                    code = cli.cmd_run(args)
            text = out.getvalue()
            self.assertEqual(code, 1)
            self.assertIn("vps1", text)
            self.assertIn("1/2 host(s) succeeded", text)

    def test_run_json(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self.make_cfg(td)
            args = SimpleNamespace(config=str(cfg), hosts=["vps1"], tags=None, timeout=10, json=True, command=["hostname"])
            out = io.StringIO()
            with mock.patch.object(cli.subprocess, "run", side_effect=fake_run):
                with contextlib.redirect_stdout(out):
                    code = cli.cmd_run(args)
            data = json.loads(out.getvalue().rsplit("1/1 host(s) succeeded", 1)[0])
            self.assertEqual(code, 0)
            self.assertEqual(data[0]["alias"], "vps1")


if __name__ == "__main__":
    unittest.main()
