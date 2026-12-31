"""Touches of Android -> taps, and the routine file."""
import os

import pytest

from crow import system
from crow.engine import routines as r

INFO = """add device 1: /dev/input/event2
  name:     "Keyboard"
  events:
    KEY (0001): 0001  0002
add device 2: /dev/input/event4
  name:     "Xiaomi Touchscreen"
  events:
    ABS (0003): 002f  : value 0, min 0, max 9, fuzz 0, flat 0, resolution 0
                0035  : value 0, min 0, max 1080, fuzz 0, flat 0, resolution 0
                0036  : value 0, min 0, max 1920, fuzz 0, flat 0, resolution 0
  input props:
    INPUT_PROP_DIRECT
"""


def lines(t, *events):
    return [f"[ {t:12.6f}] {k:04x} {c:04x} {v & 0xffffffff:08x}" for k, c, v in events] + [f"[ {t:12.6f}] 0000 0000 00000000"]


def play(touch, *groups):
    out = []
    for t, *events in groups:
        for l in lines(t, *events):
            out += touch.feed(l)
    return out


def test_find_touch():
    assert r.find_touch(INFO) == ("/dev/input/event4", 1080, 1920) and r.find_touch("nothing") is None


def test_rotation():
    assert r.find_rotation("x mCurrentRotation=ROTATION_90 y") == 1 and r.find_rotation("mRotation=3") == 3 and r.find_rotation("") == 0


def test_the_same_spot_for_every_way_the_panel_is_turned():
    spot = (1600, 200)                              # on the 1920x1080 picture
    a, b = spot[0] / 1919, spot[1] / 1079
    for turn, (x, y) in {0: (a, b), 1: (1 - b, a), 2: (1 - a, 1 - b), 3: (b, 1 - a)}.items():
        got = r.to_screen(x * 1080, y * 1920, 1080, 1920, turn)
        assert abs(got[0] - 1600) <= 1 and abs(got[1] - 200) <= 1, turn
    assert r.to_screen(1600, 200, 1919, 1079, 1) == (1600, 200)     # axes that already lie flat


def test_two_taps_with_their_timing():
    t = r.Touches(1080, 1920, 0)
    got = play(t, (10.0, (3, 0x39, 5), (3, 0x35, 540), (3, 0x36, 960)), (10.08, (3, 0x39, -1)), (12.5, (3, 0x39, 6), (3, 0x35, 270)), (12.6, (3, 0x39, -1)))
    s = r.to_targets(got, 14.0)
    assert len(s) == 2 and abs(s[0]["delayValue"] - 2500) <= 1 and s[1]["delayValue"] == 1500
    assert abs(s[0]["xPos"] - 960) <= 1 and abs(s[1]["xPos"] - 480) <= 1 and s[1]["yPos"] == s[0]["yPos"] and s[0]["xPos1"] == -1   # Y was not sent again


def test_swipe_and_long_press():
    t = r.Touches(1080, 1920, 0)
    got = play(t, (1.0, (3, 0x39, 1), (3, 0x35, 100), (3, 0x36, 100)), (1.2, (3, 0x35, 600)), (1.4, (3, 0x39, -1)), (3.0, (3, 0x39, 2), (3, 0x35, 300)), (4.5, (3, 0x39, -1)))
    s = r.to_targets(got, 5)
    assert s[0]["xPos1"] > s[0]["xPos"] + 800 and s[0]["duration"] == 400 and s[1]["duration"] == 1500 and "Swipe" in r.tell(s[0]) and "Hold 1.5 s" in r.tell(s[1])


def test_two_fingers_and_old_style_screens():
    t = r.Touches(1080, 1920, 0)
    got = play(t, (1.0, (3, 0x2f, 0), (3, 0x39, 1), (3, 0x35, 100), (3, 0x36, 100), (3, 0x2f, 1), (3, 0x39, 2), (3, 0x35, 900), (3, 0x36, 900)), (1.1, (3, 0x2f, 0), (3, 0x39, -1)), (1.2, (3, 0x2f, 1), (3, 0x39, -1)))
    assert len(got) == 2 and got[0]["x"] != got[1]["x"]
    t = r.Touches(1080, 1920, 0)
    assert len(play(t, (1.0, (1, 0x14a, 1), (3, 0x35, 100), (3, 0x36, 100)), (1.1, (1, 0x14a, 0)))) == 1


def test_noise_is_ignored():
    t = r.Touches(1080, 1920, 1)
    for x in ("", "add device", "[ 1.0] zz", "[   1.000000] 0000 0000 00000000", "\r\n", "could not open"):
        assert t.feed(x) == []


def test_money_under_a_tap():
    paid = lambda s: "$" in s
    ls = [{"text": "Claim", "x": 100, "y": 100, "w": 200, "h": 40}, {"text": "$ 4.99", "x": 900, "y": 800, "w": 120, "h": 40}]
    assert r.risky((950, 830), ls, paid) == "$ 4.99" and r.risky((150, 120), ls, paid) == "" and r.risky((950, 500), ls, paid) == ""


def test_file(tmp_path):
    p, starter = str(tmp_path / "x" / "routines.json"), system.paths()["starter"]
    all_ = r.load(p, starter)
    assert {"infinity", "WB", "story"} <= {x["name"] for x in all_} and all(x["start"] for x in all_)
    new = r.whole({"name": " New Year event ", "recorded": True, "targets": [r.target(5, 6, 700)]})
    r.save(p, all_ + [new])
    again = r.load(p, starter)
    assert again[-1] == new and new["name"] == "New Year event" and len(again) == len(all_) + 1
    assert r.name_problem("", again) and r.name_problem("new year EVENT", again) and not r.name_problem("Other", again) and not r.name_problem("New Year event", again, "New Year event")
    assert "has to stay" in r.name_problem("x", again, "WB")


def test_the_engine_reads_our_file(tmp_path):
    from crow.engine import core
    p = str(tmp_path / "routines.json")
    r.save(p, r.load(p, system.paths()["starter"]) + [r.whole({"name": "Mine", "recorded": True, "targets": [r.target(5, 6, 700, 50, 60, 300)]})])
    old, core.CONFIG_FILE = core.CONFIG_FILE, p
    try:
        got = core.load_configs()
    finally:
        core.CONFIG_FILE = old
    assert got["Mine"]["targets"][0]["xPos1"] == 50 and "infinity" in got