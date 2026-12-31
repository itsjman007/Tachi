"""Messages: Windows toast through the tray icon, and optionally the phone through the free ntfy app. Work in the background."""
import json
import re
import secrets
import threading
import urllib.request

from PySide6.QtCore import QObject, Signal

from .. import APP_NAME

NTFY = "https://ntfy.sh"


def new_topic():
    """Long and random: whoever knows the topic can read the messages."""
    return f"{APP_NAME.lower()}-{secrets.token_urlsafe(12).replace('_', 'a').replace('-', 'b')}"


def send_phone(topic, title, text, timeout=10):
    """"" or what went wrong."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", topic):
        return "The topic has to be 8 to 64 letters or numbers."
    data = json.dumps({"topic": topic, "title": title, "message": text[:3000] or title}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(NTFY, data, {"Content-Type": "application/json"}), timeout=timeout) as r:
            return "" if r.status == 200 else f"ntfy answered {r.status}."
    except (OSError, ValueError) as e:
        return f"The message could not be sent. Check your internet connection. ({e})"


class Background(QObject):
    """Runs a function outside the window's thread and gives the answer back in it."""
    answer = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.answer.connect(lambda then, value: then(value))

    def run(self, work, then=lambda _: None):
        def go():
            try:
                value = work()
            except Exception as e:                  # shown by "then"; a background check must never close the app
                value = e
            try:
                self.answer.emit(then, value)
            except RuntimeError:                    # the app is closing
                pass
        threading.Thread(target=go, daemon=True).start()
