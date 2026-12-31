"""Pictures of every screen, light and dark, with made-up data. Does not touch MuMu. python tools/screenshots.py"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["CROW_DATA"] = DATA = os.path.join(tempfile.gettempdir(), "tachi_pictures")
shutil.rmtree(DATA, ignore_errors=True)
from PySide6.QtWidgets import QApplication

from crow import plan, settings, system
from crow.engine import routines
from crow.ui import clicks, events, guide, parts, theme, window
from crow.ui.window import Window

window.REPO = ""                                    # no question to GitHub
OUT = os.path.join(ROOT, "screenshots")
os.makedirs(OUT, exist_ok=True)
app = QApplication(sys.argv)
parts.start()
system.find_adb = lambda chosen="": r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"
data = settings.fresh()
data["ready"] = data["recorder_seen"] = True
data["accounts"][0]["play"] = settings.profile("Balanced")
data["accounts"].append(settings.new_account("Second account"))
settings.save(system.paths()["settings"], data)
r = routines.load("", system.paths()["starter"])
r.append(routines.whole({"name": "New Year event", "recorded": True, "repeats": 10, "start": "Events > New Year, the page with the red envelopes", "look": "x",
                         "targets": [routines.target(960, 820, 1500), routines.target(1500, 300, 2200), routines.target(600, 700, 900, 1300, 700, 400), routines.target(1790, 90, 1200)]}))
routines.save(system.paths()["routines"], r)


def feed(w, events_):
    for e in events_:
        w.run_page.run.feed(e)
        w.run_page.feed(e)


steps = settings.STEPS
play = [{"event": "part", "index": 0, "mode": "daily"}, {"event": "balance", "gems": 5000, "spent": 0, "today": 0, "gold": 0}]
for i, s in enumerate(steps[:4]):
    play += [{"event": "step", "name": s, "state": "started"}, {"event": "log", "text": f"[12:0{i}:10] Daily: {s} is done"},
             {"event": "step", "name": s, "state": "done", "seconds": 35 + i * 20, "missed": ["Recruit x10: fewer than 10 tickets"] if i == 3 else []}]
play += [{"event": "spent", "what": "Market", "amount": 20, "money": "gems", "sure": True}, {"event": "step", "name": steps[4], "state": "started"}]
rest = [{"event": "step", "name": s, "state": k, "seconds": 41, "missed": ["The game did not open this page"] if k == "failed" else []} for s in steps[4:] for k in ("started", "failed" if s == "stage" else "done")] + [{"event": "end", "state": "done", "code": "", "text": ""}]
for look in ("light", "dark"):
    theme.apply(app, look)
    w = Window(app)
    w.show()

    def shot(name, what=None):
        for _ in range(6):
            app.processEvents()
        (what or w).grab().save(os.path.join(OUT, f"{name}_{look}.png"))
    for t in ("daily", "loops", "events", "tools", "more"):
        w.home.show_tab(t)
        shot(f"home_{t}")
    w.go("run")
    shot("run_empty")
    w.run_page.begin(plan.Run([{"mode": "daily", "args": steps}]))
    feed(w, play)
    shot("run_playing")
    feed(w, rest)
    shot("run_result")
    w.account()["edits"].update({"ranked_all.tap_ranked_match": {"spot": [1500, 800], "after": [{"do": "wait", "wait": 2}]}, "ranked_all.skip": {"off": True}})
    w.clicks.refresh()
    w.go("clicks")
    shot("clicks")
    c = clicks.Change(w, "ranked_all.tap_ranked_match", w.account()["edits"]["ranked_all.tap_ranked_match"])
    c.show()
    shot("clicks_change", c)
    c.hide()
    u = guide.Update(w, {"version": "1.1.0", "notes": "- Faster dailies\n- Fixed the Market button", "url": "", "sums": ""})
    u.show()
    shot("update", u)
    u.hide()
    w.go("settings")
    for i in range(w.options.menu.count()):
        w.options.menu.setCurrentRow(i)
        shot("settings_" + w.options.menu.item(i).text().lower().replace(" ", "_"))
    w.go("help")
    shot("help")
    z = guide.Wizard(w)
    z.show()
    shot("start_1", z)
    z.stack.setCurrentIndex(1)
    z.show_checks({k: {"ok": k != "screen", "text": "1600x900" if k == "screen" else ""} for k, _, _ in guide.CHECKS}, True)
    shot("start_2", z)
    z.stack.setCurrentIndex(2)
    shot("start_3", z)
    z.hide()
    g = events.Guide(w)
    g.show()
    shot("event_guide", g)
    g.hide()
    e = events.Editor(w, r[-1], [{"step": 2, "text": "Buy 50"}], True)
    e.show()
    shot("event_save", e)
    e.hide()
    w.tray.hide()
    w.hide()
    w.watch.stop()
print("ok", len(os.listdir(OUT)))
sys.stdout.flush()
os._exit(0)