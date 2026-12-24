#!/usr/bin/env python3
"""Make the sounds of the Open Blades theme: python3 draw_sounds.py OUT_DIR
All of them are computed here, from filtered noise and sine waves; no recording is used. 48 kHz, 16 bit, stereo."""
import os, sys, wave
import numpy as np

SR = 48000
rng = np.random.RandomState(44)


def t(sec):
    return np.arange(int(SR * sec)) / SR


def air(sec, path, width):
    """noise through a band that moves along `path` (Hz at evenly spaced moments): the whoosh of a blade"""
    n = int(SR * sec)
    size, hop = 1024, 256
    x = rng.randn(n + 2 * size)
    out, win = np.zeros(n + 2 * size), np.hanning(size)
    freq = np.fft.rfftfreq(size, 1 / SR)
    for i in range(0, n + size, hop):
        c = np.interp(i / (n + size), np.linspace(0, 1, len(path)), path)
        band = np.exp(-(np.log2(np.maximum(freq, 20) / c) / width) ** 2)
        out[i:i + size] += np.fft.irfft(np.fft.rfft(x[i:i + size] * win) * band) * win
    out = out[size // 2:size // 2 + n]
    return out / np.abs(out).max()


def tone(sec, f0, f1, decay, harm=(1, .25, .08)):
    """a soft bell-like tone gliding from f0 to f1"""
    x = t(sec)
    ph = 2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-x / (sec / 5))) / SR
    y = sum(a * np.sin(ph * (k + 1)) * np.exp(-x / (decay / (1 + .6 * k))) for k, a in enumerate(harm))
    return y * np.minimum(x / .004, 1)


def shape(sec, up, peak):
    """rise over `up` s, then fade to nothing at the end"""
    x = t(sec)
    return np.minimum(x / up, 1) ** 1.6 * np.clip((sec - x) / (sec - up), 0, 1) ** peak


def at(y, x, start, gain=1.0):
    i = int(SR * start)
    n = min(len(x), len(y) - i)
    y[i:i + n] += x[:n] * gain
    return y


def save(name, y, level, pan=(1.0, 1.0), wide=0):
    y = y / np.abs(y).max() * level
    n = min(240, len(y) // 4)
    y[-n:] *= np.linspace(1, 0, n)
    left, right = y * pan[0], np.concatenate([np.zeros(wide), y])[:len(y)] * pan[1]
    pcm = np.round(np.stack([left, right], 1) * 32767).astype("<i2")
    with wave.open(f"{OUT}/{name}.wav", "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"  {name:8s} {len(y) / SR:.2f} s")


OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
# moving along the blades: a short sweep of air and the click of the blade landing, each of the four a little higher
for k in range(4):
    p = 2 ** (k / 6)
    y = air(.30, [900 * p, 2300 * p, 3300 * p, 2500 * p, 1500 * p], .42) * shape(.30, .07, 1.7)
    y = at(y, tone(.10, 520 * p, 300 * p, .018), .115, .34)
    save(f"blade_{k + 1}", at(y, air(.03, [5200, 4200], .5) * np.exp(-t(.03) / .006), .112, .30), .15, wide=14)
# opening a game list: a longer sweep that ends in two soft notes
y = air(.54, [500, 1100, 2400, 3600, 2600, 1800], .5) * shape(.54, .16, 2.0)
y = at(y, tone(.34, 700, 659.3, .10), .15, .26)
save("open", at(y, tone(.30, 1020, 987.8, .11), .215, .24), .24, wide=18)
# moving in a list: a small wooden tick
y = tone(.075, 1650, 1180, .011, (1, .35, .2))
save("move", at(y, air(.012, [6000, 5000], .5) * np.exp(-t(.012) / .003), 0, .35), .17)
# starting a game: a press and a bright answer
y = at(np.zeros(int(SR * .34)), tone(.09, 500, 390, .022), 0, .8)
y = at(y, tone(.28, 1200, 1174.7, .075), .055, .55)
save("select", at(y, tone(.24, 1800, 1760, .07), .095, .38), .14, wide=10)
# the menu opening: a rounded pop
y = tone(.20, 300, 620, .05, (1, .3, .1))
save("menu", at(y, air(.14, [1200, 2600, 2000], .5) * shape(.14, .02, 2), 0, .16), .08, wide=10)
