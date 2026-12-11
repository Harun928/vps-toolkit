import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import vps_toolkit.cli as cli
from vps_toolkit.sshconfig import parse_effective_config

G_OUTPUT = """hostname 203.0.113.5
user ubuntu
port 22
identityfile ~/.ssh/k1
identityfile ~/.ssh/k2
proxyjump bastion
"""


class ShowEditTests(unittest.TestCase):
    def test_parse_effective(self):
        eff = parse_effective_config(G_OUTPUT)
        self.assertEqual(eff["hostname"], "203.0.113.5")
        self.assertEqual(eff["identityfile"], ["~/.ssh/k1", "~/.ssh/k2"])

    def test_cmd_show_json(self):
        fake = SimpleNamespace(returncode=0, stdout=G_OUTPUT, stderr="")
        out = io.StringIO()
        args = SimpleNamespace(config="/tmp/cfg", alias="vps5", json=True)
        with mock.patch.object(cli.subprocess, "run", return_value=fake):
            with contextlib.redirect_stdout(out):
                code = cli.cmd_show(args)
        self.assertEqual(code, 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["proxyjump"], "bastion")

    def test_editor_command_line_jump(self):
        self.assertEqual(cli.build_editor_command("vim", 12, "/tmp/config"), ["vim", "+12", "/tmp/config"])
        self.assertEqual(cli.build_editor_command("notepad", 12, "/tmp/config"), ["notepad", "/tmp/config"])
        self.assertEqual(cli.build_editor_command("code", 12, "/tmp/config"), ["code", "-g", "/tmp/config:12"])

    def test_cmd_edit_uses_editor_env(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text("Host vps9\nHostName 203.0.113.9\n", encoding="utf-8")
            args = SimpleNamespace(config=str(cfg), alias="vps9", editor=None)
            captured = {}
            def fake_run(cmd, **kwargs):
                captured["cmd"] = cmd
                return SimpleNamespace(returncode=0)
            with mock.patch.dict(os.environ, {"EDITOR": "vim"}):
                os.environ.pop("VISUAL", None)
                with mock.patch.object(cli.subprocess, "run", side_effect=fake_run):
                    code = cli.cmd_edit(args)
            self.assertEqual(code, 0)
            self.assertEqual(captured["cmd"][0], "vim")
            self.assertEqual(captured["cmd"][1], "+1")


if __name__ == "__main__":
    unittest.main()
