import tempfile
import unittest
from pathlib import Path

from vps_toolkit.tunnels import load_state, prune_dead_tunnels, save_state, start_tunnel, stop_all_tunnels


class FakeProc:
    def __init__(self, pid):
        self.pid = pid

    def poll(self):
        return None


class TunnelOpsTests(unittest.TestCase):
    def test_stop_all(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "tunnels.json"
            start_tunnel(state, "/tmp/cfg", "a", "vps5", 8080, "127.0.0.1", 80, popen=lambda cmd, **kw: FakeProc(111))
            start_tunnel(state, "/tmp/cfg", "b", "vps5", 8081, "127.0.0.1", 81, popen=lambda cmd, **kw: FakeProc(222))
            killed = []
            stopped = stop_all_tunnels(state, kill_fn=lambda pid, sig: killed.append(pid), pid_exists_fn=lambda pid: pid in (111, 222))
            self.assertEqual([r["name"] for r in stopped], ["a", "b"])
            self.assertEqual(sorted(killed), [111, 222])
            self.assertEqual(load_state(state), [])

    def test_prune_dead(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "tunnels.json"
            save_state(state, [
                {"name": "aliveone", "alias": "vps5", "local_port": 8080, "remote_host": "127.0.0.1", "remote_port": 80, "dynamic": False, "pid": 4242, "started_at": "x"},
                {"name": "deadone", "alias": "vps5", "local_port": 8081, "remote_host": "127.0.0.1", "remote_port": 81, "dynamic": False, "pid": 9999, "started_at": "x"},
            ])
            removed = prune_dead_tunnels(state, pid_exists_fn=lambda pid: pid == 4242)
            self.assertEqual([r["name"] for r in removed], ["deadone"])
            self.assertEqual([r["name"] for r in load_state(state)], ["aliveone"])


if __name__ == "__main__":
    unittest.main()
