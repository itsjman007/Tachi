"""All choices of the player: what exists, what is allowed, the ready-made profiles, and the file they are kept in. No window code."""
import copy
import datetime as dt
import json
import os
import re
import secrets
from zoneinfo import ZoneInfo, available_timezones

from .engine import edits

STEPS = ["recharge", "benefits", "cumrecharge", "trials2", "value", "autoplay", "quickauto", "stage", "tasks2", "village2", "adventure2", "ranked2"]
HUB = {"advancement": "Advancement Stone", "shard": "SP Ninja Shard", "gems": "Gems (Nephrite)", "voucher": "Targeted voucher", "stamina": "Stamina"}
BONUS = {"rage": "Rage", "atk": "ATK", "crit": "Crit", "speed": "Speed", "def": "DEF", "hp": "HP"}
SPECIAL = {"sagemode": "Sage Mode", "izanagi": "Izanagi"}
TASKS = ["Friendship points", "Renegade Challenge", "Market", "Recruit", "Obtain ninja", "Ninja Training", "Quick Autoplay", "Cultivation Trip", "Ninja's Path",
         "Mid-Ninja Exam win", "Mid-Ninja Exam", "Dispatch", "Great Ninja War renegades", "Great Ninja War exploration", "Great Ninja War mine", "Enhance gear"]


class Num:
    def __init__(self, label, new, jman, low, high, help="", unit=""):
        self.label, self.new, self.jman, self.low, self.high, self.help, self.unit = label, new, jman, low, high, help, unit

    def ok(self, v):
        return isinstance(v, int) and not isinstance(v, bool) and self.low <= v <= self.high

    def says(self):
        return f"must be a whole number from {self.low} to {self.high}"


class Switch(Num):
    def __init__(self, label, new, jman, help=""):
        super().__init__(label, new, jman, 0, 1, help)

    def ok(self, v):
        return isinstance(v, bool)

    def says(self):
        return "must be on or off"


class Choice(Num):
    def __init__(self, label, new, jman, options, help=""):
        super().__init__(label, new, jman, 0, 0, help)
        self.options = options                      # {value: text}

    def ok(self, v):
        return v in self.options

    def says(self):
        return "is not one of the choices"


class Order(Num):
    """A list the player can sort. Items left out are "never"."""

    def __init__(self, label, new, jman, options, help="", least=0):
        super().__init__(label, new, jman, least, len(options), help)
        self.options = options

    def ok(self, v):
        return isinstance(v, list) and len(set(map(str, v))) == len(v) and all(x in self.options for x in v) and len(v) >= self.low

    def says(self):
        return "has an item that does not exist, or one twice" if not self.low else f"needs at least {self.low} item"


class Clock(Num):
    def __init__(self, label, new, jman, help="", empty=False):
        super().__init__(label, new, jman, 0, 0, help)
        self.empty = empty

    def ok(self, v):
        return isinstance(v, str) and (v == "" and self.empty or re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v) is not None)

    def says(self):
        return "must be a time like 17:00"


class Zone(Num):
    def __init__(self, label, new, jman, help="", empty=False):
        super().__init__(label, new, jman, 0, 0, help)
        self.empty = empty

    def ok(self, v):
        return isinstance(v, str) and (v == "" and self.empty or v in available_timezones())

    def says(self):
        return "is not a known time zone"


UTC5 = "Etc/GMT-5"                                   # the clock of the boss times: always UTC+5 (these names count the other way round)
NOGEMS = "Off: these gems are never spent."
FIELDS = {
    "Gems and gold": {
        "limit_on": Switch("Use a daily gem limit", True, False, "Counts everything the bot spends in a day, all parts together."),
        "gem_limit": Num("Daily gem limit", 200, 3000, 0, 1000000, "The bot stops spending gems when this is reached.", "gems"),
        "gem_floor": Num("Gems to always keep", 0, 0, 0, 100000000, "The bot never spends below this. 0 = no minimum.", "gems"),
        "gem_drop": Num("Stop the run if gems drop by more than", 1000, 0, 0, 1000000, "A safety stop, checked between the parts. 0 = off.", "gems"),
        "gold_floor": Num("Gold to always keep", 0, 0, 0, 1000000000, "For donations, in thousands of gold. 0 = no minimum.", "K gold"),
        "gems_market": Switch("Market items that cost gems", False, True, NOGEMS),
        "gems_trials": Switch("Path of Trials special offer", False, True, NOGEMS),
        "gems_sweep": Switch("Ninja Training: Sweep All", False, True, "It can use gems. " + NOGEMS),
        "gems_lovebird": Switch("Lovebird Paradise packs", False, True, "The game buys all remaining packs at once: up to 10 for 200 gems each. " + NOGEMS),
        "gems_quickauto": Switch("Quick Autoplay claims", False, True, "The free claim is always taken. " + NOGEMS),
    },
    "Dailies": {
        "market_buys": Num("Market: items to buy", 10, 10, 1, 50),
        "market_gems": Num("Market: most gems for one item", 20, 20, 1, 1000, "", "gems"),
        "market_rerolls": Num("Market: rerolls to use", 30, 30, 0, 30, "Uses your reroll scrolls, never gems."),
        "lovebird_price": Num("Lovebird: most gems for one pack", 200, 200, 1, 2000, "", "gems"),
        "quickauto_gems": Num("Quick Autoplay: most gems for one claim", 500, 500, 1, 5000, "", "gems"),
        "sweeps": Num("Path of Trials: Sweep All, times", 6, 6, 0, 20),
        "trial_pulls": Num("Path of Trials: 10x recruits on each tab", 2, 2, 0, 10),
        "trial_fights": Num("Path of Trials: Renegade fights", 3, 3, 1, 10),
        "recruits": Num("Recruiting part: recruits in all", 30, 30, 0, 200, "In tens, only with tickets."),
        "tickets_keep": Num("Recruit tickets to keep", 0, 0, 0, 10000, "", "tickets"),
        "recruit_advanced": Switch("Use Advanced Recruitment tickets", True, True),
        "recruit_elemental": Switch("Use Elemental Recruitment tickets", True, True),
        "ranked": Num("Ranked fights", 30, 30, 1, 100),
        "wind": Num("Call of the Wind", 60, 60, 0, 1800, "0 = leave it out.", "seconds"),
        "tasks_skip": Order("Tasks to leave to me", [], [], {t: t for t in TASKS}, "Tick the ones the bot should not do. Upgrading a ninja is always left to you."),
        "speed": Choice("Speed", "fast", "fast", {"fast": "Fast: go on as soon as the screen is ready", "normal": "Normal: always wait the full time"}, "Try Normal if your PC is slow."),
    },
    "Village": {
        "donations": Num("Gold donations a day, Tech and Settlement each", 10, 10, 0, 50, "Only gold. The donation that costs gems is never pressed."),
        "invasion": Num("Rogue Ninja Invasion wins", 12, 12, 1, 50),
        "hub": Order("Renegade Hub: what to take, best first", list(HUB), list(HUB), HUB, "Drag to sort. Untick what the bot must never take."),
    },
    "World boss and tower": {
        "zone": Zone("Where you live", "", "", "Times in the app are shown for this place.", empty=True),
        "boss_1": Switch("First boss", True, True),
        "boss_1_time": Clock("First boss starts at", "17:00", "17:00"),
        "boss_2": Switch("Second boss", True, True),
        "boss_2_time": Clock("Second boss starts at", "01:00", "01:00"),
        "boss_zone": Zone("These boss times are in", UTC5, UTC5, "The app works out the time where you live."),
        "boss_early": Num("Go there early", 1, 1, 0, 30, "", "min"),
        "boss_manual": Switch("Set the times myself", False, False, "Use this if the boss comes at another time on your server."),
        "boss_1_mine": Clock("First boss, my own time", "17:00", "17:00"),
        "boss_2_mine": Clock("Second boss, my own time", "01:00", "01:00"),
        "boss_minutes": Num("Stay at the boss", 15, 15, 1, 60, "", "min"),
        "tower_stop": Clock("Stop the tower at", "", "", "Not ticked: until you press Cancel.", empty=True),
        "story_hours": Num("Whole day: hours of story", 1, 1, 0, 24, "", "h"),
    },
    "Tsukuyomi World": {
        "bonus": Order("Bonuses to take as soon as they show", ["rage"], ["rage"], BONUS, "Best first. If none shows, the bot refreshes, and at the end it takes the most ATK.", least=1),
        "special": Order("Special scrolls, best first", list(SPECIAL), list(SPECIAL), SPECIAL, least=2),
    },
    "Start and finish": {
        "schedule": Switch("Start the dailies by itself every day", False, False, "The app has to be open. It can sit in the tray next to the clock."),
        "schedule_time": Clock("At", "09:00", "09:00"),
        "open_game": Switch("Open MuMu and the game first", False, False, "Also when you press Run. New: watch it the first time."),
        "after": Choice("After the run", "nothing", "nothing", {"nothing": "Do nothing", "tower": "Go to the Cultivation Tower", "close": "Close the game", "shutdown": "Shut down the PC (you get 2 minutes to cancel)"}),
        "reset": Clock("A new game day starts at", "00:00", "00:00", "For the Done today marks and the gem limit."),
    },
}
ALL = {k: f for group in FIELDS.values() for k, f in group.items()}


# ------------------------------------------------------------------ checking and profiles
def clean(play):
    """(a complete set of valid choices, [what was wrong in plain words]). Anything wrong goes back to the careful default."""
    play = play if isinstance(play, dict) else {}
    out, problems = {}, []
    for k, f in ALL.items():
        v = play.get(k, f.new)
        if not f.ok(v):
            problems.append(f"{f.label}: {f.says()}. It was set back to the default.")
            v = f.new
        out[k] = copy.deepcopy(v)
    return out, problems


def profile(name):
    """The ready-made ones: play choices only."""
    new, jman = {k: copy.deepcopy(f.new) for k, f in ALL.items()}, {k: copy.deepcopy(f.jman) for k, f in ALL.items()}
    if name == "Free only":
        return new
    if name == "Balanced":
        return {**new, "gems_market": True, "gems_trials": True, "limit_on": True, "gem_limit": 1000}
    if name == "Everything":
        return {**jman, "limit_on": True, "gem_limit": 5000}
    if name == "Jman's picks":
        return jman
    raise KeyError(name)


PROFILES = {"Free only": "Never spends gems. The best one to start with.", "Balanced": "Market and the Path of Trials offer, up to 1,000 gems a day.",
            "Everything": "All gem extras, up to 5,000 gems a day.", "Jman's picks": "Exactly how Jman plays. No daily gem limit."}


def new_account(name="Main", play=None):
    return {"id": secrets.token_hex(4), "name": name, "device": "127.0.0.1:16384", "player": "0", "play": play or profile("Free only"),
            "ticks": list(STEPS), "order": list(STEPS), "profiles": {}, "language": "en", "edits": {}, "aside": {}}


SCHEMA = 2                                          # of settings.json. Raise it when old files need work, and add the step to MIGRATE
MIGRATE = {1: lambda data: data}                    # {from version: function(data) -> data for the next one}; 2 only added the click changes


def migrate(data):
    """An older settings file, step by step, up to this version."""
    v = data.get("version") if isinstance(data, dict) else None
    while isinstance(v, int) and v in MIGRATE and v < SCHEMA:
        data = {**MIGRATE[v](data), "version": v + 1}
        v += 1
    return data


def fresh():
    a = new_account()
    return {"version": SCHEMA, "accounts": [a], "current": a["id"], "theme": "system", "ready": False, "adb": "", "package": "com.sage.path", "recorder_seen": False,
            "windows_alerts": True, "phone_alerts": False, "phone_topic": "", "skip_version": "", "check_updates": True, "auto_day": ""}


def check_all(data):
    """The whole settings file, made valid. (settings, problems)"""
    base, problems = fresh(), []
    if not isinstance(data, dict):
        return base, ["The settings could not be read, so the defaults are used."]
    out = {k: data[k] if isinstance(data.get(k), type(v)) else v for k, v in base.items()}
    out["version"] = SCHEMA
    accounts, actions = [], edits.load_actions()
    for a in out["accounts"]:
        if not isinstance(a, dict):
            continue
        n = new_account()
        n.update({k: a[k] for k, v in n.items() if isinstance(a.get(k), type(v))})
        n["name"] = n["name"].strip()[:40] or "Account"
        n["play"], bad = clean(n["play"])
        n["ticks"] = [s for s in n["ticks"] if isinstance(s, str)]
        n["order"] = [s for s in dict.fromkeys(n["order"]) if s in STEPS] + [s for s in STEPS if s not in n["order"]]
        n["profiles"] = {str(k)[:40]: v for k, v in n["profiles"].items() if isinstance(v, dict)}
        if not re.fullmatch(r"[\w.-]+(:\d{1,5})?", n["device"]):
            n["device"] = "127.0.0.1:16384"
        n["edits"], n["aside"] = edits.check(n["edits"], n["aside"], actions)
        problems += [f"{n['name']}: {b}" for b in bad]
        accounts.append(n)
    out["accounts"] = accounts or base["accounts"]
    if out["current"] not in [a["id"] for a in out["accounts"]]:
        out["current"] = out["accounts"][0]["id"]
    if out["theme"] not in ("system", "light", "dark"):
        out["theme"] = "system"
    return out, problems


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        data = json.loads(raw)
        old = data.get("version") if isinstance(data, dict) else SCHEMA
        if old != SCHEMA and isinstance(old, int):      # another version wrote it: keep that file as it was
            with open(f"{path}.version{old}", "w", encoding="utf-8") as f:
                f.write(raw)
        return check_all(migrate(data))
    except FileNotFoundError:
        return fresh(), []
    except (OSError, ValueError):
        try:
            os.replace(path, str(path) + ".broken")     # kept, so nothing is lost
        except OSError:
            pass
        return fresh(), ["The settings file was damaged. It was kept as settings.json.broken, and the defaults are used."]


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


# ------------------------------------------------------------------ time
def zone(name):
    return ZoneInfo(name) if name else None         # None = the PC's own


def _at(day, text, tz):
    h, m = map(int, text.split(":"))
    t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
    return t if tz else t.astimezone()


def boss_starts(play, now=None):
    """When the bot leaves for the boss: the times from now on, two days ahead, as aware times."""
    now = (now or dt.datetime.now()).astimezone()
    mine = play["boss_manual"]
    tz = zone(play["zone"] if mine else play["boss_zone"])
    early = dt.timedelta(minutes=0 if mine else play["boss_early"])
    out = []
    for n in ("boss_1", "boss_2"):
        if play[n]:
            for d in range(-1, 4):
                day = now.astimezone(tz).date() + dt.timedelta(days=d) if tz else now.date() + dt.timedelta(days=d)
                out.append(_at(day, play[n + "_mine" if mine else n + "_time"], tz) - early)
    return sorted(set(out))


def boss_times(play, now=None, pc=None):
    """[(hour, minute)] on this PC's clock for today's bosses (pc: another clock, for tests)."""
    now = (now or dt.datetime.now()).astimezone()
    near = [t.astimezone(pc) for t in boss_starts(play, now) if abs(t - now) <= dt.timedelta(hours=26)]
    return sorted({(t.hour, t.minute) for t in near})


def next_boss(play, now=None):
    now = (now or dt.datetime.now()).astimezone()
    return next((t for t in boss_starts(play, now) if t > now), None)


def game_day(play, now=None):
    """The date the current game day began on."""
    now = (now or dt.datetime.now()).astimezone(zone(play["zone"]))
    h, m = map(int, play["reset"].split(":"))
    return (now - dt.timedelta(hours=h, minutes=m)).date().isoformat()


# ------------------------------------------------------------------ choices -> engine
def apply(core, play, account=None):
    """Put the choices into the engine's constants."""
    core.MARKET_BUYS = play["market_buys"]
    core.MARKET_MAX_GEMS = play["market_gems"] if play["gems_market"] else -1
    core.MARKET_MAX_REROLLS = play["market_rerolls"]
    core.LOVEBIRD_MAX_PRICE = play["lovebird_price"]
    core.QUICKAUTO_MAX_GEMS = play["quickauto_gems"]
    core.TRIALS_SWEEPS = play["sweeps"]
    core.TRIALS_RECRUIT_PULLS = play["trial_pulls"]
    core.TRIALS_RENEGADE_FIGHTS = play["trial_fights"]
    core.RECRUIT_TOTAL = play["recruits"]
    core.TICKETS_KEEP = play["tickets_keep"]
    core.RECRUIT_SKIP = tuple(n for n, k in (("Advanced", "recruit_advanced"), ("Elemental", "recruit_elemental")) if not play[k])
    core.RANKED_FIGHTS = play["ranked"]
    core.WIND_SECONDS = play["wind"]
    core.TASKS_SKIP = tuple(play["tasks_skip"])
    core.FAST = play["speed"] == "fast"
    core.DONATIONS = play["donations"]
    core.INVASION_WINS = play["invasion"]
    core.HUB_ORDER = tuple(list(HUB).index(k) for k in play["hub"])
    core.BOSS_SECONDS = play["boss_minutes"] * 60
    core.ALL_STORY_HOURS = play["story_hours"]
    core.TW_WANTED = tuple(play["bonus"])
    core.TW_SPECIAL = tuple(play["special"])