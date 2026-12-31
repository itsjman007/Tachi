"""The app icon (from assets, made by tools/make_icon.py), the leaf of the tagline, and small symbols."""
import math
import os

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
RED = "#C62828"
LEAF = True             # the leaf between "Auto" and "pilot"; False takes it out everywhere in the app
LEAF_COLOR = "#3E8E41"

def leaf_svg(color=LEAF_COLOR):
    """Seven pointed leaflets with a stem."""
    out = []
    for turn, size in ((0, 100), (36, 86), (-36, 86), (72, 62), (-72, 62), (110, 36), (-110, 36)):
        n, right, left = 6, [], []
        for i in range(1, n + 1):
            t = i / n
            w = size * 0.095 * math.sin(math.pi * min(t * 0.92 + 0.04, 1)) ** 0.8
            y = -size * t
            right += [(w * 1.25, y + size * 0.03), (w * 0.8, y)]
            left += [(-w * 1.25, y + size * 0.03), (-w * 0.8, y)]
        points = [(0, 0)] + right[:-1] + [(0, -size)] + left[:-1][::-1]
        out.append(f'<polygon transform="translate(100 118) rotate({turn})" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in points)}"/>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="22 14 156 162"><g fill="{color}">{"".join(out)}<path d="M98 116 L102 116 L105 172 L100 173 Z"/></g></svg>'


SYMBOLS = {
    "home": '<path d="M4 11 L12 4 L20 11 V20 H14 V14 H10 V20 H4 Z"/>',
    "run": '<path d="M7 4 L20 12 L7 20 Z"/>',
    "clicks": '<path d="M9 9 L20 13.5 L15 15 L13.5 20 Z"/><path d="M9 3.5 V5 M3.5 9 H5 M5.2 5.2 L6.2 6.2 M12.8 5.2 L11.8 6.2 M5.2 12.8 L6.2 11.8"/>',
    "settings": '<path d="M4 7 H20 M4 12 H20 M4 17 H20"/><circle cx="9" cy="7" r="2.4" class="f"/><circle cx="16" cy="12" r="2.4" class="f"/><circle cx="8" cy="17" r="2.4" class="f"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.3 9.4 a2.8 2.8 0 1 1 3.9 2.6 c-.9 .4 -1.2 1 -1.2 1.9 M12 16.8 v.2"/>',
    "waiting": '<circle cx="12" cy="12" r="7.5"/>',
    "running": '<circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="3.2" class="f"/>',
    "done": '<path d="M5 12.5 L10 17.5 L19 7"/>',
    "missed": '<path d="M12 4 L21 20 H3 Z M12 10 V14.5 M12 17 v.2"/>',
    "failed": '<path d="M6 6 L18 18 M18 6 L6 18"/>',
    "passed": '<path d="M5 6 L12 12 L5 18 M13 6 L20 12 L13 18"/>',
    "grip": '<path d="M9 6 v.1 M15 6 v.1 M9 12 v.1 M15 12 v.1 M9 18 v.1 M15 18 v.1"/>',
    "record": '<circle cx="12" cy="12" r="6" class="f"/>',
}


def symbol_svg(name, color):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' \
           + SYMBOLS[name].replace('class="f"', f'fill="{color}"') + "</svg>"


def pixmap(svg, w, h=None, ratio=2.0):
    h = h or w
    p = QPixmap(round(w * ratio), round(h * ratio))
    p.fill(Qt.transparent)
    q = QPainter(p)
    q.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(q, QRectF(0, 0, w * ratio, h * ratio))
    q.end()
    p.setDevicePixelRatio(ratio)
    return p


def symbol(name, color, size=18):
    return pixmap(symbol_svg(name, color), size)


HOME = os.path.join(ASSETS, "home.jpg")            # the picture behind the Home page; without the file the page is plain
FIGURE = 0.55                                       # where the figure stands in it, from the left


class Backdrop:
    """The picture behind a page: always covers it, the figure on the right, dark enough to read on."""

    def __init__(self):
        self.pic, self.key, self.done = QPixmap(HOME), None, None

    def paint(self, widget, height, dark, strip):
        """strip: only a banner of this height at the top, with the dark side where the text is."""
        w, r = widget.width(), widget.devicePixelRatioF()
        if self.pic.isNull() or not w or not height:
            return
        key = (w, height, r, dark, strip)
        if key != self.key:
            p = QPixmap(round(w * r), round(height * r))
            p.setDevicePixelRatio(r)
            q = QPainter(p)
            q.setRenderHint(QPainter.SmoothPixmapTransform)
            size = max(w * (1.0 if strip else 1.38), height)       # a side of the square picture on the screen
            x = min(max(w * (0.8 if strip else 0.78) - size * FIGURE, w - size), 0)
            y = -size * (0.215 if strip else 0.02)
            if y + size < height:
                y = height - size
            q.drawPixmap(QRectF(x, y, size, size), self.pic, QRectF(self.pic.rect()))
            g = QLinearGradient(0, 0, w, 0)
            for at, a in ((0, 0.92), (0.45, 0.8), (1, 0.3)) if strip else ((0, 0.75), (1, 0.62)):
                g.setColorAt(at, QColor(12, 8, 12, round(255 * a)))
            q.fillRect(QRectF(0, 0, w, height), g)
            q.end()
            self.key, self.done = key, p
        QPainter(widget).drawPixmap(0, 0, self.done)


def app_icon():
    return QIcon(os.path.join(ASSETS, "icon.ico"))


def logo(size):
    p = QPixmap(os.path.join(ASSETS, "icon.png")).scaled(size * 2, size * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p.setDevicePixelRatio(2)
    return p