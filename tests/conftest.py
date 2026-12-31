import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["CROW_DATA"] = tempfile.mkdtemp(prefix="tachi_test_")        # never the player's own files
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
collect_ignore_glob = ["offline/*", "run_offline.py", "stand_in.py"]