# Tachi

Shinobi Autopilot by Jman. A Windows app that plays your dailies in *Naruto Sage's Path: Convergence* on MuMu Player: tick what you want, press Run.

> Bots may be against the rules of the game, and an account that uses one can be blocked. Use it at your own risk. This is a fan-made helper and has nothing to do with the makers of the game.

![Home](docs/screenshots/home_daily_dark.png)

| Change any click | What it did | Battles and loops |
|---|---|---|
| ![Clicks](docs/screenshots/clicks_light.png) | ![Run](docs/screenshots/run_result_light.png) | ![Loops](docs/screenshots/home_loops_dark.png) |

## Install

1. Download the newest `Tachi-Setup` file from the [releases](https://github.com/itsjman007/Tachi/releases/latest) and run it. It installs for your Windows user only, no administrator needed.
2. Windows may say "Windows protected your PC", because the app is not signed (a signature costs money every year). Press **More info**, then **Run anyway**. Only do this if you got the file from Jman.
3. Open Tachi. The first start checks everything and tells you what to fix.

You need Windows 10 or 11 (64 bit), MuMu Player set to 1920 x 1080, the game in English, and English (United States) as one of the Windows languages, because the app reads the screen with the text reader of Windows.

## Use

- **Home**: tick the dailies and press Run, or pick a battle loop, a custom event or a tool.
- **Custom events**: open the event screen in the game, press Record, do the taps once slowly in MuMu, press Stop, give it a name. Later: tick it, choose how many times or minutes, Run. Always start from the same screen.
- **Clicks**: everything the bot taps, swipes and waits for. Move a click, change its words or wait, turn it off, or add your own steps, typed or recorded. Double-click a tap in the log to change it.
- **Settings**: gems are off for new players. Each thing that costs gems has its own switch, and a daily limit covers all of them together. World boss times are worked out for the place where you live.
- **Help** in the app explains the rest.

Your files are in `%LOCALAPPDATA%\Tachi`: settings, tap routines, one log per day (kept for 14 days) and pictures. Uninstalling leaves them there; delete the folder if you don't want them.

## For the maker

| What | How |
|---|---|
| Start from source | `.venv\Scripts\python.exe -m crow` |
| Tests | `.venv\Scripts\python.exe -m pytest tests -q` |
| Old bot against engine | `python tests\run_offline.py` |
| Take over a change of `bot.py` | `python tools\build_core.py` (stops if something does not fit) |
| Exe and installer | `.venv\Scripts\python.exe tools\build.py` (needs `winget install JRSoftware.InnoSetup`) |
| Pictures of all screens | `.venv\Scripts\python.exe tools\screenshots.py` |
| Name, credit, version | `crow\__init__.py` (the name is also in this file) |
| Take out the leaf | `LEAF = False` in `crow\ui\art.py`, then build again |
| A new language of the game | copy `crow\lang\en.json`, set `ocr` to the Windows language and `words` to `{"word in the game": "English word the bot looks for"}` |

`crow\engine\core.py` is made from `bot.py` by the tool above, so don't edit it by hand. `tests\pictures` and `tests\offline` show a game account, so they stay out of the repository; the other tests run without them.

## Publishing an update

Step by step, also for the first time: [docs/GITHUB_STEPS.md](docs/GITHUB_STEPS.md). In short: raise `VERSION` in `crow\__init__.py`, push, and publish a release with the tag `vX.Y.Z`. GitHub tests, builds and attaches the installer and `checksums.txt`; every Tachi then offers the update.

Rules that keep updates working:

- Never change `GUID` in `crow\__init__.py`. It tells Windows that the new version replaces the old one.
- Click changes of players are kept by the name of the step (`crow\engine\actions.json`). If a name disappears, the app keeps the change aside and tells the player.
- If the settings file gets a new form, raise `SCHEMA` in `crow\settings.py` and add the step to `MIGRATE`.

## Pictures

The icon and the Home picture (`assets\art`) are Jman's own AI-generated images. To change them, replace the files there and run `python tools\make_icon.py`.
