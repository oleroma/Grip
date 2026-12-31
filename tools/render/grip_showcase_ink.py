"""Glowing ink behind the controllers of the showcase clip (grip_showcase.py), brightest where they stir it. It has one
colour at a time (story.CUT): the next one comes out around the controllers and diffuses through the one before. At the end
each controller brings its own, and they mix. Or, with
LIQUID=inks, several colours at once that fold into each other.

The flow is the one of grip_showcase_film.py. Every colour has a share of the liquid in each cell; what is left is dark. How
shares become light follows the liquid of Olex's Oryx and Swipely.
"""
import functools
import math

import cv2
import grip_showcase_film as flow
import grip_showcase_story as story
import numpy as np
from numba import njit, prange
from grip_showcase_film import FINE, MARGIN, NX, NY, carry

def linear(*hexes):
    return np.array([[(int(h[i:i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)] for h in hexes], np.float32)


COLOURS = {"pink": "ff6af7", "violet": "7d55ff", "blue": "2c8cff", "cyan": "22c4ff", "teal": "18cdbf", "rose": "ff4f8b", "red": "ff4338",
           "amber": "ff9a1f"}     # sRGB; pink is what Oryx starts with on Windows
MANY = np.array([(0.13, 0.10, 1.00), (1.00, 0.02, 0.36), (1.00, 0.24, 0.02), (0.00, 0.62, 0.85)], np.float32)
PLENTY = np.array([0.08, 0.05, 0.05, -0.18], np.float32)       # more of one ink, less of another
POUR = 26.0                     # how fast a quick edge fills the liquid beside it with ink (1/s)
POUR_SPEED = 700.0              # cells a second that count as quick
EDGE_CELLS = 9.0                # how far around the edge the ink comes out
FADE = 0.42                     # 1/s
MIX, MIX_MANY = 0.45, 0.10      # share that evens out with its neighbours in a step: one ink is soft, many are crisp
TURN = 7.0                      # how fast an ink takes on the colour of the next one that reaches it (1/s)
TURN_CELLS, TURN_ALONE = 10.0, 0.06     # from how far away it does, and how much of that happens without any near
STIR_SECONDS = 0.5              # how long sheared liquid keeps its glow
THICK = 1.5
GLOW, GLOW_FINALE, GLOW_MANY, STIR_GLOW, SHINE = 0.30, 0.75, 0.80, 3.0, 0.30
RADIUS = 150.0                  # cells: about half a controller


@njit(parallel=True, fastmath=flow.FAST, cache=True)
def fill(inks, amount, recipe, keep):
    """The share `amount` of each cell becomes new ink; `keep` of the old stays (it fades)."""
    n, h, w = inks.shape
    for j in prange(h):
        for k in range(n):
            for i in range(w):
                a = amount[j, i]
                inks[k, j, i] = inks[k, j, i] * keep * (1 - a) + a * recipe[k, j, i]


class Inks(flow.Film):
    """Several colours at once."""
    colours, mix, glow = MANY, MIX_MANY, GLOW_MANY

    def __init__(self, outline):
        super().__init__(outline)
        self.inks = np.zeros((len(self.colours), NY * FINE, NX * FINE), np.float32)
        self.stir = np.zeros((NY, NX), np.float32)
        self.gaps = np.clip(0.5 + 0.9 * cv2.resize(self.patches, (NX, NY)), 0, 1.4)     # not everywhere the same
        self.mixed, self.mixed_at, self.frame_at = None, None, 0.0
        self.fields = [flow.noise((NY // 4, NX // 4), 5, 20 + k) for k in range(2 * len(self.colours))]

    def recipe(self, t):
        """Which ink comes out where, as shares that add up to 1: broad patches that wander."""
        n = len(self.colours)
        turn = 2 * math.pi * t / 5
        waves = [math.cos(turn + 2 * math.pi * k / n) * self.fields[2 * k] + math.sin(turn + 2 * math.pi * k / n) * self.fields[2 * k + 1]
                 + 0.35 * math.cos(turn * 1.7 + 2 * math.pi * k / n) for k in range(n)]
        waves = np.exp(9 * (np.stack(waves) + PLENTY[:, None, None]))
        waves /= waves.sum(0)
        return np.stack([cv2.resize(w.astype(np.float32), (NX * FINE, NY * FINE), interpolation=cv2.INTER_LINEAR) for w in waves])

    def turn(self, t, dt):
        """Inks that take on another colour: none here."""

    def add(self, amount, t):
        """Fill the share `amount` (0 to 1) of each cell with new ink."""
        fill(self.inks, amount.astype(np.float32), self.recipe(t), 1.0)

    def pour(self, ring, new):
        self.add(1 - np.exp(-1.6 * new), ring.at)

    def step(self, t, dt):
        mask, mx, my = self.flow(t, dt)
        speed = np.hypot(self.vx, self.vy)
        dx, dy = np.gradient(self.vx, axis=1), np.gradient(self.vy, axis=0)
        shear = np.sqrt(2 * (dx ** 2 + dy ** 2) + (np.gradient(self.vy, axis=1) + np.gradient(self.vx, axis=0)) ** 2)
        now = 0.75 * shear / 20 + 0.25 * speed / RADIUS / 3
        self.stir = carry(self.stir, self.vx, self.vy, dt, 1.0, True)
        self.stir += (now - self.stir) * (1 - math.exp(-dt / STIR_SECONDS))
        for k in range(len(self.inks)):
            v = carry(self.inks[k], self.vx, self.vy, dt, float(FINE), True)
            self.inks[k] = v + self.mix * (cv2.GaussianBlur(v, (0, 0), 1.0) - v)
        quick = cv2.GaussianBlur(np.hypot(mx, my) * mask, (0, 0), 3)
        wide = cv2.GaussianBlur(mask, (0, 0), EDGE_CELLS)
        edge = 4 * wide * (1 - wide) * np.minimum(quick / POUR_SPEED, 1.5) ** 1.3
        edge = 1 - np.exp(-POUR * dt * edge * self.gaps)
        edge = cv2.resize(edge.astype(np.float32), (NX * FINE, NY * FINE), interpolation=cv2.INTER_LINEAR)
        if self.mixed_at != self.frame_at:
            self.mixed, self.mixed_at = self.recipe(t), self.frame_at
        fill(self.inks, edge, self.mixed, math.exp(-FADE * story.thinning(t) * dt))
        self.turn(t, dt)

    def frame(self, t, length):
        self.frame_at = t
        super().frame(t, length)


class Ink(Inks):
    """One colour at a time."""
    colours, mix, glow = linear(*COLOURS.values()), MIX, GLOW

    def __init__(self, outline):
        super().__init__(outline)
        self.shares = np.zeros_like(self.inks)

    @staticmethod
    def now(t):
        """Which colours come out at t: {number of the colour: the controller that brings it, None for all}."""
        names = list(COLOURS)
        if t >= story.FINALE - 1e-6:
            return {names.index(story.FINALE_INKS[a.model]): a for a in story.scene_at(t)}
        return {names.index(next(p.ink for p in reversed(story.CUT) if p.ink and t >= p.at - 1e-6)): None}

    def recipe(self, t):
        """Around each controller its own ink."""
        self.shares[:] = 0
        now = self.now(t)
        if len(now) == 1:
            self.shares[next(iter(now))] = 1
            return self.shares
        x, y = np.meshgrid(np.arange(NX, dtype=np.float32), np.arange(NY, dtype=np.float32))
        near = []
        for actor in now.values():
            middle = flow.project((actor.place @ (*story.CENTRE_X, 1.0))[None, :3])[0]
            near.append(-((x - middle[0]) ** 2 + (y - middle[1]) ** 2) / (0.12 * NX) ** 2)
        near = np.exp(np.stack(near) - np.max(near, 0))
        near /= near.sum(0)
        for k, share in zip(now, near):
            self.shares[k] = cv2.resize(share.astype(np.float32), (NX * FINE, NY * FINE), interpolation=cv2.INTER_LINEAR)
        return self.shares

    def turn(self, t, dt):
        now = list(self.now(t))
        self.mix = MIX if len(now) == 1 else MIX_MANY
        self.glow += ((GLOW if t < story.FINALE else GLOW_FINALE) - self.glow) * (1 - math.exp(-dt / 0.3))
        near = cv2.resize(self.inks[now].sum(0), (NX, NY), interpolation=cv2.INTER_AREA)
        near = TURN_ALONE + np.minimum(2 * cv2.GaussianBlur(near, (0, 0), TURN_CELLS), 1)
        share = cv2.resize(1 - np.exp(-TURN * dt * near).astype(np.float32), (NX * FINE, NY * FINE), interpolation=cv2.INTER_LINEAR)
        for k in range(len(self.inks)):
            if k not in now:
                moved = share * self.inks[k]
                self.inks[k] -= moved
                for new in now:
                    self.inks[new] += moved * self.mixed[new]


def picture(liquid, t, width, height):
    """The ink as linear RGB, as large as the final picture."""
    def shown(v, fine):
        y0, x0 = (round(n * fine * (1 - 1 / MARGIN) / 2) for n in (NY, NX))
        return cv2.resize(v[y0:-y0, x0:-x0], (width, height), interpolation=cv2.INTER_CUBIC)
    shares = np.clip(np.stack([shown(v, FINE) for v in liquid.inks]), 0, 1)
    dye = np.minimum(shares.sum(0), 1)
    # mixed as screens show colours, so mixes stay bright
    screen = liquid.colours ** (1 / 2.2)
    colour = np.tensordot(shares, screen, (0, 0)) / np.maximum(shares.sum(0), 1e-4)[..., None]
    colour = np.clip(colour, 0, 1) ** 2.2
    dye = (dye * dye * (3 - 2 * dye))[..., None]
    q = -THICK * np.log(np.maximum(1 - dye * (1 - colour), 0.02))
    light = dye * colour * THICK * np.where(q > 1e-3, (1 - np.exp(-q)) / np.maximum(q, 1e-3), 1)
    stir = np.maximum(shown(cv2.GaussianBlur(liquid.stir, (0, 0), 1.2), 1), 0)
    light *= liquid.glow * (1 + STIR_GLOW * stir / np.sqrt(1 + stir * stir))[..., None]
    # the wet surface: ridges of ink catch a lamp from the upper left
    relief = cv2.GaussianBlur(dye[..., 0], (0, 0), width / 420)
    slope_y, slope_x = np.gradient(relief * width / 60)
    facing = np.clip(-0.6 * slope_x - 0.8 * slope_y, 0, None)
    light += (SHINE * (facing / (0.35 + facing)) ** 3 * dye[..., 0])[..., None] * (0.4 + 0.6 * colour)
    over = np.maximum(light - 2.5, 0).sum(-1, keepdims=True)    # very bright ink turns white
    return (light + 0.25 * over).astype(np.float32)


simulate = functools.partial(flow.simulate, liquid=Ink if story.LIQUID == "ink" else Inks, picture=picture)
