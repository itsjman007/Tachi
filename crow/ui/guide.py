"""First start, and the Help page."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QDialog, QFileDialog, QPlainTextEdit, QProgressBar, QRadioButton, QStackedWidget, QWidget

from .. import APP_NAME, AUTHOR, GAME, VERSION, settings, system, updates
from . import art, theme
from .parts import Tagline, button, card, column, empty, label, line, number, scroll, zone_box

RULES = "Bots may be against the rules of the game, and an account that uses one can be blocked. Use it at your own risk."
CHECKS = [("reader", "Windows can read English text", system.ENGLISH), ("mumu", "MuMu Player is installed", "Install MuMu Player, or press Choose adb.exe if it is in an unusual folder."),
          ("connected", "The app can talk to MuMu", "Open MuMu and wait until Android has started, then check again. With several players, choose the right one in Settings > App and MuMu."),
          ("screen", "The screen is 1920 x 1080", "In MuMu open Settings > Display, choose 1920 x 1080 (landscape), and restart MuMu."),
          ("game", "The bot can read the game", "Open the game in MuMu, then check again. The game has to be in English.")]


def brand(big=False):
    pic = label(wrap=False)
    pic.setPixmap(art.logo(56 if big else 36))
    pic.setAccessibleName(APP_NAME)
    return line(pic, column(label(APP_NAME, "brand", wrap=False), Tagline(11 if big else 9), gap=0), None, gap=12)


class Wizard(QDialog):
    def __init__(self, win, first=True):
        super().__init__(win)
        self.win, self.first = win, first
        self.setWindowTitle(f"Welcome to {APP_NAME}" if first else "Check everything")
        self.resize(660, 560)
        self.stack = QStackedWidget()
        for p in ([self.hello()] if first else []) + [self.check()] + ([self.choices()] if first else []):
            self.stack.addWidget(p)
        self.back, self.next = button("Back", lambda: self.turn(-1)), button("Next", lambda: self.turn(1), "primary")
        column(self.stack, line(button("Set up later" if first else "Close", self.reject), None, self.back, self.next), gap=16, edge=24, parent=self)
        self.turn(0)
        self.next.setFocus()

    def turn(self, by):
        i = self.stack.currentIndex() + by
        if i >= self.stack.count():
            self.finish()
            return
        self.stack.setCurrentIndex(i)
        self.back.setVisible(self.first)
        self.back.setEnabled(i > 0)
        self.next.setText("Done" if i == self.stack.count() - 1 else "Next")
        if by and self.stack.currentWidget() is self.checks:
            self.look()

    def hello(self):
        w = QWidget()
        column(brand(True), label(f"This app plays your dailies in {GAME}: tick what you want, press Run, and it taps for you in MuMu Player."),
               label("You choose what it does and in which order. Gems are only spent on what you allow. It never presses a button with a real price."),
               label("The next pages check your PC and ask for a few choices. It takes about 2 minutes. Open MuMu and the game now, so they can be checked."), label(RULES, "warning"), None, gap=16, parent=w)
        return w

    def check(self):
        self.checks, self.rows = QWidget(), {}
        items = []
        for k, title, _ in CHECKS:
            icon, name, text = label(wrap=False), label(title, "strong"), label("", "small")
            icon.setFixedWidth(26)
            icon.setAlignment(Qt.AlignTop)
            text.hide()
            self.rows[k] = (icon, text)
            items.append(line(icon, column(name, text, gap=2)))
        self.said = label("", "muted")
        column(label("Is everything ready?", "h2"), self.said, card(*items, gap=12), line(button("Check again", self.look), button("Choose adb.exe", self.choose), None), None, gap=12, parent=self.checks)
        self.show_checks({})
        return self.checks

    def show_checks(self, got, over=False):
        for k, _, fix in CHECKS:
            icon, text = self.rows[k]
            r = got.get(k)
            state, color = ("waiting", "off") if r is None else ("done", "good") if r["ok"] else ("failed", "accent_text")
            icon.setPixmap(art.symbol(state, theme.now[color]))
            text.setVisible(bool(r and not r["ok"]))
            text.setText(fix + (f" Now it is {r['text']}." if k == "screen" and r and r["text"] else ""))
        if over:
            good = all(got.get(k, {}).get("ok") for k, _, _ in CHECKS)
            self.said.setText("Everything is ready." if good else "Something is missing. You can go on and fix it later.")

    def look(self):
        if self.win.engine.busy():
            self.said.setText("A run is going on. Check again when it is finished.")
            return
        self.got = {}
        self.show_checks({})
        self.said.setText("Checking. This takes a few seconds.")
        self.win.probe(self.feed)

    def feed(self, e):
        if e["event"] == "probe":
            self.got[e["what"]] = e
            self.show_checks(self.got)
        elif e["event"] == "end":
            self.show_checks(self.got, True)
            if e["state"] == "error":
                self.said.setText(e["text"])

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose MuMu's adb.exe", "C:\\Program Files", "adb.exe (adb.exe)")
        if name:
            self.win.data["adb"] = name
            self.win.save()
            self.look()

    def choices(self):
        w, self.picks, rows = QWidget(), QButtonGroup(self), []
        for name, text in settings.PROFILES.items():
            r = QRadioButton(name)
            r.setChecked(name == "Free only")
            r.setProperty("profile", name)
            self.picks.addButton(r)
            rows.append(column(r, line(label(text, "small"), edge=(26, 0, 0, 0)), gap=2))
        self.zone = zone_box("", "Same as this PC")
        column(label("How should it play?", "h2"), card(*rows, gap=12), line(label("Where do you live? The world boss times are worked out for you."), self.zone, gap=16),
               label("You can change all of this later in Settings.", "small"), None, gap=16, parent=w)
        return w

    def finish(self):
        if self.first:
            a = self.win.account()
            a["play"] = {**settings.profile(self.picks.checkedButton().property("profile")), "zone": self.zone.currentData() or ""}
        self.win.data["ready"] = True
        self.win.save()
        self.accept()

    def reject(self):
        self.win.data["ready"] = True
        self.win.save()
        super().reject()


class Update(QDialog):
    """A new version: what is in it, and one button that does the rest."""

    def __init__(self, win, u):
        super().__init__(win)
        self.win, self.u, self.alive = win, u, True
        self.setWindowTitle("Update")
        self.resize(520, 420)
        notes = QPlainTextEdit(u["notes"] or "The maker wrote no notes for this version.", readOnly=True)
        self.bar, self.said = QProgressBar(), label("", "small")
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 100)
        self.bar.hide()
        self.go = button("Update now", self.start, "primary")
        self.skip = button("Skip this version", self.never, "link")
        self.later = button("Later", self.reject)
        column(label(f"Version {u['version']} is ready", "h1"), label(f"You have {VERSION}. {APP_NAME} closes, updates itself and opens again. Your settings, recordings and click changes stay; a copy of them is made first.", "muted"),
               label("What is new", "strong"), notes, self.bar, self.said, line(self.skip, None, self.later, self.go), gap=12, edge=24, parent=self)
        self.go.setFocus()

    def start(self):
        for b in (self.go, self.skip):
            b.setEnabled(False)
        self.bar.show()
        self.said.setText("Downloading")
        back, part = self.win.back, [0]

        def said(x):                                # called from the other thread
            if int(x * 100) > part[0]:
                part[0] = int(x * 100)
                back.answer.emit(lambda v: self.alive and self.bar.setValue(v), part[0])
        back.run(lambda: updates.download(self.u, said), self.ready)

    def ready(self, path):
        if not self.alive:
            return
        bad = str(path) if isinstance(path, updates.Refused) else "The download failed. Check your internet connection and try again." if isinstance(path, Exception) else self.win.install_update(path)
        if bad:
            self.said.setText(bad)
            self.bar.hide()
            for b in (self.go, self.skip):
                b.setEnabled(True)
        else:
            self.said.setText("Installing")
            self.accept()

    def never(self):
        self.win.data["skip_version"] = self.u["version"]
        self.win.save()
        self.reject()

    def done(self, r):
        self.alive = False
        super().done(r)


HELP = [
    ("Your first run", "1.  Open MuMu and the game.\n2.  On Home, tick what you want and press Run.\n3.  Leave the MuMu window alone while the bot plays. You can use other programs, and MuMu may be behind them, but don't minimise it.\n"
                       "4.  At the end you see what was done, and what is left for you to claim by hand."),
    ("Pause, Skip, Cancel", "Pause stops all taps until you press Resume. The game itself goes on.\nSkip this part goes to the next part.\nCancel stops everything within about 3 seconds."),
    ("Teach the bot a new event", "Home > Custom events. Open the event screen in the game, press Record, do the taps once slowly in MuMu, press Stop, and give it a name like \"New Year event\". Then tick it, choose how many times or "
                                  "how many minutes, and press Run.\n\nAlways start from the same screen. Wait for animations while you record. Don't record buttons that buy something: the bot repeats your taps without looking."),
    ("Change what the bot clicks", "Open Clicks on the left and choose a feature. You see everything it taps, swipes and waits for, in its usual order. Open a line to change it.\n\n"
                                   "Wrong place: open the right screen in the game, press Pick on screen and click the right place in the picture. Test it in the game does it once.\n\n"
                                   "Add your own steps before it, after it or instead of it: press Record and do them in the game, or add single taps, swipes, words and waits. To leave a click out, untick Do this step.\n\n"
                                   "Every tap is written in the log on the Run page, with its name and the reason. Double-click such a line to change that click.\n\n"
                                   "Reset to original takes a change back. Each account has its own changes, and profiles and exported files hold them too. "
                                   "The bot still never presses prices or buy buttons, also not in your own steps."),
    ("Updates", "The app looks for a new version when it starts, and with the button below. Update now downloads it, checks it, makes a copy of your settings and installs it. Nothing is updated while the bot plays."),
    ("Gems and gold", "Settings > Gems and gold. Each thing that costs gems has its own switch, and a daily limit covers all of them together. If a limit is on and the app cannot read how many gems you have, it spends nothing.\n\n"
                      "Buttons with a real price are never pressed."),
    ("World boss", "Settings > World boss and tower. Choose where you live and the app works out the times. If the boss comes at another time on your server, tick Set the times myself.\n\n"
                   "The bot goes to the boss by itself while Cultivation Tower + world boss is running."),
    ("Start by itself every day", "Settings > Start and finish. The app has to be open. If you close the window while this is on, it stays in the tray next to the clock."),
    ("If something goes wrong", "Taps land in the wrong place: MuMu has to be 1920 x 1080. Tools > Check screen size tells you.\n\nThe bot does nothing: it may not know the screen. It then waits and tells you, and goes on once you leave that screen.\n\n"
                                "MuMu is not found or not connected: Settings > App and MuMu > Check everything again.\n\nStill stuck: press Report a problem after the run and give the file to " + AUTHOR + "."),
    ("Keys", "Ctrl + Enter: Run\nEsc: Cancel the run\nSpace: tick or untick\nAlt + Up or Down: move a daily up or down\nCtrl + 1 to 5: Home, Run, Clicks, Settings, Help"),
    ("Good to know", RULES + "\n\nAfter a game update some buttons can move or get new names. The bot then skips what it does not find and tells you."),
]


def help_page(win):
    w = QWidget()
    w.setObjectName("page")
    about = card(brand(True), label(f"Version {VERSION}. Made by {AUTHOR}.", "muted"), label("A fan-made helper. It has nothing to do with the makers of the game.", "small"),
                 line(button("Check for updates", lambda: win.look_for_update(True)), button("Check everything again", win.wizard), button("Show the first steps", win.first_steps, "link"), button("About", win.about, "link"), None))
    column(line(label("Help", "h1"), edge=(24, 20, 24, 8)), scroll(*[card(label(t, "h2"), label(x)) for t, x in HELP], about), gap=0, parent=w)
    return w