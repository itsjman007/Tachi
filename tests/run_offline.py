"""Plays all offline checks (saved pictures, simulated screens; no game needed) on bot.py AND on the app's engine and compares.

    python tests/run_offline.py            both, must give the same answers
    python tests/run_offline.py --engine   the engine only"""
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SETS = [("testy", []), ("tests", ["logic"]), ("tests", ["ocr"]), ("testr", ["logic"]), ("testr", ["ocr"]), ("testq", ["logic"]), ("testq", ["ocr"]),
        ("testo", []), ("testm", ["game"]), ("testl", []), ("testp", ["logic"])]


def play(bot):
    """{check name: PASS or FAIL}, and the failures with their details."""
    jobs = []
    for name, part in SETS:
        out = open(HERE / f"out_{name}_{'_'.join(part)}.txt", "w+", encoding="utf-8")
        jobs.append((name, part, out, subprocess.Popen([sys.executable, "-X", "utf8", str(HERE / "offline" / f"{name}.py"), str(bot), *part], stdout=out, stderr=subprocess.STDOUT)))
    got, bad = {}, []
    for name, part, out, proc in jobs:
        try:
            proc.wait(170)
        except subprocess.TimeoutExpired:
            proc.kill()
            bad.append(f"{name} {part}: took too long")
        out.seek(0)
        text = out.read()
        out.close()
        lines = text.splitlines()
        if not any(l.startswith("FAILED:") for l in lines):
            bad.append(f"{name} {part}: broke off: {text[-600:]}")
        for i, l in enumerate(lines):
            if l[:5] in ("PASS ", "FAIL "):
                if "money checks identical" in l:          # the engine knows more currencies on purpose: tests/test_money.py
                    continue
                key = f"{name} {' '.join(part)} | {l[5:].split(' {')[0].split(' [')[0].split(' (')[0][:90].strip()}"
                while key in got:
                    key += "'"
                got[key] = l[:4]
                if l.startswith("FAIL"):
                    bad.append(f"{name} {' '.join(part)}: {l[:500]}")
    return got, bad


if __name__ == "__main__":
    t0 = time.time()
    new, bad = play(ROOT / "crow" / "engine" / "core.py")
    print(f"engine: {sum(v == 'PASS' for v in new.values())} of {len(new)} passed")
    print("\n".join("  " + b for b in bad))
    ok = not bad
    if "--engine" not in sys.argv:
        key = hashlib.sha256(b"".join(p.read_bytes() for p in [ROOT.parent / "bot.py", *sorted((HERE / "offline").rglob("*.py")), *sorted(HERE.rglob("*.png"))])).hexdigest()
        saved = HERE / "out_bot.json"               # bot.py's answers only change when it, a check or a picture changes
        data = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
        old, old_bad = data["answers"] if data.get("key") == key else play(ROOT.parent / "bot.py")
        saved.write_text(json.dumps({"key": key, "answers": [old, old_bad]}), encoding="utf-8")
        print(f"bot.py: {sum(v == 'PASS' for v in old.values())} of {len(old)} passed")
        print("\n".join("  " + b for b in old_bad))
        diff = {k for k in set(old) | set(new) if old.get(k) != new.get(k)}
        print(f"different answers: {len(diff)}")
        print("\n".join(f"  {k}: bot.py {old.get(k)}, engine {new.get(k)}" for k in sorted(diff)))
        ok = ok and not diff
    print(f"{'OK' if ok else 'NOT OK'} in {time.time() - t0:.0f} s")
    sys.exit(not ok)
