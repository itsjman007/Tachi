"""Home: tick what to play, press Run."""
import datetime as dt

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QFrame, QRadioButton, QStackedWidget, QWidget

from .. import catalog, plan, settings, system
from ..engine import routines
from . import art, theme
from .parts import Grip, SortList, SortRow, button, card, column, combo, empty, label, line, number, scroll

TABS = [("daily", "Daily"), ("loops", "Battles and loops"), ("events", "Custom events"), ("tools", "Tools"), ("more", "Advanced")]


def details(f):
    """The extra text under a row, closed at first."""
    w = QWidget()
    column(*[label(f"{a}: {f[k]}", "small") for a, k in (("Start on", "start"), ("Takes", "time"), ("Spends", "spend"), ("Afterwards", "ends"), ("Good to know", "tips")) if f.get(k)], gap=4, parent=w)
    w.hide()
    return w


class Item(SortRow):
    """One thing to tick: name, one line about it, and More for the rest."""

    def __init__(self, key, f, check, grip=False, side=(), below=(), start=True):
        super().__init__(key)
        self.check = check
        check.setText(f["title"])
        font = check.font()
        font.setWeight(font.Weight.DemiBold)
        check.setFont(font)
        self.more = details(f)
        b = button("More", self.toggle, "link")
        b.setAccessibleName(f"More about {f['title']}")
        self.button = b
        text = [label(f["what"], "small")] + ([label("Start on: " + f["start"], "small")] if start and f.get("start") else [])
        body = column(line(check, None, *side, b), column(*text, *below, self.more, gap=4, edge=(26, 0, 0, 0)), gap=2)
        line(*([Grip(self)] if grip else []), body, gap=8, edge=(4, 8, 4, 10), parent=self)
        if grip:
            g = self.layout().itemAt(0).widget()
            g.setContentsMargins(0, 6, 0, 0)
            self.layout().setAlignment(g, Qt.AlignTop)

    def toggle(self):
        self.more.setVisible(self.more.isHidden())
        self.button.setText("More" if self.more.isHidden() else "Less")

    def mouseReleaseEvent(self, e):
        self.check.click()                          # the whole row is the button


class Home(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName("home")
        self.art, self.top = art.Backdrop(), QWidget()
        self.top.setObjectName("top")
        self.tab, self.pick, self.boxes, self.values = "daily", {"loops": "all", "tools": "check", "events": None}, {}, {}
        self.head = label("", "h1", wrap=False)
        self.sub = label("", "muted")
        self.group, tabs = QButtonGroup(self), []
        for k, t in TABS:
            b = button(t, lambda k=k: self.show_tab(k), "tab")
            b.setCheckable(True)
            self.group.addButton(b)
            tabs.append(b)
        self.tabs = dict(zip([k for k, _ in TABS], tabs))
        self.stack = QStackedWidget()
        self.sum, self.cost = label("", "strong"), label("", "small")
        self.go = button("Run", self.run, "primary", "Ctrl + Enter")
        self.go.setMinimumWidth(160)
        bar = QFrame()
        bar.setObjectName("bar")
        line(column(self.sum, self.cost, gap=2), self.go, gap=16, edge=(24, 12, 24, 12), parent=bar)
        column(self.head, self.sub, line(*tabs, None, gap=0, edge=(0, 8, 0, 0)), gap=4, edge=(24, 20, 24, 0), parent=self.top)
        column(self.top, self.stack, bar, gap=0, parent=self)
        self.count = QTimer(self, interval=20000)
        self.count.timeout.connect(self.tell_boss)
        self.count.start()
        self.boss = None

    def paintEvent(self, _):
        dark = theme.now["name"] == "dark"          # dark: behind the whole page; light: only behind the title
        self.art.paint(self, self.height() if dark else self.top.height(), dark, not dark)

    # ---- building
    def refresh(self):
        self.acc, self.play = self.win.account(), self.win.account()["play"]
        self.head.setText("What should I play?")
        self.sub.setText("Tick what you want and press Run. Keep MuMu open and don't use its window while the bot plays."
                         + (f"  Account: {self.acc['name']}" if len(self.win.data["accounts"]) > 1 else ""))
        old = self.stack.currentWidget().verticalScrollBar().value() if self.stack.count() else 0
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        self.boxes = {}
        for k, _ in TABS:
            self.stack.addWidget(getattr(self, "make_" + k)())
        self.show_tab(self.tab)
        QTimer.singleShot(0, lambda: self.stack.currentWidget().verticalScrollBar().setValue(old))

    def badges(self, key):
        out = []
        done = self.win.state()["done"].get(key, {})
        if done.get("day") == settings.game_day(self.play):
            out.append(label("Done today" + (f", {done['missed']} missed" if done.get("missed") else ""), "good", wrap=False))
        if any(self.play[g] for g in catalog.GEMS.get(key, ())):
            out.append(label("Uses gems", "badge", wrap=False))
        return out

    def make_daily(self):
        self.list = SortList()
        for k in self.acc["order"]:
            f, c = catalog.STEPS[k], QCheckBox()
            c.setChecked(k in self.acc["ticks"])
            c.toggled.connect(lambda on, k=k: self.ticked(k, on))
            self.boxes[k] = c
            mins = label(plan.about(catalog.MINUTES.get(k, 2)), "small", wrap=False)
            self.list.add(Item(k, f, c, grip=True, side=self.badges(k) + [mins], start=False))
        self.list.moved.connect(self.sorted)
        own = [r for r in self.win.routines() if r.get("daily") and r.get("from_home") and r["targets"]]
        extra = [label("Also after these: " + ", ".join(r["name"] for r in own) + " (Custom events)", "small")] if own else []
        after = settings.ALL["after"].options[self.play["after"]]
        top = line(label("Your dailies, from top to bottom", "h2", wrap=False), None, button("All", lambda: self.tick_all(True), "link"), button("None", lambda: self.tick_all(False), "link"),
                   button("Only what is left today", self.tick_left, "link"))
        note = label("Start on: anywhere in the game. The bot goes to the village (home screen) by itself. Drag the dots to change the order.", "small")
        end = line(label(f"When finished: {after}", "small"), button("Change", lambda: self.win.open_settings("Start and finish"), "link"))
        return scroll(card(top, note, self.list, *extra, end))

    def exclusive(self, tab, items, extra=lambda k: ()):
        group, rows = QButtonGroup(self), []
        for k, f in items:
            r = QRadioButton()
            r.setChecked(self.pick[tab] == k)
            r.toggled.connect(lambda on, k=k: on and self.chosen(tab, k))
            group.addButton(r)
            rows.append(Item(k, f, r, below=extra(k)))
        return rows

    def make_loops(self):
        self.boss = label("", "strong")
        rows = self.exclusive("loops", catalog.LOOP_MODES)
        self.tell_boss()
        return scroll(card(line(self.boss, button("Change times", lambda: self.win.open_settings("World boss and tower"), "link"))),
                      card(label("Pick one. It keeps playing until you press Cancel.", "h2"), *rows))

    def make_tools(self):
        def extra(k):
            if k not in catalog.OPTIONS:
                return ()
            boxes = []
            self.values[k] = []
            for text, value, low, high in catalog.OPTIONS[k]:
                n = number(low, high, value, wide=110)
                self.values[k].append(n)
                boxes += [label(text, "small", wrap=False), n]
            return (line(*boxes, None, edge=(0, 4, 0, 4)),)
        return scroll(card(label("Small checks and tests. Pick one, the answer appears in the log.", "h2"), *self.exclusive("tools", catalog.TOOL_MODES, extra)))

    def make_more(self):
        rows = []
        for k in plan.SINGLE:
            c = QCheckBox()
            c.toggled.connect(lambda *_: self.total())
            self.boxes[k] = c
            rows.append(Item(k, catalog.STEPS[k], c, side=self.badges(k), start=False))
        return scroll(card(label("Single parts and older versions", "h2"), label("The Daily tab already covers most of these. Use them if you want just one small part. "
                                                                                "Start on: anywhere in the game.", "small"), *rows))

    def make_events(self):
        how = card(label("Teach the bot a new event", "h2"),
                   label("When the game brings a new event, you can show the bot what to tap. It repeats exactly that whenever you like.", "muted"),
                   *[label(f"{i}.  {t}", wrap=True) for i, t in enumerate((
                       "Open the event screen in the game.", "Press Record here.", "Do the taps once in MuMu, slowly.", "Press Stop and give it a name, like \"New Year event\".",
                       "Tick it below, choose how many times or how many minutes, and press Run. Always start from the same screen."), 1)],
                   label("The bot taps blindly here: it repeats your taps without looking. Wait for animations while you record, and stay away from buttons that buy something.", "warning"),
                   line(button("Record", self.win.record, "primary"), button("Show me how, step by step", lambda: self.win.guide(), "link"), None), gap=8)
        all_ = [r for r in self.win.routines() if r["targets"]]
        mine, old = [r for r in all_ if r["recorded"]], [r for r in all_ if not r["recorded"]]
        if self.pick["events"] not in [r["name"] for r in all_]:
            self.pick["events"] = None
        by = {r["name"]: r for r in all_}

        def f(r):
            much = f"for {r['minutes']} min" if r["minutes"] else f"{r['repeats']} time{'s' * (r['repeats'] != 1)}" if r["repeats"] else "until you press Cancel"
            return r["name"], {"title": r["name"], "what": f"{len(r['targets'])} taps, about {plan.about(routines.seconds(r) / 60)[6:] if routines.seconds(r) >= 60 else format(routines.seconds(r), '.0f') + ' s'} a round. Runs {much}.",
                               "start": r["start"] or "Not written down yet. Press Edit to add it.", "tips": "Runs with your dailies too." if r.get("daily") and r.get("from_home") else ""}

        def extra(k):
            return (line(button("Edit", lambda: self.win.edit_routine(by[k]), "link"), button("Delete", lambda: self.win.delete_routine(by[k]), "link") if k not in routines.NEEDED else None, None),)
        rows = self.exclusive("events", [f(r) for r in mine + old], extra)
        n = len(mine)
        return scroll(how, card(label("Recorded by you", "h2"), *(rows[:n] or [label("Nothing yet. Press Record to add your first event.", "muted")])),
                      card(label("Jman's tap routines", "h2"), label("These come with the app. They also tap blindly, so start on the right screen.", "small"), *rows[n:]))

    # ---- choices
    def ticked(self, k, on):
        self.acc["ticks"] = [s for s in settings.STEPS if (on if s == k else s in self.acc["ticks"])]
        self.win.save()
        self.total()

    def tick_all(self, on):
        for k in self.acc["order"]:
            self.boxes[k].setChecked(on)

    def tick_left(self):
        day, done = settings.game_day(self.play), self.win.state()["done"]
        for k in self.acc["order"]:
            self.boxes[k].setChecked(done.get(k, {}).get("day") != day)

    def sorted(self):
        self.acc["order"] = [r.key for r in self.list.rows()]
        self.win.save()

    def chosen(self, tab, k):
        self.pick[tab] = k
        self.total()

    def show_tab(self, k):
        self.tab = k
        self.tabs[k].setChecked(True)
        self.stack.setCurrentIndex([t for t, _ in TABS].index(k))
        self.total()

    def tell_boss(self):
        if self.boss is None or not self.boss_alive():
            return
        t = settings.next_boss(self.play)
        if not t:
            self.boss.setText("World boss: turned off")
            return
        left = int((t - dt.datetime.now().astimezone()).total_seconds() // 60)
        self.boss.setText(f"Next world boss: {t.astimezone(settings.zone(self.play['zone'])).strftime('%H:%M')} (in {left // 60} h {left % 60} min)")

    def boss_alive(self):
        try:
            self.boss.text()
            return True
        except RuntimeError:
            return False

    # ---- running
    def parts(self):
        if self.tab in ("daily", "more"):
            steps = [k for k in (self.acc["ticks"] if self.tab == "daily" else plan.SINGLE) if k in self.boxes and self.boxes[k].isChecked()]
            return plan.daily_parts(self.acc, steps, self.win.routines() if self.tab == "daily" else ())
        k = self.pick[self.tab]
        if not k:
            return []
        if self.tab == "events":
            return [plan.routine_part(next(r for r in self.win.routines() if r["name"] == k))]
        return [{"mode": k, "args": [s for s in self.acc["order"] if s in self.acc["ticks"]] or list(self.acc["order"]) if k == "all" else [n.value() for n in self.values.get(k, ())]}]

    def total(self):
        if not self.stack.count():
            return
        parts = self.parts()
        steps = [s for p in parts if p["mode"] == "daily" for s in p["args"]]
        busy = self.win.engine.busy()
        if steps:
            self.sum.setText(f"Run {len(steps)} part{'s' * (len(steps) > 1)}, {plan.about(plan.minutes(steps))}")
        else:
            self.sum.setText(f"Run: {plan.title(parts[0])}" if parts else "Nothing is ticked yet")
        self.go.setText("Show the run" if busy else "Run")
        self.go.setEnabled(bool(parts) or busy)
        gems = any(self.play[g] for s in (steps or (parts[0]["args"] if parts and parts[0]["mode"] == "all" else [])) for g in catalog.GEMS.get(s, ()))
        limit = f"at most {self.play['gem_limit']:,} a day" if self.play["limit_on"] else "no daily limit"
        self.cost.setText("Another run is going on." if busy else f"This can spend gems ({limit})." if gems else "No gems will be spent." if steps else
                          "Start on: " + (next((f["start"] for k, f in catalog.LOOP_MODES + catalog.TOOL_MODES if k == parts[0]["mode"]), None)
                                          or next((r["start"] for r in self.win.routines() if r["name"] == parts[0].get("name")), "") or "the screen you recorded it on") if parts else "")

    def run(self):
        if self.win.engine.busy():
            self.win.go("run")
        elif self.go.isEnabled():
            self.win.start(self.parts())