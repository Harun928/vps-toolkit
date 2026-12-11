import unittest

from vps_toolkit.health import parse_health_output, report_from_output

HEALTHY = """\
HOSTNAME=testbox
OS=Ubuntu 24.04 LTS
UPTIME_SEC=86400
LOAD1=0.12
MEM_TOTAL_KB=2097152
MEM_AVAIL_KB=1500000
DISK_PCT=42
FAILED_SERVICES=0
PENDING_UPDATES=3
SSH_FAILS_24H=2
REBOOT_REQUIRED=0
"""

SICK = """\
HOSTNAME=sickbox
OS=Ubuntu 22.04.5 LTS
UPTIME_SEC=100
LOAD1=3.40
MEM_TOTAL_KB=1000000
MEM_AVAIL_KB=50000
DISK_PCT=91
FAILED_SERVICES=2
PENDING_UPDATES=77
SSH_FAILS_24H=120
REBOOT_REQUIRED=1
"""


class HealthTests(unittest.TestCase):
    def test_parse(self):
        raw = parse_health_output(HEALTHY)
        self.assertEqual(raw["OS"], "Ubuntu 24.04 LTS")
        self.assertEqual(raw["DISK_PCT"], "42")

    def test_healthy_report_has_no_warnings(self):
        report = report_from_output("vps1", HEALTHY)
        self.assertEqual(report.hostname, "testbox")
        self.assertTrue(report.ok)
        self.assertEqual(report.warnings, [])

    def test_sick_report_warns_on_every_threshold(self):
        report = report_from_output("vps2", SICK)
        self.assertFalse(report.ok)
        joined = " ".join(report.warnings)
        self.assertIn("memory", joined)
        self.assertIn("disk", joined)
        self.assertIn("failed", joined)
        self.assertIn("SSH", joined)
        self.assertIn("reboot", joined)

    def test_empty_output_defaults(self):
        report = report_from_output("vps3", "")
        self.assertEqual(report.disk_pct, -1)
        self.assertEqual(report.mem_avail_pct, -1)


if __name__ == "__main__":
    unittest.main()
