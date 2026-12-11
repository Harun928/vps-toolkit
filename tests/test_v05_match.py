import unittest

from vps_toolkit.sshconfig import diagnose, parse_ssh_config_text


class MatchDoctorTests(unittest.TestCase):
    def test_global_match_flagged(self):
        text = "Match host *.example.com\n    User admin\nHost a\nHostName 203.0.113.1\n"
        findings = diagnose(parse_ssh_config_text(text))
        self.assertTrue(any("Match block present" in f.message for f in findings))

    def test_host_match_flagged(self):
        text = "Host a\nHostName 203.0.113.1\nMatch user bob\n"
        findings = diagnose(parse_ssh_config_text(text))
        self.assertTrue(any("Match block present" in f.message and f.alias == "a" for f in findings))

    def test_no_match_no_warning(self):
        text = "Host a\nHostName 203.0.113.1\n"
        findings = diagnose(parse_ssh_config_text(text))
        self.assertFalse(any("Match block" in f.message for f in findings))


if __name__ == "__main__":
    unittest.main()
