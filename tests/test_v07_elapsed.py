import subprocess
import unittest
from unittest import mock

import vps_toolkit.health as health
from vps_toolkit.health import format_report, report_from_output

SAMPLE = """HOSTNAME=testbox
OS=Ubuntu 24.04 LTS
LOAD1=0.10
MEM_TOTAL_KB=1000000
MEM_AVAIL_KB=900000
DISK_PCT=10
FAILED_SERVICES=0
PENDING_UPDATES=0
SSH_FAILS_24H=0
REBOOT_REQUIRED=0
"""


class ElapsedTests(unittest.TestCase):
    def test_slow_flag(self):
        report = report_from_output("vps1", SAMPLE)
        report.elapsed_sec = 25.0
        self.assertTrue(any("slow response" in w for w in report.warnings))
        self.assertIn("time=25.0s", format_report(report))

    def test_fast_no_slow_flag(self):
        report = report_from_output("vps1", SAMPLE)
        report.elapsed_sec = 1.0
        self.assertFalse(any("slow" in w for w in report.warnings))

    def test_timeout_report_has_elapsed(self):
        with mock.patch.object(health.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="ssh", timeout=1)):
            report = health.check_host("vps1", timeout=1)
        self.assertTrue(report.error.startswith("timeout"))
        self.assertGreaterEqual(report.elapsed_sec, 0.0)


if __name__ == "__main__":
    unittest.main()
