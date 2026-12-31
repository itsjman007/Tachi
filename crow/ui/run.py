"""The run while it goes on, and its result."""
import os
import re

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QFrame, QPlainTextEdit, QProgressBar, QWidget

from .. import catalog, plan, system
from ..engine import edits
from . import art, theme
from .parts import button, card, column, empty, label, line, scroll, tell

WORDS = {"waiting": "Waiting", "running": "Now", "done": "Done", "missed": "Done, something left", "failed": "Failed", "passed": "Skipped"}


class Log(QPlainTextEdit):
    """The log. A line that names an action opens it in the click editor."""

    def __init__(self, win):
        super().__init__(readOnly=True)
        self.win, self.known = win, edits.load_actions()["actions"]
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)

    def action(self, at):
        """The action named in the line under the mouse, or ""."""
        m = re.search(r"\[([a-z0-9_]+\.[a-z0-9_]+)\]", self.cursorForPosition(at).block().text())
        return m.group(1) if m and m.group(1) in self.known else ""

    def mouseDoubleClickEvent(self, e):
        id_ = self.action(e.position().toPoint())
        if id_:
            self.win.open_click(id_)
        else:
            super().mouseDoubleClickEvent(e)

    def menu(self, at):
        id_, m = self.action(at), self.createStandardContextMenu()
        if id_:
            m.addSeparator()
            m.addAction("Change this click", lambda: self.win.open_click(id_))
        m.exec(self.mapToGlobal(at))


class RunPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.run = win, None
        self.setObjectName("page")
        self.head, self.sub = label("", "h1"), label("", "muted")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.nums = label("", "small")
        self.pause = button("Pause", self.toggle)
        self.skip = button("Skip this part", lambda: win.engine.send("skip"))
        self.stop = button("Cancel", win.engine.cancel, "primary", "Esc")
        self.again = button("Run only what is left", self.rerun, "primary")
        self.home = button("Back to Home", lambda: win.go("home"))
        self.live, self.over = QWidget(), QWidget()
        line(self.pause, self.skip, self.stop, None, parent=self.live)
        line(self.again, self.home, button("Open the log", self.open_log), button("Open the pictures", lambda: self.open(system.paths()["pictures"])), button("Report a problem", self.report), None, parent=self.over)
        self.note = label("", "warning")
        self.rows = column(gap=0)
        self.log = Log(win)
        self.log.setObjectName("log")
        self.log.setMaximumBlockCount(3000)
        self.log.setMinimumHeight(220)
        self.left = card(self.rows)
        self.body = scroll(self.note, self.left, card(label("Log", "h2"), label("Double-click a line with a name in [brackets] to change that click.", "small"), self.log))
        column(column(self.head, self.sub, self.bar, self.nums, self.live, self.over, gap=8, edge=(24, 20, 24, 8)), self.body, gap=0, parent=self)
        self.tick = QTimer(self, interval=500)
        self.tick.timeout.connect(self.numbers)
        self.draw()

    def begin(self, run):
        self.run = run
        self.log.clear()
        self.body.verticalScrollBar().setValue(0)
        self.tick.start()
        self.draw()

    def feed(self, e):
        if not self.run:
            return
        if e["event"] == "log":
            self.log.appendPlainText(e["text"])
            return
        if e["event"] == "end":
            self.tick.stop()
        self.note.setVisible(e["event"] == "waiting" or e["event"] not in ("step", "part", "end") and not self.note.isHidden())
        if e["event"] == "waiting":
            self.note.setText(e["text"])
        self.draw()

    def draw(self):
        r = self.run
        for w in (self.bar, self.nums, self.left):
            w.setVisible(r is not None)
        if r is None:
            self.head.setText("No run yet")
            self.sub.setText("Go to Home, tick what you want and press Run. You can follow it here.")
            self.live.hide()
            self.over.hide()
            self.note.hide()
            self.body.hide()
            return
        self.body.show()
        live = r.state == "running"
        self.live.setVisible(live)
        self.over.setVisible(not live)
        self.pause.setText("Resume" if r.paused else "Pause")
        self.skip.setVisible(any(p["mode"] in ("daily", "all") for p in r.parts))
        if live:
            self.head.setText("Paused" if r.paused else "Playing")
            self.sub.setText("Nothing is tapped until you press Resume." if r.paused else r.text)
        else:
            self.note.hide()
            title, text = r.alert()
            left = r.missed()
            self.head.setText(title)
            self.sub.setText("Look at the parts marked below. You can claim these yourself in the game." if left and r.state == "done" else text.split("\n\nNot finished:")[0])
            self.again.setVisible(bool(r.again()))
        empty(self.rows)
        colors = {"waiting": "off", "running": "accent_text", "done": "good", "missed": "warn", "failed": "accent_text", "passed": "muted"}
        for i, row in enumerate(r.rows):
            f = QFrame()
            f.setObjectName("row" if i < len(r.rows) - 1 else "rowlast")
            icon = label()
            icon.setWordWrap(False)
            icon.setPixmap(art.symbol(row["state"], theme.now[colors[row["state"]]]))
            icon.setFixedWidth(26)
            icon.setSizePolicy(icon.sizePolicy().Policy.Fixed, icon.sizePolicy().Policy.Preferred)
            name = label(row["title"], "strong" if row["state"] == "running" else "")
            took = f"{plan.clock(row['seconds'])}" if row["seconds"] is not None else ""
            text = column(line(name, label(WORDS[row["state"]] + (f"  {took}" if took else ""), "small", wrap=False)), *[label(m, "small") for m in row["missed"] if row["state"] != "waiting"], gap=2)
            line(icon, text, edge=(4, 8, 4, 8), parent=f)
            self.rows.addWidget(f)
        self.numbers()

    def numbers(self):
        r = self.run
        done, of = r.progress()
        loop = of == 1 and r.state == "running"
        self.bar.setRange(0, 0 if loop else of)
        if not loop:
            self.bar.setValue(done)
        t = [plan.clock(r.seconds())] + ([f"{done} of {of} parts"] if of > 1 else [])
        t.append(f"{r.gems:,.0f} gems spent" if r.gems else "No gems spent")
        if r.gold:
            t.append(f"{r.gold / 1000:,.0f}K gold donated")
        if r.balance is not None:
            t.append(f"{r.balance:,} gems left")
        self.nums.setText("   ".join(t))

    def toggle(self):
        self.win.engine.send("resume" if self.run.paused else "pause")

    def rerun(self):
        self.win.start(plan.daily_parts(self.win.account(), self.run.again()))

    def open(self, path):
        os.makedirs(path, exist_ok=True) if not os.path.splitext(path)[1] else None
        if os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            tell(self, "Nothing here yet", "There is no log for today.")

    def open_log(self):
        self.open(system.paths()["log"])

    def report(self):
        name, _ = QFileDialog.getSaveFileName(self, "Save the report", os.path.join(os.path.expanduser("~"), "Desktop", "problem_report.zip"), "Zip file (*.zip)")
        if name:
            logs, pics = system.report_zip(name, self.win.account()["id"])
            tell(self, "Report saved", f"It holds {logs} log file(s) and {pics} picture(s) of the game. The pictures can show your player name and your numbers. "
                                       "Nothing was sent: give the file to Jman yourself.")