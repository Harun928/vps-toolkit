import unittest

from vps_toolkit.sshconfig import diagnose, parse_ssh_config_text


class ProxyJumpTests(unittest.TestCase):
    def test_undefined_alias_warns(self):
        text = "Host a\nHostName 203.0.113.1\nProxyJump missingbastion\n"
        findings = diagnose(parse_ssh_config_text(text))
        self.assertTrue(any("undefined alias" in f.message for f in findings))

    def test_external_jump_host_ok(self):
        text = "Host a\nHostName 203.0.113.1\nProxyJump bastion.example.com\n"
        findings = diagnose(parse_ssh_config_text(text))
        self.assertFalse(any("undefined alias" in f.message for f in findings))

    def test_self_jump_error(self):
        text = "Host a\nHostName 203.0.113.1\nProxyJump a\n"
        findings = diagnose(parse_ssh_config_text(text))
        self.assertTrue(any("points to itself" in f.message for f in findings))

    def test_loop_detected(self):
        text = (
            "Host a\nHostName 203.0.113.1\nProxyJump b\n\n"
            "Host b\nHostName 203.0.113.2\nProxyJump a\n"
        )
        findings = diagnose(parse_ssh_config_text(text))
        self.assertTrue(any("ProxyJump loop" in f.message for f in findings))


if __name__ == "__main__":
    unittest.main()
