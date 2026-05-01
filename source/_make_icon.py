"""
Converts icon/Inzoibuild copy.png to a multi-size icon/Inzoibuild.ico.
Called by build.bat before PyInstaller runs.
"""
import sys
import os
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC  = os.path.join(HERE, "icon", "Inzoibuild copy.png")
DST  = os.path.join(HERE, "icon", "Inzoibuild.ico")

if not os.path.exists(SRC):
    print(f"ERROR: source PNG not found:\n  {SRC}")
    sys.exit(1)

img   = Image.open(SRC).convert("RGBA")
src_w, src_h = img.size
src_min = min(src_w, src_h)
print(f"Source image: {src_w}x{src_h}px")

# Only generate sizes at or below the source resolution — never upscale.
# All sizes Windows may request across 100/125/150/175/200% DPI scaling
candidates = [16, 20, 24, 28, 32, 40, 48, 56, 60, 64, 72, 84, 96, 128, 256]
sizes = [(s, s) for s in candidates if s <= src_min]
if not sizes:
    sizes = [(src_min, src_min)]

print(f"Generating sizes: {[s[0] for s in sizes]}")
# Explicitly resize each frame with LANCZOS before saving.
# Passing pre-resized frames via append_images avoids relying on Pillow's
# internal resize path (behaviour varies across versions).
frames = [img.resize(s, Image.LANCZOS) for s in sizes]
frames[0].save(DST, format="ICO", append_images=frames[1:])

if os.path.exists(DST) and os.path.getsize(DST) > 0:
    print(f"OK: {DST}  ({os.path.getsize(DST):,} bytes)")
else:
    print("ERROR: ICO file was not created or is empty.")
    sys.exit(1)
