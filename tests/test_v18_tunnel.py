import tempfile
import unittest
from pathlib import Path

from vps_toolkit.tunnels import build_ssh_forward_command, load_state, start_tunnel, stop_tunnel


class FakeProc:
    def __init__(self, pid):
        self.pid = pid

    def poll(self):
        return None


class TunnelTests(unittest.TestCase):
    def test_build_commands(self):
        cmd = build_ssh_forward_command("/tmp/cfg", "vps5", 8080, "127.0.0.1", 80)
        self.assertIn("8080:127.0.0.1:80", cmd)
        self.assertEqual(cmd[-1], "vps5")
        dyn = build_ssh_forward_command("/tmp/cfg", "vps5", 1080, dynamic=True)
        self.assertIn("-D", dyn)
        self.assertIn("1080", dyn)

    def test_start_and_stop_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "tunnels.json"
            record = start_tunnel(state, "/tmp/cfg", "web", "vps5", 8080, "127.0.0.1", 80, popen=lambda cmd, **kw: FakeProc(4242))
            self.assertEqual(record["pid"], 4242)
            self.assertEqual(len(load_state(state)), 1)
            killed = []
            stopped = stop_tunnel(state, "web", kill_fn=lambda pid, sig: killed.append((pid, sig)), pid_exists_fn=lambda pid: True)
            self.assertEqual(stopped["name"], "web")
            self.assertEqual(killed[0][0], 4242)
            self.assertEqual(load_state(state), [])

    def test_duplicate_name_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "tunnels.json"
            start_tunnel(state, "/tmp/cfg", "web", "vps5", 8080, "127.0.0.1", 80, popen=lambda cmd, **kw: FakeProc(1))
            with self.assertRaises(ValueError):
                start_tunnel(state, "/tmp/cfg", "web", "vps5", 8081, "127.0.0.1", 80, popen=lambda cmd, **kw: FakeProc(2))


if __name__ == "__main__":
    unittest.main()
