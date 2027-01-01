"""Turns the frames of the showcase clip into the clip: glow, colour split and shake on the hits, the end title, a little
grain, and the soundtrack. Called by finish() of grip_showcase.py; needs numpy, opencv, Pillow and ffmpeg."""
import math
import os
import re
import shutil
import subprocess
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import grip_showcase_story as story

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
FONT = os.path.join(REPO, "blender", "fonts", "Rubik-Bold.ttf")
LOGO = os.path.join(REPO, "media", "logo_light.svg")
SOUND = os.path.join(REPO, "build", "render", "showcase", "sound.wav")

GLOW_FROM = 0.62                # linear brightness from which things glow
GLOW = ((0.006, 0.30), (0.02, 0.22), (0.07, 0.16))      # (size in picture widths, strength)
SHAKE = 0.011                   # picture widths at a hit of 1
ZOOM = 1.028                    # the picture is this much larger than its frame, to have something to shake
SPLIT = 0.0035                  # red and blue part by so many picture widths at a hit of 1
EXPOSURE = 0.38                 # how much brighter a hit makes the picture
VIGNETTE = 0.42
GRAIN = 0.012
BATCH = 8                       # frames that are finished at once, before they go into the clips
SHAKES = [(story.bar(n), size) for n, size in ((2, 1.0), (3, 0.35), (4, 0.4), (6, 0.4), (7, 0.4), (7.5, 0.4), (14, 0.9), (16, 1.1), (17, 0.5))]
BLACK = (story.DROP - 0.125, story.DROP)            # a breath before the first drop
TITLE_IN, TITLE_LETTER = story.LAST, 0.07     # when the end title lands, and s between its letters
FADE_OUT = (story.SECONDS - 0.5, story.SECONDS - 0.05)


def hits(t, fade):
    return sum(size * story.hit(t, at, fade) for at, size in SHAKES)


def to_linear(x):
    return np.where(x < 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def to_screen(x):
    return np.where(x < 0.0031308, x * 12.92, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055).astype(np.float32)


def moved(image, dx, dy, zoom):
    h, w = image.shape[:2]
    m = np.float32([[zoom, 0, w / 2 * (1 - zoom) + dx * w], [0, zoom, h / 2 * (1 - zoom) + dy * w]])
    return cv2.warpAffine(image, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def logo(size):
    """The logo's outline (media/logo_light.svg) as a mask, `size` pixels high."""
    with open(LOGO, encoding="utf-8") as f:
        path = re.search(r'<path[^>]*?\sd="([^"]+)"', f.read(), re.S).group(1)
    polygons, points, here = [], [], np.zeros(2)
    tokens = re.findall(r"[a-zA-Z]|-?\d*\.?\d+(?:e-?\d+)?", path)
    i, command = 0, ""

    def number():
        nonlocal i
        i += 1
        return float(tokens[i - 1])
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        relative, kind = command.islower(), command.lower()
        base = here if relative else np.zeros(2)
        if kind == "z":
            polygons.append(points)
            here, points = points[0], []
            continue
        if kind == "h":
            here = np.array([number() + base[0], here[1]])
        elif kind == "v":
            here = np.array([here[0], number() + base[1]])
        elif kind == "a":                               # its corners are so small that a straight line does
            for _ in range(5):
                number()
            here = base + [number(), number()]
        elif kind == "c":
            p = [here] + [base + [number(), number()] for _ in range(3)]
            for u in np.linspace(0.1, 0.9, 9):
                points.append((1 - u) ** 3 * p[0] + 3 * u * (1 - u) ** 2 * p[1] + 3 * u * u * (1 - u) * p[2] + u ** 3 * p[3])
            here = p[3]
        else:
            here = base + [number(), number()]
            if kind == "m":
                points, command = [], "l" if relative else "L"
        points.append(here)
    everything = np.concatenate([np.array(p) for p in polygons if len(p)])
    low, high = everything.min(0), everything.max(0)
    scale = size * 4 / (high[1] - low[1])
    mask = np.zeros((size * 4, math.ceil((high[0] - low[0]) * scale) + 1), np.uint8)
    cv2.fillPoly(mask, [np.round((np.array(p) - low) * scale).astype(np.int32) for p in polygons if len(p)], 255)
    return cv2.resize(mask, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA).astype(np.float32) / 255


def title(t, w, h):
    """The end title as a mask: the logo, GRIP letter by letter, and what it is."""
    mask = np.zeros((h, w), np.float32)
    if t < TITLE_IN:
        return mask
    size = round(0.150 * h)
    font = ImageFont.truetype(FONT, round(size / 0.7))
    gap, letters = 0.035 * h, "GRIP"
    mark = logo(round(size * 1.12))
    widths = [font.getlength(c) + 0.012 * h for c in letters]
    x = (w - mark.shape[1] - gap - sum(widths)) / 2
    middle = 0.135 * h
    for i, item in enumerate([mark, *letters]):
        u = story.out((t - TITLE_IN - i * TITLE_LETTER) / 0.5)
        if t < TITLE_IN + i * TITLE_LETTER:
            break
        drop = (1 - u) * -0.16 * h
        layer = np.zeros_like(mask)
        if i == 0:
            top, left = round(middle - mark.shape[0] / 2 + drop), round(x)
            y0 = max(top, 0)
            layer[y0:top + mark.shape[0], left:left + mark.shape[1]] = mark[y0 - top:]
            x += mark.shape[1] + gap
        else:
            image = Image.new("L", (w, h))
            ImageDraw.Draw(image).text((x, middle + drop), item, 255, font, anchor="lm")
            layer = np.asarray(image, np.float32) / 255
            x += widths[i - 1]
        mask = np.maximum(mask, layer * min(1.0, 3 * u))
    u = story.smooth((t - TITLE_IN - 0.45) / 0.3)
    if u > 0:
        small = ImageFont.truetype(FONT, round(0.034 * h))
        text, spread = "A CASE FOR ALPAKKA", 0.012 * h * (1.6 - 0.6 * u)
        wide = sum(small.getlength(c) + spread for c in text) - spread
        image = Image.new("L", (w, h))
        x = (w - wide) / 2
        for c in text:
            ImageDraw.Draw(image).text((x, 0.262 * h), c, 255, small, anchor="lm")
            x += small.getlength(c) + spread
        mask = np.maximum(mask, u * np.asarray(image, np.float32) / 255)
    return mask


def with_grain(y, seed):
    h, w = y.shape[:2]
    grain = np.random.default_rng(seed).standard_normal((h, w, 1)).astype(np.float32)
    y = y + GRAIN * grain * (0.4 + 0.6 * (1 - y.mean(-1, keepdims=True)))
    return np.clip(y * 255 + 0.5, 0, 255).astype(np.uint8)


def grade(job):
    """The finished pictures of a frame, one for each of the widths: as it is, and made smaller."""
    source, widths, t, seed = job
    x = to_linear(cv2.imread(source).astype(np.float32) / 255)
    h, w = x.shape[:2]
    shake = hits(t, 0.30)
    dx, dy = (SHAKE * shake * math.sin(t * f + p) for f, p in ((83, 0), (97, 1.3)))
    zoom = ZOOM + 0.03 * shake
    split = SPLIT * hits(t, 0.22)
    x = np.stack([moved(x[..., c], dx + (c - 1) * split, dy, zoom + (c - 1) * split) for c in range(3)], -1)
    x *= 1 + EXPOSURE * hits(t, 0.12)
    bright = np.maximum(x - GLOW_FROM, 0)
    small = cv2.resize(bright, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    for size, strength in GLOW:
        x += strength * cv2.resize(cv2.GaussianBlur(small, (0, 0), size * w / 4), (w, h), interpolation=cv2.INTER_LINEAR)
    gx, gy = np.meshgrid(np.linspace(-1, 1, w, dtype=np.float32), np.linspace(-1, 1, h, dtype=np.float32))
    x *= (1 - VIGNETTE * np.clip((gx * gx + gy * gy) / 2, 0, 1) ** 1.3)[..., None]
    letters = title(t, w, h)[..., None]
    if letters.any():
        shade = cv2.GaussianBlur(letters, (0, 0), 0.02 * h)[..., None]
        x = x * (1 - 0.6 * np.clip(shade * 1.4, 0, 1))
        x = x * (1 - letters) + 0.95 * letters
    a, b = FADE_OUT
    x *= 1 - story.smooth((t - a) / (b - a))
    if BLACK[0] <= t < BLACK[1] - 1e-6:
        x *= 0
    over = np.maximum(x.max(-1, keepdims=True), 1e-6)   # bright spots roll off with all three colours together
    x *= np.where(over > 0.8, (0.8 + 0.2 * np.tanh((over - 0.8) / 0.2)) / over, 1)
    y = to_screen(x)
    return [with_grain(y if size == w else cv2.resize(y, (size, size * h // w), interpolation=cv2.INTER_AREA), seed) for size in widths]


def finish(out, fps, first=1, sound=SOUND):
    """animation.mp4 in `out`, made of its frame_####.png: at most 1920 wide. Larger frames also give animation.4k.mp4, in
    their own size. animation.mkv keeps the frames as they were rendered."""
    names = sorted(n for n in os.listdir(out) if re.fullmatch(r"frame_\d+\.png", n))
    h, w = cv2.imread(os.path.join(out, names[0])).shape[:2]
    clips = {1920: "animation.mp4", w: "animation.4k.mp4"} if w > 1920 else {w: "animation.mp4"}
    quiet = [shutil.which("ffmpeg"), "-loglevel", "error", "-y"]
    colours = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    audio = ["-ss", str((first - 1) / fps), "-i", sound, "-c:a", "aac", "-b:a", "256k", "-shortest"] if os.path.exists(sound) else []
    # The finished frames go straight into the clips: as files, those of a 4K clip would fill the disk of a GitHub machine.
    encoders = [subprocess.Popen([*quiet, "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{size}x{size * h // w}", "-framerate", str(fps),
                                  "-i", "-", *audio, *colours, "-c:v", "libx264", "-crf", "17", "-preset", "slow" if size <= 1920 else "medium",
                                  "-movflags", "+faststart", os.path.join(out, name)], stdin=subprocess.PIPE) for size, name in clips.items()]
    jobs = [(os.path.join(out, n), list(clips), (first - 1 + i) / fps, i) for i, n in enumerate(names)]
    with ProcessPoolExecutor() as pool:
        for i in range(0, len(jobs), BATCH):
            for pictures in pool.map(grade, jobs[i:i + BATCH]):
                for encoder, picture in zip(encoders, pictures):
                    encoder.stdin.write(picture.tobytes())
    for encoder in encoders:
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("ffmpeg failed")
    subprocess.check_call([*quiet, "-framerate", str(fps), "-i", os.path.join(out, "frame_%04d.png"), "-c:v", "libx264", "-crf", "10", "-preset",
                           "veryfast", "-pix_fmt", "yuv444p", os.path.join(out, "animation.mkv")])
    print("MP4", *(os.path.join(out, name) for name in clips.values()), flush=True)
