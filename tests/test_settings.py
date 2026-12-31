"""Settings, profiles, world boss times, the game day."""
import copy
import datetime as dt
import json
from zoneinfo import ZoneInfo

import pytest

from crow import settings as s
from crow.engine import core

UTC = dt.timezone.utc


def test_every_profile_is_valid():
    for name in s.PROFILES:
        play, bad = s.clean(s.profile(name))
        assert not bad and set(play) == set(s.ALL), name


def test_new_player_never_spends_gems():
    p = s.fresh()["accounts"][0]["play"]
    assert not any(v for k, v in p.items() if k.startswith("gems_")) and p["limit_on"] and not p["schedule"] and p["after"] == "nothing"


@pytest.mark.parametrize("key,bad", [("market_buys", 0), ("market_buys", "10"), ("market_buys", True), ("gems_market", 1), ("hub", ["shard", "shard"]), ("hub", ["gold"]), ("hub", "shard"), ("bonus", []), ("boss_1_time", "25:00"),
                                     ("boss_1_time", ""), ("zone", "Mars/Base"), ("speed", "warp"), ("gem_limit", -1), ("gem_limit", 1e9), ("reset", None)])
def test_a_bad_value_goes_back_to_the_careful_default(key, bad):
    play, said = s.clean({**s.profile("Everything"), key: bad})
    assert play[key] == s.ALL[key].new and len(said) == 1


def test_damaged_file_is_kept_and_defaults_are_used(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text("{ not json")
    data, said = s.load(f)
    assert said and data["accounts"] and (tmp_path / "settings.json.broken").exists()


def test_strange_files_never_crash():
    for data in ([], None, 5, {}, {"accounts": []}, {"accounts": [None, 3]}, {"accounts": [{"play": None, "order": ["x", 1], "ticks": [3], "device": "a b; rm"}], "theme": "pink", "current": 7}):
        out, _ = s.check_all(copy.deepcopy(data))
        a = out["accounts"][0]
        assert sorted(a["order"]) == sorted(s.STEPS) and a["device"] == "127.0.0.1:16384" and out["current"] == a["id"] and out["theme"] == "system"


def test_save_and_load_give_the_same(tmp_path):
    d = s.fresh()
    d["accounts"].append(s.new_account("Zweites Konto äöü", s.profile("Jman's picks")))
    d["accounts"][1]["order"].reverse()
    s.save(str(tmp_path / "a" / "settings.json"), d)
    assert s.load(tmp_path / "a" / "settings.json") == (d, [])


def test_jmans_picks_play_like_bot_py():
    """The engine as it is built = bot.py. Applying Jman's profile must not change one value."""
    names = [n for n in dir(core) if n.isupper() and isinstance(getattr(core, n), (int, float, str, tuple, list, dict))]
    before = {n: copy.deepcopy(getattr(core, n)) for n in names}
    s.apply(core, s.profile("Jman's picks"))
    assert {n: (before[n], getattr(core, n)) for n in names if before[n] != getattr(core, n)} == {}


def test_choices_reach_the_engine():
    keep = {n: getattr(core, n) for n in dir(core) if n.isupper()}
    try:
        s.apply(core, {**s.profile("Free only"), "hub": ["stamina", "shard"], "recruit_advanced": False, "bonus": ["crit", "rage"], "boss_minutes": 5, "tasks_skip": ["Market"]})
        assert core.HUB_ORDER == (4, 1) and core.RECRUIT_SKIP == ("Advanced",) and core.TW_WANTED == ("crit", "rage") and core.BOSS_SECONDS == 300 and core.TASKS_SKIP == ("Market",)
        assert core.MARKET_MAX_GEMS < 0
    finally:
        for n, v in keep.items():
            setattr(core, n, v)


def test_task_names_are_the_engines():
    import inspect
    text = inspect.getsource(core)
    assert all(f'("{t}", (' in text for t in s.TASKS)
    assert len(core.HUB_WANTED) == len(s.HUB)


@pytest.mark.parametrize("place,now,want", [
    ("Etc/GMT-5", dt.datetime(2026, 12, 31, 8, tzinfo=UTC), [(0, 59), (16, 59)]),
    ("Europe/London", dt.datetime(2026, 12, 31, 8, tzinfo=UTC), [(11, 59), (19, 59)]),
    ("Europe/London", dt.datetime(2026, 7, 1, 8, tzinfo=UTC), [(12, 59), (20, 59)]),       # summer time
    ("America/New_York", dt.datetime(2026, 12, 31, 8, tzinfo=UTC), [(6, 59), (14, 59)]),
    ("Asia/Kolkata", dt.datetime(2026, 12, 31, 8, tzinfo=UTC), [(1, 29), (17, 29)]),
    ("Asia/Tokyo", dt.datetime(2026, 12, 31, 8, tzinfo=UTC), [(4, 59), (20, 59)])])
def test_boss_times_on_a_pc_elsewhere(place, now, want):
    assert s.boss_times(s.profile("Jman's picks"), now, ZoneInfo(place)) == want


def test_boss_choices():
    p, now = s.profile("Jman's picks"), dt.datetime(2026, 12, 31, 8, tzinfo=UTC)
    k = ZoneInfo("Etc/GMT-5")
    assert s.boss_times({**p, "boss_2": False}, now, k) == [(16, 59)]
    assert s.boss_times({**p, "boss_early": 10}, now, k) == [(0, 50), (16, 50)]
    assert s.boss_times({**p, "boss_manual": True, "boss_1_mine": "18:30", "boss_2_mine": "03:15", "zone": "Etc/GMT-5"}, now, k) == [(3, 15), (18, 30)]
    assert s.next_boss(p, now).astimezone(k).strftime("%d %H:%M") == "31 16:59"
    assert s.next_boss(p, dt.datetime(2026, 12, 31, 13, tzinfo=UTC)).astimezone(k).strftime("%d %H:%M") == "01 00:59"
    assert s.next_boss({**p, "boss_1": False, "boss_2": False}, now) is None


def test_game_day():
    p = {**s.profile("Free only"), "zone": "Etc/GMT-5", "reset": "05:00"}
    k = ZoneInfo("Etc/GMT-5")
    assert s.game_day(p, dt.datetime(2026, 12, 31, 4, 59, tzinfo=k)) == "2026-12-30" and s.game_day(p, dt.datetime(2026, 12, 31, 5, 0, tzinfo=k)) == "2026-12-31"

def test_the_boss_clock_is_five_hours_ahead_all_year():
    z = ZoneInfo(s.profile("Free only")["boss_zone"])
    assert {dt.datetime(2026, m, 1, tzinfo=z).utcoffset() for m in range(1, 13)} == {dt.timedelta(hours=5)}
