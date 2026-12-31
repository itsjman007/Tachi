"""Everything about this PC: folders, MuMu, ADB, other running bots, the lock. No window code."""
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

from . import APP_ID

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FROZEN = getattr(sys, "frozen", False)
HERE = os.path.dirname(os.path.abspath(__file__))
ENGLISH = ("In Windows open Settings > Time & language > Language & region, press Add a language and add English (United States). "
           "You don't have to make it your main language. Then restart this app.")


def data_dir():
    return os.environ.get("CROW_DATA") or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP_ID)


def paths(account=None):
    d = data_dir()
    p = {"data": d, "settings": os.path.join(d, "settings.json"), "routines": os.path.join(d, "routines.json"), "logs": os.path.join(d, "logs"), "pictures": os.path.join(d, "pictures"),
         "starter": os.path.join(HERE, "data", "naruto_config.txt")}
    p["log"] = os.path.join(p["logs"], time.strftime("%Y-%m-%d") + ".log")
    if account:
        p["state"] = os.path.join(d, f"state_{account}.json")
    return p


def tidy(keep_days=14):
    """Old logs go, 14 days stay."""
    for f in glob.glob(os.path.join(paths()["logs"], "????-??-??.log")):
        if time.time() - os.path.getmtime(f) > keep_days * 86400:
            os.remove(f)


def run(cmd, timeout=20):
    """(worked, output). Never raises, never opens a window."""
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        return r.returncode == 0, (r.stdout + r.stderr).decode("utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)


# ------------------------------------------------------------------ MuMu
def mumu_folders():
    out = []
    try:
        import winreg
        for root, view in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY), (winreg.HKEY_CURRENT_USER, 0)):
            try:
                key = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0, winreg.KEY_READ | view)
            except OSError:
                continue
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    k = winreg.OpenKey(key, winreg.EnumKey(key, i))
                    name = str(winreg.QueryValueEx(k, "DisplayName")[0])
                    if "mumu" not in name.lower():
                        continue
                    for v in ("InstallLocation", "UninstallString"):
                        try:
                            p = str(winreg.QueryValueEx(k, v)[0]).strip().strip('"')
                        except OSError:
                            continue
                        out.append(os.path.dirname(p) if p.lower().endswith(".exe") else p)
                except OSError:
                    continue
    except ImportError:
        pass
    for d in "CDEFGH":
        for p in (r"Program Files\Netease", r"Program Files (x86)\Netease", "Netease", "MuMu", "MuMuPlayer"):
            out += glob.glob(rf"{d}:\{p}\*MuMu*") + ([rf"{d}:\{p}"] if "MuMu" in p else [])
    return [p for p in dict.fromkeys(os.path.normpath(p) for p in out if p) if os.path.isdir(p)]


def find_adb(chosen=""):
    """adb.exe: the chosen one, else the newest inside MuMu, else ""."""
    if chosen and os.path.isfile(chosen):
        return chosen
    for f in mumu_folders():
        found = [p for pat in (r"nx_device\*\shell\adb.exe", r"nx_main\adb.exe", r"shell\adb.exe", r"*\adb.exe", r"*\*\adb.exe") for p in sorted(glob.glob(os.path.join(f, pat)), reverse=True)]
        if found:
            return found[0]
    return ""


def find_manager(adb):
    """MuMuManager.exe, which can start MuMu and list its players, or ""."""
    d = os.path.dirname(adb or "")
    for _ in range(5):
        for p in (os.path.join(d, "MuMuManager.exe"), os.path.join(d, "nx_main", "MuMuManager.exe"), os.path.join(d, "shell", "MuMuManager.exe")):
            if os.path.isfile(p):
                return p
        d = os.path.dirname(d)
    return ""


def parse_players(text):
    """MuMuManager's answer -> [{index, name, device, started}]. It is one player, or a table of them."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []
    rows = [data] if "index" in data else [v for v in data.values() if isinstance(v, dict)]
    return [{"index": str(r.get("index", "0")), "name": str(r.get("name") or f"MuMu {r.get('index', '0')}"),
             "device": f"{r.get('adb_host_ip') or '127.0.0.1'}:{r['adb_port']}" if r.get("adb_port") else f"127.0.0.1:{16384 + 32 * int(r.get('index') or 0)}",
             "started": bool(r.get("is_android_started"))} for r in rows if str(r.get("index", "0")).isdigit()]


def players(adb):
    m = find_manager(adb)
    if m:
        found = parse_players(run([m, "info", "-v", "all"])[1])
        if found:
            return found
    ports = [16384 + 32 * i for i in range(6)] + [7555, 5555]
    return [{"index": str(i), "name": f"Player at port {p}", "device": f"127.0.0.1:{p}", "started": True} for i, p in enumerate(ports) if port_open(f"127.0.0.1:{p}")]


def port_open(device):
    host, _, port = device.partition(":")
    if not port.isdigit():
        return False
    try:
        with socket.create_connection((host, int(port)), 0.4):
            return True
    except OSError:
        return False


def adb(exe, device, *args, timeout=20):
    return run([exe, "-s", device, *args], timeout)


def game_package(exe, device):
    """The app in front in MuMu, or ""."""
    m = re.search(r"mCurrentFocus=Window\{\S+ \S+ ([\w.]+)/", adb(exe, device, "shell", "dumpsys window | grep mCurrentFocus")[1])
    return m.group(1) if m else ""


# ------------------------------------------------------------------ only one bot at a time
def other_bots(own=()):
    """Process ids of "python bot.py" runs from a terminal. None = could not check."""
    script = "Get-CimInstance Win32_Process -Filter \"Name like 'py%'\" | Where-Object { $_.CommandLine -match '[\\\\/\\s\"'']bot\\.py' } | ForEach-Object { $_.ProcessId }"
    ok, text = run(["powershell", "-NoProfile", "-Command", script], 25)
    return [int(x) for x in text.split() if x.isdigit() and int(x) not in own] if ok else None


class Lock:
    """One engine for each MuMu player. Windows frees the lock by itself if the engine dies."""

    def __init__(self, folder, device):
        self.path, self.file = os.path.join(folder, "running_" + re.sub(r"\W+", "_", device) + ".lock"), None

    def take(self):
        import msvcrt
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.file = open(self.path, "a+")
        try:
            self.file.seek(0)
            msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            self.file.close()
            self.file = None
            return False

    def free(self):
        if self.file:
            self.file.close()
            self.file = None


def worker_command(job):
    """How the app starts the engine as its own process."""
    if FROZEN:
        return [os.path.join(os.path.dirname(sys.executable), "engine.exe"), job]
    exe = os.path.join(os.path.dirname(sys.executable), "python.exe")
    return [exe if os.path.isfile(exe) else sys.executable, "-X", "utf8", "-m", "crow.engine.worker", job]


def worker_folder():
    return os.path.dirname(sys.executable) if FROZEN else os.path.dirname(HERE)


def report_zip(target, account):
    """Log and last pictures in one file, for "Report a problem". The settings are left out: they hold the phone topic."""
    import zipfile
    p = paths(account)
    logs = sorted(glob.glob(os.path.join(p["logs"], "*.log")))[-2:]
    pics = sorted(glob.glob(os.path.join(p["pictures"], "bot_*.png")), key=os.path.getmtime)[-6:]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in logs + pics:
            z.write(f, os.path.basename(f))
    return len(logs), len(pics)


def free_space(folder):
    return shutil.disk_usage(folder).free