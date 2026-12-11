import unittest
from types import SimpleNamespace
from unittest import mock

import vps_toolkit.cli as cli


class WatchTests(unittest.TestCase):
    def test_watch_loop_iterations(self):
        calls = []
        sleeps = []
        def run_once():
            calls.append(1)
            return 3
        code = cli.watch_loop(run_once, interval=5, iterations=2, sleep_fn=lambda s: sleeps.append(s), print_fn=lambda s="": None)
        self.assertEqual(code, 3)
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleeps, [5])

    def test_watch_loop_keyboard_interrupt(self):
        def run_once():
            raise KeyboardInterrupt
        code = cli.watch_loop(run_once, interval=5, sleep_fn=lambda s: None, print_fn=lambda s="": None)
        self.assertEqual(code, 130)

    def test_cmd_check_watch_dispatch(self):
        args = SimpleNamespace(watch=True, interval=7, watch_iterations=1)
        with mock.patch.object(cli, "watch_loop", return_value=5) as wl:
            code = cli.cmd_check(args)
        self.assertEqual(code, 5)
        self.assertEqual(wl.call_args[1]["interval"], 7)
        self.assertEqual(wl.call_args[1]["iterations"], 1)

    def test_parser_watch_defaults(self):
        args = cli.build_parser().parse_args(["check", "--watch"])
        self.assertTrue(args.watch)
        self.assertEqual(args.interval, 60)


if __name__ == "__main__":
    unittest.main()
