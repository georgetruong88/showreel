#!/usr/bin/env python3
"""
Showreel score — generated from scratch with numpy, so it carries no licence.

120 BPM (one beat every 0.5s, i.e. every 15 video frames), arranged against the
same scene boundaries the video cuts on. Writes reel_audio.wav.
"""

import os
import wave
import numpy as np

SR = 44100
DUR = 99.0                      # must match the video: 2970 frames @ 30fps
BPM = 120.0
BEAT = 60.0 / BPM               # 0.5s
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "reel_audio.wav")

N = int(SR * DUR)
left = np.zeros(N, dtype=np.float64)
right = np.zeros(N, dtype=np.float64)


def add(buf, start_s, sig, gain=1.0):
    """Mix `sig` into `buf` at `start_s` seconds, clipping at the buffer end."""
    i = int(start_s * SR)
    if i >= len(buf) or i < 0:
        return
    n = min(len(sig), len(buf) - i)
    buf[i:i + n] += sig[:n] * gain


def add_st(sig, start_s, gain=1.0, pan=0.0):
    """Mix into both channels with a simple equal-ish pan (-1 L .. +1 R)."""
    add(left, start_s, sig, gain * (1.0 - max(0.0, pan)))
    add(right, start_s, sig, gain * (1.0 + min(0.0, pan)))


def env_exp(n, decay, attack=0.002):
    """Percussive envelope: fast attack, exponential decay."""
    t = np.arange(n) / SR
    e = np.exp(-t / decay)
    a = int(attack * SR)
    if a > 1:
        e[:a] *= np.linspace(0, 1, a)
    return e


def kick(decay=0.30):
    """Sine pitch-drop from 120Hz to 45Hz, plus a transient click."""
    n = int(SR * 0.45)
    t = np.arange(n) / SR
    f = 45 + 75 * np.exp(-t / 0.035)
    phase = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(phase) * env_exp(n, decay)
    click = np.random.default_rng(1).normal(0, 1, n) * env_exp(n, 0.004) * 0.25
    return body + click


def sub(freq, dur):
    """Rounded sine bass with a touch of second harmonic."""
    n = int(SR * dur)
    t = np.arange(n) / SR
    s = np.sin(2 * np.pi * freq * t) + 0.22 * np.sin(4 * np.pi * freq * t)
    e = np.minimum(1.0, t / 0.012) * np.exp(-t / (dur * 0.55))
    return s * e


def blip(freq, dur=0.13, harm=5):
    """Soft saw built from a few harmonics — the arpeggio voice."""
    n = int(SR * dur)
    t = np.arange(n) / SR
    s = np.zeros(n)
    for h in range(1, harm + 1):
        s += np.sin(2 * np.pi * freq * h * t) / h
    return s * env_exp(n, dur * 0.34, attack=0.004)


def pad(freq, dur):
    """Detuned drone pair, sits under everything."""
    n = int(SR * dur)
    t = np.arange(n) / SR
    s = (np.sin(2 * np.pi * freq * t)
         + np.sin(2 * np.pi * freq * 1.004 * t)
         + 0.5 * np.sin(2 * np.pi * freq * 2 * t))
    fade = np.minimum(1.0, t / 0.6) * np.minimum(1.0, (dur - t) / 0.6)
    return s * np.clip(fade, 0, 1)


def impact(decay=1.1):
    """Scene-cut hit: noise crack over a low boom."""
    n = int(SR * 1.6)
    t = np.arange(n) / SR
    rng = np.random.default_rng(4)
    boom = np.sin(2 * np.pi * (38 + 40 * np.exp(-t / 0.05)) * t) * env_exp(n, decay)
    crack = rng.normal(0, 1, n) * env_exp(n, 0.07) * 0.35
    return boom + crack


def riser(dur=2.0):
    """Noise + rising tone that leads into a cut."""
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(9)
    ramp = (t / dur) ** 2
    tone = np.sin(2 * np.pi * np.cumsum(200 + 900 * ramp) / SR)
    return (rng.normal(0, 1, n) * 0.35 + tone * 0.5) * ramp


# ------------------------------------------------------------------ arrangement

# Scene boundaries in seconds, matching the video timeline exactly.
T_TITLE, T_CONSTRAINT, T_RELEASES = 3.2, 6.0, 12.0
T_CADENCE, T_GALLERY, T_CATALOGUE = 34.0, 48.0, 65.0
T_WALL, T_STATS, T_END = 85.0, 92.0, 96.0

# Root note per 4-bar block: A minor - F - C - G, looping.
ROOTS = [55.00, 43.65, 65.41 / 2, 49.00]
SCALE = [1.0, 1.2, 1.5, 1.8, 2.0, 2.4, 3.0]     # minor-ish ratios for the arp

# --- 0:00-0:06 cold open: drone, typing ticks, then the title impact
add_st(pad(55.0, 6.4) * 0.5, 0.0, 0.13)
rng = np.random.default_rng(3)
for k in range(26):                                  # keystroke ticks
    add_st(blip(1800 + rng.integers(-300, 300), 0.02, harm=2), 0.42 + k * 0.055, 0.05)
add_st(impact(1.3), T_TITLE, 0.85)                   # the vermilion wipe
add_st(riser(1.4), T_CONSTRAINT - 1.4, 0.16)

# --- 0:06 onward: the pulse. Kick on every beat from the constraint card.
beat = 0.0
while beat < DUR:
    if beat >= T_CONSTRAINT - 0.01:
        # Drop the kick out for the end card, and thin it during the stats slam.
        if beat < T_END:
            g = 0.95
            if beat >= T_STATS:
                g = 0.0                              # slams carry their own hits
            elif beat < T_RELEASES:
                g = 0.7                              # lighter under the constraint card
            if g > 0:
                add_st(kick(), beat, g)
    beat += BEAT

# --- bass + pad: one root per bar (2 beats here = half-bar feel), from 0:06
bar = 0
t = T_CONSTRAINT
while t < T_STATS:
    root = ROOTS[bar % len(ROOTS)]
    add_st(sub(root, BEAT * 2), t, 0.46)
    add_st(sub(root, BEAT * 2), t + BEAT * 2, 0.40)
    add_st(pad(root * 2, BEAT * 4), t, 0.085)
    t += BEAT * 4
    bar += 1

# --- arpeggio: 8ths under the release roll, 16ths under the catalogue flood
def arp(t0, t1, step, gain, octave=4.0):
    i = 0
    t = t0
    while t < t1:
        root = ROOTS[int((t - T_CONSTRAINT) // (BEAT * 4)) % len(ROOTS)]
        ratio = SCALE[i % len(SCALE)]
        add_st(blip(root * octave * ratio, step * 0.9), t,
               gain * (0.75 + 0.25 * (i % 4 == 0)),
               pan=0.35 if i % 2 else -0.35)
        t += step
        i += 1

arp(T_RELEASES, T_CADENCE, BEAT / 2, 0.20)
arp(T_CADENCE, T_GALLERY, BEAT / 2, 0.17, octave=3.0)
arp(T_GALLERY, T_CATALOGUE, BEAT, 0.13, octave=3.0)        # gallery breathes
arp(T_CATALOGUE, T_WALL, BEAT / 4, 0.15, octave=4.0)       # flood drives
arp(T_WALL, T_STATS, BEAT / 4, 0.18, octave=5.0)           # wall builds

# --- accents on each scene cut
for cut in (T_CONSTRAINT, T_RELEASES, T_CADENCE, T_GALLERY, T_CATALOGUE, T_WALL):
    add_st(impact(0.8), cut, 0.5)

# --- a soft blip as each screenshot changes (51 frames = 1.7s apart)
for k in range(10):
    add_st(blip(330, 0.22, harm=4), T_GALLERY + k * 1.7, 0.13, pan=-0.2 if k % 2 else 0.2)

# --- a hit on every category card in the catalogue flood (every 2.5s)
for k in range(8):
    add_st(blip(110 * 2, 0.35, harm=7), T_CATALOGUE + k * 2.5, 0.16)

# --- ticks as the seventeen logos land on the wall (5 frames apart)
for k in range(17):
    add_st(blip(880 + k * 55, 0.07, harm=3), T_WALL + 0.2 + k * (5 / 30.0), 0.075,
           pan=0.3 if k % 2 else -0.3)

# --- the three stat slams
for k in range(3):
    add_st(impact(1.5), T_STATS + k * (40 / 30.0), 0.95)

# --- end card: one sustained low chord, then let it ring out
add_st(pad(55.0, 4.0), T_END - 0.2, 0.22)
add_st(pad(82.4, 3.6), T_END - 0.2, 0.13)
add_st(impact(2.2), T_END - 0.2, 0.6)
add_st(riser(1.6), T_STATS - 1.6, 0.20)              # riser into the stat slams

# ------------------------------------------------------------------ master

stereo = np.stack([left, right], axis=1)

# Fade the very top and tail so nothing clicks.
fi, fo = int(0.15 * SR), int(1.2 * SR)
stereo[:fi] *= np.linspace(0, 1, fi)[:, None]
stereo[-fo:] *= np.linspace(1, 0, fo)[:, None]

# Gentle soft-clip, then normalise just under full scale.
stereo = np.tanh(stereo * 0.8)
peak = np.max(np.abs(stereo))
if peak > 0:
    stereo *= 0.89 / peak

pcm = (stereo * 32767).astype(np.int16)
with wave.open(OUT, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())

print("wrote", OUT, "%.1fs" % DUR, "peak %.3f" % float(np.max(np.abs(stereo))))
