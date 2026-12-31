"""Makes dist/<name>/ and installer/<name> Setup.exe. Run it with .venv\\Scripts\\python.exe tools/build.py  (--no-installer: just the exe)"""
import glob
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
from crow import APP_ID, APP_NAME, AUTHOR, GUID, VERSION


def pictures():
    """The picture on the first page of the installer: icon, name, tagline with the leaf."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    from PySide6.QtGui import QPixmap, QRegion
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])
    from crow.ui import art, theme
    from crow.ui.parts import Tagline
    theme.apply(app, "light")
    os.makedirs("build", exist_ok=True)
    big = QImage(328, 628, QImage.Format_RGB32)
    big.fill(QColor("#F5F4F2"))
    q = QPainter(big)
    q.scale(2, 2)
    q.drawPixmap(50, 60, art.logo(64))
    f = QFont("Segoe UI", weight=QFont.Bold)
    f.setPixelSize(27)
    q.setFont(f)
    q.setPen(QColor("#1C1B1A"))
    q.drawText(0, 132, 164, 40, Qt.AlignCenter, APP_NAME)
    t = Tagline(8.5)
    t.setAttribute(Qt.WA_TranslucentBackground)
    t.setStyleSheet("background: transparent")
    q.end()
    p = QPixmap(t.size() * 4)                       # drawn four times as large and then made smaller, so the letters are smooth
    p.setDevicePixelRatio(4)
    p.fill(Qt.transparent)
    t.render(p, QPoint(), QRegion(), QWidget.DrawChildren)
    q = QPainter(big)
    k = min(300 / t.wide, 2)
    p = p.scaled(round(t.width() * k), round(t.height() * k), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p.setDevicePixelRatio(1)
    q.drawPixmap(round((328 - t.wide * k) / 2), 352, p)
    q.end()
    big.save("build/wizard.bmp")
    small = QImage(110, 110, QImage.Format_RGB32)
    small.fill(QColor("white"))
    q = QPainter(small)
    q.scale(2, 2)
    q.drawPixmap(4, 4, art.logo(47))
    q.end()
    small.save("build/wizard_small.bmp")


def run(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        sys.exit("\n".join((r.stdout + r.stderr).splitlines()[-25:]))


pictures()
run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", "dist", "--workpath", "build", "packaging/app.spec")
print("exe:", os.path.abspath(f"dist/{APP_NAME}/{APP_NAME}.exe"))
if "--no-installer" not in sys.argv:
    iscc = next((p for d in (os.environ["LOCALAPPDATA"] + r"\Programs", r"C:\Program Files (x86)", r"C:\Program Files") for p in glob.glob(d + r"\Inno Setup*\ISCC.exe")), None)
    if not iscc:
        sys.exit("Inno Setup is not installed: winget install JRSoftware.InnoSetup")
    guid = "{{" + GUID + "}"
    run(iscc, "/Q", f"/DAppName={APP_NAME}", f"/DAppVersion={VERSION}", f"/DPublisher={AUTHOR}", f"/DAppGuid={guid}", f"/DAppId={APP_ID}", "packaging/setup.iss")
    setup = f"installer/{APP_ID}-Setup-{VERSION}.exe"       # crow/updates.py looks for exactly this name in a release
    with open(setup, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    with open("installer/checksums.txt", "w", encoding="ascii", newline="\n") as f:
        f.write(f"{sha}  {os.path.basename(setup)}\n")
    print("installer:", os.path.abspath(setup), "\nSHA-256:", sha)