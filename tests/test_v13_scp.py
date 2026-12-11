import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import vps_toolkit.cli as cli


class SendFetchTests(unittest.TestCase):
    def test_send_missing_local_errors(self):
        args = SimpleNamespace(config="/tmp/cfg", alias="vps1", local_path="/nonexistent/file.bin", remote_path=None)
        self.assertEqual(cli.cmd_send(args), 1)

    def test_fetch_builds_scp_command(self):
        args = SimpleNamespace(config="/tmp/mycfg", alias="vps1", remote_path="/var/log/app.log", local_path="app.log")
        with mock.patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            code = cli.cmd_fetch(args)
        self.assertEqual(code, 0)
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[0], "scp")
        self.assertIn("vps1:/var/log/app.log", cmd)
        self.assertIn("app.log", cmd)
        self.assertIn("/tmp/mycfg", cmd)

    def test_send_builds_scp_command(self):
        with tempfile.TemporaryDirectory() as td:
            local = Path(td) / "f.bin"
            local.write_text("x", encoding="utf-8")
            args = SimpleNamespace(config="/tmp/mycfg", alias="vps1", local_path=str(local), remote_path="/tmp/")
            with mock.patch.object(cli.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
                code = cli.cmd_send(args)
            self.assertEqual(code, 0)
            cmd = run.call_args[0][0]
            self.assertIn("vps1:/tmp/", cmd)


if __name__ == "__main__":
    unittest.main()
