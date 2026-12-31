"""Recording taps, and the window where a routine is named, checked and changed."""
import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QCheckBox, QDialog, QLineEdit, QListWidget, QStackedWidget, QWidget

from .. import catalog, system
from ..engine import routines
from . import art, theme
from .parts import ask, button, card, column, combo, label, line, number, scroll

GUIDE = [
    ("Open the event in the game", "Go to the screen where you want to start, for example the New Year event page. The bot will always have to start from this same screen."),
    ("Press Record", "A small window stays on top. From then on, every tap you make in MuMu is written down, with its place and the time between the taps."),
    ("Do the taps once, slowly", "Wait until each animation is over before the next tap. The bot keeps your timing, and the game is sometimes slower than today."),
    ("Stay away from buttons that buy something", "The bot repeats your taps without looking. The app warns you if one of them was on a price, but look yourself too."),
    ("Press Stop and give it a name", "Then choose how many times or how many minutes. You find it under Custom events: tick it and press Run."),
]


class Guide(QDialog):
    """The walkthrough for the first time."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("How to teach the bot an event")
        self.setMinimumSize(520, 280)
        self.at = 0
        self.step, self.head, self.text = label("", "small"), label("", "h2"), label()
        self.back, self.next = button("Back", lambda: self.move_to(self.at - 1)), button("Next", lambda: self.move_to(self.at + 1), "primary")
        column(self.step, self.head, self.text, None, line(button("Close", self.reject), None, self.back, self.next), gap=12, edge=24, parent=self)
        self.move_to(0)
        self.next.setFocus()

    def move_to(self, i):
        if i >= len(GUIDE):
            self.accept()
            return
        self.at = max(i, 0)
        self.step.setText(f"Step {self.at + 1} of {len(GUIDE)}")
        self.head.setText(GUIDE[self.at][0])
        self.text.setText(GUIDE[self.at][1])
        self.back.setEnabled(self.at > 0)
        self.next.setText("I'm ready to record" if self.at == len(GUIDE) - 1 else "Next")


class Recorder(QDialog):
    """Small window on top of MuMu while the player taps."""

    def __init__(self, win, parent=None):
        super().__init__(parent or win)
        self.win, self.result_, self.taps = win, None, 0
        self.setWindowTitle("Recording")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setMinimumWidth(380)
        self.head, self.text = label("Getting ready", "h2"), label("Wait a moment before you tap.", "muted")
        self.stop = button("Stop", self.finish, "primary")
        self.stop.setEnabled(False)
        column(self.head, self.text, line(None, button("Throw away", self.reject), self.stop), gap=12, edge=20, parent=self)

    def feed(self, e):
        k = e["event"]
        if k == "recording":
            self.head.setText("Recording. Tap in MuMu now")
            self.text.setText("0 taps so far")
            self.stop.setEnabled(True)
        elif k == "tap":
            self.taps = e["n"]
            self.text.setText(f"{e['n']} tap{'s' * (e['n'] != 1)} so far. Last one at {e['x']}, {e['y']}")
        elif k == "checking":
            self.head.setText("Checking your taps")
            self.text.setText("Looking for buttons that cost money.")
        elif k == "recorded":
            self.result_ = e
        elif k == "end":
            if e["state"] == "error":
                title, help_ = catalog.error(e["code"], e["text"])
                self.head.setText(title)
                self.text.setText(help_)
                self.stop.setEnabled(False)
            elif self.result_ and self.result_["targets"]:
                self.accept()
            elif self.result_:
                self.head.setText("No taps were recorded")
                self.text.setText("Tap inside the MuMu window while this window says Recording. If it still stays at 0, restart MuMu and try again.")
                self.stop.setEnabled(False)

    def finish(self):
        self.stop.setEnabled(False)
        self.win.engine.send("stop")

    def reject(self):
        self.win.engine.cancel()
        super().reject()


class Map(QWidget):
    """The start screen with numbered taps on it."""

    def __init__(self, picture):
        super().__init__()
        self.pic, self.targets, self.at = QPixmap(picture) if picture else QPixmap(), [], -1
        self.setFixedSize(560, 315)
        self.setAccessibleName("Picture of the start screen with the numbered taps")

    def paintEvent(self, _):
        q = QPainter(self)
        q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        q.fillRect(self.rect(), QColor(theme.now["hover"]))
        if not self.pic.isNull():
            q.drawPixmap(self.rect(), self.pic)
        k = self.width() / 1920
        for i, t in enumerate(self.targets):
            a = QPointF(t["xPos"] * k, t["yPos"] * k)
            chosen = i == self.at
            if t.get("xPos1", -1) >= 0:
                q.setPen(QPen(QColor(art.RED), 3))
                q.drawLine(a, QPointF(t["xPos1"] * k, t["yPos1"] * k))
            r = 13 if chosen else 10
            q.setPen(QPen(QColor("white"), 2))
            q.setBrush(QColor(art.RED) if chosen or self.at < 0 else QColor("#444444"))
            q.drawEllipse(a, r, r)
            q.drawText(QRectF(a.x() - r, a.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(i + 1))


class Editor(QDialog):
    """Name, start screen, how often, and the steps."""

    def __init__(self, win, r, warnings=(), new=False):
        super().__init__(win)
        self.win, self.r, self.new = win, {**r, "targets": [dict(t) for t in r["targets"]]}, new
        self.setWindowTitle("Save your event" if new else f"Edit: {r['name']}")
        self.resize(1060, 700)
        self.name = QLineEdit("" if new else r["name"])
        self.name.setPlaceholderText("For example: New Year event")
        self.name.setMaxLength(40)
        self.name.setEnabled(new or r["name"] not in routines.NEEDED)
        self.start = QLineEdit(r["start"])
        self.start.setPlaceholderText("For example: Events > New Year, the page with the red envelopes")
        self.kind = combo({"times": "This many times", "minutes": "For this many minutes", "ever": "Until I press Cancel"}, "minutes" if r["minutes"] else "times" if r["repeats"] else "ever", 200)
        self.much = number(1, 9999, r["minutes"] or r["repeats"] or 1, wide=100)
        self.kind.currentIndexChanged.connect(lambda _: self.much.setVisible(self.kind.currentData() != "ever"))
        self.much.setVisible(self.kind.currentData() != "ever")
        self.speed = number(25, 300, r["speed"], "%", 100)
        self.home, self.daily = QCheckBox("Go to the village (home screen) first"), QCheckBox("Run it with my dailies too")
        self.home.setChecked(r["from_home"])
        self.daily.setChecked(bool(r.get("daily")))
        self.daily.setEnabled(r["from_home"])
        self.home.toggled.connect(self.daily.setEnabled)
        self.check = QCheckBox("Check that it is the same screen before the first tap")
        self.check.setChecked(r["check"] and bool(r["look"]))
        self.check.setEnabled(bool(r["look"]))
        self.wrong = label("", "bad")
        self.map = Map(os.path.join(system.paths()["pictures"], os.path.basename(r["picture"])) if r["picture"] else "")
        self.steps = QListWidget()
        self.steps.setMinimumHeight(150)
        self.steps.currentRowChanged.connect(self.show_step)
        self.wait = number(50, 600000, 1000, "ms", 130)
        self.wait.valueChanged.connect(self.set_wait)
        self.remove = button("Remove this tap", self.remove_step)
        warn = [label("Careful, a price or a buy button was under " + ", ".join(f"tap {w['step']} (\"{w['text']}\")" for w in warnings[:5]) + ". Remove it, or record again, if it could spend something.", "warning")] \
            if warnings else []
        left = column(label("Name", "strong"), self.name, label("Which screen does it start on?", "strong"), self.start, label("How often?", "strong"), line(self.kind, self.much, None),
                      line(label("Speed", "strong", wrap=False), self.speed, label("100% = as you did it", "small", wrap=False), None), self.home, self.daily, self.check,
                      label("The village option only fits if you started recording on the village.", "small"), None)
        right = column(self.map, self.steps, line(label("Wait after it", "", wrap=False), self.wait, None, self.remove))
        body = QWidget()
        column(*warn, line(left, right, gap=24), gap=12, parent=body)
        column(body, self.wrong, line(None, button("Throw away" if new else "Go back", self.reject), button("Save", self.keep, "primary")), gap=12, edge=20, parent=self)
        self.fill(0)

    def fill(self, at):
        self.map.targets = self.r["targets"]
        self.steps.clear()
        self.steps.addItems([f"{i}.  {routines.tell(t)}" for i, t in enumerate(self.r["targets"], 1)])
        self.steps.setCurrentRow(min(at, self.steps.count() - 1))

    def show_step(self, i):
        self.map.at = i
        self.map.update()
        self.remove.setEnabled(self.steps.count() > 1)
        if 0 <= i < len(self.r["targets"]):
            self.wait.blockSignals(True)
            self.wait.setValue(int(self.r["targets"][i]["delayValue"]))
            self.wait.blockSignals(False)

    def set_wait(self, ms):
        i = self.steps.currentRow()
        if i >= 0:
            self.r["targets"][i]["delayValue"] = ms
            self.steps.item(i).setText(f"{i + 1}.  {routines.tell(self.r['targets'][i])}")

    def remove_step(self):
        i = self.steps.currentRow()
        if i >= 0 and len(self.r["targets"]) > 1:
            del self.r["targets"][i]
            self.fill(i)

    def keep(self):
        bad = routines.name_problem(self.name.text(), self.win.routines(), None if self.new else self.r["name"])
        if bad:
            self.wrong.setText(bad)
            self.name.setFocus()
            return
        kind = self.kind.currentData()
        self.old = self.r["name"]
        self.r.update(name=self.name.text().strip(), start=self.start.text().strip(), repeats=0 if kind == "ever" else self.much.value() if kind == "times" else 1,
                      minutes=self.much.value() if kind == "minutes" else 0, speed=self.speed.value(), from_home=self.home.isChecked(), daily=self.daily.isChecked() and self.home.isChecked() and kind != "ever",
                      check=self.check.isChecked())
        self.accept()