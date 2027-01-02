"""The bot stays inside the game, also when Android's Back button throws it out. MuMu is played by a small stand-in."""
import os
import subprocess

import pytest
from PIL import Image

from crow import system
from crow.engine import core, front, hooks

GAME, LAUNCHER = "com.sage.path/com.wpxgame.sdk.MainActivity", "app.lawnchair/app.lawnchair.LawnchairLauncher"
PICTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pictures")


class Phone:
    """What is in front, and every press that arrives."""

    def __init__(self, back_leaves=True):
        self.app, self.back_leaves, self.alive, self.opens = GAME, back_leaves, True, True
        self.got, self.log = [], []

    def press(self, cmd, **kw):
        words = [str(c) for c in cmd]
        if "input" in words:
            self.got.append((self.app.split("/")[0], words[words.index("input") + 1:]))
            if "keyevent" in words and self.back_leaves:
                self.app = LAUNCHER
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def shell(self, exe, device, *args, **kw):
        text = args[-1]
        if "mCurrentFocus" in text:
            return True, f"  mCurrentFocus=Window{{632c33e u0 {self.app}}}" if self.app else "  mCurrentFocus=null"
        if "pidof" in text:
            return True, "2164\n" if self.alive else ""
        if "monkey" in text and self.opens:
            self.app = GAME
        return True, ""

    def keys(self):
        return [w for _, w in self.got if w[0] == "keyevent"]

    def outside(self):
        return [w for app, w in self.got if app != "com.sage.path"]


@pytest.fixture
def phone(monkeypatch):
    p = Phone()
    clock = hooks.Clock()
    clock.sleep = lambda s: setattr(clock, "lost", clock.lost - max(s, 0.01))       # waiting takes no time here
    game = front.Front(core, clock, "com.sage.path")

    class H(core.Hooks):
        lost, at_home = staticmethod(game.lost), staticmethod(game.at_home)

        def back(self, wait):
            game.back(wait)
            return True
    monkeypatch.setattr(system, "adb", p.shell)
    monkeypatch.setattr(core, "_adb_run", p.press)
    monkeypatch.setattr(core, "H", H())
    monkeypatch.setattr(core, "time", clock)
    monkeypatch.setattr(core, "log", p.log.append)
    monkeypatch.setattr(core, "_capture", lambda: p.picture)
    monkeypatch.setattr(core, "ocr_lines", lambda img: p.lines if p.app == GAME else [])
    monkeypatch.setattr(core, "close_offer_popup", lambda: False)
    p.picture, p.lines, p.game = Image.new("RGB", (1920, 1080)), [], game
    return p


def line(text, x, y):
    return {"text": text, "x": x, "y": y, "w": 100, "h": 30}


def arrow(p):
    p.picture.paste((250, 200, 40), (20, 20, 80, 70))


def test_what_is_in_front():
    assert front.parse("  mCurrentFocus=Window{1a09005 u0 com.sage.path/com.wpxgame.sdk.MainActivity}") == ("com.sage.path", "com.wpxgame.sdk.MainActivity")
    assert front.parse("mCurrentFocus=null") == ("", "")


def test_back_that_leaves_the_game_is_pressed_once_only(phone):
    arrow(phone)
    for _ in range(4):
        core._key_back(1)
    assert len(phone.keys()) == 1 and phone.app == GAME and not phone.outside()
    assert sum(w[0] == "swipe" for _, w in phone.got) == 4            # the yellow arrow instead, every time


def test_back_that_works_is_kept(phone):
    phone.back_leaves = False
    for _ in range(3):
        core._key_back(1)
    assert len(phone.keys()) == 3 == len(phone.got) and not phone.game.no_back


def test_nothing_is_pressed_in_another_app(phone):
    phone.app = "com.android.chromium/com.google.android.apps.chrome.Main"
    core.tap((1708, 128), 0.1)                      # this was planned for the game's screen, so it is left out
    assert not phone.got and phone.app == GAME
    core.tap((1708, 128), 0.1)
    assert len(phone.got) == 1


def test_looking_brings_the_game_back(phone):
    phone.app = LAUNCHER
    core.screenshot()
    assert phone.app == GAME and not phone.got


def test_not_known_what_is_in_front(phone):
    phone.app = ""
    core.tap((100, 100), 0.1)
    assert len(phone.got) == 1


def test_another_edition_of_the_game_is_the_game_too(phone):
    phone.app = "games.arks.shinobikarmic/com.wpxgame.sdk.MainActivity"
    core.tap((100, 100), 0.1)
    assert len(phone.got) == 1 and phone.game.package == "games.arks.shinobikarmic"


def test_it_stops_when_the_game_keeps_leaving(phone):
    with pytest.raises(core.EngineError) as e:
        for _ in range(front.MOST + 1):
            phone.app = LAUNCHER
            core.tap((100, 100), 0.1)
    assert e.value.code == "game_left" and not phone.got


def test_it_stops_when_the_game_does_not_open(phone):
    phone.app, phone.opens = LAUNCHER, False
    with pytest.raises(core.EngineError) as e:
        core.tap((100, 100), 0.1)
    assert e.value.code == "game_gone" and not phone.got


def test_a_closed_game_is_started_and_waited_for(phone, monkeypatch):
    phone.app, phone.alive = LAUNCHER, False
    looks = []
    monkeypatch.setattr(core, "_at_home", lambda lines: looks.append(1) or len(looks) > 3)
    core.screenshot()
    assert phone.app == GAME and len(looks) == 4


def test_this_morning_again(phone):
    """2 January: a pack page was open, Back sent the game away, and every later press went to the MuMu home screen."""
    arrow(phone)
    village = [line(w, *core._HOME_LABELS[w]) for w in ("Cultivation", "Training", "Adventure", "Recruitment")]
    press = phone.press

    def pressed(cmd, **kw):
        out = press(cmd, **kw)
        if "swipe" in map(str, cmd) and phone.app == GAME:            # the arrow closes the page
            phone.picture, phone.lines = Image.new("RGB", (1920, 1080)), village
        return out
    core._adb_run = pressed                         # the fixture puts the real one back
    phone.lines = [line("Weekly Pack", 60, 350), line("Daily Pack", 60, 150), line("Refresh Time: 4d", 800, 300)]
    assert core.go_home() is True
    assert len(phone.keys()) <= 1 and phone.app == GAME and not phone.outside()


def test_the_village_is_known_without_the_exit_window(phone):
    words = [line(w, 100 + 200 * i, 500) for i, w in enumerate(("Recharge", "Benefits", "Cumulative", "Tasks"))]
    assert not phone.game.at_home(phone.picture, words)               # only needed when Back cannot be used
    phone.game.no_back = True
    assert phone.game.at_home(phone.picture, words) and not phone.game.at_home(phone.picture, words[:3])
    arrow(phone)
    assert not phone.game.at_home(phone.picture, words)


def test_a_spot_next_to_words_is_never_the_empty_one(phone):
    phone.game.no_back = True
    phone.lines = [line("Medical House", 1000, 990)]
    core._key_back(1)
    assert not phone.got
    phone.lines = [line("Tap anywhere blank to exit", 850, 990)]
    core._key_back(1)
    assert len(phone.got) == 1


@pytest.mark.skipif(not os.path.isdir(PICTURES), reason="saved game pictures are not online")
def test_windows_on_real_pictures():
    frame = {"bot_stuck_value_value_event_lovebird_paradise_buy.png", "bot_stuck_quickauto_quick_autoplay.png", "bot_stuck_village2_ninja_village_settlement.png",
             "bot_stuck_village2_ninja_village_tech.png", "bot_stuck_village2_renegade_hub.png"}
    got = set()
    for n in os.listdir(PICTURES):
        with Image.open(os.path.join(PICTURES, n)) as img:
            if img.size == (1920, 1080) and front.window_x(img.convert("RGB")):
                got.add(n)
    assert got == frame
