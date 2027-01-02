"""Keeps the bot inside the game. Before a tap and before a look it asks Android which app is in front. If that is not the game,
nothing is pressed and the game is brought back.

Android's Back button can put the whole game into the background. The first time that happens in a run, Back is not used again:
windows are then closed with what is on the screen (Cancel, an X, the yellow arrow, the empty spot)."""
import base64
import re
import threading
import time as real

from .. import system
from . import edits

ACTIVITY = ".wpxgame.sdk."                          # the game's own screen; other editions of it have another package name
MOST = 5                                            # brought back this often within SPAN seconds, then the run stops
SPAN = 600
THREAD_EVERY = 3.0                                  # seconds between two questions for the fast taps of a fight
WINDOW_X = base64.b64decode(                       # the corner with the X that many windows share (Packs, Quick Autoplay, Renegade Hub, Ninja Village)
    "NjU0MzEzNDEyMjIzMTEyMzQyMjE0MjM1LysuMTExNDEyMjExMTEyMzY1My1AgWMwMTMyMTEwLi8xMjEyMjIxO57q4YAtMjMzLjVQSzExMjEzMi6D5+jpyWYuMC5Kndi/SCwwMjIxM6Xp5eXjnzYxdMjm5+Z/KzEyMjEtbert6OnfhJLd5+fp7qMvMTEzMyyGycDr7uvo7O7x69zVcywxMTMzMFVBL4Di8O/v6L1rSkQtMTIxMzIxKy4tRcL59fPqaiArLTExMTE0MzMyLzSc/ejO+v/iUC0zMzIyMTIyMzMqa/rbXDui9/+2OC8xMTExMzMzLkzm0kkmKil08fCDNTIyMTAxMTIxrMBBKTEyMSli5c1TNjQyMTMyLVujNSsyMzIyMSdLz7M+NTEzMjIyVTosMzIyMzQzMik3p30uMTEzNDUzNDc1NDMyMTIzMS4xdkovMz4+Pj4+Pj8/PTk6OTc6PDs0Ozw8NjM0Nzg0MjEwMjY3NDU2NDM0NjJPbW1MQ2FraXN7WExuYklOU0VAaw==")
VILLAGE = ("Cultivation", "Training", "Adventure", "Assembly", "Recruitment", "Benefits", "Autoplay", "Ninja Village",
           "Recharge", "Cumulative", "Friends", "Tasks", "Ninja's Path")


def window_x(img):
    """Is that X showing? It is at core.HUB_X."""
    if img.size != (1920, 1080):
        img = img.resize((1920, 1080))
    got = img.crop((1444, 160, 1524, 240)).convert("L").resize((20, 20)).tobytes()
    return sum(abs(a - b) for a, b in zip(got, WINDOW_X)) / len(got) < 10


def empty_spot(core, lines):
    """Nothing readable is at or next to the spot that closes a window, so it cannot be a button."""
    x, y = core.D_BLANK
    return not any(l["x"] - 90 < x < l["x"] + l["w"] + 90 and l["y"] - 60 < y < l["y"] + l["h"] + 60
                   and not core._find([l], "Tap anywhere") for l in lines)


def parse(text):
    """dumpsys window -> ("package", "activity") of the app in front, or ("", "") when there is none at this moment."""
    m = re.search(r"mCurrentFocus=Window\{\S+ \S+ ([\w.]+)/([\w.$]+)", text)
    return m.groups() if m else ("", "")


class Front:
    def __init__(self, core, clock, package):
        self.core, self.clock, self.package = core, clock, package
        self.lock = threading.RLock()
        self.busy = False                           # this code itself is pressing and looking: no questions in between
        self.no_back = False                        # Back left the game in this run
        self.at, self.returns = 0.0, []

    # ---- what is in front
    def app(self):
        return parse(system.adb(self.core.ADB, self.core.DEVICE, "shell", "dumpsys window | grep mCurrentFocus")[1])

    def outside(self):
        """Name of the other app in front, or "". Not known (a change is going on, no answer) counts as "": nothing is done then."""
        package, activity = self.app()
        if not package or package == self.package:
            return ""
        if ACTIVITY in "." + activity:
            self.package = package                  # another edition of the game: that is the one being played
            return ""
        return package

    def alive(self):
        return bool(system.adb(self.core.ADB, self.core.DEVICE, "shell", f"pidof {self.package}")[1].strip())

    # ---- before every press and look
    def lost(self, every=0.0):
        """True if the game was not in front. It is now, but the press that was planned belongs to another screen: leave it out."""
        main = threading.current_thread() is threading.main_thread()
        with self.lock:
            if self.busy or real.time() - self.at < (every if main else THREAD_EVERY):
                return False
            app = self.outside()
            self.at = real.time()
            if not app:
                return False
            self.bring(app)
            return True

    def bring(self, app, count=True):
        core = self.core
        if count:
            now = real.time()
            self.returns = [t for t in self.returns if now - t < SPAN] + [now]
            if len(self.returns) > MOST:
                core._fail("game_left", f"The game went to the background {len(self.returns)} times in {SPAN // 60} minutes.")
        core.log(f"The game is not in front ({app} is). Nothing is pressed there, going back to the game")
        was, self.busy = self.busy, True
        try:
            alive = self.alive()
            if not alive and threading.current_thread() is not threading.main_thread():
                core._fail("game_closed", "The game was closed during a fight.")
            system.adb(core.ADB, core.DEVICE, "shell", f"monkey -p {self.package} -c android.intent.category.LAUNCHER 1")
            end = self.clock.time() + 20
            while self.app()[0] != self.package:
                if self.clock.time() > end:
                    core._fail("game_gone", "The game could not be brought back to the front.")
                self.clock.sleep(0.5)
            self.clock.sleep(1.5)                   # the picture is black for a moment
            core._SPEED["ready"], core._SPEED["home"] = None, 0.0
            if not alive:
                core.log("The game had closed, waiting until it is at the village again")
                self.village()
        finally:
            self.busy = was

    def village(self, seconds=300):
        """The game is starting: wait for the village. Presses only buttons whose words say that they start the game."""
        core, t0 = self.core, self.clock.time()
        guarded, core._GUARD["on"] = core._GUARD["on"], False       # the time limit of a task does not run meanwhile
        was, self.busy = self.busy, True
        pressed = 0
        try:
            while self.clock.time() < t0 + seconds:
                self.clock.sleep(4)
                _, lines = core._read()
                if core._at_home(lines) or core._field_screen(lines):
                    return
                start = next((l for w in ("Tap to Start", "Touch to Start", "Start Game", "Enter Game", "Tap to Enter") for l in [core._find(lines, w)] if l), None)
                if start and pressed < 5:
                    pressed += 1
                    core._tap_line(start)
        finally:
            self.busy = was
            core._GUARD["on"] = guarded
            core._GUARD["end"] += self.clock.time() - t0
        core._fail("game_not_ready", "The game did not reach the village within 5 minutes.")

    # ---- Back
    def back(self, wait):
        core = self.core
        if self.lost():
            return
        if not self.no_back:
            was, self.busy = self.busy, True
            try:
                core.log("Back key")
                core.adb("shell", "input", "keyevent", "4")
                core._settle(wait)
            finally:
                self.busy = was
            app = self.outside()
            if not app:
                return
            self.no_back = True
            core.log("Android's Back button left the game, so it is not used again in this run")
            self.bring(app, count=False)
        self.close(wait)

    def close(self, wait):
        """What Back was for, with things that are on the screen."""
        core = self.core
        img, lines = core._read()
        if img is None:
            return self.clock.sleep(wait)
        cancel = next((l for l in lines if core._norm(l["text"]) == "cancel"), None)
        if cancel:
            core.log("Closing the window with its Cancel")
            return core.tap((cancel["x"] + cancel["w"] // 2, cancel["y"] + cancel["h"] // 2), wait)
        if core.close_offer_popup():
            return None
        if window_x(img):
            core.log("Closing the window with its X")
            return core.tap(core.HUB_X, wait)
        if core._back_arrow_visible(img):
            core.log("Going back with the yellow arrow")
            return core.tap(core.BACK, wait)
        if self.home(lines) or core._field_screen(lines):
            return self.clock.sleep(wait)           # nothing is open
        if not empty_spot(core, lines) or edits.problem(core, core.D_BLANK, lines):
            core.log("No safe way to close this window was found, so nothing is pressed")
            return self.clock.sleep(wait)
        core.log("Closing the window with the empty spot below it")
        return core.tap(core.D_BLANK, wait)

    def home(self, lines):
        """The village, when snow hides most of its names: the game's own "Exit the game?" used to prove it, and that needs Back."""
        return sum(bool(self.core._find(lines, w)) for w in VILLAGE) >= 4

    def at_home(self, img, lines):
        return self.no_back and img is not None and not self.core._back_arrow_visible(img) and not self.core._field_screen(lines) and self.home(lines)
