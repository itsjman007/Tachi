"""From ticks to a run, and from the engine's messages to a result. No window code."""
import time

from . import catalog

SINGLE = [k for k in catalog.STEPS if k in ("signin", "friends", "village", "ninjawar", "dispatch", "recruit", "exam", "renegade", "wind", "assault", "market", "ranked", "gear", "modes", "story", "tower",
                                            "event", "trials", "tasks", "badges", "carnival")]


def daily_parts(account, steps, routines=()):
    """The parts of a daily run: the steps in the player's order, their own events that belong to it, and what comes after."""
    order = account["order"] + SINGLE
    steps = [s for s in order if s in steps]
    parts = [{"mode": "daily", "args": steps}] if steps else []
    parts += [routine_part(r, home=True) for r in routines if r.get("daily") and r.get("from_home") and r["targets"]]
    if parts and account["play"]["after"] == "tower":
        parts.append({"mode": "to_tower"})
    return parts


def routine_part(r, home=False):
    return {"mode": "routine", "name": r["name"], "repeats": r.get("repeats", 1), "minutes": r.get("minutes", 0), "speed": r.get("speed", 100), "home": home}


def minutes(steps):
    return sum(catalog.MINUTES.get(s, 2) for s in steps)


def about(mins):
    if mins < 1:
        return "under 1 min"
    return f"about {round(mins)} min" if mins < 90 else f"about {mins / 60:.1f} h"


def title(part):
    if part["mode"] == "routine":
        return part["name"]
    if part["mode"] == "to_tower":
        return "Cultivation Tower"
    return next((f["title"] for k, f in catalog.LOOP_MODES + catalog.TOOL_MODES if k == part["mode"]), part["mode"])


class Run:
    """Follows one run. rows: [{key, title, state, missed, seconds}], state: waiting, running, done, missed, failed, passed."""

    def __init__(self, parts, now=time.time):
        self.now, self.parts, self.begun, self.ended = now, parts, now(), None
        self.rows, self.log = [], []
        self.state, self.code, self.text = "running", "", "Connecting to MuMu"
        self.gems = self.gold = 0
        self.balance, self.paused, self.part = None, False, -1
        for i, p in enumerate(parts):
            if p["mode"] in ("daily", "all"):
                for s in (p.get("args") or catalog.MINUTES):
                    self.rows.append(self._row(s, catalog.STEPS[s]["title"] if s in catalog.STEPS else s, i))
            if p["mode"] != "daily":
                self.rows.append(self._row(p["mode"], "Story and Cultivation Tower" if p["mode"] == "all" else title(p), i))

    @staticmethod
    def _row(key, name, part):
        return {"key": key, "title": name, "part": part, "state": "waiting", "missed": [], "seconds": None}

    def feed(self, e):
        kind = e["event"]
        if kind == "log":
            self.log.append(e["text"])
        elif kind == "opening":
            self.text = e["text"]
        elif kind == "part":
            self._finish_part()
            self.part = e["index"]
            if self.parts[self.part]["mode"] != "daily":
                if self.parts[self.part]["mode"] != "all":
                    self._own_row()["state"] = "running"
                self.text = title(self.parts[self.part])
        elif kind == "step":
            row = next((r for r in self.rows if r["key"] == e["name"] and r["part"] == self.part), None)
            if row:
                if e["state"] == "started":
                    row["state"], self.text = "running", row["title"]
                else:
                    row.update(state="missed" if e["state"] == "done" and e.get("missed") else e["state"], missed=e.get("missed", []), seconds=e.get("seconds"))
                    if self.parts[self.part]["mode"] == "all" and not any(r["state"] in ("waiting", "running") for r in self.rows[:-1]):
                        self.rows[-1]["state"], self.text = "running", "Story and Cultivation Tower"
        elif kind == "round":
            self.text = f"Round {e['n']}" + (f" of {e['of']}" if e["of"] else "")
        elif kind == "spent" and e["money"] == "gold":
            self.gold += e["amount"]
        elif kind == "spent":
            self.gems += e["amount"]
            self.balance = None if self.balance is None else self.balance - e["amount"]
        elif kind == "balance":
            self.balance, self.gems = e["gems"], e["spent"]
        elif kind in ("paused", "resumed"):
            self.paused = kind == "paused"
        elif kind == "end":
            self.ended, self.state, self.code = self.now(), e["state"], e["code"]
            self.text = e["text"]
            if self.state == "done":
                self._finish_part()
            for r in self.rows:
                if r["state"] == "running":
                    r["state"] = "failed" if self.state == "error" else "passed"
                    r["missed"] = r["missed"] or [self.text or "Stopped before it was finished."]
                elif r["state"] == "waiting":
                    r["missed"] = ["Not started."]

    def _own_row(self):
        return next(r for r in self.rows if r["part"] == self.part and (r["key"] == self.parts[self.part]["mode"]))

    def _finish_part(self):
        if self.part >= 0 and self.parts[self.part]["mode"] != "daily":
            r = self._own_row()
            if r["state"] in ("running", "waiting"):
                r["state"] = "done"

    def seconds(self):
        return (self.ended or self.now()) - self.begun

    def progress(self):
        return sum(r["state"] not in ("waiting", "running") for r in self.rows), len(self.rows)

    def again(self):
        """The daily parts worth another try: failed, not started, or something missed."""
        return [r["key"] for r in self.rows if r["key"] in catalog.STEPS and self.parts[r["part"]]["mode"] in ("daily", "all") and r["state"] in ("failed", "missed", "waiting", "passed")]

    def missed(self):
        """What the player should look at: ["Part: what"]."""
        return [f"{r['title']}: {m}" for r in self.rows for m in r["missed"]]

    def alert(self):
        """(title, text) for the message at the end."""
        left = self.missed()
        if self.state == "error":
            t, h = catalog.error(self.code, self.text)
            return t, h + (f"\n\nNot finished:\n- " + "\n- ".join(left[:8]) if left else "")
        if self.state == "cancelled":
            return "Stopped", "You stopped the run."
        if left:
            return f"Finished, {len(left)} thing{'s' * (len(left) > 1)} to do by hand", "- " + "\n- ".join(left[:8]) + (f"\n...and {len(left) - 8} more" if len(left) > 8 else "")
        return "All done", "Nothing was missed."


def clock(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m // 60}:{m % 60:02d}:{s:02d}" if m >= 60 else f"{m}:{s:02d}"