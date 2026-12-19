"""Crop each variant's top render to the controller, for the release page table.

Reads media/renders/<scene>/<variant>/top.webp (written by grip_render.py) and
writes top_crop.webp next to it: the non-transparent area plus a small margin.
Run from the repo root with Pillow installed:  python tools/render/crop_top.py
"""
import glob
import os

from PIL import Image

MARGIN = 0.02   # of the cropped width, on every side


def crop(src, dst):
    im = Image.open(src)
    box = im.getchannel("A").getbbox()
    pad = round((box[2] - box[0]) * MARGIN)
    box = (max(box[0] - pad, 0), max(box[1] - pad, 0), min(box[2] + pad, im.width), min(box[3] + pad, im.height))
    im.crop(box).save(dst, "WEBP", quality=86, method=6)
    return im.crop(box).size


if __name__ == "__main__":
    for src in sorted(glob.glob(os.path.join("media", "renders", "*", "*", "top.webp"))):
        dst = os.path.join(os.path.dirname(src), "top_crop.webp")
        print(dst, crop(src, dst))
