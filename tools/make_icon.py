"""The app icon and the picture behind the Home page, from assets/art. To change them, replace a file there and run  python tools/make_icon.py

assets/art/icon.png  -> crow/assets/icon.ico (window, exe, installer, shortcuts) and icon.png (inside the app). BIG and SMALL say which part is used.
assets/art/home.png  -> crow/assets/home.jpg"""
import os

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ART, OUT = os.path.join(ROOT, "assets", "art"), os.path.join(ROOT, "crow", "assets")
BIG, SMALL = (136, 110, 696, 670), (300, 300, 600, 600)        # left, top, right, bottom: face, headband and moon / only the face, for tiny icons

face = Image.open(os.path.join(ART, "icon.png")).convert("RGB")
sizes = {s: face.crop(BIG if s >= 48 else SMALL).resize((s, s), Image.LANCZOS) for s in (256, 128, 64, 48, 40, 32, 24, 20, 16)}
os.makedirs(OUT, exist_ok=True)
sizes[256].save(os.path.join(OUT, "icon.ico"), sizes=[(s, s) for s in sizes], append_images=[sizes[s] for s in sizes if s != 256])
face.crop(BIG).resize((512, 512), Image.LANCZOS).save(os.path.join(OUT, "icon.png"))
Image.open(os.path.join(ART, "home.png")).convert("RGB").save(os.path.join(OUT, "home.jpg"), quality=90)
print("ok", OUT)
