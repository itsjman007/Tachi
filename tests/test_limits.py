"""Gem limit, floors, switches, the stop when gems drop, pause, cancel and skip."""
import threading
import time

import pytest

from crow import settings
from crow.engine import core, hooks


class Out(list):
    def __call__(self, event, **d):
        self.append({"event": event, **d})


def new(tmp_path, gems=None, **choices):
    play = {**settings.profile("Everything"), "gem_limit": 1000, **choices}
    clock, out = hooks.Clock(), Out()
    h = hooks.make(core, play, hooks.State(str(tmp_path / "state.json"), lambda: "2026-12-31"), out, clock)
    clock.check = h.check
    h.reads = gems
    h.read_gems = lambda: h.reads
    h.home()
    return h, out, clock


def test_limit_counts_all_parts_together(tmp_path):
    h, _, _ = new(tmp_path, 50000)
    assert h.allow("Lovebird", 800) == ""
    h.spent("Lovebird", 800, "gems")
    assert h.allow("Market", 200) == "" and "daily limit" in h.allow("Market", 201)
    h.spent("Market", 200, "gems")
    assert "daily limit" in h.allow("Quick Autoplay", 1)


def test_limit_survives_a_new_run_on_the_same_day(tmp_path):
    h, _, _ = new(tmp_path, 50000)
    h.spent("Lovebird", 900, "gems")
    h, _, _ = new(tmp_path, 49100)
    assert "daily limit" in h.allow("Market", 101) and h.allow("Market", 100) == ""


def test_unknown_price_needs_room_and_is_corrected(tmp_path):
    h, _, _ = new(tmp_path, 50000)
    assert h.allow("Sweep All", None) == ""
    h.spent("Sweep All", None, "gems")
    assert "daily limit" in h.allow("Market", 600)
    h.reads = 49970                                 # it was 30, not 500
    h.home()
    assert h.run_gems == 30 and h.allow("Market", 970) == "" and "daily limit" in h.allow("Market", 971)
    h.spent("Market", 600, "gems")
    assert "price is not shown" in h.allow("Path of Trials offer", None)


def test_gems_that_came_in_do_not_hide_what_was_spent(tmp_path):
    h, _, _ = new(tmp_path, 1000, gem_limit=5000)
    h.spent("Lovebird", 400, "gems")
    h.reads = 3000
    h.home()
    assert h.run_gems == 400


def test_floor(tmp_path):
    h, _, _ = new(tmp_path, 1500, gem_limit=100000, gem_floor=1000)
    assert h.allow("Lovebird", 500) == "" and "keep 1,000" in h.allow("Lovebird", 501)
    h.spent("Lovebird", 400, "gems")
    assert "keep" in h.allow("Lovebird", 101)


def test_no_spending_without_a_readable_balance(tmp_path):
    h, _, _ = new(tmp_path, None)
    assert "could not be read" in h.allow("Market", 5)
    h, _, _ = new(tmp_path, None, limit_on=False)
    assert h.allow("Market", 5) == ""               # Jman's way: no limit, no floor


@pytest.mark.parametrize("what,key", hooks.SWITCH.items())
def test_each_switch(tmp_path, what, key):
    h, _, _ = new(tmp_path, 90000, **{key: False})
    assert "turned off" in h.allow(what, 1) and all(h.allow(w, 1) == "" for w in hooks.SWITCH if w != what)


def test_stop_when_gems_drop(tmp_path):
    h, _, _ = new(tmp_path, 5000, gem_drop=300)
    h.reads = 4700
    h.home()
    h.reads = 4699
    with pytest.raises(core.EngineError) as e:
        h.home()
    assert e.value.code == "gem_drop"


def test_gold_floor(tmp_path):
    h, _, _ = new(tmp_path, 1, gold_floor=1000)
    h.read_gold = lambda: 1_500_000
    assert h.allow_gold("x", 500_000) == "" and "keep 1,000K" in h.allow_gold("x", 500_001) and "could not" in h.allow_gold("x", None)
    h.read_gold = lambda: None
    assert "could not" in h.allow_gold("x", 1)


def test_pause_stops_the_bots_clock(tmp_path):
    h, out, clock = new(tmp_path, 1)
    h.command("pause")
    threading.Timer(0.6, h.command, ["resume"]).start()
    a, real = clock.time(), time.time()
    clock.sleep(0.2)
    assert time.time() - real > 0.7 and clock.time() - a < 0.4
    assert [e["event"] for e in out if e["event"] in ("paused", "resumed")] == ["paused", "resumed"]


def test_cancel_ends_a_long_wait_fast(tmp_path):
    h, _, clock = new(tmp_path, 1)
    threading.Timer(0.2, h.command, ["cancel"]).start()
    t = time.time()
    with pytest.raises(hooks.Cancelled):
        clock.sleep(30)
    assert time.time() - t < 0.6


def test_cancel_works_while_paused(tmp_path):
    h, _, _ = new(tmp_path, 1)
    h.command("pause")
    threading.Timer(0.2, h.command, ["cancel"]).start()
    with pytest.raises(hooks.Cancelled):
        h.check()


def test_skip_only_counts_inside_a_part(tmp_path):
    h, _, _ = new(tmp_path, 1)
    h.command("skip")
    h.check()                                       # between two parts: nothing to skip
    h.step("market", "started")
    h.command("skip")
    with pytest.raises(core.SkipStep):
        h.check()
    h.check()


def test_a_problem_in_a_tap_thread_stops_the_run(tmp_path):
    h, _, _ = new(tmp_path, 1)
    h.broken = core.EngineError("mumu_silent", "x")
    with pytest.raises(core.EngineError):
        h.check()


def test_taps_of_other_threads_are_dropped_after_cancel(tmp_path):
    h, _, _ = new(tmp_path, 1)
    h.command("cancel")
    done = []
    t = threading.Thread(target=lambda: (h.check(), done.append(1)))
    t.start()
    t.join(2)
    assert not done and not t.is_alive()


def test_damaged_state_file(tmp_path):
    (tmp_path / "state.json").write_text('{"spent": 3, "done"')
    h, _, _ = new(tmp_path, 9000)
    assert h.allow("Market", 5) == ""