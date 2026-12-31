"""Settings: every choice as a control. Changes are saved at once."""
import copy
import json
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QInputDialog, QLineEdit, QListWidget, QStackedWidget, QWidget

from .. import VERSION, settings, system
from ..engine import edits
from . import alerts, theme
from .parts import OrderEdit, TimeBox, ask, button, card, column, combo, empty, label, line, number, scroll, tell, zone_box

NEEDS = {                                           # greyed out while these are off: {field: (other field, value)}
    "gem_limit": ("limit_on", True), "market_gems": ("gems_market", True), "lovebird_price": ("gems_lovebird", True), "quickauto_gems": ("gems_quickauto", True),
    "boss_1_mine": ("boss_manual", True), "boss_2_mine": ("boss_manual", True), "boss_1_time": ("boss_manual", False), "boss_2_time": ("boss_manual", False),
    "boss_zone": ("boss_manual", False), "boss_early": ("boss_manual", False), "schedule_time": ("schedule", True)}
SOON = {"Dailies": "Coming soon: choosing the ninja for the gear task (now Sasuke), the Tailed Beast (now Bubble Technique) and the Great Ninja War mine (now Ninja Corps)."}


class Options(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName("page")
        self.menu, self.stack = QListWidget(), QStackedWidget()
        self.menu.setObjectName("card")
        self.menu.setFixedWidth(200)
        self.menu.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.saved = label("", "good", wrap=False)
        column(line(label("Settings", "h1", wrap=False), None, self.saved, edge=(24, 20, 24, 8)), line(self.menu, self.stack, gap=8, edge=(24, 8, 0, 0)), gap=0, parent=self)

    def refresh(self):
        at = max(self.menu.currentRow(), 0)
        self.play = self.win.account()["play"]
        self.menu.blockSignals(True)
        self.menu.clear()
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        self.boxes = {}
        pages = [("Profiles", self.profiles)] + [(g, lambda g=g: self.group(g)) for g in settings.FIELDS] + [("Alerts", self.alerts), ("App and MuMu", self.app), ("Accounts", self.accounts)]
        for name, make in pages:
            self.menu.addItem(name)
            self.menu.item(self.menu.count() - 1).setSizeHint(QSize(0, 34))
            self.stack.addWidget(make())
        self.menu.setCurrentRow(at)
        self.stack.setCurrentIndex(at)
        self.menu.blockSignals(False)
        self.dim()

    def open(self, name):
        for i in range(self.menu.count()):
            if self.menu.item(i).text() == name:
                self.menu.setCurrentRow(i)

    # ---- the bot's choices
    def group(self, name):
        rows = []
        for key, f in settings.FIELDS[name].items():
            rows.append(self.field(key, f))
        if name in SOON:
            rows.append(label(SOON[name], "small"))
        return scroll(card(label(name, "h2"), *rows, gap=16), edge=(8, 0, 24, 24))

    def field(self, key, f):
        v, t = self.play[key], type(f)
        help_ = [label(f.help, "small")] if f.help else []
        if t is settings.Switch:
            w = QCheckBox(f.label)
            w.setChecked(v)
            w.toggled.connect(lambda on: self.set(key, on))
            out = column(w, *([line(help_[0], edge=(26, 0, 0, 0))] if help_ else []), gap=2)
        elif t is settings.Order:
            w = OrderEdit(f.options, v, f.low)
            w.changed.connect(lambda: self.set(key, w.value()))
            out = column(label(f.label, "strong"), *help_, w, gap=4)
        else:
            if t is settings.Num:
                w = number(f.low, f.high, v, f.unit, 180)
                w.valueChanged.connect(lambda n: self.set(key, n))
            elif t is settings.Choice:
                w = combo(f.options, v, 260)
                w.currentIndexChanged.connect(lambda _: self.set(key, w.currentData()))
            elif t is settings.Clock:
                w = TimeBox(v, f.empty)
                w.changed.connect(lambda: self.set(key, w.value()))
            else:
                w = zone_box(v, "Same as this PC" if f.empty else "")
                w.currentIndexChanged.connect(lambda _: w.currentData() is not None and self.set(key, w.currentData()))
            w.setAccessibleName(f.label)
            out = line(column(label(f.label), *help_, gap=2), w, gap=16)
            out.setAlignment(w, Qt.AlignTop)
        self.boxes[key] = w
        return out

    def set(self, key, value):
        if settings.ALL[key].ok(value) and self.play[key] != value:
            self.play[key] = value
            self.win.save()
            self.dim()
            self.saved.setText("Saved")
            if key in ("schedule", "open_game") and value:
                self.win.tell_schedule()

    def dim(self):
        for k, (other, value) in NEEDS.items():
            self.boxes[k].setEnabled(self.play[other] == value)

    # ---- profiles
    def profiles(self):
        rows = []
        for name, text in settings.PROFILES.items():
            rows.append(line(column(label(name, "strong"), label(text, "small"), gap=2), button("Use", lambda n=name: self.use(n, settings.profile(n)))))
        own = self.win.account()["profiles"]
        mine = [line(label(n, "strong"), button("Use", lambda n=n: self.use(n, own[n])), button("Delete", lambda n=n: self.drop(n), "link")) for n in own]
        return scroll(card(label("Ready-made", "h2"), label("A profile fills in all the other pages at once. You can change anything afterwards. Your click changes stay.", "small"), *rows, gap=16),
                      card(label("Your own", "h2"), *(mine or [label("Save the settings and click changes you have now under a name, to switch back to them later.", "muted")]),
                           line(button("Save as a profile", self.keep), button("Export to a file", self.export), button("Import from a file", self.bring), None), gap=12), edge=(8, 0, 24, 24))

    def use(self, name, play):
        clicks = play.get("edits") if isinstance(play.get("edits"), dict) else None     # only your own profiles and files have them
        play, bad = settings.clean(play)
        gems = [settings.ALL[k].label for k in settings.FIELDS["Gems and gold"] if k.startswith("gems_") and play[k]]
        limit = f"at most {play['gem_limit']:,} gems a day" if play["limit_on"] else "without a daily limit"
        text = (f"The bot may then spend gems on: {', '.join(gems)}, {limit}." if gems else "The bot will not spend any gems.") + " Your settings now are replaced. Time zone and boss times stay."
        if clicks is not None:
            text += f" Your click changes are replaced by the {len(clicks)} in this profile."
        if bad:
            text += "\n\nSome values were not usable: " + " ".join(bad[:4])
        if ask(self, f"Use \"{name}\"?", text, "Use it", danger=bool(gems)):
            old = self.win.account()["play"]
            self.win.account()["play"] = {**play, **{k: old[k] for k in settings.FIELDS["World boss and tower"] if k.startswith(("zone", "boss_"))}, "reset": old["reset"]}
            if clicks is not None:
                a = self.win.account()
                a["edits"], a["aside"] = edits.check(copy.deepcopy(clicks))
            self.win.save()
            self.refresh()
            self.saved.setText(f"{name} is in use")

    def keep(self):
        name, ok = QInputDialog.getText(self, "Save as a profile", "Name:")
        if ok and name.strip():
            self.win.account()["profiles"][name.strip()[:40]] = copy.deepcopy({**self.play, "edits": self.win.account()["edits"]})
            self.win.save()
            self.refresh()

    def drop(self, name):
        if ask(self, f"Delete the profile \"{name}\"?", "This cannot be undone.", "Delete", danger=True):
            del self.win.account()["profiles"][name]
            self.win.save()
            self.refresh()

    def export(self):
        name, _ = QFileDialog.getSaveFileName(self, "Export the settings", os.path.join(os.path.expanduser("~"), "Desktop", "my_profile.json"), "Settings (*.json)")
        if name:
            with open(name, "w", encoding="utf-8") as f:
                json.dump({"play": self.play, "order": self.win.account()["order"], "edits": self.win.account()["edits"]}, f, indent=1)
            self.saved.setText("Exported")

    def bring(self):
        name, _ = QFileDialog.getOpenFileName(self, "Import settings", "", "Settings (*.json)")
        if not name:
            return
        try:
            with open(name, encoding="utf-8") as f:
                data = json.load(f)
            assert isinstance(data["play"], dict)
        except (OSError, ValueError, KeyError, TypeError, AssertionError):
            tell(self, "This file does not fit", "It is not a settings file that was exported from this app.")
            return
        self.use(os.path.splitext(os.path.basename(name))[0], {**data["play"], **({"edits": data["edits"]} if isinstance(data.get("edits"), dict) else {})})

    # ---- alerts
    def alerts(self):
        d = self.win.data
        win = QCheckBox("Windows messages when the bot is stuck and when it is finished")
        win.setChecked(d["windows_alerts"])
        win.toggled.connect(lambda on: self.app_set("windows_alerts", on))
        phone = QCheckBox("Send them to my phone too")
        phone.setChecked(d["phone_alerts"])
        topic = QLineEdit(d["phone_topic"])
        topic.setReadOnly(True)
        topic.setPlaceholderText("Is made when you turn it on")
        said = label("", "small")

        def turn(on):
            if on and not d["phone_topic"]:
                d["phone_topic"] = alerts.new_topic()
                topic.setText(d["phone_topic"])
            self.app_set("phone_alerts", on)
            test.setEnabled(on)

        def done(bad):
            said.setText(str(bad) if bad else "Sent. It should be on your phone in a few seconds.")

        def try_it():
            said.setText("Sending")
            self.win.back.run(lambda: alerts.send_phone(d["phone_topic"], "Test", "Alerts work."), done)
        phone.toggled.connect(turn)
        test = button("Send a test", try_it)
        test.setEnabled(d["phone_alerts"])
        return scroll(card(label("On this PC", "h2"), win, label("They list what was skipped or not claimed, so you can do it by hand.", "small"), line(button("Show a test message", lambda: self.win.toast("Test", "Alerts work.")), None)),
                      card(label("On your phone", "h2"), label("Uses the free app ntfy (Android and iPhone). No account needed."), phone, line(label("Your topic", wrap=False), topic, test), said,
                           label("1.  Install ntfy from the app store.\n2.  In ntfy press + and type in your topic, exactly as it is written here.\n3.  Press Send a test.", "muted"),
                           label("Anyone who knows the topic can read the messages, so don't share it. They hold only the names of the parts and what was missed.", "small")), edge=(8, 0, 24, 24))

    def app_set(self, key, value):
        self.win.data[key] = value
        self.win.save()
        self.saved.setText("Saved")

    # ---- app and MuMu
    def app(self):
        d, a = self.win.data, self.win.account()
        look = combo({"system": "Same as Windows", "light": "Light", "dark": "Dark"}, d["theme"], 200)
        look.currentIndexChanged.connect(lambda _: self.win.set_theme(look.currentData()))
        langs = {}
        for f in sorted(os.listdir(os.path.join(system.HERE, "lang"))):
            with open(os.path.join(system.HERE, "lang", f), encoding="utf-8") as g:
                langs[f[:-5]] = json.load(g)["name"]
        lang = combo(langs, a["language"], 200)
        lang.currentIndexChanged.connect(lambda _: (a.update(language=lang.currentData()), self.win.save()))
        self.players = combo({a["device"]: a["device"]}, a["device"], 260)
        self.players.currentIndexChanged.connect(self.pick_player)
        self.found = label(d["adb"] or system.find_adb() or "MuMu was not found on this PC.", "small")
        check = QCheckBox("Look for a new version when the app starts")
        check.setChecked(d["check_updates"])
        check.toggled.connect(lambda on: self.app_set("check_updates", on))
        return scroll(card(label("Look", "h2"), line(label("Colours"), look)),
                      card(label("MuMu", "h2"), line(label("Player for this account"), self.players, button("Find players", self.find)), line(column(label("adb.exe, the part of MuMu the bot talks to"), self.found, gap=2), button("Choose", self.choose)),
                           line(button("Check everything again", self.win.wizard), None)),
                      card(label("Language of the game", "h2"), line(label("English only for now. More languages can be added later."), lang)),
                      card(label("New versions", "h2"), check, line(button("Check for updates", lambda: self.win.look_for_update(True)), label(f"You have version {VERSION}.", "small"))), edge=(8, 0, 24, 24))

    def find(self):
        self.found.setText("Looking for players")
        self.win.back.run(lambda: system.players(self.win.adb()), self.show_players)

    def show_players(self, got):
        got = got if isinstance(got, list) else []
        self.found.setText(self.win.adb() or "MuMu was not found on this PC.")
        now = self.win.account()["device"]
        self.players.blockSignals(True)
        self.players.clear()
        for p in got or [{"name": "No player found, is MuMu open?", "device": now, "index": "0", "started": True}]:
            self.players.addItem(f"{p['name']} ({p['device']})" + ("" if p["started"] else ", off"), p["device"])
            self.players.setItemData(self.players.count() - 1, p["index"], Qt.UserRole + 1)
        self.players.setCurrentIndex(max(self.players.findData(now), 0))
        self.players.blockSignals(False)
        self.pick_player()

    def pick_player(self, *_):
        if self.players.currentData():
            self.win.account().update(device=self.players.currentData(), player=self.players.currentData(Qt.UserRole + 1) or self.win.account()["player"])
            self.win.save()

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose MuMu's adb.exe", "C:\\Program Files", "adb.exe (adb.exe)")
        if name:
            self.app_set("adb", os.path.normpath(name))
            self.found.setText(os.path.normpath(name))

    # ---- accounts
    def accounts(self):
        d, rows = self.win.data, []
        for a in d["accounts"]:
            now = a["id"] == d["current"]
            rows.append(line(column(label(a["name"] + ("  (in use)" if now else ""), "strong"), label("MuMu player " + a["device"], "small"), gap=2), *([] if now else [button("Use", lambda a=a: self.win.use_account(a["id"]))]),
                             button("Rename", lambda a=a: self.rename(a), "link"), *([button("Delete", lambda a=a: self.delete(a), "link")] if len(d["accounts"]) > 1 else [])))
        return scroll(card(label("Accounts", "h2"), label("Each account has its own ticks, settings, gem limit and MuMu player. Choose one on the left before you press Run.", "small"), *rows,
                           line(button("Add an account", self.add), None), label("A new account starts without spending gems. Choose its MuMu player under App and MuMu.", "small"), gap=16), edge=(8, 0, 24, 24))

    def add(self):
        name, ok = QInputDialog.getText(self, "Add an account", "Name:")
        if ok and name.strip():
            a = settings.new_account(name.strip()[:40])
            self.win.data["accounts"].append(a)
            self.win.use_account(a["id"])

    def rename(self, a):
        name, ok = QInputDialog.getText(self, "Rename", "Name:", text=a["name"])
        if ok and name.strip():
            a["name"] = name.strip()[:40]
            self.win.save()
            self.win.refresh()

    def delete(self, a):
        if ask(self, f"Delete \"{a['name']}\"?", "Only its settings in this app are deleted. The game is not touched.", "Delete", danger=True):
            self.win.data["accounts"].remove(a)
            self.win.use_account(self.win.data["accounts"][0]["id"])