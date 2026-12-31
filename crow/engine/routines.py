"""Tap routines: the saved ones from the Auto Clicker app, and the ones the player records. Kept in routines.json in the same form as
naruto_config.txt, plus our own keys. Also: turning the touch events of Android into taps. No game or window needed here."""
import json
import os
import re

EXTRA = {"start": "", "from_home": False, "recorded": False, "repeats": 1, "minutes": 0, "speed": 100, "look": "", "check": True, "picture": ""}
NEEDED = ("infinity", "WB", "story")                # the bot itself uses these, so they cannot be renamed or deleted
KNOWN_START = {"infinity": "Inside a Cultivation Tower battle that is already running.", "WB": "Inside Leaf Village Defense, at the world boss.", "story": "The village (home screen)."}
UNKNOWN_START = "Unknown, Jman will add this."


def load(path, starter):
    """[routine]. The first time it is made from the starter file."""
    for p in (path, starter):
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(data, list):
            return [whole(r) for r in data if isinstance(r, dict) and str(r.get("name", "")).strip()]
    return []


def whole(r):
    r = {**r, "name": str(r["name"]).strip(), "targets": [t for t in r.get("targets", []) if isinstance(t, dict) and "xPos" in t and "yPos" in t and "delayValue" in t]}
    for k, v in EXTRA.items():
        r.setdefault(k, v)
    r["start"] = r["start"] or KNOWN_START.get(r["name"], "" if r["recorded"] else UNKNOWN_START)
    return r


def save(path, routines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(routines, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def name_problem(name, routines, old=None):
    name = name.strip()
    if not name:
        return "Give it a name first."
    if len(name) > 40:
        return "The name is too long (40 letters at most)."
    if old in NEEDED and name != old:
        return f"The bot needs the routine \"{old}\", so its name has to stay."
    if any(r["name"].lower() == name.lower() and r["name"] != old for r in routines):
        return "There is already a routine with that name."
    return ""


def target(x, y, wait, x1=-1, y1=-1, hold=0):
    return {"delayUnit": 0, "delayValue": round(wait), "duration": round(hold), "type": 1 if x1 >= 0 else 0, "xPos": int(x), "yPos": int(y), "xPos1": int(x1), "yPos1": int(y1)}


def tell(t):
    """One step in plain words."""
    wait = f"then wait {t['delayValue'] / 1000:g} s"
    if t.get("xPos1", -1) >= 0:
        if abs(t["xPos1"] - t["xPos"]) < 25 and abs(t["yPos1"] - t["yPos"]) < 25:
            return f"Hold {t['duration'] / 1000:g} s at {t['xPos']}, {t['yPos']}, {wait}"
        return f"Swipe from {t['xPos']}, {t['yPos']} to {t['xPos1']}, {t['yPos1']}, {wait}"
    return f"Tap at {t['xPos']}, {t['yPos']}, {wait}"


def seconds(r):
    return sum(t["delayValue"] for t in r["targets"]) / 1000 * 100 / max(r.get("speed", 100), 1)


# ------------------------------------------------------------------ recording
def find_touch(text):
    """From `getevent -p`: (device, largest x, largest y) of the touch screen, or None."""
    best = None
    for part in re.split(r"(?=add device \d+:)", text):
        dev = re.match(r"add device \d+: (\S+)", part)
        x, y = (re.search(rf"\b{c}\s*:\s*value[^\n]*?max (\d+)", part) for c in ("0035", "0036"))
        if dev and x and y and int(x.group(1)) > 0 and int(y.group(1)) > 0:
            hit = (dev.group(1), int(x.group(1)), int(y.group(1)))
            if "INPUT_PROP_DIRECT" in part:
                return hit
            best = best or hit
    return best


def find_rotation(text):
    """0-3 quarter turns, from `dumpsys window displays` or `dumpsys input`."""
    m = re.search(r"mCurrentRotation=ROTATION_(\d+)", text)
    if m:
        return int(m.group(1)) // 90 % 4
    m = re.search(r"\bmRotation=(\d)\b", text) or re.search(r"orientation=(\d)\b", text)
    return int(m.group(1)) % 4 if m else 0


def to_screen(x, y, max_x, max_y, rotation):
    """Touch axes -> the bot's 1920x1080 landscape coordinates."""
    a, b = min(max(x / max_x, 0), 1), min(max(y / max_y, 0), 1)
    if max_x <= max_y or rotation in (0, 2):        # the axes belong to the upright panel: turn them with the picture
        a, b = {0: (a, b), 1: (b, 1 - a), 2: (1 - a, 1 - b), 3: (1 - b, a)}[rotation]
    return round(a * 1919), round(b * 1079)


class Touches:
    """Reads `getevent -t` lines and gives back finished touches: {start, end, x, y, x1, y1} in seconds and screen coordinates."""

    def __init__(self, max_x, max_y, rotation):
        self.max_x, self.max_y, self.rotation = max_x, max_y, rotation
        self.slot, self.slots, self.time = 0, {}, 0.0

    def _s(self):
        return self.slots.setdefault(self.slot, {"x": None, "y": None, "down": False, "start": 0.0, "first": None, "ended": False})

    def feed(self, line):
        m = re.match(r"\s*\[\s*(\d+\.\d+)\]\s+(?:/dev/\S+:\s+)?([0-9a-f]{4})\s+([0-9a-f]{4})\s+([0-9a-f]{8})", line.strip(), re.I)
        if not m:
            return []
        self.time = float(m.group(1))
        kind, code, value = int(m.group(2), 16), int(m.group(3), 16), int(m.group(4), 16)
        if kind == 3:
            if code == 0x2f:
                self.slot = value
            elif code == 0x35:
                self._s()["x"] = value
            elif code == 0x36:
                self._s()["y"] = value
            elif code == 0x39:
                self._down(self._s(), value != 0xffffffff)
        elif kind == 1 and code == 0x14a:           # older kind of touch screen: one BTN_TOUCH for the finger
            s = self._s()
            if value != s["down"] and not (value == 0 and s["ended"]):
                self._down(s, bool(value))
        elif kind == 0 and code == 0:
            return self._report()
        return []

    def _down(self, s, down):
        if down and not s["down"]:
            s.update(down=True, start=self.time, first=None, ended=False)
        elif not down and s["down"]:
            s.update(down=False, ended=True)

    def _report(self):
        out = []
        for s in self.slots.values():
            if s["x"] is None or s["y"] is None:
                continue
            if s["first"] is None and (s["down"] or s["ended"]):
                s["first"] = (s["x"], s["y"])
            if s["ended"]:
                s["ended"] = False
                a, b = to_screen(*s["first"], self.max_x, self.max_y, self.rotation), to_screen(s["x"], s["y"], self.max_x, self.max_y, self.rotation)
                out.append({"start": s["start"], "end": self.time, "x": a[0], "y": a[1], "x1": b[0], "y1": b[1]})
        return out


def to_targets(touches, stopped=None):
    """Finished touches -> routine steps. Each step's wait runs from its start to the start of the next one. The last one waits until
    Stop was pressed, 5 seconds at most."""
    touches, out = sorted(touches, key=lambda t: t["start"]), []
    for i, t in enumerate(touches):
        if i + 1 < len(touches):
            wait = touches[i + 1]["start"] - t["start"]
        else:
            wait = min(max((stopped or 0) - t["start"], 1.0), 5.0)
        hold = t["end"] - t["start"]
        moved = abs(t["x1"] - t["x"]) >= 25 or abs(t["y1"] - t["y"]) >= 25
        special = moved or hold > 0.6
        out.append(target(t["x"], t["y"], max(wait * 1000, 50), *((t["x1"], t["y1"]) if special else (-1, -1)), hold=hold * 1000 if special else 0))
    return out


def risky(point, lines, paid):
    """The text of a money button at this point, or "". paid: says whether a text is about real money."""
    x, y = point
    for l in lines:
        if l["w"] <= 700 and l["x"] - 60 <= x <= l["x"] + l["w"] + 60 and l["y"] - 45 <= y <= l["y"] + l["h"] + 45 and paid(l["text"]):
            return l["text"]
    return ""