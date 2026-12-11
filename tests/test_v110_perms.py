import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from vps_toolkit.cli import cmd_doctor


@unittest.skipUnless(os.name == "posix", "POSIX permissions only")
class DoctorPermTests(unittest.TestCase):
    def run_doctor(self, cfg):
        out = io.StringIO()
        args = SimpleNamespace(config=str(cfg), strict=False, known_hosts=None)
        with contextlib.redirect_stdout(out):
            code = cmd_doctor(args)
        return code, out.getvalue()

    def test_loose_config_permissions_warn(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text("Host vps1\nHostName 203.0.113.1\n", encoding="utf-8")
            cfg.chmod(0o644)
            code, out = self.run_doctor(cfg)
            self.assertEqual(code, 0)
            self.assertIn("loose permissions", out)

    def test_strict_config_permissions_ok(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text("Host vps1\nHostName 203.0.113.1\n", encoding="utf-8")
            cfg.chmod(0o600)
            code, out = self.run_doctor(cfg)
            self.assertEqual(code, 0)
            self.assertNotIn("loose permissions", out)


if __name__ == "__main__":
    unittest.main()
