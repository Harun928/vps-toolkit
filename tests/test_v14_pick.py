import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import vps_toolkit.cli as cli


def scripted(inputs):
    it = iter(inputs)
    return lambda prompt="": next(it)


class PickTests(unittest.TestCase):
    def test_filter_then_number(self):
        out = io.StringIO()
        result = cli.choose_host(["web1", "db1", "web2"], input_fn=scripted(["web", "2"]), print_fn=lambda s="": out.write(str(s) + "\n"))
        self.assertEqual(result, "web2")

    def test_quit_returns_none(self):
        result = cli.choose_host(["a"], input_fn=scripted(["q"]), print_fn=lambda s="": None)
        self.assertIsNone(result)

    def test_exact_alias_input(self):
        result = cli.choose_host(["web1", "db1"], input_fn=scripted(["db1"]), print_fn=lambda s="": None)
        self.assertEqual(result, "db1")

    def test_invalid_number_then_valid(self):
        result = cli.choose_host(["a", "b"], input_fn=scripted(["9", "1"]), print_fn=lambda s="": None)
        self.assertEqual(result, "a")

    def test_cmd_pick_dry_run(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text("Host vps9\nHostName 203.0.113.9\n", encoding="utf-8")
            args = SimpleNamespace(config=str(cfg), tags=None, dry_run=True)
            out = io.StringIO()
            with mock.patch.object(cli, "choose_host", return_value="vps9"):
                with contextlib.redirect_stdout(out):
                    code = cli.cmd_pick(args)
        self.assertEqual(code, 0)
        self.assertIn("Selected: vps9", out.getvalue())


if __name__ == "__main__":
    unittest.main()
