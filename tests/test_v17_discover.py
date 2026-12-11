import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from vps_toolkit.cli import cmd_discover
from vps_toolkit.sshconfig import known_hosts_candidates, parse_ssh_config_text

CFG = "Host vps1\nHostName 203.0.113.1\n"
KH = """203.0.113.1 ssh-ed25519 AAAA
vps1 ssh-ed25519 AAAA
198.51.100.9 ssh-ed25519 AAAA
[198.51.100.10]:2222 ssh-ed25519 AAAA
198.51.100.9 ssh-rsa BBBB
|1|hashed ssh-rsa AAAA
"""


class DiscoverTests(unittest.TestCase):
    def test_candidates(self):
        parsed = parse_ssh_config_text(CFG)
        self.assertEqual(known_hosts_candidates(parsed, KH), ["198.51.100.9", "198.51.100.10"])

    def test_cmd_discover(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            cfg = td / "config"
            cfg.write_text(CFG, encoding="utf-8")
            kh = td / "known_hosts"
            kh.write_text(KH, encoding="utf-8")
            out = io.StringIO()
            args = SimpleNamespace(config=str(cfg), known_hosts=str(kh), json=False)
            with contextlib.redirect_stdout(out):
                code = cmd_discover(args)
            self.assertEqual(code, 0)
            self.assertIn("198.51.100.9", out.getvalue())


if __name__ == "__main__":
    unittest.main()
