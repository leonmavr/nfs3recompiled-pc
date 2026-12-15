"""Make a texture pack from a dump: every picture bigger, as a first try.

    python3 tools/upscale_texture_pack.py DUMP_DIR PACK_DIR [FACTOR]

DUMP_DIR is what the game wrote with NFS_TEXTURE_PACK_DUMP=DUMP_DIR (a PNG a
picture, named <side>_<hash>.png).  Each is made FACTOR (2 by default; 1, 2, 4
or 8) times bigger -- Lanczos, then a light sharpening that keeps the alpha as it
is -- and written to PACK_DIR under the name it had, which is what the game looks
for with NFS_TEXTURE_PACK=PACK_DIR (by default gamedata/texturepack/).  A real upscaler or an artist's picture
goes in the same place under the same name: only the name matters, not the size
(a square power of two up to 4096).
"""
import os, sys
from PIL import Image, ImageFilter

def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    source, target = sys.argv[1], sys.argv[2]
    factor = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    if factor not in (1, 2, 4, 8):
        print("FACTOR is 1, 2, 4 or 8")
        return 1
    os.makedirs(target, exist_ok=True)
    made = 0
    for name in sorted(os.listdir(source)):
        if not name.lower().endswith(".png"):
            continue
        picture = Image.open(os.path.join(source, name)).convert("RGBA")
        big = picture.resize((picture.width * factor, picture.height * factor), Image.LANCZOS)
        red, green, blue, alpha = big.split()
        sharp = Image.merge("RGB", (red, green, blue)).filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))
        sharp.putalpha(alpha)
        sharp.save(os.path.join(target, name))
        made += 1
    print("%d pictures, %dx, in %s" % (made, factor, target))
    return 0

if __name__ == "__main__":
    sys.exit(main())
