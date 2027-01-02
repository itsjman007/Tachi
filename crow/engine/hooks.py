"""What the app adds around the bot: pause, cancel, skip, the spending limits, and messages to the window. The bot's own play is in core.py."""
import datetime as dt
import json
import os
import re
import sys
import threading
import time as real

from .. import settings
from . import edits, front


class Cancelled(BaseException):
    """The player pressed Cancel."""


class Clock:
    """Stands in for the time module inside the bot: time stops while the bot is paused, and sleeping can be interrupted."""

    def __init__(self):
        self.lost, self.check = 0.0, lambda: None

    def time(self):
        return real.time() - self.lost

    def strftime(self, *a):
        return real.strftime(*a)

    def sleep(self, seconds):
        if seconds <= 0.12 or threading.current_thread() is not threading.main_thread():
            real.sleep(max(seconds, 0))
            return
        end = self.time() + seconds
        while True:
            self.check()
            left = end - self.time()
            if left <= 0:
                return
            real.sleep(min(left, 0.1))


class Out:
    """One JSON message per line on stdout."""

    def __init__(self, stream=None):
        self.stream, self.lock = stream or sys.stdout, threading.Lock()

    def __call__(self, event, **data):
        line = json.dumps({"event": event, **data}, ensure_ascii=True)
        with self.lock:
            try:
                self.stream.write(line + "\n")
                self.stream.flush()
            except (OSError, ValueError):           # the window is gone
                os._exit(3)


class State:
    """state.json of one account: gems and gold spent per game day, and what was done today."""

    def __init__(self, path, day):
        self.path, self.day = path, day
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        if not isinstance(self.data, dict):
            self.data = {}
        for k in ("spent", "done"):
            if not isinstance(self.data.get(k), dict):
                self.data[k] = {}

    def today(self):
        return self.data["spent"].setdefault(self.day(), {"gems": 0, "gold": 0})

    def save(self):
        days = sorted(self.data["spent"])[-60:]
        self.data["spent"] = {d: self.data["spent"][d] for d in days}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.data, f)
        os.replace(self.path + ".tmp", self.path)


UNKNOWN = 500           # gems that must be free for something whose price is not shown (Trials offer, Sweep All)
SWITCH = {"Market": "gems_market", "Path of Trials offer": "gems_trials", "Sweep All": "gems_sweep", "Lovebird": "gems_lovebird", "Quick Autoplay": "gems_quickauto"}


def make(core, play, state, out, clock, changes=None, package="com.sage.path"):
    """The hooks object for core.H."""

    player = edits.Player(core, changes or {}, edits.load_actions(), clock)
    game = front.Front(core, clock, package)

    class AppHooks(core.Hooks):
        def __init__(self):
            self.paused = self.cancelled = self.skipping = False
            self.gems = None                        # last number read on the village, less what was spent since
            self.first = self.at_read = None        # at the start of the run / at the last reading
            self.known = self.guess = 0             # spent since the last reading: with a price / assumed
            self.run_gems = self.run_gold = 0
            self.in_step = None
            self.begun = real.time()

        # ---- pause, cancel, skip
        def check(self):
            me = threading.current_thread()
            if me is not threading.main_thread():
                if self.cancelled or self.broken or (self.paused and isinstance(me, threading.Timer)):
                    raise SystemExit                # this thread's tap is dropped
                while self.paused and not self.cancelled:
                    real.sleep(0.05)
                return
            if self.paused and not self.cancelled:
                out("paused")
                t0 = real.time()
                while self.paused and not self.cancelled:
                    real.sleep(0.05)
                clock.lost += real.time() - t0
                if not self.cancelled:
                    out("resumed")
            if self.cancelled:
                raise Cancelled
            if self.broken:
                raise self.broken
            if self.skipping:
                self.skipping = False
                if self.in_step:
                    raise core.SkipStep

        def command(self, word):
            if word == "pause":
                self.paused = True
            elif word == "resume":
                self.paused = False
            elif word == "cancel":
                self.cancelled = True
            elif word == "skip":
                self.skipping = True
                self.paused = False

        # ---- messages
        def line(self, line):
            out("log", text=line)
            if "Unknown screen for 30 s" in line or "beast could not be selected" in line.lower() or "Tailed Beast not selected" in line:
                out("waiting", text="The bot does not know this screen. It touches nothing until you help it." if "Unknown" in line
                    else "No Tailed Beast is selected. Pick one in the game, then the bot goes on.")

        def step(self, name, state_, **more):
            self.in_step = name if state_ == "started" else None
            if state_ == "started":
                self.skipping = False
            elif state_ == "done":
                state.data["done"][name] = {"day": state.day(), "missed": len(more.get("missed", []))}
                state.save()
            out("step", name=name, state=state_, **more)

        # ---- the player's own clicks
        act, order, tapped, whole, try_steps = map(staticmethod, (player.act, player.order, player.tapped, player.whole, player.steps))

        # ---- staying in the game
        front = game
        lost, at_home = map(staticmethod, (game.lost, game.at_home))

        def back(self, wait):
            game.back(wait)
            return True

        def begin(self, name):
            player.whole(name, "start")

        def finish(self, name):
            player.whole(name, "end")

        # ---- money
        def read_gems(self):
            """The gem number at the top of the village. Several readings must agree, else None."""
            img = core.screenshot()
            if img is None:
                return None
            if img.size != (1920, 1080):
                img = img.resize((1920, 1080))
            got = []
            for t in core._ocr_variants(img, (1690, 40, 1830, 80), ((2, False), (3, False), (2, True), (3, True), (4, False))):
                m = re.fullmatch(r"\D{0,3}(\d[\d,]*)\W*", t.strip())
                if m:
                    got.append(int(m.group(1).replace(",", "")))
            best = max(set(got), key=got.count) if got else None
            return best if best is not None and got.count(best) >= 3 else None

        def home(self):
            now = self.read_gems()
            today = state.today()
            if now is not None and self.at_read is not None:
                drop = max(self.at_read - now, 0)   # gems that came in hide some of it, so the known prices count at least
                real_cost = max(drop, self.known)
                today["gems"] += real_cost - self.known - self.guess
                self.run_gems += real_cost - self.known - self.guess
            if now is not None:
                self.gems = self.at_read = now
                self.known = self.guess = 0
                if self.first is None:
                    self.first = now
                state.save()
                out("balance", gems=now, spent=self.run_gems, today=today["gems"], gold=self.run_gold)
                limit = play["gem_drop"]
                if limit and self.first - now > limit:
                    raise core.EngineError("gem_drop", f"Gems went from {self.first:,} to {now:,} in this run. That is more than the {limit:,} you allow.")
            elif play["limit_on"] or play["gem_floor"] or play["gem_drop"]:
                core.log("The gem number was not read this time")

        def allow(self, what, gems):
            if not play[SWITCH[what]]:
                return "spending gems on this is turned off in your settings"
            if not (play["limit_on"] or play["gem_floor"]):
                return ""
            need, about = (UNKNOWN, f" (its price is not shown, so {UNKNOWN} gems must be free)") if gems is None else (gems, "")
            spent = state.today()["gems"]
            if play["limit_on"] and spent + need > play["gem_limit"]:
                return f"your daily limit of {play['gem_limit']:,} gems would be passed: {spent:,.0f} spent today{about}"
            if self.gems is None:
                return "the number of gems could not be read, so nothing is spent"
            if self.gems - need < play["gem_floor"]:
                return f"you want to keep {play['gem_floor']:,} gems, and there are {self.gems:,.0f}{about}"
            return ""

        def allow_gold(self, what, gold):
            floor = play["gold_floor"] * 1000
            if not floor:
                return ""
            have = self.read_gold()
            if have is None or gold is None:
                return "the gold numbers could not be read, so nothing is donated"
            return f"you want to keep {play['gold_floor']:,}K gold" if have - gold < floor else ""

        def read_gold(self):
            img = core.screenshot()
            if img is None:
                return None
            got = []
            for t in core._ocr_variants(img, (1380, 38, 1560, 84), ((2, False), (3, False), (2, True), (3, True), (4, False))):
                m = re.search(r"(\d[\d,.]*\s*[KMB]?)\W*$", t.strip())
                n = core._price_number(m.group(1)) if m else None
                if n is not None:
                    got.append(n)
            best = max(set(got), key=got.count) if got else None
            return best if best is not None and got.count(best) >= 3 else None

        def spent(self, what, amount, money):
            today, sure = state.today(), amount is not None
            amount = amount if sure else UNKNOWN if money == "gems" else 0
            today[money] = today.get(money, 0) + amount
            if money == "gems":
                self.run_gems += amount
                self.known, self.guess = self.known + (amount if sure else 0), self.guess + (0 if sure else amount)
                if self.gems is not None:
                    self.gems -= amount
            else:
                self.run_gold += amount
            state.save()
            out("spent", what=what, amount=amount, money=money, sure=sure)

        # ---- time
        def boss_times(self):
            return settings.boss_times(play)

        def tower_over(self):
            """The tower stops at the first time the clock passes the chosen hour after the run began."""
            if not play["tower_stop"]:
                return False
            tz = settings.zone(play["zone"])
            begun = dt.datetime.fromtimestamp(self.begun).astimezone(tz)
            stop = settings._at(begun.date(), play["tower_stop"], tz)
            if stop <= begun:
                stop += dt.timedelta(days=1)
            return dt.datetime.now().astimezone() >= stop

    return AppHooks()