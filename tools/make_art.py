#!/usr/bin/env python3
"""
Generates every animation and picture of Prima Vista (id dev.mortzart.musicalnote), a sight-reading trainer: the bar
shows one note on a staff, the player reads it and plays it, then the bar gives the answer. It also writes the
numbers the code is written from. Nothing is read from disk and nothing is random: each pixel is computed here, so
two runs give identical files.

    src/animations/treble.anim, bass.anim, alto.anim
                                   the lower layer of the front display, 72x16 at 25 fps: the staff with its clef,
                                   alone, with notes drifting by (ready), or with the countdown pips of a pace
    src/animations/notes.anim, sharps.anim, flats.anim
                                   the upper layer: a note and nothing else (the rest is transparent), arriving
                                   and being answered. One file for the plain notes, one for those with a sharp,
                                   one for those with a flat; they are the same for every clef
    src/animations/ui.anim         the wordmark at launch
    src/images/back_staff_<clef>.png
                                   the staff with a real clef for the back display, 92x80, gray + alpha
    src/images/back_note.png, back_note_ledger.png, back_sharp.png, back_flat.png
                                   the whole note (plain, and on its ledger line) and the accidentals for it
    src/images/icon_source.png     16x16 RGBA, the picture the app icons are made from
    tools/notes.json               the pitch table of every clef, the sections with their frames, the cue times,
                                   the layout numbers, the colors, the sounds and the settings: what DESIGN.md
                                   prints, for the code
    tools/sheets/*.png             every note of every clef as LEDs, neighbors side by side at 1x and 2x, the
                                   sections frame by frame and mock-ups of every screen (not committed)

Run it with the workspace's Python (3.14 + Pillow), from the app folder:

    ../../.tools/venv/bin/python tools/make_art.py            everything
    ../../.tools/venv/bin/python tools/make_art.py --spec     the same, and the tables of DESIGN.md on stdout

The .anim files are packed with the firmware's own encoder (scripts/seq2anim.py). FIRMWARE points at a copy of
busybar-firmware; without it the copy in <workspace>/.tools is used.

The staff: five lines two rows apart (rows 3, 5, 7, 9, 11), so one step of the scale is one row, and a note head is
three rows tall with its widest row on the note's own row. A note on a line is threaded on it like a bead; a note in
a space is held between two lines. One ledger line fits on each side (rows 13 and 1). The staff never moves, and a
note only ever moves along its own row: it slides in from the right, so its line or space is exact in every frame.

Two animations play at once, both the size of the display and both at 0, 0 (Coin Flip's two dice do the same): a
clef's file under, a note's file over. A section's first frame is stored whole, and a clef costs about 700 bytes
that way, so the clef is kept out of the 74 note sections: a note's first frame is next to nothing.
The sections of a clef's file (treble.anim, bass.anim, alto.anim):
  staff      one-shot  the clef and the empty staff, still
  ready      loop      the same, and three pale notes drift along it, one after the other
  p2 p3 p4 p6 p8       one-shot: the staff, and in the answer's zone a pip for every second that is left; the
                       right-most goes out each second. The last frame has every pip spent
The sections of a note's file (notes.anim, sharps.anim, flats.anim), i = 0 for the lowest note (on the ledger line
below) to 12 for the highest (on the ledger line above):
  in_<i>     one-shot  the note slides in along its row and lands with a ping. Its last frame is the note at
                       rest, in amber: the question
  rv_<i>     one-shot  the answer: the note flashes and turns sky blue, three arcs ring out of it, and for a sharp
                       or a flat the big sign appears at the right, where the code writes the name beside it.
                       Its last frame is the blue note at rest
Every in_ starts on an empty frame and ends on the frame its rv_ starts on.
The animations only use fully opaque or fully transparent pixels and a small fixed set of colors: frames are stored
as differences, and a color seen before costs one byte.
"""


import hashlib
import json
import os
import re
import struct
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
APP = HERE.parent
FIRMWARE = Path(os.environ.get("FIRMWARE", HERE.parents[2] / ".tools/busybar-firmware"))
SHEETS = HERE / "sheets"

NAME = "PRIMA VISTA"  # the wordmark of the intro; "a prima vista" is the musician's term for playing at sight
STORAGE_KEY = "primavista"

W, H = 72, 16
FPS = 25
FRAME_MS = 1000 // FPS
CLEAR = (0, 0, 0, 0)


def rgb(hex_color):
    """An opaque color from '#RRGGBB'."""
    red, green, blue = bytes.fromhex(hex_color.lstrip("#"))
    return (red, green, blue, 255)


def hex_of(color):
    return "#%02X%02X%02X" % color[:3]


class Bitmap:
    """A small picture kept as the pixels that are lit: {(x, y): color}. Everything else is transparent."""

    def __init__(self, width=W, height=H):
        self.width, self.height = width, height
        self.lit = {}

    def plot(self, x, y, color):
        """Lights one pixel; outside the picture nothing happens."""
        if 0 <= x < self.width and 0 <= y < self.height:
            self.lit[(x, y)] = color

    def box(self, x, y, width, height, color):
        for dy in range(height):
            for dx in range(width):
                self.plot(x + dx, y + dy, color)

    def stamp(self, other, dx=0, dy=0):
        for (x, y), color in other.lit.items():
            self.plot(x + dx, y + dy, color)

    def copy(self):
        out = Bitmap(self.width, self.height)
        out.lit = dict(self.lit)
        return out

    def picture(self):
        """The bitmap as an RGBA image."""
        im = Image.new("RGBA", (self.width, self.height), CLEAR)
        for at, color in self.lit.items():
            im.putpixel(at, color)
        return im

    def colors(self):
        return set(self.lit.values())

    def __eq__(self, other):
        return (self.width, self.height, self.lit) == (other.width, other.height, other.lit)


# ------------------------------------------------------------------------------------------------- the music

LETTERS = "CDEFGAB"
SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SOLFEGE = {"C": "DO", "D": "RE", "E": "MI", "F": "FA", "G": "SOL", "A": "LA", "B": "SI"}  # fixed do
ACCIDENTALS = {"n": 0, "s": 1, "f": -1}  # the key of an accidental and the semitones it adds
ACC_WORD = {"n": "natural", "s": "sharp", "f": "flat"}
ACC_ASCII = {"n": "", "s": "#", "f": "b"}
# The black keys only, each under its two names. E sharp, B sharp, C flat and F flat are white keys under another
# name: no beginner's page has them, and they are left out.
SHARP_LETTERS = "CDFGA"
FLAT_LETTERS = "DEGAB"
PITCH_CLASS = ("c", "cs", "d", "ds", "e", "f", "fs", "g", "gs", "a", "as", "b")  # how the sound files are named

# A clef is fixed by the pitch of the staff's bottom line.
CLEFS = {
    "treble": {"bottom": ("E", 4), "label": "Treble", "sign": "G"},
    "bass": {"bottom": ("G", 2), "label": "Bass", "sign": "F"},
    "alto": {"bottom": ("F", 3), "label": "Alto", "sign": "C"},
}
CLEF_ORDER = ("treble", "bass", "alto")

# A position on the staff is a step: 0 the bottom line, 1 the space above it, ... 8 the top line. -2 is the ledger
# line below the staff and 10 the one above: the 16 rows hold no more.
STEP_MIN, STEP_MAX = -2, 10
STEPS = list(range(STEP_MIN, STEP_MAX + 1))
LINE_STEPS = (0, 2, 4, 6, 8)


def diatonic(letter, octave):
    """A natural note as a count of scale steps from C0. The octave number turns at C."""
    return 7 * octave + LETTERS.index(letter)


def pitch_at(clef, step):
    """The letter and the octave of the natural note on a step of a clef's staff."""
    octave, index = divmod(diatonic(*CLEFS[clef]["bottom"]) + step, 7)
    return LETTERS[index], octave


def midi_of(letter, octave, acc="n"):
    return 12 * (octave + 1) + SEMITONES[letter] + ACCIDENTALS[acc]


def frequency(midi):
    """Equal temperament, A4 = 440 Hz."""
    return 440.0 * 2 ** ((midi - 69) / 12)


def sound_of(midi):
    """The sound file of a pitch: n_c4, n_fs4 (F sharp 4, which is also G flat 4)."""
    return f"n_{PITCH_CLASS[midi % 12]}{midi // 12 - 1}"


def ledger_lines(step):
    """How many ledger lines a note on this step needs: one for every two steps beyond an outer line."""
    return (-step) // 2 if step < 0 else max(0, (step - 8) // 2)


def is_line(step):
    """True for a note on a line (a ledger line too), False for a note in a space."""
    return step % 2 == 0


# The accidental's sign is five rows tall and the display ends two rows above the top ledger line, so the highest
# note takes no accidental, and the one under it takes the short flat.
ACC_STEP_MAX = 9


def accidentals_at(clef, step):
    """The accidentals a note may be shown with."""
    letter, _ = pitch_at(clef, step)
    out = ["n"]
    if step <= ACC_STEP_MAX:
        if letter in SHARP_LETTERS:
            out.append("s")
        if letter in FLAT_LETTERS:
            out.append("f")
    return out


def spelled(letter, octave, acc):
    """A note in plain letters: C4, F#5, Bb3."""
    return f"{letter}{ACC_ASCII[acc]}{octave}"


def check_music():
    """The staff of each clef against what every method book prints."""
    # Treble: the lines are E G B D F, the spaces F A C E; middle C is on the first ledger line below.
    assert [pitch_at("treble", s)[0] for s in LINE_STEPS] == list("EGBDF") and [pitch_at("treble", s)[0] for s in (1, 3, 5, 7)] == list("FACE")
    assert pitch_at("treble", 0) == ("E", 4) and pitch_at("treble", 8) == ("F", 5) and pitch_at("treble", -2) == ("C", 4)
    assert pitch_at("treble", 2) == ("G", 4), "the G clef curls around the second line"
    assert pitch_at("treble", -1) == ("D", 4) and pitch_at("treble", 9) == ("G", 5) and pitch_at("treble", 10) == ("A", 5)
    # Bass: the lines are G B D F A, the spaces A C E G; middle C is on the first ledger line above.
    assert [pitch_at("bass", s)[0] for s in LINE_STEPS] == list("GBDFA") and [pitch_at("bass", s)[0] for s in (1, 3, 5, 7)] == list("ACEG")
    assert pitch_at("bass", 0) == ("G", 2) and pitch_at("bass", 8) == ("A", 3) and pitch_at("bass", 10) == ("C", 4)
    assert pitch_at("bass", 6) == ("F", 3), "the F clef's dots sit on either side of the fourth line"
    assert pitch_at("bass", -2) == ("E", 2)
    # Alto: the lines are F A C E G; middle C is the middle line.
    assert [pitch_at("alto", s)[0] for s in LINE_STEPS] == list("FACEG") and pitch_at("alto", 4) == ("C", 4)
    assert pitch_at("alto", -2) == ("D", 3) and pitch_at("alto", 10) == ("B", 4)
    # Middle C is one and the same pitch in all three.
    assert midi_of(*pitch_at("treble", -2)) == midi_of(*pitch_at("bass", 10)) == midi_of(*pitch_at("alto", 4)) == 60
    # Pitches: C4 is MIDI 60 at 261.63 Hz, A4 is 69 at 440 Hz; the octave number turns at C, not at A.
    assert midi_of("C", 4) == 60 and midi_of("A", 4) == 69 and midi_of("B", 3) == 59 and midi_of("C", 5) == 72
    assert frequency(69) == 440.0 and abs(frequency(60) - 261.6256) < 1e-3 and abs(frequency(57) - 220.0) < 1e-9
    assert diatonic("B", 3) + 1 == diatonic("C", 4)
    # A flat and the sharp of the letter below are one key and one sound file.
    for flat, sharp in zip(FLAT_LETTERS, SHARP_LETTERS):
        assert midi_of(flat, 4, "f") == midi_of(sharp, 4, "s") and sound_of(midi_of(flat, 4, "f")) == sound_of(midi_of(sharp, 4, "s"))
    assert sound_of(60) == "n_c4" and sound_of(66) == "n_fs4" and sound_of(midi_of("B", 3, "f")) == "n_as3" and sound_of(midi_of("E", 2, "f")) == "n_ds2"
    # No white key under a second name.
    for letter in LETTERS:
        for acc, allowed in (("s", SHARP_LETTERS), ("f", FLAT_LETTERS)):
            black = (SEMITONES[letter] + ACCIDENTALS[acc]) % 12 in (1, 3, 6, 8, 10)
            assert black == (letter in allowed), (letter, acc)
    # Fixed do: Do Re Mi Fa Sol La Si for C D E F G A B.
    assert [SOLFEGE[letter] for letter in LETTERS] == ["DO", "RE", "MI", "FA", "SOL", "LA", "SI"]
    # Ledger lines: none on the staff or just outside it (D4 and G5 in the treble clef), one for the outer notes.
    assert [ledger_lines(s) for s in STEPS] == [1] + [0] * 11 + [1]
    assert ledger_lines(-3) == 1 and ledger_lines(-4) == 2 and ledger_lines(11) == 1 and ledger_lines(12) == 2
    assert all(is_line(s) for s in LINE_STEPS + (-2, 10)) and not any(is_line(s) for s in (-1, 1, 3, 5, 7, 9))


# ------------------------------------------------------------------------------------------------ the colors

STAFF = rgb("#80745C")  # the five lines, and a pip that is spent: there, but quiet
IVORY = rgb("#F2E6C8")  # the clef, a ledger line, a pip that is left, the wordmark, the notes that drift by
AMBER = rgb("#FFB81A")  # the note you are asked: the brightest warm thing on the display
PING = rgb("#FFF1B8")  # two frames as the note lands
WHITE = rgb("#FFFFFF")  # two frames as the answer comes, and a pip in its last frames
SKY = rgb("#3FD0FF")  # the answer: the note once revealed, the arcs that ring out of it, its sharp or flat sign
PALETTE = {STAFF, IVORY, AMBER, PING, WHITE, SKY}

# What the code draws on the front display (DESIGN.md lists them); the mock-ups use the same.
UI = {
    "name": SKY,  # the name of the note, beside the sky-blue sign
    "again": rgb("#FF4D6D"),  # AGAIN: you marked the note as missed, it will come back
    "pace": IVORY,  # the pace on the ready screen
    "label": STAFF,  # the word under it
}
LED = {"answer": "#3FD0FFFF", "missed": "#FF4D6DFF", "off": "#00000000"}

# ------------------------------------------------------------------------------------------------- the front

LINE_ROWS = (11, 9, 7, 5, 3)  # the staff's lines from the bottom one up
STAFF_X = (0, 42)  # the staff has x 0..41
ZONE_X = (44, 72)  # x 44..71 is the answer's: the pips, the name, the pace
HEAD_X = 24  # the note at rest has x 24..28
HEAD = (".###.", "#####", ".###.")  # its widest row is the note's own row
HEAD_W = 5
LEDGER_REACH = 2  # a ledger line shows two px on each side of the note
ACC_X = 17  # an accidental has x 17..19
SHARP = ("#.#", "###", "#.#", "###", "#.#")  # rows -2..+2 around the note's row
FLAT = ("#..", "#..", "##.", "#.#", "##.")  # rows -3..+1: its bowl is on the note's row
FLAT_SHORT = ("#..", "##.", "#.#", "##.")  # rows -2..+1, for the step under the top ledger line


def row_of(step):
    """The row of a step: its line, or the row between two lines."""
    return LINE_ROWS[0] - step


def ledger_row(step):
    """The row of the ledger line a note has, or None."""
    if ledger_lines(step) == 0:
        return None
    return row_of(STEP_MIN) if step < 0 else row_of(STEP_MAX)


# The clefs, nine columns from x 1. Each marks its line: the G clef's curl is around G (the second line, row 9),
# the F clef's two dots sit above and below F (the fourth line, row 5), the C clef's middle is C (row 7).
CLEF_X = 1
CLEF_ART = {
    "treble": """
....#....
...#.#...
...#.#...
...##....
...#.....
..##.....
.#.#.....
#..###...
#.#.#.#..
#.#.#.#..
#...#.#..
.#####...
....#....
....#....
..#.#....
...#.....
""",
    "bass": """
.........
.........
.........
..###....
.#...#.#.
##...#...
##...#.#.
.....#...
....#....
...#.....
..#......
##.......
.........
.........
.........
.........
""",
    "alto": """
.........
.........
.........
##.#.##..
##.#...#.
##.#...#.
##.#.##..
##.##....
##.#.##..
##.#...#.
##.#...#.
##.#.##..
.........
.........
.........
.........
""",
}
CLEF_ART = {name: text.strip("\n").split("\n") for name, text in CLEF_ART.items()}
CLEF_W = 9
TREBLE_CURL_ROWS = (7, 11)  # the rows of the G clef's curl
BASS_DOTS = ((7, 4), (7, 6))  # the F clef's dots, as (column, row) of the art


def clef_cells(clef):
    rows = CLEF_ART[clef]
    assert len(rows) == H and all(len(row) == CLEF_W for row in rows), clef
    return [(x, y) for y, row in enumerate(rows) for x, mark in enumerate(row) if mark == "#"]


def staff(clef=None):
    """The empty staff, with a clef in front of it."""
    canvas = Bitmap()
    for y in LINE_ROWS:
        canvas.box(STAFF_X[0], y, STAFF_X[1] - STAFF_X[0], 1, STAFF)
    if clef:
        for x, y in clef_cells(clef):
            canvas.plot(CLEF_X + x, y, IVORY)
    return canvas


def acc_shape(step, acc):
    """The sign of an accidental on the staff: its rows and the row offset of its first one."""
    if acc == "s":
        return SHARP, -2
    if acc == "f":
        return (FLAT_SHORT, -2) if step == ACC_STEP_MAX else (FLAT, -3)
    return (), 0


def note_cells(step, acc="n", dx=0):
    """A note `dx` px right of its place: {(x, y): part}, part h the head, a the accidental, l the ledger line.
    Nothing of it is drawn past the staff's right end."""
    out = {}
    row = row_of(step)
    line = ledger_row(step)
    if line is not None:
        for x in range(HEAD_X - LEDGER_REACH, HEAD_X + HEAD_W + LEDGER_REACH):
            out[(x + dx, line)] = "l"
    shape, top = acc_shape(step, acc)
    for dy, marks in enumerate(shape):
        for i, mark in enumerate(marks):
            if mark == "#":
                out[(ACC_X + i + dx, row + top + dy)] = "a"
    for dy, marks in enumerate(HEAD):
        for i, mark in enumerate(marks):
            if mark == "#":
                out[(HEAD_X + i + dx, row - 1 + dy)] = "h"
    return {at: part for at, part in out.items() if at[0] < STAFF_X[1]}


def put_note(canvas, step, acc="n", color=AMBER, dx=0):
    for (x, y), part in note_cells(step, acc, dx).items():
        assert 0 <= y < H, f"step {step} {acc}: a px off the display"
        canvas.plot(x, y, IVORY if part == "l" else color)


def still(step, acc, color=AMBER):
    """A note at rest, without its staff: the upper layer."""
    canvas = Bitmap()
    put_note(canvas, step, acc, color)
    return canvas


def on_staff(clef, *layers):
    """The display as it is seen: a clef's staff with the layers over it, the last one on top."""
    canvas = staff(clef) if isinstance(clef, str) else clef.copy()
    for layer in layers:
        canvas.stamp(layer)
    return canvas


# The sign beside the name of a revealed note, as tall as the firmware's bold letters: x 67..71, rows 3..9.
NAME_Y = 1  # the y of the name's text element: bold glyphs are on rows y + 2 .. y + 8
NAME_RIGHT = 65  # the name is right-aligned: its last column
SIGN_X, SIGN_Y = 67, NAME_Y + 2
BIG_SHARP = (".#.#.", ".#.#.", "#####", ".#.#.", "#####", ".#.#.", ".#.#.")
BIG_FLAT = ("#....", "#....", "#....", "###..", "#..#.", "#.#..", "##...")
BIG_SIGN = {"s": BIG_SHARP, "f": BIG_FLAT}


def put_sign(canvas, acc, color=SKY):
    for dy, marks in enumerate(BIG_SIGN.get(acc, ())):
        for i, mark in enumerate(marks):
            if mark == "#":
                canvas.plot(SIGN_X + i, SIGN_Y + dy, color)


# The arcs that ring out of a revealed note, right of it: (column, half height, the column its tips are in).
ARCS = ((32, 1, None), (35, 1, 34), (38, 2, 37))


def put_arc(canvas, step, k, color=SKY):
    x, half, tip_x = ARCS[k]
    row = row_of(step)
    for dy in range(-half, half + 1):
        canvas.plot(x, row + dy, color)
    if tip_x is not None:
        canvas.plot(tip_x, row - half - 1, color)
        canvas.plot(tip_x, row + half + 1, color)


IN_SLIDE = (13, 8, 4, 2, 1)  # px right of its place, a frame each: it comes in fast and settles
IN_PING = 2  # frames it is pale as it lands
IN_FRAMES = 1 + len(IN_SLIDE) + IN_PING + 1


def in_frame(step, acc, k):
    """The question arrives: nothing, the note sliding in along its row, a ping, the note at rest."""
    if k == 0:
        return Bitmap()
    if k <= len(IN_SLIDE):
        return still_at(step, acc, IN_SLIDE[k - 1])
    return still(step, acc, PING if k < IN_FRAMES - 1 else AMBER)


def still_at(step, acc, dx):
    canvas = Bitmap()
    put_note(canvas, step, acc, AMBER, dx)
    return canvas


RV_FLASH = (1, 3)  # the frames the note is white
RV_ARCS = ((3, 15), (6, 17), (9, 19))  # each arc's first frame and the frame it is gone
RV_SIGN = 3  # the frame the big sign comes on, and the one the code's name should be up by
RV_FRAMES = 22


def rv_frame(step, acc, k):
    """The answer: a flash, the note turns sky blue, three arcs ring out, the big sign of its accidental."""
    if k == 0:
        return still(step, acc)
    canvas = still(step, acc, WHITE if RV_FLASH[0] <= k < RV_FLASH[1] else SKY)
    for i, (first, gone) in enumerate(RV_ARCS):
        if first <= k < gone:
            put_arc(canvas, step, i)
    if k >= RV_SIGN:
        put_sign(canvas, acc)
    return canvas


def shown(step, acc):
    """The answer at rest: what an rv_ section ends on."""
    canvas = still(step, acc, SKY)
    put_sign(canvas, acc)
    return canvas


READY_PASS = 60  # frames for one note to drift by
READY_STEPS = (1, 6, 3)  # the steps the three notes drift along: a space, a line, a space
READY_FRAMES = READY_PASS * len(READY_STEPS)
READY_FROM, READY_TO = 13, -13  # px from the note's place: it comes on at x 37 and goes at x 11, clear of the clef


def ready_frame(clef, k):
    """Between runs: the clef, the staff, and a pale note drifting along it every 2.4 s."""
    k %= READY_FRAMES
    step, j = READY_STEPS[k // READY_PASS], k % READY_PASS
    canvas = staff(clef)
    travel = READY_FROM - READY_TO
    if 2 <= j < 2 + 2 * travel + 2:  # a px every second frame
        dx = READY_FROM - min((j - 2) // 2, travel)
        put_note(canvas, step, "n", IVORY, dx)
    return canvas


# The paced mode: a pip for every second that is left before the answer, in the answer's own zone.
PACES = (2, 3, 4, 6, 8)  # seconds from the note to its answer
PIP_ROWS = (7, 8)
PIP_W, PIP_STEP = 2, 3
PIP_LAST = 3  # a pip is white for its last three frames


def pip_left(pace):
    """The first column of a pace's row of pips, centered in the zone."""
    return ZONE_X[0] + (ZONE_X[1] - ZONE_X[0] - (PIP_STEP * pace - 1)) // 2


def pace_frame(clef, pace, k):
    """The countdown: the staff, and `pace` pips; the right-most goes out each second. The last frame has none
    left."""
    canvas = staff(clef)
    left = pip_left(pace)
    for i in range(pace):
        ends = FPS * (i + 1)  # the frame pip i from the right is spent
        color = STAFF if k >= ends else WHITE if k >= ends - PIP_LAST else IVORY
        canvas.box(left + PIP_STEP * (pace - 1 - i), PIP_ROWS[0], PIP_W, len(PIP_ROWS), color)
    return canvas


def clef_sections(clef):
    """Every section of a clef's file, the lower layer: (name, frames, loop)."""
    out = [("staff", [staff(clef)] * 2, False), ("ready", [ready_frame(clef, k) for k in range(READY_FRAMES)], True)]
    for pace in PACES:
        # One frame more than the seconds: the last one shows every pip spent, and stays until the answer is drawn.
        out.append((f"p{pace}", [pace_frame(clef, pace, k) for k in range(FPS * pace + 1)], False))
    return out


NOTE_FILES = {"n": "notes", "s": "sharps", "f": "flats"}  # the file of the notes with each accidental


def steps_with(acc):
    """The steps that have this accidental in at least one clef."""
    return [step for step in STEPS if any(acc in accidentals_at(clef, step) for clef in CLEF_ORDER)]


def note_sections(acc):
    """Every section of a note file, the upper layer."""
    out = []
    for step in steps_with(acc):
        index = step - STEP_MIN
        out.append((f"in_{index}", [in_frame(step, acc, k) for k in range(IN_FRAMES)], False))
        out.append((f"rv_{index}", [rv_frame(step, acc, k) for k in range(RV_FRAMES)], False))
    return out


# ------------------------------------------------------------------------------------------------ the letters

# The animation's own capitals, seven rows tall.
FONT = {
    "A": (".##.", "#..#", "#..#", "####", "#..#", "#..#", "#..#"),
    "I": ("###", ".#.", ".#.", ".#.", ".#.", ".#.", "###"),
    "M": ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    "P": ("###.", "#..#", "#..#", "###.", "#...", "#...", "#..."),
    "R": ("###.", "#..#", "#..#", "###.", "#.#.", "#..#", "#..#"),
    "S": (".###", "#...", "#...", ".##.", "...#", "...#", "###."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "V": ("#...#", "#...#", "#...#", "#...#", ".#.#.", ".#.#.", "..#.."),
    " ": ("...",) * 7,
}


def word_cells(text):
    """The lit cells of a word, from x 0, and its width."""
    out, x = [], 0
    for i, letter in enumerate(text):
        glyph = FONT[letter]
        out += [(x + dx, dy) for dy, row in enumerate(glyph) for dx, mark in enumerate(row) if mark == "#"]
        x += len(glyph[0]) + (1 if i < len(text) - 1 else 0)
    return out, x


INTRO_FRAMES = 44
INTRO_WORD_Y = 1  # the wordmark has rows 1..7
INTRO_LINE_Y = 12  # one staff line under it, with a note riding along
INTRO_NOTE = (6, 34)  # the frames the note is on its way
INTRO_FADE = 3  # frames the word is dim as it comes and as it goes


def intro_frame(k):
    """At launch: the wordmark over one staff line, and an amber note that rides the line from right to left."""
    canvas = Bitmap()
    if k >= INTRO_FRAMES - 2:
        return canvas
    dim = k < INTRO_FADE or k >= INTRO_FRAMES - 2 - INTRO_FADE
    lit, width = word_cells(NAME)
    left = (W - width) // 2
    canvas.box(left, INTRO_LINE_Y, width, 1, STAFF)
    for x, y in lit:
        canvas.plot(left + x, INTRO_WORD_Y + y, STAFF if dim else IVORY)
    first, last = INTRO_NOTE
    if first <= k < last:
        reach = width - HEAD_W
        x = left + reach - round(reach * (k - first) / (last - first - 1))
        for dy, marks in enumerate(HEAD):
            for i, mark in enumerate(marks):
                if mark == "#":
                    canvas.plot(x + i, INTRO_LINE_Y - 1 + dy, AMBER)
    return canvas


def ui_sections():
    return [("intro", [intro_frame(k) for k in range(INTRO_FRAMES)], False)]


# ------------------------------------------------------------------------------------------------- the checks


def in_zone(x):
    return ZONE_X[0] <= x < ZONE_X[1]


def changed(frame, under):
    """The px of a frame that are not the picture under it."""
    return {at: color for at, color in frame.lit.items() if under.lit.get(at) != color}


def check_front(files):
    """What the code and DESIGN.md rely on. `files` is {file: sections}."""
    lines = {(x, y) for y in LINE_ROWS for x in range(*STAFF_X)}
    assert [a - b for a, b in zip(LINE_ROWS, LINE_ROWS[1:])] == [2] * 4, "the lines are two rows apart"
    for stem, named in files.items():
        for name, frames, loop in named:
            for i, frame in enumerate(frames):
                assert frame.colors() <= PALETTE, f"{stem} {name} frame {i}: a color outside the palette"
            if loop:
                steps = [len(set(a.lit.items()) ^ set(b.lit.items())) for a, b in zip(frames, frames[1:] + frames[:1])]
                assert steps[-1] <= max(steps[:-1]), f"{stem} {name} does not close"

    # The lower layer: the staff and the clef are the same px in every frame of every section of a clef's file.
    for clef in CLEF_ORDER:
        part = {name: frames for name, frames, _ in files[clef]}
        empty = staff(clef)
        clef_px = {(CLEF_X + x, y) for x, y in clef_cells(clef)}
        assert set(empty.lit) == lines | clef_px and all(x < HEAD_X - 12 for x, _ in clef_px)
        assert part["staff"] == [empty, empty] and part["ready"][0] == empty
        for name, frames in part.items():
            for i, frame in enumerate(frames):
                # A drifting note of the ready loop may cover a piece of a line; nothing else ever does.
                assert all(frame.lit.get(at) == color or (name == "ready" and at not in clef_px and frame.lit.get(at) == IVORY) for at, color in empty.lit.items()), f"{clef} {name} frame {i}: the staff or the clef changed"
        # The ready loop keeps out of the answer's zone (the code writes the pace there) and off the clef.
        for i, frame in enumerate(part["ready"]):
            extra = changed(frame, empty)
            assert all(CLEF_X + CLEF_W < x < STAFF_X[1] for x, _ in extra) and set(extra.values()) <= {IVORY}, f"{clef} ready frame {i}"
        # The pips: in the answer's zone only, one fewer each second, none left on the last frame.
        for pace in PACES:
            frames = part[f"p{pace}"]
            assert len(frames) == FPS * pace + 1
            for i, frame in enumerate(frames):
                pips = changed(frame, empty)
                assert all(in_zone(x) and y in PIP_ROWS for x, y in pips), f"{clef} p{pace} frame {i}"
                left = sum(1 for (x, y), color in pips.items() if color != STAFF and y == PIP_ROWS[0]) // PIP_W
                assert left == pace - i // FPS and len(pips) == pace * PIP_W * len(PIP_ROWS), f"{clef} p{pace} frame {i}: {left} pips"
                # They go out from the right: the ones left are the left-most.
                alive = sorted(x for (x, y), color in pips.items() if color != STAFF and y == PIP_ROWS[0])
                assert alive == [pip_left(pace) + PIP_STEP * j + d for j in range(left) for d in range(PIP_W)]
            assert pip_left(pace) >= ZONE_X[0] + 1 and pip_left(pace) + PIP_STEP * pace - 1 <= ZONE_X[1] - 1

    # The upper layer: a note, and nothing of the staff.
    stills = {}
    for acc, stem in NOTE_FILES.items():
        part = {name: frames for name, frames, _ in files[stem]}
        assert len(part) == 2 * len(steps_with(acc))
        for step in STEPS:
            index, row = step - STEP_MIN, row_of(step)
            if step not in steps_with(acc):
                assert f"in_{index}" not in part and not any(acc in accidentals_at(clef, step) for clef in CLEF_ORDER)
                continue
            coming, answer = part[f"in_{index}"], part[f"rv_{index}"]
            rest = still(step, acc)
            stills[(step, acc)] = rest
            assert len(coming) == IN_FRAMES and len(answer) == RV_FRAMES
            assert not coming[0].lit and coming[-1] == rest == answer[0] and answer[-1] == shown(step, acc), (step, acc)
            # The note at rest: its head is three rows with the widest on the note's own row, and that row is a
            # line for a line note and the row between two lines for a space note.
            head = {at for at, color in rest.lit.items() if color == AMBER and at[0] >= HEAD_X}
            wide = [sum(1 for x, y in head if y == r) for r in (row - 1, row, row + 1)]
            assert wide == [3, 5, 3] and {y for _, y in head} == {row - 1, row, row + 1}, (step, acc)
            assert all(HEAD_X <= x < HEAD_X + HEAD_W for x, _ in head) and all(0 <= y < H for _, y in head)
            if step in LINE_STEPS:
                assert row in LINE_ROWS and is_line(step)
            elif ledger_lines(step):
                assert row == ledger_row(step) and row not in LINE_ROWS and abs(row - LINE_ROWS[0 if step < 0 else -1]) == 2 and is_line(step)
            else:
                assert row not in LINE_ROWS and not is_line(step)
                assert all(r in LINE_ROWS or r in (row_of(STEP_MIN), row_of(STEP_MAX)) for r in (row - 1, row + 1)), "a space note lies between two lines"
            # Its ledger line: one short line through the head of the two outer notes, and nowhere else.
            short = {at for at, color in rest.lit.items() if color == IVORY}
            wanted = set()
            if ledger_lines(step):
                wanted = {(x, row) for x in range(HEAD_X - LEDGER_REACH, HEAD_X + HEAD_W + LEDGER_REACH)} - head
            assert short == wanted, (step, acc)
            # Its accidental is whole (no row cut off by the display's edge), left of the head and of the ledger line.
            sign = {at for at, color in rest.lit.items() if color == AMBER and at[0] < HEAD_X}
            shape, top = acc_shape(step, acc)
            assert len(sign) == sum(marks.count("#") for marks in shape) and all(ACC_X <= x < ACC_X + 3 for x, _ in sign), (step, acc)
            assert all(0 <= y < H for _, y in sign) and (not sign or min(y for _, y in sign) == row + top), (step, acc)
            assert ACC_X + 3 < HEAD_X - LEDGER_REACH
            # On the way in, the note is its resting self moved along its row: never up or down.
            for i, frame in enumerate(coming):
                assert all(x < STAFF_X[1] for x, _ in frame.lit), f"{stem} in_{index} frame {i} leaves the staff"
                if 1 <= i <= len(IN_SLIDE):
                    dx = IN_SLIDE[i - 1]
                    assert set(frame.lit) == {(x + dx, y) for x, y in rest.lit if x + dx < STAFF_X[1]}, f"{stem} in_{index} frame {i}"
                elif i > len(IN_SLIDE):
                    assert set(frame.lit) == set(rest.lit), f"{stem} in_{index} frame {i}"
                assert {y for _, y in frame.lit} <= {y for _, y in rest.lit}
            # The answer never moves the note: every frame has the note's px, and adds only the arcs right of it
            # and the big sign in its box.
            for i, frame in enumerate(answer):
                assert set(rest.lit) <= set(frame.lit), f"{stem} rv_{index} frame {i}"
                extra = set(frame.lit) - set(rest.lit)
                assert all(HEAD_X + HEAD_W + LEDGER_REACH <= x < STAFF_X[1] or (SIGN_X <= x < SIGN_X + 5 and SIGN_Y <= y < SIGN_Y + 7) for x, y in extra), f"{stem} rv_{index} frame {i}"
                assert any(in_zone(x) for x, _ in extra) == (acc != "n" and i >= RV_SIGN), f"{stem} rv_{index} frame {i}"
    # Every note a clef can ask has its sections, no two notes look alike, and neighbors differ by exactly one row.
    for clef in CLEF_ORDER:
        asked = [(step, acc) for step in STEPS for acc in accidentals_at(clef, step)]
        assert all(key in stills for key in asked)
        assert len({frozenset(on_staff(clef, stills[key]).lit.items()) for key in asked}) == len(asked)
    for step in STEPS[:-1]:
        low = {at for at, color in stills[(step, "n")].lit.items() if color == AMBER}
        high = {at for at, color in stills[(step + 1, "n")].lit.items() if color == AMBER}
        assert {(x, y - 1) for x, y in low} == high
    # The clefs mark their lines.
    curl = [y for x, y in clef_cells("treble") if TREBLE_CURL_ROWS[0] <= y <= TREBLE_CURL_ROWS[1]]
    assert sum(TREBLE_CURL_ROWS) / 2 == row_of(2) and pitch_at("treble", 2)[0] == "G" and min(curl) == TREBLE_CURL_ROWS[0]
    f_row = row_of(6)
    assert pitch_at("bass", 6)[0] == "F" and [y for _, y in BASS_DOTS] == [f_row - 1, f_row + 1]
    assert all(at in clef_cells("bass") for at in BASS_DOTS) and (BASS_DOTS[0][0], f_row) not in clef_cells("bass")
    c_row = row_of(4)
    assert pitch_at("alto", 4) == ("C", 4) and {(x, 2 * c_row - y) for x, y in clef_cells("alto")} == set(clef_cells("alto"))
    # ui.anim: the intro ends on nothing, and the wordmark fits.
    intro = files["ui"][0][1]
    assert not intro[-1].lit and word_cells(NAME)[1] <= W - 4
    # The name of every note fits left of the sign, clear of the staff.
    for word in SOLFEGE.values():
        assert NAME_RIGHT - (bold_width(word) - 1) >= ZONE_X[0], word
    assert NAME_RIGHT + 1 < SIGN_X


# ------------------------------------------------------------------------------------------- the back display

GRAY_STEPS = 15  # the back display shows 16 grays
BACK_STAFF = (92, 80)  # the staff picture, at x 0, y 0
BACK_LINE_GAP = 8
BACK_BOTTOM_Y = 56  # the bottom line; the lines are at y 56, 48, 40, 32, 24
BACK_LINE_GRAY = 136
BACK_CLEF_X = 16  # the x of a clef's own axis
BACK_NOTE_X = 62  # the center of the note
BACK_NOTE = (13, 9)
BACK_LEDGER = (23, 9)
BACK_ACC_X = 38  # the left edge of an accidental
BACK_SHARP = (9, 23)
BACK_FLAT = (8, 21)
BACK_FLAT_BOWL = 15  # the row of the flat's picture that sits on the note's row
OVER = 8  # the back pictures are drawn eight times larger and averaged down


def back_y(step):
    """The y of a step on the back display."""
    return BACK_BOTTOM_Y - step * BACK_LINE_GAP // 2


def to_gray(big, size):
    """An oversized black-and-white drawing as a gray + alpha picture of the 16 grays."""
    small = big.resize(size, Image.BOX)
    out = Image.new("LA", size, (0, 0))
    for y in range(size[1]):
        for x in range(size[0]):
            level = round(small.getpixel((x, y)) / 255 * GRAY_STEPS)
            if level >= 3:
                out.putpixel((x, y), (level * 17, 255))
    return out


class Pen:
    """Draws in staff units on an oversized canvas: x in spaces from an axis, y in spaces above the bottom line."""

    def __init__(self, size, axis_x, bottom_y, gap=BACK_LINE_GAP):
        self.size = size
        self.im = Image.new("L", (size[0] * OVER, size[1] * OVER), 0)
        self.draw = ImageDraw.Draw(self.im)
        self.axis_x, self.bottom_y, self.gap = axis_x, bottom_y, gap

    def at(self, u, v):
        return ((self.axis_x + 0.5 + u * self.gap) * OVER, (self.bottom_y + 0.5 - v * self.gap) * OVER)

    def dot(self, u, v, radius):
        x, y = self.at(u, v)
        r = radius * self.gap * OVER
        self.draw.ellipse((x - r, y - r, x + r, y + r), fill=255)

    def stroke(self, points, widths, steps=24):
        """A smooth line through the points (Catmull-Rom), its half width going from point to point."""
        pts = [points[0]] + list(points) + [points[-1]]
        for i in range(1, len(pts) - 2):
            p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
            for j in range(steps + 1):
                t = j / steps
                u, v = (
                    0.5 * (2 * p1[c] + (p2[c] - p0[c]) * t + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t * t + (3 * p1[c] - p0[c] - 3 * p2[c] + p3[c]) * t**3)
                    for c in (0, 1)
                )
                self.dot(u, v, widths[i - 1] + (widths[i] - widths[i - 1]) * t)

    def bar(self, u0, u1, v0, v1):
        (x0, y0), (x1, y1) = self.at(u0, v1), self.at(u1, v0)
        self.draw.rectangle((x0, y0, x1, y1), fill=255)

    def gray(self):
        return to_gray(self.im, self.size)


def back_clef(clef):
    """A clef as a gray picture the size of the staff picture, drawn with a pen in staff units."""
    pen = Pen(BACK_STAFF, BACK_CLEF_X, BACK_BOTTOM_Y)
    if clef == "treble":
        # From the tail's ball up the stem, over the top loop, down across the stem, around the belly and into
        # the curl around the G line (v = 1).
        pen.dot(-0.62, -1.02, 0.24)
        pen.stroke(
            [(-0.62, -1.02), (-0.42, -1.5), (0.1, -1.45), (0.3, -0.9), (0.2, 0.6), (0.02, 2.4), (-0.12, 3.9), (0.02, 4.75), (0.42, 5.3), (0.74, 4.85), (0.66, 4.1),
             (0.1, 3.2), (-0.62, 2.35), (-0.98, 1.4), (-0.72, 0.42), (0.0, 0.02), (0.72, 0.38), (0.98, 1.05), (0.66, 1.72), (0.08, 1.88), (-0.36, 1.5), (-0.4, 1.02), (-0.1, 0.72)],
            [0.1, 0.08, 0.07, 0.07, 0.07, 0.07, 0.07, 0.08, 0.1, 0.16, 0.2, 0.2, 0.17, 0.12, 0.1, 0.11, 0.17, 0.2, 0.16, 0.1, 0.08, 0.08, 0.07],
        )  # fmt: skip
    elif clef == "bass":
        # The ball on the F line (v = 3), over the top line, down the right and away to the lower left; two dots.
        pen.dot(-0.68, 2.98, 0.3)
        pen.stroke(
            [(-0.9, 2.9), (-0.82, 3.55), (-0.3, 3.95), (0.35, 3.9), (0.82, 3.4), (0.9, 2.6), (0.55, 1.6), (-0.1, 0.8), (-0.95, 0.15)],
            [0.07, 0.08, 0.1, 0.15, 0.22, 0.24, 0.18, 0.1, 0.05],
        )
        pen.dot(1.55, 3.5, 0.2)
        pen.dot(1.55, 2.5, 0.2)
    else:
        # Two bars, and two bows that meet on the middle line (v = 2): that line is middle C.
        pen.bar(-1.0, -0.5, 0, 4)
        pen.bar(-0.22, -0.08, 0, 4)
        for sign in (1, -1):
            pen.stroke(
                [(-0.08, 2.0), (0.3, 2 + sign * 0.35), (0.5, 2 + sign * 0.9), (0.42, 2 + sign * 0.45), (0.72, 2 + sign * 0.22), (1.2, 2 + sign * 0.55), (1.38, 2 + sign * 1.15),
                 (1.15, 2 + sign * 1.75), (0.7, 2 + sign * 1.95), (0.32, 2 + sign * 1.7)],
                [0.05, 0.05, 0.05, 0.05, 0.07, 0.16, 0.22, 0.16, 0.09, 0.12],
            )  # fmt: skip
    return pen.gray()


def back_staff(clef):
    """The staff of the back display with its clef: 92x80."""
    im = Image.new("LA", BACK_STAFF, (0, 0))
    for i in range(5):
        for x in range(BACK_STAFF[0]):
            im.putpixel((x, BACK_BOTTOM_Y - BACK_LINE_GAP * i), (BACK_LINE_GRAY, 255))
    sign = back_clef(clef)
    im.paste(sign, (0, 0), sign.getchannel("A"))
    return im


def back_note(ledger=False):
    """A whole note: an open oval, nine rows tall. With `ledger`, on its ledger line."""
    width, height = BACK_LEDGER if ledger else BACK_NOTE
    big = Image.new("L", (width * OVER, height * OVER), 0)
    draw = ImageDraw.Draw(big)
    left = (width - BACK_NOTE[0]) // 2 * OVER
    if ledger:
        draw.rectangle((0, (height // 2) * OVER, width * OVER, (height // 2 + 1) * OVER - 1), fill=BACK_LINE_GRAY + 60)
    draw.ellipse((left, 0, left + BACK_NOTE[0] * OVER - 1, height * OVER - 1), fill=255)
    hole = Image.new("L", (BACK_NOTE[0] * OVER, height * OVER), 0)
    ImageDraw.Draw(hole).ellipse((3.1 * OVER, 1.3 * OVER, 9.9 * OVER, 7.7 * OVER), fill=255)
    hole = hole.rotate(-28, resample=Image.BICUBIC)
    big.paste(0, (left, 0), hole)
    return to_gray(big, (width, height))


def back_sharp():
    """A sharp for the back display: two upright strokes and two thick slanted bars."""
    width, height = BACK_SHARP
    big = Image.new("L", (width * OVER, height * OVER), 0)
    draw = ImageDraw.Draw(big)
    for x, top in ((2.2, 1.6), (5.6, 0)):
        draw.rectangle((x * OVER, top * OVER, (x + 1.2) * OVER, (top + height - 1.6) * OVER), fill=255)
    for y in (6.2, 13.2):
        draw.polygon([(0, (y + 2.4) * OVER), (width * OVER, (y - 0.4) * OVER), (width * OVER, (y + 2.6) * OVER), (0, (y + 5.4) * OVER)], fill=255)
    return to_gray(big, (width, height))


def back_flat():
    """A flat for the back display: a stem and a bowl that comes to a point."""
    pen = Pen(BACK_FLAT, 1, BACK_FLAT_BOWL + 4, gap=8)
    pen.bar(-0.06, 0.1, 0.02, 2.5)
    pen.stroke([(0.05, 0.95), (0.4, 1.15), (0.72, 0.98), (0.7, 0.6), (0.38, 0.22), (0.05, 0.05)], [0.05, 0.08, 0.12, 0.12, 0.07, 0.04])
    return pen.gray()


ICON = (
    ".....A..",
    "LLLLLALL",
    ".....A..",
    "...AAA..",
    "LLAAAALL",
    "..AAA...",
    "........",
    "LLLLLLLL",
)


def icon():
    """A note with its stem on three staff lines: 16x16, drawn in 2x2 blocks so the 8x8 icon made from it is exact."""
    canvas = Bitmap(16, 16)
    for y, marks in enumerate(ICON):
        for x, mark in enumerate(marks):
            if mark != ".":
                canvas.box(2 * x, 2 * y, 2, 2, AMBER if mark == "A" else STAFF)
    return canvas


# ----------------------------------------------------------------------------------------------------- output


def firmware_encoder():
    """The firmware's .anim encoder, imported from its scripts folder."""
    scripts = FIRMWARE / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    try:
        from seq2anim import BSBAnimConverter
    except ImportError as problem:
        raise SystemExit(f"Cannot import seq2anim from {scripts}: {problem}. Point FIRMWARE at a busybar-firmware checkout.")
    return BSBAnimConverter()


def encode_anim(frames, named, target):
    """Writes bitmaps and their (name, first, last) sections as one .anim file; returns its size in bytes."""
    encoder = firmware_encoder()
    meta = {"fps": FPS, "color_mode": "argb8888", "sections": [{"name": n, "start": a, "end": b} for n, a, b in named]}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="primavista-frames-") as scratch:
        folder = Path(scratch)
        (folder / "meta.json").write_text(json.dumps(meta))
        for index, frame in enumerate(frames):
            frame.picture().save(folder / f"frame_{index}.png")
        encoder.convert_dir(folder, target)
    return target.stat().st_size


def write_anim(named, stem):
    """Packs the sections into src/animations/<stem>.anim and reads the file back: its header, its sections and
    how many bytes each takes."""
    frames, index = [], []
    for name, part, _ in named:
        index.append((name, len(frames), len(frames) + len(part) - 1))
        frames += part
    anim = APP / f"src/animations/{stem}.anim"
    size = encode_anim(frames, index, anim)

    data = anim.read_bytes()
    head = "<8s BBBB HHBB II II"
    sig, _flags, width, height, mode, _mm, _mp, fps, _pad, _sections_len, _frames_len, section_count, frame_count = struct.unpack_from(head, data)
    assert (sig, width, height, mode, fps, frame_count) == (b"bicycle1", frames[0].width, frames[0].height, 2, FPS, len(frames))
    found, offsets, at = [], [], struct.calcsize(head)
    for _ in range(section_count):
        start, end, offset = struct.unpack_from("<III", data, at)
        stop = data.index(b"\0", at + 12)
        found.append((data[at + 12 : stop].decode(), start, end))
        offsets.append(offset)
        at = stop + 1
    assert found == [("default", 0, len(frames) - 1)] + index, found
    ends = offsets[2:] + [len(data)]
    sizes = {name: end - start for (name, _, _), start, end in zip(index, offsets[1:], ends)}

    colors = set().union(*(frame.colors() for frame in frames))
    print(f"src/animations/{stem}.anim: {width}x{height}, {FPS} fps, {len(frames)} frames, {len(index)} sections, {len(colors)} colors, {size} bytes")
    return anim, index, sizes, size


GUTTER = 4  # px between the tiles of a sheet
SHEET_GROUND = (40, 40, 60)
LABEL = (150, 156, 180)

# 5x7 letters and digits for the captions of the sheets and for the firmware's fonts on the mock-ups.
CAPTION = {
    "0": ".###. #...# #..## #.#.# ##..# #...# .###.", "1": "..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.",
    "2": ".###. #...# ....# ...#. ..#.. .#... #####", "3": "####. ....# ....# .###. ....# ....# ####.",
    "4": "...#. ..##. .#.#. #..#. ##### ...#. ...#.", "5": "##### #.... ####. ....# ....# #...# .###.",
    "6": ".###. #.... #.... ####. #...# #...# .###.", "7": "##### ....# ...#. ..#.. ..#.. ..#.. ..#..",
    "8": ".###. #...# #...# .###. #...# #...# .###.", "9": ".###. #...# #...# .#### ....# ....# .###.",
    "A": ".###. #...# #...# ##### #...# #...# #...#", "B": "####. #...# #...# ####. #...# #...# ####.",
    "C": ".###. #...# #.... #.... #.... #...# .###.", "D": "####. #...# #...# #...# #...# #...# ####.",
    "E": "##### #.... #.... ####. #.... #.... #####", "F": "##### #.... #.... ####. #.... #.... #....",
    "G": ".###. #...# #.... #.### #...# #...# .###.", "H": "#...# #...# #...# ##### #...# #...# #...#",
    "I": ".###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.", "J": "..### ...#. ...#. ...#. ...#. #..#. .##..",
    "K": "#...# #..#. #.#.. ##... #.#.. #..#. #...#", "L": "#.... #.... #.... #.... #.... #.... #####",
    "M": "#...# ##.## #.#.# #.#.# #...# #...# #...#", "N": "#...# ##..# #.#.# #.#.# #..## #...# #...#",
    "O": ".###. #...# #...# #...# #...# #...# .###.", "P": "####. #...# #...# ####. #.... #.... #....",
    "Q": ".###. #...# #...# #...# #.#.# #..#. .##.#", "R": "####. #...# #...# ####. #.#.. #..#. #...#",
    "S": ".#### #.... #.... .###. ....# ....# ####.", "T": "##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "U": "#...# #...# #...# #...# #...# #...# .###.", "V": "#...# #...# #...# #...# #...# .#.#. ..#..",
    "W": "#...# #...# #...# #.#.# #.#.# ##.## #...#", "X": "#...# #...# .#.#. ..#.. .#.#. #...# #...#",
    "Y": "#...# #...# .#.#. ..#.. ..#.. ..#.. ..#..", "Z": "##### ....# ...#. ..#.. .#... #.... #####",
    " ": "..... ..... ..... ..... ..... ..... .....", "-": "..... ..... ..... .###. ..... ..... .....",
    ":": "..... ..#.. ..... ..... ..... ..#.. .....", ".": "..... ..... ..... ..... ..... ..... ..#..",
    "+": "..... ..#.. ..#.. ##### ..#.. ..#.. .....", "=": "..... ..... ##### ..... ##### ..... .....",
    "/": "....# ....# ...#. ..#.. .#... #.... #....", "!": "..#.. ..#.. ..#.. ..#.. ..#.. ..... ..#..",
    "_": "..... ..... ..... ..... ..... ..... #####", "%": "##..# ##.#. ...#. ..#.. .#... .#.## #..##",
    "?": ".###. #...# ....# ...#. ..#.. ..... ..#..", ",": "..... ..... ..... ..... ..... ..#.. .#...",
    "#": ".#.#. .#.#. ##### .#.#. ##### .#.#. .#.#.", "b": "#.... #.... #.... ####. #...# #...# ####.",
    "s": "..... ..... .#### #.... .###. ....# ####.", "(": "...#. ..#.. .#... .#... .#... ..#.. ...#.",
    ")": ".#... ..#.. ...#. ...#. ...#. ..#.. .#...",
}  # fmt: skip

# 3x5 letters that stand in for the firmware's `small` and `tiny` fonts on the mock-ups.
TINY = {
    ",": "... ... ... .#. #..",
    "'": ".#. .#. ... ... ...",
    "A": ".#. #.# ### #.# #.#", "B": "##. #.# ##. #.# ##.", "C": ".## #.. #.. #.. .##", "D": "##. #.# #.# #.# ##.",
    "E": "### #.. ##. #.. ###", "F": "### #.. ##. #.. #..", "G": ".## #.. #.# #.# .##", "H": "#.# #.# ### #.# #.#",
    "I": "### .#. .#. .#. ###", "J": "..# ..# ..# #.# .#.", "K": "#.# #.# ##. #.# #.#", "L": "#.. #.. #.. #.. ###",
    "M": "#.# ### ### #.# #.#", "N": "##. #.# #.# #.# #.#", "O": ".#. #.# #.# #.# .#.", "P": "##. #.# ##. #.. #..",
    "Q": ".#. #.# #.# ### .##", "R": "##. #.# ##. #.# #.#", "S": ".## #.. .#. ..# ##.", "T": "### .#. .#. .#. .#.",
    "U": "#.# #.# #.# #.# ###", "V": "#.# #.# #.# #.# .#.", "W": "#.# #.# ### ### #.#", "X": "#.# #.# .#. #.# #.#",
    "Y": "#.# #.# .#. .#. .#.", "Z": "### ..# .#. #.. ###", "0": "### #.# #.# #.# ###", "1": ".#. ##. .#. .#. ###",
    "2": "##. ..# .#. #.. ###", "3": "##. ..# .#. ..# ##.", "4": "#.# #.# ### ..# ..#", "5": "### #.. ##. ..# ##.",
    "6": ".## #.. ### #.# ###", "7": "### ..# .#. .#. .#.", "8": "### #.# ### #.# ###", "9": "### #.# ### ..# ##.",
    "+": "... .#. ### .#. ...", "-": "... ... ### ... ...", ".": "... ... ... ... .#.", ":": "... .#. ... .#. ...",
    "/": "..# ..# .#. #.. #..", "=": "... ### ... ### ...", " ": "... ... ... ... ...", "!": ".#. .#. .#. ... .#.",
    "%": "#.# ..# .#. #.. #.#", "?": "##. ..# .#. ... .#.", "#": "#.# ### #.# ### #.#", "b": "#.. #.. ##. #.# ##.",
}  # fmt: skip

# The advances of the firmware's bold font (from busy-lib's font map) for the letters a name can have.
BOLD_ADVANCE = {
    "A": 7, "B": 7, "C": 7, "D": 7, "E": 6, "F": 6, "G": 7, "H": 7, "I": 5, "J": 6, "K": 7, "L": 6, "M": 10,
    "N": 8, "O": 7, "P": 7, "Q": 7, "R": 7, "S": 7, "T": 7, "U": 7, "V": 8, "W": 11, "X": 7, "Y": 7, "Z": 7,
}  # fmt: skip


def bold_width(text):
    """The px a text takes in the firmware's bold font, from its first lit column to its last."""
    return sum(BOLD_ADVANCE.get(letter, 7) for letter in text) - 1


def caption_cells(letter):
    return [(x, y) for y, row in enumerate(CAPTION.get(letter, CAPTION["?"]).split()) for x, mark in enumerate(row) if mark == "#"]


def tile(bitmap, zoom=1, leds=False):
    """A bitmap as it looks on the unlit display, optionally enlarged. With `leds` every pixel is a dot with a dark
    gap around it, as on the matrix."""
    lit = bitmap.picture()
    seen = Image.new("RGB", lit.size, (0, 0, 0))
    seen.paste(lit, mask=lit)
    if zoom == 1:
        return seen
    big = seen.resize((seen.width * zoom, seen.height * zoom), Image.NEAREST)
    if leds:
        for y in range(big.height):
            for x in range(big.width):
                if x % zoom == zoom - 1 or y % zoom == zoom - 1:
                    big.putpixel((x, y), (0, 0, 0))
    return big


def caption(board, text, x, y, color=LABEL):
    """A line of 5x7 text on a sheet."""
    for letter in text:
        for dx, dy in caption_cells(letter if letter in CAPTION else letter.upper()):
            if 0 <= x + dx < board.width and 0 <= y + dy < board.height:
                board.putpixel((x + dx, y + dy), color)
        x += 6


def contact_sheet(frames, target, zoom=3, columns=4, marks=None):
    """A section as one picture: its frames in reading order, `columns` to a line, each with its number."""
    tiles = [tile(frame, zoom) for frame in frames]
    step_x, step_y = tiles[0].width + GUTTER, tiles[0].height + GUTTER + 8
    board = Image.new("RGB", (columns * step_x, -(-len(tiles) // columns) * step_y), SHEET_GROUND)
    for index, picture in enumerate(tiles):
        line, column = divmod(index, columns)
        note = (marks or {}).get(index)
        caption(board, f"{index} {note}" if note else str(index), column * step_x, line * step_y, (255, 226, 122) if note else LABEL)
        board.paste(picture, (column * step_x, line * step_y + 8))
    target.parent.mkdir(parents=True, exist_ok=True)
    board.save(target)


def grid_sheet(shots, target, zoom=6, columns=3):
    """Labeled front displays as LEDs."""
    step_x, step_y = W * zoom + 12, H * zoom + 20
    board = Image.new("RGB", (columns * step_x, -(-len(shots) // columns) * step_y), SHEET_GROUND)
    for i, (label, canvas) in enumerate(shots):
        line, column = divmod(i, columns)
        caption(board, label, column * step_x + 2, line * step_y + 3)
        board.paste(tile(canvas, zoom, leds=True), (column * step_x, line * step_y + 13))
    board.save(target)


def tiny(canvas, text, x, y, color, right=False):
    """Text in the 3x5 letters, 4 px apart; returns the x after it."""
    if right:
        x -= 4 * len(text) - 2
    for letter in text:
        for dy, row in enumerate(TINY.get(letter, TINY["?"]).split()):
            for dx, mark in enumerate(row):
                if mark == "#":
                    canvas.plot(x + dx, y + dy, color)
        x += 4
    return x


def bold(canvas, text, x, y, color, align="left"):
    """Stands in for the firmware's `bold` font: 5x7 glyphs a px fatter, each at its real advance, on rows
    y+2..y+8. `align` is left, right (x is the last column) or mid."""
    width = bold_width(text)
    if align == "right":
        x -= width - 1
    elif align == "mid":
        x -= width // 2
    for letter in text:
        inset = (BOLD_ADVANCE.get(letter, 7) - 7) // 2
        for dx, dy in caption_cells(letter):
            canvas.plot(x + inset + dx, y + 2 + dy, color)
            canvas.plot(x + inset + dx + 1, y + 2 + dy, color)
        x += BOLD_ADVANCE.get(letter, 7)
    return x


# Where the code draws on the front display.
READY_VALUE = {"x": 58, "y": -1}  # the pace, bold, top_mid: rows 1..7
READY_LABEL = {"x": 58, "y": 10}  # the word under it, tiny, top_mid: rows 11..14
AGAIN = {"x": 71, "y": 10}  # AGAIN, tiny, top_right: rows 11..14
MANUAL_WORD = "TAP"  # what the ready screen shows for the pace when the answer waits for Start


def pace_text(pace):
    return MANUAL_WORD if pace == 0 else f"{pace}s"


def with_name(frame, name, again=False):
    """A revealed note with what the code draws: the name, and AGAIN if it was marked as missed."""
    canvas = frame.copy()
    bold(canvas, name, NAME_RIGHT, NAME_Y, UI["name"], align="right")
    if again:
        tiny(canvas, "AGAIN", AGAIN["x"], AGAIN["y"] + 1, UI["again"], right=True)
    return canvas


def with_pace(frame, pace):
    canvas = frame.copy()
    bold(canvas, pace_text(pace), READY_VALUE["x"], READY_VALUE["y"], UI["pace"], align="mid")
    tiny(canvas, "PACE", READY_LABEL["x"] - 7, READY_LABEL["y"] + 1, UI["label"])
    return canvas


def name_of(clef, step, acc, names):
    letter, _ = pitch_at(clef, step)
    return letter if names == "letters" else SOLFEGE[letter]


def mock_front(files, target):
    """Every state of the front display, as LEDs, with what the code draws."""
    part = {stem: {name: frames for name, frames, _ in named} for stem, named in files.items()}
    n, sh, fl, ui = part["notes"], part["sharps"], part["flats"], part["ui"]
    t, b, a = part["treble"], part["bass"], part["alto"]
    shots = [
        ("launch: the wordmark (ui intro frame 20)", ui["intro"][20]),
        ("ready, pace 4 s (treble ready frame 30)", with_pace(t["ready"][30], 4)),
        ("ready, own pace: TAP (bass ready frame 100)", with_pace(b["ready"][100], 0)),
        ("the note slides in (treble p4 2 + notes in_4 2)", on_staff(t["p4"][2], n["in_4"][2])),
        ("question: G4, 4 s left (p4 frame 10, in_4 last)", on_staff(t["p4"][10], n["in_4"][-1])),
        ("question: G4, 1 s left (p4 frame 80)", on_staff(t["p4"][80], n["in_4"][-1])),
        ("the answer rings (treble staff + rv_4 frame 10)", with_name(on_staff("treble", n["rv_4"][10]), "G")),
        ("answer at rest: G (rv_4 last)", with_name(on_staff("treble", n["rv_4"][-1]), "G")),
        ("answer in solfege: SOL", with_name(on_staff("treble", n["rv_4"][-1]), "SOL")),
        ("question: middle C, own pace (staff + in_0 last)", on_staff("treble", n["in_0"][-1])),
        ("answer: C", with_name(on_staff("treble", n["rv_0"][-1]), "C")),
        ("question: F sharp 4 (p6 frame 30, sharps in_3)", on_staff(t["p6"][30], sh["in_3"][-1])),
        ("answer: F sharp, ringing (sharps rv_3 frame 12)", with_name(on_staff("treble", sh["rv_3"][12]), "F")),
        ("answer: FA sharp, marked missed", with_name(on_staff("treble", sh["rv_3"][-1]), "FA", again=True)),
        ("question: B flat 4 (p3 frame 40, flats in_6)", on_staff(t["p3"][40], fl["in_6"][-1])),
        ("answer: SI flat", with_name(on_staff("treble", fl["rv_6"][-1]), "SI")),
        ("question: A5, top ledger (p8 frame 60, in_12)", on_staff(t["p8"][60], n["in_12"][-1])),
        ("answer: A", with_name(on_staff("treble", n["rv_12"][-1]), "A")),
        ("bass: middle C (bass p2 frame 5, in_12)", on_staff(b["p2"][5], n["in_12"][-1])),
        ("bass: answer SOL flat (flats rv_7)", with_name(on_staff("bass", fl["rv_7"][-1]), "SOL")),
        ("bass: low E (bass staff, in_0)", on_staff("bass", n["in_0"][-1])),
        ("alto: middle C (alto p4 frame 55, in_6)", on_staff(a["p4"][55], n["in_6"][-1])),
        ("alto: answer C sharp (sharps rv_6)", with_name(on_staff("alto", sh["rv_6"][-1]), "C")),
        ("alto: A flat 4, the short flat (flats in_11)", on_staff("alto", fl["in_11"][-1])),
    ]
    grid_sheet(shots, target, zoom=8, columns=2)
    small = Image.new("RGB", (W + 2, len(shots) * (H + 2)), SHEET_GROUND)
    for i, (_, canvas) in enumerate(shots):
        small.paste(tile(canvas), (1, i * (H + 2) + 1))
    small.resize((small.width * 2, small.height * 2), Image.NEAREST).save(target.with_name("mock-front-2x.png"))


def neighbors_sheet(target):
    """The test of the staff: every note of the treble clef beside its neighbors, at 1x, 2x and as LEDs, cut to
    the staff. A line note and the space note next to it must not be mistaken for each other at any size."""
    cut = (0, 0, STAFF_X[1] + 2, H)
    tiles = [on_staff("treble", still(step, "n")) for step in STEPS]
    width = cut[2] * len(tiles)
    strip = Image.new("RGB", (width, H), (0, 0, 0))
    for i, canvas in enumerate(tiles):
        strip.paste(tile(canvas).crop(cut), (i * cut[2], 0))
    zoom = 3
    leds = Image.new("RGB", (width * zoom, H * zoom), (0, 0, 0))
    for i, canvas in enumerate(tiles):
        leds.paste(tile(canvas, zoom, leds=True).crop((0, 0, cut[2] * zoom, H * zoom)), (i * cut[2] * zoom, 0))
    # The accidentals too: a sharp and a flat on a line, in a space, and at the edges.
    marked = [("s", -2), ("f", -1), ("s", 1), ("f", 2), ("s", 3), ("f", 4), ("s", 6), ("f", 7), ("s", 8), ("f", 9), ("s", 9)]
    signs = Image.new("RGB", (width * zoom, H * zoom), (0, 0, 0))
    for i, (acc, step) in enumerate(marked):
        clef = next(c for c in CLEF_ORDER if acc in accidentals_at(c, step))
        signs.paste(tile(on_staff(clef, still(step, acc)), zoom, leds=True).crop((0, 0, cut[2] * zoom, H * zoom)), (i * cut[2] * zoom, 0))
    board = Image.new("RGB", (width * zoom + 8, H * zoom * 2 + H * 2 + H + 60), SHEET_GROUND)
    caption(board, "TREBLE C4 TO A5 AS LEDS, THEN SHARPS AND FLATS, THEN 2X AND 1X", 4, 3)
    board.paste(leds, (4, 14))
    board.paste(signs, (4, 14 + H * zoom + 8))
    board.paste(strip.resize((width * 2, H * 2), Image.NEAREST), (4, 14 + 2 * (H * zoom + 8)))
    board.paste(strip, (4, 14 + 2 * (H * zoom + 8) + H * 2 + 8))
    board.save(target)


# Where the code draws on the back display (x 0..136; the firmware's status icons are right of that).
BACK = {
    "staff": {"x": 0, "y": 0},
    "text_x": 96,  # the column right of the staff
    "count": {"y": 2},  # small: NOTE 12
    "name": {"y": 16},  # bold: ?, then F#5
    "other": {"y": 32},  # small: the name in the other system
    "mark": {"y": 46},  # small: MISSED - AGAIN
    "streak": {"y": 58},  # small: STREAK 9
    "pace": {"y": 68},  # small: PACE 4 S
    "ready_title": {"x": 0, "y": 0},  # bold: the name of the app
    "ready_lines_y": [12, 21, 30, 39, 48, 57, 66],  # seven lines of small
}


def back_note_at(step):
    """The picture of a note on the back display and where its top-left corner goes."""
    if ledger_lines(step):
        return "back_note_ledger.png", BACK_NOTE_X - BACK_LEDGER[0] // 2, back_y(step) - BACK_LEDGER[1] // 2
    return "back_note.png", BACK_NOTE_X - BACK_NOTE[0] // 2, back_y(step) - BACK_NOTE[1] // 2


def back_acc_at(step, acc):
    """The picture of an accidental on the back display and its top-left corner."""
    if acc == "s":
        return "back_sharp.png", BACK_ACC_X, back_y(step) - BACK_SHARP[1] // 2
    return "back_flat.png", BACK_ACC_X + 1, back_y(step) - BACK_FLAT_BOWL


def mock_back(pictures, target, scale=4):
    """The back display: ready, a question, an answer, an answer marked as missed."""

    def screen():
        return Image.new("L", (160, 80), 0)

    def put(base, im, x, y):
        base.paste(im.getchannel("L"), (x, y), im.getchannel("A"))

    def text(base, words, x, y, gray=255, big=False):
        canvas = Bitmap(160, 80)
        if big:
            x = bold(canvas, words.upper() if words.isupper() else words, x, y - 2, (gray, gray, gray, 255))
        else:
            x = tiny(canvas, words, x, y + 2, (gray, gray, gray, 255))
        for at in canvas.lit:
            base.putpixel(at, gray)
        return x

    def note_screen(clef, step, acc, lines):
        shot = screen()
        put(shot, pictures[f"back_staff_{clef}.png"], 0, 0)
        name, x, y = back_note_at(step)
        put(shot, pictures[name], x, y)
        if acc != "n":
            name, x, y = back_acc_at(step, acc)
            put(shot, pictures[name], x, y)
        for key, words, gray, big in lines:
            text(shot, words, BACK["text_x"], BACK[key]["y"], gray, big)
        return shot

    screens = []
    ready = screen()
    text(ready, NAME, 0, 0, 255, big=True)
    rows = [("TREBLE  C4 TO A5  SHARPS", 170), ("START  GO / ANSWER / NEXT", 255), ("HOLD START  STOP / TUNES", 255), ("WHEEL  PACE: 4 S", 255), ("OK  MISSED THAT ONE", 255), ("TODAY 42  MISSED 3  BEST 34", 170), ("TRICKY  F5  A4  C4", 119)]
    for y, (words, gray) in zip(BACK["ready_lines_y"], rows):
        text(ready, words, 0, y, gray)
    screens.append(("ready", ready))
    screens.append(("question: treble G4", note_screen("treble", 2, "n", [("count", "NOTE 12", 170, False), ("name", "?", 255, True), ("streak", "STREAK 9", 119, False), ("pace", "PACE 4 S", 119, False)])))
    screens.append(("answer: treble F sharp 5", note_screen("treble", 8, "s", [("count", "NOTE 13", 170, False), ("name", "F#5", 255, True), ("other", "FA#", 170, False), ("streak", "STREAK 10", 119, False), ("pace", "PACE 4 S", 119, False)])))
    screens.append(("answer: treble middle C, missed", note_screen("treble", -2, "n", [("count", "NOTE 14", 170, False), ("name", "C4", 255, True), ("other", "DO", 170, False), ("mark", "MISSED", 255, False), ("streak", "STREAK 0", 119, False), ("pace", "PACE TAP", 119, False)])))
    screens.append(("answer: bass B flat 2", note_screen("bass", 2, "f", [("count", "NOTE 3", 170, False), ("name", "Bb2", 255, True), ("other", "SIb", 170, False), ("streak", "STREAK 3", 119, False), ("pace", "PACE 6 S", 119, False)])))
    screens.append(("question: bass middle C", note_screen("bass", 10, "n", [("count", "NOTE 4", 170, False), ("name", "?", 255, True), ("streak", "STREAK 3", 119, False), ("pace", "PACE 6 S", 119, False)])))
    screens.append(("answer: alto A flat 4", note_screen("alto", 9, "f", [("count", "NOTE 7", 170, False), ("name", "Ab4", 255, True), ("other", "LAb", 170, False), ("streak", "STREAK 7", 119, False), ("pace", "PACE 3 S", 119, False)])))
    screens.append(("question: alto D3", note_screen("alto", -2, "n", [("count", "NOTE 8", 170, False), ("name", "?", 255, True), ("streak", "STREAK 7", 119, False), ("pace", "PACE 3 S", 119, False)])))

    step = 160 * scale + 12
    lines = -(-len(screens) // 2)
    board = Image.new("RGB", (2 * step, lines * (80 * scale + 24)), SHEET_GROUND)
    for i, (label, im) in enumerate(screens):
        line, column = divmod(i, 2)
        caption(board, label, column * step + 2, line * (80 * scale + 24) + 3)
        big = im.resize((160 * scale, 80 * scale), Image.NEAREST).convert("RGB")
        for y in range(big.height):  # the firmware's status icons cover the right of the display
            for x in range(137 * scale, big.width):
                if (x + y) % 4 == 0:
                    big.putpixel((x, y), (70, 40, 40))
        board.paste(big, (column * step, line * (80 * scale + 24) + 14))
    board.save(target)
    # The same at the display's own size: what the clefs and the note look like without enlarging.
    small = Image.new("RGB", (2 * 164, lines * 84), SHEET_GROUND)
    for i, (_, im) in enumerate(screens):
        line, column = divmod(i, 2)
        small.paste(im.convert("RGB"), (column * 164 + 2, line * 84 + 2))
    small.resize((small.width * 2, small.height * 2), Image.BILINEAR).save(target.with_name("mock-back-2x.png"))


# ------------------------------------------------------------------------------------------- the data for the code

REVEAL_HOLD_MS = 2000  # paced: the answer stays this long, then the next note comes
REVEAL_LEAD_MS = 150  # paced: the answer is drawn this long before the last pip goes out, for the draw's own time
START_GUARD_MS = 400  # a Start press this soon after the last one that did something is the same press
WHEEL_AFTER_OK_MS = 200  # a wheel step this soon after an OK press is the click's own wobble
AGAIN_AFTER = 2  # a note marked as missed comes back after this many other notes
ACC_CHANCE = 3  # with accidentals on, one note in three has one (if its letter can)
PIANO_RUN = (4, 6)  # treble and bass: the clef changes after this many notes (drawn anew each time)
CLEF_PAUSE_MS = 600  # the empty staff of the new clef stays this long before its first note
TONE_MS = 500
TONES = {"concert": 0, "octave_down": -12, "bb": -2, "eb": -9, "f": -7}  # semitones from the written note to the tone

SOUNDS = [
    {"name": "go", "ms": 240, "when": "Start on the ready screen: a run begins", "character": "two soft plucked notes going up a fifth"},
    {"name": "stop", "ms": 240, "when": "Start held: the run ends, back to the ready screen", "character": "the same two notes coming down"},
    {"name": "miss", "ms": 180, "when": "OK: the note is marked as missed", "character": "one low, round, short note: a shrug, not a buzzer"},
    {"name": "pace", "ms": 30, "when": "a wheel step changes the pace", "character": "a dry little click"},
    {"name": "clef", "ms": 220, "when": "treble and bass: the clef has changed; and Start held between runs: the other mode", "character": "three quick light notes, a turn"},
    {"name": "tick", "ms": 40, "when": "a tune at a tempo: every beat", "character": "a dry woodblock"},
    {"name": "tock", "ms": 40, "when": "a tune at a tempo: every beat of the count-in", "character": "the same block a fifth higher"},
    {"name": "fine", "ms": 520, "when": "the end of a tune", "character": "two soft notes up to the octave, with the third under the last: a bow"},
]

STORAGE_EXAMPLE = {
    "v": 1, "pace": 4, "seen": 310, "miss": 21, "best": 34, "day": "2026-12-05", "dseen": 42, "dmiss": 3, "hard": {"t8n": 4, "t10n": 3, "t0n": 2},
    "mode": "m", "tune": "ode", "tempo": 0, "dtunes": 2, "tunes": {"ode": [4, 75], "elise": [1, 0]},
}  # fmt: skip

SETTINGS_VERSION = 2  # raised with every new field: the bar then drops the values it kept
MY_TUNE_MAX = 255  # the most a string field may hold (bytes; the emulator's settings check refuses more)
SETTINGS = {
    "click": {"type": "boolean", "label": "Tunes: click on the beat", "description": "At a tempo: a click on every beat, and one bar of clicks before the tune starts.", "default": True},
    "my_tune": {
        "type": "string",
        "label": "My tune",
        "description": "Notes like G4/8 C5/4 Eb5/8 D5/2: letter, octave, /value. Octave and value stay until changed. - is a rest. 3/4 first for three beats.",
        "default": "",
        "max_length": MY_TUNE_MAX,
    },
    "my_tune_2": {"type": "string", "label": "My tune, continued", "description": "More of the same tune, when the first field is full.", "default": "", "max_length": MY_TUNE_MAX},
    "clef": {
        "type": "enum",
        "label": "Cards: clef",
        "description": "For the note cards. Treble for violin, flute, guitar and the right hand; bass for cello, bass and the left hand; alto for viola. Tunes are always in the treble clef.",
        "default": "treble",
        "options": [{"value": "treble", "label": "Treble"}, {"value": "bass", "label": "Bass"}, {"value": "alto", "label": "Alto (viola)"}, {"value": "piano", "label": "Treble and bass in turn (piano)"}],
    },
    "range": {
        "type": "enum",
        "label": "Cards: notes",
        "description": "Which places on the staff the note cards ask.",
        "default": "ledger",
        "options": [
            {"value": "ledger", "label": "Staff and one ledger line each side"},
            {"value": "staff", "label": "No ledger lines"},
            {"value": "lines", "label": "The five lines only"},
            {"value": "spaces", "label": "The four spaces only"},
        ],
    },
    "accidentals": {
        "type": "enum",
        "label": "Cards: sharps and flats",
        "description": "With them on, one card in three has a sharp or a flat.",
        "default": "none",
        "options": [{"value": "none", "label": "None"}, {"value": "sharps", "label": "Sharps"}, {"value": "flats", "label": "Flats"}, {"value": "both", "label": "Sharps and flats"}],
    },
    "names": {
        "type": "enum",
        "label": "Note names",
        "description": "How a note's name is written: a card's answer, and the note you just played in a tune (back display).",
        "default": "letters",
        "options": [{"value": "letters", "label": "C D E F G A B"}, {"value": "solfege", "label": "Do Re Mi Fa Sol La Si"}],
    },
    "tone": {
        "type": "enum",
        "label": "Note tone",
        "description": "The bar plays the note: with a card's answer, and in a tune each note as you move on from it. Choose your instrument's transposition, or turn the tone off.",
        "default": "concert",
        "options": [
            {"value": "concert", "label": "As written (piano, violin, flute)"},
            {"value": "octave_down", "label": "Octave lower (guitar, bass)"},
            {"value": "bb", "label": "B-flat instrument (clarinet, trumpet)"},
            {"value": "eb", "label": "E-flat instrument (alto sax)"},
            {"value": "f", "label": "F instrument (horn)"},
            {"value": "off", "label": "Off"},
        ],
    },
    "sound": {"type": "boolean", "label": "Button sounds", "description": "Start, stop, the wheel, missed, and the end of a tune.", "default": True},
}
RANGES = {"ledger": STEPS, "staff": list(range(-1, 10)), "lines": list(LINE_STEPS), "spaces": [1, 3, 5, 7]}


def clef_table(clef):
    """Every note of a clef, lowest first."""
    rows = []
    for step in STEPS:
        letter, octave = pitch_at(clef, step)
        variants = {}
        for acc in accidentals_at(clef, step):
            midi = midi_of(letter, octave, acc)
            variants[acc] = {"anim": f"animations/{NOTE_FILES[acc]}.anim", "midi": midi, "sound": f"sounds/{sound_of(midi)}.snd", "spelled": spelled(letter, octave, acc)}
        note, x, y = back_note_at(step)
        rows.append({
            "index": step - STEP_MIN,
            "step": step,
            "letter": letter,
            "octave": octave,
            "solfege": SOLFEGE[letter],
            "line": is_line(step),
            "ledger": ledger_lines(step),
            "row": row_of(step),
            "variants": variants,
            "back": {"note": f"images/{note}", "x": x, "y": y, "sharp": dict(zip(("x", "y"), back_acc_at(step, "s")[1:])), "flat": dict(zip(("x", "y"), back_acc_at(step, "f")[1:]))},
        })  # fmt: skip
    return rows


def all_midis():
    return sorted({variant["midi"] for clef in CLEF_ORDER for row in clef_table(clef) for variant in row["variants"].values()})


def tone_for(midi, shift, low, high):
    """The pitch the bar plays for a written note: shifted for the instrument, and brought back by octaves into
    the pitches there are files for."""
    out = midi + shift
    while out < low:
        out += 12
    while out > high:
        out -= 12
    return out


def notes_data(rows_by_file, sizes):
    """Everything the code needs, as tools/notes.json."""
    midis = all_midis()
    low, high = midis[0], midis[-1]
    assert midis == list(range(low, high + 1)), "a gap in the pitches"
    for shift in TONES.values():
        assert all(low <= tone_for(m, shift, low, high) <= high for m in midis)
    return {
        "name": NAME.title(),
        "fps": FPS,
        "frame_ms": FRAME_MS,
        "clefs": {clef: {"label": CLEFS[clef]["label"], "anim": f"animations/{clef}.anim", "back_staff": f"images/back_staff_{clef}.png", "bottom_line": "".join(map(str, CLEFS[clef]["bottom"])), "notes": clef_table(clef)} for clef in CLEF_ORDER},
        "ranges": RANGES,
        "sections": {"staff": "staff", "ready": "ready", "pace": "p<seconds>", "question": "in_<index>", "answer": "rv_<index>", "intro": "intro"},
        "note_files": {acc: f"animations/{stem}.anim" for acc, stem in NOTE_FILES.items()},
        "intro_anim": "animations/ui.anim",
        "files": {stem: {"anim": f"animations/{stem}.anim", "bytes": sizes[stem], "sections": rows} for stem, rows in rows_by_file.items()},
        "cues": {
            "intro_ms": INTRO_FRAMES * FRAME_MS,
            "in_ms": IN_FRAMES * FRAME_MS,
            "in_landed_ms": (1 + len(IN_SLIDE)) * FRAME_MS,
            "rv_ms": RV_FRAMES * FRAME_MS,
            "rv_name_ms": RV_SIGN * FRAME_MS,
            "reveal_hold_ms": REVEAL_HOLD_MS,
            "reveal_lead_ms": REVEAL_LEAD_MS,
            "start_guard_ms": START_GUARD_MS,
            "wheel_after_ok_ms": WHEEL_AFTER_OK_MS,
            "clef_pause_ms": CLEF_PAUSE_MS,
            "tone_ms": TONE_MS,
        },
        "paces": {"seconds": list(PACES), "manual": 0, "default": 4, "wheel": [0] + sorted(PACES, reverse=True), "manual_word": MANUAL_WORD},
        "rules": {"again_after": AGAIN_AFTER, "accidental_one_in": ACC_CHANCE, "piano_run": list(PIANO_RUN)},
        "front": {
            "staff_anim": {"x": 0, "y": 0, "z_index": 1},
            "note_anim": {"x": 0, "y": 0, "z_index": 2},
            "text_z_index": 3,
            "staff_x": [STAFF_X[0], STAFF_X[1] - 1],
            "zone_x": [ZONE_X[0], ZONE_X[1] - 1],
            "line_rows": list(LINE_ROWS),
            "name": {"font": "bold", "x": NAME_RIGHT, "y": NAME_Y, "align": "top_right"},
            "sign": {"x": SIGN_X, "y": SIGN_Y, "width": 5, "height": 7},
            "again": {"font": "tiny", "text": "AGAIN", "align": "top_right"} | AGAIN,
            "ready_value": {"font": "bold", "align": "top_mid"} | READY_VALUE,
            "ready_label": {"font": "tiny", "text": "PACE", "align": "top_mid"} | READY_LABEL,
            "pips": {"rows": list(PIP_ROWS), "width": PIP_W, "step": PIP_STEP, "left": {str(pace): pip_left(pace) for pace in PACES}},
        },
        "back": BACK | {"staff_size": list(BACK_STAFF), "note_x": BACK_NOTE_X, "bottom_line_y": BACK_BOTTOM_Y, "step_px": BACK_LINE_GAP // 2, "sharp": "images/back_sharp.png", "flat": "images/back_flat.png", "max_x": 136},
        "colors": {name: hex_of(color) + "FF" for name, color in UI.items()} | {"back_bright": "#FFFFFFFF", "back_plain": "#AAAAAAFF", "back_quiet": "#777777FF"},
        "palette": {name: hex_of(color) + "FF" for name, color in (("staff", STAFF), ("ivory", IVORY), ("amber", AMBER), ("ping", PING), ("white", WHITE), ("sky", SKY))},
        "led": LED,
        "names": {"letters": {letter: letter for letter in LETTERS}, "solfege": SOLFEGE, "ascii": ACC_ASCII},
        "tones": {"shift": TONES, "low": low, "high": high, "files": {str(m): f"sounds/{sound_of(m)}.snd" for m in midis}, "rule": "midi + shift, then +-12 until low <= midi <= high"},
        "storage": {"key": STORAGE_KEY, "example": STORAGE_EXAMPLE},
        "sounds": SOUNDS,
        "settings_version": SETTINGS_VERSION,
        "settings": SETTINGS,
    }  # fmt: skip


def section_rows(named, index, sizes):
    """A line per section for the console, DESIGN.md and notes.json."""
    rows = []
    for (name, part, loop), (_, first, last) in zip(named, index):
        rows.append({"name": name, "first": first, "last": last, "frames": len(part), "ms": len(part) * FRAME_MS, "loop": loop, "bytes": sizes[name]})
    return rows


PALETTE_USES = [
    (STAFF, "the five staff lines; a countdown pip that is spent; the wordmark as it fades, and the line under it"),
    (IVORY, "the clef; a ledger line; a pip that is left; the wordmark; the notes that drift over the ready screen"),
    (AMBER, "the question: the note you are asked, and its sharp or flat"),
    (PING, "the note for two frames as it lands"),
    (WHITE, "the note for two frames as the answer comes; a pip in its last three frames"),
    (SKY, "the answer: the note once revealed, the arcs that ring out of it, the big sharp or flat beside its name"),
]


def spec_tables(rows_by_file, sizes, data):
    """The tables DESIGN.md prints, as Markdown."""
    out = ["### The notes of each clef", "", "| Index | Step | Row | Head rows | On | Ledger line | Treble | Bass | Alto | Back y |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]

    def cell(clef, step):
        letter, octave = pitch_at(clef, step)
        extra = [spelled(letter, octave, acc) for acc in accidentals_at(clef, step) if acc != "n"]
        return f"{letter}{octave}" + (f" ({', '.join(extra)})" if extra else "")

    for step in reversed(STEPS):
        row = row_of(step)
        where = "ledger line" if ledger_lines(step) else f"line {step // 2 + 1}" if is_line(step) else f"space {step // 2 + 1}" if 0 < step < 8 else "above the staff" if step > 8 else "below the staff"
        out.append(f"| {step - STEP_MIN} | {step} | {row} | {row - 1}..{row + 1} | {where} | {'row ' + str(ledger_row(step)) if ledger_lines(step) else ''} | {cell('treble', step)} | {cell('bass', step)} | {cell('alto', step)} | {back_y(step)} |")
    out += ["", "### Sections", "", "| File | Section | Frames (first..last) | Count | Length | Kind | Bytes |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for stem, rows in rows_by_file.items():
        shown_rows = [row for row in rows if not row["name"].startswith(("in_", "rv_"))]
        for row in shown_rows:
            out.append(f"| `{stem}.anim` | `{row['name']}` | {row['first']}..{row['last']} | {row['frames']} | {row['ms']} ms | {'loop' if row['loop'] else 'one-shot'} | {row['bytes']} |")
        for prefix in ("in_", "rv_"):
            group = [row for row in rows if row["name"].startswith(prefix)]
            if group:
                sizes_ = [row["bytes"] for row in group]
                out.append(f"| `{stem}.anim` | `{prefix}<index>`, {len(group)} of them | {group[0]['first']}..{group[-1]['last']} | {group[0]['frames']} each | {group[0]['ms']} ms | one-shot | {min(sizes_)}..{max(sizes_)} each |")
    out += ["", "| File | Size | Frames | Sections | Bytes |", "| --- | --- | --- | --- | --- |"]
    for stem, rows in rows_by_file.items():
        out.append(f"| `src/animations/{stem}.anim` | {W}x{H} | {rows[-1]['last'] + 1} | {len(rows)} | {sizes[stem]} |")
    out += ["", "### Palette of the animations", "", "| Color | Use |", "| --- | --- |"]
    for color, use in PALETTE_USES:
        out.append(f"| `{hex_of(color)}FF` | {use} |")
    out += ["", "### Sounds", "", "| File | Length | When | Character |", "| --- | --- | --- | --- |"]
    tones = data["tones"]
    out.append(f"| `{sound_of(tones['low'])}.snd` .. `{sound_of(tones['high'])}.snd`, {tones['high'] - tones['low'] + 1} files | {TONE_MS} ms each | with the answer | the note itself: a soft plucked tone, between a music box and an electric piano |")
    for sound in SOUNDS:
        out.append(f"| `{sound['name']}.snd` | {sound['ms']} ms | {sound['when']} | {sound['character']} |")
    return "\n".join(out)


# ================================================================================================ melody mode
#
# The main mode: a tune as notes in a row, to play on the piano. Everything of it is below: the lower layer with
# its runner (melody.anim), the note pictures the code places (images/m_*.png, images/bm_*.png), the tunes with
# their checks and the text format they are stored in (tools/songs.json), and the sheets.
#
# Time runs from left to right at a fixed number of px, so equal distance is equal time and a runner that the
# firmware moves at a steady speed is always under the note to play. One unit is half a beat. A page is one bar:
#   narrow  8 units of 7 px   four beats   (4/4)
#   wide    6 units of 10 px  three beats  (3/4, 3/8), and any tune with a sharp or flat right after a 1-unit note
# The page turns in halves: once the runner is in the right half, the left half already shows the next bar.

MEL_X0 = 14  # the head of a page's first unit has x 14..18: clear of the clef, with room for its sharp or flat
MEL_LAYOUTS = {"n": {"name": "narrow", "units": 8, "px": 7}, "w": {"name": "wide", "units": 6, "px": 10}}
MEL_TEMPOS = (50, 60, 75, 100, 125)  # beats a minute; with these a page and a beat are whole frames in both layouts
MEL_TAP = 0  # the wheel's value for "the bar waits for Start"
MEL_BEAT_UNITS = 2
MEL_LOW, MEL_HIGH = 60, 81  # C4..A5: the treble staff with one ledger line each side
MEL_MAX_NOTES = 128
MEL_RUN_ROW = 15  # the runner's row: under the lowest head (rows 12..14)
MEL_RUN_W = 5  # as wide as a head: on a note's beat it is exactly under it
MEL_FIN_THIN_X, MEL_FIN_THICK_X = 68, 70  # the final barline: a thin line and a thick one, rows 3..11
MEL_FIN_FRAMES = 8
MEL_SHAPES = ("n", "nl", "s", "sl", "f")  # head; head on a ledger line; with a sharp; sharp and ledger (C#4); with a flat
MEL_SPENT = rgb("#2C8AAA")  # a note that is played, or not live yet: the answer's sky blue, turned down
MEL_STATES = {"next": (IVORY, IVORY), "now": (AMBER, IVORY), "done": (MEL_SPENT, STAFF)}  # (head and sign, ledger line)
WHITE_KEYS = {0: "C", 2: "D", 4: "E", 5: "F", 7: "G", 9: "A", 11: "B"}


def mel_unit_ms(bpm):
    return 60000 / bpm / MEL_BEAT_UNITS


def mel_frames(layout, bpm):
    """Frames of one page (one loop of the runner) at a tempo."""
    frames = MEL_LAYOUTS[layout]["units"] * mel_unit_ms(bpm) / FRAME_MS
    assert frames == int(frames), f"{layout}{bpm}: a page of {frames} frames"
    return int(frames)


def mel_staff():
    """The lower layer of melody mode: the five lines across the whole display, and the treble clef."""
    canvas = Bitmap()
    for y in LINE_ROWS:
        canvas.box(0, y, W, 1, STAFF)
    for x, y in clef_cells("treble"):
        canvas.plot(CLEF_X + x, y, IVORY)
    return canvas


def run_x(layout, bpm, k):
    """The runner's first column in frame k of a page."""
    lay = MEL_LAYOUTS[layout]
    return MEL_X0 + k * lay["units"] * lay["px"] // mel_frames(layout, bpm)


def run_frame(layout, bpm, k):
    canvas = mel_staff()
    canvas.box(run_x(layout, bpm, k), MEL_RUN_ROW, MEL_RUN_W, 1, AMBER)
    return canvas


def fin_frame(k):
    """The end of a tune: the final barline comes on, thick line first, flashes and stays."""
    canvas = mel_staff()
    color = WHITE if 3 <= k < 5 else IVORY
    if k >= 1:
        canvas.box(MEL_FIN_THICK_X, LINE_ROWS[-1], 2, LINE_ROWS[0] - LINE_ROWS[-1] + 1, color)
    if k >= 2:
        canvas.box(MEL_FIN_THIN_X, LINE_ROWS[-1], 1, LINE_ROWS[0] - LINE_ROWS[-1] + 1, color)
    return canvas


def melody_sections():
    out = [("staff", [mel_staff()] * 2, False), ("fin", [fin_frame(k) for k in range(MEL_FIN_FRAMES)], False)]
    for layout in MEL_LAYOUTS:
        for bpm in MEL_TEMPOS:
            out.append((f"{layout}{bpm}", [run_frame(layout, bpm, k) for k in range(mel_frames(layout, bpm))], True))
    return out


def check_melody_anim(named):
    part = {name: frames for name, frames, _ in named}
    empty = mel_staff()
    lines = {(x, y) for y in LINE_ROWS for x in range(W)}
    assert set(empty.lit) == lines | {(CLEF_X + x, y) for x, y in clef_cells("treble")}
    assert part["staff"] == [empty, empty] and part["fin"][0] == empty
    for name, frames in part.items():
        for i, frame in enumerate(frames):
            assert frame.colors() <= {STAFF, IVORY, AMBER, WHITE}, (name, i)
            # The final barline crosses the lines; nothing else ever covers the staff or the clef.
            assert all(frame.lit.get(at) == color or (name == "fin" and at[0] >= MEL_FIN_THIN_X) for at, color in empty.lit.items()), f"{name} frame {i}: the staff changed"
    bar = changed(part["fin"][-1], empty)
    assert {x for x, _ in bar} == {MEL_FIN_THIN_X, MEL_FIN_THICK_X, MEL_FIN_THICK_X + 1} and {y for _, y in bar} == set(range(LINE_ROWS[-1], LINE_ROWS[0] + 1))
    assert set(bar.values()) == {IVORY}
    for layout, lay in MEL_LAYOUTS.items():
        for bpm in MEL_TEMPOS:
            frames = part[f"{layout}{bpm}"]
            beat = MEL_BEAT_UNITS * mel_unit_ms(bpm) / FRAME_MS
            assert beat == int(beat), f"{layout}{bpm}: a beat of {beat} frames"
            last = MEL_X0 - 1
            for i, frame in enumerate(frames):
                runner = changed(frame, empty)
                xs = sorted(x for x, _ in runner)
                # Only the runner, only on its row, in amber, moving right and never by more than a px or two.
                assert xs == [x for x in range(run_x(layout, bpm, i), run_x(layout, bpm, i) + MEL_RUN_W) if x < W]
                if not xs:  # in the wide layout the runner has left the display for the last frames of a page
                    assert layout == "w" and i >= len(frames) * 28 // 30
                    continue
                assert {y for _, y in runner} == {MEL_RUN_ROW} and set(runner.values()) == {AMBER}, (layout, bpm, i)
                assert last <= xs[0] <= last + 2
                last = xs[0]
            # On every beat the runner is exactly under the head of that beat.
            for b in range(lay["units"] // MEL_BEAT_UNITS):
                assert run_x(layout, bpm, int(b * beat)) == MEL_X0 + lay["px"] * MEL_BEAT_UNITS * b
            assert MEL_X0 + lay["px"] * (lay["units"] - 1) + HEAD_W + 1 <= W, "the last unit's head, with a ledger line, is on the display"


# ------------------------------------------------------------------------------------------ the note pictures


def mel_cells(shape):
    """A note picture relative to the head's first column and the note's row: {(dx, dy): part}."""
    out = {}
    ledger = shape.endswith("l")
    if ledger:
        out[(-1, 0)] = out[(HEAD_W, 0)] = "l"
    marks, top = {"s": (SHARP, -2), "f": (FLAT, -3)}.get(shape[0], ((), 0))
    left = -5 if ledger else -4
    for dy, row in enumerate(marks):
        for i, mark in enumerate(row):
            if mark == "#":
                out[(left + i, top + dy)] = "a"
    for dy, row in enumerate(HEAD):
        for i, mark in enumerate(row):
            if mark == "#":
                out[(i, dy - 1)] = "h"
    return out


def mel_box(shape):
    """Where a note picture's top-left corner is from (head x, row), and its size."""
    cells = mel_cells(shape)
    xs, ys = [x for x, _ in cells], [y for _, y in cells]
    return {"dx": min(xs), "dy": min(ys), "w": max(xs) - min(xs) + 1, "h": max(ys) - min(ys) + 1}


def mel_picture(shape, state):
    box = mel_box(shape)
    head, ledger = MEL_STATES[state]
    canvas = Bitmap(box["w"], box["h"])
    for (dx, dy), part in mel_cells(shape).items():
        canvas.plot(dx - box["dx"], dy - box["dy"], ledger if part == "l" else head)
    return canvas


def mel_step(midi_natural):
    letter = WHITE_KEYS[midi_natural % 12]
    return diatonic(letter, midi_natural // 12 - 1) - diatonic(*CLEFS["treble"]["bottom"])


def mel_place(midi, prefer="s"):
    """How a key is written on the staff: (step, accidental). A black key takes the sign that was typed, unless
    that sign would not fit: a flat above E flat 5 becomes the sharp below it (G flat 5 is written F sharp 5)."""
    assert MEL_LOW <= midi <= MEL_HIGH, midi
    if midi % 12 in WHITE_KEYS:
        return mel_step(midi), "n"
    if prefer == "f" and mel_step(midi + 1) <= MEL_FLAT_STEP_MAX:
        return mel_step(midi + 1), "f"
    return mel_step(midi - 1), "s"


MEL_FLAT_STEP_MAX = 7  # E5: a flat is three rows taller than its note, and the display ends above A5
# At a tempo the left half of the page turns right after the click on this unit: the first beat at or after
# half way, so that the draw never sits between a note and a click. The right half turns after the click on unit 0.
MEL_TURN_UNIT = {"n": 4, "w": 4}
assert all(u % MEL_BEAT_UNITS == 0 and MEL_LAYOUTS[k]["units"] // 2 <= u < MEL_LAYOUTS[k]["units"] for k, u in MEL_TURN_UNIT.items())
MEL_DONE_MS = 4000  # the end of a tune stays up this long
MEL_GUARD_MS = 400  # as for the cards: a second Start this soon is ignored (not in practice)
MEL_NONE = "m_none.png"  # one clear px: a slot with no note in it, where taking the element away would cost a request


def mel_shape(step, acc):
    ledger = ledger_lines(step) > 0
    assert not (acc == "f" and (ledger or step > MEL_FLAT_STEP_MAX)) and not (acc == "s" and step > ACC_STEP_MAX)
    return {"n": "n", "s": "s", "f": "f"}[acc] + ("l" if ledger else "")


def mel_put(canvas, shape, state, x, row):
    head, ledger = MEL_STATES[state]
    for (dx, dy), part in mel_cells(shape).items():
        assert 0 <= x + dx < W and 0 <= row + dy < H, f"{shape} at x {x}, row {row}: a px off the display"
        canvas.plot(x + dx, row + dy, ledger if part == "l" else head)


# ------------------------------------------------------------------------------------------- the text of a tune
#
#   3/4 G4/4 | C5/2 Eb/8 D | C/4 Ab4 Bb | G/2.
#
# Tokens are separated by spaces, commas or bar lines. The same format holds the built-in tunes and the tune the
# player types into the settings, and one parser reads both.
#   note    letter A-G, then # or b, then the octave (4 is the one from middle C), then /value: 1 2 4 8 16 for a whole,
#           half, quarter, eighth, sixteenth note, and a dot for half as long again. Octave and value may be left
#           out: they stay as they were (at first: octave 4, a quarter note). Capitals or not.
#   wait    - (or _ or R) with a /value: a rest or a tie. Nothing is drawn for it: the gap to the next note grows.
#   meter   3/4, 4/4, 6/8 ... before the first note: how long a bar, and so a page, is. 4/4 if left out.
#   |       the first one says the notes before it are a pickup, and lines the bars up with the pages. More are fine.
# Anything else is skipped and reported.

MEL_VALUES = {1: 16, 2: 8, 4: 4, 8: 2, 16: 1}  # a note value in sixteenths
MEL_NOTE = re.compile(r"^([A-Ga-g])([#bB]?)(\d?)(?:/(\d+)(\.?))?$")
MEL_WAIT = re.compile(r"^[-_Rr](?:/(\d+)(\.?))?$")
MEL_METER = re.compile(r"^(\d+)/(\d+)$")


def mel_length(value, dot, before):
    """A /value as sixteenths: the one before if there is none, None if it is no note value."""
    if value is None:
        return before
    if int(value) not in MEL_VALUES:
        return None
    length = MEL_VALUES[int(value)] * (3 if dot else 2)
    return None if length % 2 else length // 2


def mel_parse(text):
    """The text of a tune as onsets and keys, with what was skipped. All times in sixteenths."""
    octave, length, time = 4, 4, 0
    meter, pickup, notes, bad = (4, 4), None, [], []
    for token in text.replace("|", " | ").replace(",", " ").replace(";", " ").split():
        note, wait, sig = MEL_NOTE.match(token), MEL_WAIT.match(token), MEL_METER.match(token)
        if token == "|":
            if pickup is None:
                pickup = time if notes else 0
        elif sig and not notes and int(sig[2]) in MEL_VALUES and int(sig[1]) > 0:
            meter = (int(sig[1]), int(sig[2]))
        elif note or wait:
            new = mel_length(note[4] if note else wait[1], bool(note[5] if note else wait[2]), length)
            if new is None:
                bad.append(token)
                continue
            length = new
            if note:
                if note[3]:
                    octave = int(note[3])
                acc = {"#": "s", "b": "f", "B": "f", "": "n"}[note[2]]
                notes.append({"at": time, "midi": midi_of(note[1].upper(), octave, acc), "prefer": acc})
            time += length
        else:
            bad.append(token)
    return {"meter": meter, "pickup": pickup or 0, "notes": notes, "end": time, "bad": bad}


def mel_fit(midis):
    """Moves a tune by whole octaves so that as much as possible is on the staff, then brings each note still
    off it back by octaves. Returns the octaves moved and the keys."""
    def off(k):
        return sum(1 for m in midis if not MEL_LOW <= m + 12 * k <= MEL_HIGH)
    shift = min(range(-5, 6), key=lambda k: (off(k), abs(k), k))
    out = []
    for m in midis:
        m += 12 * shift
        while m < MEL_LOW:
            m += 12
        while m > MEL_HIGH:
            m -= 12
        out.append(m)
    return shift, out


def mel_tight(notes, units):
    """True if a sharp or a flat would touch the note before it at 7 px a unit: a note with a sign one unit after
    another note, on its own page or (for the first unit of the right half) on the page after."""
    taken = {(n["page"], n["unit"]) for n in notes}
    for n in notes:
        if n["acc"] != "n" and n["unit"] > 0:
            if (n["page"], n["unit"] - 1) in taken or (n["unit"] == units // 2 and (n["page"] + 1, n["unit"] - 1) in taken):
                return True
    return False


def mel_layout(text):
    """A tune's text as what the app shows: the layout, and every note with its page, unit, step, sign and picture."""
    parsed = mel_parse(text)
    raw = parsed["notes"][:MEL_MAX_NOTES]
    out = {"bad": parsed["bad"], "dropped": len(parsed["notes"]) - len(raw), "notes": [], "meter": "%d/%d" % parsed["meter"]}
    if not raw:
        return out | {"layout": None}
    # The unit: a sixteenth if anything starts or ends on an odd sixteenth, otherwise an eighth.
    sixteenth = any(n["at"] % 2 for n in raw) or parsed["end"] % 2 == 1 or parsed["pickup"] % 2 == 1
    per = 1 if sixteenth else 2
    bar = parsed["meter"][0] * 16 // parsed["meter"][1] // per
    units = 6 if bar % 3 == 0 else 8
    pickup = parsed["pickup"] // per if 0 < parsed["pickup"] // per < bar else 0
    shift, midis = mel_fit([n["midi"] for n in raw])

    def place(units):
        lead = (units - pickup % units) % units
        notes = []
        for n, midi in zip(raw, midis):
            at = n["at"] // per + lead
            step, acc = mel_place(midi, n["prefer"] if n["prefer"] != "n" else "s")
            notes.append({"at": at, "page": at // units, "unit": at % units, "midi": midi, "step": step, "acc": acc, "shape": mel_shape(step, acc)})
        return lead, notes

    lead, notes = place(units)
    fallback = units == 8 and mel_tight(notes, units)
    if fallback:
        units = 6
        lead, notes = place(units)
    layout = "w" if units == 6 else "n"
    px = MEL_LAYOUTS[layout]["px"]
    for n in notes:
        box = mel_box(n["shape"])
        n["x"], n["y"] = MEL_X0 + px * n["unit"] + box["dx"], row_of(n["step"]) + box["dy"]
    end = parsed["end"] // per + lead
    return out | {
        "layout": layout, "units": units, "px": px, "unit": 16 if sixteenth else 8, "bar_units": bar, "pickup": pickup, "lead": lead, "shift": shift,
        "fallback": fallback, "notes": notes, "end": end, "pages": -(-end // units),
    }  # fmt: skip


def mel_spelled(n):
    letter, octave = pitch_at("treble", n["step"])
    return spelled(letter, octave, n["acc"])


def mel_write(tokens):
    """The shortest text of a list of (letter, acc, octave, sixteenths), None for a wait, '|' for a bar line: octave
    and value are written only when they change."""
    octave, length, out = 4, 4, []
    names = {v * (3 if dot else 2) // 2: f"/{k}{'.' if dot else ''}" for k, v in MEL_VALUES.items() for dot in (False, True) if (v * (3 if dot else 2)) % 2 == 0}
    for token in tokens:
        if token == "|" or isinstance(token, str):
            out.append(token)
            continue
        letter, acc, at_octave, sixteenths = token
        word = "-" if letter is None else letter + ACC_ASCII[acc] + (str(at_octave) if at_octave != octave else "")
        if letter is not None:
            octave = at_octave
        if sixteenths != length:
            word += names[sixteenths]
            length = sixteenths
        out.append(word)
    return " ".join(out)


# ------------------------------------------------------------------------------------------ what the app shows


def mel_show(tune, page, right, state_of, runner=None, fin=False):
    """The front display of a tune. The right half shows `page`; the left half shows `page` too, and the page
    after it once the cursor (the note to play, or the runner) is in the right half."""
    canvas = fin_frame(MEL_FIN_FRAMES - 1) if fin else mel_staff()
    if runner is not None:
        canvas.box(runner, MEL_RUN_ROW, MEL_RUN_W, 1, AMBER)
    half = tune["units"] // 2
    for i, n in enumerate(tune["notes"]):
        left = n["unit"] < half
        if n["page"] == (page + 1 if right and left else page):
            mel_put(canvas, n["shape"], state_of(i, n, left), MEL_X0 + tune["px"] * n["unit"], row_of(n["step"]))
    return canvas


def mel_practice(tune, cur):
    """Practice: one bar at a time, as on paper. The note to play is amber, the ones played are dim blue, the
    rest ivory. (Only at a tempo does the page turn in halves.)"""
    n = tune["notes"][cur]
    return mel_show(tune, n["page"], False, lambda i, _n, _left: "done" if i < cur else "now" if i == cur else "next")


def mel_tempo(tune, page, bpm, k, count=False):
    """At a tempo, frame k of a page: every note ivory, the runner under the beat. In the count-in (the pass
    before a page is played) the page is dim; its left half turns ivory when the runner is half way."""
    frames = mel_frames(tune["layout"], bpm)
    right = k * tune["units"] >= MEL_TURN_UNIT[tune["layout"]] * frames
    if count:
        return mel_show(tune, page, False, lambda _i, _n, left: "next" if left and right else "done", runner=run_x(tune["layout"], bpm, k))
    return mel_show(tune, page, right, lambda _i, _n, _left: "next", runner=run_x(tune["layout"], bpm, k))


def mel_done(tune):
    last = tune["notes"][-1]
    return mel_show(tune, last["page"], False, lambda _i, _n, _left: "done", fin=True)


def mel_page(tune, page):
    """A whole page as it is on paper: both halves of one bar, nothing played yet."""
    return mel_show(tune, page, False, lambda _i, _n, _left: "next")


def check_tune_pictures(name, tune):
    """No picture leaves the display, and no two pictures that are ever shown together share a px: a whole page,
    and a page with the units before a cut already showing the page after. The cut is half way; in the wide
    layout also after each beat, for the turn in three parts that DESIGN.md section 24 keeps in reserve."""
    half = tune["units"] // 2
    for page in range(tune["pages"]):
        for cut in [0, half] + ([2, 4] if tune["units"] == 6 else []):
            seen = {}
            for i, n in enumerate(tune["notes"]):
                if n["page"] != (page + 1 if n["unit"] < cut else page):
                    continue
                box = mel_box(n["shape"])
                assert 0 <= n["x"] and n["x"] + box["w"] <= W and 0 <= n["y"] and n["y"] + box["h"] <= H, (name, i)
                for dx, dy in mel_cells(n["shape"]):
                    at = (MEL_X0 + tune["px"] * n["unit"] + dx, row_of(n["step"]) + dy)
                    assert at not in seen, f"{name}: notes {seen.get(at)} and {i} share px {at}"
                    seen[at] = i


# ---------------------------------------------------------------------------- the back display in melody mode
#
# In practice the back shows two pages side by side, as an open book: bars 1 and 2, then 3 and 4. Same px a unit
# as the front, but a staff with lines four px apart, so a step is two px and a head is five rows tall.

MB_STAFF = (137, 34)  # the staff picture; it goes at x 0, y 11
MB_AT = (0, 11)
MB_GAP = 4
MB_BOTTOM = 24  # the row of the bottom line in the picture: y 35 on the display; the lines are at y 35, 31, 27, 23, 19
MB_X0 = 14  # the head of the left page's first unit
MB_GUTTER = 7  # px between the two pages
MB_CLEF_X = 4
MB_HEAD = (".###.", "#####", "#####", "#####", ".###.")
MB_SHARP = ("#.#", "#.#", "###", "#.#", "###", "#.#", "#.#")  # rows -3..+3
MB_FLAT = ("#..", "#..", "#..", "#..", "##.", "#.#", "##.")  # rows -5..+1: the bowl is on the note
MB_INK, MB_LEDGER = 255, 187
MB_TREBLE = (
    [(-0.62, -1.02), (-0.42, -1.5), (0.1, -1.45), (0.3, -0.9), (0.2, 0.6), (0.02, 2.4), (-0.12, 3.9), (0.02, 4.75), (0.42, 5.3), (0.74, 4.85), (0.66, 4.1),
     (0.1, 3.2), (-0.62, 2.35), (-0.98, 1.4), (-0.72, 0.42), (0.0, 0.02), (0.72, 0.38), (0.98, 1.05), (0.66, 1.72), (0.08, 1.88), (-0.36, 1.5), (-0.4, 1.02), (-0.1, 0.72)],
    [0.1, 0.08, 0.07, 0.07, 0.07, 0.07, 0.07, 0.08, 0.1, 0.16, 0.2, 0.2, 0.17, 0.12, 0.1, 0.11, 0.17, 0.2, 0.16, 0.1, 0.08, 0.08, 0.07],
)  # fmt: skip


def mb_cells(shape):
    """A back note picture relative to the head's first column and the note's y: {(dx, dy): gray}."""
    out = {}
    ledger = shape.endswith("l")
    if ledger:
        out[(-1, 0)] = out[(HEAD_W, 0)] = MB_LEDGER
    marks, top = {"s": (MB_SHARP, -3), "f": (MB_FLAT, -5)}.get(shape[0], ((), 0))
    left = -5 if ledger else -4
    for dy, row in enumerate(marks):
        for i, mark in enumerate(row):
            if mark == "#":
                out[(left + i, top + dy)] = MB_INK
    for dy, row in enumerate(MB_HEAD):
        for i, mark in enumerate(row):
            if mark == "#":
                out[(i, dy - 2)] = MB_INK
    return out


def mb_box(shape):
    cells = mb_cells(shape)
    xs, ys = [x for x, _ in cells], [y for _, y in cells]
    return {"dx": min(xs), "dy": min(ys), "w": max(xs) - min(xs) + 1, "h": max(ys) - min(ys) + 1}


def mb_picture(shape):
    box = mb_box(shape)
    im = Image.new("LA", (box["w"], box["h"]), (0, 0))
    for (dx, dy), gray in mb_cells(shape).items():
        im.putpixel((dx - box["dx"], dy - box["dy"]), (gray, 255))
    return im


def mb_divider(layout):
    """The x of the line between the two pages."""
    lay = MEL_LAYOUTS[layout]
    return MB_X0 + lay["units"] * lay["px"]


def mb_at(tune, n):
    """Where a note's picture goes on the back display: the top-left corner."""
    lay = MEL_LAYOUTS[tune["layout"]]
    box = mb_box(n["shape"])
    x = MB_X0 + lay["px"] * n["unit"] + (lay["units"] * lay["px"] + MB_GUTTER) * (n["page"] % 2)
    return x + box["dx"], MB_AT[1] + MB_BOTTOM - MB_GAP // 2 * n["step"] + box["dy"]


def back_staff_melody(layout):
    """The staff of the back display in melody mode: 137x34, a small treble clef, and a line between the pages."""
    pen = Pen(MB_STAFF, MB_CLEF_X, MB_BOTTOM, gap=MB_GAP)
    points, widths = MB_TREBLE
    pen.dot(-0.62, -1.02, 0.3)
    pen.stroke(points, [w * 1.7 + 0.03 for w in widths])
    im = Image.new("LA", MB_STAFF, (0, 0))
    for i in range(5):
        for x in range(MB_STAFF[0]):
            im.putpixel((x, MB_BOTTOM - MB_GAP * i), (BACK_LINE_GRAY, 255))
    for y in range(MB_BOTTOM - 4 * MB_GAP, MB_BOTTOM + 1):
        im.putpixel((mb_divider(layout), y), (BACK_LINE_GRAY, 255))
    sign = pen.gray()
    im.paste(sign, (0, 0), sign.getchannel("A"))
    return im


# The advances of the firmware's small font (busy-lib's font map): capitals 5 and digits 4 unless listed. Its
# glyphs are five rows tall, on rows y + 2 .. y + 6 of a text element.
SMALL_ADVANCE = {" ": 2, "I": 2, "J": 4, "L": 4, "M": 6, "T": 4, "V": 4, "W": 6, "X": 4, "Y": 4, "Z": 4, "1": 3, "/": 3, ":": 2, ".": 2, ",": 2, "-": 3, "#": 6, "'": 2, "+": 4, "b": 4, "?": 4}  # fmt: skip


def small_advance(letter):
    return SMALL_ADVANCE.get(letter, 4 if letter.isdigit() else 5)


def small_width(text):
    """The px a text takes in the firmware's small font, from its first lit column to its last."""
    return sum(small_advance(letter) for letter in text) - 1


def small(canvas, text, x, y, color, align="left"):
    """Stands in for the firmware's `small` font: 3x5 glyphs at the real advances, on rows y+2..y+6."""
    if align == "right":
        x -= small_width(text) - 1
    elif align == "mid":
        x -= small_width(text) // 2
    for letter in text:
        for dy, row in enumerate(TINY.get(letter, TINY["?"]).split()):
            for dx, mark in enumerate(row):
                if mark == "#":
                    canvas.plot(x + dx, y + 2 + dy, color)
        x += small_advance(letter)
    return x


# Where the code draws on the front display between tunes.
MEL_READY = {
    "title": {"id": "mt", "font": "small", "x": 36, "y": -1, "align": "top_mid"},  # rows 1..5
    "tempo": {"id": "mv", "font": "bold", "x": 0, "y": 6, "align": "top_left"},  # rows 8..14
    "unit": {"id": "ml", "font": "tiny", "text": "BPM", "y": 10, "align": "top_left"},  # rows 11..14, a px after the number
    "number": {"id": "mn", "font": "tiny", "x": 71, "y": 10, "align": "top_right"},  # rows 11..14
}
MEL_TAP_WORD = "TAP"


def mel_ready(title, tempo, number, count, wheel="tune"):
    """Between tunes: the tune's name, the tempo and the tune's number. What the wheel changes is ivory."""
    canvas = Bitmap()
    small(canvas, title, MEL_READY["title"]["x"], MEL_READY["title"]["y"], IVORY if wheel == "tune" else STAFF, align="mid")
    end = bold(canvas, MEL_TAP_WORD if tempo == MEL_TAP else str(tempo), MEL_READY["tempo"]["x"], MEL_READY["tempo"]["y"], IVORY if wheel == "tempo" else STAFF)
    if tempo != MEL_TAP:
        tiny(canvas, "BPM", end + 1, MEL_READY["unit"]["y"] + 1, STAFF)
    tiny(canvas, f"{number}/{count}", MEL_READY["number"]["x"], MEL_READY["number"]["y"] + 1, STAFF, right=True)
    return canvas


# Where the code draws on the back display in melody mode (x 0..136).
MEL_BACK = {
    "title": {"id": "b_t", "font": "small", "x": 0, "y": 0},  # the tune
    "count": {"id": "b_c", "font": "small", "x": 136, "y": 0, "align": "top_right"},  # NOTE 12/62, BAR 3/16
    "staff": {"id": "b_staff", "x": MB_AT[0], "y": MB_AT[1]},
    "page_y": 47,  # the two page numbers, small, each centered under its page
    "answer": {"id": "b_n", "font": "bold", "x": 0, "y": 54},  # the note just left: E4
    "other": {"id": "b_o", "font": "small", "x": 30, "y": 58},  # its other name: MI
    "hint": {"id": "b_h", "font": "small", "x": 0, "y": 70},
    "lines_y": [12, 21, 30, 39, 48, 57, 66],
    # At a tempo and at the end of a tune: words only.
    "big": {"id": "b_n", "font": "bold", "x": 0, "y": 14},  # 100 BPM, FINE
    "text_lines_y": [34, 46, 55, 64],  # b_l1..b_l4
}


def back_canvas():
    return Image.new("L", (160, 80), 0)


def back_put(base, im, x, y):
    base.paste(im.getchannel("L"), (x, y), im.getchannel("A"))


def back_words(base, words, x, y, gray=255, font="small", align="left"):
    canvas = Bitmap(160, 80)
    color = (gray, gray, gray, 255)
    if font == "bold":
        bold(canvas, words, x, y, color, align=align)
    else:
        small(canvas, words, x, y, color, align=align)
    for at in canvas.lit:
        base.putpixel(at, gray)


def mel_back_ready(lines, title=NAME):
    shot = back_canvas()
    back_words(shot, title, 0, 0, 255, "bold")
    for y, (words, gray) in zip(MEL_BACK["lines_y"], lines):
        assert small_width(words) <= 137, f"{words!r} is {small_width(words)} px wide"
        back_words(shot, words, 0, y, gray)
    return shot


def mel_back_practice(tune, pictures, cur, title, answer=None, other=None, hint="START NEXT  OK BAR AGAIN"):
    """Practice: the open book. The spread is the pair of pages the note to play is in."""
    shot = back_canvas()
    n = tune["notes"][cur]
    spread = n["page"] // 2 * 2
    back_words(shot, title, 0, 0, 255)
    back_words(shot, f"NOTE {cur + 1}/{len(tune['notes'])}", 136, 0, 170, align="right")
    back_put(shot, pictures[f"back_staff_m{tune['layout']}.png"], *MB_AT)
    for m in tune["notes"]:
        if m["page"] in (spread, spread + 1):
            x, y = mb_at(tune, m)
            box = mb_box(m["shape"])
            assert 0 <= x and x + box["w"] <= 137 and MB_AT[1] <= y and y + box["h"] <= MB_AT[1] + MB_STAFF[1], (title, m)
            back_put(shot, pictures[f"bm_{m['shape']}.png"], x, y)
    lay = MEL_LAYOUTS[tune["layout"]]
    for side in (0, 1):
        if spread + side < tune["pages"]:
            x = MB_X0 + (lay["units"] * lay["px"] + MB_GUTTER) * side + lay["units"] * lay["px"] // 2 - 4
            back_words(shot, str(spread + side + 1), x, MEL_BACK["page_y"], 255 if spread + side == n["page"] else 119, align="mid")
    if answer:
        back_words(shot, answer, MEL_BACK["answer"]["x"], MEL_BACK["answer"]["y"], 255, "bold")
        back_words(shot, other, MEL_BACK["other"]["x"], MEL_BACK["other"]["y"], 170)
    back_words(shot, hint, 0, MEL_BACK["hint"]["y"], 119)
    return shot


def mel_back_text(title, count, big, lines):
    """At a tempo, and at the end of a tune: words only."""
    shot = back_canvas()
    back_words(shot, title, 0, 0, 255)
    back_words(shot, count, 136, 0, 170, align="right")
    back_words(shot, big, MEL_BACK["big"]["x"], MEL_BACK["big"]["y"], 255, "bold")
    for y, (words, gray) in zip(MEL_BACK["text_lines_y"], lines):
        assert small_width(words) <= 137, words
        back_words(shot, words, 0, y, gray)
    return shot


def back_sheet(screens, target, scale=4):
    """Labeled back displays, enlarged, and the same at the display's own size."""
    step = 160 * scale + 12
    lines = -(-len(screens) // 2)
    board = Image.new("RGB", (2 * step, lines * (80 * scale + 24)), SHEET_GROUND)
    for i, (label, im) in enumerate(screens):
        line, column = divmod(i, 2)
        caption(board, label, column * step + 2, line * (80 * scale + 24) + 3)
        big = im.resize((160 * scale, 80 * scale), Image.NEAREST).convert("RGB")
        for y in range(big.height):  # the firmware's status icons cover the right of the display
            for x in range(137 * scale, big.width):
                if (x + y) % 4 == 0:
                    big.putpixel((x, y), (70, 40, 40))
        board.paste(big, (column * step, line * (80 * scale + 24) + 14))
    board.save(target)
    small_board = Image.new("RGB", (2 * 164, lines * 84), SHEET_GROUND)
    for i, (_, im) in enumerate(screens):
        line, column = divmod(i, 2)
        small_board.paste(im.convert("RGB"), (column * 164 + 2, line * 84 + 2))
    small_board.resize((small_board.width * 2, small_board.height * 2), Image.BILINEAR).save(target.with_name(target.stem + "-2x.png"))


# ---------------------------------------------------------------------------------------------------- the tunes
#
# Every tune is my own plain melody line of a work in the public domain, written out bar by bar with every octave
# and note value spelled out. `ref` is the same melody the way its source prints it, copied note for note from the
# file named in the comment (ornaments, slurs and bar lines taken out): LilyPond note names (c' is middle C,
# is = sharp, es = flat, r a rest, ~ a tie), as (relative-to pitch or None for absolute octaves, notes, times
# played). `moved` (semitones) and `stretch` (how many times longer our note values are) say how ours differs, and
# `check_tunes` compares the two note by note. A wait (-) is a rest or a tie: nothing is drawn for it, the gap to
# the next note grows. The order is the wheel's: easy first.

TUNES = [
    {
        "id": "twinkle", "title": "TWINKLE TWINKLE", "by": "FRENCH TUNE, 1761", "key": "C major", "meter": "4/4", "tempo": 100,
        # Source: "Ah! vous dirai-je, maman", French melody, first printed in 1761; notes as in the score of en.wikipedia "Twinkle, Twinkle, Little Star".
        "source": "\"Ah! vous dirai-je, maman\", French melody, first printed in 1761 (the tune of Twinkle, Twinkle, Little Star)",
        "pickup": "",
        "bars": [
            "C4/4 C4/4 G4/4 G4/4", "A4/4 A4/4 G4/2", "F4/4 F4/4 E4/4 E4/4", "D4/4 D4/4 C4/2",
            "G4/4 G4/4 F4/4 F4/4", "E4/4 E4/4 D4/2", "G4/4 G4/4 F4/4 F4/4", "E4/4 E4/4 D4/2",
            "C4/4 C4/4 G4/4 G4/4", "A4/4 A4/4 G4/2", "F4/4 F4/4 E4/4 E4/4", "D4/4 D4/4 C4/2",
        ],
        "ref": [("c'", "c4 c4 g'4 g4 a4 a4 g2 f4 f4 e4 e4 d4 d4 c2 g'4 g4 f4 f4 e4 e4 d2 g4 g4 f4 f4 e4 e4 d2 c4 c4 g'4 g4 a4 a4 g2 f4 f4 e4 e4 d4 d4 c2", 1)],
        "moved": 0, "stretch": 1, "changes": "",
    },
    {
        "id": "frere", "title": "FRERE JACQUES", "by": "FRENCH ROUND", "key": "G major", "meter": "4/4", "tempo": 100,
        # Source: "Frere Jacques", French round, 18th century (in print by about 1780); notes as in the score of en.wikipedia "Frere Jacques" (F major).
        "source": "\"Frere Jacques\", French round of the 18th century",
        "pickup": "",
        "bars": [
            "G4/4 A4/4 B4/4 G4/4", "G4/4 A4/4 B4/4 G4/4", "B4/4 C5/4 D5/2", "B4/4 C5/4 D5/2",
            "D5/8 E5/8 D5/8 C5/8 B4/4 G4/4", "D5/8 E5/8 D5/8 C5/8 B4/4 G4/4", "G4/4 D4/4 G4/2", "G4/4 D4/4 G4/2",
        ],
        "ref": [("c'", "f4 g a f", 2), ("c''", "a4 bes c2", 2), ("c''", "c8 d c bes a4 f", 2), ("c'", "f4 c f2", 2)],
        "moved": 2, "stretch": 1, "changes": "",
    },
    {
        "id": "ode", "title": "ODE TO JOY", "by": "BEETHOVEN, 1824", "key": "G major", "meter": "4/4", "tempo": 125,
        # Source: Ludwig van Beethoven, Symphony No. 9 in D minor, Op. 125 (1824), finale, the theme as the voices sing it; notes as in the score of de.wikipedia "An die Freude" (D major).
        "source": "Ludwig van Beethoven, Symphony No. 9, Op. 125 (1824): the theme of the finale, as it is sung",
        "pickup": "",
        "bars": [
            "B4/4 B4/4 C5/4 D5/4", "D5/4 C5/4 B4/4 A4/4", "G4/4 G4/4 A4/4 B4/4", "B4/4. A4/8 A4/2",
            "B4/4 B4/4 C5/4 D5/4", "D5/4 C5/4 B4/4 A4/4", "G4/4 G4/4 A4/4 B4/4", "A4/4. G4/8 G4/2",
            "A4/4 A4/4 B4/4 G4/4", "A4/4 B4/8 C5/8 B4/4 G4/4", "A4/4 B4/8 C5/8 B4/4 A4/4", "G4/4 A4/4 D4/4 B4/4",
            "-/4 B4/4 C5/4 D5/4", "D5/4 C5/4 B4/4 A4/4", "G4/4 G4/4 A4/4 B4/4", "A4/4. G4/8 G4/2",
        ],
        "ref": [("c'", "fis4 fis g a a g fis e d d e fis fis4. e8 e2 fis4 fis g a a g fis e d d e fis e4. d8 d2 e4 e fis d e fis8 g fis4 d e fis8 g fis4 e d e a, fis'~ fis4 fis g a a g fis e d d e fis e4. d8 d2", 1)],
        "moved": 5, "stretch": 1, "changes": "",
    },
    {
        "id": "jingle", "title": "JINGLE BELLS", "by": "TRADITIONAL", "key": "C major", "meter": "4/4", "tempo": 125,
        # Source: "Jingle Bells", traditional: the chorus as it is sung today, in print by 1898 (the song began as James Lord Pierpont's "The One Horse Open Sleigh", 1857, with another chorus melody); notes as in the LilyPond source of Wikimedia Commons "Jingle Bells refrain vector.svg" (G major, in eighths).
        "source": "\"Jingle Bells\", traditional: the chorus as it is sung today, in print by 1898",
        "pickup": "",
        "bars": [
            "E4/4 E4/4 E4/2", "E4/4 E4/4 E4/2", "E4/4 G4/4 C4/4. D4/8", "E4/2 -/2",
            "F4/4 F4/4 F4/4. F4/8", "F4/4 E4/4 E4/4 E4/8 E4/8", "E4/4 D4/4 D4/4 E4/4", "D4/2 G4/2",
            "E4/4 E4/4 E4/2", "E4/4 E4/4 E4/2", "E4/4 G4/4 C4/4. D4/8", "E4/2 -/2",
            "F4/4 F4/4 F4/4. F4/8", "F4/4 E4/4 E4/4 E4/8 E4/8", "G4/4 G4/4 F4/4 D4/4", "C4/2. -/4",
        ],
        "ref": [("c''", "b8 b b4 b8 b b4 b8 d g,8. a16 b4 r4 c8 c c8. c16 c8 b b b16 b b8 a a b a4 d b8 b b4 b8 b b4 b8 d g,8. a16 b4 r4 c8 c c8. c16 c8 b b b16 b d8 d c a g4. r8", 1)],
        "moved": -7, "stretch": 2, "changes": "",
    },
    {
        "id": "yankee", "title": "YANKEE DOODLE", "by": "TRADITIONAL", "key": "F major", "meter": "4/4", "tempo": 125,
        # Source: "Yankee Doodle", traditional, 18th century, the verse; notes from the ABC of thesession.org tune 10574 (G major, in eighths), written here as LilyPond.
        "source": "\"Yankee Doodle\", traditional, 18th century: the verse",
        "pickup": "",
        "bars": [
            "F4/4 F4/4 G4/4 A4/4", "F4/4 A4/4 G4/4 C4/4", "F4/4 F4/4 G4/4 A4/4", "F4/2 E4/2",
            "F4/4 F4/4 G4/4 A4/4", "Bb4/4 A4/4 G4/4 F4/4", "E4/4 C4/4 D4/4 E4/4", "F4/2 F4/2",
        ],
        "ref": [(None, "g'8 g' a' b' g' b' a' d' g' g' a' b' g'4 fis' g'8 g' a' b' c'' b' a' g' fis' d' e' fis' g'4 g'", 1)],
        "moved": -2, "stretch": 2, "changes": "",
    },
    {
        "id": "grace", "title": "AMAZING GRACE", "by": "NEW BRITAIN, 1829", "key": "G major", "meter": "3/4", "tempo": 75,
        # Source: "New Britain", American hymn tune, first printed in 1829 (the tune of Amazing Grace); notes from the ABC of openhymnal.org "Amazing Grace - New Britain" (E. O. Excell's setting, 1900), written here as LilyPond.
        "source": "\"New Britain\", American hymn tune, first printed in 1829 (the tune of Amazing Grace)",
        "pickup": "D4/4",
        "bars": [
            "G4/2 B4/8 G4/8", "B4/2 A4/4", "G4/2 E4/4", "D4/2 D4/4", "G4/2 B4/8 G4/8", "B4/2 A4/4", "D5/2.", "-/2 B4/4",
            "D5/4. B4/8 D5/8 B4/8", "G4/2 D4/4", "E4/4. G4/8 G4/8 E4/8", "D4/2 D4/4", "G4/2 B4/8 G4/8", "B4/2 A4/4", "G4/2.", "-/2",
        ],
        "ref": [(None, "d'4 g'2 b'8 g' b'2 a'4 g'2 e'4 d'2 d'4 g'2 b'8 g' b'2 a'4 d''2.~ d''2 b'4 d''4. b'8 d'' b' g'2 d'4 e'4. g'8 g' e' d'2 d'4 g'2 b'8 g' b'2 a'4 g'2.~ g'2", 1)],
        "moved": 0, "stretch": 1, "changes": "",
    },
    {
        "id": "canon", "title": "CANON IN D", "by": "PACHELBEL", "key": "D major", "meter": "4/4", "tempo": 50,
        # Source: Johann Pachelbel, Canon and Gigue in D major (about 1680), the first violin's first four bars; notes as in Mutopia "Canon per 3 Violini e Basso" (violin_common.ily).
        "source": "Johann Pachelbel, Canon in D major (about 1680): the first violin's first four bars",
        "pickup": "",
        "bars": ["F#5/4 E5/4 D5/4 C#5/4", "B4/4 A4/4 B4/4 C#5/4", "D5/4 C#5/4 B4/4 A4/4", "G4/4 F#4/4 G4/4 E4/4"],
        "ref": [("c''", "fis4 e d cis b a b cis d cis b a g fis g e", 1)],
        "moved": 0, "stretch": 1, "changes": "",
    },
    {
        "id": "greensleeves", "title": "GREENSLEEVES", "by": "ENGLISH, 16TH C.", "key": "A minor", "meter": "3/4", "tempo": 100,
        # Source: "Greensleeves", English, 16th century, the verse; notes as in the score of zh.wikipedia and hu.wikipedia "Greensleeves" (G Dorian, 6/8).
        "source": "\"Greensleeves\", English, 16th century: the verse",
        "pickup": "A4/4",
        "bars": [
            "C5/2 D5/4", "E5/4. F#5/8 E5/4", "D5/2 B4/4", "G4/4. A4/8 B4/4", "C5/2 A4/4", "A4/4. G#4/8 A4/4", "B4/2 G#4/4", "E4/2 A4/4",
            "C5/2 D5/4", "E5/4. F#5/8 E5/4", "D5/2 B4/4", "G4/4. A4/8 B4/4", "C5/4. B4/8 A4/4", "G#4/4. F#4/8 G#4/4", "A4/2.", "-/2.",
        ],
        "ref": [("c''", "g8 bes4 c8 d8. e16 d8 c4 a8 f8. g16 a8 bes4 g8 g8. fis16 g8 a4 fis8 d4 g8 bes4 c8 d8. e16 d8 c4 a8 f8. g16 a8 bes8. a16 g8 fis8. e16 fis8 g2.", 1)],
        "moved": 2, "stretch": 2, "changes": "",
    },
    {
        "id": "minuet", "title": "MINUET IN G", "by": "PETZOLD, 1725", "key": "G major", "meter": "3/4", "tempo": 100,
        # Source: Christian Petzold, Minuet in G major, BWV Anh. 114, from the Notebook for Anna Magdalena Bach (1725), bars 1 to 16; notes as in Mutopia "anna-magdalena-04.ly" (after the Bach-Gesellschaft edition), where bar 8 is a grace note B and a dotted half A: here B a quarter, A a half.
        "source": "Christian Petzold, Minuet in G major, BWV Anh. 114, from the Notebook for Anna Magdalena Bach (1725): bars 1 to 16",
        "pickup": "",
        "bars": [
            "D5/4 G4/8 A4/8 B4/8 C5/8", "D5/4 G4/4 G4/4", "E5/4 C5/8 D5/8 E5/8 F#5/8", "G5/4 G4/4 G4/4",
            "C5/4 D5/8 C5/8 B4/8 A4/8", "B4/4 C5/8 B4/8 A4/8 G4/8", "F#4/4 G4/8 A4/8 B4/8 G4/8", "B4/4 A4/2",
            "D5/4 G4/8 A4/8 B4/8 C5/8", "D5/4 G4/4 G4/4", "E5/4 C5/8 D5/8 E5/8 F#5/8", "G5/4 G4/4 G4/4",
            "C5/4 D5/8 C5/8 B4/8 A4/8", "B4/4 C5/8 B4/8 A4/8 G4/8", "A4/4 B4/8 A4/8 G4/8 F#4/8", "G4/2.",
        ],
        "ref": [("c''", "d4 g,8 a b c d4 g, g e' c8 d e fis g4 g, g c4 d8 c b a b4 c8 b a g fis4 g8 a b g b4 a2 d4 g,8 a b c d4 g, g e'4 c8 d e fis g4 g, g c4 d8 c b a b4 c8 b a g a4 b8 a g fis g2.", 1)],
        "moved": 0, "stretch": 1, "changes": "without the mordents; the grace note of bar 8 is played as a quarter, B, and the A after it as a half",
    },
    {
        "id": "elise", "title": "FUR ELISE", "by": "BEETHOVEN, 1810", "key": "A minor", "meter": "3/8", "tempo": 125,
        # Source: Ludwig van Beethoven, Bagatelle No. 25 in A minor, WoO 59, "Fuer Elise" (1810), the right hand up to the first ending; notes as in Mutopia "fur_Elise_WoO59.ly" (after Breitkopf & Haertel, 1888).
        "source": "Ludwig van Beethoven, Bagatelle in A minor, WoO 59, \"Fuer Elise\" (1810): the right hand up to the first ending",
        "pickup": "E5/16 D#5/16",
        "bars": [
            "E5/16 D#5/16 E5/16 B4/16 D5/16 C5/16", "A4/8 -/16 C4/16 E4/16 A4/16", "B4/8 -/16 E4/16 G#4/16 B4/16", "C5/8 -/16 E4/16 E5/16 D#5/16",
            "E5/16 D#5/16 E5/16 B4/16 D5/16 C5/16", "A4/8 -/16 C4/16 E4/16 A4/16", "B4/8 -/16 E4/16 C5/16 B4/16", "A4/4",
        ],
        "ref": [(None, "e''16 dis'' e'' dis'' e'' b' d'' c'' a'8 r16 c' e' a' b'8 r16 e' gis' b' c''8 r16 e' e'' dis'' e'' dis'' e'' b' d'' c'' a'8 r16 c' e' a' b'8 r16 e' c'' b' a'4", 1)],
        "moved": 0, "stretch": 1, "changes": "",
    },
]

MY_TUNE = {"id": "my", "title": "MY TUNE"}  # the tune typed into the settings; it comes after the built-in ones
MEL_TABLE_NOTE = re.compile(r"^([A-G])([#b]?)(\d)/(\d+)(\.?)$")
MEL_TABLE_WAIT = re.compile(r"^-/(\d+)(\.?)$")
LILY_NOTE = re.compile(r"^([a-g])(is|es|s)?([',]*)(\d*)(\.?)(~?)$")
LILY_REST = re.compile(r"^r(\d*)(\.?)$")


def lily(segments):
    """LilyPond notes as [(key, sixteenths)]. A segment is (relative-to pitch or None, notes, times played): with
    a pitch, each note is the one of its name nearest the note before (a fourth at most), then moved by ' and ,
    as in \\relative; without, octaves are absolute. A rest or a tied note makes the note before it longer, as
    a wait does in a tune's text."""
    out, length = [], 4
    for base, text, times in segments:
        part, tied = [], False
        before = None if base is None else diatonic(base[0].upper(), 3 + base.count("'") - base.count(","))
        for token in text.split():
            note, rest = LILY_NOTE.match(token), LILY_REST.match(token)
            assert note or rest, f"not a LilyPond note: {token}"
            value, dot = (note[4], note[5]) if note else (rest[1], rest[2])
            if value:
                length = mel_length(value, bool(dot), None)
                assert length, token
            if rest:
                assert part and not tied, "a rest follows a note"
                part[-1] = (part[-1][0], part[-1][1] + length)
                continue
            assert note[2] != "s" or note[1] in "ae", token
            marks = note[3].count("'") - note[3].count(",")
            if before is None:
                at = diatonic(note[1].upper(), 3 + marks)
            else:
                at = next(d for d in range(before - 3, before + 4) if d % 7 == LETTERS.index(note[1].upper())) + 7 * marks
                before = at
            key = midi_of(LETTERS[at % 7], at // 7, {"is": "s", "es": "f", "s": "f", None: "n"}[note[2]])
            if tied:
                assert key == part[-1][0], f"a tie to another pitch: {token}"
                part[-1] = (key, part[-1][1] + length)
            else:
                part.append((key, length))
            tied = bool(note[6])
        out += part * times
    return out


def tune_tokens(tune):
    """A tune's table as tokens for `mel_write`, with a check that every bar is as long as the meter says."""
    beats, value = (int(part) for part in tune["meter"].split("/"))
    bar = beats * 16 // value
    tokens = [] if tune["meter"] == "4/4" else [tune["meter"]]

    def read(words):
        found, total = [], 0
        for word in words.split():
            note, wait = MEL_TABLE_NOTE.match(word), MEL_TABLE_WAIT.match(word)
            assert note or wait, f"{tune['id']}: {word}"
            length = mel_length(note[4] if note else wait[1], bool(note[5] if note else wait[2]), None)
            assert length, f"{tune['id']}: {word}"
            found.append((note[1], {"#": "s", "b": "f", "": "n"}[note[2]], int(note[3]), length) if note else (None, "n", 0, length))
            total += length
        return found, total

    lead = 0
    if tune["pickup"]:
        found, lead = read(tune["pickup"])
        assert 0 < lead < bar, tune["id"]
        tokens += found + ["|"]
    for i, words in enumerate(tune["bars"]):
        found, total = read(words)
        last = i == len(tune["bars"]) - 1
        # Every bar is full. Only the last bar of a tune with a pickup may be short, by the pickup.
        assert total == bar or (last and lead and total == bar - lead), f"{tune['id']} bar {i + 1}: {total} sixteenths, not {bar}"
        tokens += found + ([] if last else ["|"])
    return tokens


def check_tunes():
    """Every built-in tune: its bars, its text, its reference, its place on the staff and its pictures."""
    built = []
    assert 8 <= len(TUNES) <= 12 and len({t["id"] for t in TUNES}) == len(TUNES)
    check_tune_facts()
    for tune in TUNES:
        tokens = tune_tokens(tune)
        text = mel_write(tokens)
        full = " ".join(([] if tune["meter"] == "4/4" else [tune["meter"]]) + ([tune["pickup"], "|"] if tune["pickup"] else []) + [" | ".join(tune["bars"])])
        laid = mel_layout(text)
        assert laid == mel_layout(full), f"{tune['id']}: the short text reads differently from the table"
        assert not laid["bad"] and not laid["dropped"] and laid["shift"] == 0 and not laid["fallback"], (tune["id"], laid["bad"], laid["shift"], laid["fallback"])
        assert laid["meter"] == tune["meter"] and laid["layout"] == ("w" if laid["bar_units"] % 3 == 0 else "n") and laid["units"] == laid["bar_units"], tune["id"]
        # The notes as written in the table are the notes shown: nothing was respelled or moved.
        table = [t for t in tokens if not isinstance(t, str) and t[0] is not None]
        assert [mel_spelled(n) for n in laid["notes"]] == [spelled(letter, octave, acc) for letter, acc, octave, _ in table], tune["id"]
        assert all(MEL_LOW <= n["midi"] <= MEL_HIGH for n in laid["notes"])
        # Against the source: the same keys moved by `moved` semitones, the same lengths times `stretch`.
        per = 16 // laid["unit"]
        ours = [(n["midi"], (after - n["at"]) * per) for n, after in zip(laid["notes"], [m["at"] for m in laid["notes"][1:]] + [laid["end"]])]
        theirs = [(key + tune["moved"], length * tune["stretch"]) for key, length in lily(tune["ref"])]
        assert len(ours) == len(theirs), f"{tune['id']}: {len(ours)} notes, the reference has {len(theirs)}"
        for i, (a, b) in enumerate(zip(ours, theirs)):
            assert a == b, f"{tune['id']} note {i + 1}: {a} is not the reference's {b}"
        check_tune_pictures(tune["id"], laid)
        # The last notes of a built-in tune stay clear of the final barline (a tune of the player's may touch it).
        assert max(n["x"] + mel_box(n["shape"])["w"] for n in laid["notes"] if n["page"] == laid["notes"][-1]["page"]) < MEL_FIN_THIN_X, tune["id"]
        assert small_width(tune["title"]) <= W and len(text) <= 400, tune["id"]
        assert small_width(f"{len(TUNES) + 1}/{len(TUNES) + 1}  {tune['title']}") <= 137 and small_width(f"{tune['by']}  {len(laid['notes'])} NOTES") <= 137, tune["id"]
        built.append(tune | {"text": text, "laid": laid})
    return built


# A second reading of published scores (Mutopia, the Wikipedia scores, Open Hymnal, The Session), made apart
# from the references above: the bars it corrected, and the ones where versions differ. (tune, bar, notes)
TUNE_FACTS = [
    ("ode", 12, "G4/4 A4/4 D4/4 B4/4"),  # 1, 2, low 5, 3: the 3 comes a beat early ...
    ("ode", 13, "-/4 B4/4 C5/4 D5/4"),  # ... and is tied over the bar line
    ("jingle", 4, "E4/2 -/2"),  # the long notes: a half and a rest
    ("jingle", 12, "E4/2 -/2"),
    ("jingle", 16, "C4/2. -/4"),
    ("yankee", 4, "F4/2 E4/2"),
    ("yankee", 6, "Bb4/4 A4/4 G4/4 F4/4"),
    ("yankee", 8, "F4/2 F4/2"),
    ("grace", 15, "G4/2."),
    ("grace", 16, "-/2"),  # the last G is held: tied into a bar of two beats (the third is the pickup's)
    ("canon", 4, "G4/4 F#4/4 G4/4 E4/4"),
    ("greensleeves", 2, "E5/4. F#5/8 E5/4"),  # F sharp, as in the zh and hu Wikipedia scores (some versions have F)
    ("greensleeves", 10, "E5/4. F#5/8 E5/4"),
    ("greensleeves", 15, "A4/2."),
    ("greensleeves", 16, "-/2."),  # the last A is held for two bars
    ("minuet", 8, "B4/4 A4/2"),  # the grace note played as a quarter
    ("minuet", 16, "G4/2."),
    ("elise", 2, "A4/8 -/16 C4/16 E4/16 A4/16"),
    ("elise", 7, "B4/8 -/16 E4/16 C5/16 B4/16"),
    ("elise", 8, "A4/4"),
]
TUNE_BARS = {"twinkle": 12, "frere": 8, "ode": 16, "jingle": 16, "yankee": 8, "grace": 16, "canon": 4, "greensleeves": 16, "minuet": 16, "elise": 8}
TUNE_PICKUPS = {"grace": "D4/4", "greensleeves": "A4/4", "elise": "E5/16 D#5/16"}


def check_tune_facts():
    by_id = {t["id"]: t for t in TUNES}
    assert {t: len(by_id[t]["bars"]) for t in by_id} == TUNE_BARS
    assert {t: by_id[t]["pickup"] for t in by_id if by_id[t]["pickup"]} == TUNE_PICKUPS
    for tune, bar, notes in TUNE_FACTS:
        assert by_id[tune]["bars"][bar - 1] == notes, f"{tune} bar {bar}: {by_id[tune]['bars'][bar - 1]!r}, not {notes!r}"
    assert by_id["jingle"]["by"] == "TRADITIONAL"  # today's chorus is not the one of 1857


# What the parser does with a player's text: the cases DESIGN.md describes, with what must come out. The same
# rows are in songs.json for the code's own test.
MEL_TESTS = [
    ("the format's example", "G4/8 C5/4 Eb5/8 D5/2"),
    ("octave and value stay until changed; capitals or not", "c4/4 e g c5/2 B4/4 a"),
    ("a pickup and three beats a bar", "3/4 G4/4 | C5/2 Eb/8 D | C/4 Ab4 Bb | G/2."),
    ("waits: a rest in front, a rest inside, a tie", "-/4 C5/4 -/2 E/4 | D/1 | -/2 G4"),
    ("sixteenths make the unit a sixteenth", "E5/16 D# E D# E B4 D5 C A4/8."),
    ("a sign right after a short note: three beats a page", "C4/8 Eb F Gb G/2"),
    ("skipped: no such note, no such value, a dotted sixteenth, a word", "C4/4 H4 E/3 G/16. play D"),
    ("too low: the whole tune goes up an octave", "C3/4 E3 G3 C4 E4"),
    ("too wide: the tune stays, single notes are brought back", "C4/4 G5 C6 D3"),
    ("other names of the keys", "E#4/4 Cb5 Gb5 Ab5 B#4 Fb4 A#4 Db4"),
    ("commas and bar lines", "C4/4,D,E|F|G/2"),
    ("nothing", ""),
    ("no notes", "hello 4/4 |"),
]


def tune_rows(laid):
    """A laid-out tune's notes as rows for songs.json."""
    return [[n["at"], mel_spelled(n), n["midi"], n["step"], n["acc"], n["shape"], n["page"], n["unit"], n["x"], n["y"]] for n in laid["notes"]]


NOTE_COLUMNS = ["at", "name", "midi", "step", "acc", "shape", "page", "unit", "x", "y"]


def songs_data(built, sizes, rows):
    """tools/songs.json: the tunes, the format, the layout and the tests, for the code."""
    tests = []
    for what, text in MEL_TESTS:
        laid = mel_layout(text)
        row = {"what": what, "text": text, "bad": laid["bad"]}
        if laid["layout"]:
            row |= {k: laid[k] for k in ("layout", "units", "unit", "pickup", "lead", "shift", "fallback", "end", "pages")}
            row["notes"] = [[n["at"], mel_spelled(n), n["page"], n["unit"], n["shape"], n["x"], n["y"]] for n in laid["notes"]]
        else:
            row["layout"] = None
        tests.append(row)
    return {
        "about": "Prima Vista, tunes: made by tools/make_art.py, which checks every tune against its source. DESIGN.md sections 15 to 24.",
        "format": {
            "note": "letter A-G, then # or b, then the octave (4 from middle C), then /value; octave and value stay until changed (first: 4 and /4)",
            "values": {str(k): v for k, v in MEL_VALUES.items()},
            "values_are": "sixteenths; a dot after the value makes it half as long again",
            "wait": "- (or _ or R) with a /value: a rest or a tie; the gap to the next note grows",
            "meter": "3/4, 4/4, 6/8 ... before the first note; 4/4 if left out",
            "bar": "| : the first one ends the pickup; the others are ignored",
            "separators": "space, comma, semicolon, |",
            "skipped": "any other token; it takes no time",
            "low": MEL_LOW, "high": MEL_HIGH, "max_notes": MEL_MAX_NOTES, "flat_step_max": MEL_FLAT_STEP_MAX, "sharp_step_max": ACC_STEP_MAX,
        },
        "layout": {
            "x0": MEL_X0, "row": "11 - step", "x": "x0 + px * unit + dx", "y": "11 - step + dy", "beat_units": MEL_BEAT_UNITS,
            "layouts": MEL_LAYOUTS,
            "pictures": {shape: mel_box(shape) | {"states": {state: f"images/m_{shape}_{state}.png" for state in MEL_STATES}} for shape in MEL_SHAPES},
            "slot_ids": [f"h{i}" for i in range(8)], "z_index": 2, "empty_slot": f"images/{MEL_NONE}",
            "runner": {"row": MEL_RUN_ROW, "width": MEL_RUN_W, "x": "x0 + px * units * frame / frames"},
            "fin": {"thin_x": MEL_FIN_THIN_X, "thick_x": MEL_FIN_THICK_X},
        },
        "anim": {
            "path": "animations/melody.anim", "bytes": sizes["melody"], "x": 0, "y": 0, "z_index": 1, "ids": ["m0", "m1"],
            "staff": "staff", "fin": "fin", "runner": "<layout><bpm>, looped", "sections": rows,
        },
        "tempos": {
            "wheel": [MEL_TAP, *MEL_TEMPOS], "tap": MEL_TAP, "tap_word": MEL_TAP_WORD, "default": MEL_TAP,
            "unit_ms": {str(bpm): mel_unit_ms(bpm) for bpm in MEL_TEMPOS},
            "page_frames": {layout: {str(bpm): mel_frames(layout, bpm) for bpm in MEL_TEMPOS} for layout in MEL_LAYOUTS},
            "count_in_pages": 1, "turn_left_after_unit": MEL_TURN_UNIT, "turn_right_after_unit": 0,
            "done_ms": MEL_DONE_MS, "start_guard_ms": MEL_GUARD_MS,
        },
        "ready": MEL_READY,
        "back": MEL_BACK | {
            "staff_images": {layout: f"images/back_staff_m{layout}.png" for layout in MEL_LAYOUTS}, "staff_size": list(MB_STAFF),
            "x0": MB_X0, "gutter": MB_GUTTER, "bottom_line_y": MB_AT[1] + MB_BOTTOM, "step_px": MB_GAP // 2,
            "x": "x0 + px * unit + (px * units + gutter) * (page % 2) + dx", "y": "bottom_line_y - step_px * step + dy",
            "pictures": {shape: mb_box(shape) | {"path": f"images/bm_{shape}.png"} for shape in MEL_SHAPES},
            "slot_ids": [f"g{i}" for i in range(16)], "page_ids": ["b_p0", "b_p1"],
        },
        "note_columns": NOTE_COLUMNS,
        "tunes": [
            {k: t[k] for k in ("id", "title", "by", "source", "key", "meter", "tempo", "moved", "stretch")}
            | {"changes": t.get("changes", ""), "text": t["text"]}
            | {k: t["laid"][k] for k in ("layout", "units", "px", "unit", "pickup", "lead", "end", "pages")}
            | {"count": len(t["laid"]["notes"]), "lowest": mel_spelled(min(t["laid"]["notes"], key=lambda n: n["midi"])), "highest": mel_spelled(max(t["laid"]["notes"], key=lambda n: n["midi"])), "notes": tune_rows(t["laid"])}
            for t in built
        ],
        "my_tune": MY_TUNE | {"settings": ["my_tune", "my_tune_2"], "joined_with": " "},
        "default_tune": MEL_DEFAULT_TUNE,
        "test_columns": ["at", "name", "page", "unit", "shape", "x", "y"],
        "tests": tests,
    }  # fmt: skip


MEL_DEFAULT_TUNE = "ode"


def melody_pictures():
    """The pictures of melody mode: {file name: image}."""
    out = {f"m_{shape}_{state}.png": mel_picture(shape, state).picture() for shape in MEL_SHAPES for state in MEL_STATES}
    out |= {f"bm_{shape}.png": mb_picture(shape) for shape in MEL_SHAPES}
    out |= {f"back_staff_m{layout}.png": back_staff_melody(layout) for layout in MEL_LAYOUTS}
    out[MEL_NONE] = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    return out


def check_melody_pictures(pictures):
    for shape in MEL_SHAPES:
        box = mel_box(shape)
        for state, (head, ledger) in MEL_STATES.items():
            im = pictures[f"m_{shape}_{state}.png"]
            assert im.mode == "RGBA" and im.size == (box["w"], box["h"])
            colors = {im.getpixel((x, y)) for x in range(im.width) for y in range(im.height)}
            assert colors <= {CLEAR, head, ledger} and all(a in (0, 255) for *_, a in colors), (shape, state)
        im = pictures[f"bm_{shape}.png"]
        data = im.tobytes()
        assert im.mode == "LA" and all(data[i] % 17 == 0 and data[i + 1] in (0, 255) for i in range(0, len(data), 2)), shape
    # The head is the cards' head: three rows, the widest on the note's own row. A sign is whole and left of it.
    cells = mel_cells("sl")
    assert sorted(at for at, part in cells.items() if part == "h") == sorted((i, dy - 1) for dy, row in enumerate(HEAD) for i, mark in enumerate(row) if mark == "#")
    assert max(x for (x, _), part in cells.items() if part == "a") < -2 and {x for (x, _), part in cells.items() if part == "l"} == {-1, HEAD_W}
    # Every key from C4 to A5, under both names, has a picture that stays on the display at every unit.
    for midi in range(MEL_LOW, MEL_HIGH + 1):
        for prefer in "sf":
            step, acc = mel_place(midi, prefer)
            letter, octave = pitch_at("treble", step)
            assert midi_of(letter, octave, acc) == midi and STEP_MIN <= step <= STEP_MAX
            box = mel_box(mel_shape(step, acc))
            for lay in MEL_LAYOUTS.values():
                for unit in range(lay["units"]):
                    x, y = MEL_X0 + lay["px"] * unit + box["dx"], row_of(step) + box["dy"]
                    assert max(CLEF_X + cx for cx, _ in clef_cells("treble")) + 1 < x and x + box["w"] <= W and 0 <= y and y + box["h"] <= H, (midi, prefer, unit)
            # Wide enough: at 10 px a unit a sign never overlaps the head before it.
            assert MEL_LAYOUTS["w"]["px"] + box["dx"] >= HEAD_W
    for layout in MEL_LAYOUTS:
        im = pictures[f"back_staff_m{layout}.png"]
        data = im.tobytes()
        assert im.size == MB_STAFF and all(data[i] % 17 == 0 and data[i + 1] in (0, 255) for i in range(0, len(data), 2))


# ------------------------------------------------------------------------------------------- the melody sheets


def first_on(laid, page):
    """The index of the first note of a page (pages count from 0)."""
    return next(i for i, n in enumerate(laid["notes"]) if n["page"] == page)


def ready_lines(number, count, title, by, notes, wheel="tune", tempo=MEL_TAP, played="PLAYED 4X  TOP 75  TODAY 2"):
    """The back display between tunes."""
    return [
        (f"{number}/{count}  {title}", 255),
        (f"{by}  {notes} NOTES" if by else f"{notes} NOTES", 170),
        ("WHEEL  TUNE" if wheel == "tune" else f"WHEEL  TEMPO: {MEL_TAP_WORD if tempo == MEL_TAP else tempo}", 255),
        ("OK  WHEEL SETS THE TEMPO" if wheel == "tune" else "OK  WHEEL PICKS THE TUNE", 255),
        ("START  PLAY, NOTE BY NOTE" if tempo == MEL_TAP else f"START  PLAY AT {tempo}", 255),
        ("HOLD START  NOTE CARDS", 255),
        (played, 119),
    ]


def melody_sheets(built, named, pictures):
    by_id = {t["id"]: t for t in built}
    laid = {t["id"]: t["laid"] for t in built}
    count = len(built) + 1
    number = {t["id"]: i + 1 for i, t in enumerate(built)}
    ode, elise = laid["ode"], laid["elise"]
    mine = mel_layout(MEL_TESTS[2][1])
    edge = mel_layout("3/4 A5/4 G#5 C#4 | Db4 Eb5 C4 | F#5/8 G5 A5 C#4 C4 D4")
    assert not edge["bad"] and edge["layout"] == "w"
    check_tune_pictures("edge", edge)
    half = mel_frames("n", 100) // 2

    shots = [
        ("ready: the wheel picks the tune", mel_ready(by_id["ode"]["title"], MEL_TAP, number["ode"], count)),
        ("ready after OK: the wheel sets the tempo", mel_ready(by_id["elise"]["title"], 75, number["elise"], count, wheel="tempo")),
        ("ready: the longest title", mel_ready(max((t["title"] for t in built), key=small_width), 125, 1, count)),
        ("ready: the player's own tune", mel_ready(MY_TUNE["title"], 100, count, count)),
        ("practice: Ode to Joy, bar 1, the first note", mel_practice(ode, 0)),
        ("bar 1, second note: one played", mel_practice(ode, 1)),
        ("bar 1, fourth note: three played", mel_practice(ode, 3)),
        ("Start again: bar 2, its first note", mel_practice(ode, first_on(ode, 1))),
        ("Ode bar 4: dotted quarter, eighth, half", mel_practice(ode, first_on(ode, 3) + 1)),
        ("Ode bar 10: two eighths", mel_practice(ode, first_on(ode, 9) + 1)),
        ("Ode bar 12: the low D, then the B that is tied over", mel_practice(ode, first_on(ode, 11) + 2)),
        ("Ode bar 13: the tie fills beat 1", mel_practice(ode, first_on(ode, 12))),
        ("end of the tune: all played, the final barline", mel_done(ode)),
        ("tempo 100: count-in, beat 2 (the page is dim)", mel_tempo(ode, 0, 100, 15, count=True)),
        ("count-in, beat 3: the left half is live", mel_tempo(ode, 0, 100, half, count=True)),
        ("tempo 100: bar 1, beat 2", mel_tempo(ode, 0, 100, 15)),
        ("bar 1, beat 4: the left half shows bar 2", mel_tempo(ode, 0, 100, 45)),
        ("Fur Elise: the pickup, first note", mel_practice(elise, 0)),
        ("Fur Elise bar 1, first note", mel_practice(elise, 2)),
        ("Fur Elise bar 1, 4th note", mel_practice(elise, 5)),
        ("Fur Elise at 60: the pickup, left half shows bar 1", mel_tempo(elise, 0, 60, mel_frames("w", 60) * 4 // 6)),
        ("Fur Elise at 60: bar 1, 2nd note", mel_tempo(elise, 1, 60, mel_frames("w", 60) // 6)),
        ("Fur Elise at 60: bar 1, 5th note, left half is bar 2", mel_tempo(elise, 1, 60, mel_frames("w", 60) * 4 // 6)),
        ("Fur Elise bar 2: A4, then middle C on its line", mel_practice(elise, first_on(elise, 2) + 1)),
        ("Fur Elise bar 3: G sharp", mel_practice(elise, first_on(elise, 3) + 2)),
        ("Fur Elise at 75: bar 4, the runner under E5", mel_tempo(elise, 4, 75, mel_frames("w", 75) * 4 // 6)),
        ("Greensleeves bar 14: G sharp, F sharp, G sharp", mel_practice(laid["greensleeves"], first_on(laid["greensleeves"], 14))),
        ("Canon in D bar 1: F sharp 5 and C sharp 5", mel_practice(laid["canon"], 0)),
        ("Jingle Bells bar 4: one whole note", mel_practice(laid["jingle"], first_on(laid["jingle"], 3))),
        ("Amazing Grace bar 8: the tie, then the upbeat", mel_practice(laid["grace"], first_on(laid["grace"], 8))),
        ("my tune (the format's example): flats", mel_practice(mine, 2)),
        ("my tune, bar 2: A flat, B flat", mel_practice(mine, 5)),
        ("the edges: A5, G sharp 5, C sharp 4", mel_practice(edge, 1)),
        ("the edges: D flat 4, E flat 5, middle C", mel_practice(edge, 4)),
        ("the edges, eighths: F#5 G5 A5 C#4 C4 D4", mel_page(edge, 2)),
    ]
    shots.append(("Yankee Doodle bar 6: B flat", mel_practice(laid["yankee"], first_on(laid["yankee"], 5))))
    grid_sheet(shots, SHEETS / "mock-melody-front.png", zoom=8, columns=2)
    strip = Image.new("RGB", (W + 2, len(shots) * (H + 2)), SHEET_GROUND)
    for i, (_, canvas) in enumerate(shots):
        strip.paste(tile(canvas), (1, i * (H + 2) + 1))
    strip.resize((strip.width * 2, strip.height * 2), Image.NEAREST).save(SHEETS / "mock-melody-front-2x.png")

    # Every page of every tune, as it is on paper (both halves of one bar).
    for tune in built:
        pages = [(f"{tune['id']} {page + 1}/{tune['laid']['pages']}", mel_page(tune["laid"], page)) for page in range(tune["laid"]["pages"])]
        grid_sheet(pages, SHEETS / f"tune-{tune['id']}.png", zoom=4, columns=4)

    # Every key from C4 to A5 under each of its names: to come, to play, played.
    keys = []
    for midi in range(MEL_LOW, MEL_HIGH + 1):
        for prefer in ("s", "f") if midi % 12 not in WHITE_KEYS else ("s",):
            step, acc = mel_place(midi, prefer)
            if (step, acc) in [k[1:] for k in keys if k[0] == midi]:
                continue
            keys.append((midi, step, acc))
    tiles = []
    for midi, step, acc in keys:
        canvas = mel_staff()
        for unit, state in ((0, "next"), (2, "now"), (4, "done")):
            mel_put(canvas, mel_shape(step, acc), state, MEL_X0 + 10 * unit, row_of(step))
        letter, octave = pitch_at("treble", step)
        tiles.append((f"{spelled(letter, octave, acc)}  {mel_shape(step, acc)}  row {row_of(step)}", canvas))
    grid_sheet(tiles, SHEETS / "melody-notes.png", zoom=4, columns=4)

    part = {name: frames for name, frames, _ in named}
    contact_sheet([mel_tempo(ode, 1, 100, k) for k in range(0, mel_frames("n", 100), 4)], SHEETS / "anim-melody-n100-every-4th.png", columns=5, marks={0: "beat 1", 4: "beat 2", 8: "half", 11: "beat 4"})
    contact_sheet([mel_tempo(elise, 1, 60, k) for k in range(0, mel_frames("w", 60), 5)], SHEETS / "anim-melody-w60-every-5th.png", columns=5)
    contact_sheet(part["fin"], SHEETS / "anim-melody-fin.png")

    # The back display.
    def answer(tune, cur):
        n = tune["notes"][cur - 1]
        letter, octave = pitch_at("treble", n["step"])
        return spelled(letter, octave, n["acc"]), SOLFEGE[letter] + ACC_ASCII[n["acc"]]

    t = by_id
    screens = [
        ("ready: a tune, note by note", mel_back_ready(ready_lines(number["ode"], count, t["ode"]["title"], t["ode"]["by"], len(ode["notes"])))),
        ("ready: after OK, the wheel sets the tempo", mel_back_ready(ready_lines(number["elise"], count, t["elise"]["title"], t["elise"]["by"], len(elise["notes"]), wheel="tempo", tempo=75, played="PLAYED 1X  TODAY 0"))),
        ("ready: my tune, two tokens skipped", mel_back_ready(ready_lines(count, count, MY_TUNE["title"], "", 23, played="SKIPPED 2: H4 E/3"))),
        ("ready: my tune, nothing typed yet", mel_back_ready([(f"{count}/{count}  {MY_TUNE['title']}", 255), ("NO NOTES YET. TYPE THEM IN", 170), ("THE APP'S SETTINGS, LIKE", 170), ("G4/8 C5/4 Eb5/8 D5/2", 255), ("", 0), ("HOLD START  NOTE CARDS", 255), ("WHEEL  ANOTHER TUNE", 255)])),
        ("practice: Ode to Joy, bars 1 and 2, first note", mel_back_practice(ode, pictures, 0, t["ode"]["title"])),
        ("practice: bar 2, the note just left was D5", mel_back_practice(ode, pictures, 5, t["ode"]["title"], *answer(ode, 5))),
        ("practice: Fur Elise, the pickup and bar 1", mel_back_practice(elise, pictures, 4, t["elise"]["title"], *answer(elise, 4))),
        ("practice: Fur Elise, bars 2 and 3", mel_back_practice(elise, pictures, first_on(elise, 3) + 2, t["elise"]["title"], *answer(elise, first_on(elise, 3) + 2))),
        ("practice: Greensleeves, bars 14 and 15", mel_back_practice(laid["greensleeves"], pictures, first_on(laid["greensleeves"], 14) + 1, t["greensleeves"]["title"], *answer(laid["greensleeves"], first_on(laid["greensleeves"], 14) + 1))),
        ("practice: the edges (A5, G#5, C#4, Db4, Eb5, C4)", mel_back_practice(edge, pictures, 1, "EDGES")),
        ("tempo: the count-in", mel_back_text(t["ode"]["title"], "BAR 1/16", "100 BPM", [("COUNT IN", 255), ("START  THIS BAR AGAIN", 255), ("WHEEL  FASTER, SLOWER", 255), ("HOLD START  STOP", 255)])),
        ("tempo: playing", mel_back_text(t["ode"]["title"], "BAR 7/16", "100 BPM", [("PLAYING", 170), ("START  THIS BAR AGAIN", 255), ("WHEEL  FASTER, SLOWER", 255), ("HOLD START  STOP", 255)])),
        ("the end of a tune", mel_back_text(t["ode"]["title"], "", "FINE", [(f"{len(ode['notes'])} NOTES AT 100", 255), ("PLAYED 5X  TOP 100  TODAY 3", 170), ("START, WHEEL  THE TUNES", 255), ("", 0)])),
    ]
    back_sheet(screens, SHEETS / "mock-melody-back.png")


def compact_json(data):
    """JSON with one item a line, but a list of plain values on one line."""
    text = json.dumps(data, indent=1)
    return re.sub(r"\[\s+([^\[\]{}]*?)\s+\]", lambda found: "[" + re.sub(r"\s*\n\s*", " ", found[1]) + "]", text) + "\n"


def tune_table(built):
    """The table of tunes for DESIGN.md."""
    out = ["| # | Id | Title | Key | Meter | Layout | Pickup | Bars | Notes | Range | Tempo | From the source |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for i, t in enumerate(built):
        laid = t["laid"]
        low, high = min(laid["notes"], key=lambda n: n["midi"]), max(laid["notes"], key=lambda n: n["midi"])
        moved = "as written" if not t["moved"] else f"{t['moved']:+d} semitones"
        if t["stretch"] != 1:
            moved += f", note values x{t['stretch']}"
        out.append(f"| {i + 1} | `{t['id']}` | {t['title']} | {t['key']} | {t['meter']} | {MEL_LAYOUTS[laid['layout']]['name']} | {laid['pickup']} | {len(t['bars'])} | {len(laid['notes'])} | {mel_spelled(low)}..{mel_spelled(high)} | {t['tempo']} | {moved} |")
    return "\n".join(out)


def build_melody(written):
    """Everything of melody mode. Returns what `--spec` prints."""
    named = melody_sections()
    check_melody_anim(named)
    anim, index, section_sizes, size = write_anim(named, "melody")
    written.append(anim)
    rows = section_rows(named, index, section_sizes)
    assert size <= 50_000 and len(rows) <= 29

    images = APP / "src/images"
    pictures = melody_pictures()
    check_melody_pictures(pictures)
    total = 0
    for name, im in pictures.items():
        im.save(images / name, optimize=True)
        total += (images / name).stat().st_size
        written.append(images / name)
    assert len(pictures) == 3 * len(MEL_SHAPES) + len(MEL_SHAPES) + len(MEL_LAYOUTS) + 1
    print(f"src/images/m_*.png, bm_*.png, back_staff_m*.png: {len(pictures)} pictures, {total} bytes")

    built = check_tunes()
    data = songs_data(built, {"melody": size}, rows)
    target = HERE / "songs.json"
    target.write_text(compact_json(data))
    written.append(target)
    texts = sum(len(t["text"]) for t in built)
    print(f"tools/songs.json: {target.stat().st_size} bytes; {len(built)} tunes, {sum(len(t['laid']['notes']) for t in built)} notes, {texts} letters of text")
    for t in built:
        print(f"  {t['id']:13} {MEL_LAYOUTS[t['laid']['layout']]['name']:6} {t['laid']['pages']:2} pages {len(t['laid']['notes']):3} notes  {t['text']}")
    melody_sheets(built, named, pictures)

    if "--heads-anim" in sys.argv:
        # If a picture over the staff animation does not look right on the bar: the same note pictures as tiny
        # animations, one file a shape with a still section a state. Same x and y as the pictures.
        for shape in MEL_SHAPES:
            states = [(state, [mel_picture(shape, state)] * 2, False) for state in MEL_STATES]
            path, *_ = write_anim(states, f"h_{shape}")
            written.append(path)

    lines = ["### Melody: the tunes", "", tune_table(built), "", "### Melody: the sections of `melody.anim`", "", "| Section | Frames (first..last) | Count | Length | Kind | Bytes |", "| --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        lines.append(f"| `{row['name']}` | {row['first']}..{row['last']} | {row['frames']} | {row['ms']} ms | {'loop' if row['loop'] else 'one-shot'} | {row['bytes']} |")
    lines += ["", f"`src/animations/melody.anim`: {W}x{H}, {rows[-1]['last'] + 1} frames, {len(rows)} sections, {size} bytes.", "", "### Melody: the pictures", "", "| Shape | What | Front picture (three states) | Size | dx, dy | Back picture | Size | dx, dy |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    what = {"n": "a head", "nl": "a head on its ledger line (C4, A5)", "s": "a sharp and a head", "sl": "a sharp and a head on the ledger line (C#4)", "f": "a flat and a head"}
    for shape in MEL_SHAPES:
        a, b = mel_box(shape), mb_box(shape)
        lines.append(f"| `{shape}` | {what[shape]} | `images/m_{shape}_next.png`, `_now`, `_done` | {a['w']}x{a['h']} | {a['dx']}, {a['dy']} | `images/bm_{shape}.png` | {b['w']}x{b['h']} | {b['dx']}, {b['dy']} |")
    lines += ["", "### Melody: the tunes as text", "", "```"] + [f"{t['id']:13}{t['text']}" for t in built] + ["```"]
    return "\n".join(lines)


def main():
    SHEETS.mkdir(parents=True, exist_ok=True)
    written = []
    check_music()

    files = {clef: clef_sections(clef) for clef in CLEF_ORDER}
    files |= {stem: note_sections(acc) for acc, stem in NOTE_FILES.items()}
    files["ui"] = ui_sections()
    check_front(files)
    rows_by_file, sizes, used = {}, {}, set()
    for stem, named in files.items():
        anim, index, section_sizes, size = write_anim(named, stem)
        written.append(anim)
        rows_by_file[stem] = section_rows(named, index, section_sizes)
        sizes[stem] = size
        used |= set().union(*(frame.colors() for _, frames, _ in named for frame in frames))
        kinds = {}
        for row in rows_by_file[stem]:
            kinds.setdefault(row["name"].split("_")[0], []).append(row["bytes"])
        print("  " + ", ".join(f"{kind} x{len(v)}: {sum(v)} bytes" if len(v) > 1 else f"{kind}: {v[0]} bytes" for kind, v in kinds.items()))
    assert {color for color, _ in PALETTE_USES} == PALETTE == used
    print(f"animations: {sum(sizes.values())} bytes in {len(sizes)} files")
    assert max(sizes.values()) <= 50_000, "an animation file over 50 KB"
    assert max(len(rows) for rows in rows_by_file.values()) <= 29, "more sections in a file than any app here has been tested with"

    part = {stem: {name: frames for name, frames, _ in named} for stem, named in files.items()}
    for clef in CLEF_ORDER:
        shots = []
        for step in STEPS:
            for acc in accidentals_at(clef, step):
                letter, octave = pitch_at(clef, step)
                shots.append((f"{NOTE_FILES[acc]} in_{step - STEP_MIN}  {spelled(letter, octave, acc)}  step {step}  row {row_of(step)}", on_staff(clef, part[NOTE_FILES[acc]][f"in_{step - STEP_MIN}"][-1])))
        grid_sheet(shots, SHEETS / f"notes-{clef}.png")
    neighbors_sheet(SHEETS / "neighbors.png")
    treble = staff("treble")
    contact_sheet([on_staff(treble, f) for f in part["notes"]["in_4"]], SHEETS / "anim-notes-in_4.png", marks={0: "empty", 1 + len(IN_SLIDE): "ping", IN_FRAMES - 1: "still"})
    contact_sheet([on_staff(treble, f) for f in part["sharps"]["in_0"]], SHEETS / "anim-sharps-in_0.png")
    contact_sheet([on_staff(treble, f) for f in part["sharps"]["rv_3"]], SHEETS / "anim-sharps-rv_3.png", marks={0: "still", RV_FLASH[0]: "flash", RV_SIGN: "sign", RV_FRAMES - 1: "shown"})
    contact_sheet([on_staff("bass", f) for f in part["notes"]["rv_12"]], SHEETS / "anim-notes-rv_12-on-bass.png")
    contact_sheet(part["alto"]["ready"][::2], SHEETS / "anim-alto-ready-every-2nd.png", columns=6, zoom=2)
    contact_sheet(part["ui"]["intro"], SHEETS / "anim-ui-intro.png")
    contact_sheet(part["treble"]["p4"][::5], SHEETS / "anim-treble-p4-every-5th.png")

    images = APP / "src/images"
    images.mkdir(parents=True, exist_ok=True)
    pictures = {f"back_staff_{clef}.png": back_staff(clef) for clef in CLEF_ORDER}
    pictures |= {"back_note.png": back_note(), "back_note_ledger.png": back_note(ledger=True), "back_sharp.png": back_sharp(), "back_flat.png": back_flat()}
    sizes_wanted = {"back_note.png": BACK_NOTE, "back_note_ledger.png": BACK_LEDGER, "back_sharp.png": BACK_SHARP, "back_flat.png": BACK_FLAT}
    for name, im in pictures.items():
        assert im.mode == "LA" and im.size == sizes_wanted.get(name, BACK_STAFF), name
        data = im.tobytes()
        assert all(data[i] % 17 == 0 and data[i + 1] in (0, 255) for i in range(0, len(data), 2)), f"{name}: not one of the 16 grays"
        im.save(images / name, optimize=True)
    # Every note and accidental of the back display stays on the staff picture, left of the text and the status icons.
    for step in STEPS:
        for name, x, y in (back_note_at(step), back_acc_at(step, "s"), back_acc_at(step, "f")):
            width, height = pictures[name].size
            assert 0 <= x and x + width <= BACK_STAFF[0] and 0 <= y and y + height <= 80, (step, name)
    assert BACK_STAFF[0] < BACK["text_x"] <= 136
    picture = icon()
    assert picture.colors() <= PALETTE
    picture.picture().save(images / "icon_source.png", optimize=True)
    for name in [*pictures, "icon_source.png"]:
        with Image.open(images / name) as im:
            print(f"src/images/{name}: {im.size[0]}x{im.size[1]} {im.mode}, {(images / name).stat().st_size} bytes")
        written.append(images / name)

    data = notes_data(rows_by_file, sizes)
    target = HERE / "notes.json"
    target.write_text(json.dumps(data, indent=1) + "\n")
    print(f"tools/notes.json: {target.stat().st_size} bytes; tones {sound_of(data['tones']['low'])}..{sound_of(data['tones']['high'])}, {len(data['tones']['files'])} files")
    written.append(target)

    mock_front(files, SHEETS / "mock-front.png")
    mock_back(pictures, SHEETS / "mock-back.png")
    tile(picture, 16, leds=True).save(SHEETS / "icon.png")

    melody_spec = build_melody(written)

    digest = hashlib.sha256()
    for path in written:
        digest.update(path.read_bytes())
    print(f"sheets in tools/sheets/; sha256 of the art {digest.hexdigest()[:16]}")
    if "--spec" in sys.argv:
        print()
        print(spec_tables(rows_by_file, sizes, data))
        print()
        print(melody_spec)


if __name__ == "__main__":
    main()
