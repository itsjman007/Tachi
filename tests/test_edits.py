"""The player's click changes: what is kept, what they do, and that nothing forbidden is tapped."""
import re
import types

import pytest

from crow import settings
from crow.engine import core, edits

DATA = edits.load_actions()
LINE = lambda text, x=900, y=500, w=120, h=30: {"text": text, "x": x, "y": y, "w": w, "h": h}


class Clock:
    now = 0.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


@pytest.fixture
def play(monkeypatch):
    """play(changes, lines on the screen) -> (player, what was done)"""
    did, screen = [], []
    monkeypatch.setattr(core, "screenshot", lambda: object())
    monkeypatch.setattr(core, "ocr_lines", lambda img: screen)
    monkeypatch.setattr(core, "_read", lambda: (None, screen))
    monkeypatch.setattr(core, "log", lambda t: did.append(t))
    monkeypatch.setattr(core, "adb", lambda *a: did.append(a))
    monkeypatch.setattr(core, "_settle", lambda s: did.append(("wait", s)))
    monkeypatch.setattr(core, "_SKIPPED", [])
    old = core.H

    def make(changes, lines=()):
        screen[:] = lines
        p = edits.Player(core, changes, DATA, Clock())
        core.H = types.SimpleNamespace(act=p.act, order=p.order, tapped=p.tapped, check=lambda: None, lost=lambda every=0: False, back=lambda wait: False)
        return p, did
    yield make
    core.H = old


def spots(did):
    return [(int(a[3]), int(a[4])) for a in did if isinstance(a, tuple) and a[:3] == ("shell", "input", "swipe")]


def near(a, b):
    return abs(a[0] - b[0]) <= 8 and abs(a[1] - b[1]) <= 8


def test_every_action_has_a_name_and_every_feature_is_there():
    assert len(DATA["actions"]) > 450
    for i, a in DATA["actions"].items():
        assert a["label"] and a["kind"] and re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", i), i
    for k, f in DATA["features"].items():
        assert f["parts"], k
    assert set(settings.STEPS) <= set(DATA["features"])
    source = open(core.__file__, encoding="utf-8").read()
    assert all(f'"{i}"' in source or f"'{i}'" in source for i in DATA["actions"])


def test_without_changes_the_call_is_the_same(play):
    _, did = play({})
    assert core._act("ranked_all.tap_ranked_match", core.tap, (1570, 805), 0.3) is None
    assert near(spots(did)[0], (1570, 805)) and ("wait", 0.3) in did
    assert "Tap 1570,805 [ranked_all.tap_ranked_match] Press Match: fixed spot" in did


def test_the_log_says_when_a_fallback_spot_is_used(play):
    _, did = play({})
    core._act("ranked_rewards.tap_rewards", core.tap, (1170, 970), 1)
    core._act("ranked_rewards.tap_rewards", core.tap, (1100, 900), 1)
    assert "fallback spot, its words were not found" in str(did[0]) and "found \"Rewards\"" in [str(d) for d in did if "Tap 1100" in str(d)][0]


def test_another_place_and_another_wait(play):
    _, did = play({"ranked_all.tap_ranked_match": {"spot": [1000, 700], "wait": 2}})
    core._act("ranked_all.tap_ranked_match", core.tap, (1570, 805), 0.3)
    assert near(spots(did)[0], (1000, 700)) and ("wait", 2.0) in did and "your spot" in str(did)


def test_off_own_steps_and_instead(play):
    step = lambda x: {"do": "tap", "x": x, "y": 400, "wait": 1}
    _, did = play({"ranked_all.tap_ranked_match": {"before": [step(100)], "after": [step(300)]}})
    core._act("ranked_all.tap_ranked_match", core.tap, (1570, 805))
    assert [round(x, -2) for x, _ in spots(did)] == [100, 1600, 300]
    did.clear()
    play({"ranked_all.tap_ranked_match": {"off": True}})
    core._act("ranked_all.tap_ranked_match", core.tap, (1570, 805))
    assert not spots(did)
    play({"ranked_all.tap_ranked_match": {"replace": [step(500), {"do": "back", "wait": 1}, {"do": "wait", "wait": 3}]}})
    core._act("ranked_all.tap_ranked_match", core.tap, (1570, 805))
    assert len(spots(did)) == 1 and near(spots(did)[0], (500, 400)) and any("keyevent" in d for d in did if isinstance(d, tuple))


def test_answers_fit_what_the_bot_expects(play):
    lines = [LINE("Daily Attempts 30")]
    play({"ranked2.open_d_ranked": {"replace": [{"do": "wait", "wait": 1}]}}, lines)
    assert core._act("ranked2.open_d_ranked", core._open, core.D_RANKED, "Daily Attempts") == lines
    play({"ranked2.open_d_ranked": {"off": True}}, lines)
    assert core._act("ranked2.open_d_ranked", core._open, core.D_RANKED, "Daily Attempts") is None
    play({"benefits.claim_golds": {"off": True}, "benefits.tab_daily_sign": {"replace": [{"do": "wait", "wait": 1}]}, "blood.heroes": {"off": True}})
    assert core._act("benefits.claim_golds", core._claim_golds, (0, 0, 9, 9)) == 0
    assert core._act("benefits.tab_daily_sign", core._tab, "Daily Sign") is True
    assert core._act("blood.heroes", core.HeroTapper, core.BLOOD_HEROES).points == []


def test_hero_places(play):
    play({"blood.heroes": {"points": [[10, 20], [30, 40]]}})
    assert core._act("blood.heroes", core.HeroTapper, core.BLOOD_HEROES).points == [(10, 20), (30, 40)]


@pytest.mark.parametrize("text", ["Rs 500", "$4.99", "Buy", "Purchase", "Recharge", "Claim More", "Members"])
def test_forbidden_places_are_not_tapped(play, text):
    for change in ({"spot": [960, 515]}, {"before": [{"do": "tap", "x": 960, "y": 515, "wait": 1}], "off": True}):
        _, did = play({"ranked_all.tap_ranked_match": change}, [LINE(text)])
        did.clear()
        core._act("ranked_all.tap_ranked_match", core.tap, (1570, 805))
        assert not spots(did) and "Not tapped" in str(did) and core._SKIPPED


def test_icons_that_stay_closed_only_count_on_the_village(play):
    a = DATA["actions"]["ranked_all.tap_ranked_match"]
    home = [LINE(w, x, y) for w, (x, y) in core._HOME_LABELS.items()] + [LINE("Chat", 100, 100)]
    assert edits.problem(core, (120, 110), home, a) and not edits.problem(core, (120, 110), [LINE("Chat", 100, 100)], a)
    assert not edits.problem(core, (960, 515), [LINE("Challenge")], a)
    assert not edits.problem(core, (960, 515), [LINE("Recharge")], DATA["actions"]["recharge.icon_recharge"])        # its own word
    assert not edits.problem(core, (960, 515), [LINE("Buy")], DATA["actions"]["trials_buy.press_found"])


def test_words(play):
    assert edits.word_problem("Buy now") and edits.word_problem("Rs 500") and edits.word_problem("chat") and not edits.word_problem("Quick Claim")
    _, did = play({"friends.press_quick_claim": {"after": [{"do": "text", "word": "Send", "wait": 1}, {"do": "text", "word": "Purchase", "wait": 1}]}}, [LINE("Send", 200, 300)])
    core._act("friends.press_quick_claim", core._tap_line, LINE("Quick Claim"))
    assert len(spots(did)) == 2 and near(spots(did)[1], (260, 315))


def test_order_of_a_straight_feature(play):
    fn = "leaf_defense_to_home"
    p, did = play({"#" + fn: {"order": DATA["orders"][fn][::-1]}})
    core.leaf_defense_to_home()
    waits = [w for k, w in [d for d in did if isinstance(d, tuple) and d[0] == "wait"]]
    assert waits == [3, 2]
    did.clear()
    play({"#" + fn: {"order": ["nope"]}})
    core.leaf_defense_to_home()
    assert [d[1] for d in did if isinstance(d, tuple) and d[0] == "wait"] == [2, 3]


def test_steps_for_a_whole_feature(play):
    p, did = play({"@ranked2.end": {"after": [{"do": "tap", "x": 50, "y": 60, "wait": 1}]}})
    p.whole("ranked2", "start")
    assert not spots(did)
    p.whole("ranked2", "end")
    assert near(spots(did)[0], (50, 60)) and "your own step" in str(did)


def test_what_is_saved_is_checked():
    good, aside = edits.check({"ranked_all.tap_ranked_match": {"spot": [5000, 1], "wait": "x", "off": "yes", "word": 3}, "ranked_all.skip": {"off": True, "junk": 1}, "gone.tap_x": {"off": True}, "@nope.start": {"after": [{"do": "wait", "wait": 1}]},
                               "ranked_all.back": {"before": [{"do": "tap", "x": -1, "y": 2}, {"do": "shell", "x": 1, "y": 1}, {"do": "wait", "wait": 2}, {"do": "text", "word": "Buy"}]}})
    assert good == {"ranked_all.skip": {"off": True}, "ranked_all.back": {"before": [{"do": "wait", "wait": 2.0}]}} and set(aside) == {"gone.tap_x", "@nope.start"}
    assert edits.check("x") == ({}, {})


def test_a_change_survives_an_update():
    a = settings.new_account()
    a["edits"] = {"ranked_all.skip": {"off": True}, "old.tap_gone": {"spot": [5, 6]}}
    data, bad = settings.check_all(settings.migrate({**settings.fresh(), "version": 1, "accounts": [a], "current": a["id"]}))
    n = data["accounts"][0]
    assert n["edits"] == {"ranked_all.skip": {"off": True}} and n["aside"] == {"old.tap_gone": {"spot": [5, 6]}} and data["version"] == settings.SCHEMA and not bad
    n["aside"]["ranked_all.back"] = {"off": True}      # a step that comes back in a later version
    assert "ranked_all.back" in settings.check_all(data)[0]["accounts"][0]["edits"]


def test_an_old_file_is_kept(tmp_path):
    import json
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({**settings.fresh(), "version": 1}))
    assert settings.load(str(p))[0]["version"] == settings.SCHEMA and (tmp_path / "settings.json.version1").exists()


def test_recorded_taps_become_steps():
    from crow.engine import routines
    s = edits.from_targets([routines.target(5, 6, 700), routines.target(7, 8, 60, 90, 80, 100)])
    assert s == [{"do": "tap", "x": 5, "y": 6, "wait": 0.7}, {"do": "swipe", "x": 7, "y": 8, "x1": 90, "y1": 80, "ms": 100, "wait": 0.06}] and all(map(edits.tell, s))


def test_a_word_cannot_reach_a_forbidden_button(play):
    id_ = next(i for i, a in DATA["actions"].items() if a["call"] == "_tap_text" and a["function"] not in edits.SPEND)        # those may press Buy
    icon = next(i for i, a in DATA["actions"].items() if a["call"] == "_home_icon")
    for word, line in (("100", "Rs 100"), ("Purchase", "Purchase"), ("Now", "Buy Now")):
        _, did = play({id_: {"word": word}}, [LINE(line)])
        assert core._act(id_, core._tap_text, "Anything") is False and not spots(did), word
        _, did = play({"@ranked2.start": {"after": [{"do": "text", "word": word, "wait": 1}]}}, [LINE(line)])
        core.H.act.__self__.whole("ranked2", "start")
        assert not spots(did), word
    for word in ("Squad", "Arena", "Train"):
        _, did = play({icon: {"word": word}}, [LINE("Squad Assembly"), LINE("Arena"), LINE("Ninja Training")])
        assert core._act(icon, core._home_icon, "Anything") is False and not spots(did), word


def test_hero_places_and_swipes_are_checked_too(play):
    play({"blood.heroes": {"points": [[960, 515], [30, 40]]}}, [LINE("$4.99")])
    assert core._act("blood.heroes", core.HeroTapper, core.BLOOD_HEROES).points == [(30, 40)]
    id_ = next(i for i, a in DATA["actions"].items() if a["kind"] == "swipe")
    _, did = play({id_: {"spot": [960, 515], "to": [960, 515]}}, [LINE("$4.99")])
    core._act(id_, core.adb, "shell", "input", "swipe", "1", "1", "2", "2", "300")
    assert not spots(did)
