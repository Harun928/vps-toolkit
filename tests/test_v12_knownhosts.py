import unittest

from vps_toolkit.sshconfig import diagnose, parse_ssh_config_text

CFG = "Host vps1\nHostName 203.0.113.1\nUser ubuntu\n"

KH = """203.0.113.1 ssh-ed25519 AAAA
198.51.100.9 ssh-ed25519 AAAA
|1|hashedvalue ssh-rsa AAAA
@revoked old.example ssh-rsa AAAA
"""


class KnownHostsTests(unittest.TestCase):
    def test_stale_entries_info(self):
        findings = diagnose(parse_ssh_config_text(CFG), known_hosts_text=KH)
        infos = [f.message for f in findings if f.severity == "info"]
        self.assertTrue(any("198.51.100.9" in m for m in infos))
        self.assertTrue(any("old.example" in m for m in infos))
        self.assertFalse(any("203.0.113.1" in m for m in infos))
        self.assertFalse(any("hashedvalue" in m for m in infos))


if __name__ == "__main__":
    unittest.main()
