import socket
import unittest

from vps_toolkit.probe import probe_entry, probe_tcp
from vps_toolkit.sshconfig import parse_ssh_config_text


class ProbeTests(unittest.TestCase):
    def test_open_port_ok(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        try:
            result = probe_tcp("127.0.0.1", port, timeout=2)
            self.assertTrue(result.ok)
            self.assertGreaterEqual(result.latency_ms, 0)
        finally:
            srv.close()

    def test_closed_port_down(self):
        probe_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe_sock.bind(("127.0.0.1", 0))
        port = probe_sock.getsockname()[1]
        probe_sock.close()
        result = probe_tcp("127.0.0.1", port, timeout=2)
        self.assertFalse(result.ok)
        self.assertTrue(result.error)

    def test_invalid_port_entry(self):
        parsed = parse_ssh_config_text("Host a\nHostName 127.0.0.1\nPort banana\n")
        result = probe_entry("a", parsed.entries[0], timeout=1)
        self.assertFalse(result.ok)
        self.assertIn("invalid port", result.error)


if __name__ == "__main__":
    unittest.main()
