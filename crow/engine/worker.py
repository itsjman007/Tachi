"""The engine as its own process: engine.exe <job.json>. It tells what happens as JSON lines and listens on stdin for pause, resume,
skip, cancel and stop (stop = end a recording)."""
import base64
import io
import json
import os
import subprocess
import sys
import threading
import time
import traceback

from .. import settings, system
from . import core, edits, hooks, routines

NO_WINDOW = system.NO_WINDOW


def main(path):
    with open(path, encoding="utf-8") as f:
        job = json.load(f)
    out = hooks.Out()
    end = {"state": "done", "code": "", "text": ""}
    lock = system.Lock(system.data_dir(), job["account"]["device"])
    w = Worker(job, out)
    try:
        if not job.get("test"):
            if not lock.take():
                raise core.EngineError("already_running", "This MuMu player is already being played by the app.")
            others = system.other_bots()
            if others:
                raise core.EngineError("already_running", "The bot is already running in a terminal window.")
        w.go()
    except hooks.Cancelled:
        end = {"state": "cancelled", "code": "", "text": "Stopped by you."}
    except core.EngineError as e:
        end = {"state": "error", "code": e.code, "text": e.text}
    except KeyboardInterrupt:
        end = {"state": "cancelled", "code": "", "text": "Stopped."}
    except BaseException as e:                      # anything nobody thought of: say it, keep the details in the log
        end = {"state": "error", "code": "crash", "text": f"{type(e).__name__}: {e}"}
        core.log("Unexpected problem:\n" + traceback.format_exc())
    finally:
        w.close()
        lock.free()
    out("end", **end)
    core._OCR_THREADS.shutdown(wait=False, cancel_futures=True)
    while w.readers():
        pass
    sys.stdout.flush()
    os._exit(0)                                     # tap threads may still be waiting


class Worker:
    def __init__(self, job, out):
        self.job, self.out, self.account = job, out, job["account"]
        self.play, _ = settings.clean(self.account["play"])
        self.p = system.paths(self.account["id"])
        self.clock = hooks.Clock()
        self.state = hooks.State(self.p["state"], lambda: settings.game_day(self.play))
        self.hooks = core.H = hooks.make(core, self.play, self.state, out, self.clock, self.account.get("edits"))
        self.clock.check = self.hooks.check
        self.stop_recording = threading.Event()
        self.record = None
        self.setup()
        threading.Thread(target=self.listen, daemon=True).start()

    def setup(self):
        for k in ("logs", "pictures"):
            os.makedirs(self.p[k], exist_ok=True)
        core.time = self.clock
        core.LOG_FILE, core.PICTURES = self.p["log"], self.p["pictures"]
        core.DEVICE = self.account["device"]
        core.CONFIG_FILE = self.p["routines"]
        if not os.path.isfile(self.p["routines"]):  # the very first run
            routines.save(self.p["routines"], routines.load(self.p["routines"], self.p["starter"]))
        adb = system.find_adb(self.job.get("adb", ""))
        if adb:
            core.ADB = adb
        settings.apply(core, self.play)
        language(core, self.account.get("language", "en"))

    def listen(self):
        for line in sys.stdin:
            word = line.strip()
            if word == "stop":
                self.stop_recording.set()
            else:
                self.hooks.command(word)

    def readers(self):
        """End one idle text reader; False when there is none left."""
        try:
            core._ocr_drop(*core._OCR_POOL.get_nowait())
            return True
        except Exception:
            return False

    def close(self):
        if self.record:
            self.record.kill()

    # ---- the run
    def go(self):
        parts = self.job["parts"]
        if parts[0]["mode"] == "probe":
            return self.probe()
        if not os.path.isfile(core.ADB):
            raise core.EngineError("no_mumu", "MuMu Player was not found on this PC.")
        if self.job.get("open_game"):
            self.open_game()
        for i, part in enumerate(parts):
            self.out("part", index=i, mode=part["mode"])
            getattr(self, "run_" + part["mode"], self.run_mode)(part)

    def run_mode(self, part):
        """Every mode of the bot itself."""
        mode = "" if part["mode"] == "tower" else part["mode"]
        if part.get("home"):                        # after the dailies: from the village
            core.connect()
            core.go_home()
        if mode == "all" and part.get("args"):
            core.DAILY_STEPS = list(part["args"])
        self.hooks.whole(part["mode"], "start")
        core.main(["bot", mode, *map(str, part.get("args", []))] if mode else ["bot"])

    def run_to_tower(self, part):
        configs, order = core.connect()
        if not core.go_home():
            raise core.EngineError("no_home", "The bot could not get to the village (home screen).")
        core.home_to_tower_battle()
        core.mode_tower(configs, order, ["bot"])

    def run_routine(self, part):
        configs, _ = core.connect()
        r = configs.get(part["name"])
        if not r or not r["targets"]:
            raise core.EngineError("routine_missing", f"The tap routine \"{part['name']}\" does not exist or has no taps.")
        if part.get("home") and not core.go_home():
            raise core.EngineError("no_home", "The bot could not get to the village (home screen).")
        if r.get("check", True) and r.get("look"):
            self.same_screen(r)
        repeats, minutes = int(part.get("repeats", 1)), float(part.get("minutes", 0))
        speed = 100 / max(int(part.get("speed", 100)), 10)
        end, n = self.clock.time() + minutes * 60 if minutes else None, 0
        core.log(f"Tap routine: {r['name']}" + (f", {minutes:g} minutes" if minutes else f", {repeats} times" if repeats else ", until you press Cancel"))
        while self.clock.time() < end if end else n < repeats or not repeats:
            t0 = self.clock.time()
            play_once(r, speed, self.clock)
            self.clock.sleep(max(0.05 - (self.clock.time() - t0), 0))   # a routine without any waits must not run wild
            self.hooks.check()
            n += 1
            self.out("round", n=n, of=0 if end else repeats)
        core.log(f"Tap routine: {n} round(s) done")

    def same_screen(self, r):
        img = core.screenshot()
        if img is None:
            raise core.EngineError("no_picture", "MuMu gave no picture of its screen.")
        far = distance(core._thumb(img), base64.b64decode(r["look"]))
        core.log(f"Tap routine: the screen differs by {far:.0f} from the one it was recorded on")
        if far > 45:
            raise core.EngineError("wrong_screen", f"This is not the screen \"{r['name']}\" was recorded on, so nothing was tapped.")

    # ---- MuMu and the game
    def open_game(self):
        manager, index, device = system.find_manager(core.ADB), self.account.get("player", "0"), core.DEVICE
        self.out("opening", text="Opening MuMu")
        if not system.port_open(device):
            if not manager:
                raise core.EngineError("not_connected", "MuMu is not open, and the app found no way to open it by itself.")
            system.run([manager, "control", "-v", index, "launch"], 60)
        end = self.clock.time() + 180
        while self.clock.time() < end:
            self.clock.sleep(3)
            system.run([core.ADB, "connect", device])
            if "1" in system.adb(core.ADB, device, "shell", "getprop sys.boot_completed")[1][:3]:
                break
        else:
            raise core.EngineError("not_connected", "MuMu did not finish starting within 3 minutes.")
        package = self.job.get("package") or "com.sage.path"
        if system.game_package(core.ADB, device) == package:
            return
        self.out("opening", text="Opening the game")
        system.adb(core.ADB, device, "shell", f"monkey -p {package} -c android.intent.category.LAUNCHER 1")
        core.connect()
        end, pressed = self.clock.time() + 300, 0
        while self.clock.time() < end:              # only buttons whose words say that they start the game
            self.clock.sleep(4)
            img, lines = core._read()
            if core._at_home(lines) or core._field_screen(lines):
                return
            start = next((l for w in ("Tap to Start", "Touch to Start", "Start Game", "Enter Game", "Tap to Enter") for l in [core._find(lines, w)] if l), None)
            if start and pressed < 5:
                pressed += 1
                core._tap_line(start)
        raise core.EngineError("game_not_ready", "The game did not reach the village within 5 minutes.")

    # ---- first start: is everything there?
    def probe(self):
        text, want = "", "Daily Sign In Claim"
        try:
            from PIL import Image, ImageDraw, ImageFont
            img = Image.new("RGB", (1920, 1080), "white")
            ImageDraw.Draw(img).text((500, 480), want, fill="black", font=ImageFont.truetype("segoeui.ttf", 60))
            text = " ".join(l["text"] for l in core.ocr_lines(img))
        except Exception as e:
            core.log(f"Text reader test: {e}")
        self.out("probe", what="reader", ok=sum(w in text for w in want.split()) >= 3, text=text[:80] or "nothing")
        found = os.path.isfile(core.ADB)
        self.out("probe", what="mumu", ok=found, text=core.ADB if found else "")
        if not found:
            return
        ok, said = system.run([core.ADB, "connect", core.DEVICE])
        ok = ok and "connected" in said.lower() and "cannot" not in said.lower()
        self.out("probe", what="connected", ok=ok, text=core.DEVICE)
        if not ok:
            return
        img = core._capture()
        size = img.size if img else None
        self.out("probe", what="screen", ok=size == (1920, 1080), text=f"{size[0]}x{size[1]}" if size else "no picture")
        if img is not None and size[0] > size[1]:
            words = [l["text"] for l in core._read_all(img)]
            self.out("probe", what="game", ok=len(words) >= 3, text=system.game_package(core.ADB, core.DEVICE))

    # ---- the click editor
    def run_look(self, part):
        """A picture of the game to click on, and the places that are off limits."""
        core.connect()
        img = core._capture()
        if img is None:
            raise core.EngineError("no_picture", "MuMu gave no picture of its screen.")
        lines, action = core._read_all(img), edits.load_actions()["actions"].get(part.get("id", ""))
        bad = []
        for l in lines:
            why = edits.problem(core, (l["x"] + l["w"] // 2, l["y"] + l["h"] // 2), lines, action)
            if why and l["text"][:40] in why:
                bad.append({**{k: l[k] for k in ("x", "y", "w", "h")}, "why": why})
        with open(os.path.join(self.p["pictures"], "click_editor.jpg"), "wb") as f:
            f.write(pack(img))
        self.out("look", picture="click_editor.jpg", bad=bad)

    def run_try(self, part):
        """The player tests a tap or a step once."""
        core.connect()
        steps = [s for s in map(edits.clean_step, part.get("steps", [])) if s]
        n = len(core._SKIPPED)
        self.hooks.try_steps(steps, part.get("id", ""))
        left = core._SKIPPED[n:]
        self.out("tried", text=left[-1].split(": ", 1)[-1][:1].upper() + left[-1].split(": ", 1)[-1][1:] + "." if left else "Done once. Look in the game whether it did the right thing.")

    # ---- recording taps
    def run_record(self, part):
        core.connect()
        adb = lambda *a: system.adb(core.ADB, core.DEVICE, *a)[1]
        touch = routines.find_touch(adb("shell", "getevent -p 2>/dev/null"))
        if not touch:
            raise core.EngineError("no_touch", "The touch screen of MuMu was not found, so taps cannot be recorded.")
        turn = routines.find_rotation(adb("shell", "dumpsys window displays"))
        first = core._capture()
        if first is None:
            raise core.EngineError("no_picture", "MuMu gave no picture of its screen.")
        reader = routines.Touches(touch[1], touch[2], turn)
        self.record = subprocess.Popen([core.ADB, "-s", core.DEVICE, "shell", "-tt", f"getevent -t {touch[0]}"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        done, shots, now = [], [(time.time(), pack(first))], [0.0, 0.0]

        def read():
            for raw in self.record.stdout:
                line = raw.decode("utf-8", errors="replace")
                for t in reader.feed(line):
                    began = time.time() - (t["end"] - t["start"])
                    t["picture"] = next((p for at, p in reversed(shots) if at <= began), shots[0][1])
                    done.append(t)
                    self.out("tap", n=len(done), x=t["x"], y=t["y"], x1=t["x1"], y1=t["y1"])
                if line.strip().startswith("["):
                    now[:] = reader.time, time.time()
        threading.Thread(target=read, daemon=True).start()
        self.out("recording", device=touch[0])
        while not self.stop_recording.is_set():
            if self.hooks.cancelled:
                raise hooks.Cancelled
            if self.record.poll() is not None:
                raise core.EngineError("mumu_silent", "MuMu stopped answering while recording.")
            img = core._capture()                   # what was on the screen before each tap, for the money check
            if img is not None:
                shots.append((time.time(), pack(img)))
                del shots[:-4]
            self.stop_recording.wait(0.4)
        self.record.kill()
        stopped = now[0] + (time.time() - now[1]) if now[1] else 0
        self.out("checking", n=len(done))
        warn = []
        for i, t in enumerate(done[:80]):
            lines = core.ocr_lines(core.Image.open(io.BytesIO(t.pop("picture"))))
            text = routines.risky((t["x"], t["y"]), lines, lambda s: core._is_paid(s) or core._bare_price(s))
            if text:
                warn.append({"step": i + 1, "text": text[:60]})
        name = f"routine_{int(time.time())}.jpg"
        with open(os.path.join(self.p["pictures"], name), "wb") as f:
            f.write(pack(first))
        self.out("recorded", targets=routines.to_targets(done, stopped), warnings=warn, picture=name, look=base64.b64encode(core._thumb(first)).decode())


def pack(img):
    b = io.BytesIO()
    img.save(b, "JPEG", quality=85)
    return b.getvalue()


def distance(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a) if len(a) == len(b) and a else 255


def play_once(r, speed, clock):
    """One round. Plain taps go exactly the way the bot plays its own routines; swipes and long presses are added here."""
    if all(t.get("xPos1", -1) < 0 for t in r["targets"]):
        core.run_cycle(r, speed)
        return
    at = clock.time()
    for t in r["targets"]:
        a, b = core._sc(t["xPos"], t["yPos"]), core._sc(t["xPos1"], t["yPos1"])
        if t["xPos1"] < 0:
            core._press(t["xPos"], t["yPos"], 60)
        else:
            core.adb("shell", "input", "swipe", *map(str, a + b), str(max(int(t.get("duration", 0)), 100)))
        at += t["delayValue"] / 1000 * speed
        clock.sleep(max(at - clock.time(), 0))


def language(core, code):
    """A language file turns the game's words into the English ones the bot looks for, right after they are read."""
    try:
        with open(os.path.join(system.HERE, "lang", f"{code}.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    if data.get("ocr", "en-US") != "en-US":
        for n in ("_OCR_PS1", "_OCR_SERVER_PS1"):
            setattr(core, n, getattr(core, n).replace("'en-US'", f"'{data['ocr']}'"))
    words = sorted(data.get("words", {}).items(), key=lambda w: -len(w[0]))
    if not words:
        return
    plain = core.ocr_lines

    def translated(img):
        out = plain(img)
        for l in out:
            for a, b in words:
                if a.lower() in l["text"].lower():
                    i = l["text"].lower().index(a.lower())
                    l["text"] = l["text"][:i] + b + l["text"][i + len(a):]
        return out
    core.ocr_lines = translated


if __name__ == "__main__":
    main(sys.argv[1])