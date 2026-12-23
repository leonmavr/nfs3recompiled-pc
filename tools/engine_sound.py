#!/usr/bin/env python3
"""Engine sound editor: makes each car's engine sound and puts it in the game.

    python3 tools/engine_sound.py                      # the editor, in the browser
    python3 tools/engine_sound.py --car fogt           # ... opened on one car
    python3 tools/engine_sound.py list                 # every car, its engine and what its bank holds
    python3 tools/engine_sound.py render fogt --out DIR   # WAVs of every state and speed
    python3 tools/engine_sound.py install fogt zonf    # into the cars' archives (--added: all but stock)
    python3 tools/engine_sound.py restore fogt         # the car's own sounds back

The sound is synthesised, no recordings: each cylinder's exhaust pulse at its
place in the firing order, through the exhaust's pipe and muffler, with the
intake, the valve gear, the turbo or the blower and the overrun's pops on top.
Sliders set all of that; tools/engine_sounds/presets.json holds one preset a car
(the editor's Save writes it there).

What the game plays (nfs3.exe: sub_4117a0, sub_417390, sub_4e97e4).  A car's
car.bnk, inside its car.viv, holds four patches:

    0  the engine on the throttle, a loop     2  a gear change, once
    1  the engine off the throttle, a loop    3  the horn (kept as it is here)

Both loops play all the time.  The smoothed throttle crossfades them (table
0x552a38, logarithmic), and the revs bend both, the same recording at any speed:

    p     = revs * 127 / (redline + 2000)              0 to 100; +1000 for an automatic
    pitch = 2 ^ ((60 - root + (p - 64) * range / 64) / 12)

So a bank has one loop a state, and "speed" is its pitch.  The curve above is
exponential where an engine's is a straight line; root and range (the patch's
tags 7 and 10) and the revs the loop is made at are fitted here so that the two
agree best where a car is driven, between the two gearboxes (fit_pitch).  The other banks of a car:
scar.bnk is its split-screen twin (mono), ocar.bnk and ocard.bnk what it sounds
like as an opponent (one loop and the horn; the second for 3D sound).

`render` also writes the engine made afresh at five speeds, on and off the
throttle, at its true revs: what a player with a loop per speed band would need.

The retail cars are left alone unless --stock is given.  The first install of a
car keeps its banks in gamedata/carsounds_original/<car>/, for `restore`;
import_car.py --remove takes them, and the car's preset, out with the car.
"""
import argparse
import base64
import http.server
import json
import math
import re
import struct
import sys
import threading
import wave
import webbrowser
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from car_perf import CARMODEL, bigf_entries                 # noqa: E402  (the BIGF reader)
from engine_sound_files import load_presets, originals_of, save_presets, write_whole   # noqa: E402

HERE = Path(__file__).resolve().parent
PAGE = HERE / "engine_sounds" / "editor.html"

# The game's own cars (and its official add-ons), left alone without --stock.
STOCK = set("456g amd7 clkg corv cout diab elni f355 ff50 fm50 j220 jxjr jxk8 jxkr knoc lcop lgt1 lst2 "
            "nazc peln scig sl60 sr42 vcop walm".split())

RATE = 22050                  # Hz: the game mixes at this
OVERSAMPLE = 2                # the synthesis's own rate, over RATE
CYCLE = 720.0                 # degrees of crank in a four-stroke cycle
SOUND_SPEED = 500.0           # m/s in hot exhaust gas

# --- the game's side: sub_4117a0 and the fit ---------------------------------
BEND_FULL, BEND_CENTRE, BEND_MAX = 127, 64, 100
REV_MARGIN = {"manual": 2000, "automatic": 1000}   # rpm over the redline that would be a bend of 127
OPPONENT_BEND = -10           # an opponent's bend is this much lower (sub_411e60)
ROOT_CENTRE = 60
RANGE_LIMITS = (8, 40)        # semitones; retail banks use 11 to 16
FIT_LOW_WEIGHT = 0.15         # of the revs under FIT_LOW of the redline, against 1 above
FIT_LOW = 0.35

# --- the banks ----------------------------------------------------------------
LOOP_SECONDS = 1.45           # of the player's loops, about: the retail ones' 0.7 to 1.5
OPPONENT_SECONDS = 0.7
PATCH_ON, PATCH_OFF, PATCH_SHIFT, PATCH_HORN = range(4)
BANK_FILES = ("car.bnk", "scar.bnk", "ocar.bnk", "ocard.bnk")
LOOP_RMS = 11500.0            # the retail loops' middle, of 32767
SHIFT_RMS = 5200.0
PEAK = 31000.0
STATE_SPEEDS = (("idle", None), ("low", 0.35), ("mid", 0.55), ("high", 0.78), ("redline", 1.0))

# --- the sliders ----------------------------------------------------------------
# key, label, group, low, high, step, default, what it does
SLIDERS = [
    ("pulse", "Pulse length", "Combustion", 25, 130, 1, 62, "Degrees of crank one exhaust pulse lasts. Short is sharp and bright, long is soft."),
    ("rough", "Roughness", "Combustion", 0, 1, 0.01, 0.2, "How much each firing differs from the one before."),
    ("lope", "Cam lope", "Combustion", 0, 1, 0.01, 0.1, "Uneven beat at low revs, from a big cam."),
    ("spread", "Header spread", "Exhaust", 0, 5, 0.05, 0.4, "Milliseconds between the shortest and the longest header pipe. High gives a boxer's rumble."),
    ("banks", "Bank separation", "Exhaust", 0, 1, 0.01, 0.4, "How apart the two banks' exhausts are. High brings out a cross-plane V8's burble."),
    ("pipe", "Pipe length", "Exhaust", 0.4, 4.5, 0.05, 1.8, "Metres. Sets the notes the exhaust rings at."),
    ("ring", "Pipe resonance", "Exhaust", 0, 0.9, 0.01, 0.4, "How strongly the pipe rings."),
    ("muffler", "Muffler cut", "Exhaust", 400, 9000, 50, 2600, "Hz. Low is a quiet road exhaust, high an open race pipe."),
    ("rasp", "Rasp", "Exhaust", 0, 1, 0.01, 0.35, "Distortion under load: the hard edge of a loud exhaust."),
    ("hiss", "Gas noise", "Exhaust", 0, 1, 0.01, 0.2, "Rushing gas, in time with the pulses."),
    ("body", "Body note", "Exhaust", 50, 420, 5, 130, "Hz of the boom that the body and the silencer add."),
    ("boom", "Body boom", "Exhaust", 0, 1, 0.01, 0.35, "How strong that boom is."),
    ("intake", "Intake", "Intake and valves", 0, 1, 0.01, 0.3, "Induction roar, on the throttle only."),
    ("intakehz", "Intake note", "Intake and valves", 180, 1500, 10, 520, "Hz the airbox or the trumpets ring at."),
    ("valves", "Valve gear", "Intake and valves", 0, 1, 0.01, 0.15, "Ticking and clatter."),
    ("gears", "Gear whine", "Intake and valves", 0, 1, 0.01, 0.0, "Straight-cut gears of a race box."),
    ("turbo", "Turbo whistle", "Forced induction", 0, 1, 0.01, 0.0, "Compressor whistle on the throttle."),
    ("turbohz", "Turbo note", "Forced induction", 1500, 7500, 50, 4200, "Hz of the whistle at the redline."),
    ("blower", "Blower whine", "Forced induction", 0, 1, 0.01, 0.0, "Supercharger whine."),
    ("order", "Blower order", "Forced induction", 4, 24, 0.1, 11.5, "Whine cycles for each turn of the crank."),
    ("offlevel", "Off-throttle level", "Off the throttle", 0.1, 1, 0.01, 0.55, "Loudness with the foot off, against on."),
    ("pops", "Overrun pops", "Off the throttle", 0, 1, 0.01, 0.12, "Crackle as the revs fall."),
    ("thump", "Shift thump", "Gear change", 0, 1, 0.01, 0.5, "The clunk of the gearbox."),
    ("crack", "Shift crack", "Gear change", 0, 1, 0.01, 0.15, "Exhaust bang between gears."),
    ("dump", "Blow-off valve", "Gear change", 0, 1, 0.01, 0.0, "Turbo pressure let go."),
    ("bass", "Bass", "Tone", -12, 12, 0.5, 0, "dB under 160 Hz."),
    ("treble", "Treble", "Tone", -12, 12, 0.5, 0, "dB over 2 kHz."),
    ("loud", "Loudness", "Tone", 0.4, 1.3, 0.01, 1.0, "Against the retail cars' level."),
    ("at", "Loop made at", "Game", 0.45, 0.95, 0.01, 0.72, "Share of the redline the loops are made at. True to life there; pitched away from it."),
    ("range", "Pitch range", "Game", 0, 40, 1, 0, "Semitones the game bends by. 0 fits it to the car's revs; retail cars use 11 to 16."),
]
DEFAULTS = {s[0]: s[6] for s in SLIDERS}
LIMITS = {s[0]: (s[3], s[4]) for s in SLIDERS}


def _even(count, banks="AB"):
    return [(i * CYCLE / count, banks[i % len(banks)]) for i in range(count)]


# Each engine's firings over 720 degrees of crank: (degree, bank).
LAYOUTS = {
    "i4": ("Inline 4", _even(4, "A")),
    "i5": ("Inline 5", _even(5, "A")),
    "i6": ("Inline 6", _even(6, "AAABBB")),            # two three-into-one headers
    "i8": ("Inline 8", _even(8, "AABB")),
    "f4": ("Flat 4", _even(4, "AABB")),
    "f6": ("Flat 6", _even(6)),
    "f12": ("Flat 12", _even(12)),
    "v6": ("V6", _even(6)),
    "v8x": ("V8, cross-plane", _even(8, "ABBABAAB")),   # 1-8-4-3-6-5-7-2: a bank's own beat is uneven
    "v8f": ("V8, flat-plane", _even(8)),
    "v10": ("V10, even firing", _even(10)),
    "v10o": ("V10, odd firing", [(a + d, b) for a in np.arange(5) * 144.0 for d, b in ((0.0, "A"), (90.0, "B"))]),
    "v12": ("V12", _even(12)),
    "w16": ("W16", _even(16, "ABBA")),
    "r2": ("2-rotor rotary", _even(4, "AB")),
}


class SoundError(Exception):
    pass


# ------------------------------------------------------------------- the pitch

def bend_at(revs, redline, offset=0, gearbox="automatic"):
    """The game's pitch bend at some revs, as the race sets it (sub_4117a0)."""
    return np.clip(np.floor(np.asarray(revs, float) * BEND_FULL / (redline + REV_MARGIN[gearbox])) + offset, 0, BEND_MAX)


def play_rate(bend, root, semitones):
    """How fast the game plays a patch at a bend (sub_502cb0), in its whole cents."""
    cents = (ROOT_CENTRE - root) * 100 + np.floor((np.asarray(bend, float) - BEND_CENTRE) * semitones * 100 / 64)
    return 2.0 ** (cents / 1200.0)


def fit_pitch(idle, redline, at, semitones=0, offset=0):
    """(root, range, revs the loop is to be made at) for the game's curve to
    follow the engine's best.  `at`: the revs the loop is wanted near.  An
    opponent (`offset`) is always bent as a manual car is, the player's as his
    gearbox says: one bank serves both, so it is fitted between them."""
    one = np.linspace(idle, redline, 160)
    boxes = ("manual",) if offset else ("manual", "automatic")
    revs = np.tile(one, len(boxes))
    weight = np.where(revs < FIT_LOW * redline, FIT_LOW_WEIGHT, 1.0)
    weight /= weight.sum()
    bend = np.concatenate([bend_at(one, redline, offset, box) for box in boxes])
    best = None
    for r in ([int(semitones)] if semitones else range(RANGE_LIMITS[0], RANGE_LIMITS[1] + 1)):
        gap = np.log2(revs) - np.log2(play_rate(bend, ROOT_CENTRE, r))
        middle = float((gap * weight).sum())                 # the loop's revs, log2, at root 60
        error = float((((gap - middle) ** 2) * weight).sum())
        if best is None or error < best[0]:
            best = (error, r, middle)
    _, r, middle = best
    # Each semitone the root goes up is one the loop is made higher and played lower.
    root = ROOT_CENTRE + int(round(12 * (math.log2(at) - middle)))
    root = max(24, min(96, root))
    return root, r, 2.0 ** (middle + (root - ROOT_CENTRE) / 12.0)


# --------------------------------------------------------------- the synthesis

def quick_size(wanted):
    """The size nearest one wanted that a Fourier transform is quick at (2, 3, 5, 7)."""
    def quick(n):
        for prime in (2, 3, 5, 7):
            while n % prime == 0:
                n //= prime
        return n == 1

    near = int(round(wanted))
    return next(near + d * sign for d in range(near) for sign in (1, -1) if quick(near + d * sign))


class Loop:
    """A stretch of whole engine cycles that repeats without a seam: everything
    in it is periodic over its length, its filters applied to its spectrum."""

    def __init__(self, revs, seconds, seed):
        cycles = max(4, int(round(seconds * revs / 120.0)))
        self.frames = quick_size(cycles * 120.0 / revs * RATE)
        self.cycles = cycles
        self.revs = cycles * 120.0 * RATE / self.frames      # what it comes to in whole samples
        self.rate = RATE * OVERSAMPLE
        self.size = self.frames * OVERSAMPLE
        self.freq = np.fft.rfftfreq(self.size, 1.0 / self.rate)
        self.random = np.random.default_rng(seed)

    def place(self, times, gains):
        """A train of impulses at times (s), between samples where they fall there."""
        at = np.asarray(times) * self.rate % self.size
        low = np.floor(at).astype(int)
        part = at - low
        out = np.zeros(self.size)
        np.add.at(out, low % self.size, gains * (1 - part))
        np.add.at(out, (low + 1) % self.size, gains * part)
        return out

    def filter(self, signal, response):
        return np.fft.irfft(np.fft.rfft(signal) * response, self.size)

    def noise(self, response):
        """Noise of unit level through a response."""
        out = self.filter(self.random.standard_normal(self.size), response)
        return out / (out.std() + 1e-12)

    def tone(self, hertz, phase=0.0):
        """A sine of the whole number of turns nearest a frequency."""
        turns = max(1, round(hertz * self.size / self.rate))
        return np.sin(2 * np.pi * turns * np.arange(self.size) / self.size + phase)

    def finish(self, signal):
        """Down to the game's rate, whole."""
        spectrum = np.fft.rfft(signal)[:self.frames // 2 + 1].copy()
        spectrum[0] = 0
        if self.frames % 2 == 0:
            spectrum[-1] = 0
        return np.fft.irfft(spectrum, self.frames) / OVERSAMPLE


def lowpass(f, cut, order=2):
    return 1.0 / np.sqrt(1.0 + (f / cut) ** (2 * order))


def highpass(f, cut, order=1):
    x = (f / cut) ** order
    return x / np.sqrt(1.0 + x * x)


def peak(f, centre, q):
    """A resonance: 1 at its centre."""
    return 1.0 / (1.0 + 1j * q * (f / centre - centre / np.maximum(f, 1.0)))


def unit(x):
    return x / (x.std() + 1e-12)


def synthesise(p, revs, idle, redline, load, seconds, seed=1):
    """(samples in no units, the revs they are at): the engine held at some revs,
    `load` 1 on the throttle, 0 off it."""
    loop = Loop(revs, seconds, seed)
    f, rng = loop.freq, loop.random
    speed = loop.revs / redline
    cycle = 120.0 / loop.revs
    events = LAYOUTS[p["layout"]][1]
    count = len(events)
    degrees = np.array([e[0] for e in events])
    second = np.array([e[1] == "B" for e in events])

    # Each cylinder a little its own, each firing a little its own again.
    fixed = 1.0 + 0.16 * p["rough"] * rng.standard_normal(count)
    lope = p["lope"] * math.exp(-max(0.0, loop.revs - idle) / 900.0)
    level = np.tile(fixed, (loop.cycles, 1))
    level = level * (1.0 + (0.05 + 0.3 * p["rough"] * (1.2 - 0.6 * load)) * rng.standard_normal(level.shape))
    if lope > 0.01:
        # A big cam's idle: every few cycles a weak one, and the beat drifts.
        level *= 1.0 - lope * 0.75 * (rng.random(level.shape) < 0.35)
    level = np.maximum(level, 0.05)
    jitter = (0.25 + 1.6 * lope + 0.8 * p["rough"]) * rng.standard_normal(level.shape)   # degrees
    times = (np.arange(loop.cycles)[:, None] + (degrees + jitter) / CYCLE) * cycle
    # The headers' lengths, in time: they matter more the faster it turns.
    order = np.argsort(np.argsort(rng.random(count)))
    header = p["spread"] * 1e-3 * (order / max(1, count - 1))
    if p["layout"] == "f4":
        header = p["spread"] * 1e-3 * second          # one bank's pipe the longer: the boxer's rumble
    times = times + header

    # One pulse's spectrum: a fast rise, a fall, and the pull after it.
    width = max(p["pulse"] / 360.0 * 60.0 / loop.revs, 0.0007) * (1.25 - 0.25 * load)
    a = width / 4.5
    pulse = 1.0 / (1.0 + 2j * np.pi * f * a) ** 2 - 0.55 / (1.0 + 2j * np.pi * f * a * 2.6) ** 2
    pulse = pulse * highpass(f, 28.0, 2)

    # The pipe: closed at the valves, open at its end.
    trip = 2.0 * p["pipe"] / SOUND_SPEED
    loss = p["ring"] * lowpass(f, 1500.0, 1)
    pipe = 1.0 / (1.0 + loss * np.exp(-2j * np.pi * f * trip)) * (1.0 - 0.45 * p["ring"])
    muffler = lowpass(f, p["muffler"] * (0.5 + 0.5 * load) * (0.75 + 0.35 * speed), 1) * lowpass(f, 8500.0, 2)
    boom = 1.0 + 3.2 * p["boom"] * peak(f, p["body"], 2.2) + 1.1 * p["boom"] * peak(f, p["body"] * 2.7, 3.0)

    exhaust = np.zeros(loop.size)
    trains = []
    for bank, gain, delay in ((False, 1.0, 0.0), (True, 1.0 - 0.75 * p["banks"], 0.0016 * p["banks"])):
        mine = second == bank
        if not mine.any():
            continue
        train = loop.place((times[:, mine] + delay).ravel(), (level[:, mine] * gain).ravel())
        trains.append(train)
        exhaust += loop.filter(train, pulse * pipe)
    exhaust = unit(exhaust)
    # Rasp: pressure steepens in the pipe, more so on the throttle and high up.
    drive = p["rasp"] * (0.35 + 0.65 * load) * (0.55 + 0.6 * speed)
    if drive > 0.005:
        bent = np.tanh(exhaust * (1 + 3.5 * drive) + 0.35 * drive) - math.tanh(0.35 * drive)
        edge = np.diff(bent, append=bent[:1])               # its slope: the shock at a pulse's front
        exhaust = unit((1 - 0.35 * drive) * unit(bent) + 0.8 * drive * unit(edge))
    exhaust = unit(loop.filter(exhaust, muffler * boom))
    mix = exhaust

    every = sum(trains)
    # The pulses' envelope, for everything that breathes with them.
    breath = loop.filter(every, 1.0 / (1.0 + 2j * np.pi * f * width * 0.6) ** 2)
    breath = np.maximum(breath, 0)
    breath /= breath.mean() + 1e-12
    if p["hiss"] > 0:
        rush = loop.noise(highpass(f, 500.0, 2) * lowpass(f, 1200.0 + 0.55 * p["muffler"], 1))
        mix = mix + p["hiss"] * (0.12 + 0.3 * load) * (0.5 + 0.7 * speed) * rush * (0.35 + 0.65 * breath)
    if p["intake"] > 0:
        suck = loop.filter(every, pulse * np.exp(-2j * np.pi * f * cycle * 0.27))
        horn = peak(f, p["intakehz"], 1.8) + 0.6 * peak(f, p["intakehz"] * 2.35, 2.5) + 0.12
        suck = unit(loop.filter(unit(suck), horn * highpass(f, 110.0, 1)))
        gulp = loop.noise(np.abs(peak(f, p["intakehz"] * 1.5, 1.2))) * breath
        mix = mix + p["intake"] * load * (0.4 + 0.65 * speed) * (0.85 * suck + 0.18 * gulp)
    if p["valves"] > 0:
        ticks = (np.arange(loop.cycles)[:, None] + (degrees + 131.0) / CYCLE) * cycle
        shape = loop.place(ticks.ravel(), 0.6 + 0.8 * rng.random(ticks.size))
        shape = np.maximum(loop.filter(shape, 1.0 / (1.0 + 2j * np.pi * f * 0.0009)), 0)
        clatter = loop.noise(highpass(f, 1800.0, 2) * lowpass(f, 5200.0, 2)) * shape / (shape.mean() + 1e-12)
        mix = mix + p["valves"] * 0.13 * (0.5 + 0.5 * speed) * unit(clatter)
    turn = loop.revs / 60.0
    if p["gears"] > 0:
        whine = loop.tone(turn * 13.0) + 0.5 * loop.tone(turn * 26.0, 1.0) + 0.35 * loop.tone(turn * 17.0, 2.0)
        mix = mix + p["gears"] * 0.3 * (0.35 + 0.65 * load) * (0.4 + 0.6 * speed) * whine
    if p["blower"] > 0:
        whine = (loop.tone(turn * p["order"]) + 0.55 * loop.tone(turn * p["order"] * 2, 0.7)
                 + 0.25 * loop.tone(turn * p["order"] * 3, 1.9))
        mix = mix + p["blower"] * 0.42 * (0.25 + 0.75 * load) * (0.35 + 0.65 * speed) * whine
    if p["turbo"] > 0:
        spool = np.clip((speed - 0.18) / 0.5, 0, 1) * (0.12 + 0.88 * load)
        note = p["turbohz"] * (0.4 + 0.6 * speed)
        waver = 1.0 + 0.25 * loop.noise(lowpass(f, 9.0, 2))
        whistle = 0.8 * loop.tone(note) * waver + 0.35 * loop.tone(note * 1.007, 1.3)
        air = loop.noise(np.abs(peak(f, note * 0.8, 3.0)))
        mix = mix + p["turbo"] * 0.3 * spool * (0.6 * whistle + 0.55 * air)
    if p["pops"] > 0 and load < 0.5:
        amount = p["pops"] * (1 - 2 * load) * np.clip((speed - 0.2) / 0.35, 0, 1)
        number = rng.poisson(9.0 * amount * loop.size / loop.rate)
        for start in rng.integers(0, loop.size, number):
            length = int(loop.rate * rng.uniform(0.018, 0.05))
            t = np.arange(length) / loop.rate
            bang = rng.standard_normal(length) * np.exp(-t / 0.006) + 1.2 * np.sin(2 * np.pi * 150 * t) * np.exp(-t / 0.014)
            index = (start + np.arange(length)) % loop.size
            mix[index] += bang * rng.uniform(0.5, 1.5) * (0.5 + amount)

    tone = 1.0 + (10 ** (p["bass"] / 20) - 1) * lowpass(f, 160.0, 1)
    tone = tone * (1.0 + (10 ** (p["treble"] / 20) - 1) * highpass(f, 2000.0, 1))
    return loop.finish(loop.filter(mix, tone * highpass(f, 35.0, 2))), loop.revs


def to_level(x, rms):
    """A loop at a level, its peaks rounded under full scale (nothing clipped)."""
    x = unit(x) * rms
    knee = PEAK * 0.72
    over = np.abs(x) > knee
    x[over] = np.sign(x[over]) * (knee + (PEAK - knee) * np.tanh((np.abs(x[over]) - knee) / (PEAK - knee)))
    return x


def pcm16(x):
    return np.clip(np.round(x), -32768, 32767).astype("<i2")


def make_loop(p, revs, idle, redline, load, seconds):
    x, true = synthesise(p, revs, idle, redline, load, seconds, seed=int(p.get("seed", 1)) * 2 + (load < 0.5))
    rms = LOOP_RMS * p["loud"] * (1.0 if load >= 0.5 else p["offlevel"] + 0.15)
    return pcm16(to_level(x, rms)), true


def make_shift(p):
    """A gear change: the gearbox's clunk, the exhaust's bang, the turbo's sigh."""
    rng = np.random.default_rng(int(p.get("seed", 1)) + 77)
    length = 0.62 if p["dump"] > 0.05 else 0.42
    n = int(RATE * length)
    t = np.arange(n) / RATE
    f = np.fft.rfftfreq(2 * n, 1.0 / RATE)

    def rush(response):
        x = np.fft.irfft(np.fft.rfft(rng.standard_normal(2 * n)) * response, 2 * n)[:n]
        return x / (x.std() + 1e-12)

    out = np.zeros(n)
    for start, gain in ((0.004, 1.0), (0.075, 0.6)):          # out of one gear, into the next
        u = np.maximum(t - start, 0) * (t >= start)
        on = t >= start
        out += on * p["thump"] * gain * (1.8 * np.sin(2 * np.pi * 78 * u) * np.exp(-u / 0.035)
                                         + 0.5 * np.sin(2 * np.pi * 410 * u) * np.exp(-u / 0.012)
                                         + 0.35 * rush(np.abs(peak(f, 1900.0, 2.0))) * np.exp(-u / 0.008))
    u = np.maximum(t - 0.03, 0)
    out += (t >= 0.03) * p["crack"] * 1.6 * (rush(lowpass(f, 2600.0, 1) * highpass(f, 90.0, 1)) * np.exp(-u / 0.022)
                                             + np.sin(2 * np.pi * 120 * u) * np.exp(-u / 0.05))
    u = np.maximum(t - 0.05, 0)
    sigh = rush(np.abs(peak(f, 3300.0, 1.1)))
    out += (t >= 0.05) * p["dump"] * 0.8 * sigh * (1 - np.exp(-u / 0.012)) * np.exp(-u / 0.13)
    out *= np.minimum(1.0, (length - t) / 0.03)               # to nothing at its end
    top = np.abs(out).max()
    if top < 1e-6:
        return np.zeros(n, "<i2")
    amount = min(1.0, 0.35 + max(p["thump"], p["crack"], p["dump"]))
    return pcm16(to_level(out, SHIFT_RMS * amount * p["loud"]))


def build_sounds(p, idle, redline, opponents=True):
    """Everything a car's banks need: {on, off, shift, opponent}, each with its samples."""
    root, semitones, at = fit_pitch(idle, redline, p["at"] * redline, p["range"])
    sounds = {}
    for name, load in (("on", 1.0), ("off", 0.0)):
        samples, true = make_loop(p, at, idle, redline, load, LOOP_SECONDS)
        sounds[name] = {"pcm": samples, "root": root, "range": semitones, "revs": true}
    sounds["shift"] = {"pcm": make_shift(p)}
    if opponents:
        root, semitones, at = fit_pitch(idle, redline, p["at"] * redline, p["range"], OPPONENT_BEND)
        samples, true = make_loop(p, at, idle, redline, 1.0, OPPONENT_SECONDS)
        sounds["opponent"] = {"pcm": samples, "root": root, "range": semitones, "revs": true}
    return sounds


# ------------------------------------------------------------------- the banks

LAYER, DATA, SKIP, END = 0xfe, 0xfd, 0xfc, 0xff
T_PRIORITY, T_ROOT, T_RANGE, T_SCATTER, T_SEND = 0x06, 0x07, 0x0a, 0x11, 0x13
T_CHANNELS, T_CODEC, T_RATE, T_FRAMES, T_LOOP, T_LOOP_END, T_OFFSET = 0x82, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88
T_POSITION, T_LEVEL, T_OUTPUT, T_OUTPUT2 = 0x8a, 0x91, 0x92, 0x93


def read_bank(data):
    """A bank's patches: each None, or its layers -- [(tag, value)], samples as bytes."""
    if data[:4] != b"BNKl":
        raise SoundError("not a sound bank")
    version, count = struct.unpack("<HH", data[4:8])
    table = 20 if version >= 4 else 12
    patches = []
    for i in range(count):
        place = table + 4 * i
        offset, = struct.unpack("<I", data[place:place + 4])
        if not offset:
            patches.append(None)
            continue
        at = place + offset
        if data[at:at + 2] != b"PT":
            raise SoundError("patch %d is not where the bank says" % i)
        at += 8 if data[at + 3] & 2 else 4
        layers, tags = [], []
        while True:
            tag = data[at]
            if tag in (END, LAYER):
                layers.append(tags)
                tags = []
                if tag == END:
                    break
                at += 1
            elif tag in (SKIP, DATA):
                at += 1
            else:
                size = data[at + 1]
                tags.append((tag, int.from_bytes(data[at + 2:at + 2 + size], "big")))
                at += 2 + size
        made = []
        for tags in layers:
            t = dict(tags)
            if t.get(T_CODEC):
                raise SoundError("patch %d is compressed (%d)" % (i, t[T_CODEC]))
            size = t[T_FRAMES] * t.get(T_CHANNELS, 1) * 2
            samples = data[t[T_OFFSET]:t[T_OFFSET] + size]
            made.append((tags, samples.ljust(size, b"\0")))   # some add-ons' last patch runs off the end
        patches.append(made)
    return patches


def _tag(tag, value):
    """A tag as the game's reader takes it (sub_5229d0): big-endian, as short as it goes."""
    size = 4 if tag in (T_OFFSET, T_POSITION, T_OUTPUT2) else max(1, (int(value).bit_length() + 7) // 8)
    return bytes([tag, size]) + int(value).to_bytes(size, "big")


def write_bank(patches):
    """A version 4 bank, as the retail cars' newest are laid out."""
    count = len(patches)
    table = 20 + 4 * count

    def headers(offsets):
        out, places, at = b"", [], table
        for patch in patches:
            if not patch:
                places.append(0)
                continue
            body = b"PT\0\0"
            for n, (tags, samples) in enumerate(patch):
                body += bytes([LAYER]) if n else b""
                split = [t for t in tags if t[0] < 0x80], [t for t in tags if t[0] >= 0x80 and t[0] != T_OFFSET]
                body += b"".join(_tag(*t) for t in split[0]) + bytes([DATA])
                body += b"".join(_tag(*t) for t in split[1]) + _tag(T_OFFSET, offsets.get(samples, 0))
            body += bytes([END])
            body += b"\0" * (-len(body) % 4)
            places.append(at + len(out))
            out += body
        return out, places

    head, _ = headers({})
    start = table + len(head)
    start += -start % 8
    offsets, blocks, at = {}, [], start
    for patch in patches:
        for _, samples in patch or []:
            if samples not in offsets:                       # layers may share a recording
                offsets[samples] = at
                padded = samples + b"\0" * (-len(samples) % 8)
                blocks.append(padded)
                at += len(padded)
    head, places = headers(offsets)
    size = at - start
    out = b"BNKl" + struct.pack("<HHIII", 4, count, start, size, 0xffffffff)
    for i, place in enumerate(places):
        out += struct.pack("<I", place - (20 + 4 * i) if place else 0)
    out += head
    return out + b"\0" * (start - len(out)) + b"".join(blocks)


def loop_patch(sound, priority=100, extra=((T_LEVEL, 50),)):
    pcm = sound["pcm"]
    tags = [(T_PRIORITY, priority), (T_ROOT, sound["root"]), (T_RANGE, sound["range"]), (T_SEND, 100),
            (T_RATE, RATE), (T_FRAMES, len(pcm)), (T_LOOP, 0), (T_LOOP_END, len(pcm) - 1), *extra, (T_POSITION, 0)]
    return [(tags, pcm.tobytes())]


def shift_patch(sound):
    pcm = sound["pcm"]
    return [([(T_SCATTER, 200), (T_RATE, RATE), (T_FRAMES, len(pcm)), (T_POSITION, 0)], pcm.tobytes())]


def mono_horn(horn, extra):
    """The horn for an opponent's bank: its first layer, one channel, out of the way."""
    if not horn:
        return None
    tags, samples = horn[0]
    t = dict(tags)
    if t.get(T_CHANNELS, 1) == 2:
        samples = np.frombuffer(samples, "<i2").reshape(-1, 2).astype(int).mean(axis=1).astype("<i2").tobytes()
    drop = (T_PRIORITY, T_CHANNELS, T_LEVEL, T_OUTPUT, T_OUTPUT2, T_OFFSET, T_POSITION)
    kept = [x for x in tags if x[0] not in drop]
    return [([(T_PRIORITY, 20)] + kept + list(extra) + [(T_POSITION, 0)], samples)]


def make_banks(sounds, horn):
    """{file: bytes}: a car's four banks."""
    on, off, shift = loop_patch(sounds["on"]), loop_patch(sounds["off"]), shift_patch(sounds["shift"])
    whole = write_bank([on, off, shift, horn])
    flat, deep = ((T_OUTPUT, 1),), ((T_OUTPUT, 2), (T_OUTPUT2, 0))      # as the retail pairs differ
    other = sounds["opponent"]
    return {
        "car.bnk": whole,
        "scar.bnk": whole,
        "ocar.bnk": write_bank([loop_patch(other, 92, flat), None, None, mono_horn(horn, flat)]),
        "ocard.bnk": write_bank([loop_patch(other, 92, deep), None, None, mono_horn(horn, deep)]),
    }


# -------------------------------------------------------------------- the cars

def set_archive(data, changes):
    """A BIGF archive with entries replaced, added, or (None) taken out."""
    left = {name.lower(): body for name, body in changes.items()}
    contents = []
    for name, offset, size in bigf_entries(data):
        if name.lower() in left:
            body = left.pop(name.lower())
            if body is None:
                continue
        else:
            body = data[offset:offset + size]
        contents.append((name, body))
    contents += [(name, body) for name, body in left.items() if body is not None]
    start = 16 + sum(9 + len(name.encode("latin-1")) for name, _ in contents)
    table, blocks, at = b"", [], start
    for name, body in contents:
        pad = -at % 4
        blocks += [b"\0" * pad, body]
        at += pad
        table += struct.pack(">II", at, len(body)) + name.encode("latin-1") + b"\0"
        at += len(body)
    return b"BIGF" + struct.pack(">III", at, len(contents), start) + table + b"".join(blocks)


class Car:
    def __init__(self, name, root=None):
        self.root = Path(root or CARMODEL)
        self.name = name.lower()
        self.folder = self.root / self.name
        self.archive = self.folder / "car.viv"
        if not re.fullmatch(r"[a-z0-9_]+", self.name) or not self.archive.is_file():
            raise SoundError("%s: no such car in %s" % (name, self.root))
        self.data = self.archive.read_bytes()
        self.files = {n.lower(): (o, s) for n, o, s in bigf_entries(self.data)}

    def entry(self, name):
        if name not in self.files:
            return None
        offset, size = self.files[name]
        return self.data[offset:offset + size]

    @property
    def stock(self):
        return self.name in STOCK

    @property
    def title(self):
        text = self.entry("fedata.eng") or b""
        strings = [s.decode("latin-1").strip() for s in re.findall(rb"[\x20-\x7e\xa0-\xff]{2,}", text[0x20:])]
        return max(strings[:3], key=len) if strings else self.name

    def revs(self):
        """(idle, redline) of its carp.txt, the ones the game goes by."""
        text = (self.entry("carp.txt") or b"").decode("latin-1").replace("\r", "")
        out = []
        for number in (12, 13):
            found = re.search(r"\(%d\)\s*\n\s*([\d.]+)" % number, text)
            out.append(float(found.group(1)) if found else (800.0, 6500.0)[number - 12])
        idle, redline = out
        redline = min(max(redline, 2500.0), 20000.0)
        return min(max(idle, 500.0), redline * 0.4), redline

    def horn(self):
        """Its own horn; the game's common one where the car brings no bank."""
        for data in (self.original("car.bnk"), self.common()):
            if data:
                try:
                    patches = read_bank(data)
                except (SoundError, struct.error, IndexError, KeyError):
                    continue
                if len(patches) > PATCH_HORN and patches[PATCH_HORN]:
                    return patches[PATCH_HORN]
        return None

    def common(self):
        path = self.root.parent / "audio" / "sfx" / "gencar.bnk"
        return path.read_bytes() if path.is_file() else None

    def holds(self):
        """Which of the four patches its own bank has, as text."""
        data = self.entry("car.bnk")
        if not data:
            return "no bank"
        names = ("on", "off", "shift", "horn")
        try:
            return " ".join(n for n, patch in zip(names, read_bank(data)) if patch)
        except (SoundError, struct.error, IndexError, KeyError) as bad:
            return "unreadable: %s" % bad

    # --- in and out of the archive

    @property
    def backup(self):
        return originals_of(self.root, self.name)

    @property
    def installed(self):
        return (self.backup / "banks.json").is_file()

    def original(self, name):
        """One of its banks as it came, whatever is installed over it."""
        if self.installed:
            path = self.backup / name
            return path.read_bytes() if path.is_file() else None
        return self.entry(name)

    def install(self, banks):
        if not self.installed:
            self.backup.mkdir(parents=True, exist_ok=True)
            loose = [n for n in BANK_FILES if (self.folder / n).is_file()]
            for name in BANK_FILES:
                body = self.entry(name)
                if body is not None:
                    (self.backup / name).write_bytes(body)
            write_whole(self.backup / "banks.json", (json.dumps(
                {"archive": [n for n in BANK_FILES if n in self.files], "loose": loose}, indent=2) + "\n").encode())
        write_whole(self.archive, set_archive(self.data, banks))
        for name, body in banks.items():
            write_whole(self.folder / name, body)
        self.__init__(self.name, self.root)

    def restore(self):
        if not self.installed:
            raise SoundError("%s: nothing to restore, its sounds are its own" % self.name)
        record = json.loads((self.backup / "banks.json").read_text())
        banks = {n: (self.backup / n).read_bytes() if n in record["archive"] else None for n in BANK_FILES}
        write_whole(self.archive, set_archive(self.data, banks))
        for name in BANK_FILES:
            path = self.folder / name
            if banks[name] is not None and name in record["loose"]:
                write_whole(path, banks[name])
            elif path.is_file():
                path.unlink()
        (self.backup / "banks.json").replace(self.backup / "banks.json.done")
        self.__init__(self.name, self.root)


def car_names(root=None):
    root = Path(root or CARMODEL)
    return sorted(p.parent.name for p in root.glob("*/car.viv") if p.parent.name != "traffic")


# ----------------------------------------------------------------- the presets

def clean(values):
    """A preset's sliders, all of them, in their ranges."""
    p = dict(DEFAULTS)
    p["layout"] = values.get("layout", "v8x")
    if p["layout"] not in LAYOUTS:
        raise SoundError("no such engine layout: %r" % (p["layout"],))
    for key, (low, high) in LIMITS.items():
        value = float(values.get(key, p[key]))
        if not math.isfinite(value):
            raise SoundError("%s is not a number" % key)
        p[key] = min(max(value, low), high)
    p["seed"] = min(max(int(values.get("seed", 1)), 1), 9999)
    return p


def preset_of(name, presets=None):
    """(engine's name, sliders) for a car: its family's, with its own on top."""
    presets = presets or load_presets()
    own = presets["cars"].get(name)
    if own is None:
        return "no preset yet: a plain V8", clean({})
    values = dict(presets["families"].get(own.get("family", ""), {}))
    values.update(own.get("set", {}))
    return own["engine"], clean(values)


def save_preset(name, values, engine=None):
    presets = load_presets()
    own = presets["cars"].setdefault(name, {"engine": "custom", "family": ""})
    family = clean(presets["families"].get(own.get("family", ""), {}))
    p = clean(values)
    own["set"] = {k: (int(v) if v == int(v) else round(v, 4)) if isinstance(v, float) else v for k, v in p.items() if v != family[k]}
    if engine:
        own["engine"] = str(engine)[:80]
    save_presets(presets)


# ----------------------------------------------------------------- the WAV files

def write_wav(path, samples, rate=RATE):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm16(samples).tobytes())


def crossfade():
    """The game's table at 0x552a38: a loop's volume by its share of the throttle, 0 to 128."""
    return np.floor(127 * np.log10(1 + 9 * np.arange(129) / 128.0) + 0.3)


def play_as_game(sounds, revs, throttle, redline):
    """The two loops as the race would play them, revs and throttle a sample each."""
    bend = bend_at(revs, redline)
    table = crossfade()
    at = np.clip(np.round(throttle * 127), 0, 127).astype(int)
    out = np.zeros(len(revs))
    for name, volume in (("on", table[at]), ("off", table[128 - at])):
        s = sounds[name]
        pcm = s["pcm"].astype(float)
        place = np.cumsum(play_rate(bend, s["root"], s["range"])) % len(pcm)
        low = place.astype(int)
        part = place - low
        wavef = pcm[low] * (1 - part) + pcm[(low + 1) % len(pcm)] * part
        out += wavef * volume / 127.0 * (0.29 + 0.71 * np.minimum(bend, BEND_MAX) / BEND_MAX)
    return out * 0.7


def demo_drive(sounds, idle, redline, gears=5):
    """A start from rest through the gears and a lift, as the race would sound."""
    revs, throttle, shifts = [np.full(RATE // 2, idle)], [np.zeros(RATE // 2)], []
    low = idle
    for gear in range(gears):
        n = int(RATE * (1.1 + 0.55 * gear))
        t = np.linspace(0, 1, n)
        revs.append(low + (redline * 0.985 - low) * (1 - (1 - t) ** 1.5))
        throttle.append(np.ones(n))
        if gear < gears - 1:
            shifts.append(sum(map(len, revs)))
            low = redline * (0.62 + 0.04 * gear)
            n = int(RATE * 0.16)
            revs.append(np.linspace(redline * 0.985, low, n))
            throttle.append(np.zeros(n))
    n = int(RATE * 3.0)
    revs.append(np.linspace(redline * 0.985, max(idle, redline * 0.3), n))
    throttle.append(np.zeros(n))
    revs, throttle = np.concatenate(revs), np.concatenate(throttle)
    smooth = int(RATE * 0.05)
    throttle = np.convolve(np.pad(throttle, (smooth, 0), "edge"), np.ones(smooth) / smooth, "valid")[:len(revs)]
    out = play_as_game(sounds, revs, throttle, redline)
    shift = sounds["shift"]["pcm"].astype(float) * 0.7
    for at in shifts:
        end = min(len(out), at + len(shift))
        out[at:end] += shift[:end - at]
    top = np.abs(out).max()
    return out * min(1.0, 32000.0 / (top + 1e-9))


def render_states(car, out):
    """Every state's WAV of a car, into a folder, with states.json saying what each is."""
    engine, p = preset_of(car.name)
    idle, redline = car.revs()
    sounds = build_sounds(p, idle, redline)
    folder = Path(out) / car.name
    folder.mkdir(parents=True, exist_ok=True)
    states = []
    for name, share in STATE_SPEEDS:
        revs = idle * 1.05 if share is None else redline * share
        for state, load in (("on", 1.0), ("off", 0.0)):
            samples, true = make_loop(p, revs, idle, redline, load, 2.0)
            file = "%s_%s_%s_%drpm.wav" % (car.name, name, state, round(true))
            write_wav(folder / file, samples)
            states.append({"file": file, "speed": name, "throttle": state, "rpm": round(true, 1), "loop": [0, len(samples) - 1]})
    for name in ("on", "off", "shift", "opponent"):
        write_wav(folder / ("%s_game_%s.wav" % (car.name, name)), sounds[name]["pcm"])
    write_wav(folder / ("%s_demo_drive.wav" % car.name), demo_drive(sounds, idle, redline))
    (folder / "states.json").write_text(json.dumps(
        {"car": car.name, "engine": engine, "idle": idle, "redline": redline, "states": states,
         "game": {n: {k: s[k] for k in ("root", "range", "revs")} for n, s in sounds.items() if "root" in s}},
        indent=2) + "\n", encoding="utf-8")
    return folder


def install_car(car, values=None, stock=False):
    if car.stock and not stock:
        raise SoundError("%s is one of the game's own cars: left alone (--stock to change it too)" % car.name)
    if not values and car.name not in load_presets()["cars"]:
        raise SoundError("%s has no preset yet: make it one in the editor" % car.name)
    p = clean(values) if values else preset_of(car.name)[1]
    banks = make_banks(build_sounds(p, *car.revs()), car.horn())
    for name, body in banks.items():
        read_bank(body)                                       # what the game would read, before it is written
    car.install(banks)
    return sum(len(b) for n, b in banks.items() if n == "car.bnk")


# ------------------------------------------------------------------ the editor

def state_of(name, root):
    car = Car(name, root)
    engine, p = preset_of(car.name)
    idle, redline = car.revs()
    return {"name": car.name, "title": car.title, "stock": car.stock, "installed": car.installed,
            "holds": car.holds(), "engine": engine, "params": p, "idle": idle, "redline": redline}


def render_answer(name, values, root):
    car = Car(name, root)
    idle, redline = car.revs()
    sounds = build_sounds(clean(values), idle, redline, opponents=False)
    out = {}
    for key, s in sounds.items():
        out[key] = {"pcm": base64.b64encode(s["pcm"].tobytes()).decode()}
        out[key].update({k: s[k] for k in ("root", "range", "revs") if k in s})
    s = sounds["on"]
    revs = np.array([idle, redline * 0.5, redline])
    out["heard"] = {}
    for box in REV_MARGIN:
        heard = play_rate(bend_at(revs, redline, 0, box), s["root"], s["range"]) * s["revs"]
        out["heard"][box] = [{"rpm": float(a), "heard": float(b)} for a, b in zip(revs, heard)]
    return out


def bank_answer(name, root):
    """What the car's bank holds now, for the editor to play beside the new one:
    each patch's longest layer (the retail loops have a quiet hum over it)."""
    car = Car(name, root)
    data = car.entry("car.bnk") or car.common()
    if not data:
        return {}
    out = {}
    for key, patch in zip(("on", "off", "shift"), read_bank(data)):
        if not patch:
            continue
        tags, samples = max(patch, key=lambda layer: dict(layer[0])[T_FRAMES])
        t = dict(tags)
        pcm = np.frombuffer(samples, "<i2").reshape(-1, t.get(T_CHANNELS, 1)).astype(int).mean(axis=1).astype("<i2")
        last = min(t.get(T_LOOP_END, len(pcm) - 1), len(pcm) - 1)
        out[key] = {"pcm": base64.b64encode(pcm.tobytes()).decode(), "rate": t.get(T_RATE, RATE),
                    "root": t.get(T_ROOT, ROOT_CENTRE), "range": t.get(T_RANGE, 1), "loop": [t.get(T_LOOP, 0), last]}
    return out


def make_handler(root, first):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send(self, body, kind="application/json", code=200):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def ours(self):
            """Only this page: another site open in the browser must not write to the cars."""
            host = "127.0.0.1:%d" % self.server.server_address[1]
            return self.headers.get("Host") == host and self.headers.get("Origin", "http://" + host) == "http://" + host

        def do_GET(self):
            if not self.ours():
                return self.send({"error": "not from here"}, code=403)
            try:
                if self.path == "/":
                    return self.send(PAGE.read_bytes(), "text/html; charset=utf-8")
                if self.path == "/api/start":
                    cars = [state_of(n, root) for n in car_names(root)]
                    return self.send({
                        "cars": cars, "first": first, "rate": RATE,
                        "sliders": [dict(zip(("key", "label", "group", "min", "max", "step", "default", "help"), s)) for s in SLIDERS],
                        "layouts": {k: v[0] for k, v in LAYOUTS.items()}, "table": crossfade().tolist(),
                        "states": [[n, s] for n, s in STATE_SPEEDS], "margin": REV_MARGIN})
                self.send({"error": "no such page"}, code=404)
            except (SoundError, OSError, ValueError, KeyError) as bad:
                self.send({"error": str(bad)}, code=400)

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if not self.ours() or size > 1 << 16:
                return self.send({"error": "not from here"}, code=403)
            try:
                asked = json.loads(self.rfile.read(size))
                name = asked["car"]
                if self.path == "/api/render":
                    return self.send(render_answer(name, asked["params"], root))
                if self.path == "/api/state":
                    car = Car(name, root)
                    idle, redline = car.revs()
                    revs = min(max(float(asked["revs"]), idle * 0.8), redline * 1.1)
                    pcm, true = make_loop(clean(asked["params"]), revs, idle, redline, float(bool(asked["on"])), 2.0)
                    return self.send({"pcm": base64.b64encode(pcm.tobytes()).decode(), "revs": true})
                if self.path == "/api/bank":
                    return self.send(bank_answer(name, root))
                car = Car(name, root)
                if self.path == "/api/save":
                    save_preset(car.name, asked["params"], asked.get("engine"))
                elif self.path == "/api/install":
                    install_car(car, asked["params"], stock=bool(asked.get("stock")))
                elif self.path == "/api/restore":
                    car.restore()
                else:
                    return self.send({"error": "no such page"}, code=404)
                self.send(state_of(name, root))
            except (SoundError, OSError, ValueError, KeyError, TypeError, struct.error) as bad:
                self.send({"error": str(bad)}, code=400)

    return Handler


def serve(root, first, port, open_page):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), make_handler(root, first))
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    print("Engine sound editor at %s -- Ctrl+C stops it" % url)
    if open_page:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     epilog="The header of this file has the details.")
    parser.add_argument("command", nargs="?", default="edit", choices=("edit", "list", "render", "install", "restore"))
    parser.add_argument("cars", nargs="*", help="car folders (gamedata/carmodel/<car>)")
    parser.add_argument("--added", action="store_true", help="every car but the game's own")
    parser.add_argument("--stock", action="store_true", help="the game's own cars may be changed too")
    parser.add_argument("--out", default="engine-sounds", help="render: the folder for the WAVs")
    parser.add_argument("--car", help="edit: the car to open on")
    parser.add_argument("--port", type=int, default=0, help="edit: the port (0: a free one)")
    parser.add_argument("--no-open", action="store_true", help="edit: do not open the browser")
    parser.add_argument("--root", type=Path, default=CARMODEL, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if args.command == "edit":
            serve(args.root, args.car or (args.cars[0] if args.cars else None), args.port, not args.no_open)
            return 0
        names = args.cars or (car_names(args.root) if args.added or args.command == "list" else [])
        if args.added:
            names = [n for n in names if n not in STOCK]
        if not names:
            parser.error("name a car, or --added")
        failed = 0
        for name in names:
            try:
                car = Car(name, args.root)
                if args.command == "list":
                    engine = preset_of(car.name)[0]
                    print("%-5s %-34s %-42s %-6s %-20s%s" % (car.name, car.title[:34], engine[:42], "stock" if car.stock else "added",
                                                           car.holds(), " (installed)" if car.installed else ""))
                elif args.command == "render":
                    print(render_states(car, args.out))
                elif args.command == "install":
                    print("%s: car.bnk, %d KB, and its split-screen and opponent banks" % (car.name, install_car(car, stock=args.stock) // 1024))
                else:
                    car.restore()
                    print("%s: its own sounds are back" % car.name)
            except SoundError as bad:
                print(bad, file=sys.stderr)
                failed += 1
        return 1 if failed else 0
    except (SoundError, OSError) as bad:
        sys.exit(str(bad))


if __name__ == "__main__":
    sys.exit(main())
