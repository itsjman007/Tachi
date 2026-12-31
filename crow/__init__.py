"""The name, the credit and the version: only here, used everywhere (window, exe, installer, data folder, README, alerts)."""
APP_NAME = "Tachi"
APP_ID = APP_NAME.replace(" ", "")                  # exe name and data folder
AUTHOR = "Jman"
TAGLINE = ("Shinobi Auto", "pilot", f"by {AUTHOR}")   # the leaf (ui/art.py: LEAF) is drawn between the first two
VERSION = "1.0.0"
REPO = "itsjman007/Tachi"                           # github.com/<this>: the app looks there for new versions; "" = it does not look. Only here
GUID = "48B0369D-679C-5804-BDD1-0877CE6C6A48"       # of the installer. Never change it: it is how a new version finds and replaces the old one
GAME = "Naruto Sage's Path: Convergence"
