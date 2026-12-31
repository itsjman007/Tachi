"""The real worker with a stand-in for MuMu: taps are only counted. python stand_in.py <job.json>  (used by test_worker.py)"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from crow import system
from crow.engine import core, worker


class Answer:
    returncode, stdout, stderr = 0, "", ""


def adb(*args):
    core.H.check()                                  # like the real one: pause and cancel are looked at before every command
    if "input" in args or "sendevent" in " ".join(map(str, args)):
        core.H.line("TAP " + " ".join(map(str, args)))
    return Answer()


def part(name):
    def go():
        for i in range(12):
            core.adb("shell", "input", "tap", str(i), name)
            core.time.sleep(0.1)
        if name == "value":
            raise ValueError("this page is new")
    return go


def dailies(configs):
    core._SPEED.update(gaps=[])
    core._daily_steps({k: part(k) for k in core.DAILY_STEPS})


core.adb, core.go_home, core.daily = adb, lambda *a, **k: True, dailies
core.connect = lambda: (core.load_configs(), [])
core.screenshot = core._capture = lambda: None
system.find_adb = lambda chosen="": sys.executable
worker.main(sys.argv[1])