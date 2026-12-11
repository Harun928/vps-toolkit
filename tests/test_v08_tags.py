import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from vps_toolkit.cli import cmd_list
from vps_toolkit.sshconfig import aliases_with_tags, parse_ssh_config_text, parse_tag_filter

CFG = """# Tags: Prod, web
Host web1
HostName 203.0.113.31

Host db1
HostName 203.0.113.32
"""


class TagTests(unittest.TestCase):
    def test_parse_tags(self):
        parsed = parse_ssh_config_text(CFG)
        self.assertEqual(parsed.entries[0].tags, ["Prod", "web"])
        self.assertEqual(parsed.entries[1].tags, [])

    def test_filter_case_insensitive(self):
        parsed = parse_ssh_config_text(CFG)
        self.assertEqual(aliases_with_tags(parsed, ["prod"]), ["web1"])
        self.assertEqual(aliases_with_tags(parsed, []), ["web1", "db1"])

    def test_parse_tag_filter(self):
        self.assertEqual(parse_tag_filter(["prod,web", "db"]), ["prod", "web", "db"])
        self.assertEqual(parse_tag_filter("prod"), ["prod"])
        self.assertEqual(parse_tag_filter(None), [])

    def test_list_filter(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text(CFG, encoding="utf-8")
            out = io.StringIO()
            args = SimpleNamespace(config=str(cfg), json=False, tags=["prod"])
            with contextlib.redirect_stdout(out):
                code = cmd_list(args)
            text = out.getvalue()
            self.assertEqual(code, 0)
            self.assertIn("web1", text)
            self.assertNotIn("db1", text)


if __name__ == "__main__":
    unittest.main()
