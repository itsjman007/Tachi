"""The player's own changes to what the bot taps. Kept per account as {action id: change}; the ids and defaults are in actions.json.

A change can hold:  off (True), spot [x, y], to [x, y] and ms (swipes), wait (seconds), word, points [[x, y]] (hero taps),
before / after / replace (lists of own steps).  "@ranked2.start" and "@ranked2.end" hold {"after": steps} for a whole feature.
"#leave_tower_to_home" holds {"order": [ids]} for the few features that are one straight line.
A step is {"do": "tap" | "swipe" | "wait" | "back" | "text", "wait": seconds, and x, y / x1, y1, ms / word}."""
import json
import os
import random
import re
import threading

from . import routines

MOST = 60                                           # own steps in one place
LISTS = ("before", "after", "replace")
OFF = {"_tap_text": False, "_skip_asap": False, "_try_skip": False, "_home_icon": False, "_tab": False, "close_offer_popup": False, "_press_free": 0, "_claim_golds": 0, "_claim_chests": 0,
       "_claim_plain": 0, "_page_treasures": 0}
SPEND = ("_market_buy", "_trials_buy", "_lovebird_packs", "daily_trials")        # these press Buy on purpose, after asking for the limits
BUY = re.compile(r"\b(buy|purchase|recharge|top ?up|claim more|continue to claim)\b", re.I)
NEVER = ("bag", "chat", "squadassembly", "rankings", "ninjatraining", "arena")   # icons on the village that stay closed
MEMBER = ("member", "members")


def load_actions():
    with open(os.path.join(os.path.dirname(__file__), "actions.json"), encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ checking what was saved
def _number(v, low, high):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high


def _point(v):
    return isinstance(v, (list, tuple)) and len(v) == 2 and _number(v[0], 0, 1920) and _number(v[1], 0, 1080)


def clean_step(s):
    """A valid own step, or None."""
    if not isinstance(s, dict) or s.get("do") not in ("tap", "swipe", "wait", "back", "text"):
        return None
    out = {"do": s["do"], "wait": round(float(s["wait"]), 2) if _number(s.get("wait"), 0, 600) else 1.0}
    if s["do"] in ("tap", "swipe"):
        if not _point([s.get("x"), s.get("y")]):
            return None
        out.update(x=int(s["x"]), y=int(s["y"]))
    if s["do"] == "swipe":
        if not _point([s.get("x1"), s.get("y1")]):
            return None
        out.update(x1=int(s["x1"]), y1=int(s["y1"]), ms=int(s["ms"]) if _number(s.get("ms"), 50, 10000) else 400)
    if s["do"] == "text":
        word = str(s.get("word", "")).strip()[:60]
        if not word or word_problem(word):
            return None
        out["word"] = word
    return out


def clean_change(c, straight=False):
    out = {}
    if not isinstance(c, dict):
        return out
    if c.get("off") is True:
        out["off"] = True
    for k in ("spot", "to"):
        if _point(c.get(k)):
            out[k] = [int(c[k][0]), int(c[k][1])]
    if _number(c.get("wait"), 0, 600):
        out["wait"] = round(float(c["wait"]), 2)
    if _number(c.get("ms"), 50, 10000):
        out["ms"] = int(c["ms"])
    if isinstance(c.get("word"), str) and c["word"].strip():
        out["word"] = c["word"].strip()[:60]
    if isinstance(c.get("points"), list) and c["points"] and all(map(_point, c["points"])):
        out["points"] = [[int(x), int(y)] for x, y in c["points"][:20]]
    for k in LISTS:
        steps = [s for s in map(clean_step, c[k][:MOST]) if s] if isinstance(c.get(k), list) else []
        if steps:
            out[k] = steps
    if isinstance(c.get("order"), list) and all(isinstance(i, str) for i in c["order"]):
        out["order"] = list(c["order"])
    return out


def known(key, data):
    if key.startswith("@"):
        feature, _, end = key[1:].partition(".")
        return feature in data["features"] and end in ("start", "end")
    return key[1:] in data["orders"] if key.startswith("#") else key in data["actions"]


def check(saved, aside=None, data=None):
    """(changes that fit this version, changes whose step does not exist any more). A step that comes back brings its change back."""
    data = data or load_actions()
    good, old = {}, {}
    for source in (aside, saved):
        for key, c in (source if isinstance(source, dict) else {}).items():
            c = clean_change(c)
            if c:
                (good if known(str(key), data) else old)[str(key)] = c
    return good, old


def tell(s):
    """An own step in plain words."""
    wait = f", then wait {s['wait']:g} s" if s["wait"] else ""
    if s["do"] == "tap":
        return f"Tap at {s['x']}, {s['y']}{wait}"
    if s["do"] == "swipe":
        near = abs(s["x1"] - s["x"]) < 25 and abs(s["y1"] - s["y"]) < 25
        return (f"Hold {s['ms'] / 1000:g} s at {s['x']}, {s['y']}" if near else f"Swipe from {s['x']}, {s['y']} to {s['x1']}, {s['y1']}") + wait
    return {"wait": f"Wait {s['wait']:g} s", "back": f"Press Back{wait}"}.get(s["do"]) or f"Find \"{s.get('word')}\" on the screen and tap it{wait}"


def from_targets(targets):
    """Recorded taps -> own steps."""
    out = []
    for t in targets:
        wait = round(t["delayValue"] / 1000, 2)
        if t.get("xPos1", -1) >= 0:
            out.append({"do": "swipe", "x": t["xPos"], "y": t["yPos"], "x1": t["xPos1"], "y1": t["yPos1"], "ms": min(max(int(t.get("duration") or 0), 100), 10000), "wait": wait})
        else:
            out.append({"do": "tap", "x": t["xPos"], "y": t["yPos"], "wait": wait})
    return [s for s in map(clean_step, out) if s]


# ------------------------------------------------------------------ safety
def word_problem(word):
    """Why the bot will not look for this word, or ""."""
    if BUY.search(word) or re.search(r"(rs\.?|\$|€|£|usd|pkr)\s*\d", word, re.I):
        return "This looks like something that buys. The bot never presses that for you."
    flat = re.sub(r"[^a-z]", "", word.lower())
    return "The bot never opens this." if flat in NEVER + MEMBER else ""


def problem(core, point, lines, action=None):
    """What speaks against tapping here, or "". action: the entry in actions.json whose own words are fine."""
    own = [w.lower() for w in (action or {}).get("words", [])]

    def bad(text):
        rest = text.lower()
        for w in own:
            rest = rest.replace(w, " ")
        if core.MONEY_RE.search(text) or core._bare_price(text):
            return True
        if (action or {}).get("function") in SPEND:
            rest = re.sub(r"\bbuy\b", " ", rest)
        return bool(BUY.search(rest)) or bool(rest.strip()) and core._is_paid(rest)
    hit = routines.risky(point, lines, bad)
    if hit:
        return f"\"{hit[:40]}\" is about buying or real money"
    flat = lambda s: re.sub(r"[^a-z]", "", s.lower())
    names = MEMBER + (NEVER if core._at_home(lines) or core._field_screen(lines) else ())
    hit = routines.risky(point, lines, lambda s: flat(s) in names and flat(s) not in [flat(w) for w in own])
    return f"\"{hit[:40]}\" is something the bot never opens" if hit else ""


# ------------------------------------------------------------------ while the bot plays
class Player:
    """Makes every action of the bot, with the player's changes, and writes down why each tap was made."""

    def __init__(self, core, changes, data, clock):
        self.core, self.data, self.clock = core, data, clock
        self.changes, _ = check(changes, data=data)
        self.now, self.last = None, {}

    # ---- the log
    def tapped(self, x, y):
        """Called for every tap of the main thread, just before it."""
        if threading.current_thread() is not threading.main_thread():
            return
        id_, why = self.now or ("", "")
        label = self.data["actions"].get(id_, {}).get("label", "")
        self.core.log(f"Tap {round(x)},{round(y)}" + (f" [{id_}] {label}" if id_ else "") + (f": {why}" if why else ""))

    def seldom(self, id_, text):
        """For things that repeat all the time in a fight: one line a minute."""
        if self.clock.time() - self.last.get(id_, -99) > 60:
            self.last[id_] = self.clock.time()
            self.core.log(f"[{id_}] {text}")

    def why(self, a, args):
        call, words = a["call"], a.get("words") or []
        first = args[0] if args else None
        if call == "_tap_line" and isinstance(first, dict):
            return f"found \"{str(first.get('text', ''))[:40]}\""
        if call == "tap":
            if a["kind"] == "tap":
                return "fixed spot"
            if a.get("fallback") and first is not None and list(first) == a["fallback"]:
                return "fallback spot, its words were not found"
            return f"found \"{words[0]}\"" if words else "found on the screen"
        if call == "_open":
            return f"fixed spot, then looks for \"{args[1]}\"" if len(args) > 1 else "fixed spot"
        if call == "_tap_text":
            return f"found \"{first}\""
        return {"_press": "fixed spot on a screen it knows", "_skip_asap": "the Skip button showed", "_try_skip": "the Skip button showed", "_dismiss": "a reward window showed", "_close_reward": "a reward window showed",
                "_home_icon": "found its name", "_tab": "found its name", "_spot_icon": "its name was read there"}.get(call, "found on the screen")

    # ---- one action
    def act(self, id_, fn, args, kw):
        a = self.data["actions"].get(id_)
        if a is None or threading.current_thread() is not threading.main_thread():
            return fn(*args, **kw)
        before, self.now = self.now, (id_, self.why(a, args))
        try:
            if a["kind"] in ("heroes", "routine"):
                self.seldom(id_, a["label"])
            c = self.changes.get(id_)
            if not c:
                return fn(*args, **kw)
            self.steps(c.get("before"), id_)
            if c.get("off"):
                self.seldom(id_, f"{a['label']}: turned off by you")
                self.clock.sleep(min(a.get("wait") or 0, 3) if a["kind"] != "wait" else 0)      # a loop around it must not run wild
                out = self.off(a, args)
            elif c.get("replace"):
                self.steps(c["replace"], id_)
                out = self.done(a, args)
            else:
                out = self.changed(id_, a, c, fn, list(args), dict(kw))
            self.now = (id_, "")
            self.steps(c.get("after"), id_)
            return self.core._read()[1] if c.get("after") and isinstance(out, list) else out
        finally:
            self.now = before

    def off(self, a, args):
        if a["call"] == "HeroTapper":
            return self.core.HeroTapper([])
        return OFF.get(a["call"])

    def done(self, a, args):
        """What the action would have answered, now that the player's own steps did it."""
        if a["call"] in ("_open", "_spot_icon"):
            lines = self.core._read()[1]
            return lines if a["call"] == "_spot_icon" or self.core._find(lines, args[1]) else None
        if a["call"] == "HeroTapper":
            return self.core.HeroTapper([])
        return None if a["call"] not in OFF else True if OFF[a["call"]] is False else 1       # False == 0, so no dict here

    def changed(self, id_, a, c, fn, args, kw):
        core, call, spot = self.core, a["call"], c.get("spot")
        if "wait" in c:
            at = {"tap": 1, "_tap_line": 2, "_open": 3, "_key_back": 0, "time.sleep": 0, "_tap_text": 3}.get(call)
            if call == "time.sleep" or at is not None and len(args) > at:
                args[at] = c["wait"]
            elif at is not None:
                kw["wait"] = c["wait"]
        wait = kw.get("wait", args[1] if call == "tap" and len(args) > 1 else args[2] if call == "_tap_line" and len(args) > 2 else a.get("wait") or 1.2)
        word = c.get("word")
        if word and word.lower() not in [w.lower() for w in a.get("words", [])]:
            flat = re.sub(r"[^a-z]", "", word.lower())
            closed = call in ("_home_icon", "_tab") and any(flat in n for n in NEVER + MEMBER)        # half a name would open it too
            if closed or word_problem(word):
                return self.refuse(a, args, f"\"{word}\" is something the bot never presses")
            if call == "_tap_text" and not spot:
                self.now = (id_, f"looked for \"{word}\", your word")
                return self.press_word(word, wait, a, args[1] if len(args) > 1 else kw.get("box"))
        if word:
            if call == "_tap_text":
                args[0] = c["word"]
            elif call == "_open":
                args[1] = c["word"]
            elif call in ("_home_icon", "_tab"):
                args = [c["word"]]
            elif call == "_claim_golds":
                args, kw = args[:1] + [c["word"]] + args[2:], {k: v for k, v in kw.items() if k != "word"}
            self.now = (id_, f"looked for \"{c['word']}\", your word")
        if call == "HeroTapper" and c.get("points"):
            args[0] = [tuple(p) for p in c["points"] if self.safe(p, a)]
        if call == "adb":
            if spot and not self.safe(spot, a):
                return None
            if spot or c.get("to") or c.get("ms"):
                return self.swipe(spot or a.get("spot"), c.get("to") or a.get("to"), c.get("ms") or a.get("ms") or 400, fn, args)
            return fn(*args, **kw)
        if not spot:
            return fn(*args, **kw)
        # ---- another place
        self.now = (id_, "your spot")
        if call not in ("_skip_asap",) and not self.safe(spot, a):
            return self.off(a, args)
        spot = tuple(spot)
        if call == "tap":
            args[0] = spot
        elif call in ("_open", "_skip_asap"):
            args[0] = spot
        elif call == "_spot_icon":
            args[1] = spot
        elif call == "_press":
            args[:2] = [spot[0] + random.randint(-6, 6), spot[1] + random.randint(-6, 6)]
        elif call in ("_tap_line", "_tap_text"):
            core.tap(spot, wait)
            return True if call == "_tap_text" else None
        elif call in ("_home_icon", "_tab"):
            if call == "_home_icon":
                core._PAGE["nothing"], core._PAGE["tried"] = False, []
                if not core.go_home():
                    return False
                self.now = (id_, "your spot")
            core.tap(spot, 1.5)
            if call == "_home_icon" and core._at_home(core._read()[1]):
                return False
            core._page_scan()
            return True
        else:
            core.tap(spot, 1.2)
            return self.done(a, args)
        return fn(*args, **kw)

    def swipe(self, a, b, ms, fn, args):
        if not a or not b:
            return fn(*args)
        return self.core.adb("shell", "input", "swipe", *map(str, self.core._sc(*a) + self.core._sc(*b)), str(ms))

    def safe(self, point, action=None):
        img = self.core.screenshot()
        if img is None:
            return False
        why = problem(self.core, point, self.core.ocr_lines(img), action)
        if why:
            self.left_out(f"at {point[0]},{point[1]}", why)
        return not why

    def left_out(self, what, why):
        where = self.now[0] if self.now else ""
        self.core.log(f"Not tapped {what}" + (f" [{where}]" if where else "") + f": {why}")
        self.core._SKIPPED.append(f"{self.core._DAILY_STEP}: your tap {what} was left out, {why}")

    def refuse(self, a, args, why):
        self.left_out("on your word", why)
        return self.off(a, args)

    def press_word(self, word, wait, action=None, box=None):
        """Find the player's word and tap it, unless the button around it is forbidden. True if tapped."""
        core, box = self.core, box or (0, 0, 1920, 1080)
        lines = core._wait_text(word, box, 4)
        l = core._find(lines, word, box) if lines else None
        if not l:
            core.log(f"[{self.now[0]}] \"{word}\" was not found, so nothing was tapped")
            core._SKIPPED.append(f"{core._DAILY_STEP}: \"{word}\" was not found on the screen, so nothing was tapped")
            return False
        why = problem(core, (l["x"] + l["w"] // 2, l["y"] + l["h"] // 2), lines, action)
        if why:
            self.left_out(f"on \"{word}\"", why)
            return False
        core._tap_line(l, wait=wait)
        return True

    # ---- the player's own steps
    def steps(self, steps, id_):
        for s in steps or ():
            self.now = (id_, "your own step")
            core = self.core
            if s["do"] == "tap":
                if self.safe((s["x"], s["y"])):
                    core.tap((s["x"], s["y"]), s["wait"])
            elif s["do"] == "swipe":
                if self.safe((s["x"], s["y"])):
                    core.log(f"Swipe {s['x']},{s['y']} to {s['x1']},{s['y1']} [{id_}] your own step")
                    self.swipe((s["x"], s["y"]), (s["x1"], s["y1"]), s["ms"], None, ())
                    self.clock.sleep(s["wait"])
            elif s["do"] == "back":
                core._key_back(s["wait"])
            elif s["do"] == "wait":
                self.clock.sleep(s["wait"])
            elif not word_problem(s["word"]):
                self.press_word(s["word"], s["wait"])

    def whole(self, feature, end):
        self.steps(self.changes.get(f"@{feature}.{end}", {}).get("after"), f"{feature}.{end}")

    def order(self, name, steps):
        """steps: [(id, function)] of a feature that is one straight line."""
        want = self.changes.get("#" + name, {}).get("order", [])
        if sorted(want) == sorted(i for i, _ in steps):
            steps = sorted(steps, key=lambda s: want.index(s[0]))
        for _, do in steps:
            do()
