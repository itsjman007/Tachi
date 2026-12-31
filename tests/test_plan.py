"""Order of the parts, the result of a run, versions, MuMu's list of players, and the texts."""
from crow import catalog, plan, settings, system, updates
from crow.ui import alerts

E = lambda event, **k: {"event": event, **k}


def test_order_and_what_comes_after():
    a = settings.new_account()
    a["order"] = a["order"][::-1]
    a["play"]["after"] = "tower"
    own = [{"name": "Mine", "targets": [1], "daily": True, "from_home": True, "repeats": 3}, {"name": "Not", "targets": [1], "daily": True, "from_home": False}]
    p = plan.daily_parts(a, {"recharge", "ranked2", "tasks2"}, own)
    assert p[0]["args"] == ["ranked2", "tasks2", "recharge"] and p[1]["name"] == "Mine" and p[1]["repeats"] == 3 and p[2] == {"mode": "to_tower"} and len(p) == 3
    assert plan.daily_parts(a, set()) == []


def test_a_run_from_start_to_end():
    t = [0]
    r = plan.Run([{"mode": "daily", "args": ["recharge", "trials2", "value"]}, {"mode": "to_tower"}], lambda: t[0])
    for e in (E("part", index=0, mode="daily"), E("step", name="recharge", state="started"), E("step", name="recharge", state="done", missed=[], seconds=5), E("step", name="trials2", state="started"),
              E("spent", what="Market", amount=20, money="gems", sure=True), E("step", name="trials2", state="done", missed=["Recruit x10: no tickets"], seconds=9), E("step", name="value", state="started"),
              E("step", name="value", state="failed", missed=[], seconds=1), E("part", index=1, mode="to_tower")):
        r.feed(e)
    assert [x["state"] for x in r.rows] == ["done", "missed", "failed", "running"] and r.progress() == (3, 4) and r.gems == 20
    t[0] = 65
    r.feed(E("end", state="done", code="", text=""))
    assert r.rows[-1]["state"] == "done" and r.again() == ["trials2", "value"] and plan.clock(r.seconds()) == "1:05"
    title, text = r.alert()
    assert "1 thing " in title and "Path of Trials: Recruit x10: no tickets" in text


def test_a_run_that_breaks():
    r = plan.Run([{"mode": "daily", "args": ["recharge", "value"]}])
    for e in (E("part", index=0, mode="daily"), E("step", name="recharge", state="started"), E("end", state="error", code="mumu_silent", text="x")):
        r.feed(e)
    assert [x["state"] for x in r.rows] == ["failed", "waiting"] and r.again() == ["recharge", "value"] and r.alert()[0] == "MuMu stopped answering"


def test_the_whole_day():
    r = plan.Run([{"mode": "all", "args": ["recharge", "value"]}])
    r.feed(E("part", index=0, mode="all"))
    assert all(x["state"] == "waiting" for x in r.rows)
    for s in ("recharge", "value"):
        r.feed(E("step", name=s, state="started"))
        r.feed(E("step", name=s, state="done", seconds=1))
    assert [x["state"] for x in r.rows] == ["done", "done", "running"]


def test_everything_the_bot_can_do_is_in_the_app():
    from crow.engine import core
    assert set(core.DAILY_STEPS) == set(settings.STEPS) and set(core.OLD_DAILY_STEPS + ["carnival"]) == set(plan.SINGLE)
    shown = {k for k, _ in catalog.LOOP_MODES + catalog.TOOL_MODES} | {"daily"}
    assert {k or "tower" for k in core.MODES} - shown == {"click"}       # "click" = one of the tap routines, on the Custom events tab
    for f in list(catalog.STEPS.values()) + [f for _, f in catalog.LOOP_MODES + catalog.TOOL_MODES]:
        assert all(f.get(k) for k in ("title", "what", "time", "spend", "start"))


def test_versions():
    assert updates.newer("1.0.10", "1.0.9") and not updates.newer("1.0", "1.0.0") and not updates.newer("0.9", "1.0.0")


def test_topics_are_long_and_never_the_same():
    a, b = alerts.new_topic(), alerts.new_topic()
    assert a != b and len(a) >= 20 and alerts.send_phone("bad topic!", "x", "y").startswith("The topic")


def test_players_of_mumu():
    one = '{"adb_host_ip": "127.0.0.1", "adb_port": 16384, "index": "0", "is_android_started": true, "name": "A"}'
    assert system.parse_players(one)[0]["device"] == "127.0.0.1:16384"
    two = system.parse_players('{"0": ' + one + ', "1": {"index": "1", "name": "B", "is_android_started": false}}')
    assert [p["device"] for p in two] == ["127.0.0.1:16384", "127.0.0.1:16416"] and not two[1]["started"] and system.parse_players("oops") == []


def test_only_one_bot_at_a_time(tmp_path):
    a, b = system.Lock(str(tmp_path), "127.0.0.1:1"), system.Lock(str(tmp_path), "127.0.0.1:1")
    assert a.take() and not b.take() and system.Lock(str(tmp_path), "127.0.0.1:2").take()
    a.free()
    assert b.take()


def test_no_private_names_in_what_goes_online():
    """The words are in private_names.txt, which stays on the maker's PC."""
    import os
    import pytest
    root = os.path.dirname(system.HERE)
    if not os.path.exists(os.path.join(root, "private_names.txt")):
        pytest.skip("only on the maker's PC")
    with open(os.path.join(root, "private_names.txt"), encoding="utf-8") as f:
        names = f.read().lower().split()
    leave = {".venv", "build", "dist", "installer", "__pycache__", ".pytest_cache", "pictures", "offline"}      # as in .gitignore
    n = 0
    for folder, inside, files in os.walk(root):
        inside[:] = [d for d in inside if d not in leave]
        for f in files:
            if f in ("private_names.txt", "TODO_after_app.md") or f.startswith("out_"):
                continue
            with open(os.path.join(folder, f), "rb") as g:
                data = g.read().lower()
            n += 1
            assert not any(w.encode() in data or w.encode("utf-16-le") in data for w in names), f
    assert n > 40
