"""New versions from the GitHub releases of the app. The address is one line: REPO in crow/__init__.py. No window code.

A release counts only if it has the installer and a checksums.txt that names it; the download is thrown away unless its SHA-256 fits."""
import glob
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.request
import zipfile

from . import APP_ID, REPO, VERSION, system

SUMS = "checksums.txt"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/NORESTART"]
BIGGEST = 400 * 1024 * 1024


class Refused(Exception):
    """The update is not usable. The text says why."""


def number(v):
    m = re.fullmatch(r"v?(\d{1,5})\.(\d{1,5})(?:\.(\d{1,5}))?", str(v).strip())
    return tuple(int(x or 0) for x in m.groups()) if m else None


def newer(a, b=VERSION):
    a, b = number(a), number(b)
    return bool(a and b and a > b)


def setup_name(version):
    return f"{APP_ID}-Setup-{version}.exe"


def read_release(data, repo, now=VERSION):
    """GitHub's answer -> {version, notes, url, sums}, or None if there is nothing newer to install."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease") or not newer(data.get("tag_name", ""), now):
        return None
    version = ".".join(map(str, number(data["tag_name"])))
    files = {str(a.get("name")): str(a.get("browser_download_url")) for a in data.get("assets") or [] if isinstance(a, dict)}
    exe, sums = files.get(setup_name(version), ""), files.get(SUMS, "")
    start = f"https://github.com/{repo}/releases/download/".lower()
    if not all(u.lower().startswith(start) for u in (exe, sums)):
        return None
    return {"version": version, "notes": str(data.get("body") or "").strip()[:4000], "url": exe, "sums": sums}


def get(url, most=2_000_000, timeout=15):
    if not url.startswith("https://"):
        raise Refused("The address is not safe.")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": APP_ID, "Accept": "application/vnd.github+json" if "api.github.com" in url else "*/*"}), timeout=timeout) as r:
        data = r.read(most + 1)
    if len(data) > most:
        raise Refused("The answer is too large.")
    return data


def latest(repo=REPO):
    """Asks GitHub. None = nothing newer (or no address yet)."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return None
    return read_release(json.loads(get(f"https://api.github.com/repos/{repo}/releases/latest")), repo)


def wanted_sum(text, name):
    """The SHA-256 that checksums.txt gives for this file, or ""."""
    for l in text.splitlines():
        m = re.fullmatch(r"\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*", l)
        if m and m.group(2) == name:
            return m.group(1).lower()
    return ""


def download(update, said=lambda part: None, read=get, opener=urllib.request.urlopen):
    """The checked installer in the temp folder. Raises Refused when the checksum is missing or wrong."""
    name = setup_name(update["version"])
    want = wanted_sum(read(update["sums"]).decode("utf-8-sig", errors="replace"), name)
    if not want:
        raise Refused(f"The release has no checksum for {name}, so it was not installed.")
    path = os.path.join(tempfile.mkdtemp(prefix=f"{APP_ID}_update_"), name)
    sha, n = hashlib.sha256(), 0
    with opener(urllib.request.Request(update["url"], headers={"User-Agent": APP_ID}), timeout=30) as r, open(path, "wb") as f:
        size = int(r.headers.get("Content-Length") or 0)
        while block := r.read(1 << 18):
            n += len(block)
            if n > BIGGEST:
                break
            sha.update(block)
            f.write(block)
            said(n / size if size else 0)
    if sha.hexdigest() != want or n > BIGGEST:
        os.remove(path)
        raise Refused("The download does not match its checksum, so it was not installed.")
    return path


def backup(keep=5):
    """Settings, routines and what was done today, as one zip next to them."""
    d = system.data_dir()
    folder = os.path.join(d, "backups")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{time.strftime('%Y-%m-%d_%H%M%S')}_before_update_from_{VERSION}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in glob.glob(os.path.join(d, "*.json")):
            z.write(f, os.path.basename(f))
    for old in sorted(glob.glob(os.path.join(folder, "*_before_update_from_*.zip")))[:-keep]:
        os.remove(old)
    return path


def install(path):
    """Starts the installer. It waits for the app to close, replaces the old files and opens the app again."""
    subprocess.Popen([path, *SILENT], close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
