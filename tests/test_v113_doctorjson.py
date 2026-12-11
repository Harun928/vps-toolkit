import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from vps_toolkit.cli import build_parser, cmd_doctor


class DoctorJsonTests(unittest.TestCase):
    def test_json_output_and_exit_code(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config"
            cfg.write_text("Host vps1\nHostName 203.0.113.1\nIdentityFile %s\n" % (Path(td) / "missingkey"), encoding="utf-8")
            args = SimpleNamespace(config=str(cfg), strict=False, known_hosts=None, json=True)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cmd_doctor(args)
            data = json.loads(out.getvalue())
            self.assertEqual(code, 1)
            self.assertGreaterEqual(data["errors"], 1)
            self.assertTrue(any("not found" in f["message"] for f in data["findings"]))

    def test_parser_json_default_false(self):
        args = build_parser().parse_args(["doctor"])
        self.assertFalse(args.json)


if __name__ == "__main__":
    unittest.main()
