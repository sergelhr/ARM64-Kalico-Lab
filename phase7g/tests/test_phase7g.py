import ast
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

root = Path(__file__).resolve().parents[2]
files = root / "phase7g/files"
sys.path[:0] = [str(files), str(root / "phase7e/overlay/files")]
import protocol_review as p
import protocol_report as report
import patch_protocol_ui as ui

IDLE = dict(is_config=0, crc=0, is_shutdown=0, move_count=0)


class FakeReader:
    def __init__(self, replies=None):
        self.replies = list(replies or [IDLE, IDLE])
        self.commands = []

    def send_with_response(self, command, response):
        self.commands.append((command, response))
        return self.replies.pop(0).copy()


class FakeSync:
    def __init__(self, progress=True, freq=400e6):
        self.last_clock = 10
        self.clock_est = (0, 0, freq)
        self.mcu_freq = 400e6
        self.progress = progress
        self.connected = False

    def connect(self, reader):
        self.connected = True

    def is_active(self):
        return True

    def advance(self):
        if self.progress:
            self.last_clock += int(self.mcu_freq)


class FakeTime:
    def __init__(self, sync):
        self.time = 10
        self.sync = sync

    def monotonic(self):
        return self.time

    def pause(self, value):
        self.time = value
        self.sync.advance()


def success(board):
    mcu, sha = report.BOARDS[board]
    return dict(p.base(board), status="identified",
                mcu=mcu, expected_mcu=mcu, app="Kalico",
                version="v2026.12.00-1-gd13618c6",
                dictionary_sha256=sha, expected_dictionary_sha256=sha,
                alias_present=True, mcu_matches=True, source_commit_matches=True,
                app_is_kalico=True, dictionary_matches=True,
                bench_protocol_compatible=True, config_before=IDLE.copy(),
                config_after=IDLE.copy(), clock_hz=400000000,
                estimated_clock_hz=400001000, clock_error_pct=0.00025,
                clock_progress_windows=5, observation_seconds=5.75)


class ReviewTests(unittest.TestCase):
    def test_native_scope_and_dictionaries(self):
        self.assertEqual(p.EXPECTED, {b: a[1] for b, a in report.BOARDS.items()})
        self.assertEqual(p.SCOPE, report.SCOPE)
        self.assertEqual(p.HOST_COMMIT, report.PIN)
        tree = ast.parse((files / "protocol_review.py").read_text())
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        self.assertFalse(attrs & {"reset", "flash", "connect_uart", "send", "raw_send", "setup_pin"})
        cmds = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute) and n.func.attr == "send_with_response"]
        self.assertEqual(len(cmds), 1)
        self.assertEqual([x.value for x in cmds[0].args], ["get_config", "config"])

    def test_progress(self):
        sync = FakeSync()
        reader = FakeReader()
        result = {}
        p.review_session(reader, FakeTime(sync), sync, result)
        self.assertEqual(reader.commands, [("get_config", "config")] * 2)
        self.assertEqual(result["clock_progress_windows"], 5)
        self.assertEqual(result["config_before"], result["config_after"])

    def test_no_clock_progress_rejected(self):
        sync = FakeSync(progress=False)
        with self.assertRaisesRegex(RuntimeError, "Insufficient"):
            p.review_session(FakeReader(), FakeTime(sync), sync, {})

    def test_frequency_deviation_rejected(self):
        for frequency in (390e6, float("nan"), 0):
            sync = FakeSync(freq=frequency)
            with self.assertRaises(RuntimeError):
                p.review_session(FakeReader(), FakeTime(sync), sync, {})

    def test_configured_and_shutdown_rejected_before_clock(self):
        for key in ("is_config", "is_shutdown"):
            sync = FakeSync()
            reader = FakeReader([dict(IDLE, **{key: 1})])
            with self.assertRaisesRegex(RuntimeError, "configured or shut down"):
                p.review_session(reader, FakeTime(sync), sync, {})
            self.assertFalse(sync.connected)

    def test_config_change_rejected(self):
        sync = FakeSync()
        with self.assertRaisesRegex(RuntimeError, "changed"):
            p.review_session(FakeReader([IDLE, dict(IDLE, crc=2)]), FakeTime(sync), sync, {})

    def test_reject_false_pass(self):
        for board in p.BOARDS:
            d = success(board)
            self.assertTrue(report.passed(d))
            report.normalize(d, board, 0)
            for key, bad in (("dictionary_sha256", "0"*64), ("app", "Klipper"),
                             ("protocol_compatible", True), ("clock_progress_windows", 1),
                             ("clock_error_pct", 3), ("estimated_clock_hz", 300e6),
                             ("config_after", dict(IDLE, is_config=1))):
                wrong = dict(d, **{key: bad})
                self.assertFalse(report.passed(wrong))
                with self.assertRaises(ValueError):
                    report.normalize(wrong, board, 0)
            with self.assertRaises(ValueError):
                report.normalize(d, board, 1)

    def test_aggregate_never_qualifies_machine(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for b in p.BOARDS:
                (base / (b + ".json")).write_text(json.dumps(success(b)))
            (base / "beacon-revh.json").write_text(json.dumps(report.fallback("beacon-revh")))
            a = report.aggregate(base, base)
            self.assertTrue(a["both_read_only_protocols_passed"])
            for name in ("beacon_usb_identified", "full_mcu_protocol_tested",
                         "hardware_tested", "printer_config_activated", "operational"):
                self.assertFalse(a[name])

    def test_beacon_missing(self):
        with tempfile.TemporaryDirectory() as d:
            b = p.beacon_usb(Path(d), Path(d))
            self.assertEqual(b["status"], "unavailable")
            self.assertFalse(report.passed(b))

    def test_ui_read_only(self):
        self.assertIn("bench_protocol_compatible: z.boolean().optional()", ui.NEW_ROUTE)
        self.assertIn("protocol_compatible: z.null()", ui.NEW_ROUTE)
        self.assertIn("fs.readFileSync", ui.NEW_ROUTE)
        self.assertNotIn("useMutation", ui.NEW_PANEL)
        self.assertNotIn("writeFile", ui.NEW_ROUTE)
        self.assertIn("cross-MCU scheduling", ui.NEW_PANEL)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel, content in (("src/server/routers/mcu.ts", ui.ROUTE),
                                 ("src/components/setup-steps/mcu/flash.tsx", ui.PANEL),
                                 ("src/server/trpc.ts", '"mcu.firmwareReview"')):
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            ui.patch(root)
            self.assertEqual((root / "src/server/routers/mcu.ts").read_text(), ui.NEW_ROUTE)
            self.assertEqual((root / "src/components/setup-steps/mcu/flash.tsx").read_text(), ui.NEW_PANEL)
            with self.assertRaises(RuntimeError):
                ui.patch(root)

    def test_explicit_operator_and_no_service_changes(self):
        s = (files / "ratos-kalico-protocol-review").read_text()
        self.assertIn("--bench-isolated", s)
        self.assertIn("== inactive", s)
        self.assertIn("ratos-kalico-firmware-review.lock", s)
        self.assertNotIn("systemctl stop", s)
        self.assertNotIn("systemctl start", s)
        self.assertNotIn("dfu-util", s)

    @unittest.skipUnless(os.environ.get("KALICO_CLOCKSYNC_SOURCE"), "provide pinned upstream clock module for native fake-transport test")
    def test_actual_native_clock_sync(self):
        spec = importlib.util.spec_from_file_location("native_clock", os.environ["KALICO_CLOCKSYNC_SOURCE"])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        class Reactor:
            NEVER = float("inf")
            NOW = 0
            time = 10.
            timer = None
            due = NEVER

            def monotonic(self):
                return self.time

            def register_timer(self, callback):
                self.timer = callback
                return callback

            def update_timer(self, timer, due):
                self.due = max(self.time, due)

            def pause(self, until):
                while self.due <= until:
                    self.time = self.due
                    self.due = self.timer(self.time)
                self.time = until

        reactor = Reactor()
        freq = 400000000

        class Reader:
            msgparser = SimpleNamespace(get_constant_float=lambda name: freq,
                                        create_command=lambda name: name)
            callbacks = {}
            commands = []

            def get_msgparser(self):
                return self.msgparser

            def get_ticks(self):
                t = reactor.monotonic()
                return {"clock": int(t * freq) & 0xffffffff, "high": int(t * freq) >> 32,
                        "#sent_time": t, "#receive_time": t + 0.0002}

            def send_with_response(self, cmd, response):
                self.commands.append(cmd)
                if cmd == "get_config":
                    return IDLE.copy()
                if cmd in ("get_uptime", "get_clock"):
                    return self.get_ticks()
                raise AssertionError(cmd)

            def set_clock_est(self, *args):
                pass

            def alloc_command_queue(self):
                return object()

            def register_response(self, callback, name):
                self.callbacks[name] = callback

            def raw_send(self, cmd, *args):
                self.commands.append(cmd)
                if cmd != "get_clock":
                    raise AssertionError(cmd)
                self.callbacks["clock"](self.get_ticks())

        reader = Reader()
        sync = module.ClockSync(reactor)
        result = {}
        p.review_session(reader, reactor, sync, result)
        self.assertGreaterEqual(result["clock_progress_windows"], 4)
        self.assertLess(result["clock_error_pct"], .01)
        self.assertEqual(set(reader.commands), {"get_config", "get_uptime", "get_clock"})
        sync.disconnect()


if __name__ == "__main__":
    unittest.main()
