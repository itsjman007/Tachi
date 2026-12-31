"""The click editor: every tap, swipe, search and wait of the bot in a list, and the window that changes one."""
import copy
import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QDialog, QDoubleSpinBox, QFrame, QLineEdit, QListWidget, QListWidgetItem, QWidget

from .. import catalog, system
from ..engine import edits
from . import art, theme
from .parts import Grip, Quiet, SortList, SortRow, ask, button, card, column, empty, label, line, number, scroll, tell

DATA = edits.load_actions()
WORDS = ("_tap_text", "_open", "_home_icon", "_tab", "_claim_golds")        # calls whose words can be changed
WAITS = ("tap", "_tap_line", "_open", "_key_back", "_tap_text", "time.sleep")
SPOTS = ("tap", "_press", "_tap_line", "_tap_text", "_open", "_skip_asap", "_spot_icon", "_home_icon", "_tab")
HOW = {"tap": "Taps a fixed spot", "found": "Looks for it on the screen, then taps it", "text": "Looks for the words, then taps them", "back": "Presses the Back key", "close": "Only when a reward window is seen",
       "open": "Taps a fixed spot, then checks that the page opened", "routine": "Plays a saved tap routine", "heroes": "Taps the 5 heroes one after the other while the fight runs", "skip": "Waits for the Skip button, then taps it",
       "icon": "Reads the names of the icons on the village", "tab": "Reads the names of the tabs", "spoticon": "Checks the name at this place, then taps it", "free": "Reads every button and taps only the free ones",
       "claim": "Taps every gold button with this word", "chests": "Finds the treasures by their picture and red mark", "offer": "Only when the offer is seen", "swipe": "Swipes across the screen", "wait": "Waits"}
PLACES = {"before": "Before it", "replace": "Instead of it", "after": "After it"}


def feature_of(id_):
    """The feature to show for an action: the first one that uses it."""
    return next(iter(DATA["actions"].get(id_, {}).get("features", [])), None)


def about(a):
    """One line: how it is done, where, how long it waits."""
    t = [HOW[a["kind"]]]
    if a.get("words"):
        t.append("words: " + ", ".join(a["words"]))
    if a.get("spot"):
        t.append(f"at {a['spot'][0]}, {a['spot'][1]}" + (f" to {a['to'][0]}, {a['to'][1]}" if a.get("to") else ""))
    if a.get("wait"):
        t.append(f"{'' if a['kind'] == 'wait' else 'then up to '}{a['wait']:g} s")
    return ", ".join(t)


def changes(c):
    """What the player changed, in a few words."""
    out = ["turned off"] if c.get("off") else ["your own steps instead"] if c.get("replace") else []
    out += ["another place"] if c.get("spot") or c.get("to") or c.get("points") else []
    out += ["other words"] if c.get("word") else []
    out += ["another wait"] if "wait" in c or "ms" in c else []
    n = len(c.get("before", [])) + len(c.get("after", []))
    return ", ".join(out + ([f"{n} own step{'s' * (n > 1)} added"] if n else []))


def seconds_box(value):
    w = QDoubleSpinBox()
    w.setRange(0, 600)
    w.setDecimals(1)
    w.setSingleStep(0.5)
    w.setSuffix(" s")
    w.setValue(value)
    w.setFixedWidth(110)
    return Quiet.calm(w)


class Clicks(QWidget):
    """The page: features on the left, their actions on the right."""

    def __init__(self, win):
        super().__init__()
        self.win, self.at = win, "ranked2"
        self.setObjectName("page")
        self.find = QLineEdit()
        self.find.setPlaceholderText("Find a click")
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(lambda _: self.fill())
        self.menu = QListWidget()
        self.menu.setFixedWidth(250)
        self.menu.currentItemChanged.connect(lambda now, _: now and now.data(Qt.UserRole) and self.show_feature(now.data(Qt.UserRole)))
        self.find.setFixedWidth(250)
        self.right, side = column(gap=0), QWidget()
        side.setFixedWidth(250)
        column(self.find, self.menu, gap=8, edge=(0, 0, 0, 16), parent=side)
        column(column(label("Clicks", "h1"), label("Everything the bot taps, swipes and waits for. If something is tapped in the wrong place, open it here and show the bot the right one.", "muted"), gap=4, edge=(24, 20, 24, 8)),
               line(side, self.right, gap=8, edge=(24, 8, 0, 0)), gap=0, parent=self)

    def changes(self):
        return self.win.account()["edits"]

    def refresh(self):
        self.fill()

    def fill(self):
        want = self.find.text().strip().lower()
        mine, self.hits = self.changes(), {}
        self.menu.blockSignals(True)
        self.menu.clear()
        group = ""
        for k, f in DATA["features"].items():
            ids = [i for _, ids in f["parts"] for i in ids]
            hit = [i for i in ids if want in DATA["actions"][i]["label"].lower() or want in i or any(want in w.lower() for w in DATA["actions"][i].get("words", []))]
            if want and not hit and want not in f["title"].lower():
                continue
            self.hits[k] = set(hit) if want and hit else None
            if f["group"] != group:
                group = f["group"]
                head = QListWidgetItem(group.upper())
                head.setFlags(Qt.NoItemFlags)
                head.setForeground(QColor(theme.now["muted"]))
                self.menu.addItem(head)
            n = sum(i in mine for i in ids) + sum(f"@{k}.{e}" in mine for e in ("start", "end")) + sum("#" + fn in mine for fn, _ in f["parts"])
            item = QListWidgetItem(f["title"] + (f"  ({n})" if n else ""))
            item.setData(Qt.UserRole, k)
            item.setSizeHint(QSize(0, 32))
            self.menu.addItem(item)
            if k == self.at:
                self.menu.setCurrentItem(item)
        self.menu.blockSignals(False)
        shown = [self.menu.item(i).data(Qt.UserRole) for i in range(self.menu.count()) if self.menu.item(i).data(Qt.UserRole)]
        if shown:
            self.show_feature(self.at if self.at in shown else shown[0])
        else:
            empty(self.right)
            self.right.addWidget(scroll(label("No click has these words.", "muted")))

    def open(self, id_):
        """From a line in the log: show the action and open it."""
        k = feature_of(id_)
        if k:
            if self.find.text():
                self.find.clear()
            self.at = k
            self.fill()
            self.edit(id_)

    def show_feature(self, k):
        old = self.right.itemAt(0).widget().verticalScrollBar().value() if self.right.count() and self.at == k else 0
        self.at, f, mine = k, DATA["features"][k], self.changes()
        head = [label(f["title"], "h2")]
        touched = self.touched(k)
        top = line(*head, None, button("Reset to original", lambda: self.reset(k), "link") if touched else None)
        info = [label("These clicks are also used by other features. A change counts everywhere.", "small")] if k == "home" else []
        aside = self.win.account()["aside"]
        cards = [card(line(label(f"{len(aside)} of your changes belong to steps that changed in an update. They were kept aside.", "warning"), button("Review", self.review)))] if aside else []
        ends = k not in ("home",)
        loop = f["group"] == "Battles and loops"
        rows = [top, *info]
        if ends and self.hits.get(k) is None:
            rows.append(self.row(f"@{k}.start", "Your own steps at the start", "Runs before the first click of this feature.", mine))
        cards.append(card(*rows))
        for fn, ids in f["parts"]:
            ids = [i for i in ids if self.hits.get(k) is None or i in self.hits[k]]
            if not ids:
                continue
            others = [DATA["features"][x]["title"] for x in DATA["actions"][ids[0]]["features"] if x != k]
            head = [label(DATA["functions"].get(fn) or f["title"], "strong")]
            if others and k != "home":
                head.append(label("Also used in: " + ", ".join(others[:4]) + (f" and {len(others) - 4} more" if len(others) > 4 else ""), "small"))
            if fn in DATA["orders"] and self.hits.get(k) is None:
                order = mine.get("#" + fn, {}).get("order") or DATA["orders"][fn]
                box = SortList([self.row(i, DATA["actions"][i]["label"], about(DATA["actions"][i]), mine, grip=True) for i in order])
                box.moved.connect(lambda fn=fn, box=box: self.sorted(fn, [r.key for r in box.rows()]))
                cards.append(card(*head, label("Drag the dots to change the order.", "small"), box, gap=4))
            else:
                cards.append(card(*head, *[self.row(i, DATA["actions"][i]["label"], about(DATA["actions"][i]), mine) for i in ids], gap=4))
        if ends and not loop and self.hits.get(k) is None:
            cards.append(card(self.row(f"@{k}.end", "Your own steps at the end", "Runs after the last click, before the bot goes back to the village.", mine)))
        empty(self.right)
        page = scroll(*cards, edge=(8, 0, 24, 24))
        self.right.addWidget(page)
        if old:
            page.widget().adjustSize()
            page.verticalScrollBar().setValue(old)

    def row(self, id_, title, text, mine, grip=False):
        c = mine.get(id_)
        r = Row(id_, lambda: self.edit(id_))
        side = [label(changes(c), "badge", wrap=False)] if c else []
        line(*([Grip(r)] if grip else []), column(label(title), label(text, "small"), gap=2), *side, button("Change" if not id_.startswith("@") else "Add or change", lambda: self.edit(id_), "link"), gap=8, edge=(4, 6, 4, 6), parent=r)
        return r

    def touched(self, k):
        """The changes of this feature. Shared clicks count too."""
        f = DATA["features"][k]
        keys = {i for _, ids in f["parts"] for i in ids} | {f"@{k}.start", f"@{k}.end"} | {"#" + fn for fn, _ in f["parts"]}
        return [i for i in self.changes() if i in keys]

    # ---- changing
    def put(self, id_, change):
        change = edits.clean_change(change)
        if change:
            self.changes()[id_] = change
        else:
            self.changes().pop(id_, None)
        self.win.save()
        self.fill()

    def sorted(self, fn, ids):
        self.put("#" + fn, {} if ids == DATA["orders"][fn] else {"order": ids})

    def edit(self, id_):
        d = Change(self.win, id_, self.changes().get(id_, {}))
        if d.exec() == QDialog.Accepted:
            self.put(id_, d.c)

    def reset(self, k):
        keys = self.touched(k)
        shared = [i for i in keys if len(DATA["actions"].get(i, {}).get("features", [])) > 1]
        if ask(self, f"Reset {DATA['features'][k]['title']}?", f"{len(keys)} change{'s' * (len(keys) > 1)} and the steps you added here are deleted." + (" Some of them are also used by other features." if shared else ""), "Reset", danger=True):
            for i in keys:
                del self.changes()[i]
            self.win.save()
            self.fill()

    def review(self):
        d, a = QDialog(self), self.win.account()
        d.setWindowTitle("Changes that were kept aside")
        d.resize(620, 480)
        rows = []
        for key, c in a["aside"].items():
            steps = [edits.tell(s) for k in edits.LISTS for s in c.get(k, [])]
            rows.append(column(label(key, "strong"), label(changes(c) or "another order", "small"), *[label(t, "small") for t in steps], gap=2))
        column(label("This step changed in the update", "h2"), label("The bot does these parts in another way now, so your changes are not used. Look whether the new version is right. If not, change it again on this page.", "muted"),
               scroll(card(*rows, gap=12), edge=0), line(button("Delete them", lambda: (a["aside"].clear(), self.win.save(), d.accept())), None, button("Keep them", d.reject, "primary")), gap=12, edge=20, parent=d)
        d.exec()
        self.fill()


class Row(SortRow):
    """The whole row opens the action."""

    def __init__(self, key, do):
        super().__init__(key)
        self.do = do

    def mouseReleaseEvent(self, e):
        self.do()


class Shot(QWidget):
    """A picture of the game to click on. Coordinates are 1920 x 1080."""
    clicked = Signal(int, int)
    dragged = Signal(int, int, int, int)

    def __init__(self):
        super().__init__()
        self.pic, self.marks, self.bad, self.drag, self.down, self.now, self.live = QPixmap(), [], [], False, None, None, False
        self.setFixedSize(640, 360)
        self.setAccessibleName("Picture of the game. Click the place the bot should tap.")

    def load(self, picture):
        self.pic = QPixmap(picture)
        self.live = not self.pic.isNull()
        self.setCursor(Qt.CrossCursor if self.live else Qt.ArrowCursor)
        self.update()

    def spot(self, e):
        k = 1920 / self.width()
        return min(max(round(e.position().x() * k), 0), 1919), min(max(round(e.position().y() * k), 0), 1079)

    def mousePressEvent(self, e):
        if self.live:
            self.down = self.now = self.spot(e)

    def mouseMoveEvent(self, e):
        if self.down and self.drag:
            self.now = self.spot(e)
            self.update()

    def mouseReleaseEvent(self, e):
        if not self.down:
            return
        a, b, self.down = self.down, self.spot(e), None
        if self.drag:
            self.dragged.emit(*a, *b)
        else:
            self.clicked.emit(*b)
        self.update()

    def paintEvent(self, _):
        q = QPainter(self)
        q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        q.fillRect(self.rect(), QColor(theme.now["hover"]))
        if self.pic.isNull():
            q.setPen(QColor(theme.now["muted"]))
            q.drawText(self.rect().adjusted(40, 0, -40, 0), Qt.AlignCenter | Qt.TextWordWrap, "Open the right screen in the game, then press Pick on screen.\nA picture of the game appears here, and you click the right place.")
        else:
            q.drawPixmap(self.rect(), self.pic)
        k = self.width() / 1920
        q.setPen(QPen(QColor(theme.now["accent_text"]), 1.5, Qt.DashLine))
        for b in self.bad:
            q.drawRect(QRectF((b["x"] - 60) * k, (b["y"] - 45) * k, (b["w"] + 120) * k, (b["h"] + 90) * k))
        for m in self.marks + ([(self.down, self.now, "")] if self.down and self.drag else []):
            a, b, text = m
            p = QPointF(a[0] * k, a[1] * k)
            if b:
                q.setPen(QPen(QColor(art.RED), 3))
                q.drawLine(p, QPointF(b[0] * k, b[1] * k))
            q.setPen(QPen(QColor("white"), 2))
            q.setBrush(QColor(art.RED))
            q.drawEllipse(p, 10, 10)
            q.drawText(QRectF(p.x() - 10, p.y() - 10, 20, 20), Qt.AlignCenter, text)
            q.setBrush(Qt.NoBrush)


class Change(QDialog):
    """One action: turn it off, move it, other words, another wait, own steps before, after or instead."""

    def __init__(self, win, id_, change):
        super().__init__(win)
        self.win, self.id, self.c, self.bad = win, id_, copy.deepcopy(change), []
        self.whole = id_.startswith("@")
        self.a = a = DATA["actions"].get(id_, {})
        k = id_[1:].split(".")[0] if self.whole else feature_of(id_)
        self.setWindowTitle(DATA["features"][k]["title"] if k else "Change a click")
        self.place = "after" if self.whole or not self.c.get("replace") else "replace"
        self.aim = "spot"
        call = a.get("call", "")
        self.can_move = call in SPOTS or a.get("kind") == "swipe"
        title = a.get("label") or ("Your own steps at the start" if id_.endswith(".start") else "Your own steps at the end")
        self.shot = Shot()
        self.shot.clicked.connect(self.picked)
        self.shot.dragged.connect(self.swiped)
        self.hint, self.wrong = label("", "small"), label("", "bad")
        self.pick = button("Pick on screen", self.look, "primary" if self.can_move else "")
        self.test = button("Test it in the game", self.try_it)

        form = []
        if not self.whole:
            self.on = QCheckBox("Do this step")
            self.on.setChecked(not self.c.get("off"))
            self.on.toggled.connect(lambda on: self.set("off", None if on else True))
            form.append(self.on)
            if a["kind"] in ("open", "icon", "spoticon"):
                form.append(label("The rest of this part needs the page that opens here. If you turn it off, that part is skipped.", "small"))
        if self.can_move:
            self.where, self.back_to = label("", wrap=False), button("Original place", lambda: self.set("spot", None, "to", "ms"), "link")
            form.append(line(label("Place", "strong", wrap=False), self.where, self.back_to, None))
        if a.get("kind") == "heroes":
            self.where = label("", wrap=False)
            form += [line(label("Places", "strong", wrap=False), self.where, None), line(button("Record the taps", self.record_points), button("Original places", lambda: self.set("points", None), "link"), None)]
        if call in WORDS:
            self.word = QLineEdit(self.c.get("word", ""))
            self.word.setPlaceholderText(", ".join(a.get("words", [])) or "The words on the button")
            self.word.setMaxLength(60)
            self.word.textChanged.connect(lambda t: self.set("word", t.strip() or None))
            form.append(line(label("Words it looks for", "strong", wrap=False), self.word))
        if call in WAITS:
            self.wait = seconds_box(self.c.get("wait", a.get("wait") or 0))
            self.wait.valueChanged.connect(lambda v: self.set("wait", None if abs(v - (a.get("wait") or 0)) < 0.05 else v))
            form.append(line(label("Wait" if a["kind"] == "wait" else "Wait after it, at most", "strong", wrap=False), self.wait, None))

        self.tabs, tabs = {}, []
        group = QButtonGroup(self)
        for p, t in PLACES.items():
            b = button(t, lambda p=p: self.show_place(p), "tab")
            b.setCheckable(True)
            group.addButton(b)
            self.tabs[p] = b
            tabs.append(b)
        self.steps = QListWidget()
        self.steps.setMinimumHeight(120)
        self.steps.currentRowChanged.connect(lambda _: self.show_step())
        self.step_wait = seconds_box(1)
        self.step_wait.valueChanged.connect(self.set_step_wait)
        self.up, self.down, self.gone = button("Up", lambda: self.shift(-1)), button("Down", lambda: self.shift(1)), button("Remove", self.remove)
        add = line(button("Record", self.record, "", "Do the steps yourself in the game, the app writes them down"), button("Tap", lambda: self.add("tap")), button("Swipe", lambda: self.add("swipe")), button("Words", lambda: self.add("text")),
                   button("Wait", lambda: self.add("wait")), button("Back key", lambda: self.add("back")), None, gap=4)
        own = card(label("Your own steps", "strong"), *([] if self.whole else [line(*tabs, None, gap=0)]), self.steps, line(label("Then wait", "small", wrap=False), self.step_wait, None, self.up, self.down, self.gone, gap=4),
                   label("Add:", "small"), add, gap=8, edge=12)
        others = [DATA["features"][x]["title"] for x in a.get("features", [])]
        shared = [label("Used in: " + ", ".join(others), "small")] if len(others) > 1 else []
        left = column(self.shot, self.hint, line(self.pick, self.test, None), None)
        body = QWidget()
        column(label(title, "h2"), *([label(about(a), "muted")] if a else []), *shared, line(left, column(*form, own, None, gap=10), gap=20), gap=8, parent=body)
        column(body, self.wrong, line(button("Reset to original", self.reset, "link"), None, button("Go back", self.reject), button("Save", self.keep, "primary")), gap=10, edge=20, parent=self)
        self.show_place(self.place)

    # ---- the change itself
    def set(self, key, value, *more):
        for k in (key, *more):
            self.c.pop(k, None)
        if value is not None:
            self.c[key] = value
        self.draw()

    def list(self):
        return self.c.get(self.place, [])

    def show_place(self, p):
        self.place = p
        self.tabs[p].setChecked(True)
        self.draw(0)

    def draw(self, at=None):
        at = self.steps.currentRow() if at is None else at
        for p, t in PLACES.items():
            self.tabs[p].setText(t + (f" ({len(self.c[p])})" if self.c.get(p) else ""))
        self.steps.blockSignals(True)
        self.steps.clear()
        self.steps.addItems([f"{i}.  {edits.tell(s)}" for i, s in enumerate(self.list(), 1)])
        self.steps.setCurrentRow(min(max(at, 0), self.steps.count() - 1))
        self.steps.blockSignals(False)
        if self.can_move:
            spot, to = self.c.get("spot") or self.a.get("spot"), self.c.get("to") or self.a.get("to")
            self.where.setText((f"{spot[0]}, {spot[1]}" + (f" to {to[0]}, {to[1]}" if to else "") if spot else "wherever the bot finds it") + ("  (yours)" if self.c.get("spot") else ""))
            self.back_to.setVisible(bool(self.c.get("spot")))
        if self.a.get("kind") == "heroes":
            n = len(self.c.get("points") or self.a.get("points", []))
            self.where.setText(f"{n} places" + ("  (yours)" if self.c.get("points") else ""))
        self.show_step()

    def show_step(self):
        i, l = self.steps.currentRow(), self.list()
        ok = 0 <= i < len(l)
        for w in (self.up, self.down, self.gone, self.step_wait):
            w.setEnabled(ok)
        if ok:
            self.step_wait.blockSignals(True)
            self.step_wait.setValue(l[i]["wait"])
            self.step_wait.blockSignals(False)
        marks = []
        if self.can_move and not self.c.get("replace"):
            spot, to = self.c.get("spot") or self.a.get("spot"), self.c.get("to") or self.a.get("to")
            marks += [(spot, to, "")] if spot else []
        if self.a.get("kind") == "heroes":
            marks += [(p, None, str(n)) for n, p in enumerate(self.c.get("points") or self.a.get("points", []), 1)]
        marks += [((s["x"], s["y"]), (s["x1"], s["y1"]) if s["do"] == "swipe" else None, str(n)) for n, s in enumerate(l, 1) if s["do"] in ("tap", "swipe")]
        self.shot.marks = marks
        self.say()
        self.shot.update()

    def say(self):
        """What a click on the picture does now."""
        live, swipe = self.shot.live, self.aim == "swipe" or self.aim == "spot" and self.a.get("kind") == "swipe"
        self.shot.drag = swipe
        if self.aim == "spot" and not self.can_move:
            t = "Red boxes are places the bot never taps." if live else ""
        elif not live:
            t = "Take a picture of the game first." if self.aim != "spot" else ""
        else:
            t = "Press the mouse where the swipe starts and let go where it ends." if swipe else "Click the place the bot should tap."
        self.hint.setText(t)

    # ---- own steps
    def add(self, kind):
        self.wrong.setText("")
        if kind in ("tap", "swipe"):
            self.aim = kind
            self.say()
            if not self.shot.live:
                self.look()
            return
        if kind == "text":
            from PySide6.QtWidgets import QInputDialog
            word, ok = QInputDialog.getText(self, "Tap words", "The words on the button, as they are written in the game:")
            if not ok or not word.strip():
                return
            bad = edits.word_problem(word.strip())
            if bad:
                self.wrong.setText(bad)
                return
            self.insert({"do": "text", "word": word.strip()[:60], "wait": 1.5})
        else:
            self.insert({"do": kind, "wait": 2.0 if kind == "wait" else 1.5})

    def insert(self, *steps):
        l = self.c.setdefault(self.place, [])
        at = self.steps.currentRow() + 1 if l else 0
        l[at:at] = steps
        del l[edits.MOST:]
        self.draw(at + len(steps) - 1)

    def remove(self):
        i = self.steps.currentRow()
        del self.list()[i]
        if not self.list():
            self.c.pop(self.place, None)
        self.draw(i)

    def shift(self, by):
        i, l = self.steps.currentRow(), self.list()
        if 0 <= i + by < len(l):
            l[i], l[i + by] = l[i + by], l[i]
            self.draw(i + by)

    def set_step_wait(self, v):
        i = self.steps.currentRow()
        if 0 <= i < len(self.list()):
            self.list()[i]["wait"] = round(v, 2)
            self.steps.item(i).setText(f"{i + 1}.  {edits.tell(self.list()[i])}")

    # ---- the game
    def free(self):
        if self.win.engine.busy():
            self.wrong.setText("The bot is busy. Try again when it is finished.")
            return False
        self.wrong.setText("")
        return True

    def look(self):
        if self.free():
            self.pick.setEnabled(False)
            self.hint.setText("Taking a picture of the game")
            self.win.small({"mode": "look", "id": self.id}, self.feed)

    def try_it(self):
        i = self.steps.currentRow()
        chosen = [self.list()[i]] if 0 <= i < len(self.list()) else []
        spot = self.c.get("spot") or self.a.get("spot")
        if not chosen and self.a.get("kind") == "swipe" and spot and (self.c.get("to") or self.a.get("to")):
            to = self.c.get("to") or self.a["to"]
            chosen = [{"do": "swipe", "x": spot[0], "y": spot[1], "x1": to[0], "y1": to[1], "ms": self.c.get("ms") or self.a.get("ms") or 400, "wait": 1}]
        elif not chosen and spot and self.can_move:
            chosen = [{"do": "tap", "x": spot[0], "y": spot[1], "wait": 1}]
        elif not chosen and (self.c.get("word") or self.a.get("words")) and self.a.get("kind") in ("text", "found", "claim"):
            chosen = [{"do": "text", "word": self.c.get("word") or self.a["words"][0], "wait": 1}]
        if not chosen:
            self.wrong.setText("There is nothing to test yet. Pick a place first.")
        elif self.free():
            self.test.setEnabled(False)
            self.hint.setText("Doing it once in the game: " + edits.tell(chosen[0]))
            self.win.small({"mode": "try", "steps": chosen, "id": self.id}, self.feed)

    def feed(self, e):
        k = e["event"]
        if k == "look":
            self.bad = self.shot.bad = e["bad"]
            self.shot.load(os.path.join(system.paths()["pictures"], e["picture"]))
            self.say()
        elif k == "tried":
            self.hint.setText(e["text"])
        elif k == "end":
            self.pick.setEnabled(True)
            self.test.setEnabled(True)
            if e["state"] == "error":
                title, help_ = catalog.error(e["code"], e["text"])
                self.hint.setText("")
                self.wrong.setText(f"{title}. {help_}")

    def fine(self, *points):
        """No price, buy button or forbidden icon there?"""
        for x, y in points:
            for b in self.bad:
                if b["x"] - 60 <= x <= b["x"] + b["w"] + 60 and b["y"] - 45 <= y <= b["y"] + b["h"] + 45:
                    self.wrong.setText(f"Not saved: {b['why']}.")
                    return False
        self.wrong.setText("")
        return True

    def picked(self, x, y):
        if self.aim == "spot" and not self.can_move or not self.fine((x, y)):
            return
        if self.aim == "tap":
            self.aim = "spot"
            self.insert({"do": "tap", "x": x, "y": y, "wait": 1.5})
        else:
            self.set("spot", [x, y])

    def swiped(self, x, y, x1, y1):
        if not self.fine((x, y)):
            return
        if self.aim == "swipe":
            self.aim = "spot"
            self.insert({"do": "swipe", "x": x, "y": y, "x1": x1, "y1": y1, "ms": 400, "wait": 1.5})
        elif self.a.get("kind") == "swipe":
            self.c["to"] = [x1, y1]
            self.set("spot", [x, y])

    def recorded(self):
        if not self.free():
            return []
        got = self.win.record_taps(self)
        if got and got["warnings"]:
            self.wrong.setText("Left out, a price or a buy button was there: " + ", ".join(f"tap {w['step']} (\"{w['text']}\")" for w in got["warnings"][:5]))
        bad = {w["step"] for w in got["warnings"]} if got else set()
        return edits.from_targets([t for i, t in enumerate(got["targets"], 1) if i not in bad]) if got else []

    def record(self):
        steps = self.recorded()
        if steps:
            self.insert(*steps)

    def record_points(self):
        points = [[s["x"], s["y"]] for s in self.recorded() if s["do"] == "tap"]
        if points:
            self.set("points", points)

    # ---- end
    def reset(self):
        self.c = {}
        for w, v in ((getattr(self, "word", None), ""), (getattr(self, "wait", None), self.a.get("wait") or 0)):
            if w is not None:
                w.setText(v) if isinstance(w, QLineEdit) else w.setValue(v)
        if not self.whole:
            self.on.setChecked(True)
        self.draw()

    def keep(self):
        bad = edits.word_problem(self.c["word"]) if self.c.get("word") else ""
        if bad and self.c["word"].lower() not in [w.lower() for w in self.a.get("words", [])]:
            self.wrong.setText(bad)
            return
        self.accept()

    def reject(self):
        if self.win.listener == self.feed:
            self.win.engine.cancel()
        super().reject()
