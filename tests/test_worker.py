"""The worker as its own process, exactly as the app uses it, with a stand-in for MuMu."""
import json
import os
import subprocess
import sys
import time

import pytest

from crow import settings, system
from crow.engine import routines

HERE = os.path.dirname(os.path.abspath(__file__))


class Go:
    def __init__(self, tmp_path, *parts, **choices):
        a = settings.new_account()
        a["play"].update(choices)
        self.env = {**os.environ, "CROW_DATA": str(tmp_path), "PYTHONUTF8": "1"}
        r = routines.load("", system.paths()["starter"]) + [routines.whole({"name": "Mine", "targets": [routines.target(5, 6, 60), routines.target(7, 8, 60, 90, 80, 100)]})]
        routines.save(str(tmp_path / "routines.json"), r)
        job = tmp_path / "job.json"
        job.write_text(json.dumps({"account": a, "parts": list(parts), "test": True}))
        self.p = subprocess.Popen([sys.executable, os.path.join(HERE, "stand_in.py"), str(job)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", env=self.env)
        self.got = []

    def until(self, want):
        for line in self.p.stdout:
            e = json.loads(line)
            self.got.append(e)
            if want(e):
                return e
        raise AssertionError(f"ended first: {self.got[-3:]} {self.p.stderr.read()[-800:]}")

    def end(self):
        e = self.until(lambda e: e["event"] == "end")
        assert self.p.wait(5) == 0
        return e

    def send(self, word):
        self.p.stdin.write(word + "\n")
        self.p.stdin.flush()

    def steps(self):
        return [(e["name"], e["state"]) for e in self.got if e["event"] == "step"]

    def taps(self):
        return sum(e["event"] == "log" and e["text"].startswith("TAP") for e in self.got)


DAILY = {"mode": "daily", "args": ["ranked2", "value", "recharge"]}


def test_parts_run_in_the_chosen_order_and_a_failure_does_not_stop_the_rest(tmp_path):
    g = Go(tmp_path, DAILY)
    assert g.end()["state"] == "done"
    assert g.steps() == [("ranked2", "started"), ("ranked2", "done"), ("value", "started"), ("value", "failed"), ("recharge", "started"), ("recharge", "done")]
    state = json.loads(next(tmp_path.glob("state_*.json")).read_text())
    assert set(state["done"]) == {"ranked2", "recharge"} and list((tmp_path / "logs").glob("*.log"))


def test_pause_and_resume(tmp_path):
    g = Go(tmp_path, DAILY)
    g.until(lambda e: "TAP" in e.get("text", ""))
    g.send("pause")
    g.until(lambda e: e["event"] == "paused")
    n, t = g.taps(), time.time()
    time.sleep(1)
    g.send("resume")
    g.until(lambda e: e["event"] == "resumed")
    assert g.taps() == n and time.time() - t >= 1
    assert g.end()["state"] == "done" and g.taps() == 36


def test_cancel(tmp_path):
    g = Go(tmp_path, DAILY)
    g.until(lambda e: "TAP" in e.get("text", ""))
    g.send("cancel")
    t = time.time()
    assert g.end()["state"] == "cancelled" and time.time() - t < 1.5 and g.taps() < 6


def test_skip(tmp_path):
    g = Go(tmp_path, DAILY)
    g.until(lambda e: "TAP" in e.get("text", ""))
    g.send("skip")
    assert g.end()["state"] == "done" and g.steps()[:4] == [("ranked2", "started"), ("ranked2", "passed"), ("value", "started"), ("value", "failed")]


def test_a_routine_plays_the_chosen_number_of_rounds(tmp_path):
    g = Go(tmp_path, {"mode": "routine", "name": "Mine", "repeats": 3})
    assert g.end()["state"] == "done" and [e["n"] for e in g.got if e["event"] == "round"] == [1, 2, 3]
    assert sum("swipe 7 8 90 80" in e.get("text", "") for e in g.got) == 3


def test_problems_are_named(tmp_path):
    e = Go(tmp_path, {"mode": "routine", "name": "Nope"}).end()
    assert (e["state"], e["code"]) == ("error", "routine_missing")
    e = Go(tmp_path, {"mode": "daily", "args": ["nope"]}).end()
    assert (e["state"], e["code"]) == ("error", "unknown_step")

def test_a_test_tap_from_the_click_editor(tmp_path):
    g = Go(tmp_path, {"mode": "try", "steps": [{"do": "back", "wait": 0.1}, {"do": "shell", "x": 1}], "id": "ranked_all.back"})
    assert g.end()["state"] == "done" and sum("keyevent" in e.get("text", "") for e in g.got) == 1 and any(e["event"] == "tried" for e in g.got)
    e = Go(tmp_path, {"mode": "look"}).end()
    assert (e["state"], e["code"]) == ("error", "no_picture")
