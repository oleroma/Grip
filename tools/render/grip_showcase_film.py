r"""The backplate of the showcase clip (grip_showcase.py): a thin film of soap, seen in the light that its front and its
back throw back together, so its colour is its thickness (black, silver, gold, purple, blue, green and round again).

The film is a two-dimensional fluid. The outline of the controllers pushes it about and sheds new film where it moves fast,
hits on the beat blow rings into it, and the words of the story stand in it as thicker film until the fluid takes them along.
Everything thins out with time, so the stage goes back to black. The method follows the soap film of Olex's "Living matter
lab": crisp (bicubic) carrying, and an exact pressure solve with cosine transforms.

It needs numba, scipy and opencv, and the models of grip_showcase_models.py. simulate() yields one picture per frame.
"""
import math
import os

import cv2
import numba
import numpy as np
import scipy.fft
from numba import njit, prange
from PIL import Image, ImageDraw, ImageFont

import grip_showcase_story as story

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "blender", "fonts", "Rubik-Bold.ttf")

NX, NY = 704, 396               # cells of the flow; the thickness is twice as fine
MARGIN = 1.12                   # the film is this much bigger than the picture, so its walls are never seen
FINE = 2
STEP_CELLS = 5.0                # the outline moves at most this many cells in one step
STEPS = (2, 24)                 # fewest and most steps in a frame
SWEEP_CELLS = 2.0               # in a step the outline is drawn this far apart: single poses would leave a comb in the film
MAX_SPEED = 3600.0              # cells a second
FASTEST_FLOW = 1500.0
CALM = 0.8                      # how fast the flow comes to rest (1/s)
DRAG = 40.0                     # how tightly the film follows the outline (1/s)
SHED_NM = 11000.0               # new film along a fast edge (nm/s)
SHED_SPEED = 900.0              # cells a second that count as fast
FULL_NM = 760.0                 # no new film where it is this thick: more would only make finer and paler bands
THINNING = 0.85                 # 1/s
REST_NM = 6.0                   # what is left of the film where nothing happens: nearly black
WEIGHT = 260.0                  # how strongly thick film sinks
WIND = 26.0                     # slow stirring, cells/s2
BLOW, BLOW_SECONDS = 26.0, 0.16 # how hard a ring pushes outwards (1/s)
JETS, JET_SPEED = 7, 900.0
WORD_IN = 0.16                  # s a word takes to run in from the left
WORD_HOLD = 38.0                # how firmly its letters hold their thickness (1/s)
WORD_CALM = 30.0                # how firmly the film around the letters is held still (1/s)
SPREAD = 0.20                   # share of the film that evens out with its neighbours in a step, so no dust stays
BLACK_NM, CLEAR_NM = 35.0, 210.0    # film as thin as the first is left black, and from the second on in full light
GAIN = 9.5                      # brightness of the light on the film


# ---------------------------------------------------------------- kernels

FAST = {"nsz", "arcp", "contract", "afn", "reassoc"}      # sums may be reordered; NaN stays NaN


@njit(fastmath=FAST, inline="always")
def smooth_read(v, x, y):
    h, w = v.shape
    x = min(max(x, 0.0), w - 1.001)
    y = min(max(y, 0.0), h - 1.001)
    i, j = int(x), int(y)
    a, b = x - i, y - j
    return (v[j, i] * (1 - a) + v[j, i + 1] * a) * (1 - b) + (v[j + 1, i] * (1 - a) + v[j + 1, i + 1] * a) * b


@njit(fastmath=FAST, inline="always")
def crisp_line(p0, p1, p2, p3, f):
    return p1 + 0.5 * f * (p2 - p0 + f * (2 * p0 - 5 * p1 + 4 * p2 - p3 + f * (3 * (p1 - p2) + p3 - p0)))


@njit(fastmath=FAST, inline="always")
def crisp_read(v, x, y, clamped):
    h, w = v.shape
    x = min(max(x, 1.0), w - 2.001)
    y = min(max(y, 1.0), h - 2.001)
    i, j = int(x), int(y)
    f, g = x - i, y - j
    value = crisp_line(crisp_line(v[j - 1, i - 1], v[j - 1, i], v[j - 1, i + 1], v[j - 1, i + 2], f),
                       crisp_line(v[j, i - 1], v[j, i], v[j, i + 1], v[j, i + 2], f),
                       crisp_line(v[j + 1, i - 1], v[j + 1, i], v[j + 1, i + 1], v[j + 1, i + 2], f),
                       crisp_line(v[j + 2, i - 1], v[j + 2, i], v[j + 2, i + 1], v[j + 2, i + 2], f), g)
    if clamped:
        a, b, c, d = v[j, i], v[j, i + 1], v[j + 1, i], v[j + 1, i + 1]
        value = min(max(value, min(min(a, b), min(c, d))), max(max(a, b), max(c, d)))
    return value


@njit(parallel=True, fastmath=FAST, cache=True)
def carry(field, vx, vy, dt, scale, clamped):
    """`field` carried along the flow for dt: traced back to where it came from, read there with a Catmull-Rom curve.
    scale: cells of the field per cell of the flow. clamped: never beyond its neighbours."""
    h, w = field.shape
    out = np.empty_like(field)
    for j in prange(h):
        for i in range(w):
            x, y = (i + 0.5) / scale - 0.5, (j + 0.5) / scale - 0.5
            mx, my = x - 0.5 * dt * smooth_read(vx, x, y), y - 0.5 * dt * smooth_read(vy, x, y)
            x, y = x - dt * smooth_read(vx, mx, my), y - dt * smooth_read(vy, mx, my)
            out[j, i] = crisp_read(field, (x + 0.5) * scale - 0.5, (y + 0.5) * scale - 0.5, clamped)
    return out


@njit(parallel=True, fastmath=FAST, cache=True)
def divergence(vx, vy):
    h, w = vx.shape
    out = np.empty_like(vx)
    for j in prange(h):
        for i in range(w):
            r = vx[j, i + 1] if i < w - 1 else -vx[j, i]
            l = vx[j, i - 1] if i > 0 else -vx[j, i]
            d = vy[j + 1, i] if j < h - 1 else -vy[j, i]
            u = vy[j - 1, i] if j > 0 else -vy[j, i]
            out[j, i] = 0.5 * (r - l + d - u)
    return out


@njit(parallel=True, fastmath=FAST, cache=True)
def push(vx, vy, p):
    h, w = p.shape
    for j in prange(h):
        for i in range(w):
            vx[j, i] -= 0.5 * (p[j, min(i + 1, w - 1)] - p[j, max(i - 1, 0)])
            vy[j, i] -= 0.5 * (p[min(j + 1, h - 1), i] - p[max(j - 1, 0), i])


@njit(fastmath=FAST, cache=True)
def draw(mask, mx, my, now, move, triangles):
    """Fill triangles into the mask, with the speed of each."""
    h, w = mask.shape
    for a, b, c in triangles:
        x0, y0, x1, y1, x2, y2 = now[a, 0], now[a, 1], now[b, 0], now[b, 1], now[c, 0], now[c, 1]
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if area == 0 or not np.isfinite(area):
            continue
        speed_x = (move[a, 0] + move[b, 0] + move[c, 0]) / 3
        speed_y = (move[a, 1] + move[b, 1] + move[c, 1]) / 3
        left, right = max(int(min(x0, x1, x2)), 0), min(int(max(x0, x1, x2)) + 1, w - 1)
        top, bottom = max(int(min(y0, y1, y2)), 0), min(int(max(y0, y1, y2)) + 1, h - 1)
        for j in range(top, bottom + 1):
            for i in range(left, right + 1):
                e0 = ((x1 - x0) * (j - y0) - (i - x0) * (y1 - y0)) / area
                e1 = ((x2 - x1) * (j - y1) - (i - x1) * (y2 - y1)) / area
                e2 = ((x0 - x2) * (j - y2) - (i - x2) * (y0 - y2)) / area
                if e0 >= -0.01 and e1 >= -0.01 and e2 >= -0.01:
                    mask[j, i], mx[j, i], my[j, i] = 1, speed_x, speed_y


# ---------------------------------------------------------------- the outline of the controllers

SENSOR_CELLS = NX / MARGIN * story.LENS / story.SENSOR      # cells per unit of x / distance


def project(points):
    """Stage points (n, 3) to cells of the flow grid."""
    away = np.maximum(points[:, 1] + story.CAMERA_AWAY, 5.0)
    return np.stack([NX / 2 + points[:, 0] / away * SENSOR_CELLS, NY / 2 - points[:, 2] / away * SENSOR_CELLS], 1)


class Outline:
    """meshes(actor) gives [(points, triangles, matrix of the part at t)] of an actor; see grip_showcase.py.
    letters(t), if any, gives {key: the same} for the solid letters."""

    def __init__(self, meshes, letters=None):
        self.meshes, self.letters = meshes, letters

    def at(self, t, dt):
        """(share of the step that the outline covers each cell, speed x, speed y) on the flow grid."""
        still = not story.same_take(t, t + dt)
        now = story.scene_at(t)
        later = now if still else story.scene_at(t + dt)
        pairs = []
        if self.letters:                                    # they stand behind the controllers: drawn first
            ahead = self.letters(t + dt)
            pairs += [(a, ahead.get(key, a)) for key, a in self.letters(t).items()]
        for a, b in zip(now, later):
            pairs += zip(self.meshes(a, t), self.meshes(b, t if still else t + dt))
        parts, farthest = [], 0.0
        for (points, triangles, m0), (_, _, m1) in pairs:
            p0 = project(points @ m0[:3, :3].T + m0[:3, 3])
            p1 = project(points @ m1[:3, :3].T + m1[:3, 3])
            parts.append((p0, p1 - p0, triangles))
            farthest = max(farthest, float(np.abs(p1 - p0).max()))
        poses = min(max(math.ceil(farthest / SWEEP_CELLS), 1), 8)
        cover, sx, sy = (np.zeros((NY, NX), np.float32) for _ in range(3))
        for k in range(poses):
            mask, mx, my = (np.zeros((NY, NX), np.float32) for _ in range(3))
            for p0, way, triangles in parts:
                move = np.clip(way / dt, -MAX_SPEED, MAX_SPEED).astype(np.float32)
                draw(mask, mx, my, (p0 + way * k / poses).astype(np.float32), move, triangles)
            cover += mask / poses
            sx += mx / poses
            sy += my / poses
        some = np.maximum(cover, 1e-6)
        return cover, sx / some, sy / some


# ---------------------------------------------------------------- the film

def grid(ny, nx):
    """Picture coordinates of a grid that covers the film: (0, 0) is the picture's top left, (1, 1) its bottom right."""
    x = ((np.arange(nx) + 0.5) / nx - 0.5) * MARGIN + 0.5
    y = ((np.arange(ny) + 0.5) / ny - 0.5) * MARGIN + 0.5
    return np.meshgrid(x.astype(np.float32), y.astype(np.float32))


def word_mask(word):
    """The letters on the fine grid, 1 inside, with soft edges."""
    w, h = NX * FINE, NY * FINE
    capital = word.height * h / MARGIN
    font = ImageFont.truetype(FONT, 1000)
    box = font.getbbox("H")
    font = ImageFont.truetype(FONT, round(1000 * capital / (box[3] - box[1])))
    image = Image.new("L", (w, h))
    middle = [((c - 0.5) / MARGIN + 0.5) * size for c, size in ((word.x, w), (word.y, h))]
    left, top, right, bottom = font.getbbox(word.text)
    scale = min(1.0, 0.95 * w / MARGIN / (right - left))
    if scale < 1:
        font = ImageFont.truetype(FONT, round(font.size * scale))
        left, top, right, bottom = font.getbbox(word.text)
    ImageDraw.Draw(image).text((middle[0] - (left + right) / 2, middle[1] - (top + bottom) / 2), word.text, 255, font)
    return np.asarray(image, np.float32) / 255


def noise(shape, cells, seed):
    """Smooth noise from -1 to 1 with about `cells` bumps across."""
    rng = np.random.default_rng(seed)
    small = rng.uniform(-1, 1, (max(3, round(cells * shape[0] / shape[1])) + 3, cells + 3)).astype(np.float32)
    return cv2.resize(small, (shape[1], shape[0]), interpolation=cv2.INTER_CUBIC)


class Film:
    def __init__(self, outline):
        self.outline = outline
        self.vx, self.vy = (np.zeros((NY, NX), np.float32) for _ in range(2))
        self.nm = REST_NM * (1 + 0.6 * noise((NY * FINE, NX * FINE), 5, 1))
        self.x, self.y = grid(NY, NX)
        self.fx, self.fy = grid(NY * FINE, NX * FINE)
        kx = 2 * np.cos(np.pi * np.arange(NX) / NX) - 2         # of the five-point Laplacian
        ky = 2 * np.cos(np.pi * np.arange(NY) / NY) - 2
        k = kx[None] + ky[:, None]
        k[0, 0] = 1
        self.solver = (1 / k).astype(np.float32)
        self.solver[0, 0] = 0
        self.words = [(w, *self.letters(w)) for w in story.WORDS if not story.SOLID]
        self.patches = noise((NY * FINE, NX * FINE), 9, 2)
        self.winds = [noise((NY, NX), 4, s) for s in (3, 4)]
        self.rings = sorted(story.RINGS)

    @staticmethod
    def letters(word):
        """(the letters with a slope at their edges, the dark room round them)"""
        sharp = word_mask(word)
        soft = cv2.GaussianBlur(sharp, (0, 0), 2.2)
        room = cv2.GaussianBlur(sharp, (0, 0), 26)
        return soft, np.clip(room * 1.6, 0, 1) * (1 - soft)

    def even_out(self, source):
        d = divergence(self.vx, self.vy) - source
        p = scipy.fft.dctn(d, type=2, norm="ortho", workers=-1) * self.solver
        push(self.vx, self.vy, scipy.fft.idctn(p, type=2, norm="ortho", workers=-1).astype(np.float32))

    def blow(self, ring, t, dt):
        """What a ring does to the flow in this step: the film it lets in at its middle (a source)."""
        aspect = story.ASPECT
        r = np.hypot((self.x - ring.x) * aspect, self.y - ring.y)
        if ring.at <= t < ring.at + dt:                     # its first step: jets all round, and their film
            rng = np.random.default_rng(round(ring.at * 1000))
            new = np.zeros_like(self.fx)
            for k in range(JETS):
                angle = 2 * math.pi * (k + rng.uniform(-0.3, 0.3)) / JETS
                reach, size, force = 0.16 + 0.10 * rng.random(), 0.05 + 0.04 * rng.random(), 0.5 + 0.7 * rng.random()
                cx, cy = ring.x + reach * math.cos(angle) / aspect, ring.y + reach * math.sin(angle)
                bump = np.exp(-(((self.x - cx) * aspect) ** 2 + (self.y - cy) ** 2) / size ** 2)
                self.vx += ring.strength * JET_SPEED * force * math.cos(angle) * bump
                self.vy += ring.strength * JET_SPEED * force * math.sin(angle) * bump
                new += force * np.exp(-(((self.fx - cx) * aspect) ** 2 + (self.fy - cy) ** 2) / (0.8 * size) ** 2)
            self.pour(ring, np.minimum(ring.strength, 1.2) * np.minimum(new, 1.3))
        return ring.strength * BLOW * np.exp(-(r / 0.11) ** 2)

    def pour(self, ring, new):
        """The new film of a ring, `new` 0 to about 1.5."""
        self.nm += 520 * new * np.clip(1 - self.nm / FULL_NM, 0, 1)

    def flow(self, t, dt, thick=None):
        """The speed of the liquid after dt. thick: what sinks. Returns the outline and its speed."""
        mask, mx, my = self.outline.at(t, dt)
        self.vx, self.vy = (carry(v, self.vx, self.vy, dt, 1.0, False) for v in (self.vx, self.vy))
        if thick is not None:
            coarse = cv2.resize(thick, (NX, NY), interpolation=cv2.INTER_AREA)
            self.vy += dt * WEIGHT * (coarse - coarse.mean()) / (coarse + 700)
        a, b = self.winds
        sway = 2 * math.pi * t / 9
        stream = a * math.cos(sway) + b * math.sin(sway)
        self.vx += dt * WIND * NY / 8 * np.gradient(stream, axis=0)
        self.vy -= dt * WIND * NY / 8 * np.gradient(stream, axis=1)
        soft = cv2.GaussianBlur(mask, (0, 0), 1.2)
        follow = soft * (1 - math.exp(-DRAG * dt))
        self.vx += (mx - self.vx) * follow
        self.vy += (my - self.vy) * follow
        source = np.zeros_like(self.vx)
        for ring in self.rings:
            if ring.at <= t < ring.at + BLOW_SECONDS:
                source += self.blow(ring, t, dt)
        for word, soft_letters, room in self.words:
            if word.start <= t < word.end:
                still = np.maximum(room, soft_letters)
                still = cv2.resize(still, (NX, NY), interpolation=cv2.INTER_AREA) * (1 - soft)
                still = 1 - still * (1 - math.exp(-WORD_CALM * dt))
                self.vx *= still
                self.vy *= still
        self.even_out(source - source.mean())
        fast = np.hypot(self.vx, self.vy)
        calm = math.exp(-CALM * dt) * np.minimum(1, FASTEST_FLOW / np.maximum(fast, 1))
        self.vx *= calm
        self.vy *= calm
        return mask, mx, my

    def step(self, t, dt):
        mask, mx, my = self.flow(t, dt, self.nm)
        self.nm = carry(self.nm, self.vx, self.vy, dt, float(FINE), True)
        self.nm += SPREAD * (cv2.GaussianBlur(self.nm, (0, 0), 1.0) - self.nm)
        speed = cv2.GaussianBlur(np.hypot(mx, my) * mask, (0, 0), 3)
        wide = cv2.GaussianBlur(mask, (0, 0), 8)
        edge = 4 * wide * (1 - wide) * np.minimum(speed / SHED_SPEED, 1.4)
        edge = cv2.resize(edge, self.nm.shape[::-1], interpolation=cv2.INTER_LINEAR)
        self.nm += dt * SHED_NM * edge * np.clip(0.55 + 0.9 * self.patches, 0, 1.4) * np.clip(1 - self.nm / FULL_NM, 0, 1)
        self.nm += (REST_NM - self.nm) * (1 - math.exp(-THINNING * story.thinning(t) * dt))
        for word, soft, room in self.words:
            if word.start <= t < word.end:
                run = np.clip((t - word.start) / WORD_IN * 1.5 - 0.5 * self.fx, 0, 1) ** 2
                shine = word.nm + 70 * np.sin(5 * self.fx + 3 * self.fy - 5 * (t - word.start)) + 40 * self.patches
                hold = 1 - math.exp(-WORD_HOLD * dt)
                self.nm += (shine * soft - self.nm) * hold * run * np.clip(soft * 1.5, 0, 1)
                self.nm += (REST_NM - self.nm) * hold * 0.5 * run * room
        np.clip(self.nm, 2, 2400, out=self.nm)

    def frame(self, t, length):
        """Move on by one picture's time."""
        _, mx, my = self.outline.at(t, length / 4)
        cells = float(np.hypot(mx, my).max()) * length
        fewest, most = (math.ceil(n * length * 30) for n in STEPS)      # STEPS is for 30 frames a second
        steps = min(max(math.ceil(cells / STEP_CELLS), fewest), most)
        for k in range(steps):
            self.step(t + k * length / steps, length / steps)


# ---------------------------------------------------------------- colour

THICKEST_NM, SHADES, INDEX = 3000, 2048, 1.333


def film_colours():
    """Linear screen colour of a film by its thickness: all wavelengths that its two faces throw back, seen by the eye."""
    def lobe(x, m, a, b):
        return np.exp(-0.5 * ((x - m) * np.where(x < m, a, b)) ** 2)
    nm = np.arange(390, 751, 4.0)
    eye = np.stack([1.056 * lobe(nm, 599.8, 0.0264, 0.0323) + 0.362 * lobe(nm, 442, 0.0624, 0.0374) - 0.065 * lobe(nm, 501.1, 0.049, 0.0382),
                    0.821 * lobe(nm, 568.8, 0.0213, 0.0247) + 0.286 * lobe(nm, 530.9, 0.0613, 0.0322),
                    1.217 * lobe(nm, 437, 0.0845, 0.0278) + 0.681 * lobe(nm, 459, 0.0385, 0.0725)])
    face = ((INDEX - 1) / (INDEX + 1)) ** 2
    thickness = (np.arange(SHADES) + 0.5) / SHADES * THICKEST_NM
    s = np.sin(2 * np.pi * INDEX * thickness[:, None] / nm) ** 2
    back = 4 * face * s / ((1 - face) ** 2 + 4 * face * s)
    xyz = back @ eye.T / eye.sum(1) * np.array([0.9505, 1, 1.089])
    rgb = xyz @ np.array([[3.2406, -0.9689, 0.0557], [-1.5372, 1.8758, -0.204], [-0.4986, 0.0415, 1.057]])
    low, grey = rgb.min(1), xyz[:, 1]                        # purer than a screen can show: add just enough white
    share = np.where(low < 0, grey / np.maximum(grey - low, 1e-9), 1)[:, None]
    return (grey[:, None] + (rgb - grey[:, None]) * share).astype(np.float32)


def studio(dx, dy, t):
    """The light the film mirrors in the direction (dx, dy): a soft wall, a window and a tall strip that wanders."""
    wall = 0.55 + 1.2 * np.exp(-((dx + 0.15) ** 2 + (dy + 0.2) ** 2) * 5)
    strip = 0.5 * math.sin(2 * math.pi * t / 8)
    return wall + 1.1 * np.exp(-((dx - strip) * 6) ** 2)


SHADE = film_colours()


def picture(film, t, width, height):
    """The film as linear RGB, as large as the final picture."""
    y0, x0 = (round(n * FINE * (1 - 1 / MARGIN) / 2) for n in (NY, NX))
    nm = cv2.resize(film.nm[y0:-y0, x0:-x0], (width, height), interpolation=cv2.INTER_CUBIC)
    height_field = cv2.GaussianBlur(nm, (0, 0), width / 120)
    slope_y, slope_x = np.gradient(height_field)
    x, y = np.meshgrid(np.linspace(-0.5, 0.5, width, dtype=np.float32), np.linspace(-0.5, 0.5, height, dtype=np.float32) / story.ASPECT)
    bend = 0.055 * width / 1920
    light = studio(x + bend * slope_x, y + bend * slope_y, t)
    lit = np.clip((nm - BLACK_NM) / (CLEAR_NM - BLACK_NM), 0, 1)
    light *= lit * lit * (3 - 2 * lit)
    look = np.clip(nm / THICKEST_NM * SHADES - 0.5, 0, SHADES - 1.01)
    i = look.astype(np.int32)
    f = (look - i)[..., None]
    return (SHADE[i] * (1 - f) + SHADE[i + 1] * f) * (light * GAIN)[..., None]


def simulate(meshes, fps, last, width=1920, height=1080, seconds=0.0, letters=None, liquid=None, picture=picture):
    """Yields (frame number, linear picture) for the frames 1 to `last`; frame n shows the time (n - 1) / fps."""
    numba.set_num_threads(max(1, os.cpu_count() or 1))
    film = (liquid or Film)(Outline(meshes, letters))
    for n in range(1, last + 1):
        t = (n - 1) / fps
        yield n, picture(film, t, width, height) if t >= seconds else None
        film.frame(t, 1 / fps)
