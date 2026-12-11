"""Draws the launcher icons (the page's green K tile). Needs Pillow. Run from this folder: python3 make_icons.py"""
import os
from PIL import Image, ImageDraw, ImageFont

GREEN, DARK = (63, 220, 154), (15, 17, 21)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

def letter(size, frac):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, int(size * frac))
    d.text((size / 2, size / 2), "K", font=f, fill=DARK, anchor="mm")
    return img

def legacy(size):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, size - 1, size - 1], radius=size // 5, fill=GREEN)
    img.alpha_composite(letter(size, 0.62))
    return img

os.makedirs("app/src/main/res/values", exist_ok=True)
for name, px in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
    os.makedirs(f"app/src/main/res/mipmap-{name}", exist_ok=True)
    legacy(px).save(f"app/src/main/res/mipmap-{name}/ic_launcher.png")
# adaptive icon (Android 8+): the K stays inside the centre safe zone of a 108dp canvas
os.makedirs("app/src/main/res/drawable-nodpi", exist_ok=True)
letter(432, 0.40).save("app/src/main/res/drawable-nodpi/ic_launcher_foreground.png")
os.makedirs("app/src/main/res/mipmap-anydpi-v26", exist_ok=True)
open("app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml", "w").write('''<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/ic_launcher_background"/>
    <foreground android:drawable="@drawable/ic_launcher_foreground"/>
</adaptive-icon>
''')
open("app/src/main/res/values/colors.xml", "w").write('''<?xml version="1.0" encoding="utf-8"?>
<resources>
    <color name="ic_launcher_background">#3FDC9A</color>
</resources>
''')
