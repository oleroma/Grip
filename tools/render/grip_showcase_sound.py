r"""The soundtrack of the showcase clip (grip_showcase.py): dark techno at 128 beats a minute with an acid
line in the manner of a TB-303 and drums in the manner of a TR-909, and a sound for everything that
moves, both timed by grip_showcase_story.py. The music is synthesized here; the clicks and slams are recordings, see
grip_showcase_sounds/readme.md.

  python tools/render/grip_showcase_sound.py out.wav        (needs numpy, scipy and numba)
"""
import math
import os
import sys

import numpy as np
from numba import njit
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grip_showcase_story as story
from grip_showcase_story import BAR, BEAT, bar

RATE = 48000
LENGTH = round(story.SECONDS * RATE)
TAIL = 4 * RATE
RECORDINGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "grip_showcase_sounds")
rng = np.random.default_rng(7)

DROP, BREAK, SECOND_DROP, SUCK, SLAM, LAST, END = story.DROP, story.BREAK, story.SECOND_DROP, story.SUCK, story.SLAM, story.LAST, story.END
SIXTEENTH = BEAT / 4
ROOT = 29                                   # F1
# (sixteenth of two bars, semitones above the root) of the bass; the kick has the first of every four for itself
BASS = [(s, 0) for s in range(32) if s % 4] + [(27, 12), (30, 3), (31, 1)]
# The acid line, a bar of sixteenths as on a TB-303: (semitones above F2 or None, accent, slide into the next).
ACID = [[(0, 1, 0), (0, 0, 0), (12, 0, 1), (0, 0, 0), (None, 0, 0), (3, 1, 1), (0, 0, 0), (0, 1, 0),
         (0, 0, 0), (None, 0, 0), (0, 0, 1), (-2, 1, 1), (0, 0, 0), (0, 0, 0), (1, 1, 1), (0, 0, 0)],
        [(0, 1, 0), (0, 0, 0), (12, 0, 1), (0, 0, 0), (None, 0, 0), (3, 1, 1), (0, 0, 0), (0, 1, 0),
         (0, 0, 0), (7, 0, 1), (6, 1, 1), (3, 0, 0), (3, 1, 1), (0, 0, 1), (1, 1, 1), (0, 0, 0)]]
STAB = (53, 56, 60, 63, 67)                 # F minor 9
ACID_GAIN = 1.9
STAB_STEPS = {0: (3, 11), 1: (3, 9, 14)}    # sixteenths, in even and odd bars


# ---------------------------------------------------------------- tools

def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def seconds(length):
    return np.arange(round(length * RATE)) / RATE


def band(x, low=None, high=None, order=2):
    kind, edge = ("band", (low, high)) if low and high else ("high", low) if low else ("low", high)
    return sosfilt(butter(order, np.array(edge) / (RATE / 2), kind, output="sos"), x)


@njit(cache=False)
def _filter(x, edge, resonance):
    """A state variable low-pass whose edge may move with every sample, like the filter of an analogue synth."""
    out = np.empty_like(x)
    a = b = 0.0
    k = 2 - 2 * resonance
    for i in range(len(x)):
        g = math.tan(math.pi * min(edge[i], 0.45 * 48000) / 48000)
        h = (x[i] - a * (g + k) - b) / (1 + g * (g + k))
        v = g * h + a
        a = v + g * h
        w = g * v + b
        b = w + g * v
        out[i] = math.tanh(w)
    return out


@njit(cache=False)
def _acid(pitch, gate, accent, edge, resonance, rate):
    """A TB-303 voice: a saw through a ladder of four low-passes that nearly sings by itself. Its envelope opens the filter
    at every note that isn't slid into; accents open it further and quicker, and add up when they follow each other."""
    out = np.empty(len(pitch))
    a = b = c = d = phase = env = loud = extra = 0.0
    f, before = pitch[0], False
    for i in range(len(pitch)):
        f += (pitch[i] - f) * (1 - math.exp(-1 / (0.018 * rate)))
        if gate[i] and not before:
            env = 1.0
        before = gate[i]
        env *= math.exp(-1 / ((0.07 if accent[i] else 0.16) * rate))
        extra += ((env if accent[i] else 0.0) - extra) * (1 - math.exp(-1 / ((0.004 if accent[i] else 0.09) * rate)))
        loud += ((1.0 if gate[i] else 0.0) - loud) * (1 - math.exp(-1 / ((0.0015 if gate[i] else 0.006) * rate)))
        step = f / rate
        phase += step
        phase -= math.floor(phase)
        x = 1 - 2 * phase
        if phase < step:
            u = phase / step
            x += 2 * u - u * u - 1
        elif phase > 1 - step:
            u = (phase - 1) / step
            x += u * u + 2 * u + 1
        e = min(edge[i] * 2 ** (1.7 * env + 0.8 * extra), 2100.0)     # never so high that it whistles
        g = 1 - math.exp(-2 * math.pi * e / rate)
        k = (4.05 + 0.9 * min(e / 3000, 1.0)) * resonance[i] * (1 + 0.06 * extra)
        a += g * (math.tanh(0.16 * x - k * (d - 0.02 * x)) - math.tanh(a))
        b += g * (math.tanh(a) - math.tanh(b))
        c += g * (math.tanh(b) - math.tanh(c))
        d += g * (math.tanh(c) - math.tanh(d))
        out[i] = 4 * d * loud * (1 + 0.9 * extra)
    return out


def analogue(x, edge, resonance=0.2, steep=True):
    edge = np.broadcast_to(np.asarray(edge, float), x.shape).copy()
    x = _filter(x.astype(float), edge, resonance)
    return _filter(x, edge, 0.0) if steep else x


def noise(length):
    return rng.standard_normal(round(length * RATE))


def saw(freq, length, detune=(0.0,)):
    """A saw with its corners rounded off, so that it doesn't alias; freq may glide."""
    n = round(length * RATE)
    freq = np.broadcast_to(np.asarray(freq, float), n)
    out = np.zeros(n)
    for cents in detune:
        step = freq * 2 ** (cents / 1200) / RATE
        phase = (np.cumsum(step) + rng.random()) % 1
        s = 2 * phase - 1
        near, late = phase < step, phase > 1 - step
        x = phase[near] / step[near]
        s[near] -= 2 * x - x * x - 1
        x = (phase[late] - 1) / step[late]
        s[late] -= x * x + 2 * x + 1
        out += s
    return out / math.sqrt(len(detune))


def sine(freq, length):
    return np.sin(2 * np.pi * np.cumsum(np.broadcast_to(np.asarray(freq, float), round(length * RATE))) / RATE)


def fade(x, attack=0.002, release=0.01):
    a, r = max(1, round(attack * RATE)), max(1, round(release * RATE))
    x = x.copy()
    x[:a] *= np.linspace(0, 1, a)[:len(x)]
    x[-r:] *= np.linspace(1, 0, r)[-len(x):]
    return x


def dies(length, tau):
    return np.exp(-seconds(length) / tau)


def recording(name, pitch=1.0):
    """One of the recorded sounds; pitch 0.5 plays it at half speed, an octave lower."""
    x = wavfile.read(os.path.join(RECORDINGS, name + ".wav"))[1] / 32768
    return np.interp(np.arange(0, len(x) - 1, pitch), np.arange(len(x)), x)


class Track:
    def __init__(self):
        self.sound = np.zeros((LENGTH + TAIL, 2))

    def add(self, at, x, gain=1.0, pan=0.0):
        """pan: -1 left to 1 right. x may have two channels of its own."""
        start = round(at * RATE)
        if start < 0:
            x, start = x[-start:], 0
        x = x[:len(self.sound) - start]
        angle = (pan + 1) * math.pi / 4
        sides = np.array([math.cos(angle), math.sin(angle)]) * math.sqrt(2)
        self.sound[start:start + len(x)] += gain * (x if x.ndim == 2 else x[:, None]) * sides


def hall(length, tau, low=250, high=6000):
    """The echo of a room, for wet()."""
    x = np.stack([band(noise(length), low, high) for _ in range(2)], 1) * dies(length, tau)[:, None]
    x[:round(0.015 * RATE)] = 0
    return x / np.sqrt((x ** 2).sum(0))


def wet(x, room):
    return np.stack([fftconvolve(x[:, c], room[:, c])[:len(x)] for c in range(2)], 1)


def echoes(x, time, again=0.55, count=7):
    """A tape delay from side to side, darker with every repeat."""
    out, one = np.zeros_like(x), x
    n = round(time * RATE)
    for _ in range(count):
        one = again * np.stack([band(one[:, 1 - c], 180, 2600, 1) for c in range(2)], 1)
        one = np.concatenate([np.zeros((n, 2)), one[:-n]])
        out += one
    return out


# ---------------------------------------------------------------- instruments

def kick():
    """The 909's: a sine that drops fast into a round, driven body, and a click in front."""
    t = seconds(0.46)
    body = sine(49 + 175 * np.exp(-t / 0.013) + 62 * np.exp(-t / 0.05), 0.46) * np.where(t < 0.06, 1, np.exp(-(t - 0.06) / 0.13))
    click = band(noise(0.46), 1500, 8000) * np.exp(-t / 0.0035) + np.exp(-t / 0.0012)
    return fade(np.tanh(2.4 * body + 0.6 * click), 0.0002, 0.05)


def clap():
    """Three quick claps and the room behind the fourth."""
    x = np.zeros(round(0.45 * RATE))
    raw = band(noise(0.45), 850, 3200) + 0.35 * band(noise(0.45), low=3200)
    for start in (0, 0.010, 0.020, 0.030):
        n = round(start * RATE)
        x[n:] += (raw * dies(0.45, 0.0055 if start < 0.03 else 0.085))[:len(x) - n]
    return np.tanh(1.6 * x)


def snare():
    """Two drum heads that fall in pitch, and the rattle of the wires."""
    t = seconds(0.26)
    heads = sine(185 + 120 * np.exp(-t / 0.012), 0.26) * np.exp(-t / 0.055) + 0.6 * sine(330 + 160 * np.exp(-t / 0.010), 0.26) * np.exp(-t / 0.035)
    wires = band(noise(0.26), 1200, 9000) * np.exp(-t / 0.075)
    return fade(np.tanh(1.5 * heads + 0.8 * wires), 0.0004, 0.02)


def rimshot():
    t = seconds(0.06)
    x = sum(g * np.sin(2 * np.pi * f * t) for f, g in ((220, 0.6), (500, 1.0), (950, 0.8))) * np.exp(-t / 0.009)
    return fade(band(np.tanh(4 * x), low=350), 0.0002, 0.01)


def tom(freq):
    t = seconds(0.40)
    x = sine(freq * (1 + 0.55 * np.exp(-t / 0.03)), 0.40) + 0.45 * sine(1.5 * freq * (1 + 0.4 * np.exp(-t / 0.02)), 0.40) * np.exp(-t / 0.06)
    return fade(np.tanh(1.8 * x * np.exp(-t / 0.12) + 0.25 * band(noise(0.40), 400, 5000) * np.exp(-t / 0.012)), 0.0005, 0.04)


def metal(length, tau, low):
    """A cymbal the way drum machines make it: squares that don't fit together, and noise, as grainy as 6 bits sound."""
    t = seconds(length)
    x = sum(np.sign(np.sin(2 * np.pi * f * 1.9 * t + i)) for i, f in enumerate((205.3, 304.4, 369.6, 522.7, 540.0, 800.0))) / 6
    x = band(0.8 * x + noise(length), low=low, order=4) * dies(length, tau)
    x /= np.abs(x).max()
    return fade(0.85 * x + 0.15 * np.round(x * 32) / 32, 0.0006, 0.01) * 2.2


def boom(size=1.0):
    """The low end of a hit: a sub that falls, under a recorded slam."""
    t = seconds(2.4)
    sub = np.tanh(1.8 * sine(31 + 60 * np.exp(-t / 0.13), 2.4) * np.exp(-t / (0.6 * size)))
    air = analogue(noise(2.4), 200 + 6000 * np.exp(-t / 0.16)) * np.exp(-t / (0.45 * size))
    x = sub + 0.55 * air
    slam = recording("boom", 0.6)
    x[:len(slam)] += 0.9 * slam
    return fade(np.tanh(x), 0.0005, 0.3)


def rush(length, peak=0.7, low=180, high=3500):
    """Air going by, from one side to the other: dark, and loudest at `peak` of its length."""
    x = np.linspace(0, 1, round(length * RATE))
    swell = np.where(x < peak, (x / peak) ** 2.5, ((1 - x) / (1 - peak)) ** 1.6)
    out = np.stack([analogue(noise(length), low + (high - low) * swell ** 1.5, 0.35) for _ in range(2)], 1) * swell[:, None]
    return out * np.stack([np.cos(x * np.pi / 2), np.sin(x * np.pi / 2)], 1) * 2.2


def riser(length, high=9000):
    x = np.linspace(0, 1, round(length * RATE))
    beat = 0.45 + 0.55 * np.abs(np.sin(np.pi * x * length / SIXTEENTH)) ** 0.5
    air = np.stack([analogue(noise(length), 150 * (high / 150) ** x, 0.5) for _ in range(2)], 1)
    tone = analogue(saw(hz(41) * 2 ** (x ** 2), length, (-14, -5, 6, 13)), 200 * 20 ** x, 0.4)
    return (air + 0.5 * tone[:, None]) * (x ** 2 * beat)[:, None]


# ---------------------------------------------------------------- the piece

def playing(t):
    """Whether the groove runs at t."""
    return DROP - 1e-6 <= t < BREAK - 1e-6 or SECOND_DROP - 1e-6 <= t < SUCK - 1e-6 or SLAM - 1e-6 <= t < END - 1e-6


def sixteenths():
    """(time, number in its bar, number of the bar) of all sixteenths with the groove running."""
    for i in range(round(story.SECONDS / SIXTEENTH)):
        if playing(i * SIXTEENTH):
            yield i * SIXTEENTH, i % 16, i // 16


def kicks():
    d, k = Track(), kick()
    for t in story.KICKS:
        d.add(t, k, 0.95)
    return d.sound


def drums():
    d, c, s = Track(), clap(), snare()
    rim = rimshot()
    for t in story.SNARES:
        d.add(t, c, 0.40)
    for t, i, n in sixteenths():
        late = 0.007 if i % 2 else 0                # a little swing
        d.add(t + late, metal(0.07, 0.020 + 0.008 * rng.random(), 7500), (0.075, 0.035, 0.0, 0.05)[i % 4] * rng.uniform(0.85, 1.1), 0.2)
        if i % 4 == 2:                              # the open hat between the kicks
            d.add(t, metal(0.22, 0.085, 6200), 0.15, -0.1)
        if n >= 4 and i in (3, 6, 11, 14):
            d.add(t + late, rim, 0.13 if i in (3, 11) else 0.08, 0.45)
        if (n >= 14 or 6 <= n < 10) and i % 2 == 0:     # the ride opens the later parts up
            d.add(t, metal(0.60, 0.20, 4200), 0.055 if i % 4 else 0.035, 0.35)
    for t in (DROP, bar(6), SECOND_DROP, SLAM, LAST, END):      # crash
        d.add(t, metal(2.0, 0.55, 3200), 0.17, -0.25)
    for n in (bar(4), bar(6), bar(8), bar(10), LAST):   # a run over the toms into the next part
        for i, f in ((3, 165), (2.5, 165), (2, 125), (1, 92)):
            d.add(n - i * SIXTEENTH, tom(f), 0.21, 0.6 * (f - 125) / 40)
    for n in (bar(6), bar(10)):                     # the kick drops out for a beat
        for i, gain in enumerate((0.6, 0.5, 0.8, 1.0)):
            d.add(n - BEAT + i * SIXTEENTH, s, 0.26 * gain)
    start = bar(12)                                 # the snare roll into the second drop: beats, eighths, sixteenths, thirty-seconds
    for i in range(60):
        x = i / 60
        if i % (4 if i < 16 else 2 if i < 40 else 1):
            continue
        d.add(start + i * SIXTEENTH / 2, analogue(s, 900 + 11000 * x ** 1.5), 0.10 + 0.26 * x ** 1.4)
    return d.sound


def rumble(k):
    """What makes it techno: the echo of the kick in a big dark room, as the low end between the kicks."""
    x = wet(k, hall(1.6, 0.34, 32, 220))
    x = np.stack([band(np.tanh(1.6 * x[:, 0] / np.abs(x).max()), 30, 120)] * 2, 1)
    return x / np.abs(x).max()


def duck(depth=0.9, length=0.30):
    """Everything else makes room for the kick."""
    gain = np.ones(LENGTH + TAIL)
    t = seconds(length)
    dip = 1 - depth * np.cos(np.pi / 2 * np.clip(t / length, 0, 1)) ** 1.5 * np.clip(t / 0.003, 0, 1)
    for at in story.KICKS:
        n = round(at * RATE)
        gain[n:n + len(dip)] = np.minimum(gain[n:n + len(dip)], dip)
    return gain[:, None]


def opening(t):
    """How far the filters are open at t, 0 to 1: they open through each part of the piece."""
    return story.track(t, [(DROP, 0.15), (bar(6), 0.45), (BREAK, 0.8), (BREAK + 0.01, 0.1), (SECOND_DROP, 0.75), (SUCK, 0.95), (LAST, 0.85), (END, 1.0)])


def bass():
    b = Track()
    notes = dict(BASS)
    for t, i, n in sixteenths():
        step = i + 16 * (n % 2)
        if step not in notes:
            continue
        f, length = hz(ROOT + notes[step]), 0.105
        x = saw(f, length, (-7, 7)) + 0.8 * np.sign(sine(f, length)) * 0.6
        edge = 120 + (420 + 1900 * opening(t) * (1.3 if i % 4 == 2 else 0.8)) * dies(length, 0.035)
        x = np.tanh(2.2 * analogue(x, edge, 0.45)) + 0.55 * sine(f, length)
        b.add(t, fade(x, 0.003, 0.015), 0.30)
    return b.sound


def acid():
    """The line of a TB-303 through a fuzz: closed at first, open at the drops, and always low and round."""
    twice = 2 * RATE
    n = round(story.SECONDS * twice)
    pitch, gate, accent = np.full(n, hz(ROOT + 12)), np.zeros(n, np.bool_), np.zeros(n, np.bool_)
    for i in range(round(story.SECONDS / SIXTEENTH)):
        t = i * SIXTEENTH
        if not bar(3) - 1e-6 <= t < END - 1e-6 or SUCK - 1e-6 <= t < SLAM - 1e-6:
            continue
        note, loud, slide = ACID[(i // 16) % 2][i % 16]
        a, z = round(t * twice), round((t + SIXTEENTH) * twice)
        if note is None:
            continue
        pitch[a:] = hz(ROOT + 12 + note)
        gate[a:z if slide else a + round(0.56 * (z - a))] = True
        accent[a:z] = bool(loud)
    t = np.arange(n) / twice
    edge = np.interp(t, [bar(3), bar(6), bar(8), BREAK, BREAK + 0.01, bar(12), SECOND_DROP, SUCK, SLAM, LAST, END], np.log(
        [140, 240, 320, 430, 170, 300, 620, 560, 420, 500, 620]))
    edge = np.exp(edge) * (1 + 0.18 * np.sin(2 * np.pi * t / (2.5 * BAR)))
    resonance = np.interp(t, [bar(3), bar(6), BREAK, bar(12), SECOND_DROP, END], [0.74, 0.80, 0.84, 0.84, 0.89, 0.87])
    x = _acid(pitch, gate, accent, edge, resonance, float(twice))
    x = sosfilt(butter(1, 260 / RATE, "high", output="sos"), x)          # less of the low end, so that the fuzz bites on the squelch
    x = sosfilt(butter(2, 3200 / RATE, output="sos"), np.tanh(2.4 * x))[::2]
    x = band(x, low=130)
    level = np.interp(np.arange(len(x)) / RATE, [bar(3), bar(4), bar(6), BREAK, BREAK + 0.2, SECOND_DROP], [0.35, 0.7, 0.9, 1.0, 0.85, 1.0])
    a = Track()
    a.add(0, x * level, 0.20)
    return a.sound


def stabs():
    """A minor chord through a filter, thrown into a delay and a hall."""
    c = Track()

    def stab(t, gain, length=0.26, bright=None):
        bright = opening(t) if bright is None else bright
        edge = 240 + 3400 * bright ** 1.4 * dies(length, 0.06) + 500 * bright
        for side in (-1, 1):
            x = sum(saw(hz(n) * (1 + 0.0012 * side), length, (-11, 0, 9)) for n in STAB) / 3
            x = band(analogue(x, edge, 0.5), low=170)
            c.add(t, fade(np.tanh(1.5 * x) * dies(length, 0.10), 0.002, 0.03), gain, 0.8 * side)
    for t, i, n in sixteenths():
        if n >= 3 and i in STAB_STEPS[n % 2]:
            stab(t, 0.15)
    for n, steps in ((10, (0, 6)), (11, (0, 11)), (12, (0, 6, 11)), (13, (0, 3, 6, 9, 11))):
        for i in steps:
            t = bar(n) + i * SIXTEENTH
            stab(t, 0.15, 0.3, 0.15 + 0.55 * (t - BREAK) / (SECOND_DROP - BREAK))
    for t in (SECOND_DROP, SLAM, LAST, END):
        stab(t, 0.20, 1.2, 0.9)
    return c.sound


def drone():
    """The dark floor under it all: loud in the intro and the break, felt in the rest."""
    d = Track()
    length = story.SECONDS
    t = seconds(length)
    level = np.interp(t, [0, 0.8, DROP - 0.2, DROP, BREAK - 0.1, BREAK + 0.4, SECOND_DROP - 0.3, SECOND_DROP, SUCK, SLAM, END, length],
                      [0, 0.8, 1.0, 0.22, 0.28, 0.8, 1.0, 0.25, 0.3, 0.25, 0.3, 0.0])
    edge = np.interp(t, [0, DROP, DROP + 0.05, BREAK, BREAK + 2, SECOND_DROP, SECOND_DROP + 0.05, length], [160, 900, 350, 500, 260, 2600, 500, 500])
    edge = edge * (1 + 0.25 * np.sin(2 * np.pi * t / (3 * BAR)))
    for side in (-1, 1):
        x = saw(hz(ROOT), length, (-9 + side, 0, 8 + side)) + 0.6 * saw(hz(ROOT + 12), length, (-13, 11 + side)) + 0.35 * saw(hz(ROOT + 19), length, (-6 * side, 9))
        d.add(0, fade(analogue(x, edge, 0.35) * level, 0.01, 0.2), 0.20, 0.9 * side)
    return d.sound


def intro():
    """Before the first drop: a heartbeat behind a wall, and a hit for each picture."""
    x = Track()
    far = analogue(np.concatenate([kick(), np.zeros(RATE // 4)]), 220)
    for i in range(7):
        x.add(i * BEAT, far, 0.55 + 0.05 * i)
        x.add((i + 0.75) * BEAT, far, 0.22)
    for at, gain in ((bar(0), 0.30), (bar(1), 0.36), (bar(1.5), 0.30)):
        x.add(at, boom(0.7), gain)
        x.add(at, recording("gong", 0.5), 0.16, 0.3)
    x.add(bar(1), riser(BAR - 0.13), 0.20)
    return x.sound


def effects():
    """A sound for every move of the story."""
    e = Track()

    def play(at, name, gain, pan=0.0, pitch=1.0):
        if at is not None:
            e.add(at, recording(name, pitch), gain, pan)
    for at in story.JUMPS[1:]:                          # each change of shot spins past
        big = at in (DROP, bar(4), SECOND_DROP, SLAM)
        length = 0.9 if big else 0.6
        e.add(at - 0.7 * length, rush(length, 0.7, 180, 4200 if big else 2800), 0.26 if big else 0.20)
        if DROP < at < SECOND_DROP:
            play(at, "slam_1", 0.13, 0.0, 0.7)
    for ring in story.RINGS:
        if ring.strength >= 1:
            e.add(ring.at, boom(0.9), 0.30 * ring.strength)
            play(ring.at, "slam_3", 0.26, 0.0, 0.7)
    for i, at in enumerate((6.05, 6.5, 7.0, 7.5)):      # the case takes another shape
        play(story.when(at), "ratchet", 0.13, 0.4 * (-1) ** i, 0.62 + 0.08 * (i % 2))
        play(story.when(at + 0.2), "slam_2", 0.13, 0.0, 0.8)
    for i, press in enumerate(story.PRESSES):
        side = {"L": -0.55, "R": 0.55}.get(press.part[0], 0.1)
        play(story.when(press.at + 0.25 * press.length), f"trigger_{1 + i % 2}", 0.34, side, 0.75 + 0.06 * (i % 3))
    for i in range(12):                                 # the wave over the caps
        x = i / 11
        play(story.when(story.WAVE_AT + story.WAVE_SPREAD * x + 0.06), f"click_{1 + i % 4}", 0.17, 1.4 * x - 0.7, 0.85 + 0.25 * x)
    for i in range(14):                                 # the sticks round the edges of their holes
        play(story.when(10.3 + i * 0.048), f"click_{1 + (i * 3) % 4}", 0.055, 0.5 * math.sin(i), 0.6)
    wipe = [story.when(t) for t in story.GRID_WIPE]     # the grid comes out from under the solid top
    e.add(wipe[0] - 0.1, rush(wipe[1] - wipe[0] + 0.2, 0.75, 500, 9000), 0.22)
    play(wipe[1], "plate", 0.16, 0.5, 0.7)
    for i, at in enumerate(story.LAMPS):                # its lamps swell
        t = seconds(0.9)
        hum = analogue(saw(hz(ROOT + 12), 0.9, (-6, 6)), 150 + 900 * np.exp(-t / 0.2), 0.5) * np.exp(-t / 0.3)
        e.add(at, fade(hum, 0.02), 0.13, 0.4 * (-1) ** i)
    e.add(bar(12), riser(2 * BAR - 0.12, 11000), 0.30)
    for i in range(34):                                 # all parts fly off, and come back
        x, name = rng.random(), f"part_{1 + i % 6}"
        play(SECOND_DROP + 0.02 + 0.55 * x ** 1.5, name, 0.13 * (1 - 0.5 * x), rng.uniform(-0.9, 0.9), rng.uniform(0.6, 1.0))
        play(SLAM - 0.40 * rng.random() ** 1.7, name, 0.13, rng.uniform(-0.9, 0.9), rng.uniform(0.6, 1.0))
    back = boom(1.2)[:round((SLAM - SUCK) * RATE)][::-1]
    e.add(SUCK, fade(back, 0.02, 0.002), 0.40)
    e.add(SUCK, riser(SLAM - SUCK), 0.30)
    for at, side in ((story.when(17.75), -0.7), (story.when(18.0), 0.7)):
        e.add(at - 0.1, rush(0.7, 0.35, 180, 3500), 0.22, side)
        play(at + 0.35, "slam_1", 0.16, side, 0.75)
    play(LAST, "gong", 0.20, 0.0, 0.5)
    e.add(END, boom(1.5), 0.42)
    play(END, "gong", 0.24, 0.0, 0.42)
    return e.sound


def mix():
    k = 0.60 * kicks()
    d, b, c, f, i, e = 1.9 * drums(), 0.85 * bass(), 1.9 * stabs(), drone(), 0.8 * intro(), 1.5 * effects()
    a = ACID_GAIN * acid()
    down, soft = duck(), duck(0.55)
    low = 0.20 * rumble(k) * down
    dark, big = hall(1.2, 0.22, 400, 7000), hall(3.0, 0.75, 220, 4200)
    thrown = echoes(c + 0.35 * a, 0.75 * BEAT)
    space = wet(0.10 * d, dark) + soft * wet(0.30 * c + 0.30 * thrown + 0.07 * a + 0.10 * e + 0.10 * i, big)
    whole = k + d * (0.4 + 0.6 * soft) + low + b * down + (a + c + 0.75 * thrown + f) * soft + i + e * soft + 0.9 * space
    whole = whole[:LENGTH]
    gap = np.ones(LENGTH)                               # a breath before each drop
    for a, z in ((DROP - 0.12, DROP), (SECOND_DROP - 0.5 * BEAT, SECOND_DROP)):
        gap[round(a * RATE):round(z * RATE)] = 0.06
    whole *= np.convolve(gap, np.ones(240) / 240, "same")[:, None]
    whole = np.stack([band(whole[:, s], low=28) for s in range(2)], 1)
    power = np.convolve((whole ** 2).mean(1), np.ones(RATE // 4) / (RATE // 4), "same")
    whole *= (np.maximum(np.sqrt(power), 0.05) ** -0.18)[:, None]           # a slow leveller, then a soft ceiling
    whole = np.tanh(1.05 * whole / np.percentile(np.abs(whole), 99.6))
    end = np.linspace(0, 1, round(0.6 * RATE))[::-1]
    whole[-len(end):] *= end[:, None]
    return whole * 0.84 / np.abs(whole).max()


def make(path):
    wavfile.write(path, RATE, (mix() * 32767).astype(np.int16))
    return path


if __name__ == "__main__":
    print(make(sys.argv[1]))
