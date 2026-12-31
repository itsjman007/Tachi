"""Fills the folder that goes online (../tachi-github) with what belongs there, after looking through every file for private things.

    python tools/copy_to_github.py

Only what is listed in TAKE is copied. If anything private is found, nothing is copied and the places are named."""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / "tachi-github"
TAKE = [".gitignore", "README.md", "release.ps1", "requirements.txt", ".github/workflows/*.yml", "assets/art/*.png", "docs/*.md", "docs/screenshots/*.png", "crow/*.py", "crow/assets/*", "crow/data/naruto_config.txt",
        "crow/lang/*.json", "crow/engine/*.py", "crow/engine/actions.json", "crow/engine/ninja_treasure.png", "crow/ui/*.py", "crow/ui/icons/*.svg", "packaging/*", "tests/*.py", "tools/*.py"]
PRIVATE = {"email": r"[\w.+-]+@[\w-]+\.[a-z]{2,}", "PC path": r"[a-z]:[\\/]+(?:users[\\/]+\w|naruto)"}


def look(data, names):
    """What is private in this file."""
    text = data.decode("utf-8", errors="replace") if b"\0" not in data else ""
    found = [f"{what}: {m.group(0)}" for what, rx in PRIVATE.items() for m in re.finditer(rx, text, re.I)]
    return found + ["a private name" for n in names if n.encode() in data.lower() or n.encode("utf-16-le") in data.lower()]


if __name__ == "__main__":
    names = (ROOT / "private_names.txt").read_text(encoding="utf-8").lower().split()
    files = sorted({f for pattern in TAKE for f in ROOT.glob(pattern) if f.is_file()})
    bad = [f"{f.relative_to(ROOT)}: {b}" for f in files for b in look(f.read_bytes(), names)]
    if bad:
        sys.exit("Nothing was copied. Private things found:\n  " + "\n  ".join(bad))
    for f in files:
        to = OUT / f.relative_to(ROOT)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, to)
    here = {f.relative_to(ROOT) for f in files}
    old = [str(f.relative_to(OUT)) for f in OUT.rglob("*") if f.is_file() and ".git" not in f.relative_to(OUT).parts and f.relative_to(OUT) not in here]
    print(f"{len(files)} files in {OUT}" + ("\nOnly there, look whether they can go: " + ", ".join(old) if old else ""))
