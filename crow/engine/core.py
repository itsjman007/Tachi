# BUILT by tools/build_core.py from bot.py (SHA-256 25B1531ED70E86BAF2F02977552E7DCE084018E12A49374121B50DED05C2FE34). Do not edit: change bot.py or the tool.
"""
Naruto Sage's Path: Convergence - overnight tower + 5 PM Leaf Village Defense (world boss)

What it does
  * This script keeps clicking your "infinity" config on the Cultivation Tower all night
    (start a tower battle first). It replaces the Auto Clicker app, so close that app.
  * At 5:00 PM (PC local time) it leaves the tower, goes to Leaf Village Defense,
    runs your "WB" config for 5 minutes, then goes back to the tower,
    re-enters it (Challenge -> Challenge) and resumes "infinity".
  * Repeats every day.

It reads your exported autoclicker file, so the taps and delays are exactly the ones
you already built. Set USE_AUTOCLICKER_APP = True if you ever want it to drive the Auto Clicker app instead.

Usage
  python bot.py              normal mode: tower now, world boss at 17:00 every day
  python bot.py test         run the world boss routine once, right now, for 20 seconds
                             (use this to check every navigation tap before trusting it)
  python bot.py test 300     same, but stay on the boss for 300 seconds
  python bot.py tworld       Tsukuyomi World loop (start on its main screen): fights, then picks bonuses (Rage > refresh > most ATK;
                             special scrolls: Sage Mode > Izanagi). Needs OCR - test it first with:  python bot.py ocr  /  python bot.py bonus
  python bot.py daily        do the dailies once (start anywhere, MuMu open): sign-in, friends, Great Ninja War, dispatch,
                             friendship recruit, Mid-Ninja Exam, Renegade, Ninja's Path, Cultivation Trip, Ninjutsu Pass,
                             then claims every finished task. "python bot.py daily tasks event" runs only those steps
  python bot.py ocr          print the text the OCR reads on the current screen (to check OCR works)
  python bot.py bonus        on a Select Bonus screen: show what it reads and what it WOULD pick (presses nothing)
  python bot.py lost         Lost Tower loop (start on the Lost Tower screen): Challenge -> beast check -> Challenge -> Skip
                             (or 5 hero taps if there is no Skip); ticks "don't show again" + Confirm on the first-time reminder
  python bot.py blood        Blood Clash loop (start on its first screen): Challenge -> Confirm -> 5 hero taps during the fight ->
                             Victory arrow / Stage Failed: Challenge Again -> repeat. Taps only on screens it recognises
  python bot.py weekly       Weekly Assault loop (start on its first screen): Challenge -> Confirm -> fight with hero taps ->
                             Victory: next arrow / Stage Failed: click out -> repeat. Taps only on screens it recognises
  python bot.py story        story mode: keeps doing Ninja's Path / Heavenly Bridge with your "story" config,
                             closing the special-offer pop-up whenever it shows up
  python bot.py click NAME   just click one config (like the Auto Clicker app) until Ctrl+C,
                             e.g.  python bot.py click infinity     or  python bot.py click WB 300
  python bot.py tap X Y      send one tap (e.g. python bot.py tap 1759 928) to see if taps work
  python bot.py touches      show a dot + coordinates in MuMu wherever a tap lands (touches-off to undo)
  python bot.py beast        test the Tailed Beast pick (start on the Pre-Battle screen) - never presses Challenge
  python bot.py popup-test   wait up to 90 s for the pop-up to appear, then close it and report the result
  python bot.py popup        say whether the special-offer pop-up is showing (does not click anything)
  python bot.py diag         long-press 5 spots one by one (with 'touches' ON) to see which taps reach the game
  python bot.py check        print the emulator's screen size / rotation (for troubleshooting)
"""
import atexit
import difflib
import hashlib
import math
import queue
from concurrent.futures import ThreadPoolExecutor
import unicodedata
import base64
from PIL import ImageOps
import datetime
import io
import json
import os
import random
import re
import subprocess
import sys
import threading
import time

try:
    from PIL import Image          # pip install pillow  (lets the script SEE the pause menu)
except ImportError:
    Image = None

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class EngineError(BaseException):
    """The run cannot go on. Not an Exception, so no "except Exception" on the way can swallow it."""

    def __init__(self, code, text):
        super().__init__(text)
        self.code, self.text = code, text


class SkipStep(BaseException):
    """The player pressed "Skip this step"."""


class Hooks:
    """What the app can listen to and decide. These defaults change nothing: core.py alone plays like bot.py."""
    broken = None                                   # an EngineError from a background thread, raised at the next look

    def check(self): pass                           # before every look and tap: pause, cancel, skip
    def line(self, line): print(line, flush=True)   # a finished log line
    def step(self, name, state, **more): pass       # started / done / failed / passed
    def home(self): pass                            # on the village between two steps: the balance can be read
    def allow(self, what, gems): return ""          # "" = go ahead, else why not (gems None = price not known)
    def allow_gold(self, what, gold): return ""
    def spent(self, what, amount, money): pass
    def boss_times(self): return BOSS_TIMES
    def tower_over(self): return False
    def act(self, name, fn, args, kw): return fn(*args, **kw)       # every tap, swipe, search and wait goes through here
    def order(self, name, steps):
        for _, do in steps:
            do()
    def tapped(self, x, y): pass                    # a tap is about to be sent
    def begin(self, name): pass                     # inside a part of the dailies, before / after its own play
    def finish(self, name): pass
    def lost(self, every=0.0): return False         # True = another app was in front, so this press is left out
    def back(self, wait): return False              # True = the app did what the Back button is for
    def at_home(self, img, lines): return False     # a second way to know the village


H = Hooks()


def _act(name, fn, *args, **kw):
    """One named action (see tools/actions.py). The app can change it; on its own it is just the call."""
    return H.act(name, fn, args, kw)


def _fail(code, text):
    err = EngineError(code, text)
    if threading.current_thread() is not threading.main_thread():
        H.broken = err
        raise SystemExit                            # ends just this thread, quietly
    raise err


# ----------------------------------------------------------------- SETTINGS
ADB = r"D:\Program Files\Netease\MuMuPlayer\nx_device\15.0\shell\adb.exe"   # adjust to your MuMu folder
DEVICE = "127.0.0.1:16384"                                         # or "emulator-5554" (see "adb devices"); older MuMu = 127.0.0.1:7555
CONFIG_FILE = "naruto_config.txt"                                  # put it next to this script

BOSS_TIMES = [(16, 59), (0, 59)]    # 4:59 PM and 12:59 AM (1 minute before the 5:00 PM and 1:00 AM bosses), PC local time
BOSS_WINDOW_MIN = 30                # if the script is late, still run the boss up to 30 min after start
BOSS_SECONDS = 15 * 60              # how long to stay on the world boss (15 minutes)
TOWER_CONFIG = "infinity"           # name of the config in your export
BOSS_CONFIG = "WB"

# False = this script replays your config taps itself over ADB (no Auto Clicker app needed)
# True  = the Auto Clicker app does the clicking and this script only switches its config at 5 PM
USE_AUTOCLICKER_APP = False

# Screen resolution of the emulator (landscape). None = detect it automatically.  For 2K set RESOLUTION = (2560, 1440)
# (set the same size in MuMu: Settings -> Display). Every coordinate in this file stays in 1920x1080 terms and is scaled for you.
RESOLUTION = (1920, 1080)
_SCALE = 1.0


def _sc(x, y):
    """Scale a 1920x1080 coordinate to the emulator's real resolution."""
    return int(round(x * _SCALE)), int(round(y * _SCALE))


# Navigation taps. Coordinates are in a 1920x1080 Android screen
# (read off your video; every screen is assumed to be at the same resolution as your configs).
BACK = (50, 45)                     # yellow back arrow, top-left of every menu
OFFER_X = (1828, 333)               # X of the "Limited-Time Special Offer" pop-up (only pressed when it is seen)
STORY_CONFIG = "story"              # config used by story mode (Ninja's Path / Heavenly Bridge)
STORY_OFFER_CHECK = 3               # story mode: seconds between pop-up checks
WEEKLY_TAP = (1766, 962)            # Weekly Assault: the round Challenge (1st screen) / Confirm (Set Lineup) button, bottom-right
WEEKLY_HERO_SPEED = 1.0             # hero tap speed in weekly fights: 1.0 = config speed, 0.5 = twice as fast, 0.3 = very fast
WEEKLY_HERO_CYCLES = 3              # hero-tap rounds done between screen checks (higher = fewer slow screenshots)
WEEKLY_HERO_CONFIG = "infinity"     # hero-portrait taps used while a weekly fight is running (same taps as the tower)
WEEKLY_NEXT = (1454, 586)           # the "next" arrow on the Victory screen (a tap anywhere blank also works)
WEEKLY_CLICK_OUT = (250, 650)       # empty spot used to click out of the Stage Failed screen
LT_CHALLENGE = (1578, 950)          # Lost Tower: Challenge on the Lost Tower screen
LT_PREBATTLE_CHALLENGE = (1746, 960)  # Lost Tower: Challenge on Pre-Battle Preparation (after the beast check)
LT_REMINDER_CHECKBOX = (805, 628)   # "Don't show this again today" box on the first-time Friendly Reminder
LT_REMINDER_CONFIRM = (1092, 721)   # its Confirm button
LT_CLAIM_DISMISS = (1746, 960)      # spot tapped to get past the "Congratulations!" reward screen after Claim
TW_CHALLENGE = (990, 843)           # Tsukuyomi World: the middle one of the 3 Challenge buttons (any of them works)
TW_SELECT_X = [609, 990, 1369]      # the 3 "Select" buttons on the Select Bonus screen (their y is TW_SELECT_Y)
TW_SELECT_Y = 904
TW_REFRESH = (1767, 969)            # orange Refresh button at the bottom right of the Select Bonus screen
TW_MAX_REFRESH = 4                  # "Refresh Attempts: 0/4"
TW_BLANK = (1546, 560)               # empty spot for "Tap anywhere blank to exit" on the Victory screen
LT_SKIP = (460, 895)                # the Skip button next to Pause / Speed Up / Auto (only some fights have it)
BLOOD_BUTTON = (1760, 940)          # Blood Clash: round Challenge (first screen) / Confirm (Set Lineup) button
BLOOD_HEROES = [(1327, 962), (1435, 973), (1566, 943), (1682, 939), (1849, 929)]   # the 5 hero cards, in order (your red marks)
BLOOD_AGAIN = (939, 873)            # "Challenge Again" on Stage Failed
BLOOD_NEXT = (1538, 591)            # the arrow on the Victory screen
BLOOD_HERO_SPEED = 5.0              # hero tap speed (0.5 = twice as fast)
APPLICATION_X = (1708, 128)         # the X of the "Application List" dialog (closed only when that dialog is seen)
WEEKLY_MOTION = 8                   # a fight counts as "running" only if the screen changes at least this much between looks
WEEKLY_DELAY = 1.5                  # seconds between taps in weekly mode
AUTO_SELECT_BEAST = True            # when no Tailed Beast is selected, pick "Bubble Technique" (the white beast) automatically
BEAST_BUTTON = (910, 975)           # "Tailed Beast Training" icon on the Pre-Battle screen
BEAST_SWIPE = (960, 900, 960, 520)  # one scroll step inside the beast list (x1, y1, x2, y2)
BEAST_CANCEL = (828, 725)           # "Cancel" on the Friendly Reminder pop-up (no Tailed Beast selected). Confirm is NEVER pressed
BEAST_CHECK_EVERY = 3               # seconds between Tailed Beast checks while clicking the tower
CHECK_OFFER_EVERY = 120             # seconds between pop-up checks while clicking the tower (0 = never)
CLEAR_SCREEN_TAP = (960, 895)       # "Challenge Again" on Stage Failed / blank area on Victory; harmless in battle
PAUSE = (144, 900)                  # pause button in a battle (bottom-left)
EXIT = (672, 513)                   # "Exit" in the pause menu
HOME_REALM_ADVENTURE = (316, 659)   # village -> Realm Adventure
REALM_NEXT_PAGE = (1830, 540)       # yellow arrow on the right edge of Realm Adventure
REALM_LEAF_DEFENSE = (520, 738)     # Leaf Village Defense building on the 2nd page
HOME_CULTIVATION_TRIP = (1385, 738) # village -> Cultivation Trip
# Cultivation Trip now has 6 cards. TOWER_TRIAL = the one the script goes back into after the world boss:
#   "cultivation" | "hellish" | "fire" | "lightning" | "wind" | "water"   (a trial that is not open today can't be entered)
MARKET_MAX_REROLLS = 30              # Market: reroll scrolls used per visit
TICKETS_KEEP = 0                     # recruit tickets that are never used
RECRUIT_SKIP = ()                    # "Advanced" / "Elemental": left out on Path of Trials
DONATIONS = 10                       # gold donations per day, Tech and Settlement each
TASKS_SKIP = ()                      # names of Tasks that are left to the player
HUB_ORDER = (0, 1, 2, 3, 4)          # places in HUB_WANTED, best first; one that is missing is never taken
TW_WANTED = ("rage",)                # Tsukuyomi World: bonuses taken as soon as they show, best first
TW_SPECIAL = ("sagemode", "izanagi")
FAST = True                          # dailies: go on as soon as the screen stands still
TOWER_TRIAL = "cultivation"
TRIAL_CARDS = {
    "cultivation": (791, 494),      # centre-left card  (Cultivation Trip)
    "hellish": (1135, 494),         # centre-right card (Hellish Trial)
    "fire": (286, 337),             # left, top
    "lightning": (286, 752),        # left, bottom
    "wind": (1629, 337),            # right, top
    "water": (1629, 752),           # right, bottom
}
FLOOR_CHALLENGE = (1759, 928)       # Challenge on the floor list
PREBATTLE_CHALLENGE = (1746, 949)   # Challenge on Pre-Battle Preparation

# Auto Clicker app floating toolbar + menus (read off your video, 1920x1080 coordinates)
APP_PLAY_STOP = (38, 378)           # blue play / stop button
APP_GEAR = (38, 635)                # wheel -> opens the config dialog
APP_CONFIG_BUTTON = (625, 303)      # pink config name button inside the dialog -> opens the list
APP_LIST_X = 620                    # x to tap inside the "Select a configuration" list
APP_LIST_FIRST_Y = 163              # y of the first entry in the list
APP_LIST_STEP = 84                  # distance between entries (list order = order in your config file)


# ------------------------------------------------------------------ HELPERS
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_log.txt")
PICTURES = os.path.dirname(LOG_FILE)            # where saved screens go


def log(msg):
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    H.line(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:   # keep a record you can read in the morning
            f.write(line + "\n")
    except OSError:
        pass


def find_adb():
    """Use the ADB path above if it exists, otherwise search the PC for MuMu's adb.exe."""
    if os.path.isfile(ADB):
        return ADB
    log("ADB path in settings not found - searching for MuMu's adb.exe (can take a minute)...")
    roots = [r"C:\Program Files", r"C:\Program Files (x86)", r"C:\Users", "C:\\", "D:\\", "E:\\", "F:\\"]
    for root in roots:
        if not os.path.isdir(root):
            continue
        base_depth = root.rstrip("\\").count("\\")
        for dirpath, dirnames, filenames in os.walk(root):
            low = dirpath.lower()
            inside_mumu = "mumu" in low or "nemu" in low
            if not inside_mumu and dirpath.count("\\") - base_depth >= 3:
                dirnames[:] = []          # don't dig deep into unrelated folders
                continue
            if inside_mumu and "adb.exe" in [f.lower() for f in filenames]:
                found = os.path.join(dirpath, "adb.exe")
                log(f"Found ADB: {found}")
                return found
    _fail("no_mumu", "Could not find MuMu's adb.exe. Search your MuMu folder for adb.exe, "
             "then paste its full path into the ADB = r\"...\" line at the top of bot.py.")


ADB_TIMEOUT = 30                     # seconds before an ADB call counts as "MuMu is not answering"


def _adb_run(cmd, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW, timeout=ADB_TIMEOUT, **kw)
    except subprocess.TimeoutExpired:
        log(f"MuMu is not answering (adb gave no reply in {ADB_TIMEOUT} s). Restart MuMu and the game, then run the bot again.")
        _fail("mumu_silent", f"MuMu gave no answer for {ADB_TIMEOUT} seconds.")


_SPEED = {"on": False, "last": None, "ready": None, "home": 0.0, "tap": None, "gaps": [], "reads": 0}


def adb(*args):
    H.check()
    if args[:2] == ("shell", "input"):              # something is pressed: what was seen before does not count any more
        _SPEED["ready"], _SPEED["home"] = None, 0.0
        if H.lost():
            return subprocess.CompletedProcess(args, 0, "", "")
    return _adb_run([ADB, "-s", DEVICE, *args], text=True)


def _thumb(img):
    return img.convert("L").resize((96, 54), Image.BILINEAR).tobytes()


def _settle(most):
    """After a tap / swipe: wait until the screen has changed and is still again, `most` seconds at the longest (that is how
    long it always waited before). Outside the dailies it is a plain sleep."""
    if not _SPEED["on"] or most <= 0.35 or _SPEED["last"] is None:
        time.sleep(most)
        return
    start, before, prev = time.time(), _thumb(_SPEED["last"]), None
    diff = lambda a, b: sum(map(abs, map(int.__sub__, a, b))) / len(a)
    time.sleep(0.15)
    while True:
        left = start + most - time.time()
        if left < 0.3:
            time.sleep(max(left, 0))
            return
        img = screenshot()
        if img is None:
            continue
        now = _thumb(img)
        mean = sum(now) / len(now)
        empty = diff(now, bytes([int(mean)]) * len(now)) < 8        # one plain colour: still loading
        if prev and not empty and diff(now, before) > 2 and diff(now, prev) < 0.8:
            _SPEED["ready"] = (img, time.time())    # the next look can use this picture
            return
        prev = now


class _StopTask(BaseException):
    """Raised inside a guarded task (see _guarded) to give it up. Not an Exception, so no "except Exception" on the way
    can swallow it."""


_GUARD = {"on": False, "end": 0.0, "limit": 0, "spot": None, "n": 0, "same": 3}
MAX_SAME_TAP = 3                     # the same spot this many times in a row is enough; the next one stops the task


def _guard_check(point=None, same=0):
    """Only while a guarded task runs: stop it when its time is up or it keeps tapping one spot."""
    if not _GUARD["on"]:
        return
    if time.time() > _GUARD["end"]:
        raise _StopTask(f"took longer than {_GUARD['limit']} s")
    if point is None:
        return
    if point == D_BLANK:                    # closing a reward screen: normal, and it means something happened
        _GUARD.update(spot=None, n=0)
        return
    most = max(same, _GUARD["same"])
    spot = _GUARD["spot"]
    again = spot is not None and abs(spot[0] - point[0]) < 12 and abs(spot[1] - point[1]) < 12
    _GUARD["n"] = _GUARD["n"] + 1 if again else 1
    _GUARD["spot"] = point
    if _GUARD["n"] > most:
        raise _StopTask(f"repeating: tapped ({point[0]}, {point[1]}) {most} times in a row")


def _guarded(what, action, seconds, same=MAX_SAME_TAP):
    """Run action() with a time limit and the repeat guard. Problems become a SKIPPED line, never a loop."""
    seconds = max(int(seconds), 1)
    _GUARD.update(on=True, end=time.time() + seconds, limit=seconds, spot=None, n=0, same=same)
    why = ""
    try:
        action()
    except _StopTask as e:
        why = str(e)
    except Exception as e:
        why = f"failed: {e}"
    finally:
        _GUARD["on"] = False
    if why:
        _skip(what, why)
    return not why


def tap(point, wait=1.5, same=0):
    """same: how many taps on this spot in a row are normal here (only matters inside a guarded task)."""
    _guard_check(point, same)
    x, y = point
    H.tapped(x, y)
    xx, yy = _sc(x + random.randint(-3, 3), y + random.randint(-3, 3))
    adb("shell", "input", "swipe", str(xx), str(yy), str(xx), str(yy), str(random.randint(60, 100)))
    now = time.time()
    if _SPEED["on"]:
        if _SPEED["tap"]:
            _SPEED["gaps"].append((now - _SPEED["tap"], _DAILY_STEP, point))
        _SPEED["tap"] = now
    _settle(wait)


def load_configs():
    here = os.path.dirname(os.path.abspath(__file__))
    path = CONFIG_FILE if os.path.isabs(CONFIG_FILE) else os.path.join(here, CONFIG_FILE)
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    by_name = {c["name"].strip(): c for c in data}
    for need in (TOWER_CONFIG, BOSS_CONFIG):
        if need not in by_name:
            _fail("routine_missing", f"Config '{need}' not found in {path}. Found: {list(by_name)}")
    return by_name


_warned = set()


def _press(x, y, hold):
    """One tap = one adb call (the same method the navigation uses). Reports any error once."""
    H.tapped(x, y)
    x, y = _sc(x, y)
    r = adb("shell", "input", "swipe", str(x), str(y), str(x), str(y), str(hold))
    out = (r.stdout + r.stderr).strip()
    if out and out not in _warned:
        _warned.add(out)
        log("adb said: " + out)


def run_cycle(config, speed=1.0):
    """Replay one pass of a config like the app does: tap, wait its delay, next tap.
    Each tap is fired at its exact time from its own thread, so adb's start-up time doesn't
    stretch your delays. antiDetection configs get a little random jitter."""
    anti = config.get("antiDetection")
    spread = 6 if anti else 3
    at, timers = 0.0, []
    for t in config["targets"]:
        x = t["xPos"] + random.randint(-spread, spread)
        y = t["yPos"] + random.randint(-spread, spread)
        delay = t["delayValue"] / 1000.0 * speed                # delayUnit 0 = milliseconds
        hold = int(min(80, max(20, delay * 500)))               # press length in ms
        timer = threading.Timer(at, _press, (x, y, hold))
        timer.start()
        timers.append(timer)
        at += delay * (random.uniform(0.85, 1.25) if anti else 1.0)
    time.sleep(at)
    for timer in timers:
        timer.join()


def run_config_for(config, seconds):
    end = time.time() + seconds
    while time.time() < end:
        _act("run_config_for.routine_own", run_cycle, config)


# ------------------------------------------------------------------- ROUTES
def leave_tower_to_home():
    H.order("leave_tower_to_home", (
        ("leave_tower_to_home.tap_exit", lambda: (log('Leaving the tower'), open_pause_menu(), _act('leave_tower_to_home.tap_exit', tap, EXIT, 3),)),
        ("leave_tower_to_home.close_offer", lambda: (_act('leave_tower_to_home.close_offer', close_offer_popup),)),
        ("leave_tower_to_home.tap_back", lambda: (_act('leave_tower_to_home.tap_back', tap, BACK, 2),)),
        ("leave_tower_to_home.close_offer_2", lambda: (_act('leave_tower_to_home.close_offer_2', close_offer_popup),)),
        ("leave_tower_to_home.tap_back_2", lambda: (_act('leave_tower_to_home.tap_back_2', tap, BACK, 3),)),
        ("leave_tower_to_home.close_offer_3", lambda: (_act('leave_tower_to_home.close_offer_3', close_offer_popup),)),
    ))


def home_to_leaf_defense():
    H.order("home_to_leaf_defense", (
        ("home_to_leaf_defense.close_offer", lambda: (log('Going to Leaf Village Defense'), _act('home_to_leaf_defense.close_offer', close_offer_popup),)),
        ("home_to_leaf_defense.tap_home_realm_adventure", lambda: (_act('home_to_leaf_defense.tap_home_realm_adventure', tap, HOME_REALM_ADVENTURE, 3),)),
        ("home_to_leaf_defense.tap_realm_next_page", lambda: (_act('home_to_leaf_defense.tap_realm_next_page', tap, REALM_NEXT_PAGE, 2.5),)),
        ("home_to_leaf_defense.tap_realm_leaf_defense", lambda: (_act('home_to_leaf_defense.tap_realm_leaf_defense', tap, REALM_LEAF_DEFENSE, 3),)),
    ))


def leaf_defense_to_home():
    H.order("leaf_defense_to_home", (
        ("leaf_defense_to_home.tap_back", lambda: (log('Leaving Leaf Village Defense'), _act('leaf_defense_to_home.tap_back', tap, BACK, 2),)),
        ("leaf_defense_to_home.tap_back_2", lambda: (_act('leaf_defense_to_home.tap_back_2', tap, BACK, 3),)),
    ))


def home_to_tower_battle():
    H.order("home_to_tower_battle", (
        ("home_to_tower_battle.tap_home_cultivation_trip", lambda: (log('Re-entering the Cultivation Tower'), _act('home_to_tower_battle.tap_home_cultivation_trip', tap, HOME_CULTIVATION_TRIP, 3),)),
        ("home_to_tower_battle.tap_trial_cards", lambda: (_act('home_to_tower_battle.tap_trial_cards', tap, TRIAL_CARDS[TOWER_TRIAL], 3),)),
        ("home_to_tower_battle.tap_floor_challenge", lambda: (_act('home_to_tower_battle.tap_floor_challenge', tap, FLOOR_CHALLENGE, 3),)),
        ("home_to_tower_battle.tap_prebattle_challenge", lambda: (wait_for_beast(), _act('home_to_tower_battle.tap_prebattle_challenge', tap, PREBATTLE_CHALLENGE, 6),)),
    ))


def screenshot():
    H.check()
    _guard_check()
    ready, _SPEED["ready"] = _SPEED["ready"], None
    if ready and time.time() - ready[1] < 0.2:
        return ready[0]
    H.lost(1.0)
    _SPEED["last"] = img = _capture()
    return img


def _capture():
    # raw pixels are about twice as fast as a PNG (the emulator doesn't have to compress them)
    r = _adb_run([ADB, "-s", DEVICE, "exec-out", "screencap"])
    d = r.stdout
    try:
        w, h = int.from_bytes(d[0:4], "little"), int.from_bytes(d[4:8], "little")
        if 100 < w < 10000 and 100 < h < 10000 and len(d) >= w * h * 4 + 12:
            return Image.frombuffer("RGBA", (w, h), d[len(d) - w * h * 4:], "raw", "RGBA", 0, 1).convert("RGB")
    except Exception:
        pass
    r = _adb_run([ADB, "-s", DEVICE, "exec-out", "screencap", "-p"])
    try:
        return Image.open(io.BytesIO(r.stdout)).convert("RGB")
    except Exception:
        return None


def _is_pause_menu(img):
    """Pause menu = dark screen with three white icons (Exit / Start Over / Continue) in a row."""
    from PIL import ImageStat
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    if ImageStat.Stat(img.convert("L")).mean[0] > 50:
        return False
    for cx in (672, 960, 1245):
        box = (int((cx - 45) * sx), int((513 - 45) * sy), int((cx + 45) * sx), int((513 + 45) * sy))
        white = sum(1 for r, g, b in img.crop(box).getdata() if min(r, g, b) > 200)
        if white < 700 * sx * sy:
            return False
    return True


def pause_menu_open():
    """True/False, or None if it can't be checked (pillow missing)."""
    if Image is None:
        return None
    img = screenshot()
    if img is None:
        return None
    cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
    return any(_is_pause_menu(c) for c in cands)


def _offer_x_visible(img):
    """True only if the pop-up's bright yellow X is on screen: an X-shaped blob of warm pixels
    in all four quadrants around the button, with nothing else bright around it."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    cx, cy = OFFER_X
    quad = [0, 0, 0, 0]
    centre = ring = 0
    for dy in range(-90, 91):
        yy = int((cy + dy) * sy)
        if not 0 <= yy < h:
            continue
        for dx in range(-90, 91):
            xx = int((cx + dx) * sx)
            if not 0 <= xx < w:
                continue
            r, g, b = px[xx, yy]
            if not (r > 215 and g > 120 and b < 235):
                continue
            if abs(dx) <= 45 and abs(dy) <= 45:
                if abs(dx) <= 12 and abs(dy) <= 12:
                    centre += 1
                if dx != 0 and dy != 0:
                    quad[(dy > 0) * 2 + (dx > 0)] += 1
            else:
                ring += 1
    k = sx * sy
    return min(quad) >= 80 * k and centre >= 150 * k and ring <= 600 * k


# Reference pictures of the two Weekly Assault screens that have a button to press (made from your video):
#   weekly screen = its left reward panel (20x30 grey), Set Lineup = the whole screen (32x18 grey)
_WEEKLY_SCREEN_REF = base64.b64decode("KkQ8Ojg4NjhAODU0PjJFP0c8PDkqRjsyLTk7PDk2NDVFNEtDXlhPQCZGODw2PT4/LzFEPkg3UTxWWFNHJUM5RTAyOjk3MVM6SjJKL0M7STUmPkpcSEU7OTBui3x8VHJibWJENyhGSEJbOkRGQ2qBfmJSd5NvaEA3KEY6LTQwRjs9YG1dVlRzcYByQDcmRzRpLzA8PC5ulYaWVIRyfntIOCpJbUI6Nj8+NTw/NEQwQkhNR0ZAMG1URkJGQj80b4aAelRhZF1eS0gsWlBDRFpQR0RrgoRuVnZma2BFSCxhXEJQYlJIRGdyYVJaeHtzVFFzKUt8SlROQ0RCZJCKjlZ3ZmZ4TmQtSnCJVk5EREBVXlpiQU5BZFVMRSxIUGlrTkNCNVh1aHRRXFhXXEpFLUxYXFxMT0RLc5CUglh2jpByUkgtT1hHaVFUT09wenhbWYGhlG9VTCs5LmRANjY0OmaDeHVObmxkcD1EKyZUajQoKCgoQlhNSzg9QU5IKkEqQEUmKCgoKChEUVNPPDw5NjkqRTBANCkoMDApKFBubWBKQk9PRipHKko8ICZJQDYoTFVRLklYemhKKT4mIjEUJycnJyhOYllUSFRVREQ4eCspZUgmJycnKD9UV1Y8RUZHbIR6KiYnUzomJicoSFdfXUlMTluJfj4qJSk/KCQnJyZeeXx3YFBOYIdNLiolKB43Izo3J11qaThebnNaPSdLJyIXMyAfJiYmWmRWUV9eUT5QTIInIi1UJCUmJiZYeHx2WGZqam0zQyYhIiYmJiUmJiYlJSUmJiYnJyYt")
_LINEUP_SCREEN_REF = base64.b64decode("Qz8vJykjFwoJCAkJCiZDPV86DgoJDy8KIRoUODILCghHOjAlKyYaBQYbHiQqHjRHTDEhJyQspSJURiNJFg4LCgwMCggICAUFBg4TZVEwEColETJsihQSEAwPFBoUGRALJTcvLjMkOjUmMzRfXkMLCgkKQFVeMzAmOzYxQUJIPyteZGlzkWZ3aGh3d2dQYgcNCQeYkWqYjW+ZinSUc5CSWFR5amiVZmZ1eHGZZ32DFi03CqafdqacfaWbfqJ9naBbWnh9daJqiXVxgnpvgII0hKYojJV+srCBha15pomEm2FgcGuFmXpubndmgmhtgBJWQBWMbn6gkH5dsmdcg2p6XmaIh4OMcI1+fpCIepSAGRsxGad2hJhpfmamcmN/kXxmYmJ6Zopuho6Glp+DqKwVFxcXsKGPpKSOn6iDlYuemHdmoaOHm4SkpoufqIOgsRgaGxy4vpO4wJG5wY28nq69djxyYVKBUWZ7UHJ2TnxsGxweH2JqU2NoUGVpTWVWW2ZEF1VMS0tSSEM5MygoIzk6NCgpJTY9OzMpJjJDODgvJReWkI2ZnKKrhX14bm1ygXt3bGxtfnx3c2tqf4J2X0E7TqtLckV7dGyCcoBOWHdxf0RUaDyBbHJfNXw8ZM6OS1tfwVF+X4RmZYRdg15WeFl8X19uX4JjcFhHdlZezlZrZWC8T4BifmBrfVl6ZGGEYoJbe35jhmByVWN3RWvMfWmCirNvjGiNcHKMaJJzfZFymXiDkm+WcYGNdJ53isfEyuLg")


def _battle_ui_visible(img):
    """True while a fight is on: the yellow X of the 'Hide damage floating text' panel (top-right) is visible
    and sits on that panel's dark backing."""
    from PIL import ImageStat
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    n = 0
    for y in range(int(47 * sy), int(91 * sy)):
        for x in range(int(1729 * sx), int(1773 * sx)):
            r, g, b = px[x, y]
            if r > 220 and g > 170 and b < 90:
                n += 1
    if n < 100 * sx * sy:
        return False
    backing = img.crop((int(1525 * sx), int(40 * sy), int(1700 * sx), int(100 * sy))).convert("L")
    return ImageStat.Stat(backing).mean[0] < 100


def _challenge_again_visible(img):
    """True if the gold 'Challenge Again' button (bottom centre) is showing."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    n = 0
    for y in range(int(866 * sy), int(914 * sy)):
        for x in range(int(845 * sx), int(1065 * sx)):
            r, g, b = px[x, y]
            if r > 225 and g > 160 and b < 90:
                n += 1
    return n >= 3000 * sx * sy


def _sig_diff(img, box, size, ref):
    """Average grey-level difference between a coarse thumbnail of img[box] and a stored reference (0 = same)."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    crop = img.crop((int(box[0] * sx), int(box[1] * sy), int(box[2] * sx), int(box[3] * sy)))
    px = list(crop.resize(size, Image.BOX).convert("L").getdata())
    return sum(abs(a - b) for a, b in zip(px, ref)) / len(ref)


def _victory_visible(img):
    """True if the big orange 'Victory' title is on screen."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    n = 0
    for y in range(int(80 * sy), int(330 * sy), 2):
        for x in range(int(620 * sx), int(1300 * sx), 2):
            r, g, b = px[x, y]
            if r > 235 and 70 < g < 215 and b < 70:
                n += 1
    return n * 4 >= 12000 * sx * sy


def _weekly_state(cands, prev):
    """Which Weekly Assault screen is this?  Returns (state, thumbnail) with state one of:
    popup | fight | victory | lose | tap (first screen / Set Lineup: press the round button) | wait (not sure: touch nothing)"""
    from PIL import ImageChops, ImageStat
    thumb = cands[0].convert("L").resize((96, 54))
    moving = prev is not None and ImageStat.Stat(ImageChops.difference(thumb, prev)).mean[0] >= WEEKLY_MOTION
    if any(_offer_x_visible(c) for c in cands):
        return "popup", thumb
    if any(_application_list_visible(c) or _big_dialog_visible(c) for c in cands):
        return "dialog", thumb                                 # stray tap opened Application List / Player Info -> close it
    if any(_beast_popup_visible(c) and _dialog_is_short(c) for c in cands):
        return "disband", thumb                                # stray tap opened "Disband the team?" -> Cancel
    if any(_battle_ui_visible(c) for c in cands):
        return ("fight" if moving else "wait"), thumb          # live fight -> tap the heroes
    if any(_victory_visible(c) for c in cands):
        return "victory", thumb                                # round cleared -> next arrow
    if any(_challenge_again_visible(c) for c in cands):
        return "lose", thumb                                   # Stage Failed -> click out
    if any(_sig_diff(c, (0, 0, 1920, 1080), (32, 18), _LINEUP_SCREEN_REF) <= 28 for c in cands):
        return "tap", thumb                                    # Set Lineup -> Confirm
    if any(_sig_diff(c, (0, 250, 520, 1000), (20, 30), _WEEKLY_SCREEN_REF) <= 22 for c in cands):
        return "tap", thumb                                    # Weekly Assault screen -> Challenge
    return "wait", thumb                                       # VS / fight intro / anything else: touch nothing


def _count(img, box, cond):
    """Count pixels of img inside box (1920x1080 coordinates) where cond(r, g, b) is true."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    n = 0
    for y in range(int(box[1] * sy), int(box[3] * sy)):
        for x in range(int(box[0] * sx), int(box[2] * sx)):
            if cond(*px[x, y]):
                n += 1
    return n / (sx * sy)


def _dialog_is_short(img):
    """On a Friendly Reminder dialog: True if its message is one short line ('Disband the team?'), False for the longer
    multi-line ones (spiritual beast / Tailed Beast / Lost Tower reminders)."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    x0 = y0 = 10**9
    x1 = y1 = -1
    n = 0
    for y in range(int(440 * sy), int(590 * sy)):
        for x in range(int(650 * sx), int(1270 * sx)):
            r, g, b = px[x, y]
            if r < 135 and g < 115 and b < 115:
                n += 1
                x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
    if n < 300:
        return False
    return (x1 - x0) / sx <= 380 and (y1 - y0) / sy <= 40


def _beast_popup_visible(img):
    """The 'Friendly Reminder' dialog (Tailed Beast slots free): beige body, navy title bar, red Cancel + gold Confirm."""
    return (_count(img, (640, 380, 1280, 640), lambda r, g, b: 200 < r < 250 and 185 < g < 240 and 150 < b < 215 and r > g > b) >= 60000
            and _count(img, (640, 290, 1180, 340), lambda r, g, b: r < 70 and g < 80 and 70 < b < 150) >= 8000
            and _count(img, (758, 700, 898, 750), lambda r, g, b: r > 225 and 55 < g < 135 and b < 95) >= 1500
            and _count(img, (1023, 700, 1163, 750), lambda r, g, b: r > 230 and g > 170 and b < 90) >= 2500)


def _prebattle_visible(img):
    """Pre-Battle Preparation screen: its two-line title (the second line 'Preparation' is what other menus lack)."""
    return _count(img, (110, 55, 380, 100),
                  lambda r, g, b: (r > 235 and g > 180 and b < 150) or (r > 225 and g > 225 and b > 200)) >= 1200


def _beast_missing(img):
    """Tailed Beast icon is the orange fox (nothing selected) instead of the white beast."""
    return (_count(img, (875, 940, 945, 1010), lambda r, g, b: r > 200 and 90 < g < 190 and b < 120) >= 800
            and _count(img, (875, 940, 945, 1010), lambda r, g, b: r > 215 and g > 215 and b > 215) < 600)


def _gear_buttons(img):
    """Centres (x, y) of the gold 'Gear' buttons on the right side of the Tailed Beast Training list."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    x0, x1 = int(1300 * sx), int(1900 * sx)
    rows = []
    for y in range(int(100 * sy), int(1060 * sy)):
        xs = [x for x in range(x0, x1, 2) if px[x, y][0] > 235 and px[x, y][1] > 170 and px[x, y][2] < 90]
        rows.append((y, xs))
    buttons, cur = [], []
    for y, xs in rows + [(0, [])]:
        if len(xs) > 20:
            cur.append((y, xs))
        elif cur:
            if len(cur) >= 45 * sy:                       # a full-height button, not a clipped one
                allx = [x for _, xs_ in cur for x in xs_]
                buttons.append((int(sum(allx) / len(allx) / sx), int((cur[0][0] + cur[-1][0]) / 2 / sy)))
            cur = []
    return buttons


def _white_beast_at(img, cx, cy):
    """How 'white-grey' the round icon around (cx, cy) is (the Bubble Technique beast is white; others are not)."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    r, n, hit = int(46 * sx), 0, 0
    for dy in range(-r, r + 1, 3):
        for dx in range(-r, r + 1, 3):
            if dx * dx + dy * dy > r * r:
                continue
            x, y = int(cx * sx) + dx, int(cy * sy) + dy
            if not (0 <= x < w and 0 <= y < h):
                continue
            rr, gg, bb = px[x, y]
            n += 1
            if min(rr, gg, bb) > 175 and abs(rr - bb) < 22:
                hit += 1
    return hit / n if n else 0


def _bubble_gear(img):
    """(x, y) of the Gear button on the Bubble Technique row, or None if that row is not on screen."""
    for gx, gy in _gear_buttons(img):
        for x in range(gx - 1450, gx - 1150, 12):
            if x > 60 and _white_beast_at(img, x, gy + 4) >= 0.68:
                return gx, gy
    return None


def _dialog_close_xy(img, gx):
    """The X of the Tailed Beast Training dialog: right of the Gear column, at the height of the navy title bar."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    ys = []
    for y in range(int(40 * sy), int(400 * sy), 2):
        n = sum(1 for x in range(int(300 * sx), int(1500 * sx), 6)
                if px[x, y][0] < 70 and px[x, y][1] < 80 and 70 < px[x, y][2] < 150)
        if n > 60:
            ys.append(y)
    y = int(sum(ys) / len(ys) / sy) if ys else 125
    return gx + 118, y


def select_bubble_beast():
    """Pre-Battle -> Tailed Beast Training -> (scroll) -> Gear on Bubble Technique -> close. True if a beast is now selected."""
    log("Selecting Tailed Beast: Bubble Technique")
    _act("select_bubble_beast.tap_beast_button", tap, BEAST_BUTTON, 2.5)
    found, shown_gx = None, None
    for attempt in range(6):
        img = screenshot()
        if img is None:
            return False
        btns = _gear_buttons(img)
        if not btns:
            log("Tailed Beast Training list did not open")
            break
        shown_gx = btns[0][0]
        found = _bubble_gear(img)
        if found:
            break
        log("Bubble Technique not in view - scrolling")
        x1, y1, x2, y2 = BEAST_SWIPE
        (x1, y1), (x2, y2) = _sc(x1, y1), _sc(x2, y2)
        _act("select_bubble_beast.swipe", adb, "shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), "900")
        _act("select_bubble_beast.wait", time.sleep, 1.5)
    if found:
        _act("select_bubble_beast.tap_found", tap, found, 2)
    img = screenshot()
    if img is not None and shown_gx is not None and _gear_buttons(img):          # dialog still open -> close with its X
        _act("select_bubble_beast.tap_found_2", tap, _dialog_close_xy(img, shown_gx), 2)
    img = screenshot()
    ok = img is not None and any(_prebattle_visible(c) and not _beast_missing(c)
                                 for c in ([img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]))
    log("Tailed Beast selected" if ok else "Tailed Beast selection did not work - saved bot_beast.png")
    if not ok and img is not None:
        try:
            img.save(os.path.join(PICTURES, "bot_beast.png"))
        except Exception:
            pass
    return ok


def beast_guard():
    """True if the script must NOT click now: the beast pop-up is up (Cancel it) or Pre-Battle has no beast selected."""
    if Image is None:
        return False
    img = screenshot()
    if img is None:
        return False
    cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
    if any(_beast_popup_visible(c) for c in cands):
        log("Friendly Reminder (no Tailed Beast) -> Cancel, battle NOT started")
        _act("beast_guard.tap_beast_cancel", tap, BEAST_CANCEL, 2)
        return True
    if any(_prebattle_visible(c) and _beast_missing(c) for c in cands):
        if AUTO_SELECT_BEAST and getattr(beast_guard, "tries", 0) < 3:
            beast_guard.tries = getattr(beast_guard, "tries", 0) + 1
            if select_bubble_beast():
                beast_guard.tries = 0
            return True                     # hold this round; the next check sees the beast and resumes clicking
        if not getattr(beast_guard, "warned", False):
            log("Tailed Beast not selected on Pre-Battle - holding, NOT pressing Challenge (select a beast to continue)")
            try:
                img.save(os.path.join(PICTURES, "bot_beast.png"))
            except Exception:
                pass
            beast_guard.warned = True
        return True
    beast_guard.warned = False
    beast_guard.tries = 0
    return False


def wait_for_beast(max_wait=1800):
    """Before pressing Challenge on Pre-Battle: wait until a Tailed Beast is selected."""
    end, last = time.time() + max_wait, 0
    while time.time() < end and beast_guard():
        if time.time() - last > 300:
            log("Still waiting for a Tailed Beast to be selected...")
            last = time.time()
        time.sleep(3)


def _application_list_visible(img):
    """The 'Application List' dialog (opened by a stray tap on its button): navy title bar + red Refuse + gold Agree buttons."""
    return (_count(img, (280, 95, 1500, 150), lambda r, g, b: r < 70 and g < 80 and 70 < b < 150) >= 40000
            and _count(img, (1129, 250, 1346, 330), lambda r, g, b: r > 170 and g < 110 and b < 120 and r > g + 70) >= 4000
            and _count(img, (1440, 250, 1660, 330), lambda r, g, b: r > 235 and g > 170 and b < 90) >= 3000)


class HeroTapper(threading.Thread):
    """Taps the hero cards in order, one at a time, and stops the moment stop() is called (a tap that is already
    on its way may still land). Blood Clash runs this in the background while the main loop keeps watching the
    screen, so the taps end as soon as the fight does instead of running on into the Stage Failed / Victory screen."""

    def __init__(self, points, speed=1.0):
        super().__init__(daemon=True)
        self.points, self.speed, self._halt = points, speed, threading.Event()

    def run(self):
        i = 0
        while not self._halt.is_set():
            if not self.points:
                return
            x, y = self.points[i % len(self.points)]
            _press(x + random.randint(-6, 6), y + random.randint(-6, 6), random.randint(50, 90))
            i += 1
            self._halt.wait(0.15 * self.speed * random.uniform(0.85, 1.25))

    def stop(self):
        self._halt.set()
        self.join(timeout=1.5)


def _losttower_visible(img):
    """The Lost Tower screen: its teal 'Solo Mode' tab and gold 'Team Mode' tab, side by side at the top right."""
    return (_count(img, (1307, 117, 1570, 201), lambda r, g, b: r < 110 and 100 < g < 190 and 90 < b < 170 and g > r + 30) >= 6000
            and _count(img, (1597, 117, 1860, 201), lambda r, g, b: r > 215 and 140 < g < 205 and b < 100) >= 6000)


def _congrats_visible(img):
    """The 'Congratulations!' reward screen: a wide brown-gold banner across the screen plus the cream title above it."""
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    px = img.load()
    n = hit = 0
    for y in range(int(320 * sy), int(760 * sy), 4):
        for x in range(int(150 * sx), int(1770 * sx), 4):
            r, g, b = px[x, y]
            n += 1
            if 90 < r < 205 and 40 < g < 160 and 20 < b < 100 and r > g + 25 and g > b + 5:
                hit += 1
    if not n or hit / n < 0.38:
        return False
    return _count(img, (720, 120, 1200, 230), lambda r, g, b: r > 235 and g > 215 and b > 140) >= 1200


def _skip_visible(img):
    """The 4th round button 'Skip' beside Pause / Speed Up / Auto: its short cream label, nothing beside it
    (the longer 'Background Battle' label of other modes is not mistaken for it), and the white >> icon."""
    cream = lambda r, g, b: r > 230 and g > 212 and 140 < b < 235
    if not (_count(img, (438, 938, 484, 974), cream) >= 70
            and _count(img, (390, 938, 436, 974), cream) <= 25
            and _count(img, (486, 938, 532, 974), cream) <= 25
            and _count(img, (432, 866, 490, 926), lambda r, g, b: min(r, g, b) > 210) >= 120):
        return False
    w, h = img.size
    sx, sy = w / 1920, h / 1080
    ring = img.crop((int(432 * sx), int(862 * sy), int(492 * sx), int(932 * sy))).convert("L")
    return sum(1 for v in ring.getdata() if v < 70) / (ring.width * ring.height) >= 0.4


def _tw_main_visible(img):
    """Tsukuyomi World main screen: three big blue Challenge buttons in a row."""
    navy = lambda r, g, b: b > r + 40 and b > 90 and r < 95 and g < 130
    return all(_count(img, (x - 85, 758, x + 85, 928), navy) >= 5000 for x in (598, 990, 1382))


def _tw_select_visible(img):
    """Select Bonus screen: three gold 'Select' buttons in a row."""
    gold = lambda r, g, b: r > 235 and g > 170 and b < 90
    return all(_count(img, (x - 110, TW_SELECT_Y - 38, x + 110, TW_SELECT_Y + 38), gold) >= 5000 for x in TW_SELECT_X)


def _big_dialog_visible(img):
    """Any of the big full-size dialogs that a stray tap can open (Application List, Player Info ...): they share one frame,
    a navy title bar across the top with the X at the top right (APPLICATION_X)."""
    return _count(img, (300, 100, 1500, 150), lambda r, g, b: r < 70 and g < 80 and 70 < b < 150) >= 0.9 * 1200 * 50


def _round_button_visible(img):
    """The big dark-blue round Challenge / Confirm button at the bottom right."""
    return _count(img, (1660, 850, 1860, 1040), lambda r, g, b: b > r + 40 and b > 90 and r < 95 and g < 130) >= 2500


def _blood_state(cands, prev):
    """Which Blood Clash screen is this?  Returns (state, thumbnail), state one of:
    dialog | disband | beastdlg | fight | victory | lose | button (Challenge / Confirm) | wait (not sure: touch nothing)"""
    from PIL import ImageChops, ImageStat
    thumb = cands[0].convert("L").resize((96, 54))
    moving = prev is not None and ImageStat.Stat(ImageChops.difference(thumb, prev)).mean[0] >= WEEKLY_MOTION
    if any(_application_list_visible(c) or _big_dialog_visible(c) for c in cands):
        return "dialog", thumb                          # Application List / Player Info opened by a stray tap -> close with its X
    if any(_beast_popup_visible(c) for c in cands):     # a Friendly Reminder dialog
        return ("disband" if any(_beast_popup_visible(c) and _dialog_is_short(c) for c in cands) else "beastdlg"), thumb
    if any(_battle_ui_visible(c) for c in cands):
        return ("fight" if moving else "wait"), thumb
    if any(_victory_visible(c) for c in cands):
        return "victory", thumb
    if any(_challenge_again_visible(c) for c in cands):
        return "lose", thumb
    if any(_round_button_visible(c) for c in cands):
        return "button", thumb
    return "wait", thumb


_OCR_PS1 = r"""
param([string]$Path)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics, ContentType = WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
Function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Path)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US'))
if ($null -eq $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
foreach ($line in $result.Lines) {
    $minX = [double]::MaxValue; $minY = [double]::MaxValue; $maxX = 0; $maxY = 0
    foreach ($w in $line.Words) {
        $r = $w.BoundingRect
        if ($r.X -lt $minX) { $minX = $r.X }
        if ($r.Y -lt $minY) { $minY = $r.Y }
        if (($r.X + $r.Width) -gt $maxX) { $maxX = $r.X + $r.Width }
        if (($r.Y + $r.Height) -gt $maxY) { $maxY = $r.Y + $r.Height }
    }
    Write-Output ("{0}`t{1}`t{2}`t{3}`t{4}" -f [int]$minX, [int]$minY, [int]($maxX - $minX), [int]($maxY - $minY), $line.Text)
}
"""


_OCR_SERVER_PS1 = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics, ContentType = WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$asTask = $asTaskGeneric.MakeGenericMethod([Windows.Media.Ocr.OcrResult])
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US'))
if ($null -eq $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
while ($null -ne ($Path = [Console]::In.ReadLine())) {
 $out = New-Object System.Text.StringBuilder
 $state = '<<END>>'
 try {
  $p = $Path.Split('|')
  $bytes = [System.IO.File]::ReadAllBytes($p[0])
  $buffer = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($bytes)
  $bitmap = [Windows.Graphics.Imaging.SoftwareBitmap]::CreateCopyFromBuffer($buffer, [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8, [int]$p[1], [int]$p[2])
  $task = $asTask.Invoke($null, @($engine.RecognizeAsync($bitmap)))
  $null = $task.Wait(-1)
  foreach ($line in $task.Result.Lines) {
    $minX = [double]::MaxValue; $minY = [double]::MaxValue; $maxX = 0; $maxY = 0
    foreach ($w in $line.Words) {
        $r = $w.BoundingRect
        if ($r.X -lt $minX) { $minX = $r.X }
        if ($r.Y -lt $minY) { $minY = $r.Y }
        if (($r.X + $r.Width) -gt $maxX) { $maxX = $r.X + $r.Width }
        if (($r.Y + $r.Height) -gt $maxY) { $maxY = $r.Y + $r.Height }
    }
    $null = $out.AppendLine(("{0}`t{1}`t{2}`t{3}`t{4}" -f [int]$minX, [int]$minY, [int]($maxX - $minX), [int]($maxY - $minY), $line.Text))
  }
 } catch { $state = '<<FAIL>>' }
 [Console]::Out.Write($out.ToString()); [Console]::Out.WriteLine($state); [Console]::Out.Flush()
}
"""
OCR_READERS = 6                     # text readers that work side by side
_OCR_POOL = queue.LifoQueue()       # the idle ones: (process, its picture file)
_OCR_LOCK = threading.Lock()
_OCR_STATE = {"made": 0}
_OCR_CACHE = {}                     # pictures read last: the same picture is not read twice
_OCR_THREADS = ThreadPoolExecutor(OCR_READERS)


def _ocr_reader():
    """An idle text reader (a PowerShell that stays open); starts one while there are fewer than OCR_READERS."""
    import tempfile
    try:
        return _OCR_POOL.get_nowait()
    except queue.Empty:
        pass
    with _OCR_LOCK:
        make = _OCR_STATE["made"] < OCR_READERS
        if make:
            _OCR_STATE["made"] += 1
            i = _OCR_STATE["n"] = _OCR_STATE.get("n", 0) + 1
    if not make:
        return _OCR_POOL.get(timeout=30)
    try:
        base = os.path.join(tempfile.gettempdir(), f"bot_ocr_{os.getpid()}")
        if i == 1 or not os.path.exists(base + ".ps1"):
            with open(f"{base}_{i}.tmp", "w", encoding="utf-8") as f:
                f.write(_OCR_SERVER_PS1)
            try:
                os.replace(f"{base}_{i}.tmp", base + ".ps1")
            except OSError:                         # another reader is just starting from it: same contents
                pass
        proc = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", base + ".ps1"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        atexit.register(_ocr_drop, proc, f"{base}_{i}.raw", base + ".ps1")
        return proc, f"{base}_{i}.raw"
    except Exception:
        with _OCR_LOCK:
            _OCR_STATE["made"] -= 1
        raise


def _ocr_drop(proc, *files):
    """End one reader and remove its files."""
    try:
        proc.kill()
        proc.wait(2)
    except Exception:
        pass
    for f in files:
        try:
            os.remove(f)
        except OSError:
            pass


def _ocr_server(img):
    """Windows OCR through one of the open readers. None if that did not work (the caller then uses the slow way)."""
    proc, path = _ocr_reader()
    out, ok = [], False
    try:
        with open(path, "wb") as f:
            f.write(img.convert("RGBA").tobytes("raw", "BGRA"))
        proc.stdin.write(f"{path}|{img.width}|{img.height}\n".encode("utf-8"))
        proc.stdin.flush()
        while True:
            raw = proc.stdout.readline()
            if not raw:
                return None
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if line in ("<<END>>", "<<FAIL>>"):
                ok = True
                return out if line == "<<END>>" else None
            parts = line.split("\t", 4)
            if len(parts) == 5:
                try:
                    out.append({"x": int(parts[0]), "y": int(parts[1]), "w": int(parts[2]), "h": int(parts[3]), "text": parts[4]})
                except ValueError:
                    pass
    finally:
        if ok:
            _OCR_POOL.put((proc, path))
        else:                                       # broken off in the middle: its next answer could belong to this picture
            _ocr_drop(proc, path)
            with _OCR_LOCK:
                _OCR_STATE["made"] -= 1


def _ocr_many(imgs):
    """ocr_lines of several pictures at the same time, answers in the same order."""
    if len(imgs) < 2:
        return [ocr_lines(i) for i in imgs]
    return list(_OCR_THREADS.map(ocr_lines, imgs))


def ocr_lines(img):
    """Read the text on a screenshot. Returns [{'text', 'x', 'y', 'w', 'h'}] in 1920x1080 coordinates.
    Uses rapidocr if it is installed (pip install rapidocr-onnxruntime), otherwise the OCR built into Windows."""
    img = img.convert("RGB")
    if img.size != (1920, 1080):
        img = img.resize((1920, 1080))
    try:
        if getattr(ocr_lines, "windows", False):
            raise ImportError
        from rapidocr_onnxruntime import RapidOCR
        if not hasattr(ocr_lines, "engine"):
            ocr_lines.engine = RapidOCR()
        import numpy as np
        res, _ = ocr_lines.engine(np.asarray(img)[:, :, ::-1])
        out = []
        for box, text, _conf in (res or []):
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            out.append({"text": text, "x": int(min(xs)), "y": int(min(ys)), "w": int(max(xs) - min(xs)), "h": int(max(ys) - min(ys))})
        return out
    except ImportError:
        ocr_lines.windows = True
    key = hashlib.blake2b(img.tobytes(), digest_size=16).digest()
    if key in _OCR_CACHE:
        return [dict(l) for l in _OCR_CACHE[key]]
    for _ in range(2):
        try:
            fast = _ocr_server(img)                 # readers that stay open: much faster than starting one each time
        except Exception:
            fast = None
        if fast is not None:
            while len(_OCR_CACHE) >= 30:
                _OCR_CACHE.pop(next(iter(_OCR_CACHE)), None)
            _OCR_CACHE[key] = [dict(l) for l in fast]
            return fast
    import tempfile
    folder = tempfile.gettempdir()
    ps1, png = os.path.join(folder, f"bot_ocr_{os.getpid()}_{threading.get_ident()}.ps1"), os.path.join(folder, f"bot_ocr_{os.getpid()}_{threading.get_ident()}.png")
    with open(ps1, "w", encoding="utf-8") as f:
        f.write(_OCR_PS1)
    img.save(png)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1, png],
                       capture_output=True, creationflags=NO_WINDOW, timeout=60)           # raw bytes: decoded below so odd characters can't crash it
    stdout = (r.stdout or b"").decode("utf-8", errors="replace")
    stderr = (r.stderr or b"").decode("utf-8", errors="replace")
    out = []
    for line in stdout.splitlines():
        parts = line.split("\t", 4)
        if len(parts) == 5:
            try:
                out.append({"x": int(parts[0]), "y": int(parts[1]), "w": int(parts[2]), "h": int(parts[3]), "text": parts[4]})
            except ValueError:
                pass
    if not out and stderr.strip():
        log("Windows OCR said: " + stderr.strip()[:300])
    return out


def _norm(text):
    """Lower-case, no spaces/punctuation, and 'l' / '|' read as 'i' (OCR often swaps them: lzanagi = Izanagi).
    Digits are left alone so '+12%' stays 12."""
    return re.sub(r"[^a-z0-9+%]", "", text.lower().replace("|", "i").replace("l", "i"))


def bonus_read(img):
    """Read the Select Bonus screen. Returns (options, used) - options = normalised text of the 3 cards, used = refreshes used (or None)."""
    lines = ocr_lines(img)
    cols = [(430, 800), (810, 1170), (1180, 1550)]
    options = []
    for x0, x1 in cols:
        texts = sorted((l for l in lines if x0 <= l["x"] + l["w"] / 2 <= x1 and 480 <= l["y"] + l["h"] / 2 <= 840), key=lambda l: (l["y"], l["x"]))
        options.append(" ".join(l["text"] for l in texts))
    used = None
    for l in lines:
        if "refresh" in l["text"].lower() and "attempt" in l["text"].lower():
            m = re.search(r"(\d+)\s*/\s*(\d+)", l["text"])
            if m:
                used = int(m.group(1))
    return options, used


def bonus_decide(options, used):
    """Decide what to do on a Select Bonus screen. Returns ('select', index, why) or ('refresh', None, why)."""
    norm = [_norm(o) for o in options]
    special = any(k in n for n in norm for k in ("ninjutsu", "genjutsu", "taijutsu", "bonusninja"))
    can_refresh = (used if used is not None else 0) < TW_MAX_REFRESH
    if special:
        for key, name in [(k, {"sagemode": "Ninjutsu [Sage Mode]", "izanagi": "Genjutsu [Izanagi]"}[k]) for k in TW_SPECIAL]:
            for i, n in enumerate(norm):
                if key in n:
                    return "select", i, f"special reward: {name}"
        if can_refresh:
            return "refresh", None, "special reward: no Sage Mode / Izanagi yet"
        scrolls = [i for i, n in enumerate(norm) if "bonusninja" not in n] or [0, 1, 2]
        return "select", random.choice(scrolls), "special reward: out of refreshes, picking one at random"
    for want in TW_WANTED:
        for i, n in enumerate(norm):
            if want in n:
                return "select", i, f"has a {want.title()} bonus"
    if can_refresh:
        return "refresh", None, f"no {' / '.join(w.title() for w in TW_WANTED)} bonus yet"
    best, best_atk = 0, -1
    for i, n in enumerate(norm):
        m = re.search(r"atk\+?(\d+)", n)
        atk = int(m.group(1)) if m else 0
        if atk > best_atk:
            best, best_atk = i, atk
    return "select", best, f"out of refreshes, highest ATK (+{max(best_atk, 0)}%)"


def offer_visible():
    """True/False if the pop-up is showing, None if no screenshot could be taken."""
    if Image is None:
        return None
    img = screenshot()
    if img is None:
        return None
    cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
    return any(_offer_x_visible(c) for c in cands)


def close_offer_popup():
    """Close the special-offer pop-up with its X - but only if it is really showing. Returns True if closed."""
    if Image is None:
        return False
    img = screenshot()
    if img is None:
        return False
    cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
    if not any(_offer_x_visible(c) for c in cands):
        return False
    log("Special offer pop-up found - closing it")
    tap(OFFER_X, 2)
    return True


def open_pause_menu():
    """Tap pause and make sure the menu really opened; if not, try again."""
    for attempt in range(1, 5):
        _act("open_pause_menu.tap_pause", tap, PAUSE, 1.5)
        opened = pause_menu_open()
        if opened is None:
            return                      # can't check (pillow not installed) - carry on like before
        if opened:
            return
        log(f"Pause menu did not open (try {attempt}) - trying again")
        if _act("open_pause_menu.close_offer", close_offer_popup):          # a pop-up on top is why pause did nothing
            continue
        _act("open_pause_menu.tap_clear_screen_tap", tap, CLEAR_SCREEN_TAP, 6)        # Stage Failed -> 'Challenge Again'; Victory -> dismiss; battle -> nothing
    log("Pause menu still not open - continuing anyway")


def app_stop():
    log("Auto Clicker: stop")
    tap(APP_PLAY_STOP, 1.5)


def app_start():
    log("Auto Clicker: start")
    tap(APP_PLAY_STOP, 1.5)


def app_select_config(name, order):
    """gear -> config button -> pick the config in the list (list order = order in the config file)."""
    log(f"Auto Clicker: selecting '{name}'")
    idx = order.index(name)
    tap(APP_GEAR, 1.5)
    tap(APP_CONFIG_BUTTON, 1.5)
    tap((APP_LIST_X, APP_LIST_FIRST_Y + idx * APP_LIST_STEP), 1.5)


def world_boss_routine(configs, seconds, order):
    if USE_AUTOCLICKER_APP:
        app_stop()
    leave_tower_to_home()
    home_to_leaf_defense()
    log(f"Running '{BOSS_CONFIG}' for {seconds} s")
    if USE_AUTOCLICKER_APP:
        app_select_config(BOSS_CONFIG, order)
        app_start()
        time.sleep(seconds)
        app_stop()
    else:
        run_config_for(configs[BOSS_CONFIG], seconds)
    leaf_defense_to_home()
    home_to_tower_battle()
    if USE_AUTOCLICKER_APP:
        app_select_config(TOWER_CONFIG, order)
        app_start()
    log("Back on the tower")


# ------------------------------------------------------------------- DAILIES
# python bot.py daily  -> runs every step below once, starting from (and returning to) the village screen.
# Remove a name from DAILY_STEPS to skip it. Ninja Training is skipped on purpose (your request).
OLD_DAILY_STEPS = ["signin", "friends", "village", "ninjawar", "dispatch", "recruit", "exam", "renegade", "wind", "assault", "market", "ranked", "gear", "modes", "story", "tower", "event", "trials", "tasks", "badges"]   # "carnival" draws: left to you (python bot.py daily carnival)
DAILY_STEPS = ["recharge", "benefits", "cumrecharge", "trials2", "value", "autoplay", "quickauto", "stage", "tasks2", "village2", "adventure2", "ranked2"]   # Jman's order (30 Dec)
ALL_STORY_HOURS = 1           # "python bot.py all": hours of story between the dailies and the tower
DAILY_DISPATCHES = 30        # Task Dispatch: keep sending tasks until Intel / free ninjas run out (cap)
DAILY_FRIEND_RECRUITS = 3     # Friendship Recruitment x1 presses (10 friendship points each)
DAILY_EXAM_FIGHTS = 1         # Mid-Ninja Exam free challenges
DAILY_RENEGADE_FIGHTS = 3    # Renegade Challenge attempts
DAILY_FIGHT_SECONDS = 40      # how long the Ninja's Path / Cultivation Trip fight runs before leaving it
D_BENEFITS = (1365, 150)      # village icons used by the dailies (1920x1080)
D_EVENT = (1190, 275)         # the event icon in the top row that holds the Ninjutsu Pass (Garden Carnival right now)
D_FRIENDS = (815, 1030)
D_TASKS = (1185, 960)
D_GREAT_WAR = (470, 860)
D_ARENA = (480, 510)
D_RECRUIT = (830, 690)
D_VILLAGE = (830, 400)
D_STORY = (1770, 870)
D_FIGHT_BUTTON = (459, 890)   # 4th round button in a fight: Skip, or Background Battle in Ninja's Path
D_BLANK = (960, 1000)        # blank spot that closes "Congratulations!" / "Tap anywhere blank to exit"


_DAILY_STEP = ""


_SKIPPED = []                        # everything this daily run could not do, listed again at the end


def _skip(what, why):
    """Log 'SKIPPED: what (why)', remember it for the summary, and save the screen + the text read on it."""
    line = f"{what} ({why})"
    _SKIPPED.append(f"{_DAILY_STEP}: {line}")
    log(f"SKIPPED: {line}")
    img = screenshot()
    if img is None:
        return
    name = "bot_stuck_" + re.sub(r"[^a-z0-9]+", "_", f"{_DAILY_STEP} {what}".lower()).strip("_")[:60] + ".png"
    try:
        img.save(os.path.join(PICTURES, name))
        text = " | ".join(l["text"] for l in sorted(_read_all(img), key=lambda l: (l["y"], l["x"])))
        log(f"  saved {name}. Read: {text[:700]}")
    except Exception as e:
        log(f"  could not save or read the screen: {e}")


def _summary():
    """End of a daily run: which parts ran, which did not, and everything that was skipped."""
    parts = BLUEPRINT_STEPS
    ran = [x for x in DAILY_STEPS]
    left = [x for x in parts if x not in ran]
    log("Parts run: " + ", ".join(ran) + (f". NOT run this time: {', '.join(left)}" if left else ""))
    if _SKIPPED:
        log(f"NOT EVERYTHING WAS DONE - {len(_SKIPPED)} thing(s) skipped:")
        for x in _SKIPPED:
            log(f"  SKIPPED {x}")
    else:
        log("Nothing was skipped in these parts")


def _stuck(name, msg):
    """Log a problem and save the screen as bot_stuck_<name>.png, so it can be sent in later and fixed."""
    _SKIPPED.append(f"{_DAILY_STEP}: {msg}")
    log(f"{msg} - saved bot_stuck_{name}.png")
    img = screenshot()
    if img is not None:
        try:
            img.save(os.path.join(PICTURES, f"bot_stuck_{name}.png"))
        except Exception:
            pass


def _key_back(wait=1.2):
    if H.back(wait):
        return
    adb("shell", "input", "keyevent", "4")      # Android back = the game's back arrow / closes a dialog
    _settle(wait)


def _read():
    for _ in range(3):
        img = screenshot()
        if img is None:
            return None, []
        try:
            lines = ocr_lines(img)
        except Exception as e:
            log(f"OCR failed: {e}")
            return img, []
        if _find(lines, "low power mode") or _find(lines, "turn off low power"):
            log("Low Power Mode overlay - tapping it away")
            tap((960, 540), 1)                      # "Tap anywhere to turn off low power mode"
            continue
        return img, lines
    return img, lines


def _pause_menu_text(lines):
    """Battle pause menu read by its labels (it now has 4 icons: Exit / Start Over / Continue / Background Battle)."""
    return _find(lines, "Start Over") is not None and _find(lines, "Continue") is not None


def _find(lines, word, box=(0, 0, 1920, 1080)):
    """First OCR line whose text contains `word` (case/space/punctuation ignored) inside box (x0, y0, x1, y1)."""
    w = _norm(word)
    for l in lines:
        if w in _norm(l["text"]) and box[0] <= l["x"] <= box[2] and box[1] <= l["y"] <= box[3]:
            return l
    return None


def _has(lines, *words):
    return all(_find(lines, w) for w in words)


def _tap_line(l, dy=0, wait=1.2):
    if _bare_price(l["text"]):
        log(f"Not pressed, it looks like a real-money price: {l['text']}")
        if _GUARD["on"]:
            raise _StopTask("the button is only a price, so it counts as real money")
        return
    tap((l["x"] + l["w"] // 2, l["y"] + l["h"] // 2 + dy), wait)


def _is_gold(img, x, y):
    """True if the button around (x, y) is the gold 'can do it' colour (grey = locked / needs a purchase)."""
    n = _count(img, (x - 40, y - 12, x + 40, y + 12), lambda r, g, b: r > 200 and g > 140 and b < 120)
    return n > 600


def _red_badges(img):
    """Centres (1920x1080) of the round red '!' badges: a red disc with a white mark in the middle."""
    s = img.resize((960, 540))
    px = s.load()
    W, H = s.size
    red = [[False] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            r, g, b = px[x, y]
            red[y][x] = r > 190 and g < 70 and b < 70
    seen, out = [[False] * W for _ in range(H)], []
    for y in range(H):
        for x in range(W):
            if not red[y][x] or seen[y][x]:
                continue
            stack, pts = [(x, y)], []
            seen[y][x] = True
            while stack:
                cx, cy = stack.pop()
                pts.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < W and 0 <= ny < H and red[ny][nx] and not seen[ny][nx]:
                        seen[ny][nx] = True
                        stack.append((nx, ny))
            if not 40 <= len(pts) <= 600:
                continue
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            w, h = x1 - x0 + 1, y1 - y0 + 1
            if not (8 <= w <= 26 and 8 <= h <= 26 and 0.7 < w / h < 1.4):
                continue
            mx = (x0 + x1) // 2
            white = sum(1 for yy in range(y0, y1 + 1) for xx in range(mx - 2, mx + 3) if min(px[xx, yy]) > 200)
            if white >= 3:
                out.append((mx * 2, (y0 + y1)))
    return out


def _offer_popup(lines):
    """A pop-up in the middle of the screen showing a real-money price (e.g. 'Rs 2,800', '$4.99')."""
    for l in lines:
        if 600 <= l["x"] <= 1400 and 550 <= l["y"] <= 900 and re.search(r"(Rs|₹|\$|USD|PKR)\s*[\d,.]+", l["text"]):
            return True
    return _find(lines, "Total Rewards", (700, 200, 1400, 340)) is not None and _find(lines, "Instant Rewards") is None


def _dismiss(times=3):
    """Close 'Congratulations!' / 'Tap anywhere blank to exit' screens (only when they are really showing)."""
    seen = False
    for i in range(times + 1):
        img, lines = _read()
        if _find(lines, "Congratulations") or _find(lines, "Tap anywhere blank") or (img is not None and _congrats_visible(img)):
            tap(D_BLANK, 1)
            seen = True
        elif _offer_popup(lines):
            log("Offer pop-up (price) - closing it")
            _key_back(1)                            # Android back closes it without buying
            seen = True
        elif seen or i > 0:
            return
        else:
            time.sleep(0.5)                         # the reward screen can take a moment to appear: one more look


# Village labels and where OCR reads them (single words: OCR often garbles the other half of a label)
_HOME_LABELS = {"Cultivation": (1290, 727), "Training": (1485, 622), "Adventure": (260, 648), "Assembly": (1000, 605),
                "Recruitment": (833, 740), "Benefits": (1303, 181), "Autoplay": (283, 948), "Ninja Village": (830, 420)}


def _home_score(lines):
    n = 0
    for w, (x, y) in _HOME_LABELS.items():
        if _find(lines, w, (x - 250, y - 60, x + 200, y + 60)):
            n += 1
    return n


def _at_home(lines):
    """Village screen: at least 3 of its building labels are read at their usual places."""
    return _home_score(lines) >= 3


def _back_arrow_visible(img):
    """The yellow back arrow at the top-left of menus (the village / Great Ninja War map have the avatar there instead)."""
    return _count(img, (10, 10, 95, 85), lambda r, g, b: r > 220 and 150 < g < 235 and b < 90) > 300


VILLAGE_SWITCH = (114, 285)         # screen 1 -> village: the red-roofed building under the avatar (Jman's red circle)


_BUILDINGS = ("Cultivation", "Training", "Adventure", "Assembly", "Recruitment", "Ninja Village")   # village only


def _building_score(lines):
    """How many village BUILDING labels are read (not Benefits / Autoplay: screen 1 has those too)."""
    return sum(1 for w in _BUILDINGS
               if _find(lines, w, (_HOME_LABELS[w][0] - 250, _HOME_LABELS[w][1] - 60, _HOME_LABELS[w][0] + 200, _HOME_LABELS[w][1] + 60)))


def _field_screen(lines):
    """Screen 1: the fight view outside the village. Bottom bar (Tasks / Ninja's Path) is there, NO building label is."""
    return (_building_score(lines) == 0
            and (_find(lines, "Ninjas Path", (1400, 850, 1920, 1080)) or _find(lines, "Ninja's Path", (1400, 850, 1920, 1080)))
            and (_find(lines, "Tasks", (950, 880, 1300, 1080)) or _find(lines, "Ninja", (1250, 880, 1500, 1080))))


def _to_village(lines):
    """If this is screen 1, tap the village switch and check that the village showed up. True if it switched."""
    if not _field_screen(lines):
        return False
    time.sleep(0.8)
    if not _field_screen(_read()[1]):              # look once more: the snow theme can hide labels for a moment
        return False
    _to_village.count = getattr(_to_village, "count", 0) + 1
    if _to_village.count > 2:                       # never bounce: 2 switches per go_home at most
        return False
    log("Screen 1 (fight view) - switching to the village")
    _act("to_village.tap_village_switch", tap, VILLAGE_SWITCH, 2)
    return True


HUB_X = (1484, 200)             # closes the 'Renegade Hub - Item' window


def _hub_window(lines):
    """Is the item window of a Renegade Hub open?"""
    return _find(lines, "only choose one") is not None or (
        _find(lines, "Renegade Hub", (330, 150, 800, 230)) is not None and _find(lines, "Item", (330, 150, 800, 230)) is not None)


def go_home():
    """Back out to the village from wherever the dailies are. Closes the special-offer pop-up only when it is seen."""
    if _SPEED["on"] and time.time() - _SPEED["home"] < 6:
        return True                                 # it was just there, and nothing was pressed since
    quiet = war = 0
    _to_village.count = 0
    for attempt in range(20):
        _act("go_home.close_offer", close_offer_popup)
        img, lines = _read()
        if _find(lines, "want to exit") or _find(lines, "exit the game"):
            c = _find(lines, "Cancel")              # "Are you sure you want to exit the game?" -> Cancel, never Sure
            _act("go_home.tap_cancel", tap, (c["x"] + c["w"] // 2, c["y"] + c["h"] // 2) if c else (830, 685), 1.5)
            # Android back asks this on the village AND on screen 1 (fight view): look which one it is
            img, lines = _read()
            if _to_village(lines):
                continue
            if _field_screen(lines):                # still screen 1 after 2 switches: don't call it the village
                break
            return True                             # village (even when the snow theme hides the building labels)
        if _to_village(lines):
            continue
        if _pause_menu_text(lines):
            if _DAILY_STEP == "story":
                b = _find(lines, "Background Battle", (1000, 550, 1600, 700))
                if b:
                    _act("go_home.press_background_battle", _tap_line, b, wait=1.5)          # story keeps running in the background, we go back to the village
                    continue
            e = _find(lines, "Exit", (450, 550, 850, 700))
            _act("go_home.tap_exit", tap, (e["x"] + e["w"] // 2, e["y"] - 100) if e else (638, 510), 1.5)   # the X icon above the "Exit" label
            continue
        if _find(lines, "Continue to exit"):
            c = _find(lines, "Confirm")             # "next challenge will start from floor N. Continue to exit?" (leave fight)
            _act("go_home.tap_confirm", tap, (c["x"] + c["w"] // 2, c["y"] + c["h"] // 2) if c else (1090, 720), 1.5)
            continue
        if _at_home(lines) or H.at_home(img, lines):
            time.sleep(0.4 if _SPEED["on"] else 1)
            _SPEED["home"] = time.time()             # the first tap right after arriving is sometimes ignored (_open retries)
            return True
        if _home_score(lines) >= 2 and attempt < 2:
            time.sleep(2)                           # looks like the village but OCR read little: look again first
            continue
        if _find(lines, "Congratulations") or _find(lines, "Tap anywhere blank"):
            _act("go_home.tap_d_blank", tap, D_BLANK, 1)
        elif _hub_window(lines):
            _act("go_home.tap_hub_x", tap, HUB_X, 1)                           # Renegade Hub item window, on top of the war map: its X first
        elif img is not None and _is_pause_menu(img):
            _act("go_home.tap_exit_2", tap, EXIT, 2)
        elif img is not None and _battle_ui_visible(img):
            _act("go_home.tap_pause", tap, PAUSE, 1)                           # a fight is running: pause it (Exit comes next round)
        elif (_find(lines, "Explore", (1550, 950, 1850, 1060)) or _find(lines, "Medical", (1000, 950, 1250, 1060))
              or _find(lines, "Back", (0, 850, 700, 960))) and not _back_arrow_visible(img):
            war += 1                                  # Great Ninja War map has its own Back button
            if war % 3:
                _act("go_home.tap_found", tap, (495, 880) if war % 3 == 1 else (500, 929), 2.5)
            else:
                _act("go_home.back", _key_back, 1.5)                        # something on top of the map takes the taps
        elif _find(lines, "Player Info") or _find(lines, "Log Out"):
            _act("go_home.tap_application_x", tap, APPLICATION_X, 1)                   # Player Info dialog: close with its X (never Log Out)
        elif img is not None and attempt % 2 == 1 and _back_arrow_visible(img):
            _act("go_home.tap_back", tap, BACK, 1.5)                            # some menus (Arena) ignore Android back: yellow arrow top-left
        elif len(lines) < 3 and quiet < 4:
            quiet += 1                                # loading screen / VS splash: nothing to press yet, wait
            time.sleep(1.5)
        else:
            _act("go_home.back_2", _key_back, 1.5)                            # closes dialogs / panels too
    _stuck((_DAILY_STEP or "home") + "_home", "Could not get back to the village")
    return False


def _open(point, word, box=(0, 0, 1920, 1080), wait=1.5):
    """Tap a village icon and check (by its text) that the menu opened; one retry. Returns the OCR lines or None."""
    for _ in range(2):
        tap(point, 0.6)
        end = time.time() + wait + 4                # look until the menu shows up (usually ~1 s), no fixed wait
        while True:
            img, lines = _read()
            if _find(lines, word, box):
                return lines
            if time.time() > end:
                break
        if _home_score(lines) < 2:
            return None                             # something else opened: don't tap blindly again
    return None


def _wait_text(word, box=(0, 0, 1920, 1080), timeout=4):
    """Look at the screen until `word` shows up (checks that a tap really did what it should). Lines or None."""
    end = time.time() + timeout
    while True:
        img, lines = _read()
        if _find(lines, word, box):
            return lines
        if time.time() > end:
            return None


PAID_WORDS = ("recharge", "claimmore", "continuetoclaim", "topup", "purchase", "buynow", "usd", "pkr")
MONEY_RE = re.compile(r"(Rs\.?|₹|\$|¥|€|£|USD|PKR)\s*[\d,.]+|[\d,.]+\s*(Rs|₹|\$|¥|€|£|USD|PKR)", re.I)
_CUR = (r"(?-i:R\$|RM|Rp|HK\$|NT\$|A\$|C\$|S\$|TL|EUR|GBP|INR|IDR|PHP|MYR|SGD|THB|VND|KRW|BRL|MXN|PLN|SEK|NOK|DKK|CZK|HUF|RON|CAD|AUD|NZD|HKD|TWD|CNY|JPY"
        r"|SAR|AED|EGP|NGN|ZAR|BDT|LKR|NPR|CHF|ILS|CLP|COP|ARS|UAH|RUB|KZT|kr|Kč|zł|lei)|[₱฿₫₩₽₺₴₦₪₡₲₵₸₾]")
MONEY_RE = re.compile(MONEY_RE.pattern + rf"|(?<![A-Za-z])(?:{_CUR})\s*\d[\d,.]*|\d[\d,.]*\s*(?:{_CUR})(?![A-Za-z])", re.I)


def _bare_price(text):
    """Nothing but a price: '4.99', 'XX 500', '1,300.00 zz'. Such a button has no word that says what it does, and its currency may
    be one nobody listed, so it is taken for real money. (Prices in gems or gold are tapped through their own checks.)"""
    m = re.fullmatch(r"\W*([^\W\d_]{0,4})\W{0,2}(\d[\d.,]*)\W{0,2}([^\W\d_]{0,4})\W*", text.strip())
    if not m or m.group(1).lower() in ("day", "x", "lv", "lvl", "no") or m.group(3).lower() in ("k", "m", "b", "gems", "days"):
        return False
    return bool(m.group(1) or m.group(3) or re.search(r"[.,]\d\d$", m.group(2)))


def _is_paid(text):
    t = _norm(text).replace(" ", "")
    return any(_norm(w) in t for w in PAID_WORDS) or MONEY_RE.search(text) is not None


def _paid_screen(lines):
    """A recharge / top-up / buy screen opened (paid things are never touched)."""
    # (not the word "Recharge": the free Recharge event screens have it in their title)
    return any(_find(lines, w) for w in ("Top Up", "Top-Up", "Insufficient", "Claim More", "Spend", "Consume")) or _offer_popup(lines)


GEM_SCREENS = ("gacha", "draw", "spin", "summon", "wish", "lottery", "recruit")


def _gem_screen(lines):
    """A draw / gacha / spin screen: its badges and buttons can cost gems, so the badge sweep touches nothing there."""
    return any(_find(lines, w, (0, 0, 1920, 200)) for w in GEM_SCREENS)


def _claim_golds(box, word="Claim", rounds=8):
    """Press every gold `word` button inside box, closing the reward screen after each one.
    Paid buttons (Recharge, Claim More, Continue to claim, prices) are never pressed; if a paid screen opens anyway,
    it backs straight out."""
    done = 0
    for _ in range(rounds):
        img, lines = _read()
        hit = None
        for l in lines:
            if (_norm(l["text"]).startswith(_norm(word)) and not _is_paid(l["text"])
                    and not _norm(l["text"]).startswith(_norm("Claim Again"))     # needs a recharge first
                    and box[0] <= l["x"] <= box[2] and box[1] <= l["y"] <= box[3]
                    and (word in ("Free", "Get Free") or _is_gold(img, l["x"] + l["w"] // 2, l["y"] + l["h"] // 2))):
                hit = l
                break
        if not hit:
            return done
        _tap_line(hit)
        done += 1
        img, lines = _read()
        if _paid_screen(lines):
            log("Paid screen opened by mistake - backing out")
            _key_back(1)
            return done
        _dismiss()
    return done


def _open_tasks():
    if not _act("open_tasks.open_d_tasks", _open, D_TASKS, "Refreshes"):
        _stuck(_DAILY_STEP, "Tasks screen did not open")
        return False
    _act("open_tasks.tap_92_180", tap, (92, 180), 1)                               # Daily tab
    return True


def _tasks_go(keyword):
    """Tasks -> Daily: find the task whose text contains keyword and press its Go button."""
    if not _open_tasks():
        return False
    for _ in range(3):                              # scroll to the top of the list
        x1, y1, x2, y2 = (850, 450, 850, 1000)
        _act("tasks_go.swipe", adb, "shell", "input", "swipe", *map(str, _sc(x1, y1) + _sc(x2, y2)), "300")
    _act("tasks_go.wait", time.sleep, 1.5)
    for _ in range(8):
        img, lines = _read()
        l = _find(lines, keyword, (450, 380, 1100, 1040))
        if l:
            _act("tasks_go.tap_found", tap, (1227, l["y"] + 20), 1.5)
            return True
        _act("tasks_go.swipe_2", adb, "shell", "input", "swipe", *map(str, _sc(850, 950) + _sc(850, 500)), "600")
        _act("tasks_go.wait_2", time.sleep, 1.5)
    _stuck(_DAILY_STEP, f"Task '{keyword}' not found in the daily list")
    return False


def daily_signin():
    if not _act("signin.open_d_benefits", _open, D_BENEFITS, "Daily Sign"):
        _stuck(_DAILY_STEP, "Benefits did not open")
        return
    _act("signin.tap_120_124", tap, (120, 124), 1.2)                            # Daily Sign-In: today's square has a gold Claim
    _act("signin.claim_golds", _claim_golds, (800, 200, 1900, 1000))
    _act("signin.tap_120_557", tap, (120, 557), 1.2)                            # Sign-In Fund: free (Global Benefits) row has a gold Claim
    _act("signin.claim_golds_2", _claim_golds, (1500, 400, 1700, 1000))
    _benefit_tabs()


def _benefit_tabs():
    """Every left tab that still has a red badge: claim its free things and its gold treasure chest.
    Activity Pass: the reached rewards in the free (Common Pass) row are claimed by tapping them."""
    for _ in range(8):
        img = screenshot()
        tabs = [(bx, by) for bx, by in _red_badges(img) if bx < 260] if img is not None else []
        if not tabs:
            return
        bx, by = tabs[0]
        _act("benefit_tabs.tap_found", tap, (110, by + 25), 1.2)
        img, lines = _read()
        if _find(lines, "Common Pass"):
            for x in (592, 772, 948, 1128):         # free row only (never the Advanced / Buy part)
                _act("benefit_tabs.tap_found_2", tap, (x, 440), 1)
                _act("benefit_tabs.close_reward", _dismiss)
                _act("benefit_tabs.tap_960_1040", tap, (960, 1040), 0.5)               # close an item-info pop-up if it was not claimable
        _claim_here()
        img = screenshot()
        if img is not None and any(abs(x - bx) < 30 and abs(y - by) < 30 for x, y in _red_badges(img)):
            _stuck(_DAILY_STEP + "_tab", f"badge at {bx},{by} would not clear")
            return


def daily_friends():
    lines = _act("friends.open_d_friends", _open, D_FRIENDS, "Quick Claim") or []
    l = _find(lines, "Quick Claim")
    if not l:
        _stuck(_DAILY_STEP, "Friends list did not open")
        return
    _act("friends.press_quick_claim", _tap_line, l, wait=1.2)                          # claim + send friendship points
    _act("friends.close_reward", _dismiss)
    _act("friends.tap_1710_125", tap, (1710, 125), 1)                             # close Friends with its X


def daily_village():
    """Ninja Village (your guild): Daily Sign-In + claim the free village gifts."""
    lines = _act("village.open_d_village", _open, D_VILLAGE, "Village Notice") or _act("village.open_d_village_2", _open, D_VILLAGE, "Details")
    if not lines:
        _stuck(_DAILY_STEP, "Ninja Village did not open")
        return
    _act("village.tap_120_160", tap, (120, 160), 1.2)                            # Details tab (Daily Sign-In is on it)
    _act("village.claim_sign_in", _claim_golds, (1350, 900, 1650, 1040), word="Sign In", rounds=1)
    _act("village.tap_120_400", tap, (120, 400), 1.2)                            # Gift tab
    _act("village.claim_golds", _claim_golds, (1600, 150, 1800, 1000))
    # Tech: gold-donate to the recommended node (the one with the little flame), up to 10 times
    _act("village.tap_120_810", tap, (120, 810), 1.5)
    img = screenshot()
    pts = []
    if img is not None:
        px = img.load()
        for y in range(90, 960, 3):
            for x in range(300, 1900, 3):
                r, g, b = px[x, y]
                if r > 230 and 90 < g < 190 and b < 70:
                    pts.append((x, y))
    if len(pts) >= 6:
        fx, fy = sum(p[0] for p in pts) // len(pts), sum(p[1] for p in pts) // len(pts)
        _act("village.tap_found", tap, (fx + 67, fy + 79), 1.2)
        _gold_donate((1200, 810), "Village Points")
    else:
        _stuck(_DAILY_STEP, "Village Tech: recommended node (flame) not found")
    # Settlement: gold-donate to the settlement that is still being built
    _act("village.tap_120_555", tap, (120, 555), 1.5)
    img, lines = _read()
    d = _find(lines, "Donate", (550, 300, 800, 1000))
    if d:
        _act("village.press_donate", _tap_line, d, wait=1.2)
        _gold_donate((1158, 808), "Donation Relay")


def _gold_donate(button, marker, times=10):
    """In a donation dialog: press the GOLD donate button until the attempts run out, then close it.
    The other (green) button costs gems and is never pressed."""
    img, lines = _read()
    if not _find(lines, marker):
        _stuck(_DAILY_STEP, f"Donation dialog ({marker}) did not open")
        return
    for _ in range(times):
        img, lines = _read()
        a = _find(lines, "Attempts Left")
        if not a or re.search(r"Left\W*0\b", a["text"]):
            break
        _act("gold_donate.tap_found", tap, button, 1)
    _act("gold_donate.tap_1475_195", tap, (1475, 195), 1)                             # close the dialog with its X


def daily_ninjawar():
    if not _act("ninjawar.open_d_great_war", _open, D_GREAT_WAR, "Explore", wait=3):
        _stuck(_DAILY_STEP, "Great Ninja War map did not open")
        return
    _war_explore()
    for target, button in (("Renegade", "Attack 5"), ("Gold Mine", "Gather")):
        if _war_march(target, button) == "full":
            break


def daily_dispatch():
    if _tasks_go("dispatch"):
        _dispatch_here()


DISPATCH_SELECT = (318, 903)        # Task Dispatch window: Quick Select ...
DISPATCH_SEND = (615, 903)          # ... and Dispatch, right of it


def _same_texts(before, lines):
    """Does the screen still show the same as `before` (a set of texts)?"""
    now = {l["text"] for l in lines}
    return len(before & now) >= 0.7 * max(len(before | now), 1)


def _dispatch_here():
    """Task Dispatch screen: Claim All, then send tasks until Intel or free ninjas run out (never buys Intel)."""
    img, lines = _read()
    if not _find(lines, "Each dispatch costs"):
        _stuck(_DAILY_STEP, "Task Dispatch did not open")
        return
    l = _find(lines, "Claim All", (1200, 900, 1600, 1000))
    if l:
        _act("dispatch_here.press_claim_all", _tap_line, l, wait=1.5)
        _act("dispatch_here.close_reward", _dismiss)
    sent, why = 0, "no Dispatch button on the list"
    for _ in range(DAILY_DISPATCHES):
        img, lines = _read()
        row = _find(lines, "Dispatch", (1550, 250, 1700, 820))
        if not row:
            break
        listed = {l["text"] for l in lines}
        for _ in range(2):
            _act("dispatch_here.press_dispatch", _tap_line, row, wait=1.2)
            img, win = _read()
            if not _same_texts(listed, win):
                break
        else:
            why = "its window did not open"
            break
        q = _find(win, "Quick Select")
        if not q and img is not None:
            win = _read_all(img)
            q = _find(win, "Quick Select")
        if _paid_screen(win) or _paid_near(win, DISPATCH_SELECT):
            why = "a price is on its window"
            _act("dispatch_here.back", _key_back, 1)
            break
        if q:
            _act("dispatch_here.press_quick_select", _tap_line, q, wait=1.5)
        else:                                       # its label is not always readable: the place it always had
            log("Dispatch: Quick Select not read, using its usual place")
            _act("dispatch_here.tap_dispatch_select", tap, DISPATCH_SELECT, 1.5)
        chosen = {l["text"] for l in _read()[1]}
        _act("dispatch_here.tap_dispatch_send", tap, DISPATCH_SEND, 1.2)
        img, lines = _read()
        if _find(lines, "Insufficient") or _find(lines, "Purchase") or _find(lines, "Not enough"):
            why = "out of Intel"
            _act("dispatch_here.back_2", _key_back, 1)                            # out of Intel: never buy more
            _act("dispatch_here.back_3", _key_back, 1)
            break
        if _find(lines, "Quick Select") or _same_texts(chosen, lines):      # still open: not enough ninjas / Intel
            why = "not enough free ninjas or Intel"
            _act("dispatch_here.back_4", _key_back, 1)
            break
        sent += 1
    log(f"Dispatched {sent} task(s), then: {why}")
    if not sent:
        _skip("Dispatch", why)


def daily_recruit():
    if not _act("recruit.open_d_recruit", _open, D_RECRUIT, "Recruitment", (0, 0, 900, 120)):
        _stuck(_DAILY_STEP, "Recruitment did not open")
        return
    # 30 recruits a day, Advanced + Elemental together, x10 pulls while there are 10 tickets (never buys tickets)
    _recruit_x10(RECRUIT_TOTAL)
    for _ in range(2):
        _act("recruit.tap_200_520", tap, (200, 520), 1.2)                        # Friendship Recruitment tab (OCR can't read its fancy label)
        img, lines = _read()
        if _find(lines, "Friendship Recruitment", (0, 0, 900, 120)):
            break
    else:
        _stuck(_DAILY_STEP, "Friendship Recruitment tab did not open")
        return
    for i in range(DAILY_FRIEND_RECRUITS):
        if i == 0:
            img, lines = _read()
            cnt = [l for l in lines if 1380 <= l["x"] <= 1520 and l["y"] < 90 and re.fullmatch(r"\d+", l["text"].strip())]
            if not cnt or int(cnt[0]["text"]) < 10 * DAILY_FRIEND_RECRUITS:
                log("Friendship recruit: not enough friendship points - skipped")
                break
        _act("recruit.tap_found", tap, (1500, 925) if i == 0 else (610, 990), 4)   # Recruit x1 (then the same button on the result screen)
        _act("recruit.tap_d_blank", tap, D_BLANK, 1.2)                               # skip the card flip
        img, lines = _read()
        if not _find(lines, "Confirm", (1100, 900, 1400, 1040)):
            _stuck(_DAILY_STEP, "Friendship recruit stopped (not enough points?)")
            break
    img, lines = _read()
    c = _find(lines, "Confirm", (1100, 900, 1400, 1040))
    if c:
        _act("recruit.press_confirm", _tap_line, c, wait=1.2)
        _act("recruit.close_reward", _dismiss)


def daily_exam():
    if not _act("exam.open_d_arena", _open, D_ARENA, "Mid-Ninja Exam"):
        _stuck(_DAILY_STEP, "Arena did not open")
        return
    _act("exam.tap_270_450", tap, (270, 450), 1.5)                              # Mid-Ninja Exam
    for _ in range(DAILY_EXAM_FIGHTS):
        img, lines = _read()
        l = _find(lines, "Free Challenge", (1400, 900, 1800, 1040))
        if not l:
            log("Mid-Ninja Exam: no free challenge left")
            break
        _act("exam.press_free_challenge", _tap_line, l, wait=2)
        _act("exam.close_reward", _dismiss)


def daily_renegade():
    lines = _act("renegade.open_d_adventure", _open, D_ADVENTURE, "Lost Tower")        # Adventure screen -> Renegade Challenge card
    l = _find(lines, "Renegade Challenge") if lines else None
    if not l:
        _stuck(_DAILY_STEP, "Renegade Challenge not found on the Adventure screen")
        return
    _act("renegade.press_renegade_challenge", _tap_line, l, wait=0.5)
    _renegade_here()


RANK_TREASURE_X = (252, 606, 960, 1312, 1666)   # Rankings: one ninja treasure under each of the five players ...
RANK_TREASURE_Y = 858                           # ... all at this height


def _ranking_treasures(img):
    """Tap points of the ninja treasures on the Rankings page, best match first; [] if at least 4 of 5 are not there."""
    try:
        t = _pic_values(Image.open(NINJA_TREASURE))
    except Exception:
        return []
    if img.size != (1920, 1080):
        img = img.resize((1920, 1080))
    out = []
    for cx in RANK_TREASURE_X:
        best = (0, None)
        for x in range(cx - 12, cx + 13, 4):
            for y in range(RANK_TREASURE_Y - 16, RANK_TREASURE_Y + 17, 4):
                v = _pic_values(img.crop((x - 28, y - 28, x + 28, y + 28)).resize((24, 24)))
                best = max(best, (sum(a * b for a, b in zip(v, t)) if v else 0, (x, y)))
        if best[0] >= 0.6:
            out.append(best)
    return [pt for _, pt in sorted(out, reverse=True)] if len(out) >= 4 else []


def _claim_rankings():
    """Take one of the five ninja treasures on Rankings (Jman: any one). Counts only if the reward screen shows."""
    pts, img = [], None
    for _ in range(3):
        img = screenshot()
        pts = _ranking_treasures(img) if img is not None else []
        if pts:
            break
        time.sleep(1)
    if not pts:
        return 0
    lines = _read_all(img)
    for pt in [q for q in pts if not _paid_near(lines, q)][:2]:
        log(f"Rankings: tapping the ninja treasure at {pt}")
        _act("claim_rankings.tap_found", tap, pt, 1.2)
        for _ in range(3):
            img, now = _read()
            if _paid_screen(now) and not _paid_screen(lines):
                log("Paid screen opened by mistake - backing out")
                _act("claim_rankings.back", _key_back, 1)
                return 0
            if _find(now, "Congratulations") or _find(now, "Tap anywhere blank") or (img is not None and _congrats_visible(img)):
                log(f"Rankings: ninja treasure claimed at {pt}")
                _act("claim_rankings.close_reward", _dismiss)
                return 1
            time.sleep(0.5)
    log("Rankings: no reward screen after tapping a treasure (already taken today?)")
    return 0


def _renegade_here(fights=None):
    """On the Renegade Challenge screen: Challenge + Skip `fights` times, then Rankings (bottom-left) rewards."""
    for n in range(fights or DAILY_RENEGADE_FIGHTS):
        lines = _wait_text("Renegade Challenge", timeout=5)
        l = _find(lines, "Challenge", (1500, 840, 1800, 950)) if lines else None
        a = _find(lines, "ttempts Left") if lines else None
        if a and re.search(r":\s*[0O]\b", a["text"]):
            _skip("Renegade Challenge", f"no attempts left after {n} fight(s)")
            break
        if not l:
            _stuck(_DAILY_STEP, "Renegade Challenge screen not found")
            break
        _act("renegade_here.press_challenge", _tap_line, l, wait=0.5)                        # -> Preparation
        if not _wait_text("Preparation", timeout=4):
            _stuck(_DAILY_STEP, "Renegade: Preparation screen did not open")
            break
        _act("renegade_here.tap_1700_1000", tap, (1700, 1000), 1)                          # Challenge -> fight (auto)
        img = screenshot()
        if img is not None and _beast_popup_visible(img):
            _act("renegade_here.tap_beast_cancel", tap, BEAST_CANCEL, 1)
            _skip("Renegade Challenge", "Tailed Beast reminder - cancelled")
            return
        end = time.time() + 150
        while time.time() < end:
            time.sleep(0.3)                         # look for Skip several times a second
            _act("renegade_here.skip", _try_skip)
            img, lines = _read()
            if _find(lines, "Tap anywhere blank"):
                _act("renegade_here.tap_d_blank", tap, D_BLANK, 0.8)
                break
    lines = _wait_text("Rankings", (0, 930, 300, 1040), timeout=5)   # Rankings (bottom-left) -> claim rewards
    r = _find(lines, "Rankings", (0, 930, 300, 1040)) if lines else None
    if r:
        _act("renegade_here.tap_rankings", tap, (r["x"] + r["w"] // 2, r["y"] - 20), 1)
        n = _act("renegade_here.claim_golds", _claim_golds, (300, 120, 1900, 1040)) + _act("renegade_here.treasures", _claim_chests)
        n = n or _claim_rankings()
        _claim_badged_tabs()
        _claimed("Renegade Challenge > Rankings", n, "ninja treasure")
    else:
        _skip("Renegade Challenge > Rankings", "Rankings button not found")


def _skip_point(img):
    """Where the Skip button is, or None. The fight buttons sit at y~895 in most modes and ~100 px lower in some
    (Renegade Challenge), so both rows are checked with the same test as _skip_visible()."""
    cream = lambda r, g, b: r > 230 and g > 212 and 140 < b < 235
    for dy in (0, 100):
        if (_count(img, (438, 938 + dy, 484, 974 + dy), cream) >= 70
                and _count(img, (390, 938 + dy, 436, 974 + dy), cream) <= 25
                and _count(img, (486, 938 + dy, 532, 974 + dy), cream) <= 25
                and _count(img, (432, 866 + dy, 490, 926 + dy), lambda r, g, b: min(r, g, b) > 210) >= 120):
            return (460, 895 + dy)
    return None


def _try_skip():
    """Press Skip if a fight shows one (always faster than watching). True if pressed."""
    img = screenshot()
    p = _skip_point(img) if img is not None else None
    if p:
        log("Skip")
        tap(p, 1.5, same=8)
        return True
    return False


def _skip_asap(point, seconds):
    """Press Skip the moment its round white >> button shows at `point` (checks ~3 times a second)."""
    x, y = point
    end = time.time() + seconds
    while time.time() < end:
        img = screenshot()
        if img is not None and _count(img, (x - 30, y - 30, x + 30, y + 30), lambda r, g, b: min(r, g, b) > 210) >= 120 \
                and _battle_ui_visible(img):
            tap(point, 0.8)
            log("Skip")
            return True
    return False


def _wait_fight(seconds):
    """Wait until a fight is on screen (past the VS intro). True if it showed up."""
    end = time.time() + seconds
    while time.time() < end:
        img = screenshot()
        if img is not None and _battle_ui_visible(img):
            time.sleep(1.5)
            return True
        time.sleep(1.5)
    return False


def daily_story():
    _act("story.tap_d_story", tap, D_STORY, 1.5)
    img = screenshot()
    if img is None or not _prebattle_visible(img):
        _stuck(_DAILY_STEP, "Ninja's Path: Pre-Battle did not open")
        return
    _act("story.tap_1746_960", tap, (1746, 960), 1.5)                             # Challenge (story fights chain on by themselves)
    if _wait_fight(20):
        _act("story.tap_d_fight_button", tap, D_FIGHT_BUTTON, 2)                      # Background Battle: the story keeps going and we're back home
        img, lines = _read()
        if _pause_menu_text(lines):                 # the tap opened the pause menu instead: use its Background Battle
            b = _find(lines, "Background Battle", (1000, 550, 1600, 700))
            if b:
                _act("story.press_background_battle", _tap_line, b, wait=2)
        log("Ninja's Path running as Background Battle")


def daily_tower(configs):
    _act("tower.tap_home_cultivation_trip", tap, HOME_CULTIVATION_TRIP, 1.5)
    _cultivation_from_trip()


def _cultivation_from_trip():
    """From the Cultivation Trip screen: trial card -> floor Challenge -> (Pre-Battle) Challenge -> fight running."""
    _act("cultivation_from_trip.tap_trial_cards", tap, TRIAL_CARDS["cultivation"], 1.5)
    _act("cultivation_from_trip.tap_floor_challenge", tap, FLOOR_CHALLENGE, 1.5)
    pre = False
    end = time.time() + 6
    while time.time() < end:
        img = screenshot()
        if img is not None and _prebattle_visible(img):
            pre = True
            break
        if img is not None and _battle_ui_visible(img):
            break                                   # fight already running: the task counts
        time.sleep(0.5)
    else:
        if not _wait_fight(8):                      # VS splash: the fight UI comes a moment later
            _stuck(_DAILY_STEP, "Cultivation Trip: Pre-Battle did not open")
            return
    if pre:
        wait_for_beast(120)
        _act("cultivation_from_trip.tap_prebattle_challenge", tap, PREBATTLE_CHALLENGE, 1.5)
        _wait_fight(20)                                 # the task counts once the fight starts; go_home() pauses + exits


CARNIVAL_LOG = "carnival_keys.csv"   # every key found: time, round, row, col (to look for a pattern later)
_CARN_X = [1071, 1221, 1371, 1521, 1671, 1821]   # the 6x4 box grid on the Garden Carnival tab
_CARN_Y = [300, 459, 615, 771]


def _carnival_grid(img):
    """(unopened[r][c], key_cell or None). Unopened boxes are cream paper; the key box has a thick gold frame."""
    px = img.load()
    closed, key, best = [], None, 60
    for r, y in enumerate(_CARN_Y):
        row = []
        for c, x in enumerate(_CARN_X):
            cream = sum(1 for yy in range(y - 30, y + 30, 3) for xx in range(x - 30, x + 30, 3)
                        if px[xx, yy][0] > 215 and px[xx, yy][1] > 205 and px[xx, yy][2] > 170)
            row.append(cream > 250)
            ring = sum(1 for yy in range(y - 62, y + 62, 2) for xx in range(x - 68, x + 68, 2)
                       if (abs(xx - x) > 48 or abs(yy - y) > 44) and px[xx, yy][0] > 215 and px[xx, yy][1] > 160 and px[xx, yy][2] < 90)
            if ring > best:
                key, best = (r, c), ring
        closed.append(row)
    return closed, key


def _small_number(img, box):
    """Read a small white number (e.g. the ticket counter) that OCR misses at normal size: cut it out,
    make it black-on-white, blow it up and read that. None if nothing readable."""
    crop = img.crop(box)
    px = crop.load()
    for yy in range(crop.height):
        for xx in range(crop.width):
            r, g, b = px[xx, yy]
            px[xx, yy] = (0, 0, 0) if r > 190 and g > 180 and b > 110 else (255, 255, 255)
    canvas = Image.new("RGB", (1920, 1080), (255, 255, 255))
    scale = min(6, 1600 // crop.width, 800 // crop.height)
    big = crop.resize((crop.width * scale, crop.height * scale))
    canvas.paste(big, (100, 100))
    for l in ocr_lines(canvas):
        m = re.search(r"\d+", l["text"].replace("O", "0").replace("o", "0"))
        if m:
            return int(m.group(0))
    # Windows OCR often skips a lone single digit: show it next to a copy of itself ("4" -> "4 4")
    canvas.paste(big, (100 + big.width, 100))
    for l in ocr_lines(canvas):
        t = l["text"].replace(" ", "").replace("O", "0").replace("o", "0")
        if t.isdigit() and len(t) % 2 == 0 and t[:len(t) // 2] == t[len(t) // 2:]:
            return int(t[:len(t) // 2])
    return None


def _carnival_hits():
    hits = [[0] * 6 for _ in range(4)]
    try:
        with open(os.path.join(os.path.dirname(LOG_FILE), CARNIVAL_LOG), encoding="utf-8") as f:
            for line in f:
                p = line.strip().split(",")
                if len(p) >= 4 and p[2].isdigit() and p[3].isdigit():
                    hits[int(p[2])][int(p[3])] += 1
    except OSError:
        pass
    return hits


def daily_carnival(max_draws=40):
    """Garden Carnival draws with the event tickets (top-right counter).
    Picks the unopened box where keys were found most often before
    (carnival_keys.csv); ties are broken at random. Single draws only; goes to the next round when the key shows."""
    if not _act("carnival.open_d_event", _open, D_EVENT, "Ninjutsu Pass", (0, 100, 320, 800)):
        _stuck(_DAILY_STEP, "Garden Carnival event not found under the event icon")
        return
    _act("carnival.tap_60_165", tap, (60, 165), 1.5)                               # Garden Carnival tab (top of the list)
    img, lines = _read()
    if not _find(lines, "Round", (900, 140, 1200, 200)):
        _stuck(_DAILY_STEP, "Garden Carnival draw tab did not open")
        return
    _act("carnival.tap_1087_972", tap, (1087, 972), 1.5)                           # Single Draw mode (your rule: single draws, 1 ticket each)
    for _ in range(max_draws):
        img, lines = _read()
        cnt = [l for l in lines if 1600 <= l["x"] <= 1800 and l["y"] < 90 and re.fullmatch(r"\d+", l["text"].strip())]
        tickets = int(cnt[0]["text"]) if cnt else 0
        rnd = _find(lines, "Round", (900, 140, 1200, 200))
        closed, key = _carnival_grid(img)
        nxt = _find(lines, "Next Round", (1450, 920, 1800, 1010))
        if nxt:
            if key:
                with open(os.path.join(os.path.dirname(LOG_FILE), CARNIVAL_LOG), "a", encoding="utf-8") as f:
                    f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M},{rnd['text'] if rnd else '?'},{key[0]},{key[1]}\n")
                log(f"Carnival: key was in row {key[0] + 1}, column {key[1] + 1}")
            _act("carnival.press_next_round", _tap_line, nxt, wait=1.5)
            _act("carnival.close_reward", _dismiss)
            continue
        if tickets < 1:
            _act("carnival.wait", time.sleep, 2)                           # counter may be hidden by an animation: look once more
            img, lines = _read()
            cnt = [l for l in lines if 1600 <= l["x"] <= 1800 and l["y"] < 90 and re.fullmatch(r"\d+", l["text"].strip())]
            if not cnt or int(cnt[0]["text"]) < 1:
                log("Carnival: no tickets left - stopping")
                break
            closed, key = _carnival_grid(img)
        hits = _carnival_hits()                     # with no history every closed box is equally likely
        best, picks = -1, []
        for r in range(4):
            for cc in range(6):
                if not closed[r][cc]:
                    continue
                s = hits[r][cc]
                if s > best:
                    best, picks = s, [(r, cc)]
                elif s == best:
                    picks.append((r, cc))
        if not picks:
            _stuck(_DAILY_STEP, "Carnival: no unopened box found")
            break
        r, cc = random.choice(picks)
        _act("carnival.tap_found", tap, (_CARN_X[cc], _CARN_Y[r]), 1.5)
        img, lines = _read()
        if _find(lines, "Insufficient") or _find(lines, "Purchase"):
            _act("carnival.back", _key_back, 1)                            # never buy tickets
            break
        _act("carnival.close_reward_2", _dismiss)


def daily_event():
    """Event with the Ninjutsu Pass: free pack, sign-in gift, then pass task + pass reward claims."""
    lines = _act("event.open_d_event", _open, D_EVENT, "Ninjutsu Pass", (0, 100, 320, 800)) or []
    tab = _find(lines, "Ninjutsu Pass", (0, 100, 320, 800))
    if not tab:
        log("Ninjutsu Pass event not found under the event icon (event over?) - skipped")
        return
    l = _find(lines, "Carnival Pack", (0, 100, 320, 800))
    if l:
        _act("event.press_carnival_pack", _tap_line, l)
        img, lines = _read()
        f = _find(lines, "Free", (1600, 250, 1850, 400))
        if f:
            _act("event.press_free", _tap_line, f)
            _act("event.close_reward", _dismiss)
    l = _find(lines, "Deluxe", (0, 100, 320, 800))
    if l:
        _act("event.press_deluxe", _tap_line, l)
        for x in (600, 1000, 1600):                 # the 3 daily chests; only today's one gives a reward
            _act("event.tap_found", tap, (x, 500), 1.2)
            img, lines = _read()
            if _find(lines, "Congratulations"):
                _act("event.tap_d_blank", tap, D_BLANK, 1)
            elif not _find(lines, "Deluxe"):
                _act("event.back", _key_back, 1)
    img, lines = _read()
    tab = _find(lines, "Ninjutsu Pass", (0, 100, 320, 800))
    if not tab:
        return
    _act("event.press_ninjutsu_pass", _tap_line, tab)
    _act("event.tap_1680_178", tap, (1680, 178), 1.2)                           # Daily Tasks
    _act("event.claim_golds", _claim_golds, (1500, 250, 1750, 1000))
    _act("event.tap_1400_178", tap, (1400, 178), 1.2)                           # Pass Rewards ("Continue to claim" = paid part, never pressed)
    _act("event.claim_golds_2", _claim_golds, (1500, 250, 1750, 1000))
    _act("event.treasures", _claim_chests)
    _claim_badged_tabs()                            # Milestone Rewards and any other tab with a badge


MARKET_BUYS = 10              # Merchant Guild > Market purchases per day (the daily task wants 10)
MARKET_MAX_GEMS = 20          # never buy a gem item that costs more than this
_GEM_PNG = "iVBORw0KGgoAAAANSUhEUgAAABQAAAAUCAIAAAAC64paAAAD9UlEQVR4nAXBS28bVRQA4HPO3Dtjz9iOH4nT0DZ9Vy2k6qoSsKGoEhJiC2sWsOPPsGIJ/IZKiCJVPEpbKBS1SdO0aRLnVdvx254Zz/Pee/g+fLv1WGtNRBoREZhBIFgIQZwOx0OVhDaR7S5UG0vSFlob0EzICGhZIAC0hcxsGIkZAJhQDEeTg60HjcnehSU0cfJ2Qp362qmbH3rFgslzZBZCIjN2th4ZYwwwk5Wkmcp1FMWtZ7/ebgybvbHqtY3SZIkTBT9lp8OzN2xEACCy2BhhjFHMzHRwtL9/9DpNVTAefbQYN8M839pJCDIjJeiVAt4Kdr9/rmqr59FoBGAGobU2aG1tv64uZZ/dOWeysPXvcO3wULfHx0Zmq6eseB4c+hdyZxnsSzrsaXalIEDDTLaUk9E4jjrXTi9kg0Ew8pctkOMw0pi67vmavLQoawXMmVWMNJ2HQRBkyTyO0bBAojgOl+ucB+2EuVBv9Hbay2ALCylRk4O+A5iTR1LPfD5seOvL2RyjOrirvhJKK2VYZ4oZNVNRYqFRi+xSJfGbNs6mUeAsSK9UCGabFfnn+5fcd6p6Nu5pCGdICqBSLieZzSgJYL/VMwVnu1weK8tF68xC5ZxLTRNluf5lwUkqFmfKIsmgJzIgY0yjVjW4+OJgVPG8s6eWmstN5/KVrVTomLUWpIRkmkSwn6Zap9MoUDpDppQ1EZBVKFx/b23YR99PiAkNhsp6aXgaacjA5JwlZqcbFbvzJDS5ypXWURz5fV9MpsGg1+28evHw2fMrK7ernuf78c7B8NUwT1yhcmKA3U70sh91Ag43BlnT5BboaVQZ5eLed98edfv/DPOzV1Y8x55N5m/2u79tts/E2nWdJKHedL7b8Z9Id1Ms2puZXcocHSMVVuJMPN7pt2NH19wvPr2Zpdmro/bdp61pp/91VWS5OZkF+0P/gRI/k0vCttBJfIbI/3gJVou2uHmxtjqPL69dnA3iH9ZPdttju9P5xqX6iF+r8M0sum/wvvC4XGtUqySdkoQPPLzqplNewUd3f9xb/+t4PHnS5acDULm+Mx9cN9EUrY4lN1h0vVrR8xynkBusOObza14ln3cmeblUxMON38O53z7cm/Tb2535ejd7OU39OEdp28IyQhKQZYHS7Nnmq1tkTVVvRtIWDIytjYcIilmnWXbSPp4Nh93Q35vkOz143gtdYTUrxWN/Xi+JL29RfNwd+UUhBAADErbW/wASoFJERdIBDYPRqHtylGC456u9LvTGQVnyJ9cdE8ayeNqRDgMCG2CFrf/ugXQBEHQMSAREwBrwba8Xp6NRMv97279xxq1b8urldyulojEAJAAJiP8H+a2I62DDPGUAAAAASUVORK5CYII="   # the gem price icon, 44x44 on screen
_COST_PNG = "iVBORw0KGgoAAAANSUhEUgAAAFoAAAAsCAIAAABqsTiJAAAYt0lEQVR4nJVaCZAc1Xn+39E9957SHtKutNJKQkhIrA4kJEBcBptT2LiwcRwbH1BQcfkoVwwxPuJK2U5cTrBcSUE5LlI5CHFiIwUDxpKQVuIyIEtYt1ZodayuPWd2Z3amZ/odqf+97p7ZleJKHsNqju7X//vef3z//z/ywuZXtNZACKFMSwGAbwkhAEApZYwRQpRSQkgAbX7AnwghGjSlFN9oraSSQuI8AFpryuju3Tu/tX4o4XLWdVNs3iqwg5gXPgTAg4oYy44MidKEVyylYo7DgBE4dHDghV17hyqJhtbOddfdkE5niFb20XYKBQS0AiOz+UZZgQnKYr8xQ4PSSkqp8R+lNc6gwh+DK7WZWmllJI9zzhljUkpcPGhNqUUBH6LwivBmyjmu0y4eB1R/teskjIA2WBCKV559w4f1Dk8n566CSIraEQcXGlrT9aCJVsqveMXBAW/4Qnd35593d3JCCqyQKxx6+ulfn8g5q6+/Zf269fY+oQmgbEYAQhhFhFEkhdsz7SGUUWD41yKild0KBBP/KrPBBLfBLoq89PJ2hBChoBYz+9dudaQpdiCONTDZa61OWKTsjXv37vl819l4Mj5z3gqyYPXlwAh3EF/hGqjGlfl+pThZuniu4g9qog6/1luaLDZPXDxSZNsOD8HcdT1rN8yfvzB6vMOD25XCBU97AGEEETH6hKoiJV4W7iXRqOPRhlJCOSGEMVbVn5pR+43VCYVaWr3A6Fr1Soud1npX72uPPjLPBUoWLIP/bTBUc9A1D7V7Tl0347oNjSBX5fa+MK/Bl3XOQIHfcvc9t9wNhfd/e6LvZ5sPrr3r3vuBUEB1CJRDa23VvHZQTbUGxuxeM0qoVIiIVRWryKgURnYA4LXqgCNcrjUNs1ZjhzjD9BWZG6xDwcWE6JFZsWIDB9qQAFkBFrsUisLeF1Ldq7UTp3UtgSsxwofzon/xTu3wRo7Wz2rd/f6FNfc+GIvVa62zmrZlCHtrC4H7jRMDo9q4K5eqBhivZ22YMso4Q+thrkJH5wvhW89AAHXELIRyuyTESimpp6MbwBF4QTYVDHweoE81EOI/9i3ZuGIGPqmxE5QANQ6UAY0BcaJbU1fdobIn83s2x+b2JBbeFJhy7dzCG+/fAwBj416prIZGxtpbUtGvn1s783h+vKGhUSkh1aWeye4iqj9ooZWWSqLaEQaME0KBMKrR6WglCaGU4DZoUIxxLoS4jNWR2jXXIPJHBv7KgMDQ0MXbFjV5vqyf0QXCA5TEV+NZ1joXrQMY8ARx4qx1SbyQ8/rfduNNrGOZpMZ1aGNEBMRgf0z6AOSFt06saKEX3jl5uPDi6js/rZwiI/7+M97E2FginmCcW+WdLooVNbRlaypKStA+5S7ixBihcVEpoWYRwhln1EXRpmNBataPJvBHIZgig1V1Mjg4mFrkElExgVCr7HDhpecAwO1aqEp52tws/JIq5Z15q2JLr5dDJ8tD/SR7LnbVh3DfwmcX+3YwkBOT5aubS8oHN60/dN9XhV/OVTwOcDFXiSuFyk+MhWG0rBVlioOjZgSxUktCFcEvOGggTOIElDJCrb2gsQTuAYKdqQ6kGjUY/Z+GnsznU0xppYgTg0oRhMeMlcXmdPtH31dnjguXOc2z/dxF/fbm+KL1+defg3iKuJn4ojWIKWFQKWpR5iD29J1vqeQVS3StXMUZFEYGHYUy/uee0U9dJ5TSBhGtqa5FZGxs9OWXXzx96mRDQ2NPz8pr1qxNpzOBi2RcmX1izKFoG5xTRtChKiF83xccKMdtRB+qUeoaXKuuROGLmkAYKuL0IUNFKkyMoXQcQJbRp89scRqatO/LYkENXoQYdwSD4jmViot0Ug8cQF5VqYixsyB7zF6TyWO9ALpczM9MMxD6ZK7YnU54pVL29/8FAHlPdq+/TyitqaMIY1oa/QjC5/Dw0F888fVsdswKs3Pn9paW1k0/fTqVSuPatCAUGCGcoGFXmFMxW4h+UwrQkhuGd/kVMhOAI2tSyihhzbURVakdpVJRSOFQ6/cFMM5XXktndfhv7EDQfQkx41Ol4gt7/Pd38fa52iumVtwM6CwYcMcfOQVAzoyWNu8duSpTaUjHB88cVid22vmf3JZfd+8VqVQaY4KWSlXdv5Ty8W98bXw8N3v27IceeqhcLn/wwQe9vb2Pf+Nrm376DMrPgeP225igpfDR+SupjT+2JqRwTyg1PH3K1uP9IUn9/w3mau4al6ZASHniFEnX0Y758sBhYIIVJTiclcCVEGtdJAZO866FBF1uGW/xJHgloeWhUbfScfsbpcmTff2Dr7x49zK5an7q68+P/snnv8ydWH1Dg2EH1WcSQrZs/uX4eI5z/tJLL/X09Njv9+/f39PTY+kVLphyQzeUj0gKRMR4XKQLjIWWEvhCVctHpwFhPk7XBaRmofJUJTPszsoIBJzVKypbd7gfvcdjMaYrOEdF0I5Z/s6tsbvv8Q/vo7M7oeKDg4kAmgsFotibh842LFvT3DyjvW02v/7mbHbsbcIe+DSUK37rrI5UIoFRPBTMirr79V4AePzxxyMsAKC7u9suBx0FQZYhtRIYoQU6gzCMWLbBMb7hAhRDzQ+pe0hVLx3TQrLltgDaQV1VAsmYZR8K9c5mfA5Tg0OqOJn6wp+W/+157bqI4tAQX3G1/96beGWmDigBDIRalsaBQpyy/QPFjTc3tbS0OowX8gXXdT3PE0LMndtVX9/IUKE1pURoUAQdh9Z61qxZw0ODa9asKZfLsVhA/zzPw7jmEpNjgG9UQkghpXSYU+sKfembuB0oGyC9r1no5cCIOE41r8HUlhCHUYcjI8bMVDG0T5t0WvSuXVnsfV1duJi8+3ZCqS56vHOePHxAHDvF1q8jjgs2MBOiSx6gw5GecrjDU6mUQ51EPNnU1Fwue0qpRCJmfBZQisBbqawkj3/z2//+L/+8cePG1tbWffv2tbe3Y8onhFENKlAlhC+RZ0V8NDI0kxJTLoX88d/8cM+edwnAbR++40tf+eql3tGQVkyTqzdTk9qadM6kSVgHMPiHEioZJuCgpXQ7Orw33qUJ19v9VuxqTGS8Z38GXonNmuWsvLYWaeXjZgKAE0ugfA7XIjDeeDxhTNiYJ0IQMoQwv9VaDwycAYDBwcE9e/bcc889l+xmkFUwyhCLqdmoVIL/5be+efjwQfvNq6+8lMvlnvzOd60hIVGxWmBji/3SDGurUkjAiMWEEiEDRLaDj8Id0GgvTE2ePp97b3+io80/dyHVOae0YxfOMKMltvgKwrgsTLJMGumE8VwsTgFKHiRS9Ths2cLIjXTaDExENKZRxt3VMGYC5Mlvfe/hhz87NHhxYmKiFgg0ZIHiM4oONXCLFh6ToCgsASh++PDBeDz+/PPP33bbbc8999yjjz569MiRRYuuQBQx04vgNyk8TmA3vwqslgiSFLYMQ9FjQEUhFTCICBh57e34nHane35sw4ZYUz1468zuU+/UuYktL8784sMYj21gDlYWAwmpZF3MiTHKAOtMRtUQCauNdqus35rqy4h2HMxLy+VyrYn7EulEkLtbNVSKMIL5LaDEQDC+4p0bNmy47777AOCRRx559tlnzw4MLFp4BT4vVKcof6dATemoRk1MEcrojpGXkGQyBZDHLTXYje47jIk1o9kdO1VZAHOSnR2N1yx3ZtQpz1NakWQ81PsIDlxjEpkFcx1XYFZqNM3GPaxGVe2ZTPVlUitD9tFl1BqJUtpgZ9l6mOIHCo8/McoZ8o6QbtkhhJjTOSfI7qcy/6i6g7iGIxTFpLem2DGRG0dfUnEQa62KJ/rcBQuKg8MsURebM1OXK5Oj49lf/Jan4rNuuxbiDaCt3FOCugfguK7v+6DB4RSrkzJwTEFJIazLURYUKIM7NdpURJqioaSiQCXStgAL/DaAErN/ByuDDr1mzdqtW7c+88wzx44d27RpUzKZXrBwETVpLwbpkIDYYd8zMyxAdt7aStp4dsy4DAwTAND5wH3JWW2VkTGnpRU0VM5e8PPF2IyM05ApnhsC1xn/w+Fauau+UQN3OKqPtRMCViesWzfah8aCTrEmzDncRJ1L4EDFEdI3QwiMsmHWTznjLncc5mBJ5K67N7737juPPfaYve3vNv1D1TSINvTd1nWMMRhts9r4zju/y0/k2ttnLblquQHP3E+gzslDhUK6EykpI6Cc+q6u+oe7iqdP5o58INIxN56grks4L42MQ0uLPH6qfukSvDhgfRqVQwBnKVvnQptmGAy00r5A5USDCaqcBP0OurnAVpkx3qn4Gt1jVAp0ljRcFcpMAbM4A4Rxtz5ftWrlHXfctXt3LyHklltvW7hgUQinIsx48HAElUXj1X7yox/861eu8mlcyHNvHBv+2+e23v/xB1auWIkVt+Lw0fOpuoaJOiy+27wYNyo5tyPZ1akpk4VJf2w8d/aiLpbGDxyLtzQp5dOwOCS9MkACoIQ1CHTMmGiYDSfGaylT+Qz1SGuNpWS8wJpuZHLTqxYUCCdcItm0fAiTWVRxx3oMqXwhJbLpdCbtujHGWUtLW7VQaGeshcMQFaXUr/97yz/92ZWcEYin2hf2PLgs/uAnbvSE/+Irv/3V1gP3LG0cH7qohZ8dzXOHJZIOx6pcICORkmfSPJNOzJ0txifGD/a137IWt2mKsQTPM5+U3Uy7KvQUqApVqaSUkSOzhOhS1QiqF8g1rGkDY8Q0ERKIsgm1dn7+4x/9dW9vkCz+/B+fHhsbfejzXwy8jK5xCmFxFRSsiJ/kfgdo0Xz1GpybopeLU3hg440PbLxR5eOT+eEDb+96d8dbi3uWxzJxqrOc88YZjcEM1udTh6fjix/7BHHjU3DAvDZEw3gJ6QeMOVrwtJJVFQpLKC4HiP2VWGrDiHmZmiAOy1Mx/PDe3p2U0u9///uWdzz11FO33HrrvK75lFAsLFoYaqyxv7//Y2s6KNGpecujtoKlSbbiQTnLNDavv/OjlYonhP+Hd/eVy6WOeR2eV445MU55LBN3Y65h2IRwJygvYEsoaAWZ59DoydIXNnugnNo3lphVo0P4sj2Ey4EBWEQ3L8DCepidWq6t0CFZko1mc8MNNzzxxBMAsGrVqu3bt589ffLKBQuMSIbuTLXDvXv3fubDGI+d5gVRMRKTFCCq4mO7rnyeU2CxOjcBLnHXfXgDCC8/Xhg4ff7iwJF0ff3szk7sOiVoPJFOZRrCghsSXPynkDOfY5Rojp47qEGZQGfWwNAdBUGNoEcwnCzoMNmYeomxaE5U5OzD3dUgK9rkjaiDSknCEI7GxsboxnQ63dbSZt2UEjXzhqiP53JH9vVxgIULbo811Jso4ykpi2NDhNBYOuPGYwSYXxitlPLxupm8PgbMyTQ1LmlqXNJzlfL18Ln+vn3vz2ytb2rryo+X4sY46uc0EOpi9bKcq8hSHHP9WBBNDTGwSmERMbUJgw+rKkPQHlXKdV2EM8xoHccJa6UqogtBwDYspGpxjPLu7u6tW7f29vZu2LBh27ZtxcniosWLMAe5pPFoVXHJ0qXg91m8shcHCaGuq6Xv1bW2B8XB8+dFeYJyp669uzR2gbicJTLBHiNrYq1zOilj544fOrR3/+CZse5Fc7sWLB7vz1UYJBrTxbELbrJubGzMdTH7xgzDCVqlkZskFGvf9mPUaopI0HXXXXf8+PFTp05Zwnby5Mn58+dfoi4Gi5q2GTUdXPLt7373r773Pfs8pdSmn2xavHhxwHOMyzMOaopF/vzJT37nI531y26v67xSFEYrSnDHAa1TRsv8wgRQH7TOzO5ibnxiaKBupjU9aQqRsnzmaGmwHwCOnZ2Y9KSaPDIyGv/Ix75QYVgjGdn+DADpLznvJe9ac82aVCplWmOXH1hWuaTzprT+yVNPvfqbV+3HTCazectmi5rtwFtNwfyz5lZsdRFKr127ZvlydIpKqZUrV3V1LxSaKE1BM3DwpRmRBPCF9Rl8XXHnYyeylaEDO5R3EWRWKTExOpwfHR7qOzbUd2wiN1LxKkKSYnYMKEu3dIyeO4ptNZPXKK9cGu7XAP3nRqnbuPjK65MAHQ3ewMAJDUQJ3694CvTRs7m6hgxxiMXClHaDUfal50uvIryyXy77vlDTXlJBS2t75P7b2/E90i0e1OiCHpuSFQIlpSalnJSyJCUBn2zbvs3SeCUxtTMtZJs/YqS2DVCzq+ZwQNjO3L1r1+5tL9+9uulLD1ybK7hlTxAgjuFdNOWoMvoD4iadmNu2ZOHE0GimuZk7SdDEGzjkjR6XEn6x48iSOlUsltvjWOAQc9Z1Ll1dOncgdxgLfH//dnHpvV+eP39+IpGYGlZNby3a0ciX2y8xm2a2jBQ4jjBCX2osUmJW7mNnP/iOgcI+i0UDonaWZW2XBHDM9MLMc9ny5Q2NzUDIZ5/+Xaw0eOfq+cu6Wma3NGPXl3NI8/z4Be0XK5XimTffS82Znb14sbl9NmZ0E+cpQP9QfmZcVxRRsTpPYChp7JgD4Of29zIXw8M5mL3MWGltF9pyC9PYrmmrYIpvccFTFbUrBq2FUAEc9siFGUH/mlEhFcfeZHCDkorbHn+4YhrAXAtn0OyktlRrN6qpqclxYiMjI2vXrPUr/qFCYcuv+9zy71fOa3zwQ8td1zBubJJR7sQns2PccbOQcLkqZc9LlsxO+tfc+JGhE0eOnB5xErMFS8xr6xDD5+wDW4qZOYuWxuIxm2rbuBAWtM3/ARpGMJtPV9XEgmKTQKzESIG0FX8SJkjXJKWIRQidVAobUYpwwLKmSZbD9nPwAL/KzYESaRp50bbU1Tckk6lKuVIoFCYmJuob6vP5fBbgG8/3HTzw+x9+7sb29mRdMk5jNJGa4ZcKUpOi4CPHDo8JrsvlthvuaprZ1r1G+Ryx01oNv/NLAE9WGu7fcmjDp25NpOsIx2CpNaae5uyHKVAiFqGQtnJTlUpJRnXgIU0Nl6PuBOZm8leb+BGFtSzHYeEpIIxhoDS3ZS1bCaE4u6V4BheLeAQ3ZRgvg33AbeGOy7mTSCabZ8wolYsIRzabSqaWLF/6+sj4H3bu597wp27q2bC+AbiL3XFfcxqvE+WxCil6jmlRC2t9hSNvCr+iqTM8Ubr6zs8kU+lMpt6oanSIxGSRkQoEinAZEhr5moBiBElGyNMtPTFJsJLS9K6xYGgBDFrWwUEnEhz9sjmgJbIWzlBTTRqGBNp0KMNKDKMkQROJRKK5qUlImc/ny8ViS0vrxMTEvkLxjV8dOnZgz8+/82DSdZ3GubRwNCtIuUyQdJsiU+7ga6X+9xWjisC33mQffaAtk6mLxeM1vrO2ElVzXqF60qCabdY6TrsGEzeD4ycRUvYDIhJdzBh58Tdbzfkg7FxiVhOe0cDgZBTUKCp+K1AOw1yCI2rmiEsoqKyeQ7P7qHzfL5VKo6OjxWKpbDx439GjlaGBm+vOrW2jw+kFVy5fxtLp0YO/KeXOxyFeAfjBG2LRho8nU6mlVy1LpVLhgbZaemCCW9AHiY7H6Ohl09tpcESByXrJqKOG5qGkaeFzk9JwS6DM4TaNDeawRI//hYckwpKXtVF7mgZjUVCeswLZfC8UD7UmFouhvjQ3+74/WfJKxVJDJlMpLx/yvGfOnu17Zfcnz59e0SE5Q9/xal9py0Dd9TfdVZdJt7W3Z1IJ274yA32H8WC0WicNn2V6tHbf8NCd8Q5h9QMBwpQk0hmkUzbTMRCbo24KT+opLD5RKsn2XduDaqqvbFEoWlIt862+N58QVc2CmgjKpu1hi1o4wngWlBGVUuVyOW/GeG48n8+7rvPmK//Bndi4jK265trmpmZCyMyZM9tmtdm8o+a8ldlAhqGSo4mEHRxcblV3sNuASWlVECJ9PNQUGvW0027TzpIhjK+9/ppVAenjmYRo8RGZjT7izVFnAQdmsdXssJbxGpISVaSjqezkUkrP80qlUi6bLZZK+XzeZuuZTKapqamttc2JOVO2Ab2+wcJMxG23I2wkS1b7XKwu2YqOVQqqfWn7K7aTEI6ovTKNoSENsw6UcooHqfDgxJRS9RRoTcwJai2aBedzTfXUHLKtQmmzgyjLtH+jX60dNTU1FYvFsdEx3/dTyVRdfR36i6n5kfEVDA9yTfkyAGt62m0OvYWiGuNQlPDq+bdalCOAIqnQXSo/4G0E64fBRbXPrt3wKf199DYksgulA85qs8NpWV+tKBgSwoZaOp2OJ+JEmsw1rNQboh3chqdaMMAbrM1/QSA0do/aUXO+w7Z9sChsaagNCqbUjodwbb4XTDMdHftobm0kSJ8ZYDYtsYISHG6pWU/t4VHrt8J4bg4OS6ZREuvw8OxfdKPBODg4ZDtnhNWoHhBzxDEqzBBlvGZQrlWC2HKhVQelKkH3KSQH1Y4Vzs6UbyWzxUKFADEElIIBXJlSDx5psAo7rQLyP4cvfDomc0MZAAAAAElFTkSuQmCC"   # "[scroll] 1" above Refill: screen area (476, 780, 566, 824)
_GEM = {}


def _gem_values():
    if "v" not in _GEM:
        _GEM["v"] = _pic_values(Image.open(io.BytesIO(base64.b64decode(_GEM_PNG))).convert("RGB"))
    return _GEM["v"]


def _gem_score(img, cx, cy, half=22, dx=10, dy=10, step=2):
    """How much the picture around (cx, cy) looks like the gem icon: 0.88-1.0 for gems, under 0.5 for other icons."""
    t, best = _gem_values(), 0
    for x in range(cx - dx, cx + dx + 1, step):
        for y in range(cy - dy, cy + dy + 1, step):
            best = max(best, _pic_score(img.crop((x - half, y - half, x + half, y + half)).resize((20, 20)), t))
    return best


def _refill_costs_one_scroll(img):
    """True only if the line above Refill shows exactly the picture '[scroll] 1' (never a gem, never another number)."""
    want = Image.open(io.BytesIO(base64.b64decode(_COST_PNG))).convert("RGB")
    for x0, y0, x1, y1 in ((4, 4, 40, 40), (62, 4, 82, 42)):    # the scroll; the digit
        t, best = _pic_values(want.crop((x0, y0, x1, y1)).resize((24, 24))), 0
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                v = _pic_values(img.crop((476 + x0 + dx, 780 + y0 + dy, 476 + x1 + dx, 780 + y1 + dy)).resize((24, 24)))
                best = max(best, sum(a * b for a, b in zip(v, t)) if v else 0)
        if best < 0.9:
            return False
    return True


def _rerolls_left():
    """The number next to the scroll at the top right of the Market; None if it is not read the same at least 3 times."""
    for _ in range(3):
        img = screenshot()
        if img is not None:
            got = [t.strip() for t in _ocr_variants(img, (1690, 45, 1790, 90), ((2, False), (2, True), (3, False), (3, True), (4, False), (4, True)))]
            for t in set(got):
                if re.fullmatch(r"\d{1,3}", t) and got.count(t) >= 3:
                    return int(t)
        time.sleep(0.5)
    return None


def _market_rows(img):
    """y of the item names after scrolling, found from the gem icons (77 px below each name); [] if not clear."""
    ys = []
    for tx, ix in _MARKET_COLS:
        for y in range(380, 1040, 6):
            sc = _gem_score(img, ix + 1, y, dx=0, dy=0)
            if sc > 0.6:
                ys.append(max((_gem_score(img, ix + 1, y + d, dx=2, dy=0), y + d) for d in range(-6, 7, 2)))
    ys = sorted((y for sc, y in ys if sc >= 0.85))
    if not ys:
        return []
    first = ys[0] - 80                              # the icon centre is 80 px below the name
    if any(min((y - ys[0]) % 182, -(y - ys[0]) % 182) > 12 for y in ys):
        return []                                   # not one regular grid: do not guess
    while first - 182 >= 300:
        first -= 182
    return [y for y in range(first, 960, 182) if y >= 300]


def _ocr_variants(img, box, sizes):
    """The text in a small part of the picture, read several ways: (enlargement, grey or not) in `sizes`; one string each."""
    pages = []
    for k, grey in sizes:
        c = img.crop(box)
        if grey:
            c = ImageOps.autocontrast(c.convert("L")).convert("RGB")
        c = c.resize((c.width * k, c.height * k), Image.LANCZOS)
        page = Image.new("RGB", (c.width + 80, c.height + 120), c.getpixel((2, 2)))
        page.paste(c, (40, 60))
        pages.append(page)
    return [" ".join(l["text"] for l in lines) for lines in _ocr_many(pages)]


def _price_number(text):
    """The number of a price as read ('IOO' = 100, '1.28K' = 1280); None if it is not clearly a number."""
    t = text.strip(" \"'`,.-_*").translate(str.maketrans("IlO|o", "11010"))
    m = re.fullmatch(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*([KkMmBb]?)", t)
    return float(m.group(1).replace(",", "")) * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[m.group(2).lower()] if m else None


def _market_price(img, ix, ty):
    """Price of a Market card, read four ways; None unless at least three of them give the same number."""
    got = [_price_number(t) for t in _ocr_variants(img, (ix + 28, ty + 62, ix + 150, ty + 104), ((2, True), (3, False), (3, True), (4, False)))]
    return next((n for n in got if n is not None and got.count(n) >= 3), None)


_MARKET_ROWS = [350, 533, 715, 897]   # y of the item names in the Market grid (2 columns)
_MARKET_COLS = [(991, 1011), (1461, 1479)]   # (x of the item name, x of the price icon)


def daily_market():
    """Merchant Guild > Market: buy everything priced in gold and gem items up to MARKET_MAX_GEMS gems, using free refills,
    until MARKET_BUYS purchases. (Tapping an item buys it straight away.)"""
    if not _tasks_go("Market"):
        return
    _market_here()


def _market_cards(img, rows):
    """Unsold Market cards on screen: [(currency 'gold' / 'gems' / None, price or None, x, y of the name)]."""
    lines, out = _read_all(img), []
    for ty in rows:
        for tx, ix in _MARKET_COLS:
            if _find(lines, "Sold Out", (tx - 60, ty - 30, tx + 300, ty + 40)):
                continue
            gold = _count(img, (ix - 15, ty + 70, ix + 15, ty + 95), lambda r, g, b: r > 200 and g > 150 and b < 90)
            gem = _gem_score(img, ix + 1, ty + 80)  # the icon decides, not the name (EXP and Gold are priced in gems)
            money = "gems" if gem >= 0.85 else "gold" if gold > 120 and gem < 0.6 else None
            price = _market_price(img, ix, ty) if money else None
            if price is not None and any(MONEY_RE.search(l["text"]) for l in lines if abs(l["x"] - tx) < 250 and 0 < l["y"] - ty < 110):
                money = price = None
            out.append((money, price, tx, ty))
    return out


def _market_buy(cards, bought):
    """Buy every card priced in gold, then the ones up to MARKET_MAX_GEMS gems; returns the new number of purchases."""
    log("Market: cards: " + (", ".join(f"{'?' if p is None else '%g' % p} {m or 'unknown currency'}" for m, p, _, _ in cards) or "all sold out"))
    good = [(m != "gold", p, x, y) for m, p, x, y in cards if p is not None and (m == "gold" or p <= MARKET_MAX_GEMS)]
    for is_gem, price, tx, ty in sorted(good):
        if bought >= MARKET_BUYS:
            break
        no = H.allow("Market", price) if is_gem else ""
        if no:
            log(f"Market: not bought for {price:g} gems: {no}")
            continue
        _act("market_buy.tap_found", tap, (tx + 70, ty + 30), 1.2)
        _act("market_buy.close_reward", _dismiss)
        after = _read()[1]
        if _find(after, "Insufficient") or _find(after, "Not enough"):
            log(f"Market: not enough {'gems' if is_gem else 'gold'} for {price:g}")
            _act("market_buy.back", _key_back, 1)
            continue
        bought += 1
        H.spent("Market", price, "gems" if is_gem else "gold")
        log(f"Market: bought an item for {price:g} {'gems' if is_gem else 'gold'} ({bought}/{MARKET_BUYS})")
    return bought


def _market_scroll(up=False):
    """Drag the item list, along the gap between its two columns (a tap on a card would buy it)."""
    a, b = (_sc(1395, 480), _sc(1395, 900)) if up else (_sc(1395, 900), _sc(1395, 480))
    _act("market_scroll.swipe", adb, "shell", "input", "swipe", *map(str, a + b), "900")
    _settle(1.2)


def _market_here():
    """On Merchant Guild > Market: buy every item priced in gold and gem items up to MARKET_MAX_GEMS gems, also further
    down the list. Then reroll, only with Jman's own rerolls (cost '[scroll] 1' and the count at the top right at least
    1) or a refill marked Free. An item whose currency or price is not sure is left alone. Stops at MARKET_BUYS."""
    lines = _wait_text("Merchant Guild", (0, 0, 900, 120), timeout=5) or []
    if not _find(lines, "Merchant Guild", (0, 0, 900, 120)):
        _stuck("market", "Market did not open")
        return
    bought, refills, why, left, scrolls = 0, 0, "", None, 0
    while True:
        img = screenshot()
        if img is None:
            why = "no picture of the screen"
            break
        bought = _market_buy(_market_cards(img, _MARKET_ROWS), bought)
        if bought >= MARKET_BUYS:
            break
        top = screenshot()
        _market_scroll()
        img = screenshot()
        if top is not None and img is not None:
            area = (960, 340, 1900, 1040)
            x, y = (i.crop(area).convert("L").resize((94, 70)).tobytes() for i in (top, img))
            if sum(abs(p - q) for p, q in zip(x, y)) / len(x) >= 2:     # the list did move
                rows = _market_rows(img)
                if rows:
                    log("Market: looking further down")
                    bought = _market_buy(_market_cards(img, rows), bought)
                else:
                    log("Market: the rows further down were not clear - left alone")
                _market_scroll(up=True)
                _market_scroll(up=True)
                if bought >= MARKET_BUYS:
                    break
        img = screenshot()
        if img is None or refills >= 30:
            why = "30 rerolls used" if refills >= 30 else "no picture of the screen"
            break
        lines = _read_all(img)
        free = _find(lines, "Free Refill", (250, 820, 600, 900))
        if free:
            log("Market: free refill")
            _act("market_here.press_free_refill", _tap_line, free, wait=1.5)
            refills += 1
            continue
        if scrolls >= MARKET_MAX_REROLLS:
            why = f"{scrolls} rerolls used, the most you allow"
            break
        now = _rerolls_left()
        if left is not None and now is not None and now >= left:
            why = f"the reroll number did not go down ({left} -> {now})"
            break
        if now is None or now < 1:
            why = "no rerolls left" if now == 0 else "the reroll number (top right) could not be read"
            break
        if not _refill_costs_one_scroll(img):
            why = "the refill does not cost exactly 1 reroll scroll"
            break
        button = _find(lines, "Refill", (380, 835, 640, 900))
        if not button:
            why = "Refill button not read"
            break
        refills, scrolls = refills + 1, scrolls + 1
        left = now
        log(f"Market: reroll {refills} ({now} left before it)")
        _act("market_here.press_refill", _tap_line, button, wait=1.8)
    log(f"Market: {bought} purchase(s), {refills} reroll(s)")
    _MARKET_RUN["bought"] += bought
    if bought < MARKET_BUYS:
        _skip("Market", f"{bought} of {MARKET_BUYS} items bought: {why}")


NINJA_TREASURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ninja_treasure.png")   # 24x24 picture of it
_NINJA_TEMPLATE = {}


def _pic_values(im):
    """RGB values of a 24x24 picture, brightness taken out and scaled, so two of them can be compared."""
    v = im.convert("RGB").tobytes()
    mean = sum(v) / len(v)
    v = [a - mean for a in v]
    size = sum(a * a for a in v) ** 0.5
    return [a / size for a in v] if size else None


def _pic_score(im, t):
    """sum(a * b for a, b in zip(_pic_values(im), t)), but several times faster (t is itself such a list, so it adds up to 0)."""
    v = im.convert("RGB").tobytes()
    if not hasattr(math, "sumprod"):
        v = _pic_values(im)
        return sum(a * b for a, b in zip(v, t)) if v else 0
    v = list(v)
    total = sum(v)
    size = math.sumprod(v, v) - total * total / len(v)
    return math.sumprod(v, t) / math.sqrt(size) if size > 0 else 0


def _ninja_treasure_hits(img, badges=None):
    """The "ninja treasure" (dark blue barrel heaped with gold coins, red-leaf tag, red '!' badge at its top right):
    [(badge, tap point)] for every red badge that has one at its lower left."""
    if "v" not in _NINJA_TEMPLATE:
        try:
            _NINJA_TEMPLATE["v"] = _pic_values(Image.open(NINJA_TREASURE))
        except Exception as e:
            _NINJA_TEMPLATE["v"] = None
            log(f"ninja_treasure.png could not be read ({e}) - ninja treasures cannot be recognised")
    t = _NINJA_TEMPLATE["v"]
    if not t:
        return []
    if img.size != (1920, 1080):
        img = img.resize((1920, 1080))
    out = []
    for bx, by in (_red_badges(img) if badges is None else badges):
        best = (0, None)
        for x in range(bx - 97, bx - 56, 4):
            for y in range(by + 45, by + 86, 4):
                if x < 35 or y < 35 or x > 1885 or y > 1045:
                    continue
                score = _pic_score(img.crop((x - 35, y - 35, x + 35, y + 35)).resize((24, 24)), t)
                best = max(best, (score, (x, y)))
        if best[0] >= 0.7:
            out.append(((bx, by), best[1]))
    return out


def _paid_near(lines, point):
    """A paid word or a price within 40 px above/below AND 150 px left/right of the point.
    A headline across the page without a price ('Recharge daily to get great gift', 1256 px wide) is not a button."""
    x, y = point
    return any((l["w"] <= 700 or MONEY_RE.search(l["text"])) and l["y"] - 40 <= y <= l["y"] + l["h"] + 40 and l["x"] - 150 <= x <= l["x"] + l["w"] + 150 and _is_paid(l["text"])
               for l in lines)


def _claim_chests(ninja_only=False):
    """Tap every ninja treasure (picture match) and every other reward chest (blue gift box, gold chest) that has a red
    '!' badge on the screen. Returns how many were claimed (their badge went away).
    ninja_only: only the ninja treasures."""
    seen, done, last = [], 0, None
    for _ in range(9):
        img = screenshot()
        if img is None:
            return done
        badges = _red_badges(img)
        if last:                                    # did the one just tapped lose its badge?
            (bx, by), hit, name = last
            if any(abs(bx - x) < 12 and abs(by - y) < 12 for x, y in badges):
                log(f"{name} at {hit} tapped, but its red badge is still there")
            else:
                log(f"{name} claimed at {hit}")
                done += 1
            last = None
        fresh = [b for b in badges if not any(abs(b[0] - x) < 12 and abs(b[1] - y) < 12 for x, y in seen)]
        treasures = dict(_ninja_treasure_hits(img, fresh))
        lines = None
        for bx, by in sorted(fresh, key=lambda b: b not in treasures):      # ninja treasures first
            if (bx, by) in treasures:
                hit, name = treasures[(bx, by)], "Ninja treasure"
            elif ninja_only:
                continue
            else:
                cx, cy = bx - 40, by + 35
                box = (cx - 35, cy - 30, cx + 35, cy + 30)
                blue = _count(img, box, lambda r, g, b: b > 150 and r < 110 and g < 170)
                gold = _count(img, box, lambda r, g, b: r > 220 and g > 160 and b < 90)
                big = _count(img, (bx - 110, by - 10, bx, by + 110), lambda r, g, b: r > 190 and g > 140 and b < 100)
                if not ((blue > 300 and gold > 150) or big > 900):    # blue gift box, or the gold treasure chest
                    continue
                hit, name = ((cx, cy) if blue > 300 else (bx - 55, by + 55)), "Reward chest"
            seen.append((bx, by))
            if lines is None:
                lines = _read_all(img)
            if _paid_near(lines, hit):
                log(f"{name} at {hit} left alone: a price or paid button is right next to it")
                continue
            last = ((bx, by), hit, name)
            break
        if not last:
            return done
        priced = _offer_popup(lines)                # the page itself shows prices: then "back" would close the menu
        log(f"{name} found - tapping {hit}")
        tap(hit, 1.2)
        if priced:
            _close_reward()
        else:
            _dismiss()
    return done


def _close_reward():
    """Close a 'Congratulations!' screen by tapping the blank spot; never presses back (for pages that show prices)."""
    for i in range(4):
        img, lines = _read()
        if _find(lines, "Congratulations") or _find(lines, "Tap anywhere blank") or (img is not None and _congrats_visible(img)):
            tap(D_BLANK, 1)
        elif i:
            return
        else:
            time.sleep(0.5)


_PAGE = {"n": 0, "nothing": False, "tried": []}                     # treasures claimed when the current page was opened


def _plain_treasures(img):
    """Tap points of ninja treasures anywhere on the page, with or without a red badge. First a quick look at a small copy
    of the screen, then the best places at full size. Real ones score 0.76 or more, everything else on saved screens 0.58
    or less."""
    try:
        t = Image.open(NINJA_TREASURE)
        small, full = _pic_values(t.resize((8, 8))), _pic_values(t)
    except Exception:
        return []
    if img.size != (1920, 1080):
        img = img.resize((1920, 1080))
    s = img.resize((219, 123), Image.BOX)           # the 70 px treasure becomes 8 px
    found = []
    for y in range(11, 115):
        for x in range(34, 211):                    # not the tabs on the left
            found.append((_pic_score(s.crop((x, y, x + 8, y + 8)), small), int((x + 4) * 8.767), int((y + 4) * 8.78)))
    looked, out = [], []
    for _, cx, cy in sorted(found, reverse=True)[:300]:
        if any(abs(cx - a) < 45 and abs(cy - b) < 45 for a, b in looked):
            continue
        looked.append((cx, cy))
        best = (0, None)
        for x in range(max(35, cx - 12), min(1885, cx + 13), 3):
            for y in range(max(35, cy - 12), min(1045, cy + 13), 3):
                best = max(best, (_pic_score(img.crop((x - 35, y - 35, x + 35, y + 35)).resize((24, 24)), full), (x, y)))
        if best[0] >= 0.72:
            out.append(best[1])
        if len(looked) >= 8:
            break
    return out


_CAT_PNG = "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAIAAABvFaqvAAAFtElEQVR4nDWUS2xcVx3Gv/855965c2fGM/b4hR0bx47jxHZeBUKSktKCiBQipYgWgYhEsmBRqRISWyRAQuK1RbCrkCKohAJCApUFVEmlhKQQ0rxDkjZx6vg1znhm7rzunXvvOefPIvRbfMufvsVPH5068zMDsiSJJABrrSudXaNjJ14+4EnnT+/ev/PxQ9OrWB1pToyOrdWu4wmWYCKGkJLZWmsUtDbWMhGRtNZCFuCOfXpw6sCLM1CmeOGiCevWxoZjtqZZr6RJWB6adJwsGAIqilowSSbbr2yaOKRSTo1NrOyT3oQV5Y16cvPyE7f7wUThQRIt9bTjZbxmo9LtNAm2XlstlcdJql5Ye3FueO+O6Su3asqkEZGS0rGi5GQmCT7r5EEV98/+8/DI3a+NFstfPfjW5Q9u3LsXhS3LRoAQNqNeVBwonj7+0mudxroU54KqssYwKemOuN42JtcyW216sNUg8Le5uHZrMe798Lunf/mXd3zHmZ2aymVyH6+vfbi09K2Tr564/1997s/61ZPPwrZiViIzLtwxEi6xZLbMZC103FI6IpPm52YGDiy+deI4YAEBECCYNSVG/6EnJrZ7FsxauZlxOEMWsJalEMQAJLGxaaOXzfjff9M9fAjkARawMD0LCCmJHGSkOn1GHfpsev5ieuWaEt42SxIsAWlZkJAmjTut1Wa7GhR35Y681GnVLl08H/WSfft3T2+fIKDTal39z81W0Nyzb3FmbrGzudHttBULh0jCSkABMokbOr7+yufH/KOHD3xujhmNIBmfHCsU/Js375WHy8W+3I3bNwt92dkdU+12BJvs3L2wc25KCUCQIAKD4ritcO2nP3ltbvcCLOKg3l5Z7hdqfG5GZJypqWkbhabVPnLoiJQEIA2a8cb6QL7wmfldiqXHpEgIBgfBnVNf3zk3vwjbCxvN9tK64wop2BacXrXJkeZeZFMtczlI8sZGTFDjSMPKwXxRCeUxhNGJNq0oaq4sa9Pu1KvVzcfLrpIjo9uFJOHlsrmcbreFMyqUY8KuyHoik+VsEkuuaPP+3XtKCEfrONFbbHWahm+fe++FHdP79yyM7Z5d+v3b9vatgS9+gTw3k8+q/j5YZiNVfzlOTdyOk2aY3Lp9+cJ7d678S1mr03TLmF5j60nUDRrN5MNHj4+fPCbyhfbdu/kbN9bPnu2fHO0N9G/15Wi2NDY6unJlOa52JpJo5eFHuTTNJsnOsKviuKJNHFSXmo1VpTzfLz1aWe5W657mzAv7N7tBUqnI5aX67aA6YOYPTsdqtlq9uvmPrj9UrgnVGB4WM1P7DdPr3/ldtfJRJ1gDBIBueynsPv7R9944/qWj+VKfGuhP2k3dagRPV8PNSw7eefo09KcPupmTKlvKloaNUNOz26VQaqv6qNPcECQtYE3oCIYRP//1byYmy8de/ybI84tjAA3OA8nRtcuDZbkxOD3LfQ0h18JW41MjX86VCjZJVau+RiAmIgInXSlsf6nMOhienARlAcL/w3DHxl/58XDnRlj/rT8yJFU7qK1k/RKEAEEIIiLBkNbENm0T2M/4eT8rM+5z1z9hPW/rpH8r5lcV+mobW77/pBn8YmX170awIJJEAgSre4C1VhNYp/HK0kMgBZJPFoVg6Oq7bP4KLwzXLxX8h14+KY/4GXXt3tXz6vktCGILQ2AAzMYY8fTJv4EYGAGOA08ABzSt+vfZ1jE0rstKzS0KWOFopyw33r/9RwUmBjEbcEKwDNaGF3a5X3k5BiegNrAGPAPywH2oihh4E7wWb/5K37/lL2wIuFKYA3sCAZIgYhuz6QFMTEPF+I1v25mJBI01hBeAJjAIWGALyAAWNJid+4E3fkpQnqOI09WRiYogIYgAE7PtsWi52eaZb7T2zve6qy2je7b6IF29BEwCNWAbsBcoAdfdXKKmTsM5Q0JZN3nWwP8AcQcU303dhKMAAAAASUVORK5CYII="    # 24x24 picture of 70x70 px: the head of the lucky cat (Today's Rewards)
_CAT = {}


def _cats(img, limit=0.85):
    """Tap points of the lucky cat (Jman: claim it wherever it shows, like the ninja treasure). The closest other thing on the
    saved screens scores 0.71, the cat of the village's Merchant Guild 0.77."""
    if not _CAT:
        t = Image.open(io.BytesIO(base64.b64decode(_CAT_PNG))).convert("RGB")
        _CAT["small"], _CAT["full"] = _pic_values(t.resize((8, 8))), _pic_values(t)
    if img.size != (1920, 1080):
        img = img.resize((1920, 1080))
    s = img.resize((219, 123), Image.BOX)
    found = sorted(((_pic_score(s.crop((x, y, x + 8, y + 8)), _CAT["small"]), int((x + 4) * 8.767), int((y + 4) * 8.78))
                    for y in range(8, 115) for x in range(34, 211)), reverse=True)[:80]
    looked, out = [], []
    for _, cx, cy in found:
        if any(abs(cx - a) < 25 and abs(cy - b) < 25 for a, b in looked):
            continue
        looked.append((cx, cy))
        best = max((_pic_score(img.crop((x - 35, y - 35, x + 35, y + 35)).resize((24, 24)), _CAT["full"]), (x, y))
                   for x in range(max(35, cx - 12), min(1885, cx + 13), 3) for y in range(max(35, cy - 12), min(1045, cy + 13), 3))
        if best[0] >= limit and not any(abs(best[1][0] - a) < 60 and abs(best[1][1] - b) < 60 for a, b in out):
            out.append(best[1])
        if len(looked) >= 8:
            break
    return out


def _cat_allowed(lines):
    """Not on the village (the Merchant Guild has a cat too) and not on Tasks (a cat above the points)."""
    return _home_score(lines) < 2 and not (_find(lines, "Achievements", (0, 300, 330, 600)) and _find(lines, "Weekly", (0, 200, 330, 450)))


def _claim_plain(only_cats=False):
    """Tap the ninja treasures that have no red badge (Jman: yes), one try each per visit, never next to a price.
    Counts only the ones that bring up the reward screen. The lucky cat counts as one too; only_cats: nothing else."""
    done = 0
    for _ in range(4):
        img = screenshot()
        if img is None:
            return done
        pts = [q for q in ([] if only_cats else _plain_treasures(img)) + _cats(img) if not any(abs(q[0] - x) < 30 and abs(q[1] - y) < 30 for x, y in _PAGE["tried"])]
        if not pts:
            return done
        pt = pts[0]
        _PAGE["tried"].append(pt)
        lines = _read_all(img)
        cat = any(abs(pt[0] - x) < 30 and abs(pt[1] - y) < 30 for x, y in _cats(img))
        if cat and not _cat_allowed(lines):
            continue
        name = "Lucky cat" if cat else "Ninja treasure"
        if _paid_near(lines, pt):
            log(f"{name} at {pt} left alone: a price or paid button is right next to it")
            continue
        log(f"{name} without a red badge - tapping {pt}")
        before, priced = {l["text"] for l in _read()[1]}, _paid_screen(lines)
        tap(pt, 1.2)
        got = False
        for _ in range(3):
            img, now = _read()
            if not priced and _paid_screen(now):
                log("Paid screen opened by mistake - backing out")
                _key_back(1)
                return done
            if _find(now, "Congratulations") or _find(now, "Tap anywhere blank") or (img is not None and _congrats_visible(img)):
                got = True
                break
            time.sleep(0.5)
        if got:
            log(f"{name} claimed at {pt}")
            _close_reward()
            done += 1
            continue
        log(f"{name} at {pt}: no reward screen came (not ready, or already taken)")
        after = {l["text"] for l in _read()[1]}
        if before and len(before & after) < 0.5 * len(before | after):
            _key_back(1)                            # something else opened: close it
            return done
    return done


def _page_scan():
    """A page was just opened: claim every badged treasure on it, and remember how many (see _page_treasures)."""
    _PAGE["n"] = 0
    _PAGE["n"] = _claim_chests() + _claim_plain()


def _page_treasures():
    """Treasures claimed on this page, counting the ones already taken when it opened."""
    return _PAGE["n"] + _claim_chests() + _claim_plain()


def _claim_badged_tabs(x_badge=218):
    """In a menu with tabs down the left side: open every tab that has a red badge, press its gold Claim buttons
    and any badged reward chest."""
    done = set()
    for _ in range(8):
        img = screenshot()
        if img is None:
            return
        tabs = [(bx, by) for bx, by in _red_badges(img) if abs(bx - x_badge) < 25 and by not in done]
        if not tabs:
            return
        bx, by = tabs[0]
        done.add(by)
        _act("claim_badged_tabs.tap_found", tap, (110, by + 25), 1.2)
        _act("claim_badged_tabs.claim_golds", _claim_golds, (300, 120, 1900, 1040))
        _act("claim_badged_tabs.treasures", _claim_chests)


D_NINJA = (1500, 990)                               # home bottom bar "Ninja"
_GEAR_X = (130, 292)                                # the gear grid on the Ninja screen (2 columns x 5 rows)
_GEAR_Y = (165, 279, 393, 510, 624)


def _gear_levels(img):
    """{(col,row): level} of every piece in the grid (accessories are weeded out when tapped: they don't open Gear Development).
    The small '+N' labels are cut out, turned black-on-white and read in one go; misses are read one by one."""
    px = img.load()
    cells = [(c, r) for r in range(len(_GEAR_Y)) for c in range(len(_GEAR_X))    # pink-background = accessory: skipped
             if sum(1 for xx in range(_GEAR_X[c] + 10, _GEAR_X[c] + 48, 2) for yy in range(_GEAR_Y[r] + 25, _GEAR_Y[r] + 55, 2)
                    if px[xx, yy][0] > 190 and px[xx, yy][1] < 120 and px[xx, yy][2] > 160) < 50]

    def label(c, r):
        x0, y0 = _GEAR_X[c] - 54, _GEAR_Y[r] - 47
        crop = img.crop((x0, y0, x0 + 90, y0 + 36))
        px = crop.load()
        for yy in range(crop.height):
            for xx in range(crop.width):
                R, G, B = px[xx, yy]
                px[xx, yy] = (0, 0, 0) if (R > 190 and G > 160 and B < 130) else (255, 255, 255)
        return crop.resize((270, 108))

    def num(t):
        m = re.search(r"(\d+)", t.replace(" ", ""))
        return int(m.group(1)) if m else None

    canvas = Image.new("RGB", (1920, 1080), (255, 255, 255))
    for c, r in cells:
        canvas.paste(label(c, r), (100 + c * 700, 60 + r * 200))
    levels = {}
    for l in ocr_lines(canvas):
        c, r = (0 if l["x"] < 700 else 1), (l["y"] - 20) // 200
        if (c, r) in cells and num(l["text"]) is not None:
            levels[(c, r)] = num(l["text"])
    for c, r in cells:
        if (c, r) not in levels:
            one = Image.new("RGB", (1920, 1080), (255, 255, 255))
            one.paste(label(c, r).resize((540, 216)), (700, 400))
            got = [num(l["text"]) for l in ocr_lines(one) if num(l["text"]) is not None]
            if got:
                levels[(c, r)] = got[0]
    return levels


GEAR_NINJA = "Sasuke"          # whose gear is refined (Itachi is maxed out)
GEAR_NINJA_CARD = (1555, 940)   # that ninja's card in the bottom row: the one directly left of Itachi (Jman)


def _ninja_shown(name):
    """True if the big name on the Ninja screen reads as `name` (it is in a fancy font, so it is read several ways)."""
    img = screenshot()
    return img is not None and any(_fuzzy_in(t, name) for t in _ocr_variants(
        img, (480, 175, 760, 262), ((1, True), (2, False), (2, True), (3, False), (3, True))))


def _selected_card(img):
    """x of the selected card in the bottom row of the Ninja screen: it is darkened and has an orange tick. None if unclear."""
    px, y0, y1 = img.load(), 936, 980
    cols = [sum(1 for y in range(y0, y1, 2) if px[x, y][0] > 215 and 90 < px[x, y][1] < 185 and px[x, y][2] < 80) for x in range(300, 1900, 2)]
    found, i = [], 0
    while i < len(cols):
        j = i
        while j < len(cols) and cols[j]:
            j += 1
        if 10 <= j - i <= 20 and sum(cols[i:j]) >= 50:              # about 30 px wide
            x = 300 + i + j
            dark = [sum(px[a, b]) / 3 for a in range(max(x - 50, 0), min(x + 51, 1920), 5) for b in range(880, 1000, 6)]
            if sum(dark) / len(dark) < 100:
                found.append(x)
        i = max(j, i + 1)
    return found[0] if len(found) == 1 else None


def _gear_ninja_ok():
    """Is GEAR_NINJA the ninja shown? Either his name is read, or his card (left of Itachi's) is the selected one and the name
    does not look like Itachi."""
    if _ninja_shown(GEAR_NINJA):
        log(f"Gear: {GEAR_NINJA} is shown (name read)")
        return True
    img = screenshot()
    x = _selected_card(img) if img is not None else None
    if x is None or abs(x - GEAR_NINJA_CARD[0]) > 35:
        log(f"Gear: selected card at {x}, {GEAR_NINJA}'s is at {GEAR_NINJA_CARD[0]}")
        return False
    names = _ocr_variants(img, (480, 175, 760, 262), ((1, True), (2, False), (2, True), (3, False), (3, True)))
    if any(difflib.SequenceMatcher(None, "itachi", "".join(c for c, _ in _plain(t))).ratio() >= 0.5 for t in names):
        log(f"Gear: the name still looks like Itachi ({names})")
        return False
    log(f"Gear: {GEAR_NINJA}'s card is the selected one (tick at {x}, name read as {names})")
    return True


def _gear_open_lowest(verb):
    """Ninja screen -> the ninja in GEAR_NINJA (its name must be read) -> Gear Development of the lowest piece. True if open."""
    lines = _act("gear_open_lowest.open_d_ninja", _open, D_NINJA, "Remove All")
    if not lines:
        _stuck(_DAILY_STEP, "Ninja screen did not open")
        return False
    if not _gear_ninja_ok():
        _act("gear_open_lowest.tap_gear_ninja_card", tap, GEAR_NINJA_CARD, 1.5)
        if not _gear_ninja_ok():
            _skip("Gear", f"{GEAR_NINJA} could not be confirmed as the ninja shown - nothing {verb}")
            return False
    img = screenshot()
    levels = _gear_levels(img)
    if not levels:
        _stuck(_DAILY_STEP, "could not read the gear levels")
        return False
    opened = False
    for (c, r), lv in sorted(levels.items(), key=lambda kv: kv[1]):   # lowest first
        _act("gear_open_lowest.tap_found", tap, (_GEAR_X[c], _GEAR_Y[r]), 0.4)          # -> "Gear Details" pop-up (Remove / Develop / Replace)
        lines = _wait_text("Gear Details", timeout=3)
        dev = _find(lines, "Develop", (750, 820, 1050, 900)) if lines else None
        if dev:
            _act("gear_open_lowest.press_develop", _tap_line, dev, wait=0.4)                # Develop (never Remove or Replace)
            if _wait_text("Gear Development", timeout=3):
                opened = True
        elif lines:
            _act("gear_open_lowest.back", _key_back, 1)                            # not gear: close the pop-up, touch nothing
        if opened:
            log(f"Gear: lowest gear piece is +{lv} - opened")
            break
    if not opened:
        _stuck(_DAILY_STEP, "no gear piece opened")
        return False
    return True


def daily_gear():
    """Ninja -> Sasuke (nothing is refined unless the name says so) -> the gear piece with the lowest level -> Refine -> Quick Add -> Refine. Nothing else in gear
    is ever pressed (your rule: only Refine)."""
    if not _gear_open_lowest("refined"):
        return
    _act("gear.tap_345_240", tap, (345, 240), 0.8)                            # Refine tab
    if not _wait_text("Select materials", timeout=3):
        _stuck(_DAILY_STEP, "Refine tab did not open")
        _act("gear.back", _key_back, 1)
        return
    _act("gear.tap_1260_906", tap, (1260, 906), 1)                             # Quick Add
    _act("gear.tap_1563_906", tap, (1563, 906), 1.5)                           # Refine
    log("Gear: Refine pressed once")
    img, lines = _read()
    if _find(lines, "Insufficient") or _find(lines, "Purchase") or _find(lines, "Not enough"):
        log("Gear: not enough materials/coins to refine")
        _act("gear.back_2", _key_back, 1)
    _act("gear.close_reward", _dismiss)
    _act("gear.tap_1710_125", tap, (1710, 125), 0.8)                           # close Gear Development


D_ADVENTURE = (295, 620)
MODES_SKIP = ("renegade", "dispatch")   # never opened by the badge pass (own steps / skipped)


def _start_button(img, lines):
    """Where the mode's start button is: a 'Challenge'/'Start'/'Fight'/'Enter' text, else the centre of a big
    red-lettered button in the lower right (Lost Tower draws 'Challenge' in fancy red letters OCR can't read)."""
    for w in ("Challenge", "Start", "Fight", "Enter"):
        l = _find(lines, w, (900, 700, 1920, 1080))
        if l:
            return (l["x"] + l["w"] // 2, l["y"] + l["h"] // 2)
    px, xs, ys = img.load(), [], []
    for y in range(800, 1060, 4):
        for x in range(1000, 1900, 4):
            r, g, b = px[x, y]
            if r > 170 and g < 70 and b < 70:
                xs.append(x)
                ys.append(y)
    if len(xs) > 80:
        return (sum(xs) // len(xs), sum(ys) // len(ys))
    return None


COTW_FLOORS = 5               # Call of the Wind: floors to clear per day (the daily needs 5)


def _cotw_cleared(lines):
    l = _find(lines, "Floors Cleared")
    m = re.search(r"(\d+)\s*$", l["text"].replace("O", "0")) if l else None
    return int(m.group(1)) if m else None


def _call_of_the_wind():
    """Clear floors until 'Floors Cleared Today' reaches COTW_FLOORS: Challenge -> line-up Challenge -> Skip -> results."""
    for _ in range(COTW_FLOORS + 3):
        lines = _wait_text("Floors Cleared", timeout=5)
        done = _cotw_cleared(lines) if lines else None
        if done is None:
            _stuck(_DAILY_STEP + "_wind", "Call of the Wind: can't read Floors Cleared Today")
            return
        if done >= COTW_FLOORS:
            log(f"Call of the Wind: {done} floors cleared today - done")
            return
        _act("call_of_the_wind.tap_1780_1000", tap, (1780, 1000), 0.5)                      # round Challenge button
        lu = _wait_text("Lineup", (700, 960, 1600, 1080), timeout=5)
        c = _find(lu, "Challenge", (1500, 950, 1920, 1080)) if lu else None
        if not c:
            _stuck(_DAILY_STEP + "_wind", "Call of the Wind: line-up screen did not open")
            return
        _act("call_of_the_wind.press_challenge", _tap_line, c, wait=0.3)
        need = COTW_FLOORS - done                   # floors still to clear today
        fights, in_fight = 0, False                 # hard counter: the game goes on to the next floor by itself
        end = time.time() + 60 * (need + 1)
        while time.time() < end:
            img, lines = _read()
            if _find(lines, "Floors Cleared"):
                break
            if _find(lines, "Continue to exit"):
                c = _find(lines, "Cancel")          # never leave a running floor here
                if c:
                    _act("call_of_the_wind.press_cancel", _tap_line, c, wait=0.5)
                continue
            if img is not None and _battle_ui_visible(img):
                if not in_fight:
                    fights += 1
                    in_fight = True
                    end = max(end, time.time() + 420)  # each floor fight gets up to 7 min (fight 1 once took 5)
                    log(f"Call of the Wind: floor fight {fights} of {need}")
                    if fights > need:               # 5 floors done today: leave instead of fighting on
                        log(f"Call of the Wind: {COTW_FLOORS} floors done - stopping")
                        go_home()                   # pause -> exit -> "Continue to exit?" Confirm
                        return
                p = _skip_point(img)
                if p:
                    _act("call_of_the_wind.tap_found", tap, p, 0.5)
                time.sleep(0.3)
                continue
            if in_fight and fights >= need:         # the 5th floor just ended: leave before the next one starts
                log(f"Call of the Wind: {COTW_FLOORS} floors done - exiting")
                _act("call_of_the_wind.tap_d_blank", tap, D_BLANK, 0.5)
                go_home()                           # pause/back -> "Continue to exit?" Confirm -> village
                return
            in_fight = False
            if _find(lines, "Tap anywhere") or _find(lines, "Victory") or _find(lines, "Failed") or _congrats_visible(img):
                _act("call_of_the_wind.tap_d_blank_2", tap, D_BLANK, 0.8)
                continue
            time.sleep(0.4)
        else:
            _stuck(_DAILY_STEP + "_wind", "Call of the Wind: fight did not come back")
            return
        if fights >= need:
            return                                  # never more than 5 per run, whatever the counter reads


def _attempts_left(lines):
    a = _find(lines, "Attempts Left")
    m = re.search(r"(\d+)\s*$", a["text"].replace("O", "0")) if a else None
    return int(m.group(1)) if m else None


def daily_assault():
    """Ninja Village -> Renegade Assault: use every daily attempt with Challenge + Skip (never Sweep)."""
    if not _act("assault.open_d_village", _open, D_VILLAGE, "Renegade", (400, 780, 800, 920)):
        _stuck(_DAILY_STEP, "Ninja Village did not open")
        return
    _act("assault.tap_590_820", tap, (590, 820), 0.5)                            # Renegade Assault button
    lines = _wait_text("Attempts Left", timeout=5)
    if not lines:
        _stuck(_DAILY_STEP, "Renegade Assault did not open")
        return
    left = _attempts_left(lines)
    if left is None or left <= 0:
        log(f"Renegade Assault: attempts left {left} - done")
        return
    c = _find(lines, "Challenge", (1450, 760, 1750, 870))   # always Challenge (Sweep doesn't progress the stages)
    if not c:
        _stuck(_DAILY_STEP, "Renegade Assault: Challenge button not found")
        return
    _act("assault.press_challenge", _tap_line, c, wait=0.5)
    fights = 0
    while fights < left:
        lu = _wait_text("Quick Deploy", timeout=4) or _read()[1]
        q = _find(lu, "Quick Deploy")
        if q:
            _act("assault.press_quick_deploy", _tap_line, q, wait=0.8)                  # Quick Deploy first (your rule), then start the match
        p = _find(_read()[1], "Challenge", (900, 700, 1920, 1080))
        if p:
            _act("assault.press_challenge_2", _tap_line, p, wait=1)                    # line-up screen Challenge
        _act("assault.skip", _skip_asap, D_FIGHT_BUTTON, 20)
        fights += 1
        log(f"Renegade Assault: fight {fights} of {left}")
        res = None                                  # Victory -> Next goes straight to the next stage (saves time)
        end = time.time() + 90
        while time.time() < end and not res:
            img, l2 = _read()
            res = _find(l2, "Next") or (_find(l2, "Tap anywhere") and "blank")
        if res is None:
            _stuck(_DAILY_STEP, "Renegade Assault: no result screen")
            return
        if res != "blank" and fights < left:
            _act("assault.press_next", _tap_line, res, wait=0.8)                # Next -> next stage line-up
            continue
        _act("assault.tap_d_blank", tap, D_BLANK, 1)                             # last one (or a loss): back to the Assault screen
        lines = _wait_text("Attempts Left", timeout=6) or []
        rest = _attempts_left(lines)
        if not rest:
            break
        c = _find(lines, "Challenge", (1450, 760, 1750, 870))
        if not c:
            break
        _act("assault.press_challenge_3", _tap_line, c, wait=0.5)
    log(f"Renegade Assault: {fights} fight(s) done")


def daily_wind():
    """Call of the Wind on its own (not only when its badge shows): clear floors until 5 today, then stop."""
    lines = _act("wind.open_d_adventure", _open, D_ADVENTURE, "Lost Tower")
    l = _find(lines, "Call of the Wind") if lines else None
    if not l:
        _stuck(_DAILY_STEP, "Call of the Wind not found on the Adventure screen")
        return
    _act("wind.press_call_of_the_wind", _tap_line, l, wait=0.8)
    _call_of_the_wind()


def daily_modes():
    """Adventure screen: every mode with a red badge (except the skipped ones) is opened, a fight is started and
    quit as soon as it runs, which is enough for the badge/daily to count."""
    tried = set()
    for _ in range(6):
        if not _act("modes.open_d_adventure", _open, D_ADVENTURE, "Lost Tower"):
            _stuck(_DAILY_STEP, "Adventure screen did not open")
            return
        img, lines = _read()
        target = None
        for bx, by in _red_badges(img):
            near = [l for l in lines if abs(l["y"] + l["h"] // 2 - by) < 90 and -400 < l["x"] - bx < 120 and len(l["text"]) > 4]
            if not near:
                continue
            l = min(near, key=lambda l: abs(l["y"] - by) + abs(l["x"] + l["w"] - bx) / 3)
            name = _norm(l["text"])
            if any(s in name for s in MODES_SKIP) or name in tried:
                continue
            target = (name, l)
            break
        if not target:
            return
        name, l = target
        tried.add(name)
        log(f"Mode with badge: {l['text']}")
        _act("modes.press_found", _tap_line, l, wait=0.8)
        end = time.time() + 4
        while True:                                 # look until the mode has loaded and its start button shows
            img, lines = _read()
            p = _start_button(img, lines) if img is not None else None
            if p or time.time() > end:
                break
        _act("modes.treasures", _claim_chests)                             # badged reward chests in the mode (e.g. Lost Tower "Today's Rewards")
        img, lines = _read()
        if "lost" in name or "iost" in name:        # Lost Tower: only claim its treasure ("Today's Rewards")
            t = _find(lines, "Today", (900, 450, 1250, 650))
            if t:
                _act("modes.tap_today", tap, (t["x"] + t["w"] // 2, t["y"] - 50), 1)
                _act("modes.close_reward", _dismiss)
            go_home()
            continue
        if "rea" in name or "difficulty" in name or "dity" in name:   # Realm Adventure: Sweep + chests, no fights
            s = _find(lines, "Sweep")
            if s:
                _act("modes.press_sweep", _tap_line, s, wait=1)
                c = _find(_read()[1], "Confirm")
                if c:
                    _act("modes.press_confirm", _tap_line, c, wait=1)
                _act("modes.close_reward_2", _dismiss)
            for p in ((525, 905), (760, 905), (990, 905), (1490, 150)):   # the 3 stamina chests + the map treasure
                _act("modes.tap_found", tap, p, 0.8)
                _act("modes.close_reward_3", _dismiss)
            _act("modes.treasures_2", _claim_chests)
            go_home()
            continue
        if _find(lines, "Floors Cleared") or "wind" in name:
            _call_of_the_wind()                     # this one needs 5 floors really cleared, not start-and-quit
            go_home()
            continue
        if not p and (_find(lines, "Floors Cleared") or _find(lines, "Auto-select")):
            p = (1780, 1000)                        # Call of the Wind: round Challenge button OCR can't read
        if not p and _find(lines, "Sweep"):         # Ninja Training: Sweep All (free sweeps) instead of a fight
            log(f"{l['text']}: Sweep All")
            _sweep_all()
            go_home()
            continue
        if not p:
            _stuck(_DAILY_STEP + "_" + name.replace(" ", "_")[:20], f"no start button found in {l['text']}")
            go_home()
            continue
        _act("modes.tap_found_2", tap, p, 1)
        for _ in range(6):                          # line-up / pre-battle screens until the fight runs
            img, lines = _read()
            if img is not None and _battle_ui_visible(img):
                break
            nxt = _find(lines, "Challenge", (900, 700, 1920, 1080)) or _find(lines, "Confirm", (900, 700, 1920, 1080))
            if nxt:
                if _find(lines, "Pre-Battle"):
                    wait_for_beast(30)
                _act("modes.press_challenge", _tap_line, nxt, wait=1)
            else:
                time.sleep(0.7)
        if "training" in name or "ninjat" in name:  # Ninja Training: really fight (3 a day), skipping each
            for k in range(3):
                if k:
                    img, lines = _read()
                    p = _start_button(img, lines)
                    if not p:
                        break
                    _act("modes.tap_found_3", tap, p, 1)
                _act("modes.skip", _skip_asap, D_FIGHT_BUTTON, 20)
                if _wait_text("Tap anywhere", timeout=60):
                    _act("modes.tap_d_blank", tap, D_BLANK, 1)
        go_home()                                   # pauses and exits the fight


# never opened by the badge sweep: skipped / yours / done by their own step (Ninja Village = member tab is off limits)
# village-screen Ninja Training is off limits (the one inside Adventure is the daily quest and is done)
BADGE_SKIP = ("training", "ninja t", "chat", "arena", "squad", "assembly", "quad", "rankings", "village", "recruitment")


def daily_badges():
    """Last sweep: tap every red-badged icon on the village screen (except paid / skipped ones), claim every gold
    Claim / Claim All / Collect button and badged chest or tab inside, then come back. Each icon is tried once."""
    tried = []
    for _ in range(25):
        if not go_home():
            return
        img, lines = _read()
        target = None
        for bx, by in _red_badges(img):
            if any(abs(bx - tx) < 40 and abs(by - ty) < 40 for tx, ty in tried):
                continue
            near = [l for l in lines if abs(l["y"] - by) < 110 and abs(l["x"] + l["w"] // 2 - bx) < 160]
            # the label nearest the badge (below-left of it on the village icons)
            label = min(near, key=lambda l: abs(l["y"] - (by + 50)) + abs(l["x"] + l["w"] // 2 - (bx - 40)))["text"] if near else ""
            flat = _norm(label).replace(" ", "")
            if any(_norm(w).replace(" ", "") in flat for w in BADGE_SKIP) or (by > 880 and 1330 < bx < 1430) or (by > 880 and 1500 < bx < 1600):   # Bag, Ninja icons
                tried.append((bx, by))
                continue
            if (900 < bx < 1150 and 330 < by < 500) or (540 < bx < 720 and 420 < by < 580) \
                    or (1180 < bx < 1290 and 200 < by < 300):   # ... / Garden Carnival (draws are yours)
                # Ninja Village icon (member tab is off limits) / Arena (only its daily step goes there)
                tried.append((bx, by))
                continue
            target = (bx, by, label)
            break
        if not target:
            return
        bx, by, label = target
        tried.append((bx, by))
        for attempt in range(2):                    # stay on this badge until it is gone (2 full tries)
            log(f"Badge: {label[:40] or (bx, by)}" + (" (again)" if attempt else ""))
            _act("badges.tap_found", tap, (bx - 35, by + 35), 1.2)
            img, lines = _read()
            if _at_home(lines):
                break
            if _find(lines, "Chat") and _find(lines, "Send"):
                break                               # chat opened: touch nothing (go_home closes it)
            _badge_dive()
            go_home()
            img = screenshot()
            if img is None or not any(abs(x - bx) < 30 and abs(y - by) < 30 for x, y in _red_badges(img)):
                break                               # badge cleared
            if attempt:
                _stuck("badge_" + re.sub(r"\W+", "_", _norm(label))[:25], f"badge '{label[:30]}' still there - needs a step I don't know")


def _read_all(img):
    """OCR the whole screen and each quarter of it (Windows OCR drops lines on busy screens, e.g. a 'Free'
    button next to price buttons; a quarter on its own is read reliably). Same 1920x1080 coordinates."""
    parts = [img]
    for box in ((0, 0, 960, 540), (960, 0, 1920, 540), (0, 540, 960, 1080), (960, 540, 1920, 1080)):
        canvas = Image.new("RGB", (1920, 1080), (255, 255, 255))
        canvas.paste(img.crop(box), (box[0], box[1]))
        parts.append(canvas)
    lines, *quarters = _ocr_many(parts)
    for quarter in quarters:
        for l in quarter:
            if not any(abs(l["x"] - m["x"]) < 25 and abs(l["y"] - m["y"]) < 20 for m in lines):
                lines.append(l)
    return lines


def _claim_here(rounds=10):
    """Press every free Claim / Claim All / Collect / Free button on the screen (never paid ones), closing the
    reward screen after each, then the badged chests."""
    words = tuple(_norm(w) for w in ("claimall", "collectall", "quickclaim", "claim", "free", "collect"))
    for _ in range(rounds):
        img = screenshot()
        if img is None:
            return
        lines = _read_all(img)
        hit = None
        for l in lines:
            t = _norm(l["text"]).replace(" ", "")
            if l["y"] > 100 and not _is_paid(l["text"]) and not t.startswith(_norm("claimagain")) and any(t.startswith(w) for w in words) \
                    and (t.startswith("free") or _is_gold(img, l["x"] + l["w"] // 2, l["y"] + l["h"] // 2)):
                hit = l
                break
        if not hit:
            break
        _act("claim_here.press_found", _tap_line, hit)
        img, lines = _read()
        if _paid_screen(lines):
            log("Paid screen opened by mistake - backing out")
            _act("claim_here.back", _key_back, 1)
            break
        _act("claim_here.close_reward", _dismiss)
    _act("claim_here.treasures", _claim_chests)


def _badge_dive(depth=10):
    """Inside a screen: claim the free buttons, then open every red badge on it (tabs, chests, level rewards,
    spins...), claim there too. Each spot once; paid screens are backed out of by _claim_golds."""
    if _gem_screen(_read()[1]):
        log("Draw / gacha screen - badge sweep touches nothing here")
        return
    _claim_here()
    done = []
    for _ in range(depth):
        img = screenshot()
        if img is None:
            return
        spots = [(bx, by) for bx, by in _red_badges(img) if by > 90 and not any(abs(bx - x) < 40 and abs(by - y) < 40 for x, y in done)]
        if not spots:
            return
        bx, by = spots[0]
        done.append((bx, by))
        _act("badge_dive.tap_found", tap, (bx - 35, by + 30), 1)
        img, lines = _read()
        if _paid_screen(lines):
            log("Paid screen - backing out")
            _act("badge_dive.back", _key_back, 1)
            continue
        if _gem_screen(lines):
            log("Draw / gacha screen - backing out")
            _act("badge_dive.back_2", _key_back, 1)
            continue
        _act("badge_dive.close_reward", _dismiss)
        _claim_here()


D_TRIALS = (1501, 285)        # village: Path of Trials event icon


SWEEP_TIMES = 4               # Ninja Training (Path of Trials Go): Sweep All + close rewards, this many times
RECRUIT_TOTAL = 30           # recruits per day, Advanced + Elemental together (your rule), in x10 pulls


def _recruit_x10(total=RECRUIT_TOTAL):
    """On the Recruit screen: x10 pulls on Advanced, then Elemental, until `total` recruits are done or the
    tickets (fewer than 10) run out. Never buys tickets."""
    done = 0
    for tab in ((200, 260), (200, 375)):            # Advanced, Elemental
        while done < total:
            _act("recruit_x10.tap_found", tap, tab, 1)
            img, lines = _read()
            cnt = [x for x in lines if 1380 <= x["x"] <= 1520 and x["y"] < 90 and re.fullmatch(r"\d+", x["text"].strip())]
            if not cnt or int(cnt[0]["text"]) < 10 + TICKETS_KEEP:
                break
            _act("recruit_x10.tap_1680_925", tap, (1680, 925), 3)                     # x10
            _act("recruit_x10.tap_d_blank", tap, D_BLANK, 1)                         # skip the card flips
            lines = _wait_text("Confirm", (1100, 900, 1400, 1040), timeout=10)
            c = _find(lines, "Confirm", (1100, 900, 1400, 1040)) if lines else None
            if c:
                _act("recruit_x10.press_confirm", _tap_line, c, wait=1)                # Confirm, never the "Recruit x10" next to it
            else:
                _stuck(_DAILY_STEP, "Recruit: results Confirm not found")
                _act("recruit_x10.back", _key_back, 1)
            _act("recruit_x10.close_reward", _dismiss)
            done += 10
    log(f"Recruit: {done} done with tickets")
    return done


def _training_fights(n=3):
    """On a Ninja Training (quest) screen: start a fight n times, pressing Skip each time."""
    for _ in range(n):
        img, lines = _read()
        p = _start_button(img, lines)
        if not p:
            break
        _act("training_fights.tap_found", tap, p, 1)
        for _ in range(4):                          # line-up -> Challenge
            img, lines = _read()
            if img is not None and _battle_ui_visible(img):
                break
            c = _find(lines, "Challenge", (900, 700, 1920, 1080))
            if c:
                _act("training_fights.press_challenge", _tap_line, c, wait=1)
        _act("training_fights.skip", _skip_asap, D_FIGHT_BUTTON, 20)
        if _wait_text("Tap anywhere", timeout=60):
            _act("training_fights.tap_d_blank", tap, D_BLANK, 1)


def daily_trials():
    """Path of Trials (event): on every open Day tab buy the Special Offer (your rule: always buy it), claim
    finished tasks, do the Ninja Training / Recruit tasks through their Go buttons, then claim the 60/140/240...
    milestone rewards along the bottom bar."""
    def open_it():
        lines = _act("trials.open_d_trials", _open, D_TRIALS, "Path of Trials")
        if not lines:
            _stuck(_DAILY_STEP, "Path of Trials not found (event over?)")
        return lines
    if not open_it():
        return

    def milestones():
        for x in (900, 1125, 1350, 1575, 1800):     # 60 / 140 / 240 / 360 / 500 point rewards (bottom bar)
            _act("trials.tap_found", tap, (x, 855), 0.8)
            _act("trials.close_reward", _dismiss)
            img, lines = _read()
            if not _find(lines, "Path of Trials"):
                _act("trials.tap_960_1040", tap, (960, 1040), 0.5)               # close an info pop-up if that one was not reached yet
    milestones()
    done_tasks = set()
    for day_x in (780, 950, 1120, 1290, 1460, 1630, 1800):
        _act("trials.tap_found_2", tap, (day_x, 195), 1)
        img, lines = _read()
        if _find(lines, "Unlock") or not _find(lines, "Go") and not _find(lines, "Claim") and not _find(lines, "Buy"):
            continue
        b = _find(lines, "Buy", (1500, 260, 1900, 380))
        if b and _find(lines, "Special Offer"):
            _act("trials.press_buy", _tap_line, b, wait=1)
            c = _find(_read()[1], "Confirm")
            if c:
                _act("trials.press_confirm", _tap_line, c, wait=1)
            _act("trials.close_reward_2", _dismiss)
        _act("trials.claim_golds", _claim_golds, (1500, 250, 1900, 800))
        img = screenshot()
        lines = _read_all(img)
        for l in lines:
            t = _norm(l["text"])
            if len(t) > 12 and t not in done_tasks and "upgrade" not in t:
                go = [g for g in lines if _norm(g["text"]) == "go" and abs(g["y"] - l["y"]) < 70 and g["x"] > 1400]
                if not go or ("y", day_x, go[0]["y"] // 40) in done_tasks:
                    continue                        # (a task's 2nd text line shares the 1st line's Go button)
                done_tasks.add(t)                   # each task once per run: never loop on it
                done_tasks.add(("y", day_x, go[0]["y"] // 40))
                log(f"Trials: Go -> {l['text']}")
                _act("trials.press_found", _tap_line, go[0], wait=0.5)
                lines2 = _wait_text("Sweep", timeout=3) or _read()[1]
                sw = _find(lines2, "Sweep All") or _find(lines2, "Sweep")
                if sw:                              # Sweep All -> tap the rewards screen away, 4 times (your rule)
                    for _ in range(SWEEP_TIMES):
                        _act("trials.press_sweep_all", _tap_line, sw, wait=1.2)
                        _act("trials.tap_d_blank", tap, D_BLANK, 1)             # close the rewards screen
                        _act("trials.close_reward_3", _dismiss)
                elif "training" in t:
                    _training_fights(3)
                elif "recruit" in t:
                    _recruit_x10(RECRUIT_TOTAL)
                go_home()
                if not open_it():
                    return
                _act("trials.tap_found_3", tap, (day_x, 195), 1)                # back on the same day: carry on with its next Go task
        _act("trials.claim_golds_2", _claim_golds, (1500, 250, 1900, 800))
    milestones()


D_RANKED = (618, 860)
RANKED_FIGHTS = 30            # Ranked attempts to use per run (30 = all of them)
RANKED_SKIP = (246, 891)     # Ranked fights have only Speed Up + Skip, so Skip is the 2nd button


def daily_ranked():
    """Ranked Battle: use every daily attempt (Match -> Skip -> tap blank), then claim the rewards."""
    lines = _act("ranked.open_d_ranked", _open, D_RANKED, "Daily Attempts")
    if not lines:
        _stuck(_DAILY_STEP, "Ranked Battle did not open")
        return
    n = 0
    for n in range(RANKED_FIGHTS):
        a = _find(lines, "Daily Attempts")
        m = re.search(r"(\d+)\s*$", a["text"]) if a else None
        if not m or int(m.group(1)) == 0:
            break
        _act("ranked.tap_1570_805", tap, (1570, 805), 0.3)                       # Match
        _act("ranked.skip", _skip_asap, RANKED_SKIP, 20)
        if _wait_text("Tap anywhere blank", timeout=40):
            _act("ranked.tap_d_blank", tap, D_BLANK, 1)
        lines = _wait_text("Daily Attempts", timeout=6)
        if not lines:
            _stuck(_DAILY_STEP, "Ranked: did not come back to the Ranked screen")
            return
    log(f"Ranked: {n} fight(s)")
    _act("ranked.tap_1170_970", tap, (1170, 970), 1.5)                           # Rewards
    _act("ranked.claim_golds", _claim_golds, (300, 120, 1900, 1040))
    _act("ranked.treasures", _claim_chests)
    _claim_badged_tabs()


def _sweep_all(times=None):
    """Ninja Training screen: Sweep All, tap the rewards away, `times` times (your rule: 4)."""
    for _ in range(times or SWEEP_TIMES):
        sw = _find(_read()[1], "Sweep All") or _find(_read()[1], "Sweep")
        if not sw:
            return
        no = H.allow("Sweep All", None)
        if no:
            _skip("Ninja Training > Sweep All", no)
            return
        _act("sweep_all.press_sweep_all", _tap_line, sw, wait=1.2)
        H.spent("Sweep All", None, "gems")
        _act("sweep_all.tap_d_blank", tap, D_BLANK, 1)
        _act("sweep_all.close_reward", _dismiss)


# Daily tasks that the normal steps don't finish on their own: task text -> what to do on the screen Go opens.
# (Everything else - market, dispatch, exam, renegade, recruit, friendship, story, cultivation - has its own step.
#  "Upgrade any ninja" is never touched.)
TASK_ROUTES = [
    ("Quick Autoplay", lambda: _claim_here()),             # Quick Autoplay: its free claim
    ("Ninja Training", lambda: _sweep_all()),              # Sweep All x4
    ("Obtain 3 ninja", lambda: _recruit_x10(10)),          # recruiting gives the ninjas
    ("Great Ninja War", lambda: (go_home(), daily_ninjawar())),   # renegades / exploration
]


def _task_has_go(keyword):
    """Tasks list: scroll to `keyword`; return the Go button line if that task still shows Go, else None."""
    for _ in range(3):
        _act("task_has_go.swipe", adb, "shell", "input", "swipe", *map(str, _sc(850, 450) + _sc(850, 1000)), "300")
    _act("task_has_go.wait", time.sleep, 1)
    for _ in range(6):
        lines = _read_all(screenshot())
        l = _find(lines, keyword, (450, 380, 1100, 1040))
        if l:
            go = [g for g in lines if _norm(g["text"]) == "go" and 1100 < g["x"] < 1350 and abs(g["y"] - l["y"]) < 80]
            return go[0] if go else None
        _act("task_has_go.swipe_2", adb, "shell", "input", "swipe", *map(str, _sc(850, 950) + _sc(850, 500)), "600")
        _act("task_has_go.wait_2", time.sleep, 1.2)
    return None


def _tasks_remaining():
    """Do the daily tasks still showing Go that have a route in TASK_ROUTES (each once).
    The list is read once top to bottom (one scroll pass), then only the tasks found with Go are opened."""
    if not _open_tasks():
        return False
    for _ in range(2):
        _act("tasks_remaining.swipe", adb, "shell", "input", "swipe", *map(str, _sc(850, 450) + _sc(850, 1000)), "300")
    _act("tasks_remaining.wait", time.sleep, 1)
    todo = []
    for _ in range(4):                              # one pass down the list
        lines = _read_all(screenshot())
        for keyword, action in TASK_ROUTES:
            if keyword in [k for k, _a in todo]:
                continue
            l = _find(lines, keyword, (450, 380, 1100, 1040))
            if l and any(_norm(g["text"]) == "go" and 1100 < g["x"] < 1350 and abs(g["y"] - l["y"]) < 80 for g in lines):
                todo.append((keyword, action))
        _act("tasks_remaining.swipe_2", adb, "shell", "input", "swipe", *map(str, _sc(850, 950) + _sc(850, 500)), "600")
        _act("tasks_remaining.wait_2", time.sleep, 1)
    for keyword, action in todo:
        if not _open_tasks():
            return bool(todo)
        go = _task_has_go(keyword)
        if not go:
            continue
        log(f"Task left: {keyword} -> Go")
        _act("tasks_remaining.press_found", _tap_line, go, wait=1.5)
        try:
            action()
        except Exception as e:
            _stuck(_DAILY_STEP, f"task '{keyword}' failed: {e}")
        go_home()
    return bool(todo)


def daily_tasks():
    _tasks_claim()                                  # claim what is finished first
    go_home()
    if _tasks_remaining():                          # then finish what the other steps left ...
        go_home()
        _tasks_claim()                              # ... and claim again


def _tasks_claim():
    if not _open_tasks():
        return
    for _ in range(2):                              # list to the top (finished tasks with Claim sit there)
        _act("tasks_claim.swipe", adb, "shell", "input", "swipe", *map(str, _sc(850, 450) + _sc(850, 1000)), "300")
    time.sleep(0.8)
    for _ in range(5):                              # one Claim press claims every finished task
        lines = _read_all(screenshot())
        c = [l for l in lines if _norm(l["text"]).startswith(_norm("claim")) and not _norm(l["text"]).startswith(_norm("claimed"))
             and 1100 < l["x"] < 1300 and l["y"] > 400]
        if not c:
            break
        _act("tasks_claim.tap_found", tap, (1227, c[0]["y"] + 14), 1.2)
        _act("tasks_claim.close_reward", _dismiss)
    _act("tasks_claim.tap_609_290", tap, (609, 290), 1.2)                            # activity chests (one press opens every chest reached)
    _act("tasks_claim.close_reward_2", _dismiss)
    _act("tasks_claim.treasures", _claim_chests)
    _act("tasks_claim.tap_92_300", tap, (92, 300), 1.2)                             # Weekly tab: same claims
    _act("tasks_claim.claim_golds", _claim_golds, (1100, 400, 1300, 1040))
    _act("tasks_claim.treasures_2", _claim_chests)



# ============================================================ Jman's daily blueprint (30 Dec)
# python bot.py daily  ->  Recharge, Benefits, Cumulative Recharge, Path of Trials, Value Event, then it stops.
# Every button is found by reading its text on screen first (OCR). Only buttons without text use a picture test:
# the "ninja treasure" (gold chest with a red badge) via _claim_chests().
BLUEPRINT_STEPS = ["recharge", "benefits", "cumrecharge", "trials2", "value", "autoplay", "quickauto", "stage", "tasks2", "village2", "adventure2", "ranked2"]
TRIALS_SWEEPS = 6             # Path of Trials -> Ninja Training: Sweep All this many times (Jman: 5-6)
TRIALS_RECRUIT_PULLS = 2      # Path of Trials -> Recruit: x10 this many times on Advanced AND on Elemental
TRIALS_RENEGADE_FIGHTS = 3    # Path of Trials -> Renegade Challenge: fights (task needs 2, Jman: 3)
LOVEBIRD_MAX_BUYS = 10          # Lovebird Paradise > Packs: the gem pack (limit 10, 200 gems each; Jman: buy everything)
LOVEBIRD_MAX_PRICE = 200        # gems per pack; a higher or unread price is not paid


def _tap_text(word, box=(0, 0, 1920, 1080), timeout=4, wait=1.2, lines=None):
    """Read the screen until `word` shows inside box, then tap it. True if tapped. Never taps a price button."""
    l = _find(lines, word, box) if lines else None
    if not l:
        got = _wait_text(word, box, timeout)
        l = _find(got, word, box) if got else None
    if not l:
        return _tap_fuzzy(word, box, wait)
    if _is_paid(l["text"]):
        return False
    _tap_line(l, wait=wait)
    return True


def _tap_fuzzy(word, box, wait):
    """Fallback of _tap_text for longer words OCR misread by a letter or an accent. Paid-looking lines are never tapped."""
    if len(_plain(word)) < FUZZY_MIN:
        return False
    img = screenshot()
    best = None
    for l in (_read_all(img) if img is not None else []):
        if not (box[0] <= l["x"] <= box[2] and box[1] <= l["y"] <= box[3]):
            continue
        clean = "".join(c for c in unicodedata.normalize("NFKD", l["text"]) if not unicodedata.combining(c))
        if _is_paid(l["text"]) or _is_paid(clean):
            continue
        for ratio, a, b, _ in _fuzzy_in(l["text"], word):
            if not best or ratio > best[0]:
                best = (ratio, _fuzzy_point(l, a, b), l["text"])
    if not best:
        return False
    log(f"'{word}' read as '{best[2]}'")
    tap(best[1], wait)
    return True


FUZZY_RATIO = 0.8                    # how alike a misread label must be ("Cumulatiue" = Cumulative)
FUZZY_MIN = 6                        # words shorter than this (Buy, Use, Go, Free...) must be read exactly


def _plain(text):
    """[(letter, index in text)]: lower case, accents and symbols dropped, 'l' / '|' read as 'i' like _norm."""
    out = []
    for i, c in enumerate(text):
        for d in unicodedata.normalize("NFKD", c.lower()):
            d = "i" if d in "l|" else d
            if d.isalnum():
                out.append((d, i))
    return out


def _fuzzy_in(text, word):
    """Every place in `text` that looks like `word`: [(ratio, first index, last index, plain text just before it)]."""
    w = "".join(c for c, _ in _plain(word))
    chars = _plain(text)
    t = "".join(c for c, _ in chars)
    if not w or len(t) < len(w) - 1:                # never a much shorter text: "Recharge" is not "1st Recharge"
        return []
    need = FUZZY_RATIO if len(w) >= FUZZY_MIN else 1.0
    hits = []
    for i in range(max(1, len(t) - len(w) + 1)):
        part = t[i:i + len(w)]
        ratio = difflib.SequenceMatcher(None, w, part).ratio()
        if ratio >= need:
            hits.append((ratio, chars[i][1], chars[i + len(part) - 1][1], t[max(0, i - 14):i]))
    return hits


def _fuzzy_point(l, first, last):
    """Centre of the characters first..last of an OCR line."""
    return l["x"] + int(l["w"] * (first + last + 1) / 2 / max(len(l["text"]), 1)), l["y"] + l["h"] // 2


def _label_hit(lines, word, avoid=()):
    """Where the village label `word` is: (x, y, line text) of the word itself, also when OCR joins several labels into
    one line or misreads a letter. The best match wins. A match right after an `avoid` word, or right under one (labels
    on two lines, e.g. Cumulative / Recharge), is skipped."""
    lines = [l for l in lines if l["y"] < 900]
    above = [_fuzzy_point(l, a, b) for l in lines for w in avoid for _, a, b, _ in _fuzzy_in(l["text"], w)]
    best = None
    for l in lines:
        for ratio, a, b, before in _fuzzy_in(l["text"], word):
            if best and ratio <= best[0]:
                continue
            if any(_fuzzy_in(before, w) for w in avoid):
                continue
            x, y = _fuzzy_point(l, a, b)
            if any(abs(x - ax) < 90 and 5 < y - ay < 50 for ax, ay in above):
                continue
            best = (ratio, x, y, l["text"])
    return best[1:] if best else None


def _read_icons(img, box=(1100, 100, 1920, 900), k=3):
    """OCR of the icon area enlarged k times, in overlapping tiles (small labels on the busy village are misread at
    normal size). Same 1920x1080 coordinates as _read_all."""
    tw, th = 1920 // k, 1080 // k
    xs = sorted({min(x, box[2] - tw) for x in range(box[0], box[2], tw // 2)})
    ys = sorted({min(y, box[3] - th) for y in range(box[1], box[3], th * 2 // 3)})
    out = []
    at = [(x0, y0) for y0 in ys for x0 in xs]
    tiles = [img.crop((x0, y0, x0 + tw, y0 + th)).resize((tw * k, th * k), Image.LANCZOS) for x0, y0 in at]
    for (x0, y0), lines in zip(at, _ocr_many(tiles)):
        for l in lines:
            out.append({**l, "x": x0 + l["x"] // k, "y": y0 + l["y"] // k, "w": l["w"] // k, "h": l["h"] // k})
    return out


def _icon_badge(x, y):
    """Has the village icon whose label is at (x, y) a red badge? Looks 3 times, 2 s apart (the announcement banner can
    cover badges). True also when no badge is seen on the whole village, because then the reading itself is in doubt."""
    looks = _SPEED["badges"] = [b for b in _SPEED.get("badges", []) if _SPEED["on"] and time.time() - b[0] < 25]
    for attempt in range(3):
        img = screenshot()
        badges = _red_badges(img) if img is not None else []
        looks.append((time.time(), badges))         # looks made for the other icons a moment ago count too
        if not badges or any(-10 <= bx - x <= 80 and -110 <= by - y <= -55 for _, seen in looks for bx, by in seen):
            return True
        if len(looks) >= 3 and looks[-1][0] - looks[0][0] >= 2:
            return False
        if attempt < 2:
            time.sleep(1.2)
    return False


def _home_icon(*words, avoid=(), gate=""):
    """Go to the village and tap the icon whose label is one of `words` (read by OCR, not a fixed spot).
    `avoid`: labels that contain the word but are another icon (e.g. 'Cumulative' for 'Recharge').
    `gate`: page name; without a red badge on the icon the page is not opened (False, and _PAGE['nothing'] is set)."""
    _PAGE["nothing"], _PAGE["tried"] = False, []
    if not go_home():
        return False
    lines = []
    for attempt in range(2):
        img = screenshot()
        lines = _read_all(img) if img is not None else []     # whole screen + quarters: busy screens drop lines
        if img is not None and not any(_label_hit(lines, w, avoid) for w in words):
            lines = lines + _read_icons(img)        # nothing found: read the icon area again, enlarged
        for w in words:
            hit = _label_hit(lines, w, avoid)
            if not hit:
                continue
            x, y, text = hit
            log(f"Home icon: {w} (read as '{text}')")
            if gate and not _icon_badge(x, y):
                log(f"nothing to claim: {gate} (no red badge on its icon)")
                _PAGE["nothing"] = True
                return False
            tap((x, y - 45), 1.5)                   # the icon sits just above its label
            img, lines2 = _read()
            if not _at_home(lines2) and not _field_screen(lines2):
                _page_scan()
                return True
            tap((x, y), 1.5)                        # missed: tap the label itself
            img, lines2 = _read()
            if not _at_home(lines2) and not _field_screen(lines2):
                _page_scan()
                return True
        time.sleep(1)
    seen = " | ".join(l["text"] for l in sorted(lines, key=lambda l: (l["y"], l["x"])) if l["y"] < 900)
    _stuck(_DAILY_STEP, f"home icon {words[0]} not found. Read: {seen[:600]}")
    return False


def _tab_paid(text, word):
    """Is this tab line a paid button? A tab whose own name has "Recharge" in it (Daily 1st Recharge) only opens a page,
    so the name itself is left out of the check; a price or any other paid word on the line still blocks it."""
    clean = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    if MONEY_RE.search(text) or MONEY_RE.search(clean):
        return True
    if "recharge" in word.lower():
        clean = re.sub(re.escape(word), " ", clean, flags=re.I)
    return _is_paid(clean)


def _tab_hit(lines, words, exact=False):
    """Best place among the lines that reads as one of `words` (earlier words first): (x, y, text) or None."""
    for w in words:
        best = None
        for l in lines:
            if _tab_paid(l["text"], w):
                continue
            for ratio, a, b, _ in _fuzzy_in(l["text"], w):
                if (ratio == 1 or not exact) and (not best or ratio > best[0]):
                    best = (ratio, *_fuzzy_point(l, a, b), l["text"])
        if best:
            return best[1:]
    return None


def _tab(*words, timeout=4):
    """Open a tab (left or top) by its text; `words` = other ways it can read, e.g. one half of a two-line label."""
    end = time.time() + timeout
    while True:
        img, lines = _read()
        hit = _tab_hit(lines, words, exact=True)
        if hit or time.time() > end:
            break
    if not hit and img is not None:                 # small or misread label: read more carefully before giving up
        hit = _tab_hit(_read_all(img), words) or _tab_hit(_read_icons(img, (0, 0, 1920, 1080), 2), words)
    if not hit:
        log(f"tab '{words[0]}' not found")
        return False
    log(f"Tab: {words[0]} (read as '{hit[2]}') at ({hit[0]}, {hit[1]})")
    before = {l["text"] for l in lines if l["x"] > 400 and l["y"] > 100}
    tap(hit[:2], 1.2)
    after = {l["text"] for l in _read()[1] if l["x"] > 400 and l["y"] > 100}
    if before and len(before & after) >= 0.8 * len(before | after):
        tap(hit[:2], 1.2)
    _page_scan()
    return True


def _free_button(lines):
    """The first 'Free' / 'Get Free' / 'Free 1/1' button (never a line with a price), or None."""
    for l in lines:
        clean = "".join(c for c in unicodedata.normalize("NFKD", l["text"]) if not unicodedata.combining(c))
        if (300 <= l["x"] <= 1920 and 120 <= l["y"] <= 1080 and re.match(r"\W*(get\s*)?free(?![a-z])", clean, re.I)
                and not _is_paid(l["text"]) and not _is_paid(clean)):
            return l
    return None


def _press_free(what, rounds=4):
    """Press the 'Free' / 'Get Free' buttons on this screen, closing rewards each time. Logs SKIPPED if there was none."""
    done, tried, why = 0, [], ""
    for _ in range(rounds):
        img = screenshot()
        if img is None:
            break
        lines = _read_all(img)
        l = _free_button(lines) or _free_button(_read_icons(img, (300, 120, 1920, 1080), 2))
        if not l:
            break
        x, y = l["x"] + l["w"] // 2, l["y"] + l["h"] // 2
        if sum(abs(x - tx) < 40 and abs(y - ty) < 40 for tx, ty in tried) >= 2:
            why = "Free is still there after 2 presses"
            break
        tried.append((x, y))
        priced = _paid_screen(lines)                # the menu itself shows prices (pack pages do)
        log(f"{what}: pressing '{l['text']}' at ({x}, {y})")
        tap((x, y), 1.2)
        img, lines = _read()
        if _paid_screen(lines):
            log("Paid screen opened by mistake - backing out")
            _key_back(1)
            if priced:                              # same prices as before the press: Free was pressed, just leave
                done += 1
            else:
                why = "a paid screen showed after pressing Free, backed out"
            break
        _dismiss()
        done += 1
    if why or not done:
        _skip(f"{what}: Free", why or "no Free button read - already claimed, or misread")
    return done


def _claimed(what, n, button="Claim"):
    """SKIPPED line when a claim step pressed nothing."""
    if not n:
        _skip(f"{what}: {button}", f"no {button} to press was seen - already claimed, or misread")
    return n


def daily_recharge():
    """Recharge: Daily Pack, Development Pack, Weekly Pack -> only the Free button in each. Prices are never pressed."""
    def menu(gate=""):
        return _act("recharge.icon_recharge", _home_icon, "Recharge", avoid=("cumulative", "first", "1st"), gate=gate)
    if not menu("Recharge"):
        return
    for tab in (("Daily Pack",), ("Development Pack", "Development"), ("Weekly Pack",)):
        if _at_home(_read()[1]) and not menu():     # a back key closed the menu: open it again
            _skip(f"Recharge > {tab[0]}", "the Recharge menu closed and did not open again")
            continue
        if _act("recharge.tab_text", _tab, *tab):
            _act("recharge.free", _press_free, f"Recharge > {tab[0]}")
            if not _at_home(_read()[1]):
                _act("recharge.treasures", _claim_chests)
        else:
            _skip(f"Recharge > {tab[0]}", "tab not found")


def daily_benefits():
    """Benefits: Daily Sign-In -> Claim, Custom Deluxe Gift -> ninja treasure, Sign-In Fund -> Claim."""
    if not _act("benefits.icon_benefits", _home_icon, "Benefits", gate="Benefits"):
        return
    if _act("benefits.tab_daily_sign", _tab, "Daily Sign"):
        _claimed("Benefits > Daily Sign-In", _act("benefits.claim_golds", _claim_golds, (300, 120, 1920, 1080)))
    else:
        _skip("Benefits > Daily Sign-In", "tab not found")
    if _act("benefits.tab_deluxe_gift", _tab, "Deluxe Gift", "Custom Deluxe"):
        _claimed("Benefits > Custom Deluxe Gift", _act("benefits.treasures", _page_treasures), "ninja treasure")
    else:
        _skip("Benefits > Custom Deluxe Gift", "tab not found")
    if _act("benefits.tab_sign_in_fund", _tab, "Sign-In Fund", "Fund"):
        _claimed("Benefits > Sign-In Fund", _act("benefits.claim_golds_2", _claim_golds, (300, 120, 1920, 1080)))
    else:
        _skip("Benefits > Sign-In Fund", "tab not found")


def daily_cumrecharge():
    """Cumulative Recharge: Daily 1st Recharge -> the ninja treasure only."""
    if not _act("cumrecharge.icon_cumulative", _home_icon, "Cumulative", gate="Cumulative Recharge"):
        return
    n = _PAGE["n"]
    if _act("cumrecharge.tab_1st_recharge", _tab, "1st Recharge", "First Recharge", "Daily 1st"):
        _claimed("Cumulative Recharge > Daily 1st Recharge", n + _act("cumrecharge.treasures", _page_treasures), "ninja treasure")
    else:
        _skip("Cumulative Recharge > Daily 1st Recharge", "tab not found")


def _trials_page():
    """Back to the Path of Trials page from a Go screen: back key a few times, else village -> event icon."""
    for _ in range(4):
        img, lines = _read()
        if _find(lines, "Path of Trials") and (_find(lines, "Go") or _find(lines, "Special Offer") or _find(lines, "Claim")):
            return True
        if _pause_menu_text(lines) or (img is not None and _battle_ui_visible(img)):
            break                                   # still in a fight: go_home() pauses and exits it
        _act("trials_page.back", _key_back, 1.2)
    if _act("trials_page.icon_path_of_trials", _home_icon, "Path of Trials", "Trials"):
        if _wait_text("Path of Trials", timeout=5):
            return True
    if go_home() and _act("trials_page.open_d_trials", _open, D_TRIALS, "Path of Trials"):
        return True
    _stuck(_DAILY_STEP, "Path of Trials page not found")
    return False


def _trials_scroll_top():
    for _ in range(3):
        _act("trials_scroll_top.swipe", adb, "shell", "input", "swipe", *map(str, _sc(1100, 330) + _sc(1100, 740)), "300")
    _settle(1)


TRIALS_LIST = (700, 265, 1350, 790)  # the task list; the points bar (60/140/240/360/500) starts below it
TRIALS_BUDGET = 16 * 60              # seconds for the whole step
TRIALS_TASK_TIME = {"Ninja Path": 120, "Cultivation Trip": 150, "Market": 480}   # seconds per task ...
TRIALS_TASK_DEFAULT = 240            # ... and for all the others


def _trials_scroll_down():
    """About two rows down. Starts and ends INSIDE the list: a swipe from the points bar does not move the list."""
    _act("trials_scroll_down.swipe", adb, "shell", "input", "swipe", *map(str, _sc(1100, 720) + _sc(1100, 390)), "900")
    _settle(1.2)


def _trials_same(a, b):
    """True if the task list looks the same in both pictures (the end of the list was reached)."""
    if a is None or b is None:
        return False
    x, y = (i.crop(TRIALS_LIST).convert("L").resize((65, 52)).tobytes() for i in (a, b))
    return sum(abs(p - q) for p, q in zip(x, y)) / len(x) < 2


def _trials_button(img, lines, y):
    """The button of the task row at height y: (kind, line); kind = claim / claimed / go / buy / signin, or None."""
    def pick(ls):
        row = [b for b in ls if b["x"] > 1350 and abs(b["y"] + b["h"] // 2 - y) < 60]
        for b in row:
            t = _norm(b["text"])
            if t.startswith((_norm("claimed"), _norm("signedin"), _norm("soldout"))):
                return "claimed", b
            if t.startswith(_norm("claim")) and not t.startswith(_norm("claimagain")):
                return "claim", b
            if t == "go":
                return "go", b
            if t.startswith("buy") and not any(_is_paid(r["text"]) for r in row):
                return "buy", b
            if t.startswith("signin"):
                return "signin", b
        return None
    top = min(max(y - 180, 0), 720)
    return pick(lines) or pick(_read_icons(img, (1280, top, 1920, top + 360))) or (None, None)


def _trials_claim(img, lines, pressed):
    """Press the first gold Claim button in the visible part of the list. True if one was pressed.
    pressed: {row text: presses}; a row that did not react to 2 presses is reported and left alone."""
    for l in lines:
        t = _norm(l["text"]).replace(" ", "")
        x, y = l["x"] + l["w"] // 2, l["y"] + l["h"] // 2
        if (not t.startswith(_norm("claim")) or t.startswith((_norm("claimed"), _norm("claimagain"))) or _is_paid(l["text"])
                or l["x"] <= TRIALS_LIST[2] or not TRIALS_LIST[1] <= l["y"] <= TRIALS_LIST[3] or not _is_gold(img, x, y)):
            continue
        row = " ".join(r["text"] for r in sorted(lines, key=lambda r: (r["y"], r["x"]))
                       if TRIALS_LIST[0] <= r["x"] <= TRIALS_LIST[2] and abs(r["y"] + r["h"] // 2 - y) < 65) or "a task"
        if pressed.get(row, 0) >= 2 or sum(pressed.values()) >= 40:
            if pressed.get(row, 0) == 2:
                pressed[row] = 3
                _skip(f"Path of Trials > Claim of '{row}'", "pressed twice, the button is still there")
            continue
        pressed[row] = pressed.get(row, 0) + 1
        priced = _paid_screen(lines)                # a task text can say "Spend ..." itself
        log(f"Trials: claiming '{row}' at ({x}, {y})")
        _act("trials_claim.press_found", _tap_line, l, wait=1.2)
        if not priced and _paid_screen(_read()[1]):
            log("Paid screen opened by mistake - backing out")
            _act("trials_claim.back", _key_back, 1)
        else:
            _act("trials_claim.close_reward", _dismiss)
        return True
    return False


def _trials_next(tried, pressed):
    """Go down the task list, claiming finished tasks on the way, to a task not tried yet: (task, kind, button line).
    None at the end of the list."""
    _trials_scroll_top()
    last, views = None, 0
    while views < 10:
        img = screenshot()
        if img is None or _trials_same(img, last):
            return None
        lines = _read_all(img)
        if _trials_claim(img, lines, pressed):
            last = None                             # claimed rows sink and the next one moves up: read this view again
            continue
        last = img
        rows = [l for l in lines if TRIALS_LIST[0] <= l["x"] <= TRIALS_LIST[2] and 280 <= l["y"] <= 745]
        for task in TRIALS_TASKS:
            if task[0] in tried:
                continue
            for w in (task[0],) + task[1]:
                l = next((r for r in rows if _fuzzy_in(r["text"], w)), None)
                if l:
                    kind, button = _trials_button(img, lines, l["y"] + l["h"] // 2)
                    if kind != "claimed":
                        return task, kind, button
                    log(f"Trials: {task[0]} is already done")
                    tried.add(task[0])
                    break
        _trials_scroll_down()
        views += 1
    return None


def _trials_buy(button):
    """Special Offer (gems): Buy -> Confirm. Backs out if any real-money price shows up."""
    no = H.allow("Path of Trials offer", None)
    if no:
        raise _StopTask(no)
    _act("trials_buy.press_found", _tap_line, button, wait=1.2)
    img, lines = _read()
    if _offer_popup(lines) or any(MONEY_RE.search(l["text"]) for l in lines):
        _act("trials_buy.back", _key_back, 1)
        raise _StopTask("a real-money price showed, backed out")
    if _find(lines, "Confirm"):
        _act("trials_buy.press_confirm", _tap_text, "Confirm", timeout=1)
    H.spent("Path of Trials offer", None, "gems")
    _act("trials_buy.close_reward", _dismiss)


def _trial_story():
    """Ninja's Path: Challenge -> Background Battle -> Confirm."""
    if not _act("trial_story.press_challenge", _tap_text, "Challenge", (1300, 800, 1920, 1080), timeout=5):
        _stuck(_DAILY_STEP + "_story", "Ninja's Path: Challenge not found")
        return
    img = screenshot()
    if img is not None and _prebattle_visible(img):
        wait_for_beast(60)
        _act("trial_story.press_challenge_2", _tap_text, "Challenge", (1300, 800, 1920, 1080), timeout=3)
    if not _wait_fight(20):
        _stuck(_DAILY_STEP + "_story", "Ninja's Path: fight did not start")
        return
    img, lines = _read()
    b = _find(lines, "Background", (300, 850, 650, 1060))
    _act("trial_story.tap_background", tap, (b["x"] + b["w"] // 2, b["y"] - 40) if b else D_FIGHT_BUTTON, 1.5)   # the round icon above its label
    if not _act("trial_story.press_confirm", _tap_text, "Confirm", timeout=4):
        img, lines = _read()
        if _pause_menu_text(lines):
            _act("trial_story.press_background_battle", _tap_text, "Background Battle", (1000, 550, 1600, 700), lines=lines)
            _act("trial_story.press_confirm_2", _tap_text, "Confirm", timeout=4)
    log("Ninja's Path running as Background Battle")


def _trial_cultivation():
    """Cultivation Trip (Jman: Go opens the screen the cultivation run starts from): start one fight, then quit."""
    _cultivation_from_trip()
    go_home()                                       # pause -> Exit: one started fight is enough


def _trial_cultivation_old():
    for w in ("Challenge", "Start", "Go"):
        if _act("trial_cultivation_old.press_text", _tap_text, w, (900, 600, 1920, 1080), timeout=3):
            break
    else:
        _stuck(_DAILY_STEP + "_cultivation", "Cultivation Trip: no Challenge/Start button")
        return
    end = time.time() + 15
    while time.time() < end:
        img, lines = _read()
        if img is not None and _battle_ui_visible(img):
            break
        if img is not None and _prebattle_visible(img):
            wait_for_beast(60)
            _act("trial_cultivation_old.press_challenge", _tap_text, "Challenge", (1300, 800, 1920, 1080), timeout=2)
            continue
        if not _act("trial_cultivation_old.press_challenge_2", _tap_text, "Challenge", (900, 600, 1920, 1080), timeout=1):
            time.sleep(0.5)
    go_home()                                       # pause -> Exit: one started fight is enough


def _recruit_tab(n, name):
    """Open the n-th tab on the left of Recruitment (each label ends in 'Recruitment'); True if the title says `name`."""
    def title(lines):
        return any(_fuzzy_in(l["text"], name) for l in lines if l["y"] < 100 and l["x"] < 800)
    img, lines = _read()
    if title(lines):
        _act("recruit_tab.treasures", _claim_chests, ninja_only=True)
        return True
    tabs = sorted((l for l in lines if l["x"] < 330 and l["y"] > 180 and _fuzzy_in(l["text"], "Recruitment")), key=lambda l: l["y"])
    if len(tabs) <= n:
        return False
    log(f"Tab: {name} (label {n + 1} on the left)")
    _act("recruit_tab.press_found", _tap_line, tabs[n], wait=1.5)
    if not title(_read()[1]):
        return False
    _act("recruit_tab.treasures_2", _claim_chests, ninja_only=True)
    return True


def _trial_recruit():
    """Recruitment: x10 TRIALS_RECRUIT_PULLS times on Advanced, then on Elemental (tickets only, never buys)."""
    if not _wait_text("Recruitment", (0, 0, 900, 120), timeout=5):
        _stuck(_DAILY_STEP + "_recruit", "Recruitment did not open")
        return
    total = 0
    for n, tab in enumerate(("Advanced", "Elemental")):
        if tab in RECRUIT_SKIP:
            continue
        if not _recruit_tab(n, tab):
            _skip(f"Recruit > {tab}", "tab not found, or its page did not open")
            continue
        for _ in range(TRIALS_RECRUIT_PULLS):
            img, lines = _read()
            cnt = [x for x in lines if 1380 <= x["x"] <= 1520 and x["y"] < 90 and re.fullmatch(r"\d+", x["text"].strip())]
            if not cnt or int(cnt[0]["text"]) < 10 + TICKETS_KEEP:
                _skip(f"Recruit > {tab} x10", "fewer than 10 tickets, or the ticket count was not read")
                break
            b = _find(lines, "x10", (1400, 820, 1920, 1060)) or _find(lines, "10", (1400, 820, 1920, 1060))
            _act("trial_recruit.tap_x10", tap, (b["x"] + b["w"] // 2, b["y"] + b["h"] // 2) if b else (1680, 925), 3)
            _act("trial_recruit.tap_d_blank", tap, D_BLANK, 1)                         # skip the card flips
            got = _wait_text("Confirm", (1000, 850, 1500, 1060), timeout=10)
            if not got or not _act("trial_recruit.press_confirm", _tap_text, "Confirm", (1000, 850, 1500, 1060), lines=got):
                _stuck(_DAILY_STEP + "_recruit", "Recruit: results Confirm not found")
                _act("trial_recruit.back", _key_back, 1)
                return
            _act("trial_recruit.close_reward", _dismiss)
            total += 10
    log(f"Recruit: {total} done")


def _trial_friends():
    """Friends: Quick Claim and Send, then close."""
    if not _act("trial_friends.press_quick_claim", _tap_text, "Quick Claim", timeout=5):
        _stuck(_DAILY_STEP + "_friends", "Friends: Quick Claim not found")
        return
    _act("trial_friends.close_reward", _dismiss)
    _act("trial_friends.treasures", _claim_chests, ninja_only=True)
    _act("trial_friends.tap_1710_125", tap, (1710, 125), 1)                             # close Friends with its X


def _trial_renegade():
    """Renegade Challenge: fight + Skip TRIALS_RENEGADE_FIGHTS times, then Rankings -> a ninja treasure."""
    _renegade_here(TRIALS_RENEGADE_FIGHTS)


def _trial_training():
    """Ninja Training: Sweep All TRIALS_SWEEPS times back to back (gems are fine here, Jman said)."""
    if not _wait_text("Sweep", timeout=5):
        _stuck(_DAILY_STEP + "_training", "Ninja Training: Sweep All not found")
        return
    if TRIALS_SWEEPS < 1:
        log("Ninja Training: Sweep All is turned off in the settings")
        return
    _sweep_all(TRIALS_SWEEPS)


TRIALS_TASKS = [   # (task text on Path of Trials, other spellings OCR may give, what to do after Go) - in page order
    ("Special Offer", (), None),                    # Buy button on its row
    ("Daily Sign-In", ("Daily Sign", "Sign in"), None),   # Sign In button on its row
    ("Ninja Path", ("Ninja's Path", "Ninjas Path"), _trial_story),
    ("Cultivation Trip", ("Cultivation",), _trial_cultivation),
    ("Recruit", ("recruit ninja",), _trial_recruit),
    ("friendship", ("Friendship Points", "friends"), _trial_friends),
    ("Renegade Challenge", ("Renegade",), _trial_renegade),
    ("Market", ("buy items",), _market_here),
    ("Ninja Training", ("Training",), _trial_training),
]


def daily_trials2():
    """Path of Trials as Jman laid out: Special Offer -> Buy, Daily Sign-In -> Sign In, then every task's Go (back to
    this page after each one), then the finished tasks' Claim buttons. Each task is tried once per run."""
    if not _act("trials2.icon_path_of_trials", _home_icon, "Path of Trials", "Trials", gate="Path of Trials") and _PAGE["nothing"]:
        return
    if not _trials_page():
        return
    pressed = {}
    stop = time.time() + TRIALS_BUDGET
    tried = set()

    def rest():
        return ", ".join(t[0] for t in TRIALS_TASKS if t[0] not in tried)
    while rest():
        if time.time() > stop:
            _skip(f"Path of Trials > {rest()}", f"the whole step took longer than {TRIALS_BUDGET // 60} minutes")
            break
        hit = _trials_next(tried, pressed)
        if not hit:
            if rest():
                _skip(f"Path of Trials > {rest()}", "not in the task list, which was read down to its end")
            break
        (name, _, action), kind, button = hit
        tried.add(name)
        what = f"Path of Trials > {name}"
        limit = min(TRIALS_TASK_TIME.get(name, TRIALS_TASK_DEFAULT), stop - time.time())
        if kind in ("claim", "signin"):
            log(f"Trials: {name} -> {button['text']}")
            _act("trials2.press_found", _tap_line, button, wait=1)
            _act("trials2.close_reward", _dismiss)
        elif kind == "buy" and name == "Special Offer":
            log("Trials: Special Offer -> Buy")
            _guarded(what, lambda: _trials_buy(button), 60)
        elif kind == "go" and action:
            log(f"Trials: Go -> {name}")
            _act("trials2.press_found_2", _tap_line, button, wait=1.5)
            _guarded(what, lambda: _trials_visit(action), limit)
        else:
            _skip(what, f"its row was found, but no button to press on it (read: {button['text'] if button else 'nothing'})")
            continue
        if not (_trials_page() or _trials_page()):  # two tries to come back, then give up
            _skip(f"Path of Trials > {rest() or 'claims'}", f"could not get back to the page after {name}")
            return
    _guarded("Path of Trials > Claim buttons", lambda: _trials_claims(pressed), 200, same=len(TRIALS_TASKS) + 6)   # claimed rows sink, the next one is at the same spot
    _guarded("Path of Trials > point rewards", _trials_points, 120)


def _trials_visit(action):
    """A screen opened by Go: claim its ninja treasures, do the task, then look once more before going back."""
    _act("trials_visit.treasures", _claim_chests, ninja_only=True)
    action()
    img, lines = _read()
    if img is None or _at_home(lines) or _field_screen(lines) or _battle_ui_visible(img):
        return                                      # the task ended in the village or in a fight: nothing to claim there
    _act("trials_visit.treasures_2", _claim_chests, ninja_only=True)


TRIALS_REWARDS = ((60, 898), (140, 1124), (240, 1350), (360, 1575), (500, 1800))   # (points needed, x of its icon)
TRIALS_REWARD_Y = 863


def _points_number(text):
    """'160/500' -> 160; None unless it is a number up to 500 followed by /500."""
    m = re.search(r"(?<![\dIlOo|])([\dIlOo|]{1,3})\s*/\s*([5S][0Oo]{2})(?![\dOo])", text)
    n = int(m.group(1).translate(str.maketrans("IlO|o", "11010"))) if m else None
    return n if n is not None and n <= 500 else None


def _trials_score():
    """The points at the bottom of Path of Trials; None unless two readings agree and none says something else."""
    for _ in range(3):
        img = screenshot()
        if img is not None:
            texts = [l["text"] for l in _read_all(img) if 560 <= l["x"] <= 860 and 860 <= l["y"] <= 930]
            texts += _ocr_variants(img, (600, 865, 860, 930), ((2, False), (2, True), (3, False), (3, True)))
            got = [n for n in map(_points_number, texts) if n is not None]
            if len(got) >= 2 and len(set(got)) == 1:
                return got[0]
        time.sleep(0.7)
    return None


def _trials_points():
    """Tap the reward icon of every points mark that is reached, once each. An icon above the current points is never
    tapped. One that was taken before only shows a pop-up, which is closed with the blank spot (never with back)."""
    points = _trials_score()
    if points is None:
        _skip("Path of Trials > point rewards", "the points (.../500) at the bottom could not be read for sure")
        return
    reached = [(need, x) for need, x in TRIALS_REWARDS if need <= points]
    log(f"Trials: {points}/500 points, reached: {', '.join(str(n) for n, _ in reached) or 'none'}")
    got = []
    for need, x in reached:
        lines = _read()[1]
        if not _find(lines, "Path of Trials"):
            _skip(f"Path of Trials > reward for {need} points", "the page was no longer showing")
            return
        if _paid_near(lines, (x, TRIALS_REWARD_Y)):
            _skip(f"Path of Trials > reward for {need} points", "a price is right next to it")
            continue
        before = {l["text"] for l in lines}
        _act("trials_points.tap_found", tap, (x, TRIALS_REWARD_Y), 1.2)
        for _ in range(3):
            img, now = _read()
            if _find(now, "Congratulations") or _find(now, "Tap anywhere blank") or (img is not None and _congrats_visible(img)):
                got.append(need)
                _act("trials_points.close_reward", _close_reward)
                break
            time.sleep(0.4)
        else:
            if _at_home(now):
                _skip(f"Path of Trials > reward for {need} points", "the page closed after tapping its icon")
                return
            after = {l["text"] for l in now}
            if len(before & after) < 0.8 * len(before | after):
                _act("trials_points.tap_d_blank", tap, D_BLANK, 1)                     # a pop-up (already claimed): close it
    log(f"Trials: point rewards claimed now: {', '.join(map(str, got)) or 'none (already taken)' if reached else 'none reached yet'}")


def _trials_claims(pressed):
    """One last look down the whole list for Claim buttons, then the badged point rewards."""
    _trials_next({t[0] for t in TRIALS_TASKS}, pressed)
    log(f"Trials: {sum(min(n, 2) for n in pressed.values())} Claim press(es) in this run")
    _act("trials_claims.treasures", _claim_chests)


def _packs_open(lines):
    """Is the Packs dialog of Lovebird Paradise showing?"""
    if _find(lines, "Merchant Guild", (0, 0, 900, 120)):
        return False                                # the shop page, not the dialog
    signs = (any(_fuzzy_in(l["text"], "Paradise Pack") for l in lines), any(_norm(l["text"]).startswith(_norm("Limit")) for l in lines),
             any(_norm(l["text"]).strip() == "buy" for l in lines), _free_button(lines) is not None,
             any(_norm(l["text"]).strip() == _norm("Packs") and l["x"] > 300 and l["y"] < 300 for l in lines))
    return sum(signs) >= 2                          # one label can be missed by the reader


def _open_packs():
    """Press 'Packs' once and wait for its dialog (a second press would go through to the page behind it)."""
    for _ in range(2):
        img, lines = _read()
        if _packs_open(lines) or (img is not None and _packs_open(_read_all(img))):
            return True
        low = lambda ls: [l for l in ls if l["y"] >= 300]      # not the title of the window
        hit = _tab_hit(low(lines), ("Packs",), exact=True) or (_tab_hit(low(_read_all(img)), ("Packs",), exact=True) if img is not None else None)
        if not hit:
            return False
        log(f"Lovebird: Packs at ({hit[0]}, {hit[1]})")
        _act("open_packs.tap_found", tap, hit[:2], 1.5)
        for _ in range(4):
            img, lines = _read()
            if _packs_open(lines) or (img is not None and _packs_open(_read_all(img))):
                return True
            if _find(lines, "Merchant Guild", (0, 0, 900, 120)):
                log("Lovebird: the shop opened instead of the packs - going back")
                _act("open_packs.back", _key_back, 1.5)
                return False
            time.sleep(0.5)
    return False


def _gem_buy_button(img, lines):
    """The Buy button of a pack priced in gems: (button line, price), or (None, why). The button must read exactly Buy, a
    gem icon must sit right above it, and nothing on its row may be a real-money price."""
    why = "no Buy button"
    for b in lines:
        if _norm(b["text"]).strip() != "buy":
            continue
        cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
        if any(_is_paid(l["text"]) for l in lines if abs(l["y"] + l["h"] // 2 - cy) < 85):
            why = "a real-money price is on the row of Buy"
            continue
        best = (0, 0, 0, 0)
        for half in (14, 18, 22, 26):
            for x in range(cx - 80, cx + 81, 4):
                for y in range(cy - 90, cy - 19, 4):
                    v = _pic_values(img.crop((x - half, y - half, x + half, y + half)).resize((20, 20)))
                    if v:
                        best = max(best, (sum(p * q for p, q in zip(v, _gem_values())), x, y, half))
        _, x, y, half = best
        sure = max(_gem_score(img, x, y, h, 3, 3, 1) for h in (half - 2, half, half + 2)) if best[0] > 0.6 else 0
        if sure < 0.85:
            why = f"no gem icon right above Buy (best {max(sure, best[0]):.2f})"
            continue
        got = [_price_number(t) for t in _ocr_variants(img, (x + half - 2, y - 22, x + half + 100, y + 22), ((2, True), (3, False), (3, True), (4, False)))]
        price = next((n for n in got if n is not None and got.count(n) >= 2), None)
        if price is None or price > LOVEBIRD_MAX_PRICE:
            why = f"price {'not read' if price is None else '%g gems' % price}"
            continue
        return b, price
    return None, why


def _limit_number(text):
    """'Limit: 10' -> 10, 'Limit: O' -> 0; None for any other text."""
    m = re.fullmatch(r"\W*[Ll][Ii1l]m[Ii1l]t\W*([0-9OoIl]{1,3})\W*", text)
    return int(m.group(1).translate(str.maketrans("OoIl", "0011"))) if m else None


def _lovebird_packs():
    """Lovebird Paradise > Packs: Free, then Buy -> Use for the pack priced in gems. Rows with 'Rs ...' are never touched."""
    what = "Value Event > Lovebird Paradise"
    if not _open_packs():
        _skip(f"{what} > Packs", "the packs did not open")
        return
    img = screenshot()
    lines = _read_all(img) if img is not None else []
    free = _free_button(lines)
    if free:
        log(f"Lovebird: pressing '{free['text']}'")
        _act("lovebird_packs.press_found", _tap_line, free, wait=1.2)
        _act("lovebird_packs.close_reward", _close_reward)
    else:
        log("Lovebird: no Free there (already taken today)")
    bought, spent, why, left = 0, 0, "", None
    while not bought:                               # once: Use takes all remaining packs
        if not _open_packs():                       # closing the reward screen can close the dialog too
            why = "the packs did not open again"
            break
        img = screenshot()
        lines = _read_all(img) if img is not None else []
        button, price = _gem_buy_button(img, lines) if img is not None else (None, "no picture of the screen")
        if not button and price == "no Buy button" and img is not None:     # read once more, enlarged
            button, price = _gem_buy_button(img, lines + _read_icons(img, (300, 120, 1920, 1080), 2))
        if not button:
            why = "" if price == "no Buy button" else price
            break
        cy = button["y"] + button["h"] // 2
        left = next((n for n in (_limit_number(l["text"]) for l in lines if abs(l["y"] + l["h"] // 2 - cy) < 85) if n), None)
        no = H.allow("Lovebird", price * (left or LOVEBIRD_MAX_BUYS))
        if no:
            why = no
            break
        _act("lovebird_packs.press_found_2", _tap_line, button, wait=1)
        use, end = None, time.time() + 4
        while not use and time.time() < end:
            img, now = _read()
            if _find(now, "Insufficient") or _find(now, "Not enough") or _find(now, "Top Up"):
                break
            use = next((l for l in now if _norm(l["text"]).strip() == "use"), None)
        if not use:
            why = "no 'Use' after pressing Buy, backed out"
            _act("lovebird_packs.back", _key_back, 1)
            break
        _act("lovebird_packs.press_found_3", _tap_line, use, wait=1.2)
        _act("lovebird_packs.close_reward_2", _close_reward)
        bought = left or 1
        spent = bought * price
        H.spent("Lovebird", spent, "gems")
        log(f"Lovebird: bought all remaining packs ({left if left else 'number not read'} x {price:g} gems)")
    log(f"Lovebird: {bought} pack(s) bought, {spent:g} gems" + (" or more (the Limit number was not read)" if bought and not left else ""))
    if why:
        _skip(f"{what}: Buy", why)
    elif not bought:
        log("Lovebird: nothing left to buy with gems")


def daily_value():
    """Value Event: Fortune Voucher -> ninja treasure, Special Pack -> Free, Lovebird Paradise -> Packs -> Free,
    then Buy (gems) -> Use, up to LOVEBIRD_MAX_BUYS times. Never a real-money price."""
    if not _act("value.icon_value_event", _home_icon, "Value Event", "Value", gate="Value Event"):
        return
    n = _PAGE["n"]
    if _act("value.tab_fortune_voucher", _tab, "Fortune Voucher", "Fortune"):
        _claimed("Value Event > Fortune Voucher", n + _act("value.treasures", _page_treasures), "ninja treasure")
    else:
        _skip("Value Event > Fortune Voucher", "tab not found")
    if _act("value.tab_special_pack", _tab, "Special Pack"):
        _act("value.free", _press_free, "Value Event > Special Pack")
    else:
        _skip("Value Event > Special Pack", "tab not found")
    if _at_home(_read()[1]):                        # a back key closed the menu: open it again
        _act("value.icon_value_event_2", _home_icon, "Value Event", "Value")
    if not _act("value.tab_lovebird", _tab, "Lovebird"):
        _skip("Value Event > Lovebird Paradise", "tab not found")
    else:
        _lovebird_packs()


# ---------- after Value Event: Autoplay Earnings, Quick Autoplay, the stage reward, Tasks (Jman, 30 Dec)
AUTOPLAY_ICON = (139, 848)          # hourglass, bottom left of the village (it never has a red badge)
QUICKAUTO_ICON = (347, 887)         # orange toad next to it
STAGE_BOX = (1640, 640, 1920, 800)  # right side of the village: "N more stage(s)" or "Claim"
STAGE_SPOT = (1809, 720)
_MARKET_RUN = {"bought": 0}         # Market purchases in this run, Path of Trials and Tasks together


def _spot_icon(name, spot, box, words, gate, badge_at=None):
    """Tap a village icon that has a fixed place, after checking that its label is read there (inside box). gate: only when
    it has a red badge. Returns the text lines of the village from before the tap, or None (nothing was opened)."""
    _PAGE["nothing"], _PAGE["tried"] = False, []
    if not go_home():
        return None
    label, badge, lines = None, not gate, []
    for look in range(3):
        img = screenshot()
        if img is None:
            continue
        lines = _read_all(img)
        named = lambda: next((l["text"] for l in lines if box[0] <= l["x"] + l["w"] // 2 <= box[2] and box[1] <= l["y"] <= box[3]
                               and any(_fuzzy_in(l["text"], w) for w in words)), None)
        label = label or named()
        if not label:                               # small label: read it enlarged
            lines += _read_icons(img, box, 3)
            label = named()
        if gate and not badge:
            badges = _red_badges(img)               # none on the whole village: the reading is in doubt, so open it
            badge = not badges or any(abs(x - badge_at[0]) < 50 and abs(y - badge_at[1]) < 50 if badge_at else
                                      5 <= x - spot[0] <= 75 and -80 <= y - spot[1] <= -15 for x, y in badges)
        if label and badge:
            break
        if look < 2:
            time.sleep(1.5)
    if not badge:
        log(f"nothing to claim: {name} (no red badge on its icon)")
        _PAGE["nothing"] = True
        return None
    if not lines:
        _skip(name, "no picture of the village")
        return None
    log(f"Home icon: {name} (read as '{label}')" if label else f"Home icon: {name} (label not read, using its usual place)")
    tap(spot, 1.5)
    return lines


def _gem_centre(img, cx, cy, half):
    """Like _gem_score, but only the middle of the icon: its corners show the button behind it, which is gold on some buttons.
    0.98 on the real Quick Autoplay button."""
    if "c" not in _GEM:
        _GEM["c"] = _pic_values(Image.open(io.BytesIO(base64.b64decode(_GEM_PNG))).convert("RGB").resize((20, 20)).crop((4, 4, 16, 16)))
    return max(_pic_score(img.crop((x - half, y - half, x + half, y + half)).resize((20, 20)).crop((4, 4, 16, 16)), _GEM["c"])
               for x in range(cx - 3, cx + 4) for y in range(cy - 3, cy + 4))


def _gem_near(img, button):
    """Is a gem icon on, or right above, this button?"""
    cx, cy = button["x"] + button["w"] // 2, button["y"] + button["h"] // 2
    for half in (14, 18, 22, 26):
        for x in range(cx - 110, cx + 81, 4):
            for y in range(cy - 80, cy + 41, 4):
                if x - half < 0 or y - half < 0 or x + half > 1920 or y + half > 1080:
                    continue
                if _pic_score(img.crop((x - half, y - half, x + half, y + half)).resize((20, 20)), _gem_values()) > 0.6 and _gem_centre(img, x, y, half) >= 0.9:
                    return True
    return False


def _free_claim(img, lines, before):
    """The free button of a page just opened: (line, "") or (None, why). Reads Free, or a gold Claim / Collect, was not
    there before the page opened, and has no price, number or gem on it."""
    why = "no Free / Claim / Collect button read"
    new = [l for l in lines if not any(_norm(l["text"]) == _norm(b["text"]) and abs(l["x"] - b["x"]) < 25 and abs(l["y"] - b["y"]) < 25
                                       for b in before)]
    free = [l for l in new if _free_button([l])]
    gold = [l for l in new if l["y"] > 100 and re.match(r"(claim|collect)(all)?(rewards?)?$", re.sub(r"[^a-z]", "", l["text"].lower()).replace("ciaim", "claim"))
            and _is_gold(img, l["x"] + l["w"] // 2, l["y"] + l["h"] // 2)]
    for b in free + gold:
        cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
        near = [l for l in new if l is not b and abs(l["y"] + l["h"] // 2 - cy) < 45 and abs(l["x"] + l["w"] // 2 - cx) < 130]
        if _is_paid(b["text"]) or _paid_near(new, (cx, cy)):
            why = f"a price or paid word is at '{b['text']}'"
        elif any(re.fullmatch(r"\W*[xX]?[\dOo][\dOo.,]*[KMkm]?\W*", l["text"]) for l in near):
            why = f"a number (a price?) is at '{b['text']}'"
        elif _gem_near(img, b):
            why = f"a gem icon is at '{b['text']}'"
        else:
            return b, ""
    return None, why


def _reward_shows():
    """Did a reward screen come up? Looks up to 3 times. Returns (yes or no, the lines read last)."""
    now = []
    for _ in range(3):
        img, now = _read()
        if _find(now, "Congratulations") or _find(now, "Tap anywhere blank") or (img is not None and _congrats_visible(img)):
            return True, now
        time.sleep(0.4)
    return False, now


def _attempts_left(lines):
    """The number of 'Daily Attempts Left: 4', also when it is read as a line of its own. None if not read for sure."""
    got = set()
    for l in lines:
        m = re.search(r"Left\W*([\dOo]{1,2})?\W*$", l["text"])
        if not m or not re.search(r"pts\s*Left", l["text"]):
            continue
        if m.group(1):
            got.add(int(re.sub("[Oo]", "0", m.group(1))))
        for r in lines:
            if re.fullmatch(r"[\dOo]{1,2}", r["text"].strip()) and abs(r["y"] - l["y"]) < 15 and 0 < r["x"] - l["x"] < 420:
                got.add(int(re.sub("[Oo]", "0", r["text"].strip())))
    return got.pop() if len(got) == 1 else None


QUICKAUTO_MAX_GEMS = 500            # Quick Autoplay: never pay more than this for one claim


def _gem_claim(img, lines):
    """The Quick Autoplay button when it costs gems: (a line to tap, price) or (None, why). The button is right above 'Daily
    Attempts Left'. There must be a gem icon on it, a price next to that, and nothing about real money."""
    a = next((l for l in lines if re.search(r"tt?empts\s*Left", l["text"]) or "ttempts" in l["text"]), None)
    if not a:
        return None, "'Daily Attempts Left' was not read"
    cx, cy = 960, a["y"] - 53                       # the Free button is at (951, 823) with that text at y 876
    if any(_is_paid(l["text"]) for l in lines if abs(l["y"] + l["h"] // 2 - cy) < 85 and 600 < l["x"] < 1320):
        return None, "a real-money price or paid word is at the button"
    best = (0, 0, 0, 0)
    for half in (14, 18, 22, 26):
        for x in range(cx - 150, cx + 91, 4):
            for y in range(cy - 36, cy + 37, 4):
                best = max(best, (_pic_score(img.crop((x - half, y - half, x + half, y + half)).resize((20, 20)), _gem_values()), x, y, half))
    score, x, y, half = best
    sure = max(_gem_centre(img, x, y, h) for h in (half - 2, half, half + 2)) if score > 0.6 else 0
    if sure < 0.9:
        return None, f"nothing free, and no gem icon on the button (best {max(sure, score):.2f})"
    got = [_price_number(t) for t in _ocr_variants(img, (x + half + 4, y - 24, x + half + 90, y + 24), ((2, True), (3, False), (3, True), (4, False)))]
    price = next((g for g in got if g is not None and got.count(g) >= 2), None)
    if not price:
        return None, "the gem price was not read for sure"
    if price > QUICKAUTO_MAX_GEMS:
        return None, f"it costs {price:g} gems, more than {QUICKAUTO_MAX_GEMS}"
    return {"text": f"{price:g} gems", "x": cx - 20, "y": y - 12, "w": 40, "h": 24}, price


def _autoplay_page(what, before, rounds=1, gems=False):
    """On an autoplay page: press the free claim. gems: when nothing is free any more, also the claims that cost gems (only
    with a gem picture, a price that is read for sure, and at most QUICKAUTO_MAX_GEMS each); else never one with a price. rounds: go on like that until no attempts are
    left, as long as the number left goes down after each press (or the button still says Free)."""
    n, why, last, spent = 0, "", None, 0
    for r in range(rounds):
        hit, left, lines, end = None, None, [], time.time() + (5 if r == 0 else 3)
        while time.time() < end:
            img = screenshot()
            if img is None:
                continue
            lines = _read_all(img)
            left = _attempts_left(lines)
            hit, why = _free_claim(img, lines, before)
            if left == 0 or (hit and (r == 0 or left != last or left is None)):
                break
            time.sleep(0.4)
        if r == 0:                                  # so the page can be refined from the log
            seen = [f"{l['text']} @{l['x']},{l['y']}" for l in sorted(lines, key=lambda l: (l["y"], l["x"]))
                    if not any(_norm(l["text"]) == _norm(b["text"]) for b in before)]
            log(f"{what}: page reads: {' | '.join(seen)[:900]}")
        if left is not None:
            log(f"{what}: {left} attempt(s) left")
        if left == 0:
            why = "no attempts left"
            break
        if r and left is not None and last is not None and left >= last:
            why = f"the number left did not go down ({last} -> {left})"
            break
        cost = 0
        if not hit and gems and left:
            hit, cost = _gem_claim(img, lines)
            if not hit:
                why, cost = cost, 0
        if cost:
            no = H.allow("Quick Autoplay", cost)
            if no:
                why = no
                break
        if not hit:
            around = [l["text"] for l in lines if 700 < l["x"] < 1250 and 780 < l["y"] < 900]
            why += f"; around the button: {' | '.join(around)}" if around else ""
            break
        if r and left is None and not _free_button([hit]):
            why = "the number left was not read"
            break
        last = left
        log(f"{what}: claiming for {cost:g} gems" if cost else f"{what}: pressing '{hit['text']}'")
        priced = _paid_screen(lines)
        _act("autoplay_page.press_found", _tap_line, hit, wait=1.2)
        got, now = _reward_shows()
        if not got and not priced and _paid_screen(now):
            log("Paid screen opened by mistake - backing out. It reads: " + " | ".join(l["text"] for l in now if 300 < l["x"] < 1600)[:400])
            _act("autoplay_page.back", _key_back, 1)
            why = "pressing it opened a paid screen, backed out"
            break
        n += 1
        spent += cost
        if cost:
            H.spent("Quick Autoplay", cost, "gems")
        if got:
            _act("autoplay_page.close_reward", _close_reward)
    if n:
        log(f"{what}: {n} claim(s), {spent:g} gems total")
    if rounds > 1 and n and why and why != "no attempts left":
        _skip(f"{what}: more claims", f"{why} - stopped after {n}")
    elif not n and why == "no attempts left":
        log(f"nothing to claim: {what}")
    elif not n:
        _skip(what, why)
    if n and not _at_home(_read()[1]):
        _act("autoplay_page.treasures", _claim_chests, ninja_only=True)
        _act("autoplay_page.treasures_2", _claim_plain)


def daily_autoplay():
    """Autoplay Earnings (hourglass, bottom left): the free claim. It has no red badge, so it is always opened."""
    before = _act("autoplay.icon_autoplay_earnings", _spot_icon, "Autoplay Earnings", AUTOPLAY_ICON, (0, 880, 250, 1010), ("Autoplay", "Earnings"), False)
    if before is not None:
        _guarded("Autoplay Earnings", lambda: _autoplay_page("Autoplay Earnings", before), 90)


def daily_quickauto():
    """Quick Autoplay (toad, bottom left): the free one, then the ones for gems, until no attempts are left (Jman). Always opened:
    the red badge goes away after the free one, while attempts are still left."""
    before = _act("quickauto.icon_quick_autoplay", _spot_icon, "Quick Autoplay", QUICKAUTO_ICON, (250, 890, 430, 990), ("Quick", "Autoplay"), False)
    if before is not None:
        _guarded("Quick Autoplay", lambda: _autoplay_page("Quick Autoplay", before, rounds=20, gems=True), 300, same=25)


def _stage_state():
    """The stage panel on the right side of the village: ("claim", where to tap), ("wait", None) or (None, None)."""
    img = screenshot()
    if img is None:
        return None, None
    lines = [l for l in _read_all(img) if STAGE_BOX[0] <= l["x"] <= STAGE_BOX[2] and STAGE_BOX[1] <= l["y"] <= STAGE_BOX[3]]
    texts = [" ".join(l["text"] for l in lines)] + _ocr_variants(img, STAGE_BOX, ((2, False), (2, True), (3, False), (3, True)))
    if any("stage" in _norm(t) for t in texts):
        return "wait", None
    says = [t for t in texts if any(_norm(w) == _norm("Claim") for w in t.split())]
    if len(says) >= 2 and not _is_paid(" ".join(texts)):
        l = next((l for l in lines if _norm(l["text"]) == _norm("Claim")), None)
        return "claim", (l["x"] + l["w"] // 2, l["y"] + l["h"] // 2) if l else STAGE_SPOT
    return None, None


def _stage_claim():
    """Press the stage panel while it reads Claim, until nothing is left (Jman). The first press can open the Phase Rewards
    page; the panel stays readable next to it. Three presses that do nothing end it."""
    n = dull = pressed = 0
    state = None
    phases = lambda ls: {t for l in ls for t in re.findall(r"\d{2,4}-\d{1,3}", l["text"])}
    for _ in range(15):
        state, spot = _stage_state()
        if state is None:
            _act("stage_claim.wait", time.sleep, 1)
            state, spot = _stage_state()
        if state != "claim":
            break
        if dull % 2:
            spot = STAGE_SPOT                       # the word did nothing: the icon above it
        before = _read()[1]
        priced = _paid_screen(before)
        log(f"Stage reward: Claim at {spot}")
        _act("stage_claim.tap_found", tap, spot, 1.2)
        pressed += 1
        got, now = _reward_shows()
        if got:
            _act("stage_claim.close_reward", _close_reward)
            n, dull = n + 1, 0
        elif not priced and _paid_screen(now):
            log("Paid screen opened by mistake - backing out")
            _act("stage_claim.back", _key_back, 1)
            _skip("Stage reward", "pressing Claim opened a paid screen, backed out")
            return
        elif phases(before) and phases(now) - phases(before):
            n, dull = n + 1, 0                      # the row of phases moved on
        elif not phases(before) and phases(now):
            log("Stage reward: Phase Rewards opened")
        else:
            dull += 1
            if dull >= 3:
                break
    if n:
        log(f"Stage reward: {n} claimed")
    if state == "wait":
        if not n:
            log("Stage reward: claimed (the panel shows the next stages now)" if pressed else "nothing to claim: stage reward")
    elif state == "claim":
        _skip("Stage reward", f"{n} claimed, but it still reads Claim" + (" and pressing it does nothing" if dull >= 3 else ""))
    elif not n:
        _skip("Stage reward", "its panel read neither 'Claim' nor 'more stage(s)'")


def daily_stage():
    """The stage reward panel on the right side of the village: only when it reads Claim."""
    if go_home():
        _guarded("Stage reward", _stage_claim, 180, same=12)


TASKS_LIST = (450, 380, 1100, 1040)     # the task texts; their buttons are right of it
TASKS_BUTTON_X = 1400                   # further right is the Pass panel: never touched
TASKS_CHESTS = [(20, 609), (40, 738), (60, 867), (80, 995), (100, 1124), (120, 1253)]    # Daily: (points needed, x of the chest)
TASKS_CHEST_Y = 293
TASKS_BUDGET = 20 * 60                  # seconds for the whole step
TASKS_NEVER = ("upgrade any ninja", "upgrade ninja", "recharge", "top up", "spend", "purchase")    # Jman's rule, or money


def _war_here():
    """The Great Ninja War map, from a Go button or from the village."""
    if _wait_text("Explore", (1550, 950, 1850, 1060), timeout=6):
        return True
    if go_home() and _act("war_here.open_d_great_war", _open, D_GREAT_WAR, "Explore", wait=3):
        return True
    _stuck(_DAILY_STEP, "Great Ninja War map did not open")
    return False


def _war_explore():
    """Sensory Exploration: tap every node that has a red badge, then back to the map."""
    _act("war_explore.tap_1740_950", tap, (1740, 950), 2)
    for _ in range(3):
        img, lines = _read()
        if _find(lines, "Sensory", (0, 0, 900, 120)):
            break
        _act("war_explore.wait", time.sleep, 2)
    n = 0
    if _find(lines, "Sensory", (0, 0, 900, 120)):
        for bx, by in _red_badges(img):
            if 300 < bx < 1350 and 100 < by < 950:
                _act("war_explore.tap_found", tap, (bx - 40, by + 45), 1.2)
                if _paid_screen(_read()[1]):
                    log("Paid screen opened by mistake - backing out")
                    _act("war_explore.back", _key_back, 1)
                    break
                _act("war_explore.close_reward", _dismiss)
                n += 1
        log(f"Great Ninja War: {n} exploration node(s) tapped")
    for _ in range(3):                              # back to the map (Sensory Exploration has a back arrow)
        img, lines = _read()
        if _find(lines, "Search", (0, 850, 700, 960)) and not _find(lines, "Sensory", (0, 0, 900, 120)):
            break
        _act("war_explore.back_2", _key_back, 1.5)
    return n


WAR_MINE = "Ninja Corps Training Base"      # Jman: gather there, not at the Gold Mine


def _war_mine_card():
    """Search panel, Regular: the last card on the right. Taps it, and checks that the text of the level slider names it."""
    for _ in range(2):
        _act("war_mine_card.swipe", adb, "shell", "input", "swipe", *map(str, _sc(1300, 800) + _sc(500, 800)), "600")
        _act("war_mine_card.wait", time.sleep, 1.2)
    img = screenshot()
    if img is None:
        return False
    names = lambda ls: [l for l in ls if _fuzzy_in(l["text"], "Training Base") or _fuzzy_in(l["text"], "Ninja Corps")]
    card = next((l for l in names(_read_all(img)) if 300 < l["x"] < 1700 and 620 < l["y"] < 860 and "attack" not in l["text"].lower()), None)
    x = card["x"] + card["w"] // 2 if card else 1451
    log(f"Great Ninja War: {WAR_MINE} card at x {x} ({'read' if card else 'its usual place'})")
    _act("war_mine_card.tap_found", tap, (x, 748), 1.5)
    img = screenshot()
    lines = _read_all(img) if img is not None else []
    if names(lines) or (img is not None and names(_read_icons(img, (0, 620, 1920, 1080), 2))):
        return True
    log("Great Ninja War: Search panel reads: " + " | ".join(l["text"] for l in lines if l["y"] > 600)[:400])
    return False


def _war_panel_button(img):
    """The button on the panel of a place on the map: Gather, Occupy, Garrison, Station or Attack - never one with a price."""
    lines = _read_all(img) if img is not None else []
    log("Great Ninja War: panel reads: " + " | ".join(f"{l['text']} @{l['x']},{l['y']}" for l in sorted(lines, key=lambda l: (l["y"], l["x"])))[:700])
    for w in ("Gather", "Occupy", "Garrison", "Station", "Attack"):
        for l in lines:
            if (l["x"] < 1000 and 600 < l["y"] < 1000 and _norm(l["text"]).startswith(_norm(w)) and len(l["text"]) <= len(w) + 3
                    and not _paid_near(lines, (l["x"] + l["w"] // 2, l["y"] + l["h"] // 2))):
                return l
    return None


def _war_march(target, button):
    """Search -> `target` -> `button` -> Quick Deploy -> March. "ok", "full" (no march free) or "no".
    (OCR can't read the card labels, so fixed spots are used and the panel's button text is checked afterwards)"""
    _act("war_march.tap_100_900", tap, (100, 900), 1.8)                            # Search
    img, lines = _read()
    if not _find(lines, "Regular", (0, 800, 400, 960)):
        _stuck(_DAILY_STEP, "Great Ninja War: Search panel did not open")
        return "no"
    _act("war_march.swipe", adb, "shell", "input", "swipe", *map(str, _sc(500, 800) + _sc(1500, 800)), "500")   # cards back to the start
    _act("war_march.wait", time.sleep, 1.5)
    if target == "Gold Mine":
        _act("war_march.swipe_2", adb, "shell", "input", "swipe", *map(str, _sc(1300, 800) + _sc(500, 800)), "600")
        _act("war_march.wait_2", time.sleep, 1.5)
        _act("war_march.tap_1200_735", tap, (1200, 735), 1.5)                       # Gold Mine card (after one swipe to the left)
    elif target == WAR_MINE:
        if not _war_mine_card():
            log(f"Great Ninja War: the {WAR_MINE} card was not found")
            _act("war_march.back", _key_back, 1)
            return "no"
    else:
        _act("war_march.tap_510_735", tap, (510, 735), 1.5)                        # first card: Stone Village Renegade
    _act("war_march.tap_1730_935", tap, (1730, 935), 2)                             # Search -> camera jumps to it and opens its panel
    img, lines = _read()
    b = _find(lines, button, (0, 820, 800, 960)) if button else _war_panel_button(img)
    if not b:
        log(f"Great Ninja War: no '{button or 'Gather / Occupy / Attack'}' button")
        _act("war_march.back_2", _key_back, 1)
        return "no"
    _act("war_march.press_found", _tap_line, b, dy=10, wait=1.5)
    img, lines = _read()
    if not _find(lines, "Quick Deploy"):
        log("Great Ninja War: Set Lineup did not open - marches full, done. Read: " + " | ".join(l["text"] for l in lines)[:400])
        _act("war_march.back_3", _key_back, 1)
        return "full"
    _act("war_march.tap_1825_590", tap, (1825, 590), 1)                             # Quick Deploy
    _act("war_march.tap_120_945", tap, (120, 945), 2)                              # March
    if _paid_screen(_read()[1]):
        log("Paid screen opened by mistake - backing out")
        _act("war_march.back_4", _key_back, 1)
        return "no"
    log(f"Great Ninja War: marched to {target}")
    return "ok"


def _task_war(target, button):
    if _war_here():
        r = _war_march(target, button)
        if r != "ok":
            _skip(f"Tasks > Great Ninja War {target}", "all marches are in use" if r == "full" else "the march could not be sent")


def _task_explore():
    if _war_here() and not _war_explore():
        _skip("Tasks > Great Ninja War exploration", "no exploration node with a red badge was found")


def _task_exam():
    """Mid-Ninja Exam: one free challenge (paid ones are never used)."""
    box = (1400, 900, 1800, 1040)
    lines = _wait_text("Free Challenge", box, timeout=4)
    if not lines:                                   # Go opened something else: the usual way, over the Arena
        if not (go_home() and _act("task_exam.open_d_arena", _open, D_ARENA, "Mid-Ninja Exam")):
            _stuck(_DAILY_STEP, "Arena did not open")
            return
        _act("task_exam.tap_270_450", tap, (270, 450), 1.5)                        # Mid-Ninja Exam
        lines = _wait_text("Free Challenge", box, timeout=5)
    l = _find(lines, "Free Challenge", box) if lines else None
    if not l or _is_paid(l["text"]):
        _skip("Tasks > Mid-Ninja Exam", "no free challenge left (paid ones are never used)")
        return
    log("Mid-Ninja Exam: Free Challenge")
    _act("task_exam.press_free_challenge", _tap_line, l, wait=2)
    if _paid_screen(_read()[1]):
        log("Paid screen opened by mistake - backing out")
        _act("task_exam.back", _key_back, 1)
        return
    end = time.time() + 60
    while time.time() < end:                        # result screen, or a short fight first
        img, lines = _read()
        for w in ("Victory", "Defeat", "Failed"):
            if _find(lines, w):
                log(f"Mid-Ninja Exam: {w}")
                end = 0
                break
        if img is None or not _battle_ui_visible(img):
            break
        _act("task_exam.skip", _try_skip)
        time.sleep(0.5)
    _act("task_exam.close_reward", _dismiss)


def _task_recruit():
    """Recruitment: one x10 with tickets (never buys any)."""
    if not _wait_text("Recruitment", (0, 0, 900, 120), timeout=5):
        _stuck(_DAILY_STEP + "_recruit", "Recruitment did not open")
        return
    if not _recruit_x10(10):
        _skip("Tasks > Recruit", "fewer than 10 tickets, or the ticket count was not read")


def _task_enhance():
    """'Enhance gear': the same gear steps as always (Refine once, on GEAR_NINJA). Enhance itself is never pressed (Jman)."""
    if go_home():
        daily_gear()


# (name, words that must all be in the task text, words that must not, what to do after Go, seconds)
TASKS_ROUTES = [
    ("Friendship points", ("friendship",), ("recruit",), lambda: _trial_friends(), 60),
    ("Renegade Challenge", ("renegade challenge",), (), lambda: _trial_renegade(), 300),
    ("Market", ("market",), (), lambda: _market_here(), 480),
    ("Recruit", ("recruit",), ("friendship",), lambda: _task_recruit(), 90),
    ("Obtain ninja", ("obtain", "ninja"), ("gear", "shard", "fragment"), lambda: _task_recruit(), 90),
    ("Ninja Training", ("ninja training",), (), lambda: _trial_training(), 120),
    ("Quick Autoplay", ("quick autoplay",), (), lambda: _autoplay_page("Quick Autoplay", [], rounds=3), 120),
    ("Cultivation Trip", ("cultivation",), (), lambda: _trial_cultivation(), 150),
    ("Ninja's Path", ("ninjas path",), (), lambda: _trial_story(), 120),
    ("Mid-Ninja Exam win", ("win", "exam"), (), lambda: _task_exam(), 120),
    ("Mid-Ninja Exam", ("exam",), ("win",), lambda: _task_exam(), 120),
    ("Dispatch", ("dispatch",), (), lambda: _dispatch_here(), 300),
    ("Great Ninja War renegades", ("renegade", "ninja war"), (), lambda: _task_war("Renegade", "Attack 5"), 120),
    ("Great Ninja War exploration", ("exploration",), (), lambda: _task_explore(), 120),
    ("Great Ninja War mine", ("gather",), (), lambda: _task_war(WAR_MINE, None), 120),
    ("Enhance gear", ("enhance", "gear"), (), lambda: _task_enhance(), 120),
]


def _tasks_has(text, word):
    return _norm(word) in _norm(text) or (len(_norm(word)) >= 7 and bool(_fuzzy_in(text, word)))


def _tasks_route(text):
    """The TASKS_ROUTES entry for a task text, or None."""
    if any(_tasks_has(text, w) for w in TASKS_NEVER):
        return None
    return next((r for r in TASKS_ROUTES if all(_tasks_has(text, w) for w in r[1]) and not any(_tasks_has(text, w) for w in r[2])), None)


def _tasks_open(gate=False):
    """Village -> Tasks. True when its page is showing."""
    for _ in range(2):
        if _act("tasks_open.icon_tasks", _spot_icon, "Tasks", D_TASKS, (1000, 985, 1300, 1080), ("Tasks", "Task"), gate) is None:
            return False
        if _wait_text("Refreshes", timeout=5):
            return True
        gate = False
    _skip("Tasks", "the Tasks page did not open")
    return False


def _tasks_tab(word):
    """Press the Daily / Weekly tab on the left, by its text."""
    img, lines = _read()
    if img is None:
        return False
    for more in (lambda: lines, lambda: _read_all(img), lambda: _read_icons(img, (0, 100, 640, 460), 3)):
        l = next((l for l in more() if l["x"] < 320 and 120 <= l["y"] <= 420 and _fuzzy_in(l["text"], word)), None)
        if l:
            log(f"Tab: {word} (read as '{l['text']}')")
            _act("tasks_tab.press_found", _tap_line, l, wait=1.2)
            return True
    return False


def _tasks_row(lines, y):
    """The text of the task whose button is at height y."""
    return " ".join(l["text"] for l in sorted(lines, key=lambda l: (l["y"], l["x"]))
                    if TASKS_LIST[0] <= l["x"] <= TASKS_LIST[2] and abs(l["y"] + l["h"] // 2 - y) < 55 and len(re.sub(r"[^A-Za-z]", "", l["text"])) >= 4)


def _tasks_view(img):
    """Everything read on the list, the button column read a second time enlarged (single buttons can be dropped)."""
    lines = _read_all(img)
    return lines + [l for l in _read_icons(img, (1080, 380, 1720, 1080), 3)
                    if not any(abs(l["x"] - m["x"]) < 25 and abs(l["y"] - m["y"]) < 20 for m in lines)]


def _tasks_buttons(lines, word):
    """Lines right of the list that read exactly `word`, top to bottom. The Pass panel is further right."""
    return sorted((l for l in lines if TASKS_LIST[2] < l["x"] < TASKS_BUTTON_X and TASKS_LIST[1] <= l["y"] <= TASKS_LIST[3]
                   and _norm(l["text"]) == _norm(word)), key=lambda l: l["y"])


def _tasks_same(a, b):
    if a is None or b is None:
        return False
    x, y = (i.crop(TASKS_LIST).convert("L").resize((65, 66)).tobytes() for i in (a, b))
    return sum(abs(p - q) for p, q in zip(x, y)) / len(x) < 2


def _tasks_top():
    for _ in range(3):
        _act("tasks_top.swipe", adb, "shell", "input", "swipe", *map(str, _sc(850, 450) + _sc(850, 1000)), "300")
    _settle(1)


def _tasks_claim_top(tab):
    """Press the top gold Claim: it claims every finished task at once (Jman). Looks again, 3 presses at most."""
    _tasks_top()
    for n in range(4):
        img = screenshot()
        if img is None:
            return
        lines = _tasks_view(img)
        hit = next((l for l in _tasks_buttons(lines, "Claim") if _is_gold(img, l["x"] + l["w"] // 2, l["y"] + l["h"] // 2)), None)
        if not hit:
            log(f"Tasks: {tab}: " + ("everything finished is claimed" if n else "no Claim button"))
            return
        if n == 3:
            _skip(f"Tasks > {tab} Claim", "pressed 3 times, a Claim button is still there")
            return
        priced = _paid_screen(lines)                # the page shows the Pass, a task text can say "Spend ..."
        log(f"Tasks: {tab}: top Claim ('{_tasks_row(lines, hit['y'] + hit['h'] // 2)}')")
        _act("tasks_claim_top.press_found", _tap_line, hit, wait=1.2)
        got, now = _reward_shows()
        if got:
            _act("tasks_claim_top.close_reward", _close_reward)
        elif not priced and _paid_screen(now):
            log("Paid screen opened by mistake - backing out")
            _act("tasks_claim_top.back", _key_back, 1)
            return


def _tasks_down(seen, until=None, word="Go"):
    """Go down the list once and put the text of every task that shows `word` into `seen`.
    until: a route name; stop there and return its button."""
    _tasks_top()
    last = None
    for _ in range(10):
        img = screenshot()
        if img is None or _tasks_same(img, last):
            return None
        last = img
        lines = _tasks_view(img)
        for l in _tasks_buttons(lines, word):
            row = _tasks_row(lines, l["y"] + l["h"] // 2)
            if not row:
                continue
            route = _tasks_route(row)
            if until and route and route[0] == until:
                return l
            if row not in seen:
                seen.append(row)
        _act("tasks_down.swipe", adb, "shell", "input", "swipe", *map(str, _sc(850, 950) + _sc(850, 600)), "900")
        _settle(1.2)
    return None


def _tasks_marks(lines, known):
    """The activity chests: (points now, [(points needed, x), ...]), or None if it is not clear.
    known: the chests, when they are known (Daily); else the row of rising numbers under the chests is read (Weekly)."""
    nums = []
    for l in lines:
        m = re.fullmatch(r"([\dOo]{1,4})(\s*/\s*[\dOo]{2,4})?", l["text"].strip())
        if m and 200 <= l["x"] <= 1500 and 150 <= l["y"] <= 420:
            nums.append((int(re.sub("[Oo]", "0", m.group(1))), l["x"] + l["w"] // 2, l["y"] + l["h"] // 2))
    marks = known
    for _, _, y in nums if not known else ():
        row = sorted((n for n in nums if abs(n[2] - y) <= 12), key=lambda n: n[1])
        while row and abs(row[0][1] - TASKS_CHESTS[0][1]) > 60:
            row.pop(0)
        if len(row) >= 3 and y > TASKS_CHEST_Y and all(a[0] < b[0] for a, b in zip(row, row[1:])) and all(n[0] and n[0] % 5 == 0 for n in row):
            marks = [(n[0], n[1]) for n in row]
            break
    if not marks:
        return None
    left = {n[0] for n in nums if n[1] < marks[0][1] - 60}      # the points stand left of the chests, under the cat
    return (left.pop(), marks) if len(left) == 1 else None


def _tasks_chests(tab):
    """Tap the highest activity chest whose points are reached: it claims the lower ones too (Jman). Never one that is not reached."""
    known = TASKS_CHESTS                            # Weekly has the same ones (seen on 30 Dec)
    img = screenshot()
    if img is None:
        return
    a, b = (_tasks_marks(ls, known) for ls in (_read_all(img), _read_icons(img, (200, 120, 1500, 430), 2)))
    if not a or not b or a[0] != b[0] or [m[0] for m in a[1]] != [m[0] for m in b[1]]:
        _skip(f"Tasks > {tab} chests", f"the points could not be read for sure (read: {a and a[0]} and {b and b[0]})")
        return
    points, marks = a
    reached = [m for m in marks if m[0] <= points]
    log(f"Tasks: {tab} {points} points, chests reached: {', '.join(str(m) for m, _ in reached) or 'none'} of {', '.join(str(m) for m, _ in marks)}")
    for need, x in reached[-1:]:
        lines = _read()[1]
        if not _find(lines, "Refreshes") or _paid_near(lines, (x, TASKS_CHEST_Y)):
            _skip(f"Tasks > {tab} chest for {need} points", "the page was not showing, or a price is next to it")
            return
        before = {l["text"] for l in lines}
        _act("tasks_chests.tap_found", tap, (x, TASKS_CHEST_Y), 1.2)
        ok, now = _reward_shows()
        if ok:
            log(f"Tasks: {tab} chest for {need} points claimed, the lower ones with it")
            _act("tasks_chests.close_reward", _close_reward)
        else:
            log(f"Tasks: {tab} chest for {need} points gave nothing (already taken)")
        if not ok and _at_home(now):
            _skip(f"Tasks > {tab} chest for {need} points", "the page closed after tapping it")
            return
        if not ok and len(before & {l["text"] for l in now}) < 0.8 * len(before | {l["text"] for l in now}):
            _act("tasks_chests.tap_d_blank", tap, D_BLANK, 1)                         # already claimed: only a pop-up


def _tasks_first(seen):
    if not _tasks_tab("Daily"):
        log("Tasks: the Daily tab was not read - staying on the tab that opened")
    img = screenshot()
    if img is not None:                             # keep the page for checking the layout later
        try:
            img.save(os.path.join(PICTURES, "bot_tasks_daily.png"))
        except Exception:
            pass
        log("Tasks: page reads: " + " | ".join(f"{l['text']} @{l['x']},{l['y']}" for l in sorted(_read_all(img), key=lambda l: (l["y"], l["x"])))[:1200])
    _tasks_claim_top("Daily")
    _tasks_down(seen)


def _tasks_last():
    """After all tasks: the claims of both tabs, then the chests - the Daily ones very last."""
    _tasks_tab("Daily")
    _tasks_claim_top("Daily")
    if _tasks_tab("Weekly"):
        _tasks_claim_top("Weekly")
        _tasks_chests("Weekly")
        if not _tasks_tab("Daily"):
            _skip("Tasks > Daily chests", "could not get back to the Daily tab")
            return
    else:
        _skip("Tasks > Weekly", "its tab was not read")
    _tasks_chests("Daily")


def daily_tasks2():
    """Tasks: top Claim, do the unfinished daily tasks that have a working step (one try each), top Claim again, then the
    activity chests. Every other unfinished task is written in the log."""
    if not _tasks_open(gate=True):
        return
    stop = time.time() + TASKS_BUDGET
    seen, did = [], 0
    _guarded("Tasks > list", lambda: _tasks_first(seen), 200, same=5)
    todo = []
    for row in seen:
        route = _tasks_route(row)
        if route and route[0] in TASKS_SKIP:
            log(f"Tasks: left alone, as set: {row}")
        elif route:
            if route not in todo:
                todo.append(route)
        elif any(_tasks_has(row, w) for w in TASKS_NEVER):
            log(f"Tasks: left alone on purpose: {row}")
        else:
            why = " - one autoplay claim per run is not enough for it" if _tasks_has(row, "autoplay rewards") else ""
            log(f"NOT DONE (no step yet): {row}{why}")
            _SKIPPED.append(f"{_DAILY_STEP}: NOT DONE (no step yet): {row}{why}")
    log("Tasks: to do now: " + (", ".join(r[0] for r in todo) or "nothing"))
    for name, _, _, action, seconds in todo:
        what = f"Tasks > {name}"
        if name == "Market" and _MARKET_RUN["bought"] >= MARKET_BUYS:
            _skip(what, f"{MARKET_BUYS} items were already bought in this run")
            continue
        if time.time() > stop:
            _skip(what, f"the whole step took longer than {TASKS_BUDGET // 60} minutes")
            continue
        if not _tasks_open():
            _skip(what, "could not get back to Tasks")
            continue
        found = {}

        def find():
            _tasks_tab("Daily")
            found["go"] = _tasks_down([], until=name)
        if not _guarded(f"{what} (finding it)", find, 90):
            continue
        if not found["go"]:
            log(f"Tasks: {name} no longer shows Go")
            continue
        log(f"Tasks: Go -> {name}")
        did += 1

        def go():
            _act("tasks2.press_found", _tap_line, found["go"], wait=1.5)
            _trials_visit(action)
        _guarded(what, go, min(seconds, max(stop - time.time(), 30)))
        if name in ("Enhance gear", "Dispatch", "Great Ninja War mine") and _tasks_open():
            def look():
                _tasks_tab("Daily")
                found["done"] = _tasks_down([], until=name, word="Claim") is not None
                found["still"] = not found["done"] and _tasks_down([], until=name) is not None
            _guarded(f"{what} (checking it)", look, 120)
            if found.get("done"):
                log(f"Tasks: {name} now shows Claim" + (" - Refine counts for it" if name == "Enhance gear" else ""))
            elif found.get("still") and name != "Enhance gear":
                log(f"Tasks: {name} still shows Go")
            elif found.get("still"):
                _skip(what, "it still shows Go after the gear step - Refine does not count for it")
            else:
                log(f"Tasks: {name} shows neither Go nor Claim now")
    if did and not _tasks_open():
        _skip("Tasks > last claims and chests", "could not get back to Tasks")
        return
    _guarded("Tasks > last claims and chests", _tasks_last, 240, same=5)
    log(f"Tasks: {did} task(s) opened with Go")


# ---------------------------------------------------------------- Ninja Village, Realm Adventure, Ranked (Jman, 30 Dec)
VILLAGE_TABS = {"Details": 167, "Gift": 423, "Settlement": 551, "Tech": 807}     # left side; Member is never opened
VILLAGE_NO_STEP = ("Village Battle", "Subjugation", "Tsukuyomi", "Three Armies")   # only logged
WIND_SECONDS = 60               # Call of the Wind: fight this long, then leave
RANKED_MATCH = (1570, 805)


def _village_tab(name):
    """Open one tab of the Ninja Village page. False if the page is not there."""
    for look in range(3):
        img = screenshot()
        lines = _read_all(img) if img is not None else []
        tabs = [l for l in lines if l["x"] < 330 and l["y"] > 120 and any(_find([l], w) for w in ("Details", "Member", "Settlement", "Renegade Hub"))]
        if len(tabs) >= 2:
            hit = next((l for l in lines if l["x"] < 330 and abs(l["y"] - VILLAGE_TABS[name]) < 45 and _find([l], name)), None)
            _act("village_tab.tap_found", tap, (120, hit["y"] + hit["h"] // 2 if hit else VILLAGE_TABS[name]), 1.2)
            _PAGE["tried"] = []
            _act("village_tab.treasures", _claim_plain, only_cats=True)
            return True
        if look == 0:
            _act("village_tab.back", _key_back, 1)                            # a window left open on top of it
    _skip(f"Ninja Village > {name}", "the village page is not showing")
    return False


def _village_badges():
    """Write down which village parts without a step have a red badge."""
    img = screenshot()
    if img is None:
        return
    lines, seen = _read_all(img), []
    for bx, by in _marks(img):
        near = [(abs(l["x"] + l["w"] // 2 - bx) + abs(l["y"] - by), w) for l in lines for w in VILLAGE_NO_STEP if _find([l], w)
                and abs(l["x"] + l["w"] // 2 - bx) < 170 and -40 < l["y"] - by < 150]
        if near and min(near)[1] not in seen:
            seen.append(min(near)[1])
    log("Ninja Village: red mark, but no step yet: " + (", ".join(seen) or "none"))


def _village_flame(img):
    """The little flame of the recommended Tech node, or None."""
    px, pts = img.load(), []
    for y in range(90, 960, 3):
        for x in range(300, 1900, 3):
            r, g, b = px[x, y]
            if r > 230 and 90 < g < 190 and b < 70:
                pts.append((x, y))
    return (sum(q[0] for q in pts) // len(pts), sum(q[1] for q in pts) // len(pts)) if len(pts) >= 6 else None


def _donate_left(lines):
    a = _find(lines, "Attempts Left")
    m = re.search(r"Left\W*([\dOoIl|]{1,2})(?![\w|])", a["text"]) if a else None
    return a is not None, int(re.sub("[Il|]", "1", re.sub("[Oo]", "0", m.group(1)))) if m else None


def _gold_button(img, lines, button):
    """Is this the button that costs gold (its colour differs from window to window)? It must read 'Gold Donation' or have a
    gold amount like 489K at it, and no gem. Returns (yes or no, why not)."""
    x, y = button
    if _gem_near(img, {"x": x - 40, "y": y - 12, "w": 80, "h": 24, "text": ""}):
        return False, "the button there costs gems"
    for l in lines:
        dx, dy = abs(l["x"] + l["w"] // 2 - x), abs(l["y"] + l["h"] // 2 - y)
        if (dx < 150 and dy < 40 and _find([l], "Gold Donation")) or (dx < 150 and dy < 120 and re.fullmatch(r"\W*[\dOoIl.,]+\s?[KM]\W*", l["text"])):
            return True, ""
    return False, "no 'Gold Donation' and no gold amount was read at the button"


def _donate(what, button, marker, times=None, again=None):
    """In a donation window: press the gold button until no attempts are left, then close the window. A button with a gem on
    it is never pressed. again: opens the window again when the game closes it after a donation."""
    times = DONATIONS if times is None else times
    lines = _wait_text(marker, timeout=4)
    if not lines:
        _skip(what, f"the donation window ({marker}) did not open")
        return
    n, last, same, why, opened, blind = 0, None, 0, "", 0, 0
    while n < times:
        img, lines = _read()
        shown, left = _donate_left(lines)
        if not shown:
            if _find(lines, "Congratulations") or _find(lines, "Tap anywhere blank") or (img is not None and _congrats_visible(img)):
                _act("donate.tap_d_blank", tap, D_BLANK, 1)
                continue
            blind += 1
            if blind < 3:
                time.sleep(0.4)
                continue
            if n and again and opened < times and not _find(lines, marker):
                opened, blind = opened + 1, 0
                if again() and _wait_text(marker, timeout=4):
                    continue
                why = "the donation window closed and did not open again"
                break
            why = "the attempts left are not readable"
            log(f"{what}: the window reads: " + " | ".join(l["text"] for l in lines if 400 < l["x"] < 1500 and l["y"] > 500)[:400])
            break
        blind = 0
        if left == 0:
            break
        same = same + 1 if left is not None and left == last else 0
        if same >= 2:
            why = f"pressing it does not lower the attempts ({left} left)"
            break
        last = left
        ok, why = _gold_button(img, lines, button)
        if not ok:
            break
        gold = next((g for g in (_price_number(l["text"]) for l in lines if abs(l["x"] + l["w"] // 2 - button[0]) < 160 and abs(l["y"] - button[1]) < 110) if g and g >= 1000), None)
        why = H.allow_gold(what, gold)
        if why:
            break
        if n == 0:
            around = [l["text"] for l in lines if abs(l["x"] + l["w"] // 2 - button[0]) < 300 and abs(l["y"] - button[1]) < 130]
            log(f"{what}: donating gold at {button}" + (f", {left} attempt(s) left" if left is not None else "") + f". It reads: {' | '.join(around)[:200]}")
        screen = lambda ls: [l for l in ls if not (225 <= l["y"] <= 262 or l["y"] > 1030)]     # without the chat banners
        priced = _paid_screen(screen(lines))
        _act("donate.tap_found", tap, button, 1)
        n += 1
        H.spent(what, gold, "gold")
        now = screen(_read()[1])
        if not priced and _paid_screen(now):
            log("Paid screen opened by mistake - backing out. It reads: " + " | ".join(l["text"] for l in now if l["x"] > 330)[:500])
            _act("donate.back", _key_back, 1)
            why = "pressing it opened a paid screen, backed out"
            break
    log(f"{what}: {n} press(es)" + (f", the window was opened again {opened} time(s)" if opened else "") if n else f"{what}: nothing donated")
    if why:
        _skip(what, why)
    if _find(_read()[1], marker):
        _act("donate.tap_1475_195", tap, (1475, 195), 1)                         # close the window with its X


def _village_tech():
    if not _village_tab("Tech"):
        return
    f = None
    for _ in range(3):
        img = screenshot()
        f = _village_flame(img) if img is not None else None
        if f:
            break
        time.sleep(0.5)
    if not f:
        _skip("Ninja Village > Tech", "the recommended node (flame) was not found")
        return
    again = lambda: _act("village_tech.tap_found", tap, (f[0] + 67, f[1] + 79), 1.2) or True
    again()
    _donate("Ninja Village > Tech", (1200, 810), "Village Points", again=again)


def _village_settlement():
    if not _village_tab("Settlement"):
        return

    def again():
        for _ in range(3):
            d = _find(_read()[1], "Donate", (550, 300, 800, 1000))
            if d and not _is_paid(d["text"]):
                _act("village_settlement.press_donate", _tap_line, d, wait=1.2)
                return True
            time.sleep(0.4)
        return False
    if again():
        _donate("Ninja Village > Settlement", (1158, 808), "Donation Relay", again=again)
    else:
        _skip("Ninja Village > Settlement", "no Donate button was read")


def _marks(img):
    """Red '!' marks on the village pages: smaller and a little lighter than the ones on the village icons, which
    _red_badges() finds. Both kinds, as centres."""
    s = img.resize((960, 540))
    q, out = s.load(), _red_badges(img)
    red = {(x, y) for y in range(540) for x in range(960) if q[x, y][0] > 170 and q[x, y][1] < 90 and q[x, y][2] < 90}
    while red:
        todo, pts = [red.pop()], []
        while todo:
            c = todo.pop()
            pts.append(c)
            for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
                if n in red:
                    red.discard(n)
                    todo.append(n)
        xs, ys = [c[0] for c in pts], [c[1] for c in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        w, h = x1 - x0 + 1, y1 - y0 + 1
        if not (10 <= w <= 16 and 10 <= h <= 16 and 0.45 < len(pts) / (w * h) < 0.95):
            continue
        mid = (x0 + x1) // 2
        if sum(1 for y in range(y0 + 1, y1) for x in range(mid - 1, mid + 3) if min(q[x, y]) > 150) >= 8 \
                and not any(abs(mid * 2 - a) < 14 and abs(y0 + y1 - b) < 14 for a, b in out):
            out.append((mid * 2, y0 + y1))
    return out


def _marked(x, y, near=40):
    """Is there a red mark at this place of the village page? Up to 3 looks."""
    for _ in range(3):
        img = screenshot()
        if img is not None and any(abs(a - x) < near and abs(b - y) < near for a, b in _marks(img)):
            return True
        time.sleep(0.4)
    return False


INVASION_ICON = (620, 850)      # its label on the first village page
INVASION_WINS = 12              # battles per day (Jman)
INVASION_RETRIES = 2            # losses in a row before it stops


def _village_open():
    """From anywhere: village -> Ninja Village page."""
    if not go_home():
        return False
    for _ in range(2):
        _act("village_open.tap_d_village", tap, D_VILLAGE, 1)
        if _wait_text("Village Notice", timeout=5) or _find(_read()[1], "Renegade Hub"):
            return True
        if not go_home():
            return False
    return False


def _invasion_won(lines):
    """12/12 (or more precisely N/12 with N = 12) on its page."""
    return any(re.search(r"(?<!\d)12\s*/\s*12(?!\d)", l["text"]) for l in lines)


def _village_invasion():
    """Rogue Ninja Invasion: Challenge -> Quick Deploy -> Challenge -> Skip -> Next, until 12 battles are won or no attempts
    are left. Never Sweep, never more attempts than the free ones."""
    what = "Rogue Ninja Invasion"
    if not _village_open():
        _skip(what, "the village page did not open")
        return
    if not _marked(661, 800):
        log(f"nothing to do: {what} (no red mark on it)")
        return
    for spot in (INVASION_ICON, (590, 820)):
        _act("village_invasion.tap_found", tap, spot, 1)
        if _wait_text("Attempts Left", timeout=5):
            break
    else:
        _skip(what, "its page did not open ('Attempts Left' was not read)")
        return
    wins = losses = unread = stuck = shop = 0
    fighting = deployed = started = False
    why, moved = "", time.time()
    while wins < INVASION_WINS:
        if time.time() - moved > 100:
            why = "nothing moved for 100 s"
            break
        img, lines = _read()
        if img is None:
            continue
        if _battle_ui_visible(img):
            if not fighting:
                fighting, deployed, moved = True, False, time.time()
            q = _skip_point(img)
            if q:
                _act("village_invasion.tap_found_2", tap, q, 0.5, same=8)
            continue
        if _find(lines, "Beast") and _beast_popup_visible(img):
            _act("village_invasion.tap_beast_cancel", tap, BEAST_CANCEL, 1)
            why = "Tailed Beast reminder - cancelled"
            break
        if _paid_screen(lines) or _find(lines, "Purchase") or _find(lines, "Buy"):
            log("Rogue Ninja Invasion: a buy window opened (no attempts left?) - backing out. It reads: "
                + " | ".join(l["text"] for l in lines if 300 < l["x"] < 1600)[:300])
            _act("village_invasion.back", _key_back, 1)
            shop += 1
            if shop > 1:
                why = "a buy window opened again, backed out"
                break
            fighting = False
            continue                                # its page tells whether attempts are left
        nxt = next((l for l in lines if re.fullmatch(r"next(stage|battle|round)?", _norm(l["text"]).replace(" ", ""))), None)
        lost = _find(lines, "Defeat") or _find(lines, "Failed")
        end = nxt or lost or _find(lines, "Victory") or _find(lines, "Tap anywhere")
        if end:
            if fighting:
                fighting, moved = False, time.time()
                if lost:
                    losses += 1
                    log(f"{what}: battle lost ({losses} in a row)")
                else:
                    wins, losses = wins + 1, 0
                    log(f"{what}: battle won ({wins} in this run)")
                if losses > INVASION_RETRIES:
                    why = f"lost {losses} times in a row"
                    break
            if nxt and not lost and wins < INVASION_WINS:
                _act("village_invasion.press_found", _tap_line, nxt, wait=0.8)
            else:
                _act("village_invasion.tap_d_blank", tap, D_BLANK, 0.8)
            continue
        q = _find(lines, "Quick Deploy")
        if q:                                       # line-up screen
            c = _find(lines, "Challenge", (900, 700, 1920, 1080))
            if not deployed:
                _act("village_invasion.press_quick_deploy", _tap_line, q, wait=0.8)
                deployed = True
            elif c:
                _act("village_invasion.press_challenge", _tap_line, c, wait=1)
                started, stuck = True, stuck + 1
                if stuck > 4 and not fighting and wins + losses == 0:
                    why = "the battle does not start"
                    break
            continue
        shown, left = any(re.search(r"pts\s*Left", l["text"]) for l in lines), _attempts_left(lines)
        if shown and (left == 0 or _invasion_won(lines)):
            log(f"{what}: " + ("12 of 12 are won" if left else "no attempts left"))
            break
        if shown and left is None:
            unread += 1
            if unread >= 4:
                why = "the attempts left are not readable"
                break
            continue
        c = _find(lines, "Challenge", (1450, 760, 1750, 870)) if shown else None
        if c:
            unread, deployed = 0, False
            _act("village_invasion.press_challenge_2", _tap_line, c, wait=0.8)                  # always Challenge (Sweep does not win new battles)
    log(f"{what}: {wins} battle(s) won in this run" if wins or started else f"nothing to do: {what}")
    if why:
        _skip(what, f"{why}; {wins} won in this run")


HUB_TABS = ("Primary", "Intermediate", "Advanced")
HUB_WANTED = ("Advancement Stone", "SP Ninja Shard", "Nephrite (gems)", "targeted voucher", "stamina")     # Jman's order, best first


def _hub_item(name):
    """Place of an item in HUB_WANTED (0 = best), or None for everything else. Exact words only: a choice cannot be undone,
    and 'Advanced Enhancement Stone' is not the Advancement Stone."""
    t = _norm(name)
    flat = t.replace(" ", "")
    if "advancement" in flat and "enhancement" not in flat and "advanced" not in flat:
        return 0
    if "ninjashard" in flat and re.search(r"(^|\W)[s5]p", t):
        return 1
    if "nephrite" in flat:
        return 2
    if "target" in flat and "voucher" in flat:
        return 3
    if "stamina" in flat:
        return 4
    return None


def _hub_rank(item):
    """Place of a HUB_WANTED item in the player's order (0 = best), or None if it is never taken."""
    return HUB_ORDER.index(item) if item in HUB_ORDER else None


def _hub_kind(name):
    item = _hub_item(name)
    return None if item is None else _hub_rank(item)


def _hub_doubt(name):
    """Looks nearly like one of the wanted items, but was not read exactly."""
    flat = _norm(name).replace(" ", "")
    return _hub_item(name) is None and "enhancement" not in flat and "advanced" not in flat and "ninjashard" not in flat \
        and any(_fuzzy_in(name, w) for w in ("Advancement", "Nephrite", "Ninja Shard", "Stamina"))


def _hub_rows(img):
    """The rows of the 'Renegade Hub - Item' window: [(item name, Claim line)]. A name that was not read is ''."""
    lines = _read_all(img)
    rows = []
    claims = [c for c in lines if _norm(c["text"]).replace(" ", "") in ("ciaim", "claim")]
    gaps = [abs(a["y"] - b["y"]) for a in claims for b in claims if abs(a["y"] - b["y"]) > 40]
    half = min(55, min(gaps) // 2 - 4) if gaps else 55      # a name can have two lines, but never reach into the next row
    for c in claims:
        cy = c["y"] + c["h"] // 2
        if any(abs(cy - (o["y"] + o["h"] // 2)) < 30 for _, o in rows):
            continue
        box = (max(c["x"] - 900, 0), max(cy - half, 0), c["x"] - 20, min(cy + half, 1080))
        name = " ".join(l["text"] for l in sorted(lines, key=lambda l: (l["y"], l["x"])) if box[0] <= l["x"] and l["x"] + l["w"] <= box[2] + 20 and box[1] <= l["y"] + l["h"] // 2 <= box[3])
        if not re.search(r"[A-Za-z]{4}", name):     # small text: read this row enlarged
            name = max(_ocr_variants(img, box, ((2, False), (3, False), (3, True))), key=len)
        if _hub_doubt(name):
            name = next((v for v in _ocr_variants(img, box, ((2, False), (3, False), (3, True))) if _hub_item(v) is not None), name)
        rows.append((name if re.search(r"[A-Za-z]{4}", name) else "", c))
    return sorted(rows, key=lambda r: r[1]["y"])


def _hub_pick():
    """In the item window: find the best item by name (also further down the list) and claim that one. (what it was, "") or
    (None, why not)."""
    seen, best, last, page = [], None, None, 0
    for page in range(4):
        img = screenshot()
        rows = _hub_rows(img) if img is not None else []
        if not rows:
            if img is not None and _find(_read_all(img), "Claimed"):
                return None, "already taken"
            return None, "no Claim buttons were read"
        if any(not n for n, _ in rows):
            return None, "the name of an item was not read: " + " | ".join(n or "?" for n, _ in rows)
        if any(_hub_doubt(n) for n, _ in rows):
            return None, "an item name was not read exactly: " + " | ".join(n for n, _ in rows)
        names = [_norm(n) for n, _ in rows]
        if names == last:
            break                                   # the list does not go further
        last = names
        seen += [n for n, _ in rows if n not in seen]
        for n, c in rows:
            k = _hub_kind(n)
            if k is not None and (best is None or k < best[0]):
                best = (k, n, page)
        if best and best[0] == 0:
            break
        x, y0, y1 = rows[0][1]["x"] - 350, rows[-1][1]["y"], rows[0][1]["y"]
        if len(rows) < 2:
            break
        _act("hub_pick.swipe", adb, "shell", "input", "swipe", *map(str, _sc(x, y0) + _sc(x, y1)), "700")
        _settle(1.2)
    log("Renegade Hub: items: " + " | ".join(seen)[:400])
    if _hub_rank(3) is not None and (not best or best[0] > _hub_rank(3)) and any("voucher" in _norm(n) for n in seen):
        return None, "is one of these vouchers the targeted one? Nothing taken: " + " | ".join(seen)
    if not best:
        return None, "none of the wanted items is there: " + " | ".join(seen)
    for _ in range(5):                              # the list may have moved: find that row again
        img = screenshot()
        rows = _hub_rows(img) if img is not None else []
        hit = next((c for n, c in rows if _hub_kind(n) == best[0]), None)
        if hit:
            break
        if len(rows) >= 2:
            x, y0, y1 = rows[0][1]["x"] - 350, rows[0][1]["y"], rows[-1][1]["y"]
            _act("hub_pick.swipe_2", adb, "shell", "input", "swipe", *map(str, _sc(x, y0) + _sc(x, y1)), "700")      # back up
        _settle(1.2)
    else:
        return None, f"'{best[1]}' was not found again in the list"
    if not _is_gold(img, hit["x"] + hit["w"] // 2, hit["y"] + hit["h"] // 2):
        return None, f"the Claim of '{best[1]}' is grey"
    log(f"Renegade Hub: taking {HUB_WANTED[HUB_ORDER[best[0]]]}: {best[1]}")
    _act("hub_pick.press_found", _tap_line, hit, wait=1.2)
    got, now = _reward_shows()
    if not got:
        ok = _find(now, "Confirm")
        if ok and not _paid_screen(now) and not any(_find(now, w) for w in ("Cost", "Consume", "Purchase", "Buy")):
            log("Renegade Hub: it asks: " + " | ".join(l["text"] for l in now if 400 < l["x"] < 1500)[:300])
            _act("hub_pick.press_confirm", _tap_line, ok, wait=1.2)
            got, now = _reward_shows()
        elif _paid_screen(now):
            _act("hub_pick.back", _key_back, 1)
            return None, "pressing Claim opened a paid screen, backed out"
    if not got:
        return None, f"no reward screen came after claiming '{best[1]}'"
    _act("hub_pick.close_reward", _close_reward)
    return best[1], ""


def _hub_card(tried):
    """On the Renegade Hub page: the first card with a red mark that was not tried yet: (key, tap point), else None."""
    for tab in HUB_TABS:
        img = screenshot()
        lines = _read_all(img) if img is not None else []
        t = next((l for l in lines if l["x"] > 300 and l["y"] < 260 and _find([l], tab)), None)
        if not t:
            log(f"Renegade Hub: tab {tab} was not read")
            continue
        _act("hub_card.press_found", _tap_line, t, wait=1)
        img = screenshot()
        lines = _read_all(img) if img is not None else []
        for bx, by in sorted(_marks(img) if img is not None else [], key=lambda b: (b[1], b[0])):
            key = (tab, bx // 40, by // 40)
            if bx < 700 or by < 225 or key in tried:         # left tabs, and the tabs on top
                continue
            name = next((l for l in lines if _find([l], "Renegade Hub") and l["x"] > 330 and bx - 780 < l["x"] < bx and -40 < l["y"] - by < 230), None)
            return key, (name["x"] + name["w"] // 2, name["y"] + name["h"] // 2) if name else (bx - 250, by + 70)
    return None


def _village_hub():
    """Renegade Hub: every card with a red mark -> Item (never Support) -> one item in Jman's order."""
    tried, got = set(), []
    for _ in range(8):
        if not _village_open():
            _skip("Renegade Hub", "the village page did not open")
            return
        if not _marked(235, 655):
            log("Renegade Hub: no red mark on its tab" + (" any more" if tried else " - nothing to claim"))
            break
        h = _find(_read()[1], "Renegade Hub", (0, 600, 330, 760))
        _act("village_hub.tap_renegade_hub", tap, (120, h["y"] + h["h"] // 2) if h else (120, 692), 1.2)
        card = _hub_card(tried)
        if not card:
            break
        key, spot = card
        tried.add(key)
        log(f"Renegade Hub: {key[0]}: card with a red mark, tapping {spot}")
        _act("village_hub.tap_found", tap, spot, 1.5)
        end, item = time.time() + 12, None          # the Great Ninja War map has to load
        while time.time() < end and not item:
            lines = _read()[1]
            if _find(lines, "Support"):
                item = next((l for l in lines if _norm(l["text"]).replace(" ", "") == "item" and 600 < l["x"] < 1250 and 700 < l["y"] < 960), None)
        if not item:
            _skip(f"Renegade Hub > {key[0]}", "no Item button was read on the map")
            continue
        _act("village_hub.press_found", _tap_line, item, wait=1.2)
        if not (_wait_text("only choose one", timeout=5) or _find(_read()[1], "Claim")):
            _skip(f"Renegade Hub > {key[0]}", "the item window did not open")
            continue
        name, why = _hub_pick()
        if name:
            got.append(name)
            tried.discard(key)                      # the next card can move into its place
        elif why == "already taken":
            log(f"Renegade Hub > {key[0]}: its item was already taken")
        else:
            _skip(f"Renegade Hub > {key[0]}", why)
        for _ in range(3):                          # close the item window; go_home() then leaves the map
            if not _hub_window(_read()[1]):
                break
            _act("village_hub.tap_hub_x", tap, HUB_X, 1)
    log(f"Renegade Hub: {len(got)} item(s) taken: {' | '.join(got)}" if got else "Renegade Hub: nothing taken")


def daily_village2():
    """Ninja Village: Daily Sign-In, free gifts, gold donations to Tech and Settlement. Only with a red badge on its icon."""
    if _act("village2.icon_ninja_village", _spot_icon, "Ninja Village", D_VILLAGE, (700, 360, 1100, 440), ("Ninja Village",), True, badge_at=(1024, 414)) is None:
        return
    if not (_wait_text("Village Notice", timeout=5) or _find(_read()[1], "Renegade Hub")):
        _skip("Ninja Village", "its page did not open")
        return

    def sign():
        if _village_tab("Details"):
            _village_badges()
            n = _act("village2.claim_sign_in", _claim_golds, (1350, 900, 1650, 1040), word="Sign In", rounds=1)
            log("Ninja Village: signed in" if n else "nothing to claim: Ninja Village sign-in (its button is not gold)")

    def gifts():
        if _village_tab("Gift"):
            n = _act("village2.claim_golds", _claim_golds, (1250, 880, 1590, 980), rounds=2)      # several gifts: one Claim button at the bottom (Jman)
            n += _act("village2.claim_golds_2", _claim_golds, (1600, 150, 1800, 1000), rounds=12)   # else one by one
            log(f"Ninja Village: {n} gift(s) claimed" if n else "nothing to claim: Ninja Village gifts")
    _guarded("Ninja Village > Daily Sign-In", sign, 40)
    _guarded("Ninja Village > Gift", gifts, 90, same=14)
    _guarded("Ninja Village > Tech", _village_tech, 120, same=12)
    _guarded("Ninja Village > Settlement", _village_settlement, 120, same=12)
    _guarded("Rogue Ninja Invasion", _village_invasion, 720, same=6)
    _guarded("Renegade Hub", _village_hub, 300, same=4)


def _adventure_card(name):
    """Village -> Adventure screen -> the card called `name`. True if it was tapped."""
    if not go_home():
        return False
    lines = _act("adventure_card.open_d_adventure", _open, D_ADVENTURE, "Lost Tower")
    for _ in range(3):
        card = _find(lines, name) if lines else None
        if card:
            _act("adventure_card.press_found", _tap_line, card, wait=1)
            return True
        img = screenshot()
        lines = _read_all(img) if img is not None else []
    _skip(f"Realm Adventure > {name}", "its card was not read on the Adventure screen")
    return False


def _lost_tower_reward():
    """Lost Tower: only the reward on its page (Today's Rewards). Never a fight."""
    what = "Lost Tower > reward"
    if not _adventure_card("Lost Tower"):
        return
    t = _wait_text("Today", (900, 450, 1250, 650), timeout=5)
    _PAGE["tried"] = []
    n = _act("lost_tower_reward.treasures", _claim_chests) + _act("lost_tower_reward.treasures_2", _claim_plain, only_cats=True)
    if n:
        log(f"Lost Tower: {n} reward(s) claimed")
        return
    t = _find(t, "Today", (900, 450, 1250, 650)) if t else None
    if not t:
        _skip(what, "'Today's Rewards' was not read on its page")
        return
    if _PAGE["tried"]:
        log("nothing to claim: Lost Tower (its lucky cat was tapped, no reward came)")
        return
    before = _read()[1]
    _act("lost_tower_reward.tap_today", tap, (t["x"] + t["w"] // 2, t["y"] + t["h"] // 2 - 130), 1)      # the cat sits this far above its label
    got, now = _reward_shows()
    if got:
        _act("lost_tower_reward.close_reward", _close_reward)
        log("Lost Tower: reward claimed")
    elif _paid_screen(now) and not _paid_screen(before):
        log("Paid screen opened by mistake - backing out")
        _act("lost_tower_reward.back", _key_back, 1)
        _skip(what, "pressing it opened a paid screen, backed out")
    else:
        n = _act("lost_tower_reward.claim_golds", _claim_golds, (300, 120, 1900, 1040))    # it can open a list with Claim buttons
        log(f"Lost Tower: {n} reward(s) claimed" if n else "nothing to claim: Lost Tower (tapping its reward gave nothing)")


def _renegade_treasure():
    """Renegade Challenge: one ninja treasure on Rankings, only when Rankings has a red badge (Jman). No fights."""
    if not _adventure_card("Renegade Challenge"):
        return
    box = (0, 930, 300, 1040)
    lines = _wait_text("Rankings", box, timeout=5)
    r = _find(lines, "Rankings", box) if lines else None
    if not r:
        _skip("Renegade Challenge > Rankings", "Rankings button not found")
        return
    for look in range(3):
        img = screenshot()
        if img is not None and any(x < 330 and 840 < y < 1060 for x, y in _red_badges(img)):
            break
        time.sleep(0.4)
    else:
        log("nothing to claim: Renegade Challenge treasure (no red badge on Rankings)")
        return
    _act("renegade_treasure.tap_rankings", tap, (r["x"] + r["w"] // 2, r["y"] - 20), 1)
    _claimed("Renegade Challenge > Rankings", _act("renegade_treasure.treasures", _claim_chests, ninja_only=True) or _claim_rankings(), "ninja treasure")


def _wind_minute():
    """Call of the Wind: fight for WIND_SECONDS, pressing Skip whenever it shows. Leaving the fight is up to go_home()."""
    what = "Call of the Wind"
    if WIND_SECONDS < 1:
        log(f"{what} is turned off in the settings")
        return
    if not _adventure_card(what):
        return
    start, fights, in_fight, pressed = None, 0, False, 0
    end = time.time() + 45                          # a fight must be running by then
    while time.time() < end:
        img, lines = _read()
        if img is None:
            continue
        if start and time.time() - start >= WIND_SECONDS:
            break
        if _battle_ui_visible(img):
            if start is None:
                start = time.time()
                end = start + WIND_SECONDS + 5
                log("Call of the Wind: fight started")
            if not in_fight:
                in_fight, fights = True, fights + 1
            q = _skip_point(img)
            if q:
                _act("wind_minute.tap_found", tap, q, 0.5, same=60)
            continue
        in_fight = False
        if _find(lines, "Continue to exit") or _beast_popup_visible(img):     # both windows look the same
            c = _find(lines, "Cancel")
            if _find(lines, "Beast"):
                _act("wind_minute.tap_beast_cancel", tap, BEAST_CANCEL, 1)
                _skip(what, "Tailed Beast reminder - cancelled")
                return
            log("Call of the Wind: asked whether to leave - Cancel, the minute is not over")
            _act("wind_minute.tap_cancel", tap, (c["x"] + c["w"] // 2, c["y"] + c["h"] // 2) if c else BEAST_CANCEL, 0.5)
        elif _pause_menu_text(lines):
            c = _find(lines, "Continue", (1000, 550, 1400, 700))
            log("Call of the Wind: the fight is paused - Continue")
            _act("wind_minute.tap_continue", tap, (c["x"] + c["w"] // 2, c["y"] - 95) if c else (1245, 513), 0.5)
        elif _find(lines, "Floors Cleared"):
            if pressed >= 4:
                _skip(what, "its Challenge button does not start a fight")
                return
            pressed += 1
            _act("wind_minute.tap_1780_1000", tap, (1780, 1000), 0.5)                  # round Challenge button
        elif _find(lines, "Lineup", (700, 960, 1600, 1080)):
            c = _find(lines, "Challenge", (1500, 950, 1920, 1080))
            if c:
                _act("wind_minute.press_challenge", _tap_line, c, wait=0.5)
        elif _find(lines, "Tap anywhere") or _find(lines, "Victory") or _find(lines, "Failed") or _congrats_visible(img):
            _act("wind_minute.tap_d_blank", tap, D_BLANK, 0.5)
    if start is None:
        _skip(what, "no fight started")
    else:
        log(f"Call of the Wind: fought {time.time() - start:.0f} s, {fights} fight(s) - leaving")


def daily_adventure2():
    """Realm Adventure: Lost Tower reward, Renegade treasure (only with a red badge), Call of the Wind for a minute."""
    _guarded("Lost Tower > reward", _lost_tower_reward, 60)
    _guarded("Renegade Challenge > Rankings", _renegade_treasure, 60)
    _guarded("Call of the Wind", _wind_minute, WIND_SECONDS + 75, same=6)
    go_home()                                       # pause -> Exit -> "Continue to exit?" Confirm


def _ranked_left(lines):
    a = _find(lines, "Daily Attempts")
    m = re.search(r"(\d+)\s*$", a["text"]) if a else None
    return int(m.group(1)) if m else None


def _ranked_all():
    """Match -> Skip -> tap the result away, until no attempts are left. Nothing waits longer than it has to."""
    n, last, same, t0, why = 0, None, 0, time.time(), ""
    while n < RANKED_FIGHTS:
        left, end = None, time.time() + 10
        while left is None and time.time() < end:
            img, lines = _read()
            left = _ranked_left(lines)
            if left is None and (_find(lines, "Tap anywhere blank") or (img is not None and _congrats_visible(img))):
                _act("ranked_all.tap_d_blank", tap, D_BLANK, 0.5)
        if left is None:
            why = "the attempts left are not readable"
            break
        if left == 0:
            break
        same = same + 1 if left == last else 0
        if same >= 2:
            why = f"fights do not lower the attempts ({left} left)"
            break
        last = left
        _act("ranked_all.tap_ranked_match", tap, RANKED_MATCH, 0.2, same=5)
        skipped = _act("ranked_all.skip", _skip_asap, RANKED_SKIP, 20)
        if not skipped and _paid_screen(_read()[1]):
            log("Paid screen opened by mistake - backing out")
            _act("ranked_all.back", _key_back, 1)
            why = "Match opened a paid screen, backed out"
            break
        if not _wait_text("Tap anywhere blank", timeout=40):
            why = "no result screen after a fight"
            break
        _act("ranked_all.tap_d_blank_2", tap, D_BLANK, 0.8)
        n += 1
    log(f"Ranked: {n} fight(s)" + (f", {(time.time() - t0) / n:.1f} s each" if n else " - no attempts left" if not why else ""))
    if why:
        _skip("Ranked fights", why)


def _ranked_rewards():
    lines = _wait_text("Daily Attempts", timeout=5)
    if not lines:
        _skip("Ranked rewards", "not on the Ranked screen")
        return
    r = _find(lines, "Rewards", (1000, 880, 1400, 1060))
    _act("ranked_rewards.tap_rewards", tap, (r["x"] + r["w"] // 2, r["y"] - 10) if r else (1170, 970), 1.5)
    _PAGE["tried"] = []
    n = _act("ranked_rewards.claim_golds", _claim_golds, (300, 120, 1900, 1040)) + _act("ranked_rewards.treasures", _claim_chests) + _act("ranked_rewards.treasures_2", _claim_plain, only_cats=True)
    _claim_badged_tabs()
    log(f"Ranked: {n} reward(s) claimed on the first page" if n else "nothing to claim: Ranked rewards, first page")


def daily_ranked2():
    """Ranked Battle: every daily attempt as fast as the game allows, then the rewards."""
    if not go_home():
        return
    if not _act("ranked2.open_d_ranked", _open, D_RANKED, "Daily Attempts"):
        _skip("Ranked", "its page did not open")
        return
    _guarded("Ranked fights", _ranked_all, 600, same=5)
    _guarded("Ranked rewards", _ranked_rewards, 90, same=9)


def daily(configs):
    log("=== Dailies start ===")
    _SKIPPED.clear()
    _MARKET_RUN["bought"] = 0
    steps = {"signin": daily_signin, "friends": daily_friends, "village": daily_village,"ninjawar": daily_ninjawar, "dispatch": daily_dispatch,
             "recruit": daily_recruit, "exam": daily_exam, "renegade": daily_renegade, "story": daily_story,
             "tower": lambda: daily_tower(configs), "market": daily_market, "carnival": daily_carnival, "ranked": daily_ranked, "gear": daily_gear, "modes": daily_modes, "badges": daily_badges, "trials": daily_trials, "wind": daily_wind, "assault": daily_assault, "event": daily_event, "tasks": daily_tasks,
             "recharge": daily_recharge, "benefits": daily_benefits, "cumrecharge": daily_cumrecharge,
             "trials2": daily_trials2, "value": daily_value, "autoplay": daily_autoplay, "quickauto": daily_quickauto,
             "stage": daily_stage, "tasks2": daily_tasks2,
             "village2": daily_village2, "adventure2": daily_adventure2, "ranked2": daily_ranked2}
    _SPEED.update(on=FAST, last=None, ready=None, home=0.0, tap=None, gaps=[], badges=[])
    try:
        _daily_steps(steps)
    finally:
        _SPEED["on"] = False


def _daily_steps(steps):
    began, took = time.time(), []
    if not go_home():
        log("Dailies NOT done: the village was not reached, no part was run")
        _fail("no_home", "The bot could not get to the village (home screen).")
    global _DAILY_STEP
    for name in DAILY_STEPS:
        _DAILY_STEP = name
        t0, taps, missed, state = time.time(), len(_SPEED["gaps"]), len(_SKIPPED), "done"
        H.home()
        H.step(name, "started")
        log(f"Daily: {name}")
        try:
            H.begin(name)
            steps[name]()
            H.finish(name)
        except SkipStep:
            state = "passed"
            log(f"Daily: {name} skipped by you")
        except Exception as e:
            state = "failed"
            _stuck(name, f"Daily '{name}' failed: {e}")
        H.in_step = None
        if not go_home():
            time.sleep(5)                           # a fight / loading screen may still be finishing
            if not go_home():
                log(f"Still not home after '{name}' - the next step may fail")
        took.append((name, time.time() - t0, len(_SPEED["gaps"]) - taps))
        H.step(name, state, missed=[x.split(": ", 1)[-1] for x in _SKIPPED[missed:]], seconds=round(took[-1][1]))
        log(f"Daily: {name} took {took[-1][1]:.0f} s ({took[-1][2]} taps)")
    H.home()
    log("=== Dailies done ===")
    log(f"Time: {time.time() - began:.0f} s in all: " + ", ".join(f"{n} {t:.0f} s" for n, t, _ in took))
    gaps = _SPEED["gaps"]
    if gaps:
        log(f"Time from one tap to the next: {sorted(g[0] for g in gaps)[len(gaps) // 2]:.1f} s in the middle; longest: "
            + ", ".join(f"{g:.0f} s before {at} in {n}" for g, n, at in sorted(gaps, key=lambda g: -g[0])[:6]))
    _summary()


# --------------------------------------------------------------------- MAIN
def connect():
    """Find MuMu, read the tap routines, connect. Returns (routines, their order)."""
    global ADB
    ADB = find_adb()
    configs = load_configs()
    if TOWER_TRIAL not in TRIAL_CARDS:
        _fail("bad_setting", f"TOWER_TRIAL '{TOWER_TRIAL}' is not valid. Use one of: {list(TRIAL_CARDS)}")
    order = list(configs.keys())          # same order as the list inside the Auto Clicker app
    if ":" in DEVICE:                         # network-style address -> needs 'adb connect'
        r = _adb_run([ADB, "connect", DEVICE], text=True)
        log((r.stdout + r.stderr).strip() or "adb connect sent")
        if "connected" not in r.stdout.lower():
            _fail("not_connected", "Could not connect to MuMu. Make sure MuMu is open, then check the port "
                     "(try 127.0.0.1:7555, or look in MuMu's multi-instance manager) and set DEVICE.")
    else:
        log(f"Using device {DEVICE}")
    size_txt = adb("shell", "wm", "size").stdout.strip()
    global _SCALE
    if RESOLUTION:
        _SCALE = max(RESOLUTION) / 1920
    else:
        sizes = [tuple(map(int, m)) for m in re.findall(r"(\d{3,5})x(\d{3,5})", size_txt)]
        if sizes:
            _SCALE = max(sizes[-1]) / 1920              # an "Override size" line, if there is one, comes last and wins
    log(f"Screen size: {size_txt.replace(chr(10), ' | ')}  -> taps scaled x{_SCALE:.3f}"
        + ("" if abs(_SCALE - 1) < 0.01 else "  (coordinates in this file are 1920x1080 and are scaled)"))
    return configs, order


def mode_all(configs, order, argv):
    daily(configs)
    if ALL_STORY_HOURS > 0 and STORY_CONFIG in configs:
        log(f"Story for {ALL_STORY_HOURS} hour(s)")
        end, last_check = time.time() + ALL_STORY_HOURS * 3600, time.time()
        while time.time() < end:
            _act("all.routine_story_config", run_cycle, configs[STORY_CONFIG])
            if time.time() - last_check > STORY_OFFER_CHECK:
                last_check = time.time()
                _act("all.close_offer", close_offer_popup)
    global _DAILY_STEP
    _DAILY_STEP = "to_tower"
    go_home()
    home_to_tower_battle()
    log("Dailies and story done - Cultivation Tower from here on")
    mode_tower(configs, order, argv)


def mode_daily(configs, order, argv):
    only = argv[2:]                       # e.g. python bot.py daily friends tasks  -> just those steps
    if only:
        global DAILY_STEPS
        bad = [s for s in only if s not in DAILY_STEPS + OLD_DAILY_STEPS + ["carnival"]]
        if bad:
            _fail("unknown_step", f"Unknown daily step(s): {', '.join(bad)}. Valid names: {', '.join(DAILY_STEPS + OLD_DAILY_STEPS + ['carnival'])}")
        DAILY_STEPS = list(only)
    daily(configs)
    return


def mode_ocr(configs, order, argv):
    img = screenshot() if Image else None
    if img is None:
        _fail("no_picture", "Could not take a screenshot (is pillow installed?)")
    t0 = time.time()
    lines = ocr_lines(img)
    log(f"OCR read {len(lines)} lines in {time.time() - t0:.1f} s:")
    for l in sorted(lines, key=lambda l: (l["y"], l["x"])):
        H.line(f"   x{l['x']:5d} y{l['y']:5d}  {l['text']}")
    return


def mode_bonus(configs, order, argv):
    img = screenshot() if Image else None
    if img is None:
        _fail("no_picture", "Could not take a screenshot (is pillow installed?)")
    opts, used = bonus_read(img)
    log(f"Refreshes used: {used}")
    for i, o in enumerate(opts):
        log(f"  card {i + 1}: {o}")
    action, idx, why = bonus_decide(opts, used)
    log(f"I WOULD: {action}" + (f" card {idx + 1}" if idx is not None else "") + f"  ({why})   [nothing was pressed]")
    return


def mode_tworld(configs, order, argv):
    if Image is None:
        _fail("no_pillow", "Tsukuyomi World mode needs pillow to see which screen it is on:  pip install pillow")
    log("TSUKUYOMI WORLD: start on its main screen. Challenge -> beast check -> Challenge -> fight (Skip, else 5 hero taps) -> "
        "Victory: tap to exit / Stage Failed: Challenge Again -> Select Bonus (Rage first, else refresh, else most ATK; "
        "special rewards: Sage Mode > Izanagi). Ctrl+C to stop.")
    from PIL import ImageChops, ImageStat
    prev, last_state, hint, tapper = None, None, None, None
    beast_tries, last_skip, unknown_since, rounds, bonus_used, blank_reads = 0, 0, None, 0, 0, 0
    last_beat = time.time()
    while True:
        img = screenshot()
        if img is None:
            time.sleep(1)
            continue
        cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
        thumb = cands[0].convert("L").resize((96, 54))
        moving = prev is not None and ImageStat.Stat(ImageChops.difference(thumb, prev)).mean[0] >= WEEKLY_MOTION
        prev = thumb
        fighting = moving and any(_battle_ui_visible(c) for c in cands)
        if not fighting and tapper is not None:
            tapper.stop()
            tapper = None
        state = "wait"
        if any(_beast_popup_visible(c) for c in cands):
            state = "reminder"
            if hint == "prebattle":
                log("Friendly Reminder (no Tailed Beast) -> Cancel, battle NOT started")
                _act("tworld.tap_beast_cancel", tap, BEAST_CANCEL, 2)
            else:
                log("A Friendly Reminder is open and I don't know where it came from - touching nothing")
                time.sleep(1)
        elif any(_tw_select_visible(c) for c in cands):
            state = "bonus"
            src = next(c for c in cands if _tw_select_visible(c))
            try:
                opts, used = bonus_read(src)
            except Exception as e:                       # OCR trouble: log it and try again instead of crashing
                log(f"OCR failed: {e}")
                opts, used = ["", "", ""], None
            if not any(o.strip() for o in opts):
                blank_reads += 1
                log("Select Bonus: could not read the cards (OCR returned nothing)")
                if blank_reads == 3:
                    try:
                        img.save(os.path.join(PICTURES, "bot_unknown.png"))
                    except Exception:
                        pass
                time.sleep(2)
            else:
                blank_reads = 0
                used = max(used or 0, bonus_used)   # own count: a misread "3/4" looped 814 times on 29 Dec
                action, idx, why = bonus_decide(opts, used)
                if action == "select":
                    log(f"Select Bonus: card {idx + 1} - {why}  [{opts[idx][:60]}]")
                    _act("tworld.tap_found", tap, (TW_SELECT_X[idx], TW_SELECT_Y), 2.5)
                    bonus_used = 0
                else:
                    bonus_used = used + 1
                    log(f"Select Bonus: refresh {bonus_used}/{TW_MAX_REFRESH} - {why}")
                    _act("tworld.tap_tw_refresh", tap, TW_REFRESH, 2.5)
        elif fighting:
            state = "fight"
            if any(_skip_visible(c) for c in cands):
                if tapper is not None:
                    tapper.stop()
                    tapper = None
                if time.time() - last_skip > 3:
                    log("Skip is available -> pressing Skip")
                    _act("tworld.tap_lt_skip", tap, LT_SKIP, 1.5)
                    last_skip = time.time()
            elif tapper is None:
                log("No Skip button -> tapping the 5 heroes")
                tapper = _act("tworld.heroes", HeroTapper, BLOOD_HEROES, BLOOD_HERO_SPEED)
                tapper.start()
            time.sleep(0.1)
        elif any(_victory_visible(c) for c in cands):
            state = "victory"
            if last_state != "victory":
                log("Victory -> tap anywhere blank to exit")
            _act("tworld.tap_tw_blank", tap, TW_BLANK, 2)
        elif any(_challenge_again_visible(c) for c in cands):
            state = "lose"
            if last_state != "lose":
                log("Stage Failed -> Challenge Again")
            _act("tworld.tap_blood_again", tap, BLOOD_AGAIN, 2)
        elif any(_prebattle_visible(c) for c in cands):
            state = "prebattle"
            if any(_beast_missing(c) for c in cands):
                if beast_tries < 3:
                    beast_tries += 1
                    if select_bubble_beast():
                        beast_tries = 0
                else:
                    log("Tailed Beast could not be selected - holding, NOT pressing Challenge")
                    time.sleep(5)
            else:
                beast_tries = 0
                if last_state != "prebattle":
                    log("Beast selected -> Challenge")
                _act("tworld.press_lt_prebattle_challenge", _press, LT_PREBATTLE_CHALLENGE[0] + random.randint(-8, 8), LT_PREBATTLE_CHALLENGE[1] + random.randint(-8, 8), random.randint(50, 90))
                hint = "prebattle"
                time.sleep(3)
        elif any(_tw_main_visible(c) for c in cands):
            state = "main"
            if last_state != "main":
                rounds += 1
                log(f"Tsukuyomi World screen (round {rounds}) -> Challenge")
            _act("tworld.press_tw_challenge", _press, TW_CHALLENGE[0] + random.randint(-8, 8), TW_CHALLENGE[1] + random.randint(-8, 8), random.randint(50, 90))
            hint = "main"
            time.sleep(3)
        else:
            time.sleep(1)
        if state == "wait":
            unknown_since = unknown_since or time.time()
            if time.time() - unknown_since > 30:
                log("Unknown screen for 30 s (touching nothing) - saved bot_unknown.png")
                try:
                    img.save(os.path.join(PICTURES, "bot_unknown.png"))
                except Exception:
                    pass
                unknown_since = None
        else:
            unknown_since = None
        last_state = state
        if time.time() - last_beat > 1800:
            log(f"Tsukuyomi World still running ({rounds} rounds)")
            last_beat = time.time()
    return


def mode_lost(configs, order, argv):
    if Image is None:
        _fail("no_pillow", "Lost Tower mode needs pillow to see which screen it is on:  pip install pillow")
    log("LOST TOWER: start on the Lost Tower screen. Challenge -> (first-time reminder: tick 'don't show again' + Confirm) -> "
        "Pre-Battle: beast check, then Challenge -> fight: Skip if there is one, otherwise the 5 hero taps. Ctrl+C to stop.")
    from PIL import ImageChops, ImageStat
    prev, last_state, hint, tapper = None, None, None, None
    box_ticked, beast_tries, last_skip, unknown_since, rounds = False, 0, 0, None, 0
    last_beat = time.time()
    while True:
        img = screenshot()
        if img is None:
            time.sleep(1)
            continue
        cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
        thumb = cands[0].convert("L").resize((96, 54))
        moving = prev is not None and ImageStat.Stat(ImageChops.difference(thumb, prev)).mean[0] >= WEEKLY_MOTION
        prev = thumb
        fighting = moving and any(_battle_ui_visible(c) for c in cands)
        if not fighting and tapper is not None:
            tapper.stop()                                   # hero taps stop the moment the fight does
            tapper = None
        state = "wait"
        if any(_beast_popup_visible(c) for c in cands):     # a "Friendly Reminder" dialog
            state = "reminder"
            if hint == "tower":                             # first-time Lost Tower reminder
                if not box_ticked:
                    log("Lost Tower reminder -> ticking 'Don't show this again today', then Confirm")
                    _act("lost.tap_lt_reminder_checkbox", tap, LT_REMINDER_CHECKBOX, 0.8)
                    box_ticked = True
                _act("lost.tap_lt_reminder_confirm", tap, LT_REMINDER_CONFIRM, 2)
            elif hint == "prebattle":                       # beast reminder: never start without a beast
                log("Friendly Reminder (no Tailed Beast) -> Cancel, battle NOT started")
                _act("lost.tap_beast_cancel", tap, BEAST_CANCEL, 2)
            else:
                log("A Friendly Reminder is open and I don't know where it came from - touching nothing")
                time.sleep(1)
        elif any(_congrats_visible(c) for c in cands):      # reward screen after pressing Claim
            state = "congrats"
            if last_state != "congrats":
                log("Reward claimed (Congratulations screen) -> tapping past it")
            _act("lost.tap_lt_claim_dismiss", tap, LT_CLAIM_DISMISS, 2)
        elif fighting:
            state = "fight"
            box_ticked = False
            if any(_skip_visible(c) for c in cands):
                if tapper is not None:
                    tapper.stop()
                    tapper = None
                if time.time() - last_skip > 3:
                    log("Skip is available -> pressing Skip")
                    _act("lost.tap_lt_skip", tap, LT_SKIP, 1.5)
                    last_skip = time.time()
                hint = "skip"
            elif tapper is None:
                log("No Skip button -> tapping the 5 heroes")
                tapper = _act("lost.heroes", HeroTapper, BLOOD_HEROES, BLOOD_HERO_SPEED)
                tapper.start()
            time.sleep(0.1)
        elif any(_prebattle_visible(c) for c in cands):
            state = "prebattle"
            box_ticked = False
            if any(_beast_missing(c) for c in cands):
                if beast_tries < 3:
                    beast_tries += 1
                    if select_bubble_beast():
                        beast_tries = 0
                else:
                    log("Tailed Beast could not be selected - holding, NOT pressing Challenge")
                    time.sleep(5)
            else:
                beast_tries = 0
                if last_state != "prebattle":
                    log("Beast selected -> Challenge")
                _act("lost.press_lt_prebattle_challenge", _press, LT_PREBATTLE_CHALLENGE[0] + random.randint(-8, 8), LT_PREBATTLE_CHALLENGE[1] + random.randint(-8, 8), random.randint(50, 90))
                hint = "prebattle"
                time.sleep(3)
        elif any(_losttower_visible(c) for c in cands):
            state = "lost"
            if last_state != "lost":
                rounds += 1
                log(f"Lost Tower screen (round {rounds}) -> Challenge")
            _act("lost.press_lt_challenge", _press, LT_CHALLENGE[0] + random.randint(-8, 8), LT_CHALLENGE[1] + random.randint(-8, 8), random.randint(50, 90))
            hint = "tower"
            time.sleep(3)
        elif any(_victory_visible(c) for c in cands):
            state = "victory"
            if last_state != "victory":
                log("Victory -> arrow")
            _act("lost.tap_blood_next", tap, BLOOD_NEXT, 2)
        elif any(_challenge_again_visible(c) for c in cands):
            state = "lose"
            if last_state != "lose":
                log("Stage Failed -> Challenge Again")
            _act("lost.tap_blood_again", tap, BLOOD_AGAIN, 2)
        else:
            time.sleep(1)                                   # a screen it does not know: touch nothing
        if state == "wait":
            unknown_since = unknown_since or time.time()
            if time.time() - unknown_since > 30:
                log("Unknown screen for 30 s (touching nothing) - saved bot_unknown.png")
                try:
                    img.save(os.path.join(PICTURES, "bot_unknown.png"))
                except Exception:
                    pass
                unknown_since = None
        else:
            unknown_since = None
        last_state = state
        if time.time() - last_beat > 1800:
            log(f"Lost Tower still running ({rounds} rounds)")
            last_beat = time.time()
    return


def mode_blood(configs, order, argv):
    if Image is None:
        _fail("no_pillow", "Blood Clash mode needs pillow to see which screen it is on:  pip install pillow")
    log("BLOOD CLASH: start on the Blood Clash screen. Challenge -> Confirm -> fight (5 hero taps, stopped the moment the fight ends) -> "
        "Victory: arrow / Stage Failed: Challenge Again. Nothing is tapped on screens it does not recognise. Ctrl+C to stop.")
    prev, last_state, unknown_since, tapper = None, None, None, None
    fights = wins = fails = 0
    last_beat = time.time()
    while True:
        img = screenshot()
        if img is None:
            time.sleep(1)
            continue
        cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
        state, prev = _blood_state(cands, prev)
        if state != "fight" and tapper is not None:
            tapper.stop()                              # fight is over (or not sure): hero taps stop right now
            tapper = None
        if last_state == "fight" and state != "fight":
            log("Fight over")
        if state == "dialog":
            log("A dialog (Application List / Player Info) is open -> closing it with its X")
            _act("blood.tap_application_x", tap, APPLICATION_X, 2)
        elif state == "disband":
            log("'Disband the team?' pop-up (a stray tap) -> Cancel, the team is NOT disbanded")
            _act("blood.tap_beast_cancel", tap, BEAST_CANCEL, 2)
        elif state == "beastdlg":
            log("Spiritual beast reminder -> Cancel, go back, and Challenge again")
            _act("blood.tap_beast_cancel_2", tap, BEAST_CANCEL, 1.5)
            _act("blood.tap_back", tap, BACK, 2.5)                              # back to the Blood Clash screen; the normal loop presses Challenge next
        elif state == "fight":
            if tapper is None:
                if last_state != "fight":
                    fights += 1
                    log(f"Fight #{fights} - tapping heroes")
                tapper = _act("blood.heroes", HeroTapper, BLOOD_HEROES, BLOOD_HERO_SPEED)
                tapper.start()
            time.sleep(0.1)                            # keep watching the screen while the taps run
        elif state == "victory":
            if last_state != "victory":
                wins += 1
                log(f"Victory (#{wins}) -> arrow")
            _act("blood.tap_blood_next", tap, BLOOD_NEXT, 2)
        elif state == "lose":
            if last_state != "lose":
                fails += 1
                log(f"Stage Failed (#{fails}) -> Challenge Again")
            _act("blood.tap_blood_again", tap, BLOOD_AGAIN, 2)
        elif state == "button":
            _act("blood.press_blood_button", _press, BLOOD_BUTTON[0] + random.randint(-8, 8), BLOOD_BUTTON[1] + random.randint(-8, 8), random.randint(50, 90))
            time.sleep(WEEKLY_DELAY * random.uniform(0.8, 1.2))
        else:
            time.sleep(1)                       # unknown screen: touch nothing
        if state == "wait":
            unknown_since = unknown_since or time.time()
            if time.time() - unknown_since > 30:
                log("Unknown screen for 30 s (touching nothing) - saved bot_unknown.png")
                try:
                    img.save(os.path.join(PICTURES, "bot_unknown.png"))
                except Exception:
                    pass
                unknown_since = None
        else:
            unknown_since = None
        last_state = state
        if time.time() - last_beat > 1800:
            log(f"Blood Clash still running ({fights} fights, {wins} wins, {fails} fails)")
            last_beat = time.time()
    return


def mode_weekly(configs, order, argv):
    if WEEKLY_HERO_CONFIG not in configs:
        _fail("routine_missing", f"No config called '{WEEKLY_HERO_CONFIG}'. Available: {list(configs)}")
    if Image is None:
        _fail("no_pillow", "Weekly mode needs pillow to see which screen it is on:  pip install pillow")
    log("WEEKLY ASSAULT: start on the Weekly Assault screen. Challenge -> Confirm -> fight (hero taps) -> "
        "Victory: next arrow / Stage Failed: click out -> Challenge ... It only taps on screens it recognises. "
        "Pop-up closed only when seen. Ctrl+C to stop.")
    last_beat = time.time()
    prev, last_state = None, None
    fights = rounds = taps = 0
    unknown_since = None
    while True:
        img = screenshot()
        if img is None:
            time.sleep(1)
            continue
        cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
        state, prev = _weekly_state(cands, prev)
        if last_state == "fight" and state != "fight":
            log("Fight over")
        if state == "popup":
            log("Special offer pop-up found - closing it")
            _act("weekly.tap_offer_x", tap, OFFER_X, 2)
        elif state == "dialog":
            log("A dialog (Application List / Player Info) is open -> closing it with its X")
            _act("weekly.tap_application_x", tap, APPLICATION_X, 2)
        elif state == "disband":
            log("'Disband the team?' pop-up (a stray tap) -> Cancel, the team is NOT disbanded")
            _act("weekly.tap_beast_cancel", tap, BEAST_CANCEL, 2)
        elif state == "fight":
            if last_state != "fight":
                fights += 1
                log(f"Fight #{fights} - tapping heroes")
            for _ in range(WEEKLY_HERO_CYCLES):             # same hero taps as the tower, several rounds per screen check
                _act("weekly.routine_weekly_hero_config", run_cycle, configs[WEEKLY_HERO_CONFIG], WEEKLY_HERO_SPEED)
        elif state == "victory":
            if last_state != "victory":
                rounds += 1
                log(f"Victory (#{rounds}) -> next")
            _act("weekly.tap_weekly_next", tap, WEEKLY_NEXT, 2)
        elif state == "lose":
            if last_state != "lose":
                log("Stage Failed -> clicking out")
            _act("weekly.tap_weekly_click_out", tap, WEEKLY_CLICK_OUT, 2)
        elif state == "tap":
            _act("weekly.press_weekly_tap", _press, WEEKLY_TAP[0] + random.randint(-8, 8), WEEKLY_TAP[1] + random.randint(-8, 8), random.randint(50, 90))
            taps += 1
            time.sleep(WEEKLY_DELAY * random.uniform(0.8, 1.2))
        else:                                               # wait: not a screen we know - touch nothing
            time.sleep(1)
        # stuck on an unknown screen for too long: click out once and keep a picture so it can be added
        if state == "wait" and last_state != "fight":
            unknown_since = unknown_since or time.time()
            if time.time() - unknown_since > 20:
                log("Unknown screen for 20 s - saved bot_unknown.png and clicking out")
                try:
                    img.save(os.path.join(PICTURES, "bot_unknown.png"))
                except Exception:
                    pass
                _act("weekly.tap_weekly_click_out_2", tap, WEEKLY_CLICK_OUT, 2)
                unknown_since = None
        else:
            unknown_since = None
        last_state = state
        if time.time() - last_beat > 1800:
            log(f"Weekly mode still running ({fights} fights, {rounds} victories, {taps} button taps)")
            last_beat = time.time()
    return


def mode_story(configs, order, argv):
    if STORY_CONFIG not in configs:
        _fail("routine_missing", f"No config called '{STORY_CONFIG}'. Available: {list(configs)}")
    if Image is None:
        log("WARNING: pillow is not installed, so the special-offer pop-up will NOT be closed (pip install pillow)")
    log("STORY MODE: clicking '" + STORY_CONFIG + "' (home -> Ninja's Path -> Challenge -> battle -> home ...). "
        "The special-offer pop-up is closed only when it is seen. Ctrl+C to stop.")
    last_check = last_beat = time.time()
    while True:
        _act("story.routine_story_config", run_cycle, configs[STORY_CONFIG])
        now_t = time.time()
        if now_t - last_check > STORY_OFFER_CHECK:
            last_check = now_t
            _act("story.close_offer", close_offer_popup)
        if now_t - last_beat > 1800:
            log("Story mode still running")
            last_beat = now_t
    return


def mode_click(configs, order, argv):
    name = argv[2]
    if name not in configs:
        _fail("routine_missing", f"No config called '{name}'. Available: {list(configs)}")
    secs = int(argv[3]) if len(argv) > 3 else None
    log(f"Clicking '{name}'" + (f" for {secs} s" if secs else " until Ctrl+C"))
    end = time.time() + secs if secs else None
    cycles = 0
    while end is None or time.time() < end:
        _act("click.routine_own", run_cycle, configs[name])
        cycles += 1
        if cycles in (1, 10) or cycles % 100 == 0:
            log(f"{cycles} cycles done")
    return


def mode_beast(configs, order, argv):
    log("BEAST TEST: be on the Pre-Battle screen (the one with the Challenge button). Selecting Bubble Technique...")
    select_bubble_beast()
    return


def mode_popup_test(configs, order, argv):
    log("POP-UP TEST: make the special-offer pop-up appear now. Waiting up to 90 s for it...")
    end = time.time() + 90
    while time.time() < end:
        seen = offer_visible()
        if seen is None:
            _fail("no_picture", "Could not take a screenshot (is pillow installed?)")
        if seen:
            log("Pop-up SEEN -> pressing its X")
            _act("popup_test.tap_offer_x", tap, OFFER_X, 2.5)
            still = offer_visible()
            log("RESULT: pop-up closed OK" if still is False else "RESULT: pop-up is STILL showing - the X tap missed")
            return
        time.sleep(1.5)
    log("RESULT: never saw the pop-up in 90 s (if it was showing, send me a screenshot)")
    return


def mode_popup(configs, order, argv):
    img = screenshot() if Image else None
    if img is None:
        _fail("no_picture", "Could not take a screenshot (is pillow installed?)")
    cands = [img] if img.width >= img.height else [img.rotate(90, expand=True), img.rotate(-90, expand=True)]
    log("Special offer pop-up visible: " + str(any(_offer_x_visible(c) for c in cands)) + "  (nothing was clicked)")
    return


def mode_diag(configs, order, argv):
    log("Devices: " + subprocess.run([ADB, "devices", "-l"], capture_output=True, text=True).stdout.replace("\n", " | "))
    log("Make sure 'python bot.py touches' is ON, then watch MuMu: a crosshair should appear at each spot for ~1.5 s")
    for label, (x, y) in [("top-left", (300, 300)), ("bottom-left", (300, 900)), ("centre", (960, 540)),
                          ("top-right", (1700, 300)), ("bottom-right", (1700, 900))]:
        log(f"Long press at {x},{y} ({label})")
        r = adb("shell", "input", "swipe", str(x), str(y), str(x), str(y), "1500")
        if (r.stdout + r.stderr).strip():
            log("adb said: " + (r.stdout + r.stderr).strip())
        time.sleep(2.5)
    log("Done - tell me which spots showed a crosshair (or send a screenshot of one).")
    return


def mode_touches(configs, order, argv):
    v = "1" if argv[1] == "touches" else "0"      # shows a dot where every tap lands inside MuMu
    adb("shell", "settings", "put", "system", "show_touches", v)
    adb("shell", "settings", "put", "system", "pointer_location", v)
    log("Touch dots " + ("ON" if v == "1" else "OFF"))
    return


def mode_check(configs, order, argv):
    for cmd in (["wm", "size"], ["settings", "get", "system", "user_rotation"],
                ["settings", "get", "system", "accelerometer_rotation"],
                ["dumpsys window displays | grep -i -E 'mRotation|cur=|init='"]):
        r = adb("shell", *cmd)
        log(" ".join(cmd) + " -> " + (r.stdout + r.stderr).strip().replace("\n", " | "))
    return


def mode_tap(configs, order, argv):
    x, y = int(argv[2]), int(argv[3])
    log(f"Single tap at {x},{y}")
    tap((x, y), 0)
    return


def mode_test(configs, order, argv):
    secs = int(argv[2]) if len(argv) > 2 else 20
    log("TEST MODE: start with the game inside a tower battle")
    world_boss_routine(configs, secs, order)
    return


def mode_tower(configs, order, argv):
    times = ", ".join(f"{h:02d}:{m:02d}" for h, m in H.boss_times())
    log(f"Started. World boss at {times} (PC local time). Ctrl+C to stop.")
    done = set()          # (date, hour, minute) slots already handled
    last_beat = 0
    last_offer_check = time.time()
    last_beast_check, beast_hold = 0, False
    while True:
        if H.tower_over():
            log("The time you set for the tower is over")
            return
        now = datetime.datetime.now()
        if time.time() - last_beat > 1800:
            log(f"Waiting... PC time is {now:%H:%M}")      # proof in the log that the script is alive
            last_beat = time.time()
        ran = False
        for h, m in H.boss_times():
            start = now.replace(hour=h, minute=m, second=0, microsecond=0)
            key = (start.date(), h, m)
            if start <= now < start + datetime.timedelta(minutes=BOSS_WINDOW_MIN) and key not in done:
                log(f"Boss slot {h:02d}:{m:02d} reached - starting routine")
                done.add(key)
                world_boss_routine(configs, BOSS_SECONDS, order)
                ran = True
                break
        if ran:
            continue
        if CHECK_OFFER_EVERY and time.time() - last_offer_check > CHECK_OFFER_EVERY:
            last_offer_check = time.time()
            _act("tower.close_offer", close_offer_popup)
        if Image is not None and (beast_hold or time.time() - last_beast_check > BEAST_CHECK_EVERY):
            last_beast_check = time.time()
            beast_hold = beast_guard()
            if beast_hold:
                time.sleep(2)             # no clicking while the beast is missing / the reminder is up
                continue
        if USE_AUTOCLICKER_APP:
            time.sleep(5)                 # the app keeps clicking the tower; just wait for the next slot
        else:
            _act("tower.routine_tower_config", run_cycle, configs[TOWER_CONFIG])


MODES = {"": mode_tower, "all": mode_all, "daily": mode_daily, "ocr": mode_ocr, "bonus": mode_bonus, "tworld": mode_tworld, "lost": mode_lost, "blood": mode_blood, "weekly": mode_weekly, "story": mode_story, "click": mode_click, "beast": mode_beast, "popup-test": mode_popup_test, "popup": mode_popup, "diag": mode_diag, "touches": mode_touches, "touches-off": mode_touches, "check": mode_check, "tap": mode_tap, "test": mode_test}


def main(argv=None):
    """argv like argv: [anything, mode, options...]"""
    argv = sys.argv if argv is None else argv
    mode = argv[1] if len(argv) > 1 else ""
    if mode not in MODES:
        _fail("unknown_mode", f"Unknown mode: {mode}")
    configs, order = connect()
    MODES[mode](configs, order, argv)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Stopped.")
