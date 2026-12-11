import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from vps_toolkit.cli import cmd_export
from vps_toolkit.health import report_from_output
from vps_toolkit.report import build_report, render_markdown

SAMPLE = """HOSTNAME=testbox
OS=Ubuntu 24.04 LTS
LOAD1=0.12
MEM_TOTAL_KB=2097152
MEM_AVAIL_KB=1500000
DISK_PCT=42
FAILED_SERVICES=0
PENDING_UPDATES=3
SSH_FAILS_24H=2
REBOOT_REQUIRED=0
"""


def fake_check(alias, timeout=60, config_path=None):
    return report_from_output(alias, SAMPLE)


class ExportTests(unittest.TestCase):
    def make_cfg(self, td):
        td = Path(td)
        key = td / "k1"
        key.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nx\n", encoding="utf-8")
        cfg = td / "config"
        cfg.write_text("Host vps1\nHostName 203.0.113.1\nUser ubuntu\nIdentityFile %s\n" % key, encoding="utf-8")
        return cfg

    def test_build_report_with_health(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self.make_cfg(td)
            report = build_report(cfg, include_check=True, check_fn=fake_check)
            self.assertEqual(len(report["hosts"]), 1)
            self.assertEqual(report["hosts"][0]["health"]["disk_pct"], 42)
            json.dumps(report)

    def test_render_markdown(self):
        with tempfile.TemporaryDirectory() as td:
            report = build_report(self.make_cfg(td))
            md = render_markdown(report)
            self.assertIn("# vps-toolkit fleet report", md)
            self.assertIn("vps1", md)

    def test_cmd_export_writes_json_file(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = self.make_cfg(td)
            out_path = Path(td) / "report.json"
            args = SimpleNamespace(config=str(cfg), check=False, timeout=60, format="json", output=str(out_path))
            self.assertEqual(cmd_export(args), 0)
            data = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["hosts"]), 1)


if __name__ == "__main__":
    unittest.main()
