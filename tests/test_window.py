"""The real window, offscreen, with the stand-in worker."""
import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from crow import plan, settings, system
from crow.engine import routines
from crow.ui import alerts, events, guide, parts, theme, window
from crow.ui.window import Window

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.fixture
def win(monkeypatch, tmp_path):
    monkeypatch.setenv("CROW_DATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    parts.start()
    theme.apply(app, "dark")
    monkeypatch.setattr(system, "worker_command", lambda job: [sys.executable, os.path.join(HERE, "stand_in.py"), job])
    monkeypatch.setattr(system, "other_bots", lambda own=(): [])
    monkeypatch.setattr(window, "REPO", "")         # no test asks GitHub
    w = Window(app)
    w.said = []
    w.toast = lambda a, b: w.said.append((a, b))
    w.show()
    yield w
    if w.engine.busy():
        w.engine.quit()
        until(lambda: not w.engine.busy())
    w.watch.stop()
    w.tray.hide()
    w.hide()
    w.deleteLater()


def until(what, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        QApplication.processEvents()
        if what():
            return True
        time.sleep(0.01)
    raise AssertionError("took too long")


def test_tick_run_and_result(win):
    h = win.home
    h.tick_all(False)
    assert not h.go.isEnabled()
    for k in ("recharge", "value"):
        h.boxes[k].setChecked(True)
    assert h.sum.text().startswith("Run 2 parts") and settings.load(system.paths()["settings"])[0]["accounts"][0]["ticks"] == ["recharge", "value"]
    win.press_run()
    until(lambda: not win.engine.busy())
    r = win.run_page.run
    assert r.state == "done", (r.code, r.text, r.log[-5:])
    assert True and [x["state"] for x in r.rows] == ["done", "failed"] and win.said and r.again() == ["value"]
    win.go("home")
    assert win.state()["done"]["recharge"]


def test_cancel_button(win):
    win.start([{"mode": "daily", "args": ["recharge", "ranked2"]}])
    until(lambda: any("TAP" in t for t in win.run_page.run.log))
    t = time.time()
    win.engine.cancel()
    until(lambda: not win.engine.busy())
    assert win.run_page.run.state == "cancelled" and time.time() - t < 3 and not win.said


def test_an_engine_that_hangs_is_ended(win, monkeypatch):
    monkeypatch.setattr(system, "worker_command", lambda job: [sys.executable, "-c", "import time; time.sleep(60)"])
    win.start([{"mode": "check"}])
    until(lambda: win.engine.busy())
    t = time.time()
    win.engine.cancel()
    until(lambda: not win.engine.busy())
    assert win.run_page.run.state == "cancelled" and 2.5 < time.time() - t < 8


def test_an_engine_that_dies_is_reported(win, monkeypatch):
    monkeypatch.setattr(system, "worker_command", lambda job: [sys.executable, "-c", "raise SystemExit('boom')"])
    win.start([{"mode": "check"}])
    until(lambda: not win.engine.busy())
    assert win.run_page.run.state == "error" and win.said[0][0] == "Something unexpected went wrong"


def test_every_setting_has_a_control_that_saves(win):
    win.go("settings")
    o = win.options
    assert set(o.boxes) == set(settings.ALL)
    o.boxes["market_buys"].setValue(7)
    o.boxes["gems_market"].setChecked(True)
    o.boxes["hub"].shift(o.boxes["hub"].rows()[4], -4) if False else o.boxes["hub"].shift(o.boxes["hub"].rows()[1], -1)
    o.boxes["zone"].setCurrentIndex(o.boxes["zone"].findData("Europe/Berlin"))
    assert o.boxes["boss_zone"].currentText() == "UTC+5" and o.boxes["boss_zone"].findText("UTC-3") > 0 and o.boxes["zone"].findData("America/New_York") > 0
    p = settings.load(system.paths()["settings"])[0]["accounts"][0]["play"]
    assert p["market_buys"] == 7 and p["gems_market"] and p["hub"][:2] == ["shard", "advancement"] and p["zone"] == "Europe/Berlin" and o.boxes["market_gems"].isEnabled()


def test_theme_accounts_and_order(win):
    win.set_theme("light")
    until(lambda: win.options.menu.currentItem().text() == "App and MuMu")
    a = settings.new_account("Two")
    win.data["accounts"].append(a)
    win.use_account(a["id"])
    until(lambda: win.home.acc["name"] == "Two")
    win.home.list.shift(win.home.list.rows()[0], 1)
    assert win.account()["order"][:2] == ["benefits", "recharge"] and win.data["accounts"][0]["order"][0] == "recharge"


def test_record_dialog_and_editor(win):
    b = events.Recorder(win)
    b.feed({"event": "recording"})
    b.feed({"event": "tap", "n": 1, "x": 5, "y": 6})
    assert b.stop.isEnabled() and "1 tap so far" in b.text.text()
    e = events.Editor(win, routines.whole({"name": "New event", "recorded": True, "targets": [routines.target(5, 6, 700), routines.target(9, 9, 100)]}), [{"step": 1, "text": "Buy 50"}], True)
    e.keep()
    assert e.wrong.text() == "Give it a name first."
    e.name.setText("New Year event")
    e.steps.setCurrentRow(1)
    e.wait.setValue(3000)
    e.kind.setCurrentIndex(1)
    e.much.setValue(5)
    e.keep()
    assert e.r["name"] == "New Year event" and e.r["minutes"] == 5 and e.r["targets"][1]["delayValue"] == 3000
    routines.save(win.paths["routines"], win.routines() + [e.r])
    win.home.refresh()
    win.home.show_tab("events")
    win.home.chosen("events", "New Year event")
    assert win.home.parts()[0]["minutes"] == 5 and win.home.go.isEnabled()


def test_schedule_starts_once_a_day(win):
    import datetime as dt
    p = win.account()["play"]
    p.update(schedule=True, schedule_time=dt.datetime.now().strftime("%H:%M"))
    win.home.tick_all(False)
    win.home.boxes["recharge"].setChecked(True)
    win.on_time()
    assert win.engine.busy()
    until(lambda: not win.engine.busy())
    win.on_time()
    assert not win.engine.busy()


def test_wizard(win):
    g = guide.Wizard(win)
    g.show_checks({k: {"ok": True, "text": ""} for k, _, _ in guide.CHECKS}, True)
    assert g.said.text() == "Everything is ready."
    g.picks.buttons()[1].setChecked(True)
    g.finish()
    assert win.account()["play"]["gems_market"] and win.data["ready"]

def test_the_click_editor(win):
    from crow.ui import clicks
    win.go("clicks")
    p = win.clicks
    for k in clicks.DATA["features"]:
        p.show_feature(k)
    p.find.setText("march")
    assert p.menu.count() and p.at
    p.find.clear()
    for id_ in ("ranked_all.tap_ranked_match", "blood.heroes", "trials_scroll_top.swipe", "recharge.icon_recharge", "village_invasion.wait" if "village_invasion.wait" in clicks.DATA["actions"] else "tasks_go.wait", "@ranked2.start"):
        d = clicks.Change(win, id_, {})
        d.show()
        d.keep()
        assert d.c == {}
    d = clicks.Change(win, "ranked_all.tap_ranked_match", {})
    d.bad = [{"x": 100, "y": 100, "w": 50, "h": 20, "why": "a price"}]
    d.shot.live = True
    d.picked(120, 110)
    assert d.c == {} and "a price" in d.wrong.text()
    d.picked(1500, 800)
    d.wait.setValue(3)
    d.show_place("before")
    d.add("tap")
    d.picked(700, 600)
    d.add("wait")
    d.shift(-1)
    d.add("swipe")
    d.swiped(100, 900, 100, 300)
    assert d.c["spot"] == [1500, 800] and d.c["wait"] == 3 and [s["do"] for s in d.c["before"]] == ["wait", "swipe", "tap"]
    p.put(d.id, d.c)
    saved = settings.load(system.paths()["settings"])[0]["accounts"][0]["edits"]
    assert saved[d.id]["spot"] == [1500, 800] and len(saved[d.id]["before"]) == 3 and p.touched("ranked2") == [d.id]
    d.reset()
    p.put(d.id, d.c)
    assert not win.account()["edits"]
    p.sorted("leaf_defense_to_home", clicks.DATA["orders"]["leaf_defense_to_home"][::-1])
    assert win.account()["edits"]["#leaf_defense_to_home"]
    p.show_feature("tower")


def test_a_log_line_opens_its_click(win, monkeypatch):
    win.start([{"mode": "daily", "args": ["recharge"]}])
    until(lambda: not win.engine.busy())
    log = win.run_page.log
    log.setPlainText("[12:00:00] Tap 5,6 [ranked_all.tap_ranked_match] Press Match: fixed spot")
    opened = []
    monkeypatch.setattr(win.clicks, "edit", opened.append)
    from PySide6.QtCore import QPoint
    assert log.action(QPoint(60, 8)) == "ranked_all.tap_ranked_match"
    win.open_click(log.action(QPoint(60, 8)))
    assert opened == ["ranked_all.tap_ranked_match"] and win.clicks.at == "ranked2"


def test_updates_wait_for_the_run_and_can_be_skipped(win, monkeypatch):
    from crow import updates
    u = {"version": "9.0.0", "notes": "Better", "url": "", "sums": ""}
    asked, shown = [], []
    monkeypatch.setattr(updates, "latest", lambda *a: asked.append(1) or u)
    win.look_for_update()
    assert not asked
    monkeypatch.setattr(window, "REPO", "a/b")
    monkeypatch.setattr(win, "offer_update", shown.append)
    win.look_for_update()
    until(lambda: shown)
    d = guide.Update(win, u)
    d.ready(updates.Refused("The download does not match its checksum"))
    assert "checksum" in d.said.text() and d.go.isEnabled()
    d.never()
    shown.clear()
    win.look_for_update()
    until(lambda: len(asked) == 2)
    until(lambda: True)
    assert not shown and win.data["skip_version"] == "9.0.0"
    started = []
    monkeypatch.setattr(updates, "install", started.append)
    monkeypatch.setattr(win, "leave", lambda: started.append("closed"))
    win.start([{"mode": "daily", "args": ["recharge"]}])
    assert "run is going on" in win.install_update("x.exe") and not started
    until(lambda: not win.engine.busy())
    assert win.install_update("x.exe") == ""
    until(lambda: started == ["x.exe", "closed"])
