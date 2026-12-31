"""Gives every tap, swipe, search and wait of the bot a name of its own, so the player can change it (used by build_core.py).

A call like  tap(D_BLANK, 1)  inside a function becomes  _act("ranked2.tap_blank", tap, D_BLANK, 1).  Without edits _act just makes the
call. The names are made from what the call does (its words, the name of its spot), not from its line, so they stay the same when bot.py
changes elsewhere. The list for the editor goes to crow/engine/actions.json."""
import ast
import re

from labels import FEATURES, FUNCTIONS, LABELS, PARTS

# what is wrapped, and its kind in the editor. Their own insides stay as they are.
KINDS = {"tap": "tap", "_press": "tap", "_tap_line": "found", "_tap_text": "text", "_key_back": "back", "_dismiss": "close", "_close_reward": "close", "_open": "open",
         "run_cycle": "routine", "HeroTapper": "heroes", "_skip_asap": "skip", "_try_skip": "skip", "_home_icon": "icon", "_tab": "tab", "_spot_icon": "spoticon",
         "_press_free": "free", "_claim_golds": "claim", "_claim_chests": "chests", "_claim_plain": "chests", "_page_treasures": "chests", "close_offer_popup": "offer"}
INSIDE = set(KINDS) | {"_tap_fuzzy", "_settle", "_read", "_act", "app_stop", "app_start", "app_select_config", "mode_tap", "mode_diag", "mode_touches", "_page_scan"}
STOP = {"go_home", "daily", "_daily_steps"}         # not followed when the actions of a feature are listed: they have their own entry


def slug(text):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(text).lower())).strip("_")[:32]


def short(fn):
    return re.sub(r"^(_+|daily_|mode_)", "", re.sub(r"^_+", "", fn)) or fn


class Opener:
    def __init__(self, source, names):
        self.s, self.names = source, names          # names: the globals of the engine, to work out constant spots
        self.tree = ast.parse(source)
        self.lines = source.split("\n")
        self.starts, at = [], 0
        for l in self.lines:
            self.starts.append(at)
            at += len(l.encode("utf-8")) + 1
        self.raw = source.encode("utf-8")
        self.functions = {n.name: n for n in self.tree.body if isinstance(n, ast.FunctionDef)}
        self.tables = {t.id: n.value for n in self.tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        self.actions, self.cuts = {}, []

    def at(self, line, col):
        return self.starts[line - 1] + col

    def value(self, node):
        """What a constant expression is worth, or None when it depends on the screen."""
        try:
            return eval(compile(ast.Expression(node), "x", "eval"), {"__builtins__": {}}, self.names)
        except Exception:
            return None

    def point(self, node):
        v = self.value(node) if node is not None else None
        return [int(v[0]), int(v[1])] if isinstance(v, tuple) and len(v) == 2 and all(isinstance(n, (int, float)) for n in v) else None

    # ---- one function
    def words(self, fn, node):
        """The words a found button was looked up by: from the call that filled the variable, the nearest one above."""
        name = next((n.id for n in ast.walk(node) if isinstance(n, ast.Name) and n.id not in self.names), None)
        best = None
        for n in ast.walk(fn):
            pairs = []
            if isinstance(n, ast.Assign):
                pairs = [(t, n.value) for t in n.targets]
            elif isinstance(n, ast.NamedExpr):
                pairs = [(n.target, n.value)]
            for t, v in pairs:
                if n.lineno > node.lineno or not any(isinstance(x, ast.Name) and x.id == name for x in ast.walk(t)):
                    continue
                got = [c.args[1 if c.func.id == "_find" else 0].value for c in ast.walk(v) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in ("_find", "_wait_text")
                       and len(c.args) > (c.func.id == "_find") and isinstance(c.args[1 if c.func.id == "_find" else 0], ast.Constant)]
                if got and (best is None or n.lineno >= best[0]):
                    best = (n.lineno, list(dict.fromkeys(got)))
        return best[1] if best else []

    def comment(self, node):
        l = self.lines[node.end_lineno - 1]
        m = re.search(r"#\s*(.+)$", l[len(l.encode("utf-8")[:node.end_col_offset].decode("utf-8")):])
        return m.group(1).strip() if m else ""

    def describe(self, fn, c, name):
        """(id part, entry) of one call."""
        args, kw = c.args, {k.arg: k.value for k in c.keywords}
        const = lambda n: n.value if isinstance(n, ast.Constant) else None
        num = lambda n: self.value(n) if n is not None and isinstance(self.value(n), (int, float)) else None
        e = {"kind": KINDS.get(name, ""), "note": self.comment(c)}
        first = args[0] if args else None
        named = first.id if isinstance(first, ast.Name) and first.id in self.names else first.value.id if isinstance(first, ast.Subscript) and isinstance(first.value, ast.Name) and first.value.id in self.names else ""
        if name == "tap":
            e["wait"] = num(args[1]) if len(args) > 1 else num(kw.get("wait")) if "wait" in kw else 1.5
            e["spot"] = self.point(first)
            if e["spot"] is None and isinstance(first, ast.IfExp):
                e["fallback"] = self.point(first.orelse)
            words = [] if e["spot"] else self.words(fn, first)
            part = named or ("{}_{}".format(*e["spot"]) if e["spot"] else words[0] if words else "found")
            if words:
                e["words"] = words
            if not e["spot"]:
                e["kind"] = "found"
            return "tap_" + slug(part), e
        if name == "_press":
            named = next((n.id for n in ast.walk(first) if isinstance(n, ast.Name) and n.id in self.names and isinstance(self.names[n.id], tuple)), "")
            e["spot"] = list(self.names[named]) if named else None
            return "press_" + slug(named or "spot"), e
        if name == "_tap_line":
            e["wait"] = num(kw["wait"]) if "wait" in kw else num(args[2]) if len(args) > 2 else 1.2
            e["words"] = self.words(fn, first)
            return "press_" + slug(e["words"][0] if e["words"] else "found"), e
        if name in ("_tap_text", "_home_icon", "_tab"):
            words = [const(a) for a in args if const(a) and isinstance(const(a), str)]
            e["words"] = words[:1] if name == "_tap_text" else words
            if name == "_tap_text":
                e["wait"] = num(kw["wait"]) if "wait" in kw else 1.2
            return {"_tap_text": "press_", "_home_icon": "icon_", "_tab": "tab_"}[name] + slug(words[0] if words else "text"), e
        if name == "_open":
            e["spot"], e["words"] = self.point(first), [const(args[1])] if len(args) > 1 and const(args[1]) else []
            e["wait"] = num(kw["wait"]) if "wait" in kw else num(args[3]) if len(args) > 3 else 1.5
            return "open_" + slug(named or (e["words"] or ["page"])[0]), e
        if name == "_key_back":
            e["wait"] = num(first) if first is not None else 1.2
            return "back", e
        if name == "_skip_asap":
            e["spot"] = self.point(first)
            return "skip", e
        if name == "_spot_icon":
            e["spot"], e["words"] = self.point(args[1]), [const(first)] if const(first) else []
            return "icon_" + slug(const(first) or "spot"), e
        if name == "_claim_golds":
            w = const(args[1]) if len(args) > 1 else const(kw.get("word"))
            e["words"] = [w or "Claim"]
            return "claim_" + slug(w or "golds"), e
        if name == "HeroTapper":
            e["points"] = [list(p) for p in self.value(first) or ()]
            return "heroes", e
        if name == "run_cycle":
            return "routine_" + slug(named and next((n.id for n in ast.walk(first) if isinstance(n, ast.Name) and n.id.endswith("CONFIG")), "") or
                                     next((n.id for n in ast.walk(first) if isinstance(n, ast.Name) and n.id.endswith("CONFIG")), "own")), e
        return {"_dismiss": "close_reward", "_close_reward": "close_reward", "_try_skip": "skip", "_press_free": "free", "_claim_chests": "treasures", "_claim_plain": "treasures",
                "_page_treasures": "treasures", "close_offer_popup": "close_offer"}[name], e

    def swipe(self, c):
        """adb("shell", "input", "swipe", *map(str, _sc(a, b) + _sc(c, d)), "300")"""
        text = ast.unparse(c)
        n = [[int(x) for x in m] for m in re.findall(r"_sc\((\d+), (\d+)\)", text)]
        ms = re.search(r"'(\d+)'\)$", text)
        return {"kind": "swipe", "note": self.comment(c), "spot": n[0] if len(n) == 2 else None, "to": n[1] if len(n) == 2 else None, "ms": int(ms.group(1)) if ms else None}

    def wrap(self, fn):
        found = []
        for c in ast.walk(fn):
            if not isinstance(c, ast.Call):
                continue
            f = c.func
            if isinstance(f, ast.Name) and f.id in KINDS:
                part, e = self.describe(fn, c, f.id)
            elif isinstance(f, ast.Name) and f.id == "adb" and len(c.args) > 2 and [getattr(a, "value", 0) for a in c.args[:3]] == ["shell", "input", "swipe"]:
                part, e = "swipe", self.swipe(c)
            elif not re.match(r"mode_|go_home|_daily_steps|wait_for_beast|_icon_badge|_wait_fight|_claim_rankings", fn.name) and ast.unparse(f) == "time.sleep" and isinstance(c.args[0], ast.Constant) and c.args[0].value >= 1:
                part, e = "wait", {"kind": "wait", "wait": c.args[0].value, "note": self.comment(c)}
            else:
                continue
            found.append((self.at(c.lineno, c.col_offset), c, ast.unparse(f), part, e))
        found.sort(key=lambda x: x[0])
        used, out = {}, []
        for at, c, f, part, e in found:
            used[part] = used.get(part, 0) + 1
            id_ = f"{short(fn.name)}.{part}" + (f"_{used[part]}" if used[part] > 1 else "")
            if id_ in self.actions:
                raise SystemExit(f"two actions are called {id_}")
            self.actions[id_] = {k: v for k, v in e.items() if v not in (None, "", [])}
            self.actions[id_].update(function=fn.name, call=f)
            end = self.raw.index(b"(", at + len(f.encode()))
            self.cuts.append((at, end + 1, f'_act("{id_}", {f}' + (", " if c.args or c.keywords else "")))
            out.append((at, id_))
        return out

    # ---- everything
    def run(self):
        calls = {}
        for name, fn in self.functions.items():
            mine = [] if name in INSIDE else self.wrap(fn)
            for n in ast.walk(fn):                  # other functions used here, also through a table like TASK_ROUTES
                if not isinstance(n, ast.Name):
                    continue
                if n.id in self.functions and n.id != name:
                    mine.append((self.at(n.lineno, n.col_offset), ("go", n.id)))
                elif n.id in self.tables:
                    mine += [(self.at(n.lineno, n.col_offset), ("go", x.id)) for x in ast.walk(self.tables[n.id]) if isinstance(x, ast.Name) and x.id in self.functions]
            calls[name] = [x for _, x in sorted(mine, key=lambda x: x[0])]
        lines = [n for n, f in self.functions.items() if n not in INSIDE and len(f.body) > 1 and all(isinstance(b, ast.Expr) and isinstance(b.value, ast.Call) and isinstance(b.value.func, ast.Name) for b in f.body)
                 and sum(isinstance(x, str) for x in calls[n]) > 1]
        raw = self.raw
        for a, b, new in sorted(self.cuts, reverse=True):
            raw = raw[:a] + new.encode("utf-8") + raw[b:]

        def follow(fn, seen):
            seen.add(fn)
            out, more = [], []
            for x in calls[fn]:
                if isinstance(x, str):
                    out.append(x)
                elif x[1] not in seen and x[1] not in INSIDE and x[1] not in STOP:
                    if out:
                        more.append([fn, out])
                        out = []
                    more += follow(x[1], seen)
            return more + ([[fn, out]] if out else [])
        source, orders = self.straight(raw.decode("utf-8"), lines)
        features = {}
        for key, (root, title, where) in FEATURES.items():
            groups = []
            for fn, ids in follow(root, set()) if isinstance(root, str) else [g for r in root for g in follow(r, set())]:
                old = next((g for g in groups if g[0] == fn), None)
                if old:
                    old[1] += ids
                else:
                    groups.append([fn, list(ids)])
            features[key] = {"title": title, "group": where, "parts": groups}
        for id_, a in self.actions.items():
            a["label"] = LABELS.get(id_) or PARTS.get(id_.split(".")[1]) or automatic(a)
            a["features"] = [k for k, f in features.items() if any(id_ in ids for _, ids in f["parts"])]
        titles = {fn: FUNCTIONS.get(fn, "") for f in features.values() for fn, _ in f["parts"]}
        unknown = [i for i in LABELS if i not in self.actions]
        return source, {"features": features, "functions": titles, "orders": orders, "actions": self.actions}, unknown

    @staticmethod
    def straight(source, names):
        """Functions that are one plain line of calls get an order the player can change. What is not an action stays in front of the
        action it stood before."""
        orders = {}
        for f in reversed([n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name in names]):
            steps, wait = [], []
            for b in f.body:
                wait.append(ast.unparse(b.value))
                if b.value.func.id == "_act":
                    steps.append((b.value.args[0].value, wait))
                    wait = []
            if wait:
                steps[-1][1].extend(wait)
            body = "\n".join(f'        ("{i}", lambda: ({", ".join(w)},)),' for i, w in steps)
            l = source.split("\n")
            l[f.body[0].lineno - 1:f.end_lineno] = [f'    H.order("{f.name}", (', body, "    ))"]
            source = "\n".join(l)
            orders[f.name] = [i for i, _ in steps]
        return source, orders


def automatic(a):
    """A label from what is known about the call."""
    w = a.get("words") or []
    name = " / ".join(f"\"{x}\"" for x in w[:2])
    k = a["kind"]
    if k in ("text", "found") and w:
        return f"Press {name}"
    return {"text": "Press the words it looks for", "found": "Press the button it found", "tap": "Tap a fixed spot", "back": "Press Back", "close": "Close the reward window, if there is one", "open": f"Open the page with {name}" if w else "Open the page",
            "routine": "Play a tap routine once", "heroes": "Tap the 5 heroes during the fight", "skip": "Press Skip as soon as it shows", "icon": f"Tap the icon {name} on the village",
            "tab": f"Open the tab {name}" if w else "Open the tab", "spoticon": f"Tap the icon {name} on the village", "free": "Press the free buttons",
            "claim": f"Press every gold {name} button", "chests": "Tap the treasures and chests that can be claimed", "offer": "Close the special offer, if it shows",
            "swipe": "Swipe", "wait": "Wait"}[k]
