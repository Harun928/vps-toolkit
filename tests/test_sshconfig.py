import tempfile
import unittest
from pathlib import Path

from vps_toolkit.sshconfig import (
    add_host_to_config,
    classify_key_file,
    concrete_aliases,
    diagnose,
    find_duplicate_aliases,
    parse_ssh_config_file,
    parse_ssh_config_text,
)

SAMPLE = """\
Host vps1
HostName 203.0.113.1
Port 22
User ubuntu
IdentityFile ~/.ssh/k1
IdentitiesOnly yes

Host * 
ServerAliveInterval 30
"""


class ParseTests(unittest.TestCase):
    def test_parse_and_aliases(self):
        parsed = parse_ssh_config_text(SAMPLE)
        self.assertEqual(concrete_aliases(parsed), ["vps1"])
        entry = parsed.entries[0]
        self.assertEqual(entry.get("hostname"), "203.0.113.1")
        self.assertEqual(entry.get("USER"), "ubuntu")
        self.assertTrue(parsed.entries[-1].is_wildcard())

    def test_duplicate_aliases(self):
        parsed = parse_ssh_config_text(SAMPLE + "\nHost vps1\nHostName 203.0.113.9\n")
        self.assertIn("vps1", find_duplicate_aliases(parsed))


class ClassifyTests(unittest.TestCase):
    def test_classify(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            self.assertEqual(classify_key_file(str(td / "nope")), "missing")
            priv = td / "id"
            priv.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n", encoding="utf-8")
            self.assertEqual(classify_key_file(str(priv)), "private-key")
            pub = td / "id.pub"
            pub.write_text("ssh-ed25519 AAAA example\n", encoding="utf-8")
            self.assertEqual(classify_key_file(str(pub)), "public-key")
            junk = td / "junk"
            junk.write_text("not a key\n", encoding="utf-8")
            self.assertEqual(classify_key_file(str(junk)), "invalid-format")


class DiagnoseTests(unittest.TestCase):
    def test_doctor_flags_broken_key_and_duplicate(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            bad = td / "broken.key"
            bad.write_text("ssh-ed25519 AAAA not-the-private-key\n", encoding="utf-8")
            text = (
                "Host vps9\nHostName 203.0.113.9\nUser ubuntu\n"
                "IdentityFile %s\n\n" % bad
                + "Host vps9\nHostName 203.0.113.10\n"
            )
            findings = diagnose(parse_ssh_config_text(text))
            msgs = " ".join(f.message for f in findings)
            self.assertIn("public key", msgs)
            self.assertIn("multiple Host blocks", msgs)
            self.assertTrue(any(f.severity == "error" for f in findings))


class AddTests(unittest.TestCase):
    def test_add_inserts_before_wildcard_with_backup(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text(SAMPLE, encoding="utf-8")
            backup = add_host_to_config(cfg, "vps2", "203.0.113.2", "ubuntu", 2222, str(Path(td) / "k2"))
            self.assertIsNotNone(backup)
            self.assertTrue(backup.exists())
            parsed = parse_ssh_config_file(cfg)
            self.assertEqual(concrete_aliases(parsed), ["vps1", "vps2"])
            self.assertTrue(parsed.entries[-1].is_wildcard())
            entry = parsed.entries[1]
            self.assertEqual(entry.get("Port"), "2222")
            with self.assertRaises(ValueError):
                add_host_to_config(cfg, "vps2", "203.0.113.3", "ubuntu", 22, "x")


if __name__ == "__main__":
    unittest.main()
