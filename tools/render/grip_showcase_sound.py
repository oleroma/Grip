r"""The soundtrack of the showcase clip (grip_showcase.py), made from nothing but sums: drums, bass and chords at 120 beats
a minute, and a sound for everything that moves, timed by grip_showcase_story.py. No samples, so nobody else's rights.

  python tools/render/grip_showcase_sound.py out.wav        (needs numpy and scipy)
"""
import math
import os
import sys

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grip_showcase_story as story

RATE = 48000
LENGTH = round(story.SECONDS * RATE)
rng = np.random.default_rng(7)

DROP, BREAK, SECOND_DROP, SUCK, SLAM, LAST = story.DROP, story.BREAK, story.SECOND_DROP, story.SUCK, story.SLAM, story.LAST
SIXTEENTH = story.BEAT / 4
# The root from there on, F minor: F, Ab, Db, Eb.
ROOTS = [(4.0, 41), (5.5, 39), (6.5, 44), (8.0, 37), (9.5, 41), (10.5, 44), (11.5, 39), (12.5, 37), (14.0, 39), (15.5, 41), (17.5, 37),
         (19.0, 39), (20.5, 41), (22.0, 44), (23.5, 39), (25.0, 41)]
CHORDS = {41: (53, 60, 63, 67, 72), 44: (56, 60, 63, 70, 75), 37: (53, 56, 61, 63, 72), 39: (55, 58, 63, 65, 70)}
BASS_STEPS = "x..x..x.x..x.xx."      # sixteenths of a bar
ARP_STEPS = [0, 2, 4, 3, 1, 4, 2, 3, 0, 3, 4, 2, 1, 2, 4, 3]


# ---------------------------------------------------------------- tools

def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def seconds(length):
    return np.arange(round(length * RATE)) / RATE


def band(x, low=None, high=None, order=2):
    kind, edge = ("band", (low, high)) if low and high else ("high", low) if low else ("low", high)
    return sosfilt(butter(order, np.array(edge) / (RATE / 2), kind, output="sos"), x)


def sweep_low(x, edges, blocks=64):
    """A low-pass whose edge glides through `edges`: filtered copies faded into each other."""
    n = len(x)
    stops = np.geomspace(edges[0], edges[-1], 10) if edges[0] != edges[-1] else [edges[0]]
    where = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(edges)), np.log(edges))
    at = np.interp(where, np.log(np.sort(stops)), np.arange(len(stops)))
    out = np.zeros(n)
    for k, edge in enumerate(np.sort(stops)):
        out += band(x, high=min(edge, 20000)) * np.clip(1 - np.abs(at - k), 0, 1)
    return out


def noise(length):
    return rng.standard_normal(round(length * RATE))


def saw(freq, length, detune=(0.0,)):
    """Band-limited enough: a saw with its corners rounded off."""
    t = seconds(length)
    out = np.zeros(len(t))
    for cents in detune:
        f = freq * 2 ** (cents / 1200)
        phase = (f * t + rng.random()) % 1
        step = f / RATE
        s = 2 * phase - 1
        near = phase < step
        s[near] -= 2 * (phase[near] / step) - (phase[near] / step) ** 2 - 1
        late = phase > 1 - step
        x = (phase[late] - 1) / step
        s[late] -= x * x + 2 * x + 1
        out += s
    return out / len(detune)


def fade(x, attack=0.002, release=0.01):
    a, r = max(1, round(attack * RATE)), max(1, round(release * RATE))
    x = x.copy()
    x[:a] *= np.linspace(0, 1, a)[:len(x)]
    x[-r:] *= np.linspace(1, 0, r)[-len(x):]
    return x


def dies(length, tau):
    return np.exp(-seconds(length) / tau)


class Track:
    def __init__(self):
        self.sound = np.zeros((LENGTH + 4 * RATE, 2))

    def add(self, at, x, gain=1.0, pan=0.0):
        """pan: -1 left to 1 right."""
        start = round(at * RATE)
        if start < 0:
            x, start = x[-start:], 0
        x = x[:len(self.sound) - start]
        angle = (pan + 1) * math.pi / 4
        self.sound[start:start + len(x)] += gain * x[:, None] * np.array([math.cos(angle), math.sin(angle)]) * math.sqrt(2)


# ---------------------------------------------------------------- instruments

def kick():
    t = seconds(0.42)
    phase = 2 * np.pi * np.cumsum(46 + 150 * np.exp(-t / 0.018) + 40 * np.exp(-t / 0.07)) / RATE
    body = np.tanh(2.2 * np.sin(phase) * np.exp(-t / 0.16))
    click = band(noise(0.42), low=2500) * np.exp(-t / 0.004)
    return fade(body + 0.35 * click, 0.0005)


def clap():
    x = np.zeros(round(0.4 * RATE))
    for start in (0, 0.011, 0.023):
        n = round(start * RATE)
        x[n:] += (band(noise(0.4), 900, 6500) * dies(0.4, 0.012 if start < 0.02 else 0.085))[:len(x) - n]
    t = seconds(0.4)
    return np.tanh(1.4 * x) + 0.5 * np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.045)


def hat(tau):
    return band(noise(0.25), low=7500) * dies(0.25, tau)


def impact(size=1.0):
    """A hit you feel: a falling sub, a crack and a cloud of noise."""
    length = 2.6
    t = seconds(length)
    sub = np.sin(2 * np.pi * np.cumsum(30 + 65 * np.exp(-t / 0.10)) / RATE) * np.exp(-t / (0.55 * size))
    crack = band(noise(length), low=300, high=9000) * np.exp(-t / 0.05)
    cloud = sweep_low(noise(length), (9000, 250)) * np.exp(-t / (0.5 * size))
    return fade(np.tanh(1.6 * (sub + 0.5 * crack + 0.35 * cloud)), 0.0005, 0.2)


def whoosh(length, peak=0.6, low=300, high=7000):
    """Air going by: loudest at `peak` of its length."""
    x = np.linspace(0, 1, round(length * RATE))
    swell = np.where(x < peak, (x / peak) ** 2.5, ((1 - x) / (1 - peak)) ** 1.8)
    return fade(sweep_low(noise(length)[:len(x)], (low, high, low * 2)) * swell, 0.005) * 1.6


def click(pitch=2600, size=1.0):
    """A small plastic switch: down, and up again a moment later."""
    x = np.zeros(round(0.16 * RATE))
    for start, gain, p in ((0, 1.0, pitch), (0.062, 0.55, pitch * 1.25)):
        n = round(start * RATE)
        t = seconds(0.16)[:len(x) - n]
        x[n:] += gain * (0.7 * np.sin(2 * np.pi * p * t) * np.exp(-t / 0.0035) + 0.5 * np.sin(2 * np.pi * p * 0.31 * t) * np.exp(-t / 0.009)
                         + 0.5 * band(noise(0.16), low=1500)[:len(t)] * np.exp(-t / 0.002))
    return x * size


def glint(note, length=1.6):
    """Light on an edge: a glassy bell."""
    t = seconds(length)
    f = hz(note)
    x = sum(g * np.sin(2 * np.pi * f * r * t + 1.5 * np.sin(2 * np.pi * f * 3.01 * t) * np.exp(-t / 0.05)) * np.exp(-t / d)
            for r, g, d in ((1, 1, 0.5), (2.003, 0.5, 0.35), (2.99, 0.35, 0.2), (5.42, 0.2, 0.1)))
    return fade(x, 0.004, 0.2) * 0.4


def stretch(up):
    """The case changing its shape: a rubbery glide."""
    t = seconds(0.34)
    x = t / 0.34
    f = (110 * 2 ** (1.6 * x) if up else 330 * 2 ** (-1.6 * x)) * (1 + 0.03 * np.sin(2 * np.pi * 23 * t))
    phase = 2 * np.pi * np.cumsum(f) / RATE
    return np.tanh(2 * np.sin(phase + 1.8 * np.sin(phase * 0.5))) * np.sin(np.pi * x) ** 0.7


def riser(length, low=200, high=12000):
    x = np.linspace(0, 1, round(length * RATE))
    air = sweep_low(noise(length)[:len(x)], (low, high)) * x ** 2.2
    f = 110 * 2 ** (3 * x ** 1.5)
    tone = np.sin(2 * np.pi * np.cumsum(f) / RATE) + 0.5 * np.sin(2 * np.pi * np.cumsum(f * 1.503) / RATE)
    flutter = 0.6 + 0.4 * np.sin(2 * np.pi * np.cumsum(4 + 20 * x ** 2) / RATE)
    return fade(air + 0.22 * tone * x ** 2 * flutter, 0.01, 0.004)


# ---------------------------------------------------------------- the piece

def root_at(t):
    return next(note for start, note in reversed(ROOTS) if t >= start - 1e-6)


def in_beat(t):
    return DROP <= t < BREAK - 1e-6 or SECOND_DROP - 1e-6 <= t < SUCK - 1e-6


def beat_times():
    return story.KICKS


def steps():
    """(time, number) of the sixteenths; the pattern starts afresh with the second drop."""
    for i in range(round((SUCK - DROP) / SIXTEENTH)):
        t = DROP + i * SIXTEENTH
        yield t, i if t < SECOND_DROP else i - round((SECOND_DROP - DROP) / SIXTEENTH)


def drums():
    d = Track()
    k = kick()
    for t in beat_times():
        d.add(t, k, 0.95)
    for t in (9.375, 15.375, 21.875):
        d.add(t, k, 0.6)
    c = clap()
    for t in story.SNARES:
        if in_beat(t):
            d.add(t, c, 0.42)
    for t, i in steps():
        if not in_beat(t):
            continue
        off = i % 4 == 2
        d.add(t + (0.008 if i % 2 else 0), hat(0.07 if off else 0.018), 0.20 if off else 0.08 + 0.05 * (i % 4 == 0), 0.35 * (-1) ** i)
    for i in range(8):                                  # fills into the next part
        d.add(BREAK - 0.5 + i * 0.0625, c, 0.06 + 0.035 * i, -0.5 + i / 7)
    return d.sound


def duck():
    """Everything else makes room for the kick."""
    gain = np.ones(LENGTH + 4 * RATE)
    t = seconds(0.36)
    dip = 1 - 0.85 * np.exp(-t / 0.10) * np.clip(t / 0.003, 0, 1)
    for at in beat_times():
        n = round(at * RATE)
        gain[n:n + len(dip)] = np.minimum(gain[n:n + len(dip)], dip)
    return gain[:, None]


def bass():
    b = Track()
    for t, i in steps():
        if not in_beat(t) or BASS_STEPS[i % 16] == ".":
            continue
        note = root_at(t) - (12 if root_at(t) > 40 else 0) + (12 if i % 16 in (11, 14) else 0)
        length = 0.21
        x = saw(hz(note), length, (-14, 0, 13)) + 0.6 * saw(hz(note + 12), length, (-9, 8))
        x = sweep_low(x, (2600 + 500 * (i % 3), 260))
        x = np.tanh(2.6 * x) + 0.9 * np.sin(2 * np.pi * hz(note) * seconds(length))
        b.add(t, fade(x * dies(length, 0.16), 0.003, 0.02), 0.34)
    t = seconds(2.4)                                    # the last note rings out
    x = sweep_low(saw(hz(29), 2.4, (-14, 0, 13)), (1800, 120)) + np.sin(2 * np.pi * hz(29) * t)
    b.add(LAST, fade(np.tanh(1.5 * x) * np.exp(-t / 0.7), 0.003, 0.3), 0.34)
    b.add(SLAM, fade(np.tanh(1.5 * x[:RATE]) * np.exp(-t[:RATE] / 0.35), 0.003, 0.05), 0.30)
    return b.sound


def chords():
    c = Track()
    for (start, note), (end, _) in zip(ROOTS, ROOTS[1:] + [(story.SECONDS, 0)]):
        notes = CHORDS[note]
        if BREAK <= start < SECOND_DROP:
            length = end - start
            for j, n in enumerate(notes):
                x = sweep_low(saw(hz(n), length, (-12, -5, 6, 11)), (250, 4200))
                c.add(start, fade(x, 0.25, 0.03), 0.085, -0.8 + 0.4 * j)
            continue
        stabs = [0, 0.375, 0.75] if start < SUCK else [0]
        for s in stabs:
            length = 0.4 if start < SUCK else 1.0
            for j, n in enumerate(notes):
                x = sweep_low(saw(hz(n), length, (-10, 0, 9)), (5200, 600)) * dies(length, 0.12 if start < SUCK else 0.3)
                c.add(start + s, fade(x, 0.003), 0.10, -0.8 + 0.4 * j)
    for j, n in enumerate((53, 60, 63, 67, 72, 79)):    # the last chord
        x = sweep_low(saw(hz(n), 2.6, (-10, 0, 9)), (7000, 300)) * dies(2.6, 0.75)
        c.add(LAST, fade(x, 0.003, 0.4), 0.11, -0.9 + 0.36 * j)
    for t, i in steps():
        if BREAK <= t < BREAK + 1 or t < 6.5:             # a pattern of plucks over it all, from the second part on
            continue
        n = CHORDS[root_at(t)][ARP_STEPS[i % 16]] + 12
        x = sweep_low(saw(hz(n), 0.22, (-6, 6)), (6500, 900)) * dies(0.22, 0.05)
        c.add(t, fade(x, 0.002), 0.085 if t < BREAK or t >= SECOND_DROP else 0.06 * (t - BREAK - 1) / (SECOND_DROP - BREAK - 1), 0.7 * math.sin(i * 1.9))
    return c.sound


def intro():
    x = Track()
    t = seconds(3.875)
    drone = sweep_low(saw(hz(29), 3.875, (-9, 0, 8)) + 0.5 * saw(hz(41), 3.875, (-12, 11)), (90, 900)) * np.linspace(0.35, 1, len(t))
    x.add(0, fade(drone, 0.3, 0.004), 0.42)
    x.add(1.6, riser(2.275), 0.30)
    for at, size in ((0.0, 0.55), (1.5, 0.6), (3.0, 0.7)):
        x.add(at, impact(0.6), 0.45 * size + 0.12)
    for at, note, pan in ((0.6, 84, 0.4), (2.1, 91, 0.5), (3.2, 87, -0.3), (3.5, 96, 0.5)):
        x.add(at, glint(note), 0.30, pan)
    return x.sound


def effects():
    """A sound for every move of the story."""
    e = Track()
    for at in story.JUMPS[1:]:
        big = at in (4.0, 6.5, 20.5, 22.0)
        length = 0.6 if big else 0.4
        e.add(at - 0.6 * length, whoosh(length, 0.6, 250 if big else 500, 9000), 0.30 if big else 0.22, 0.5 * math.sin(at * 2.3))
    for ring in story.RINGS:
        if ring.strength >= 1:
            e.add(ring.at, impact(1.0 if ring.strength > 1 else 0.6), 0.34 * ring.strength)
        else:
            e.add(ring.at, impact(0.35), 0.22 * ring.strength + 0.06)
    for i, at in enumerate((6.05, 6.5, 7.0, 7.5)):
        e.add(story.when(at), stretch(i % 2 == 0), 0.13, 0.3 * (-1) ** i)
    for press in story.PRESSES:
        side = {"L": -0.6, "R": 0.6}.get(press.part[0], 0.1)
        e.add(story.when(press.at + 0.25 * press.length), click(1500 if press.part[0] in "LR" else 2600), 0.55, side)
    for i in range(12):                                 # the wave over the caps
        x = i / 11
        e.add(story.when(story.WAVE_AT + story.WAVE_SPREAD * x + 0.06), click(2000 + 1600 * x), 0.24, 1.4 * x - 0.7)
    for i in range(16):                                 # the sticks round the edges of their holes
        e.add(story.when(10.25 + i * 0.045), click(900 + 40 * (i % 4), 0.6), 0.10, 0.5 * math.sin(i))
    for i, at in enumerate(story.LAMPS):                # the lamps in the hollow case
        t = seconds(0.45)
        hum = sum(np.sin(2 * np.pi * 87.3 * k * t + k) / k for k in (1, 2, 3, 5, 7)) * np.exp(-t / 0.14)
        e.add(at, fade(np.tanh(1.5 * hum), 0.004), 0.20)
        e.add(at, glint((77, 80, 84, 87, 89)[i], 1.2), 0.15, 0.6 * (-1) ** i)
    e.add(story.when(story.GRID_WIPE[0]), whoosh(story.when(story.GRID_WIPE[1]) - story.when(story.GRID_WIPE[0]), 0.5, 900, 12000), 0.20)
    e.add(SECOND_DROP - 2, riser(2.0), 0.24)
    for i in range(26):                                 # all parts fly off, and come back
        x = rng.random()
        e.add(22.02 + 0.5 * x ** 1.5, click(1200 + 3200 * rng.random(), 0.8), 0.16, rng.uniform(-1, 1))
        e.add(SLAM - 0.26 * rng.random() ** 1.6, click(1000 + 2400 * rng.random(), 0.8), 0.18, rng.uniform(-1, 1))
    suck = impact(1.2)[:round(0.5 * RATE)][::-1]
    e.add(SUCK, fade(suck, 0.02, 0.002), 0.45)
    e.add(SUCK, riser(0.5, 800, 15000), 0.26)
    for at, side in ((story.when(17.75), -0.8), (story.when(18.0), 0.8)):
        e.add(at - 0.02, whoosh(0.5, 0.25, 400, 9000), 0.30, side)
    for i, n in enumerate((84, 87, 91, 96, 99)):
        e.add(LAST + 0.09 * i, glint(n, 2.4), 0.17, -0.8 + 0.4 * i)
    return e.sound


def room(length=1.5, tau=0.38):
    """The echo of a big hall."""
    x = np.stack([band(noise(length), 250, 7000) for _ in range(2)], 1) * dies(length, tau)[:, None]
    x[:round(0.012 * RATE)] = 0
    return x / np.sqrt((x ** 2).sum(0))


def wet(x, hall):
    return np.stack([fftconvolve(x[:, c], hall[:, c])[:len(x)] for c in range(2)], 1)


def mix():
    duckling = duck()
    d, b, c, i, e = drums(), bass(), chords(), intro(), effects()
    hall = room()
    dry = d + b * duckling + 1.15 * c * duckling + i + e * (0.55 + 0.45 * duckling)
    echo = wet(0.10 * d + 0.55 * c * duckling + 0.35 * i + 0.40 * e, hall)
    whole = dry + 0.55 * echo
    whole = np.stack([band(whole[:, k], low=26) for k in range(2)], 1)[:LENGTH]
    gap = np.ones(LENGTH)                               # a breath before the first drop
    a, z = round(3.88 * RATE), round(4.0 * RATE)
    gap[a:z] = 0.05
    gap = np.convolve(gap, np.ones(240) / 240, "same")
    whole *= gap[:, None]
    # Loudness: a slow leveller, then a soft ceiling.
    power = np.convolve((whole ** 2).mean(1), np.ones(RATE // 5) / (RATE // 5), "same")
    whole *= (np.maximum(np.sqrt(power), 0.05) ** -0.12)[:, None]
    whole = np.tanh(1.0 * whole / np.percentile(np.abs(whole), 99.7))
    end = np.linspace(0, 1, round(0.5 * RATE))[::-1]
    whole[-len(end):] *= end[:, None]
    return whole * 0.82 / np.abs(whole).max()


def make(path):
    wavfile.write(path, RATE, (mix() * 32767).astype(np.int16))
    return path


if __name__ == "__main__":
    print(make(sys.argv[1]))
