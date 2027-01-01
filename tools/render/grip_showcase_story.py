"""What happens when in the showcase clip (grip_showcase.py): shots, moves, presses, lights, words and hits.

The shots are takes with a clock of their own, and CUT says which piece of them runs when, how fast, and in front of which ink.
Everything else is in the clip's own time. All of it is a function of the time in seconds and needs only numpy, so the fluid (grip_showcase_film.py), the
sound (grip_showcase_sound.py) and the render read the same story and stay together. The music runs at 128 beats a minute
and every cut falls on one of its bars or half bars: bar(n) is when bar n starts.

The camera never moves: it sits at (0, -CAMERA_AWAY, 0) and looks along +Y, with X to the right and Z up. The controllers move
in front of it. With yaw, pitch and roll 0 a controller shows its face to the camera, shoulder buttons up.
"""
import math
import os
from typing import NamedTuple

import numpy as np

BEAT = 60 / 128
BAR = 4 * BEAT
SECONDS = 19 * BAR
CAMERA_AWAY = 360.0             # mm from the camera to the middle of the stage
LENS, SENSOR = 42.0, 36.0
ASPECT = 16 / 9
CENTRE_V = (0.0, -47.0, 27.0)   # the middle of a controller, in Grip.blend's mm
CENTRE_X = (0.0, -53.0, 28.0)
STICK_L, STICK_R = (-23.5, -52.5, 45.2), (34.0, -52.0, 45.2)    # the sticks turn about these


def bar(n, beats=0.0):
    return n * BAR + beats * BEAT


# ---------------------------------------------------------------- curves

def clamp(x):
    return min(max(x, 0.0), 1.0)


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def out(x):
    """Off like a shot, then a long glide."""
    return 1 - 2 ** (-7 * clamp(x)) * (1 - clamp(x))


def into(x):
    """The other way round: a slow start that ends at full speed, for the end of a shot."""
    return clamp(x) ** 3


def back(x):
    """Fast, a little too far, and back."""
    x = clamp(x) - 1
    return 1 + 2.4 * x ** 3 + 1.4 * x ** 2


def track(t, keys):
    """Value at t of keys (time, value, curve that leads to it)."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, a, *_), (t1, b, *curve) in zip(keys, keys[1:]):
        if t < t1:
            return a + (b - a) * (curve[0] if curve else smooth)((t - t0) / (t1 - t0))
    return keys[-1][1]


def hit(t, at, fade):
    """1 at the moment `at`, dying away in about `fade` seconds; 0 before."""
    return math.exp(-3 * (t - at) / fade) if t >= at else 0.0


def pulse(t, at, length):
    """Up and down once within `length` seconds."""
    x = (t - at) / length
    return math.sin(math.pi * x) ** 2 if 0 < x < 1 else 0.0


# ---------------------------------------------------------------- places

def turn(axis, degrees):
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[axis]
    m = np.eye(4)
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def shift(v):
    m = np.eye(4)
    m[:3, 3] = v
    return m


def about(point, m):
    return shift(point) @ m @ shift([-c for c in point])


def aim(point, yaw=0.0, pitch=0.0, roll=0.0, at=(0, 0, 0), spin=0.0):
    """Where a controller is when its `point` is at `at` on the stage. pitch leans its top edge towards the camera,
    spin turns it about the way its face looks."""
    return shift(at) @ turn("y", roll) @ turn("x", pitch) @ turn("z", yaw) @ turn("x", 90) @ turn("z", spin) @ shift([-c for c in point])


# ---------------------------------------------------------------- parts that move on their own

class Press(NamedTuple):
    part: str
    at: float
    length: float = 0.22


# On the clock of the takes.
CAPS = {"home cap", "abxy caps", "select caps", "dpad caps"}
CAP_TRAVEL, TRIGGER_TRAVEL, BUMPER_TRAVEL = 1.5, 1.6, 1.6         # mm; a bit more than the real 0.7, to be seen
WAVE_AT, WAVE_SPREAD, WAVE_LENGTH = 10.02, 0.42, 0.26              # a wave of presses over the face, left to right
TILT = 17.0
TRIGGER_PULLS = [Press("R2", 11.0), Press("L2", 11.125), Press("R4", 11.25), Press("L4", 11.375),
                 Press("R1", 11.5), Press("L1", 11.625), Press("R2", 11.75), Press("L2", 11.75)]
PRESSES = [Press("R2", 3.2, 0.26)] + TRIGGER_PULLS
STICK_TURNS = (10.0, 11.0, 2.0)          # from, to, turns


def stick_tilt(t, side):
    """(degrees, direction) of a stick: a circle each, against each other."""
    macro = 0.8 * TILT * pulse(t, 0.12, 0.95)
    if macro:
        return macro, 40 + 200 * t
    start, end, turns = STICK_TURNS
    x = (t - start) / (end - start)
    if 0 < x < 1:
        return TILT * min(1, 5 * x, 5 * (1 - x)), side * 360 * turns * x + 90
    return 0.0, 0.0


def part_matrix(leaf, part, pivot, t):
    """How a part has moved inside its controller at the time t of the clip."""
    t = take_at(t)[1]
    pressed = sum(pulse(t, p.at, p.length) for p in PRESSES if p.part == part)
    if leaf in CAPS:
        pressed += pulse(t, WAVE_AT + WAVE_SPREAD * (pivot[0] + 70) / 140, WAVE_LENGTH)
        return shift((0, 0, -CAP_TRAVEL * pressed))
    side = 1 if pivot[0] > 0 else -1
    if part in ("L2", "R2", "L4", "R4"):
        return shift(np.array((-side * 0.75, -0.2 if part[1] == "4" else -0.6, 0.35)) * TRIGGER_TRAVEL * pressed)
    if part in ("L1", "R1"):
        return shift((0, -BUMPER_TRAVEL * pressed, 0))
    if leaf in ("sticks", "dpad stick"):
        point = STICK_L if leaf == "sticks" and side < 0 else STICK_R
        if leaf == "dpad stick":
            point = (pivot[0], pivot[1], STICK_L[2])
        degrees, way = stick_tilt(t, side)
        return about(point, turn("z", way) @ turn("x", degrees) @ turn("z", -way))
    if leaf == "scrollwheel":
        return about(pivot, turn("x", -260 * smooth((t - 10.0) / 1.0) - 200 * smooth((t - 3.45) / 0.3)))
    return np.eye(4)


# ---------------------------------------------------------------- takes

class Actor(NamedTuple):
    """A controller on the stage."""
    model: str
    place: np.ndarray
    paint: str              # which colours, see PAINTS of grip_showcase.py
    parts: object = None    # how its parts move: None for part_matrix, or the time in the expansion clip
    wipe: tuple = None      # only what lies between these two x (in its own mm) is there; the cut glows


def shape_share(t):
    """How the hand it is made for changes: -1 small, 1 big."""
    return track(t, [(6.0, 0), (6.05, 0), (6.4, 1), (6.5, 1), (6.9, -1), (7.0, -1), (7.4, 1), (7.5, 1), (7.8, 0)])


def macro_stick(t):
    return [Actor("D", aim((34, -52, 60), 38 - 14 * t, -52 + 8 * t, 12, (6, -258 - 6 * t, -6)), "bone")]


def macro_grip(t):
    u = t - 2
    return [Actor("V", aim((62, -45, 12), -96 + 16 * u, 8, 0, (-10, -170 - 10 * u, -4 + 6 * u)), "blue")]


def macro_trigger(t):
    u = t - 3
    return [Actor("X", aim((40, -14, 22), 158 + 16 * u, 34, 8, (0, -220 - 14 * u, 0)), "graphite")]


def hero(t):
    """The drop: it falls in past the camera, spins, stops, turns on the next beat and is off."""
    yaw = track(t, [(4.0, -300), (4.75, -24, out), (5.0, -14, lambda x: x), (5.4, 30, out), (5.8, 42, lambda x: x), (6.0, 110, into)])
    pitch = track(t, [(4.0, 60), (4.7, -26, out), (5.0, -28), (5.4, -44, out), (6.0, -40)])
    roll = track(t, [(4.0, -40), (4.6, 8, out), (5.0, 5), (5.4, -10, out), (6.0, -14)])
    near = track(t, [(4.0, -330), (4.6, -36, out), (5.0, -44, lambda x: x), (5.4, -92, out), (5.8, -100, lambda x: x), (6.0, -130, into)])
    side = track(t, [(5.8, 0), (6.0, 90, into)])
    up = track(t, [(4.0, 40), (4.5, -16, out), (5.4, -14)])
    return [Actor("D", aim(CENTRE_X, yaw, pitch, roll, (side, near, up)), "bone")]


def reshape(t):
    u = t - 6
    yaw = track(t, [(6.0, 110), (6.4, 190, out), (7.75, 222, lambda x: x), (8.0, 270, into)])
    pitch = track(t, [(6.0, -30), (6.4, 26, out), (7.0, 20), (7.4, -8, out), (8.0, -14)])
    share = shape_share(t)
    return [Actor(("V shape", share), aim(CENTRE_V, yaw, pitch, 6 * math.sin(2 * u), (track(t, [(6.0, -80), (6.3, 0, out)]), -40 - 8 * u, -14)), "blue")]


LINE_UP = [("D", "bone", CENTRE_X), ("X", "graphite", CENTRE_X), ("V", "blue", CENTRE_V)]
SWAP_IN = 0.1           # s before its end in which each starts to turn away


def versions(t):
    """One after the other, each spun in by the one before."""
    i = min(int((t - 8) / 0.5), 2)
    u = t - 8 - 0.5 * i
    model, paint, centre = LINE_UP[i]
    yaw = 44 * u + track(u, [(0, -90), (0.3, -10, out), (0.5 - SWAP_IN, -8), (0.5, 68, into)])      # never quite still
    near = track(u, [(0, -90), (0.3, -12, out)]) - 50 * u
    return [Actor(model, aim(centre, yaw, [-18, -30, -24][i] + 26 * u, [6, -8, 5][i], (0, near, -26)), paint)]


def controls(t):
    if t < 11:
        u = t - 10
        yaw = track(t, [(10.0, -90), (10.35, -10, out), (10.85, 12, lambda x: x), (11.0, 90, into)])
        pitch = track(t, [(10.0, -10), (10.35, -34, out), (11.0, -42)])
        model = "D" if t < 10.5 else "D stick"
        return [Actor(model, aim((0, -47, 50), yaw, pitch, -6 + 10 * u, (0, -120 - 20 * u, -4)), "bone")]
    u = t - 11
    yaw = track(t, [(11.0, 90), (11.3, 168, out), (11.85, 192, lambda x: x), (12.0, 270, into)])
    pitch = track(t, [(11.0, 0), (11.3, 46, out), (12.0, 38)])
    return [Actor("D stick", aim((0, -34, 27), yaw, pitch, 5 - 8 * u, (0, -105 - 14 * u, -4)), "bone")]


GRID_WIPE = (12.10, 12.70)      # from, to: a line of light runs over the solid top and leaves the grid behind it
ALL_LEFT, ALL_RIGHT = -200.0, 200.0


def grid_reveal(t):
    yaw = track(t, [(12.0, -90), (12.35, -18, out), (13.0, 6, lambda x: x)])
    pitch = track(t, [(12.0, -16), (12.35, -30, out), (13.0, -24, lambda x: x)])
    place = aim(CENTRE_V, yaw, pitch, -7 + 6 * (t - 12), (0, -92 - 14 * (t - 12), -2))
    line = track(t, [(GRID_WIPE[0], -92), (GRID_WIPE[1], 92)])
    actors = []
    if line > -92:
        actors.append(Actor("V hollow", place, "blue", None, (ALL_LEFT, line)))
    if line < 92:
        # a hair bigger: where both models have the same surface, the cut one would hide the other
        actors.append(Actor("V", place @ about(CENTRE_V, np.diag([1.003, 1.003, 1.003, 1])), "blue", None, (line, ALL_RIGHT)))
    return actors


def grid_near(t):
    """Close along the grid, from the D-pad to the buttons on the right."""
    u = t - 13
    point = (track(t, [(13.0, -34), (14.0, 26, lambda x: x)]), -44, 50)
    return [Actor("V hollow", aim(point, 20 - 34 * u + 60 * into((u - 0.8) / 0.2), -34 - 8 * u, 10 - 14 * u, (0, -226, 0)), "blue")]


def texture(t):
    u = t - 14
    return [Actor("D fill", aim((-58, -56, 14), 64 + 50 * out(u / 0.5), 6 + 10 * u, 6, (4, -186 + 30 * u, 0)), "bone")]


def explosion_time(t):
    """The time in the expansion clip: open within a beat, hang there, slam shut."""
    return track(t, [(15.0, 0.5), (15.75, 3.4, lambda x: 1 - (1 - x) ** 2.2), (17.0, 4.3, lambda x: x), (17.5, 8.55, into)])


def explode(t):
    spin = track(t, [(15.0, -110), (15.7, 18, out), (17.0, 58, lambda x: x), (17.5, 360, into)])
    pitch = track(t, [(15.0, -30), (15.7, -66, out), (17.0, -74, lambda x: x), (17.5, -30, into)])
    roll = track(t, [(15.0, -20), (15.7, 9, out), (17.0, 4), (17.5, 0)])
    away = track(t, [(15.0, -50), (15.7, 112, out), (17.0, 88, lambda x: x), (17.5, -20, into)])
    return [Actor("exploded", aim((0, -47, 42), 0, pitch, roll, (0, away, -18), spin), "blue", explosion_time(t))]


def finale(t):
    """All three: D lands on the beat, the others come in on the half beats behind it."""
    out_of_sight = 260
    drift = track(t, [(17.5, -12), (18.5, 6, lambda x: x), (20.0, 18, lambda x: x)])
    yaw = track(t, [(17.5, -95), (17.95, -16, out)])
    pitch = track(t, [(17.5, 20), (17.95, -34, out)])
    near = track(t, [(17.5, -150), (17.95, -40, out), (18.9, 44)])
    actors = [Actor("D", aim(CENTRE_X, yaw + drift, pitch, 0, (0, near, track(t, [(17.5, -74), (17.9, -46, out)]))), "bone")]
    if t >= 17.75:
        x = track(t, [(17.75, -out_of_sight), (18.3, -104, out)])
        actors.append(Actor("V", aim(CENTRE_V, track(t, [(17.75, -160), (18.4, 26, out)]) + drift, -24, -10, (x, 130, -4)), "blue"))
    if t >= 18.0:
        x = track(t, [(18.0, out_of_sight), (18.5, 104, out)])
        actors.append(Actor("X", aim(CENTRE_X, track(t, [(18.0, 160), (18.6, -38, out)]) + drift, -24, 10, (x, 130, -4)), "graphite"))
    return actors


# ---------------------------------------------------------------- the cut

class Piece(NamedTuple):
    """From `at` on the clip shows the take from `first` to `last` of its own clock, in the time there is until the next piece.
    ink is the colour behind it; without one the take before goes on, only at another speed."""
    at: float
    take: object
    first: float
    last: float
    ink: str = None


CUT = [Piece(bar(0), macro_stick, 0, 1, "pink"), Piece(bar(1), macro_grip, 2, 3, "teal"), Piece(bar(1.5), macro_trigger, 3, 3.5, "violet"),
       Piece(bar(2), hero, 4, 5, "pink"), Piece(bar(3), hero, 5, 6), Piece(bar(4), reshape, 6, 8, "teal"),
       Piece(bar(6), versions, 8, 8.5, "violet"), Piece(bar(7), versions, 8.5, 9, "red"), Piece(bar(7.5), versions, 9, 9.5, "cyan"),
       Piece(bar(8), controls, 10, 11, "blue"), Piece(bar(9), controls, 11, 12, "rose"),
       Piece(bar(10), grid_reveal, 12, 13, "violet"), Piece(bar(11), grid_near, 13, 14, "teal"), Piece(bar(13), texture, 14, 14.5, "blue"),
       Piece(bar(14), explode, 15, 17, "rose"), Piece(bar(15.5), explode, 17, 17.5),
       Piece(bar(16), finale, 17.5, 18.5, "pink"), Piece(bar(17), finale, 18.5, 20)]
JUMPS = [p.at for p in CUT if p.ink]        # where the picture jumps: nothing really moved there
FINALE = bar(16)                            # from here on every controller brings ink of its own
FINALE_INKS = {"D": "pink", "V": "cyan", "X": "amber"}


def take_at(t):
    """(the piece that runs at the time t of the clip, the time on the clock of its take)."""
    i = max(k for k, p in enumerate(CUT) if t >= p.at - 1e-6 or k == 0)
    piece, end = CUT[i], (CUT[i + 1].at if i + 1 < len(CUT) else SECONDS)
    s = piece.first + (piece.last - piece.first) * (t - piece.at) / (end - piece.at)
    return piece, min(max(s, piece.first), piece.last - 1e-6)


def when(s):
    """When the clip shows the time s of the takes; None if that was cut out."""
    for piece, end in zip(CUT, [p.at for p in CUT[1:]] + [SECONDS]):
        if piece.first <= s < piece.last:
            return piece.at + (end - piece.at) * (s - piece.first) / (piece.last - piece.first)


def scene_at(t):
    """The actors on the stage at t."""
    piece, s = take_at(t)
    return piece.take(s)


def same_take(a, b):
    """Whether nothing jumps between the times a and b."""
    return not any(a < j - 1e-6 <= b for j in JUMPS)


# ---------------------------------------------------------------- the fluid

class Word(NamedTuple):
    text: str
    start: float
    end: float                      # from here on the fluid takes it along
    x: float = 0.5                  # its middle, in shares of the picture (y from the top)
    y: float = 0.27
    height: float = 0.42            # of its capitals, in picture heights
    nm: float = 330.0               # thickness of the film in its letters


class Ring(NamedTuple):
    """A blow into the film: pushes it outwards and leaves a ring of new film."""
    at: float
    strength: float
    x: float = 0.5
    y: float = 0.5


WORDS = [
    Word("GRIP", bar(2), bar(3, -0.25), height=0.52, y=0.33), Word("D", bar(6), bar(7) - 0.1, height=0.94, y=0.44),
    Word("X", bar(7), bar(7.5) - 0.1, height=0.94, y=0.44), Word("V", bar(7.5), bar(8) - 0.1, height=0.94, y=0.44),
]
RINGS = [Ring(bar(2), 1.5), Ring(bar(3), 0.6), Ring(bar(4), 0.5), Ring(bar(6), 0.7), Ring(bar(7), 0.7), Ring(bar(7.5), 0.7), Ring(bar(8), 0.6),
         Ring(bar(9), 0.5), Ring(bar(13), 0.6), Ring(bar(14), 1.6), Ring(bar(16), 1.7), Ring(bar(16, 1), 0.7, 0.2), Ring(bar(16, 2), 0.7, 0.8),
         Ring(bar(17), 1.0)]

# What the words are made of: solid letters of matte "glass" or "chrome" between the film and the controllers, or the "film"
# itself, as in the first version of the clip (set LETTERS=film to get that one).
LETTERS = os.environ.get("LETTERS", "chrome")
SOLID = LETTERS != "film"
LETTERS_BEHIND = 150.0              # mm from the middle of the stage to the solid letters
SOLID_WORD, SOLID_LETTER = (0.21, 0.145), (0.36, 0.22)      # (height, y) of solid words, and of single letters
LETTER_IN, LETTER_OUT, LETTER_NEXT = 0.42, 0.35, 0.025                              # s


def letter_poses(t, advance):
    """The solid letters on the stage at t: {(word, letter): (character, 4x4 matrix)}. A letter is 1 high and starts at
    its pen position; advance(character) is how far the pen moves on."""
    poses = {}
    if not SOLID:
        return poses
    high = (CAMERA_AWAY + LETTERS_BEHIND) * SENSOR / LENS / ASPECT
    for w, word in enumerate(WORDS):
        if not word.start <= t < word.end + LETTER_OUT + 0.3:
            continue
        single = len(word.text) == 1
        height, y = SOLID_LETTER if single else SOLID_WORD
        size = height * high
        steps = [advance(c) + 0.05 for c in word.text]
        pen = -(sum(steps) - 0.05) / 2
        for i, (c, step) in enumerate(zip(word.text, steps)):
            middle, pen = pen + step / 2, pen + step
            if c == " ":
                continue
            come = back((t - word.start - LETTER_NEXT * i) / LETTER_IN)
            go = into((t - word.end - LETTER_NEXT * i) / LETTER_OUT) if not single else into((t - word.end) / 0.1)
            if t < word.start + LETTER_NEXT * i or go >= 1:
                continue
            side = 1 if i % 2 else -1
            sway = math.sin(2.1 * t + 0.8 * i)
            yaw = side * 100 * (1 - come) + 7 * sway + side * 110 * go
            pitch = 5 * math.cos(1.7 * t + 0.6 * i) - 50 * go
            place = np.eye(4)
            place[:3, :3] = turn_z(yaw) @ turn_x(pitch) @ UPRIGHT * size * max(0.02, (0.35 + 0.65 * come) * (1 - go))
            place[:3, 3] = (middle * size * (1 + 0.5 * go), LETTERS_BEHIND - 40 * (1 - come),
                            (0.5 - y) * high + 0.03 * size * sway + 0.8 * size * (1 - come) + 0.9 * size * go)
            shift = np.eye(4)
            shift[:3, 3] = (-(step - 0.05) / 2, -0.5, 0)            # turn about the middle of the letter
            poses[w, i] = (c, place @ shift)
    return poses


def turn_x(degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def turn_z(degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


UPRIGHT = np.array([[1.0, 0, 0], [0, 0, -1], [0, 1, 0]])            # text lies on its back; this stands it up

# Behind the controllers: glowing "ink" in one colour at a time, "inks" in several colours at once, or a "film" of soap.
LIQUID = os.environ.get("LIQUID", "ink")


def thinning(t):
    """How much faster than usual the liquid thins out. The film clears the stage for the hollow case and for the end title."""
    if LIQUID != "film":
        return 1 - 0.5 * smooth((t - FINALE) / 0.5)        # the last mix stays on
    return 1 + 1.2 * (bar(10) <= t < bar(13)) + 3.0 * smooth((t - bar(17) + 0.3) / 0.6)


# ---------------------------------------------------------------- light

# The parts of the music: the first drop, the break, the second drop, the breath before the slam, the title, the last hit.
DROP, BREAK, SECOND_DROP, SUCK, SLAM, LAST, END = bar(2), bar(10), bar(14), bar(15.5), bar(16), bar(17), bar(18)
KICKS = [bar(0, i) for i in range(8, 76) if not (40 <= i < 56 or 62 <= i < 64 or i in (23, 39) or 72 < i)]
SNARES = [k for k in KICKS if round(k / BEAT) % 2]
LAMPS = [bar(10, 2 * i) for i in range(6)]              # the lamps in the hollow case swell
FLASHES = [(DROP, 1.0), (SECOND_DROP, 0.8), (SLAM, 1.0), (LAST, 0.5)]


class Light(NamedTuple):
    """Strength of each lamp (1 = its normal strength), and where the sweeping strip is (-1 left to 1 right)."""
    key: float
    rim: float
    top: float
    low: float
    sweep: float
    sweep_x: float
    film: float
    inside: float       # the lamps in the hollow case
    rays: float = 0.0   # the light that leaves its grid in straight rays, seen in the haze


def light_at(t):
    beat = max(hit(t, k, 0.35) for k in KICKS)
    snare = max(hit(t, s, 0.25) for s in SNARES)
    piece, s = take_at(t)
    x = (s - piece.first) / (piece.last - piece.first)
    if t < DROP:
        return Light(0.02, 0.75 if piece.take is macro_grip else 0.25, 0.05, 0.25, 0.6 if piece.take is macro_stick else 1.0, -1.25 + 2.5 * x, 0.5, 0)
    if piece.take in (grid_reveal, grid_near):
        glow = 0.55 + 0.6 * max(hit(t, at, 0.8) for at in LAMPS)
        return Light(0.8, 1.1, 1.0, 0.6, 0.8, -0.5 + x, 0.9, glow)
    fade = 1 - smooth((t - SECONDS + 0.65) / 0.6)
    sweep_x = -1.3 + 2.6 * ((t / BAR) % 1)
    key, top, low, sweep = (0.4, 0.75, 0.4, 0.6) if piece.take is finale else (1, 1, 1, 1)     # the white top face would lose its print lines
    return Light((0.55 + 0.25 * beat) * key * fade, (0.9 + 0.8 * snare) * fade, (0.8 + 0.4 * beat) * top * fade,
                 (0.7 + 0.5 * beat) * low * fade, 0.8 * sweep * fade, sweep_x, fade, 0)
