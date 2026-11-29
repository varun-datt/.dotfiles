import importlib.machinery
import importlib.util
import io
import os
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "dotfiles", "dot_local", "bin", "executable_wait-exit")


def load():
    loader = importlib.machinery.SourceFileLoader("wait_exit", SCRIPT)
    spec = importlib.util.spec_from_loader("wait_exit", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def orphan_sleep(seconds):
    # Not our child, as a check started in another terminal is not the waiter's child.
    out = subprocess.run(["/bin/sh", "-c", f"sleep {seconds} >/dev/null 2>&1 & echo $!"],
                         capture_output=True, text=True, check=True)
    return int(out.stdout.strip())


def kill_quietly(pid):
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run(*args, timeout=20):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True,
                          timeout=timeout, stdin=subprocess.DEVNULL)


def start(*args):
    return subprocess.Popen([sys.executable, SCRIPT, *args], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL)


def finish(p):
    p.communicate(timeout=10)
    return p.returncode


def write_later(path, text, delay):
    def go():
        time.sleep(delay)
        with open(path, "w") as f:
            f.write(text)
    t = threading.Thread(target=go)
    t.start()
    return t


class Pid(unittest.TestCase):
    def test_returns_soon_after_the_process_ends(self):
        pid = orphan_sleep(1.5)
        self.addCleanup(kill_quietly, pid)
        t0 = time.monotonic()
        r = run("--pid", str(pid))
        took = time.monotonic() - t0
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, rf"^pid {pid} ended after \d+ s\n$")
        self.assertGreater(took, 1.2)
        self.assertLess(took, 2.9)

    def test_a_pid_already_gone_returns_at_once(self):
        p = subprocess.Popen(["/usr/bin/true"])
        p.wait()
        t0 = time.monotonic()
        r = run("--pid", str(p.pid))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, f"pid {p.pid} was not running\n")
        self.assertLess(time.monotonic() - t0, 2)

    def test_another_users_process_is_waited_on(self):
        r = run("--pid", "1", "--timeout", "0.5")
        self.assertEqual(r.returncode, 124, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "pid 1 still running after 0.5 s\n")

    def test_timeout_exits_124(self):
        pid = orphan_sleep(30)
        self.addCleanup(kill_quietly, pid)
        t0 = time.monotonic()
        r = run("--pid", str(pid), "--timeout", "0.5")
        self.assertEqual(r.returncode, 124)
        self.assertEqual(r.stdout, f"pid {pid} still running after 0.5 s\n")
        self.assertLess(time.monotonic() - t0, 3)

    def test_two_waiters_on_one_process_both_return(self):
        pid = orphan_sleep(1)
        self.addCleanup(kill_quietly, pid)
        a, b = start("--pid", str(pid)), start("--pid", str(pid))
        self.assertEqual(finish(a), 0)
        self.assertEqual(finish(b), 0)

    def test_cancel_exits_130_without_a_traceback(self):
        pid = orphan_sleep(30)
        self.addCleanup(kill_quietly, pid)
        p = start("--pid", str(pid))
        time.sleep(0.5)
        p.send_signal(signal.SIGINT)
        out, err = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 130)
        self.assertNotIn("Traceback", err)
        self.assertIn("cancelled", err)


class PollFallback(unittest.TestCase):
    def setUp(self):
        self.mod = load()

    def test_the_poll_ends_gone_and_times_out(self):
        pid = orphan_sleep(1)
        self.addCleanup(kill_quietly, pid)
        self.assertEqual(self.mod.wait_pid_poll(pid, None), "ended")
        self.assertEqual(self.mod.wait_pid_poll(pid, None), "gone")
        self.assertEqual(self.mod.wait_pid_poll(1, time.monotonic() + 0.3), "timeout")

    def test_it_is_used_without_kqueue_or_pidfd(self):
        with mock.patch.object(self.mod, "select", mock.Mock(spec=[])), \
                mock.patch.object(self.mod, "os", mock.Mock(spec=["kill"], kill=os.kill)), \
                mock.patch.object(self.mod, "wait_pid_poll", return_value="ended") as poll:
            self.assertEqual(self.mod.wait_pid(1, None), "ended")
        poll.assert_called_once_with(1, None)


class File(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "check.exit")

    def test_exits_with_the_code_written(self):
        t = write_later(self.path, "2\n", 0.5)
        r = run("--file", self.path)
        t.join()
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, f"{self.path}: exit 2\n")

    def test_zero_is_success(self):
        t = write_later(self.path, "0\n", 0.2)
        r = run("--file", self.path)
        t.join()
        self.assertEqual(r.returncode, 0)

    def test_an_empty_or_partial_file_keeps_it_waiting(self):
        open(self.path, "w").close()
        p = start("--file", self.path)
        time.sleep(0.6)
        self.assertIsNone(p.poll(), "returned on an empty file")
        with open(self.path, "w") as f:
            f.write("exit")
        time.sleep(0.6)
        self.assertIsNone(p.poll(), "returned on text that is not a number")
        with open(self.path, "w") as f:
            f.write("7\n")
        p.communicate(timeout=10)
        self.assertEqual(p.returncode, 7)

    def test_a_file_from_an_earlier_run_is_read_at_once(self):
        with open(self.path, "w") as f:
            f.write("3\n")
        t0 = time.monotonic()
        r = run("--file", self.path)
        self.assertEqual(r.returncode, 3)
        self.assertLess(time.monotonic() - t0, 2)

    def test_a_code_out_of_range_fails(self):
        with open(self.path, "w") as f:
            f.write("256\n")
        r = run("--file", self.path)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not an exit code", r.stdout)

    def test_timeout_exits_124(self):
        r = run("--file", self.path, "--timeout", "0.5")
        self.assertEqual(r.returncode, 124)
        self.assertEqual(r.stdout, f"{self.path}: no exit code after 0.5 s\n")

    def test_two_waiters_on_one_file_both_return(self):
        a, b = start("--file", self.path), start("--file", self.path)
        time.sleep(0.3)
        with open(self.path, "w") as f:
            f.write("4\n")
        self.assertEqual(finish(a), 4)
        self.assertEqual(finish(b), 4)


class Dots(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "check.exit")

    def test_dots_while_waiting_then_the_failed_code_ends_the_wait(self):
        t = write_later(self.path, "1\n", 0.9)
        r = run("--file", self.path, "--dots", "0.2")
        t.join()
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stdout, rf"^\.{{2,}}\n{self.path}: exit 1\n$")

    def test_a_code_already_written_prints_no_dots(self):
        with open(self.path, "w") as f:
            f.write("0\n")
        r = run("--file", self.path, "--dots", "0.2")
        self.assertEqual(r.stdout, f"{self.path}: exit 0\n")

    def test_the_timeout_still_applies(self):
        t0 = time.monotonic()
        r = run("--file", self.path, "--dots", "0.2", "--timeout", "0.7")
        self.assertEqual(r.returncode, 124)
        self.assertLess(time.monotonic() - t0, 2.5)
        self.assertRegex(r.stdout, rf"^\.+\n{self.path}: no exit code after 0.7 s\n$")

    def test_a_pid_that_ends_between_dots_is_ended_not_gone(self):
        pid = orphan_sleep(1)
        self.addCleanup(kill_quietly, pid)
        r = run("--pid", str(pid), "--dots", "0.3")
        self.assertEqual(r.returncode, 0)
        self.assertRegex(r.stdout, rf"^\.+\npid {pid} ended after \d+ s\n$")

    def test_dots_must_be_positive(self):
        r = run("--file", self.path, "--dots", "0")
        self.assertEqual(r.returncode, 2)

    def test_a_pid_gone_after_a_dot_is_reported_ended(self):
        mod = load()
        with mock.patch.object(mod, "wait_pid", side_effect=["timeout", "gone"]), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(mod.main(["--pid", "5", "--dots", "0.01"]), 0)
        self.assertRegex(out.getvalue(), r"^\.\npid 5 ended after \d+ s\n$")


class Log(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "check.exit")
        self.log = os.path.join(self.tmp.name, "check.log")

    def append(self, text):
        with open(self.log, "a") as f:
            f.write(text)

    def test_progress_shows_the_newest_log_line(self):
        self.append("\x1b[32m RUN  phase one\x1b[0m\n")
        p = start("--file", self.path, "--log", self.log, "--every", "0.5")
        time.sleep(1.5)
        self.append(" RUN  phase two\n")
        time.sleep(1.5)
        with open(self.path, "w") as f:
            f.write("0\n")
        out, _ = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 0)
        self.assertRegex(out, r"\[0:0\d\] RUN  phase one\n")
        self.assertRegex(out, r"\[0:0\d\] RUN  phase two\n")
        self.assertNotIn(".", out.replace(self.path, ""))

    def test_a_failure_line_shows_before_the_command_ends(self):
        p = start("--file", self.path, "--log", self.log, "--every", "60")
        self.addCleanup(lambda: p.poll() is None and (p.kill(), p.communicate()))
        self.append(" \u2713 passes\n FAIL  tests/runs.test.ts > refused\n")
        ready, _, _ = select.select([p.stdout], [], [], 5)
        self.assertTrue(ready, "no failure line within 5 s")
        seen = p.stdout.readline()
        self.assertIsNone(p.poll())
        self.assertRegex(seen, r"^\[0:0\d\] failure: FAIL  tests/runs.test.ts > refused\n$")
        with open(self.path, "w") as f:
            f.write("1\n")
        self.assertEqual(finish(p), 1)

    def test_a_last_line_without_a_newline_is_read_at_the_end(self):
        r = None
        t = write_later(self.path, "1\n", 1.5)
        self.append("  1 failed")
        r = run("--file", self.path, "--log", self.log)
        t.join()
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stdout, r"failure: 1 failed\n")

    def test_a_missing_log_says_so_and_bad_options_exit_2(self):
        t = write_later(self.path, "0\n", 1.5)
        r = run("--file", self.path, "--log", self.log, "--every", "0.5")
        t.join()
        self.assertIn(f"nothing in {self.log} yet", r.stdout)
        for args in (["--every", "0"], ["--fail", "("]):
            with self.subTest(args=args):
                self.assertEqual(run("--file", self.path, "--log", self.log, *args).returncode, 2)

    def test_a_log_that_never_appears_or_is_deleted_stops_the_wait(self):
        r = run("--file", self.path, "--log", self.log, "--missing", "2", timeout=15)
        self.assertEqual(r.returncode, 125, r.stdout + r.stderr)
        self.assertIn(f"{self.log} has not existed for 2 s: the command never started", r.stdout)
        self.append("started\n")
        threading.Timer(1, os.remove, [self.log]).start()
        r = run("--file", self.path, "--log", self.log, "--missing", "2", timeout=15)
        self.assertEqual(r.returncode, 125, r.stdout + r.stderr)
        self.assertEqual(run("--file", self.path, "--log", self.log, "--missing", "-1").returncode, 2)

    def test_a_pid_gone_at_the_start_was_not_running(self):
        mod = load()
        with mock.patch.object(mod, "wait_pid", return_value="gone"), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(mod.main(["--pid", "5", "--log", self.log]), 0)
        self.assertEqual(out.getvalue(), "pid 5 was not running\n")


class Stall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "run.exit")
        self.log = os.path.join(self.tmp.name, "run.log")

    def command(self, code):
        # The command holds the log open, as `cmd > L 2>&1` does, and is not the waiter's child.
        with open(self.log, "a") as out:
            p = subprocess.Popen([sys.executable, "-c", code], stdout=out, stderr=out,
                                 stdin=subprocess.DEVNULL)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        return p

    def test_a_silent_idle_command_warns_then_stops_the_wait_and_is_left_running(self):
        p = self.command("import time; time.sleep(600)")
        t0 = time.monotonic()
        r = run("--file", self.path, "--log", self.log, "--stall", "0.05", timeout=30)
        self.assertEqual(r.returncode, 125, r.stdout + r.stderr)
        self.assertLess(time.monotonic() - t0, 12)
        self.assertRegex(r.stdout, r"stalled\? no new output and no CPU use for 1\.5 s")
        self.assertRegex(r.stdout, r"stalled: no new output and no CPU use for 3 s\. The command was not stopped")
        self.assertIsNone(p.poll())

    def test_a_busy_silent_command_is_not_a_stall(self):
        self.command("while True: pass")
        t = write_later(self.path, "0\n", 6)
        r = run("--file", self.path, "--log", self.log, "--stall", "0.05", timeout=30)
        t.join()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("stalled", r.stdout)

    def test_a_command_still_writing_is_not_a_stall(self):
        self.command("import time\nfor i in range(60):\n    print(i, flush=True); time.sleep(0.5)")
        t = write_later(self.path, "0\n", 6)
        r = run("--file", self.path, "--log", self.log, "--stall", "0.05", timeout=30)
        t.join()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("stalled", r.stdout)

    def test_stall_zero_turns_it_off_and_a_negative_is_refused(self):
        self.command("import time; time.sleep(600)")
        t = write_later(self.path, "0\n", 5)
        r = run("--file", self.path, "--log", self.log, "--stall", "0", timeout=30)
        t.join()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(run("--file", self.path, "--log", self.log, "--stall", "-1").returncode, 2)

    def test_cpu_time_formats(self):
        mod = load()
        self.assertEqual(mod.cpu_seconds("0:00.65"), 0.65)
        self.assertEqual(mod.cpu_seconds("152:02.54"), 152 * 60 + 2.54)
        self.assertEqual(mod.cpu_seconds("1-02:03:04"), 86400 + 2 * 3600 + 3 * 60 + 4)


class Budget(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "run.exit")
        self.log = os.path.join(self.tmp.name, "run.log")
        open(self.log, "w").close()

    def lines(self, text, every, count):
        stop = threading.Event()

        def go():
            for _ in range(count):
                if stop.is_set():
                    return
                with open(self.log, "a") as f:
                    f.write(text + "\n")
                time.sleep(every)
        t = threading.Thread(target=go, daemon=True)
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join()))
        return t

    def test_forecasts_are_read_from_progress_lines(self):
        mod = load()
        stryker = "Mutation testing 5% (elapsed: ~3m, remaining: ~1h 13m) 11/200 tested (0 survived, 0 timed out)"
        self.assertEqual(mod.forecast_seconds(stryker), 73 * 60)
        self.assertEqual(mod.forecast_seconds("remaining: ~57m"), 57 * 60)
        self.assertEqual(mod.forecast_seconds("ETA 4:05"), 245)
        self.assertEqual(mod.forecast_seconds("about 2 min 30 s left"), 150)
        self.assertEqual(mod.forecast_seconds("~90s remaining"), 90)
        for line in ("Mutation testing 0% (elapsed: <1m, remaining: n/a) 6/200 tested",
                     "elapsed: ~10m", "3 tests left", "files left: 12"):
            with self.subTest(line=line):
                self.assertIsNone(mod.forecast_seconds(line))

    def test_one_far_forecast_warns_and_a_second_in_a_row_stops(self):
        mod = load()
        p = mod.Progress(self.log, mod.FAIL, 60)
        b = mod.Budget(600, p)
        p.forecast, p.forecasts = p.start + 3600, 1
        self.assertEqual(b.check(True)[0], "warn")
        self.assertEqual(b.check(True), (None, None), "the same forecast counted twice")
        p.forecast, p.forecasts = p.start + 60, 2
        self.assertEqual(b.check(True), (None, None))
        p.forecast, p.forecasts = p.start + 3600, 3
        self.assertEqual(b.check(True)[0], "warn")
        p.forecast, p.forecasts = p.start + 3600, 4
        self.assertEqual(b.check(False), (None, None), "checked between progress lines")
        self.assertEqual(b.check(True)[0], "stop")

    def test_a_forecast_past_the_budget_stops_the_wait_and_leaves_the_command_running(self):
        self.lines("Mutation testing 5% (elapsed: <1m, remaining: ~1h 0m) 11/200 tested", 0.2, 100)
        r = run("--file", self.path, "--log", self.log, "--every", "0.5", "--budget", "5", timeout=30)
        self.assertEqual(r.returncode, 123, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"over budget\? the log forecasts 60\.0 min in all, past the 5 min budget")
        self.assertRegex(r.stdout, r"over budget: the log forecasts 60\.0 min in all, past the 5 min budget\. The command was not stopped")
        self.assertFalse(os.path.exists(self.path))

    def test_a_forecast_inside_the_budget_waits_for_the_end(self):
        self.lines("Mutation testing 50% (elapsed: <1m, remaining: ~1m) 100/200 tested", 0.2, 15)
        t = write_later(self.path, "0\n", 3)
        r = run("--file", self.path, "--log", self.log, "--every", "0.5", "--budget", "5", timeout=30)
        t.join()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("over budget", r.stdout)

    def test_the_budget_passing_stops_the_wait_without_a_forecast(self):
        t0 = time.monotonic()
        r = run("--file", self.path, "--log", self.log, "--budget", "0.03", timeout=30)
        self.assertEqual(r.returncode, 123, r.stdout)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertRegex(r.stdout, r"over budget: \d s have passed, past the 1\.8 s budget")

    def test_a_budget_needs_a_log_and_minutes_above_0(self):
        for args in (["--budget", "5"], ["--log", self.log, "--budget", "0"], ["--log", self.log, "--budget", "-1"]):
            with self.subTest(args=args):
                self.assertEqual(run("--file", self.path, *args).returncode, 2)


class Usage(unittest.TestCase):
    def test_bad_use_exits_2(self):
        for args in ([], ["--pid", "1", "--file", "x"], ["--pid", "abc"], ["--pid", "0"],
                     ["--pid", "-1"], ["--file", "x", "--timeout", "-1"]):
            with self.subTest(args=args):
                r = run(*args)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn("usage", r.stderr)

    def test_no_option_matches_processes_by_text(self):
        r = run("--help")
        self.assertNotRegex(r.stdout, r"--(pattern|name|match|grep)")


if __name__ == "__main__":
    unittest.main()
