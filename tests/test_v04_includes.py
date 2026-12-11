import tempfile
import unittest
from pathlib import Path

from vps_toolkit.sshconfig import concrete_aliases, load_ssh_config


class IncludeTests(unittest.TestCase):
    def test_include_at_top_hosts_come_first(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            sub = td / "sub"
            sub.mkdir()
            (sub / "a.conf").write_text("Host included1\nHostName 203.0.113.21\nUser ubuntu\n", encoding="utf-8")
            main = td / "config"
            main.write_text("Include sub/*.conf\nHost main1\nHostName 203.0.113.22\n", encoding="utf-8")
            parsed = load_ssh_config(main)
            self.assertEqual(concrete_aliases(parsed), ["included1", "main1"])
            self.assertTrue(parsed.entries[0].source_file.endswith("a.conf"))

    def test_include_cycle_does_not_hang(self):
        with tempfile.TemporaryDirectory() as td:
            main = Path(td) / "config"
            main.write_text("Include config\nHost only1\nHostName 203.0.113.23\n", encoding="utf-8")
            parsed = load_ssh_config(main)
            self.assertEqual(concrete_aliases(parsed), ["only1"])


if __name__ == "__main__":
    unittest.main()
