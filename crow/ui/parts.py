"""Small building blocks used on every page."""
from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTime, Signal
from PySide6.QtGui import QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTimeEdit, QVBoxLayout, QWidget)

from .. import TAGLINE
from . import art, theme


def label(text="", name="", wrap=True):
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.PlainText)
    if wrap:
        w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return w


def button(text, do=None, name="", tip=""):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tip)
    b.setFocusPolicy(Qt.TabFocus)              # the frame shows for the keyboard, not after every click
    if do:
        b.clicked.connect(lambda *_: do())
    return b


def column(*items, gap=8, edge=0, parent=None):
    l = QVBoxLayout(parent) if parent else QVBoxLayout()
    return _fill(l, items, gap, edge)


def line(*items, gap=8, edge=0, parent=None):
    l = QHBoxLayout(parent) if parent else QHBoxLayout()
    return _fill(l, items, gap, edge)


def _fill(l, items, gap, edge):
    l.setSpacing(gap)
    l.setContentsMargins(*(edge if isinstance(edge, tuple) else (edge,) * 4))
    for i in items:
        if i is None:
            l.addStretch(1)
        elif isinstance(i, QWidget):
            l.addWidget(i)
        else:
            l.addLayout(i)
    return l


def card(*items, gap=8, edge=16):
    f = QFrame()
    f.setObjectName("card")
    column(*items, gap=gap, edge=edge, parent=f)
    return f


def scroll(*items, gap=16, edge=(24, 8, 24, 24)):
    inner = QWidget()
    inner.setObjectName("scroll")
    column(*items, None, gap=gap, edge=edge, parent=inner)
    a = QScrollArea()
    a.setWidgetResizable(True)
    a.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    a.setWidget(inner)
    return a


def empty(layout):
    while layout.count():
        i = layout.takeAt(0)
        w = i.widget()
        if w:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif i.layout():
            empty(i.layout())


def ask(parent, title, text, yes, no="Go back", danger=False):
    m = QMessageBox(parent)
    m.setWindowTitle(title)
    m.setText(title)
    m.setInformativeText(text)
    y, n = m.addButton(yes, QMessageBox.AcceptRole), m.addButton(no, QMessageBox.RejectRole)
    y.setObjectName("primary")
    m.setDefaultButton(n if danger else y)
    m.setEscapeButton(n)
    m.exec()
    return m.clickedButton() is y


def tell(parent, title, text):
    m = QMessageBox(parent)
    m.setWindowTitle(title)
    m.setText(title)
    m.setInformativeText(text)
    m.addButton("OK", QMessageBox.AcceptRole)
    m.exec()


class Quiet(QWidget):
    """The mouse wheel must scroll the page, not change a number that happens to be under it."""

    @staticmethod
    def calm(w):
        w.setFocusPolicy(Qt.StrongFocus)
        w.installEventFilter(_WHEEL)
        return w


class _Wheel(QWidget):
    def eventFilter(self, w, e):
        if e.type() == QEvent.Wheel and not w.hasFocus():
            e.ignore()
            return True
        return False


_WHEEL = None


def start():
    global _WHEEL
    _WHEEL = _Wheel()


class Tagline(QWidget):
    """ "Shinobi Auto<leaf>pilot" and "by Jman" below it. The leaf is art.leaf_svg(); art.LEAF = False takes it out."""

    def __init__(self, size=10, one_line=False):
        super().__init__()
        self.one = one_line
        f = self.font()
        f.setPointSizeF(size)
        self.setFont(f)
        m = QFontMetrics(f)
        self.leaf = round(m.height() * 1.0) if art.LEAF else 0
        self.pic = art.pixmap(art.leaf_svg(), self.leaf * 1.1, self.leaf, 3) if art.LEAF else QPixmap()
        self.a, self.b, self.by = TAGLINE
        self.wide = m.horizontalAdvance(self.a) + m.horizontalAdvance(self.b) + round(self.leaf * 1.1)
        self.setAccessibleName(f"{self.a}{self.b} {self.by}")
        self.setFixedSize(QSize(self.wide + (m.horizontalAdvance(" " + self.by) if one_line else 0) + 4, m.height() * (1 if one_line else 2) + 2))

    def paintEvent(self, _):
        q, m = QPainter(self), self.fontMetrics()
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        q.setPen(theme.now["muted"])
        x, y = 0, m.ascent()
        q.drawText(x, y, self.a)
        x += m.horizontalAdvance(self.a)
        if self.leaf:
            q.drawPixmap(QRectF(x, 0, self.leaf * 1.1, self.leaf), self.pic, QRectF(self.pic.rect()))
            x += round(self.leaf * 1.1)
        q.drawText(x, y, self.b)
        x += m.horizontalAdvance(self.b)
        q.drawText(*((x, y, " " + self.by) if self.one else (0, y + m.height(), self.by)))


class Grip(QLabel):
    def __init__(self, row):
        super().__init__()
        self.row = row
        self.setPixmap(art.symbol("grip", theme.now["muted"], 18))
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag to change the order. With the keyboard: Alt + Up or Down.")

    def mousePressEvent(self, e):
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        self.row.box.drag(self.row, self.row.mapTo(self.row.box, self.mapTo(self.row, e.position().toPoint())).y())

    def mouseReleaseEvent(self, e):
        self.setCursor(Qt.OpenHandCursor)
        self.row.box.moved.emit()


class SortRow(QFrame):
    def __init__(self, key):
        super().__init__()
        self.key, self.box = key, None
        self.setObjectName("row")

    def keyPressEvent(self, e):
        if e.modifiers() & Qt.AltModifier and e.key() in (Qt.Key_Up, Qt.Key_Down):
            self.box.shift(self, -1 if e.key() == Qt.Key_Up else 1)
        else:
            super().keyPressEvent(e)


class SortList(QWidget):
    """Rows that can be dragged by their grip."""
    moved = Signal()

    def __init__(self, rows=()):
        super().__init__()
        self.l = column(gap=0, parent=self)
        for r in rows:
            self.add(r)

    def add(self, row):
        row.box = self
        self.l.addWidget(row)

    def rows(self):
        return [self.l.itemAt(i).widget() for i in range(self.l.count())]

    def drag(self, row, y):
        others = [r for r in self.rows() if r is not row]
        to = sum(y > r.y() + r.height() / 2 for r in others)
        if to != self.l.indexOf(row):
            self.l.removeWidget(row)
            self.l.insertWidget(to, row)
            self.l.activate()

    def shift(self, row, by):
        to = self.l.indexOf(row) + by
        if 0 <= to < self.l.count():
            focus = row.focusWidget()
            self.l.removeWidget(row)
            self.l.insertWidget(to, row)
            if focus:
                focus.setFocus()
            self.moved.emit()


class OrderEdit(SortList):
    """Ticks plus an order. value() = the ticked ones, best first."""
    changed = Signal()

    def __init__(self, options, value, least=0):
        super().__init__()
        self.least, self.checks = least, {}
        for k in list(value) + [k for k in options if k not in value]:
            r = SortRow(k)
            c = QCheckBox(options[k])
            c.setChecked(k in value)
            c.toggled.connect(lambda on, c=c: self._ticked(c, on))
            self.checks[k] = c
            line(Grip(r), c, None, gap=8, edge=(0, 5, 0, 5), parent=r)
            self.add(r)
        self.moved.connect(self.changed)

    def _ticked(self, c, on):
        if not on and len(self.value()) < self.least:
            c.setChecked(True)
            return
        self.changed.emit()

    def value(self):
        return [r.key for r in self.rows() if self.checks[r.key].isChecked()]


def number(low, high, value, unit="", wide=140):
    w = QSpinBox()
    w.setRange(low, high)
    w.setGroupSeparatorShown(True)
    w.setSuffix(f" {unit}" if unit else "")
    w.setValue(value)
    w.setFixedWidth(wide)
    return Quiet.calm(w)


def combo(options, value, wide=0):
    w = QComboBox()
    for k, t in options.items():
        w.addItem(t, k)
    w.setCurrentIndex(max(w.findData(value), 0))
    if wide:
        w.setMinimumWidth(wide)
    return Quiet.calm(w)


def zone_box(value, empty_text):
    from zoneinfo import available_timezones
    names = sorted(z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/", "posix", "right")))
    fixed = {f"Etc/GMT{-h:+d}" if h else "Etc/GMT": f"UTC{h:+d}" if h else "UTC" for h in range(-12, 15)}      # Etc/GMT-5 is UTC+5
    w = combo(({"": empty_text} if empty_text else {}) | fixed | {z: z.replace("_", " ") for z in names}, value, 260)
    w.setEditable(True)
    w.setInsertPolicy(QComboBox.NoInsert)
    w.completer().setCompletionMode(QCompleter.PopupCompletion)
    w.completer().setFilterMode(Qt.MatchContains)
    w.lineEdit().editingFinished.connect(lambda: w.setEditText(w.itemText(w.currentIndex())))     # half a name goes back to the last choice
    return w


class TimeBox(QWidget):
    changed = Signal()

    def __init__(self, value, can_be_empty=False):
        super().__init__()
        self.t = Quiet.calm(QTimeEdit(QTime.fromString(value or "06:00", "HH:mm")))
        self.t.setDisplayFormat("HH:mm")
        self.t.setFixedWidth(96)
        self.on = QCheckBox() if can_be_empty else None
        line(*([self.on] if self.on else []), self.t, parent=self)
        if self.on:
            self.on.setAccessibleName("Use a time")
            self.on.setChecked(bool(value))
            self.t.setEnabled(bool(value))
            self.on.toggled.connect(self.t.setEnabled)
            self.on.toggled.connect(lambda _: self.changed.emit())
        self.t.timeChanged.connect(lambda _: self.changed.emit())

    def value(self):
        return "" if self.on and not self.on.isChecked() else self.t.time().toString("HH:mm")