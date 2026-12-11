import contextlib
import io
import unittest
from types import SimpleNamespace

from vps_toolkit.cli import build_parser, cmd_completions


class CompletionTests(unittest.TestCase):
    def run_comp(self, shell):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cmd_completions(SimpleNamespace(shell=shell))
        return code, out.getvalue()

    def test_bash_completion(self):
        code, out = self.run_comp("bash")
        self.assertEqual(code, 0)
        self.assertIn("_vps_toolkit", out)
        self.assertIn("deploy-key", out)

    def test_powershell_completion(self):
        code, out = self.run_comp("powershell")
        self.assertEqual(code, 0)
        self.assertIn("Register-ArgumentCompleter", out)

    def test_parser_wires_command(self):
        args = build_parser().parse_args(["completions", "bash"])
        self.assertEqual(args.shell, "bash")
        self.assertEqual(args.func.__name__, "cmd_completions")


if __name__ == "__main__":
    unittest.main()
