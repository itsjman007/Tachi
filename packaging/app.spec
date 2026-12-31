# PyInstaller: one folder with the window (Tachi.exe) and the engine (engine.exe, its own process so that Cancel can always end it)
import os
import sys

ROOT = os.path.dirname(SPECPATH)
sys.path.insert(0, ROOT)
from crow import APP_ID, APP_NAME, AUTHOR, VERSION
from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo

C = os.path.join(ROOT, "crow")
datas = collect_data_files("tzdata") + [(os.path.join(C, *p.split("/")), "crow/" + to) for p, to in (
    ("lang/*.json", "lang"), ("data/naruto_config.txt", "data"), ("assets/*", "assets"), ("ui/icons/*", "ui/icons"), ("engine/ninja_treasure.png", "engine"), ("engine/actions.json", "engine"))]
skip = ["tkinter", "unittest", "pytest", "numpy", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf", "PySide6.QtOpenGL"]
nums = tuple(int(x) for x in (VERSION + ".0.0.0").split(".")[:4])


def about(what):
    return VSVersionInfo(ffi=FixedFileInfo(filevers=nums, prodvers=nums), kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in (
        ("CompanyName", AUTHOR), ("FileDescription", what), ("FileVersion", VERSION), ("LegalCopyright", f"Made by {AUTHOR}"), ("ProductName", APP_NAME), ("ProductVersion", VERSION))])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])])])


def script(name, text):
    p = os.path.join(workpath, name)
    os.makedirs(workpath, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


a = Analysis([script("start_app.py", "from crow.ui.window import main\nmain()\n")], pathex=[ROOT], datas=datas, excludes=skip, hiddenimports=["PySide6.QtSvg"])
b = Analysis([script("start_engine.py", "import sys\nfrom crow.engine.worker import main\nmain(sys.argv[1])\n")], pathex=[ROOT], excludes=skip + ["PySide6"])
icon = os.path.join(C, "assets", "icon.ico")
app = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=APP_ID, console=False, icon=icon, version=about(APP_NAME), upx=False)
engine = EXE(PYZ(b.pure), b.scripts, exclude_binaries=True, name="engine", console=True, icon=icon, version=about(APP_NAME + " engine"), upx=False)
COLLECT(app, engine, a.binaries, a.datas, b.binaries, b.datas, name=APP_ID, upx=False)
