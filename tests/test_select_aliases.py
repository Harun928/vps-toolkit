import unittest

from vps_toolkit.cli import select_aliases
from vps_toolkit.sshconfig import parse_ssh_config_text

CFG = """# Tags: prod, web
Host web1
HostName 203.0.113.1

# Tags: db
Host db1
HostName 203.0.113.2

Host other1
HostName 203.0.113.3
"""


class SelectAliasesTests(unittest.TestCase):
    def setUp(self):
        self.parsed = parse_ssh_config_text(CFG)

    def test_all_when_nothing_selected(self):
        self.assertEqual(select_aliases(self.parsed), ["web1", "db1", "other1"])

    def test_explicit_hosts_passthrough(self):
        self.assertEqual(select_aliases(self.parsed, hosts=["db1"]), ["db1"])

    def test_tags_only(self):
        self.assertEqual(select_aliases(self.parsed, tags=["PROD"]), ["web1"])

    def test_hosts_intersected_with_tags(self):
        self.assertEqual(select_aliases(self.parsed, hosts=["web1", "db1"], tags=["prod"]), ["web1"])


if __name__ == "__main__":
    unittest.main()
