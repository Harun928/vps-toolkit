import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from vps_toolkit.cli import build_parser, cmd_deploy_key
from vps_toolkit.sshconfig import diagnose, parse_ssh_config_text


class DoctorV02Tests(unittest.TestCase):
    def test_crlf_warning(self):
        text = "Host a\nHostName 203.0.113.1\nUser ubuntu\n"
        findings = diagnose(parse_ssh_config_text(text), raw_text=text.replace("\n", "\r\n"))
        self.assertTrue(any("CRLF" in f.message for f in findings))

    def test_include_missing_warns(self):
        with tempfile.TemporaryDirectory() as td:
            text = "Include config.d/*.conf\nHost a\nHostName 203.0.113.1\n"
            findings = diagnose(parse_ssh_config_text(text), raw_text=text, config_dir=td)
            self.assertTrue(any("Include pattern" in f.message for f in findings))

    def test_include_existing_ok(self):
        with tempfile.TemporaryDirectory() as td:
            sub = Path(td) / "config.d"
            sub.mkdir()
            (sub / "x.conf").write_text("", encoding="utf-8")
            text = "Include config.d/*.conf\nHost a\nHostName 203.0.113.1\n"
            findings = diagnose(parse_ssh_config_text(text), raw_text=text, config_dir=td)
            self.assertFalse(any("Include pattern" in f.message for f in findings))


class DeployKeyTests(unittest.TestCase):
    def test_parser_wires_command(self):
        args = build_parser().parse_args(["deploy-key", "vps1"])
        self.assertEqual(args.alias, "vps1")
        self.assertEqual(args.func.__name__, "cmd_deploy_key")

    def test_missing_pubkey_returns_error(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text("Host vps1\nHostName 203.0.113.1\nIdentityFile %s\n" % (Path(td) / "missingkey"), encoding="utf-8")
            args = SimpleNamespace(config=str(cfg), alias="vps1", identity_file=None)
            self.assertEqual(cmd_deploy_key(args), 1)


if __name__ == "__main__":
    unittest.main()
