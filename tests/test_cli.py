import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from vps_toolkit.cli import main

CFG = """\
Host vps1
HostName 203.0.113.1
Port 22
User ubuntu
IdentityFile {key}
IdentitiesOnly yes

Host *
ServerAliveInterval 30
"""


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def test_list(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            key = td / "k1"
            key.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nx\n", encoding="utf-8")
            cfg = td / "config"
            cfg.write_text(CFG.format(key=key), encoding="utf-8")
            code, out = self.run_cli(["--config", str(cfg), "list"])
            self.assertEqual(code, 0)
            self.assertIn("vps1", out)
            self.assertIn("private-key", out)

    def test_doctor_clean_config(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            key = td / "k1"
            key.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nx\n", encoding="utf-8")
            cfg = td / "config"
            cfg.write_text(CFG.format(key=key), encoding="utf-8")
            code, out = self.run_cli(["--config", str(cfg), "doctor"])
            self.assertEqual(code, 0)
            self.assertIn("0 error(s)", out)

    def test_add_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text(CFG.format(key="~/.ssh/k1"), encoding="utf-8")
            before = cfg.read_text(encoding="utf-8")
            code, out = self.run_cli([
                "--config", str(cfg), "add", "vps9",
                "--hostname", "203.0.113.9", "--dry-run",
            ])
            self.assertEqual(code, 0)
            self.assertIn("Host vps9", out)
            self.assertEqual(cfg.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
