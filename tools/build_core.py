"""Builds crow/engine/core.py out of bot.py. bot.py itself is only read.

    python tools/build_core.py [path to bot.py]

Every edit below says how often its text must occur. If bot.py changed so that one no longer fits, nothing is written and the
edit is named. The hooks do nothing by default, so core.py then plays exactly like bot.py."""
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "bot.py"
OUT = ROOT / "crow" / "engine" / "core.py"
NAMES = (ROOT / "private_names.txt").read_text(encoding="utf-8").split()      # never online: names that bot.py has and the app must not have

HOOKS = '''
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


'''

s = SRC.read_text(encoding="utf-8")
source_hash = hashlib.sha256(SRC.read_bytes()).hexdigest().upper()
problems = []


def block(name):
    """The last definition of a function: the one that counts."""
    found = list(re.finditer(rf"^def {name}\(.*?(?=^\S)", s, re.M | re.S))
    return found[-1].group(0) if found else ""


def edit(name, *pairs):
    """Replace inside one function (or, name None, in the whole file): (old, new[, how often])."""
    global s
    old = new = block(name) if name else s
    for a, b, *n in pairs:
        n = n[0] if n else 1
        if new.count(a) != n:
            problems.append(f"{name or 'file'}: {new.count(a)} times instead of {n}: {a[:80]!r}")
        new = new.replace(a, b)
    if name and s.count(old) != 1:
        problems.append(f"{name}: not found exactly once")
    s = new if not name else s.replace(old, new)


# ---- plumbing: windows, errors, log, pictures
i = s.index("# ----------------------------------------------------------------- SETTINGS")
s = s[:i].rstrip("\n") + "\n" + HOOKS + s[i:]
edit("log", ("    print(line, flush=True)\n", "    H.line(line)\n"))
edit("find_adb", ("    sys.exit(", '    _fail("no_mumu", '))
edit("load_configs", ("            sys.exit(", '            _fail("routine_missing", '))
edit("_adb_run",
     ("capture_output=True, timeout", "capture_output=True, creationflags=NO_WINDOW, timeout"),
     ("        os._exit(2)                          # also stops helper threads\n",
      '        _fail("mumu_silent", f"MuMu gave no answer for {ADB_TIMEOUT} seconds.")\n'))
edit("adb", ("    if args[:2] == (\"shell\", \"input\"):", "    H.check()\n    if args[:2] == (\"shell\", \"input\"):"),
     ("    return _adb_run(", "        if H.lost():\n            return subprocess.CompletedProcess(args, 0, \"\", \"\")\n    return _adb_run("))
edit("screenshot", ("    _guard_check()\n", "    H.check()\n    _guard_check()\n"), ("    _SPEED[\"last\"] = img = _capture()\n", "    H.lost(1.0)\n    _SPEED[\"last\"] = img = _capture()\n"))
edit("_key_back", ("    adb(", "    if H.back(wait):\n        return\n    adb("))
edit("go_home", ("        if _at_home(lines):\n", "        if _at_home(lines) or H.at_home(img, lines):\n"))
edit("_ocr_reader", ("stderr=subprocess.DEVNULL)", "stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)"))
edit("ocr_lines", ("capture_output=True, timeout=60)", "capture_output=True, creationflags=NO_WINDOW, timeout=60)"))
edit(None,
     ("$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()",
      "$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]\n"
      "$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US'))\n"
      "if ($null -eq $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }", 2))
s, n = re.subn(r"(\.save\(os\.path\.join\()os\.path\.dirname\(LOG_FILE\)", r"\1PICTURES", s)
if n != 10:
    problems.append(f"pictures: {n} places instead of 10")
s, n = re.subn(r"^(LOG_FILE = .*)$", r"\1\nPICTURES = os.path.dirname(LOG_FILE)            # where saved screens go", s, flags=re.M)
if n != 1:
    problems.append("LOG_FILE line")

# ---- real money: more currencies, and never tap a line that is nothing but a price
old_money = re.search(r"^MONEY_RE = .*$", s, re.M).group(0)
s = s.replace(old_money, old_money + r'''
_CUR = (r"(?-i:R\$|RM|Rp|HK\$|NT\$|A\$|C\$|S\$|TL|EUR|GBP|INR|IDR|PHP|MYR|SGD|THB|VND|KRW|BRL|MXN|PLN|SEK|NOK|DKK|CZK|HUF|RON|CAD|AUD|NZD|HKD|TWD|CNY|JPY"
        r"|SAR|AED|EGP|NGN|ZAR|BDT|LKR|NPR|CHF|ILS|CLP|COP|ARS|UAH|RUB|KZT|kr|Kč|zł|lei)|[₱฿₫₩₽₺₴₦₪₡₲₵₸₾]")
MONEY_RE = re.compile(MONEY_RE.pattern + rf"|(?<![A-Za-z])(?:{_CUR})\s*\d[\d,.]*|\d[\d,.]*\s*(?:{_CUR})(?![A-Za-z])", re.I)


def _bare_price(text):
    """Nothing but a price: '4.99', 'XX 500', '1,300.00 zz'. Such a button has no word that says what it does, and its currency may
    be one nobody listed, so it is taken for real money. (Prices in gems or gold are tapped through their own checks.)"""
    m = re.fullmatch(r"\W*([^\W\d_]{0,4})\W{0,2}(\d[\d.,]*)\W{0,2}([^\W\d_]{0,4})\W*", text.strip())
    if not m or m.group(1).lower() in ("day", "x", "lv", "lvl", "no") or m.group(3).lower() in ("k", "m", "b", "gems", "days"):
        return False
    return bool(m.group(1) or m.group(3) or re.search(r"[.,]\d\d$", m.group(2)))''')
edit("_tap_line", ("    tap(", '''    if _bare_price(l["text"]):
        log(f"Not pressed, it looks like a real-money price: {l['text']}")
        if _GUARD["on"]:
            raise _StopTask("the button is only a price, so it counts as real money")
        return
    tap('''))

# ---- settings that were numbers inside the code
edit(None, ('\nTOWER_TRIAL = "', '''\nMARKET_MAX_REROLLS = 30              # Market: reroll scrolls used per visit
TICKETS_KEEP = 0                     # recruit tickets that are never used
RECRUIT_SKIP = ()                    # "Advanced" / "Elemental": left out on Path of Trials
DONATIONS = 10                       # gold donations per day, Tech and Settlement each
TASKS_SKIP = ()                      # names of Tasks that are left to the player
HUB_ORDER = (0, 1, 2, 3, 4)          # places in HUB_WANTED, best first; one that is missing is never taken
TW_WANTED = ("rage",)                # Tsukuyomi World: bonuses taken as soon as they show, best first
TW_SPECIAL = ("sagemode", "izanagi")
FAST = True                          # dailies: go on as soon as the screen stands still
TOWER_TRIAL = "'''))
edit("_market_here",
     ("    bought, refills, why, left = 0, 0, \"\", None\n", "    bought, refills, why, left, scrolls = 0, 0, \"\", None, 0\n"),
     ("        now = _rerolls_left()\n", '''        if scrolls >= MARKET_MAX_REROLLS:
            why = f"{scrolls} rerolls used, the most you allow"
            break
        now = _rerolls_left()
'''),
     ("        refills += 1\n        left = now\n", "        refills, scrolls = refills + 1, scrolls + 1\n        left = now\n"))
edit("_recruit_x10", ('int(cnt[0]["text"]) < 10:', 'int(cnt[0]["text"]) < 10 + TICKETS_KEEP:'))
edit("_trial_recruit",
     ('int(cnt[0]["text"]) < 10:', 'int(cnt[0]["text"]) < 10 + TICKETS_KEEP:'),
     ("        if not _recruit_tab(n, tab):", "        if tab in RECRUIT_SKIP:\n            continue\n        if not _recruit_tab(n, tab):"))
edit("_trial_training", ("    _sweep_all(TRIALS_SWEEPS)", '''    if TRIALS_SWEEPS < 1:
        log("Ninja Training: Sweep All is turned off in the settings")
        return
    _sweep_all(TRIALS_SWEEPS)'''))
edit("_wind_minute", ("    if not _adventure_card(what):", '''    if WIND_SECONDS < 1:
        log(f"{what} is turned off in the settings")
        return
    if not _adventure_card(what):'''))
edit("daily_tasks2", ("        if route:\n", "        if route and route[0] in TASKS_SKIP:\n            log(f\"Tasks: left alone, as set: {row}\")\n        elif route:\n"))
edit("daily", ("_SPEED.update(on=True,", "_SPEED.update(on=FAST,"))
edit("_hub_kind", ("def _hub_kind(name):", "def _hub_item(name):"), (f"{NAMES[0]}'s order", "HUB_WANTED"))
at = s.index("def _hub_doubt(")
s = s[:at] + '''def _hub_rank(item):
    """Place of a HUB_WANTED item in the player's order (0 = best), or None if it is never taken."""
    return HUB_ORDER.index(item) if item in HUB_ORDER else None


def _hub_kind(name):
    item = _hub_item(name)
    return None if item is None else _hub_rank(item)


''' + s[at:]
edit("_hub_doubt", ("_hub_kind(name)", "_hub_item(name)"))
edit("_hub_rows", ("_hub_kind(v)", "_hub_item(v)"))
edit("_hub_pick",
     ("(not best or best[0] > 3)", "_hub_rank(3) is not None and (not best or best[0] > _hub_rank(3))"),
     ("HUB_WANTED[best[0]]", "HUB_WANTED[HUB_ORDER[best[0]]]"))
edit("bonus_decide",
     ('(("sagemode", "Ninjutsu [Sage Mode]"), ("izanagi", "Genjutsu [Izanagi]"))',
      '[(k, {"sagemode": "Ninjutsu [Sage Mode]", "izanagi": "Genjutsu [Izanagi]"}[k]) for k in TW_SPECIAL]'),
     ('''    for i, n in enumerate(norm):
        if "rage" in n:
            return "select", i, "has a Rage bonus"
''', '''    for want in TW_WANTED:
        for i, n in enumerate(norm):
            if want in n:
                return "select", i, f"has a {want.title()} bonus"
'''),
     ('"no Rage bonus yet"', 'f"no {\' / \'.join(w.title() for w in TW_WANTED)} bonus yet"'))

# ---- spending: asked before, told after
edit("_market_buy",
     ("        tap((tx + 70, ty + 30), 1.2)\n", '''        no = H.allow("Market", price) if is_gem else ""
        if no:
            log(f"Market: not bought for {price:g} gems: {no}")
            continue
        tap((tx + 70, ty + 30), 1.2)
'''),
     ("        bought += 1\n", '        bought += 1\n        H.spent("Market", price, "gems" if is_gem else "gold")\n'))
edit("_trials_buy",
     ("    _tap_line(button, wait=1.2)\n", '''    no = H.allow("Path of Trials offer", None)
    if no:
        raise _StopTask(no)
    _tap_line(button, wait=1.2)
'''),
     ("    _dismiss()\n", '    H.spent("Path of Trials offer", None, "gems")\n    _dismiss()\n'))
edit("_sweep_all",
     ("        _tap_line(sw, wait=1.2)\n", '''        no = H.allow("Sweep All", None)
        if no:
            _skip("Ninja Training > Sweep All", no)
            return
        _tap_line(sw, wait=1.2)
        H.spent("Sweep All", None, "gems")
'''))
edit("_lovebird_packs",
     ("        _tap_line(button, wait=1)\n", '''        no = H.allow("Lovebird", price * (left or LOVEBIRD_MAX_BUYS))
        if no:
            why = no
            break
        _tap_line(button, wait=1)
'''),
     ("        spent = bought * price\n", '        spent = bought * price\n        H.spent("Lovebird", spent, "gems")\n'))
edit("_autoplay_page",
     ("        if not hit:\n            around", '''        if cost:
            no = H.allow("Quick Autoplay", cost)
            if no:
                why = no
                break
        if not hit:
            around'''),
     ("        spent += cost\n", '        spent += cost\n        if cost:\n            H.spent("Quick Autoplay", cost, "gems")\n'))
edit("_donate",
     ("times=10, again", "times=None, again"),
     ("    lines = _wait_text(marker, timeout=4)\n    if not lines:", "    times = DONATIONS if times is None else times\n    lines = _wait_text(marker, timeout=4)\n    if not lines:"),
     ("        if n == 0:\n", '''        gold = next((g for g in (_price_number(l["text"]) for l in lines if abs(l["x"] + l["w"] // 2 - button[0]) < 160 and abs(l["y"] - button[1]) < 110) if g and g >= 1000), None)
        why = H.allow_gold(what, gold)
        if why:
            break
        if n == 0:
'''),
     ("        tap(button, 1)\n        n += 1\n", "        tap(button, 1)\n        n += 1\n        H.spent(what, gold, \"gold\")\n"))

# ---- the run: steps report themselves, one can be skipped
edit("_daily_steps",
     ("        t0, taps = time.time(), len(_SPEED[\"gaps\"])\n", '''        t0, taps, missed, state = time.time(), len(_SPEED["gaps"]), len(_SKIPPED), "done"
        H.home()
        H.step(name, "started")
'''),
     ("        except Exception as e:\n", '''        except SkipStep:
            state = "passed"
            log(f"Daily: {name} skipped by you")
        except Exception as e:
            state = "failed"
'''),
     ("        log(f\"Daily: {name} took", '''        H.step(name, state, missed=[x.split(": ", 1)[-1] for x in _SKIPPED[missed:]], seconds=round(took[-1][1]))
        log(f"Daily: {name} took'''),
     ("    log(\"=== Dailies done ===\")\n", "    H.home()\n    log(\"=== Dailies done ===\")\n"),
     ('        log("Dailies NOT done: the village was not reached, no part was run")\n        return\n',
      '        log("Dailies NOT done: the village was not reached, no part was run")\n        _fail("no_home", "The bot could not get to the village (home screen).")\n'))

edit("_daily_steps", ("            steps[name]()\n", "            H.begin(name)\n            steps[name]()\n            H.finish(name)\n"))
edit("tap", ("    x, y = point\n", "    x, y = point\n    H.tapped(x, y)\n"))
edit("_press", ("    x, y = _sc(x, y)\n", "    H.tapped(x, y)\n    x, y = _sc(x, y)\n"))
edit(None, ("            x, y = self.points[i % len(self.points)]\n", "            if not self.points:\n                return\n            x, y = self.points[i % len(self.points)]\n"))

# ---- main(): one function for each mode
tree = ast.parse(s)
main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
L = s.split("\n")


def text(a, b, shift=0):
    return "\n".join(l[shift:] if l.strip() else "" for l in L[a - 1:b])


setup, modes, rest = [], {}, []
for i, n in enumerate(main.body):
    end = main.body[i + 1].lineno - 1 if i + 1 < len(main.body) else main.end_lineno
    while end > n.end_lineno and L[end - 1].strip() == "":
        end -= 1
    names = re.findall(r'"([a-z-]+)"', ast.get_source_segment(s, n.test)) if isinstance(n, ast.If) and "sys.argv[1]" in ast.get_source_segment(s, n.test) else []
    if names:
        modes[names[0]] = (names, text(n.body[0].lineno, n.body[-1].end_lineno, 4))
        if n.orelse:
            e = n.orelse[0]
            modes["daily"] = (["daily"], text(e.body[0].lineno, e.body[-1].end_lineno, 4))
    else:
        (rest if modes else setup).append(text(n.lineno, max(end, n.end_lineno)))
want = {"all", "daily", "ocr", "bonus", "tworld", "lost", "blood", "weekly", "story", "click", "beast", "popup-test", "popup", "diag", "touches", "check", "tap", "test"}
if set(modes) != want:
    problems.append(f"modes: {sorted(set(modes) ^ want)}")
modes["all"] = (["all"], modes["all"][1] + "\n    mode_tower(configs, order, argv)")
out = ["def connect():\n    \"\"\"Find MuMu, read the tap routines, connect. Returns (routines, their order).\"\"\"\n" + "\n".join(setup) + "\n    return configs, order\n"]
for k, (names, body) in modes.items():
    out.append(f"def mode_{k.replace('-', '_')}(configs, order, argv):\n{body}\n")
out.append("def mode_tower(configs, order, argv):\n" + "\n".join(rest) + "\n")
table = ", ".join(f'"{n}": mode_{k.replace("-", "_")}' for k, (names, _) in modes.items() for n in names)
out.append(f'MODES = {{"": mode_tower, {table}}}\n')
out.append('''def main(argv=None):
    """argv like sys.argv: [anything, mode, options...]"""
    argv = sys.argv if argv is None else argv
    mode = argv[1] if len(argv) > 1 else ""
    if mode not in MODES:
        _fail("unknown_mode", f"Unknown mode: {mode}")
    configs, order = connect()
    MODES[mode](configs, order, argv)
''')
new_main = "\n\n".join(out)
errors = {"not connect to MuMu": "not_connected", "TOWER_TRIAL": "bad_setting", "Unknown daily": "unknown_step", "Could not take a screenshot": "no_picture", "needs pillow": "no_pillow", "No config called": "routine_missing"}


def named(m):
    return f'_fail("{next((c for w, c in errors.items() if w in m.group(0)), "error")}", '


new_main = re.sub(r"sys\.exit\((?=[^\n]*)", lambda m: "\0" + m.group(0), new_main)
for w, c in errors.items():
    new_main = re.sub(rf"\0sys\.exit\((?=f?\"[^\n]*{w})", f'_fail("{c}", ', new_main)
if "\0" in new_main:
    problems.append("an exit in main() without a name: " + new_main.split("\0", 1)[1][:80])
new_main = new_main.replace("def main(argv=None)", "def main(argv_=None)").replace("sys.argv", "argv").replace("def main(argv_=None)", "def main(argv=None)").replace("argv = argv if argv is None", "argv = sys.argv if argv is None")
for a, b, n in (('["sh", "-c", "dumpsys window displays','["dumpsys window displays', 1), ("BOSS_TIMES)\n", "H.boss_times())\n", 1), ("for h, m in BOSS_TIMES:", "for h, m in H.boss_times():", 1), ("        print(f\"   x", "        H.line(f\"   x", 1),
                ("        now = datetime.datetime.now()\n", "        if H.tower_over():\n            log(\"The time you set for the tower is over\")\n            return\n        now = datetime.datetime.now()\n", 1)):
    if new_main.count(a) != n:
        problems.append(f"main: {new_main.count(a)} times instead of {n}: {a[:60]!r}")
    new_main = new_main.replace(a, b)
s = "\n".join(L[:main.lineno - 1]) + "\n" + new_main + "\n\n" + "\n".join(L[main.end_lineno:]).lstrip("\n")

a = "        if not go_home():\n            time.sleep(5)"          # "skip" only counts while a part really plays, not on the way home
if s.count(a) != 1:
    problems.append(f"skip: {s.count(a)} places instead of 1")
s = s.replace(a, "        H.in_step = None\n" + a)

if problems:
    raise SystemExit("NOT written:\n  " + "\n  ".join(problems))
s = re.sub(rf"\b{NAMES[0]}\b", "Jman", s, flags=re.I)              # credit goes to the nickname only
if re.search("|".join(NAMES), s, re.I):
    raise SystemExit("NOT written: a private name is still in it")
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
from actions import Opener  # noqa: E402
names = {"__name__": "core", "__file__": str(OUT)}
exec(compile(s, str(OUT), "exec"), names)
s, table, unknown = Opener(s, names).run()
if unknown:
    raise SystemExit("NOT written: labels for actions that do not exist: " + ", ".join(unknown))
s = f"# BUILT by tools/build_core.py from bot.py (SHA-256 {source_hash}). Do not edit: change bot.py or the tool.\n" + s
compile(s, str(OUT), "exec")
(OUT.parent / "ninja_treasure.png").write_bytes((SRC.parent / "ninja_treasure.png").read_bytes())
OUT.write_text(s, encoding="utf-8", newline="\n")
OUT.with_name("actions.json").write_text(json.dumps(table, ensure_ascii=False, indent=0), encoding="utf-8", newline="\n")
print(f"ok: {OUT} ({len(s):,} characters, {len(modes) + 1} modes, {len(table['actions'])} actions, in any order: {', '.join(table['orders'])})")
