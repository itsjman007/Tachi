"""The main window: pages on the left, one engine, tray, scheduler."""
import datetime as dt
import sys
import time

from PySide6.QtCore import QSize, QTimer, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QButtonGroup, QDialog, QFrame, QMainWindow, QMenu, QStackedWidget, QSystemTrayIcon, QWidget

from .. import APP_NAME, AUTHOR, GAME, REPO, VERSION, catalog, plan, settings, system, updates
from ..engine import hooks, routines
from . import alerts, art, events, guide, parts, theme
from .clicks import Clicks
from .home import Home
from .link import Engine
from .options import Options
from .parts import ask, button, column, combo, label, line, tell
from .run import RunPage

PAGES = [("home", "Home"), ("run", "Run"), ("clicks", "Clicks"), ("settings", "Settings"), ("help", "Help")]


class Window(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app, self.paths = app, system.paths()
        self.data, self.problems = settings.load(self.paths["settings"])
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(art.app_icon())
        self.resize(1080, 760)
        self.setMinimumSize(860, 600)
        self.engine, self.back = Engine(), alerts.Background()
        self.engine.event.connect(self.feed)
        self.engine.finished.connect(self.over)
        self.listener = None                        # the recorder or the check page; None = a normal run
        self.auto, self.told, self.closing = False, 0, False
        self.tray = QSystemTrayIcon(art.app_icon(), self)
        menu = QMenu(self)
        menu.addAction("Open", self.come)
        menu.addAction("Stop the run", self.engine.cancel)
        menu.addSeparator()
        menu.addAction("Close the app", self.leave)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip(APP_NAME)
        self.tray.activated.connect(lambda why: why != QSystemTrayIcon.Context and self.come())
        self.tray.messageClicked.connect(self.come)
        self.build()
        for keys, do in (("Ctrl+Return", self.press_run), ("Ctrl+Enter", self.press_run), ("Esc", self.press_esc), *((f"Ctrl+{i}", lambda k=k: self.go(k)) for i, (k, _) in enumerate(PAGES, 1))):
            QShortcut(QKeySequence(keys), self, do)
        self.watch = QTimer(self, interval=20000)
        self.watch.timeout.connect(self.on_time)
        self.watch.start()

    def build(self, page="home"):
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(220)
        self.nav, items = QButtonGroup(self), []
        for k, t in PAGES:
            b = button(t, lambda k=k: self.go(k), "nav")
            b.setCheckable(True)
            b.setIcon(QIcon(art.symbol(k, theme.now["muted"], 18)))
            b.setIconSize(QSize(18, 18))
            self.nav.addButton(b)
            items.append(b)
        self.buttons = dict(zip([k for k, _ in PAGES], items))
        self.who = QWidget()
        self.who_box = column(gap=4, parent=self.who)
        self.now = label("", "small")
        column(guide.brand(), parts_gap(8), *items, None, self.now, self.who, gap=4, edge=(12, 16, 12, 16), parent=side)
        self.stack = QStackedWidget()
        old = getattr(self, "run_page", None)
        self.home, self.run_page, self.clicks, self.options, self.help = Home(self), RunPage(self), Clicks(self), Options(self), guide.help_page(self)
        if old and old.run:
            self.run_page.log.setPlainText(old.log.toPlainText())
            self.run_page.run = old.run
            self.run_page.draw()
            if old.run.state == "running":
                self.run_page.tick.start()
        if old:
            old.tick.stop()
        self.pages = {"home": self.home, "run": self.run_page, "clicks": self.clicks, "settings": self.options, "help": self.help}
        for k, _ in PAGES:
            self.stack.addWidget(self.pages[k])
        body = QWidget()
        line(side, self.stack, gap=0, parent=body)
        self.setCentralWidget(body)
        self.refresh()
        self.go(page)
        self.stack.setFocus()

    # ---- what the pages use
    def account(self):
        return next(a for a in self.data["accounts"] if a["id"] == self.data["current"])

    def state(self):
        return hooks.State(system.paths(self.data["current"])["state"], lambda: settings.game_day(self.account()["play"])).data

    def routines(self):
        return routines.load(self.paths["routines"], self.paths["starter"])

    def adb(self):
        return system.find_adb(self.data["adb"])

    def save(self):
        try:
            settings.save(self.paths["settings"], self.data)
        except OSError as e:
            tell(self, "The settings could not be saved", f"Is the disk full?\n{e}")

    def refresh(self):
        self.home.refresh()
        self.options.refresh()
        self.clicks.refresh()
        parts.empty(self.who_box)
        if len(self.data["accounts"]) > 1:
            c = combo({a["id"]: a["name"] for a in self.data["accounts"]}, self.data["current"])
            c.currentIndexChanged.connect(lambda _: self.use_account(c.currentData()))
            c.setAccessibleName("Account")
            self.who_box.addWidget(label("Account", "small"))
            self.who_box.addWidget(c)

    def use_account(self, id_):
        if self.engine.busy():
            tell(self, "A run is going on", "Switch the account when it is finished.")
        else:
            self.data["current"] = id_
            self.save()
        QTimer.singleShot(0, self.refresh)

    def go(self, page):
        if page == "home" and self.stack.currentWidget() is not self.home:
            self.home.refresh()
        self.buttons[page].setChecked(True)
        self.stack.setCurrentWidget(self.pages[page])

    def open_click(self, id_):
        self.go("clicks")
        self.clicks.open(id_)

    def open_settings(self, name):
        self.go("settings")
        self.options.open(name)

    def set_theme(self, name):
        self.data["theme"] = name
        self.save()
        theme.apply(self.app, name)
        QTimer.singleShot(0, lambda: (self.build("settings"), self.options.open("App and MuMu")))

    # ---- running
    def job(self, parts_, **more):
        return {"account": self.account(), "adb": self.data["adb"], "package": self.data["package"], "parts": parts_, **more}

    def start(self, parts_, auto=False):
        if not parts_ or self.engine.busy():
            return False
        self.listener, self.auto = None, auto
        self.run_page.begin(plan.Run(parts_))
        self.go("run")
        self.engine.start(self.job(parts_, open_game=self.account()["play"]["open_game"] and parts_[0]["mode"] not in dict(catalog.TOOL_MODES)))
        self.home.total()
        return True

    def feed(self, e):
        if self.listener:
            self.listener(e)
            return
        r = self.run_page.run
        r.feed(e)
        self.run_page.feed(e)
        self.now.setText("" if r.state != "running" else "Paused" if r.paused else f"Playing: {r.text}")
        if e["event"] == "waiting" and time.time() - self.told > 600:
            self.told = time.time()
            self.alert("The bot needs you", e["text"])
        if e["event"] == "end" and r.state != "cancelled":
            tool = r.parts[0]["mode"] in dict(catalog.TOOL_MODES)
            if not tool or r.state == "error":
                self.alert(*r.alert())

    def over(self):
        was, self.listener = self.listener, None
        self.now.setText("")
        self.home.refresh()
        r = self.run_page.run
        if not was and r and r.state == "done" and r.parts[0]["mode"] == "daily":
            after = self.account()["play"]["after"]
            if after == "close":
                self.close_game()
            elif after == "shutdown":
                self.shut_down()

    def close_game(self):
        exe, device, package = self.adb(), self.account()["device"], self.data["package"]
        self.back.run(lambda: system.adb(exe, device, "shell", f"am force-stop {package}"))

    def shut_down(self):
        ok, said = system.run(["shutdown", "/s", "/t", "120", "/c", f"{APP_NAME}: the run is finished."])
        if not ok:
            self.alert("The PC could not be shut down", said.strip()[:200])
        elif ask(self, "The PC shuts down in 2 minutes", "The run is finished. Save your work, or stop the shutdown.", "Don't shut down", "Let it shut down"):
            system.run(["shutdown", "/a"])

    def probe(self, listener):
        self.small({"mode": "probe"}, listener)

    def small(self, part, listener):
        """Something short for a window of the app, not a run."""
        self.listener = listener
        self.engine.start(self.job([part]))

    def press_run(self):
        if self.stack.currentWidget() is self.home:
            self.home.run()

    def press_esc(self):
        if self.engine.busy() and not self.listener and ask(self, "Stop the run?", "What is already claimed stays claimed.", "Stop it", "Keep playing"):
            self.engine.cancel()

    # ---- custom events
    def guide(self):
        g = events.Guide(self)
        if g.exec() == QDialog.Accepted:
            self.data["recorder_seen"] = True
            self.save()
            self.record()

    def record(self):
        if self.engine.busy():
            tell(self, "A run is going on", "Record when it is finished.")
            return
        if not self.data["recorder_seen"]:
            self.data["recorder_seen"] = True
            self.save()
            self.guide()
            return
        got = self.record_taps(self)
        if got:
            self.edit_routine(routines.whole({"name": "New event", "targets": got["targets"], "recorded": True, "picture": got["picture"], "look": got["look"]}), got["warnings"], True)

    def record_taps(self, parent):
        """The recorder on top of MuMu. What it wrote down, or None."""
        box = events.Recorder(self, parent)
        self.small({"mode": "record"}, box.feed)
        return box.result_ if box.exec() == QDialog.Accepted else None

    def edit_routine(self, r, warnings=(), new=False):
        e = events.Editor(self, r, warnings, new)
        if e.exec() != QDialog.Accepted:
            return
        all_ = self.routines()
        if new:
            all_.append(e.r)
        else:
            all_ = [e.r if x["name"] == e.old else x for x in all_]
        routines.save(self.paths["routines"], all_)
        self.home.pick["events"] = e.r["name"]
        self.home.tab = "events"
        self.home.refresh()

    def delete_routine(self, r):
        if ask(self, f"Delete \"{r['name']}\"?", "The recorded taps are gone then.", "Delete", danger=True):
            routines.save(self.paths["routines"], [x for x in self.routines() if x["name"] != r["name"]])
            self.home.refresh()

    # ---- alerts, tray, schedule
    def toast(self, title, text):
        self.tray.show()
        self.tray.showMessage(title, text[:250], art.app_icon(), 15000)

    def alert(self, title, text):
        if self.data["windows_alerts"]:
            self.toast(title, text)
        if self.data["phone_alerts"]:
            topic = self.data["phone_topic"]
            self.back.run(lambda: alerts.send_phone(topic, f"{APP_NAME}: {title}", text))

    def on_time(self):
        """Every 20 seconds: is it time for the daily run? Up to 30 minutes late counts too (the PC was asleep)."""
        play = self.account()["play"]
        if not play["schedule"] or self.engine.busy() or QApplication.activeModalWidget():
            return
        now = dt.datetime.now().astimezone(settings.zone(play["zone"]))
        late = (now - settings._at(now.date(), play["schedule_time"], settings.zone(play["zone"]))).total_seconds()
        day = now.date().isoformat()
        if 0 <= late < 1800 and self.data.get("auto_day") != day:
            self.data["auto_day"] = day
            parts_ = plan.daily_parts(self.account(), self.account()["ticks"], self.routines())
            if parts_:
                self.toast("Starting your dailies", "Press Cancel in the app to stop them.")
                self.start(parts_, auto=True)

    def tell_schedule(self):
        play = self.account()["play"]
        if play["schedule"]:
            self.toast("Daily start is on", f"The dailies start at {play['schedule_time']}. Leave the app open, it can sit in the tray.")

    def look_for_update(self, asked=False):
        """At the start, and from Help and Settings. Without an address (REPO) nothing is asked."""
        if not REPO:
            if asked:
                tell(self, "No updates yet", f"{AUTHOR} has not put this app online yet. You have version {VERSION}.")
            return

        def got(u):
            if isinstance(u, dict):
                if asked or u["version"] != self.data["skip_version"]:
                    self.offer_update(u)
            elif asked and isinstance(u, Exception):
                tell(self, "Could not look for updates", "Check your internet connection and try again.")
            elif asked:
                tell(self, "You have the newest version", f"Version {VERSION}.")
        self.back.run(updates.latest, got)

    def offer_update(self, u):
        if self.engine.busy() or QApplication.activeModalWidget():     # never in the way of a run: asked again later
            QTimer.singleShot(60000, lambda: self.offer_update(u))
            return
        d = guide.Update(self, u)
        d.exec()

    def install_update(self, path):
        """The checked installer is there: save, back up, close and let it work. It opens the app again."""
        if self.engine.busy():
            return "A run is going on. Update when it is finished."
        try:
            updates.backup()
            updates.install(path)
        except OSError as e:
            return f"The update could not be started. {e}"
        QTimer.singleShot(0, self.leave)
        return ""

    # ---- windows
    def wizard(self, first=False):
        w = guide.Wizard(self, first)
        QTimer.singleShot(0, lambda: None if first else w.look())
        w.exec()
        self.refresh()

    def first_steps(self):
        self.wizard(True)

    def about(self):
        d = QDialog(self)
        d.setWindowTitle(f"About {APP_NAME}")
        column(guide.brand(True), label(f"Version {VERSION}\nMade by {AUTHOR}"), label(f"A fan-made helper for {GAME}. It has nothing to do with the makers of the game.", "small"), label(guide.RULES, "small"),
               line(None, button("Close", d.accept, "primary")), gap=16, edge=24, parent=d)
        d.setMinimumWidth(440)
        d.exec()

    def come(self):
        self.showNormal() if self.isMinimized() or not self.isVisible() else None
        self.raise_()
        self.activateWindow()

    def leave(self):
        self.closing = True
        self.close()

    def closeEvent(self, e):
        busy = self.engine.busy() and not self.listener
        if not self.closing and (busy or self.account()["play"]["schedule"]):
            self.hide()                             # the run or the schedule goes on
            self.toast("Still running", "The app is in the tray next to the clock. Right-click it to close it.")
            e.ignore()
            return
        if busy and not ask(self, "Stop the run and close?", "What is already claimed stays claimed.", "Stop and close", "Keep playing"):
            self.closing = False
            e.ignore()
            return
        if self.engine.busy():
            self.engine.quit()
        self.tray.hide()
        e.accept()
        self.app.quit()


def parts_gap(h):
    w = QWidget()
    w.setFixedHeight(h)
    return w


def crash(kind, value, trace):
    import os
    import traceback
    p = system.paths()
    os.makedirs(p["logs"], exist_ok=True)
    with open(p["log"], "a", encoding="utf-8") as f:
        f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + "Problem in the window:\n" + "".join(traceback.format_exception(kind, value, trace)))


def main():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{AUTHOR}.{APP_NAME}")       # own icon in the taskbar and name on the toasts
    sys.excepthook = crash
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    from PySide6.QtCore import QLockFile
    import os
    os.makedirs(system.data_dir(), exist_ok=True)
    lock = QLockFile(os.path.join(system.data_dir(), "app.lock"))
    if not lock.tryLock(200):
        theme.apply(app, "system")
        tell(None, f"{APP_NAME} is already open", "Look in the taskbar or in the tray next to the clock.")
        return
    system.tidy()
    parts.start()
    data, _ = settings.load(system.paths()["settings"])
    theme.apply(app, data["theme"])
    w = Window(app)
    app.styleHints().colorSchemeChanged.connect(lambda _: w.data["theme"] == "system" and (theme.apply(app, "system"), w.build()))
    w.tray.show()
    w.show()
    if w.problems:
        tell(w, "Some settings were not valid", "\n".join(w.problems[:8]))
    if not w.data["ready"]:
        QTimer.singleShot(200, lambda: w.wizard(True))
    if w.data["check_updates"]:
        QTimer.singleShot(3000, w.look_for_update)
    app.exec()