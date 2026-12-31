"""Starts the engine as its own process and passes its messages on. Cancel: first politely, after 3 seconds the whole process tree is ended."""
import json
import os
import subprocess
import tempfile
import threading

from PySide6.QtCore import QObject, QTimer, Signal

from .. import system


class Engine(QObject):
    event = Signal(dict)
    finished = Signal()
    _raw = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.proc, self.ended, self.cancelling, self.n = None, True, False, 0
        self._raw.connect(self._got)
        self.killer = QTimer(self, singleShot=True, interval=3000)
        self.killer.timeout.connect(self._kill)

    def busy(self):
        return self.proc is not None

    def start(self, job):
        if self.busy():
            return False
        fd, path = tempfile.mkstemp(suffix=".json", prefix="job_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(job, f)
        self.ended, self.cancelling, self.n, self.errors = False, False, self.n + 1, []
        try:
            self.proc = subprocess.Popen(system.worker_command(path), cwd=system.worker_folder(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=system.NO_WINDOW,
                                         text=True, encoding="utf-8", errors="replace", bufsize=1, env={**os.environ, "PYTHONUTF8": "1"})
        except OSError as e:
            os.remove(path)
            self.ended = True
            self.event.emit({"event": "end", "state": "error", "code": "crash", "text": f"The engine did not start: {e}"})
            self.finished.emit()
            return True
        threading.Thread(target=self._read, args=(self.proc, self.n, path), daemon=True).start()
        threading.Thread(target=lambda p=self.proc, e=self.errors: e.extend(p.stderr.read()[-1500:].splitlines()), daemon=True).start()
        return True

    def _read(self, proc, n, path):
        for text in proc.stdout:
            self._raw.emit(n, text)
        proc.wait()
        try:
            os.remove(path)
        except OSError:
            pass
        self._raw.emit(n, "")

    def _got(self, n, text):
        if n != self.n:
            return
        if text:
            try:
                e = json.loads(text)
            except ValueError:
                e = {"event": "log", "text": text.rstrip()}
            if e.get("event") == "end":
                self.ended = True
            self.event.emit(e)
            return
        self.killer.stop()
        if not self.ended:
            self.ended = True
            self.event.emit({"event": "end", "state": "cancelled" if self.cancelling else "error", "code": "" if self.cancelling else "crash",
                             "text": "Stopped by you." if self.cancelling else "The engine closed by itself. " + " ".join(self.errors[-2:])})
        self.proc = None
        self.finished.emit()

    def send(self, word):
        if self.proc:
            try:
                self.proc.stdin.write(word + "\n")
                self.proc.stdin.flush()
            except OSError:
                pass

    def cancel(self):
        if self.proc and not self.cancelling:
            self.cancelling = True
            self.send("cancel")
            self.killer.start()

    def _kill(self):
        if self.proc and self.proc.poll() is None:
            system.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)])

    def quit(self):
        self.cancelling = True
        self._kill()