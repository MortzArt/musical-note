#!/usr/bin/env python3
"""
Synthesizes the sounds of Prima Vista (DESIGN.md sections 11 and 20): the tone of every note the app can show, five
small button sounds, and three for melody mode (the click of a beat, the click of the count-in, the end of a tune).
The noise is seeded, so two runs give identical files, and a sound added at the end leaves the earlier ones as
they were.

    src/sounds/<name>.snd   what the BUSY Bar plays: raw 16-bit little-endian mono PCM at 44.1 kHz, no header
    tools/sounds/<name>.wav the same sounds as WAV files, to listen to on a computer (not committed)

    python3 tools/make_sounds.py    (from the app folder; no packages needed)

The tones are in equal temperament with A4 = 440 Hz, one file per key from E flat 2 (the lowest note of the bass
clef with a flat) to A5 (the highest of the treble clef). A sharp and the flat above it are one key and one file,
named by the sharp: n_fs4.snd is F sharp 4 and G flat 4.
"""

import json
import math
import random
import struct
import wave
from pathlib import Path

RATE = 44100
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "sounds"
PREVIEW = ROOT / "tools" / "sounds"
NOTES = ROOT / "tools" / "notes.json"
rng = random.Random(11)

LOW_MIDI, HIGH_MIDI = 39, 81  # E flat 2 .. A5: tools/notes.json has the same two numbers (checked below)
TONE_SECONDS = 0.5
BUDGET_BYTES = 2_500_000
PITCH_CLASS = ("c", "cs", "d", "ds", "e", "f", "fs", "g", "gs", "a", "as", "b")


def frequency(midi):
    """Equal temperament, A4 = 440 Hz."""
    return 440.0 * 2 ** ((midi - 69) / 12)


def tone_name(midi):
    return f"n_{PITCH_CLASS[midi % 12]}{midi // 12 - 1}"


def silence(seconds):
    return [0.0] * int(seconds * RATE)


# A small speaker gives little below about 350 Hz, and the bass clef's notes start at 78 Hz. So a partial counts
# for less the further it is under that, and a low note is carried by its overtones: the ear still hears the pitch
# of the missing fundamental.
SPEAKER_FLOOR_HZ = 350.0
TOP_HZ = 9000.0


def pluck(midi, seconds=TONE_SECONDS, level=0.85):
    """The answer's tone: a soft plucked note between a music box and an electric piano. Up to twelve partials,
    the higher ones weaker and shorter-lived and a hair sharp, as on a struck string; a felt-soft start."""
    base = frequency(midi)
    height = (midi - LOW_MIDI) / (HIGH_MIDI - LOW_MIDI)  # 0 the lowest note, 1 the highest
    ring = 0.30 - 0.12 * height  # seconds the first partial takes to fall to 1/e: low notes ring longer
    partials = []
    for k in range(1, 13):
        f = k * base * math.sqrt(1 + 0.00018 * k * k)
        if f > TOP_HZ:
            break
        weight = k**-1.25 * min(1.0, f / SPEAKER_FLOOR_HZ) ** 1.5
        partials.append((2 * math.pi * f / RATE, weight, ring / (1 + 0.4 * (k - 1))))
    total = int(seconds * RATE)
    out = [0.0] * total
    for step, weight, decay in partials:
        fall = math.exp(-1 / (decay * RATE))
        amp = weight
        for i in range(total):
            out[i] += amp * math.sin(step * i)
            amp *= fall
    attack, release = int(0.006 * RATE), int(0.04 * RATE)
    for i in range(total):
        shape = 0.5 - 0.5 * math.cos(math.pi * min(1.0, i / attack))
        shape *= 0.5 - 0.5 * math.cos(math.pi * min(1.0, (total - 1 - i) / release))
        thump = 0.05 * rng.uniform(-1, 1) * math.exp(-i / (0.003 * RATE))  # the hammer's felt
        out[i] = (out[i] + thump) * shape
    peak = max(abs(v) for v in out)
    return [v * level / peak for v in out]


def note(freq, seconds, decay, level=0.5, bright=0.25, attack=0.004):
    """A short plucked note for the button sounds: a sine with two overtones, decaying."""
    out = []
    for i in range(int(seconds * RATE)):
        t = i / RATE
        w = 2 * math.pi * freq * t
        v = math.sin(w) + bright * (math.sin(2 * w) * 0.6 + math.sin(3 * w) * 0.3)
        env = min(1.0, t / attack) * math.exp(-t / decay) * min(1.0, (seconds - t) / 0.008)
        out.append(level * env * v / (1 + bright * 0.9))
    return out


def noise(seconds, level=0.4, decay=0.05, color=0.0):
    """Noise that hits and dies; color > 0 smooths it (darker)."""
    out, last = [], 0.0
    for i in range(int(seconds * RATE)):
        t = i / RATE
        last = color * last + (1 - color) * rng.uniform(-1, 1)
        out.append(level * math.exp(-t / decay) * last * min(1.0, t / 0.0005, (seconds - t) / 0.004))
    return out


def fall(f0, f1, seconds, level=0.5, decay=0.08):
    """A round note whose pitch sinks a little: the shrug of a miss."""
    out, phase = [], 0.0
    for i in range(int(seconds * RATE)):
        t = i / RATE
        phase += 2 * math.pi * (f0 + (f1 - f0) * t / seconds) / RATE
        env = min(1.0, t / 0.006) * math.exp(-t / decay) * min(1.0, (seconds - t) / 0.02)
        out.append(level * env * (math.sin(phase) + 0.25 * math.sin(2 * phase)) / 1.25)
    return out


def click(freq, seconds=0.04):
    """A metronome click: a woodblock's knock, two partials that are gone in 15 ms under a grain of noise."""
    knock = note(freq, seconds, 0.007, 0.6, 0.0, 0.0006)
    ring = note(freq * 2.76, seconds, 0.004, 0.22, 0.0, 0.0006)
    return mix([(0, knock), (0, ring), (0, noise(0.006, 0.25, 0.0015, 0.2))], seconds)


def mix(parts, seconds):
    buf = silence(seconds)
    for at, part in parts:
        start = int(at * RATE)
        for i, v in enumerate(part[: len(buf) - start]):
            buf[start + i] += v
    return buf


written = {}


def write(name, samples):
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    peak = max(abs(v) for v in samples)
    if peak > 0.95:  # layered sounds may add up past full scale: bring them under it instead of clipping
        samples = [v * 0.95 / peak for v in samples]
    pcm = b"".join(struct.pack("<h", max(-32767, min(32767, round(s * 32767)))) for s in samples)
    (OUT / f"{name}.snd").write_bytes(pcm)
    with wave.open(str(PREVIEW / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    written[name] = len(pcm)
    print(f"src/sounds/{name}.snd: {len(samples) / RATE * 1000:.0f} ms, {len(pcm)} bytes")


C5, E5, G5, G3, C6 = frequency(72), frequency(76), frequency(79), frequency(55), frequency(84)


def main():
    assert frequency(69) == 440.0 and abs(frequency(60) - 261.6256) < 1e-3
    assert tone_name(60) == "n_c4" and tone_name(66) == "n_fs4" and tone_name(LOW_MIDI) == "n_ds2" and tone_name(HIGH_MIDI) == "n_a5"
    wanted = [tone_name(midi) for midi in range(LOW_MIDI, HIGH_MIDI + 1)]
    if NOTES.exists():
        # make_art.py computes which keys the three clefs need: this file must make exactly those.
        tones = json.loads(NOTES.read_text())["tones"]
        assert (tones["low"], tones["high"]) == (LOW_MIDI, HIGH_MIDI), "tools/notes.json asks for other tones"
        assert sorted(tones["files"].values()) == sorted(f"sounds/{name}.snd" for name in wanted)
        ui = [sound["name"] for sound in json.loads(NOTES.read_text())["sounds"]]
        assert ui == ["go", "stop", "miss", "pace", "clef", "tick", "tock", "fine"], ui

    # The answer's tone, one per key.
    for midi in range(LOW_MIDI, HIGH_MIDI + 1):
        write(tone_name(midi), pluck(midi))
    # A run begins: two soft notes up a fifth. A run ends: the same two coming down.
    write("go", mix([(0, note(C5, 0.12, 0.07, 0.4)), (0.1, note(G5, 0.14, 0.09, 0.4))], 0.24))
    write("stop", mix([(0, note(G5, 0.12, 0.07, 0.4)), (0.1, note(C5, 0.14, 0.09, 0.4))], 0.24))
    # Marked as missed: one low round note that sinks a little. A shrug, not a buzzer.
    write("miss", fall(G3 * 1.06, G3 * 0.94, 0.18, 0.55))
    # A wheel step: a dry little click.
    write("pace", mix([(0, noise(0.012, 0.35, 0.002, 0.3)), (0, note(1800, 0.03, 0.006, 0.25, 0.0, 0.0005))], 0.03))
    # The clef has changed: three quick light notes, a turn.
    write("clef", mix([(0, note(E5, 0.07, 0.05, 0.35)), (0.065, note(G5, 0.07, 0.05, 0.35)), (0.13, note(E5, 0.09, 0.07, 0.35))], 0.22))
    # Melody mode is silent: tick, tock and fine (still listed in notes.json) are no longer made.

    total = sum(written.values())
    tones_total = sum(size for name, size in written.items() if name.startswith("n_"))
    print(f"{len(written)} sounds, {total} bytes ({total / 1e6:.2f} MB): {len(wanted)} tones {tones_total} bytes, the rest {total - tones_total} bytes")
    assert set(wanted) <= set(written) and len(written) == len(wanted) + 5
    assert total <= BUDGET_BYTES, f"the sounds take {total} bytes, over the budget of {BUDGET_BYTES}"


if __name__ == "__main__":
    main()
