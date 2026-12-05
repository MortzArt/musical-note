# Prima Vista: interaction, screens and art

A sight-reading trainer (id `dev.mortzart.musicalnote`, working title "Musical Note"). The bar stands on a desk, a
music stand or the piano and shows music to read. It has two modes:

- **Tunes** (the main mode, sections 15 to 24): **a melody, its notes in a row** as in sheet music, to read and
  play on a piano or any instrument. Ten built-in tunes and one of the player's own. Either the bar waits for
  each note (practice), or the tune moves on at a tempo.
- **Cards** (the second mode, sections 1 to 14): **one note on a staff**. The musician reads it and plays it;
  then the bar gives the answer: the note's name, and the note itself as a tone.

Holding Start on either ready screen swaps the two (section 16). The bar has no microphone, so it never judges:
the player does.

*A prima vista* is the musician's term for playing a piece at first sight. Other names that fit the launcher:
"Sight Read", "Note Flash". The wordmark is one constant (`NAME` in `make_art.py`).

Every number, name and table here comes from `tools/make_art.py`, which checks it
(`../../.tools/venv/bin/python tools/make_art.py --spec` prints the tables of sections 12 and 23 again). The same
data is in `tools/notes.json` (the cards, the settings, the sounds) and `tools/songs.json` (the tunes) for the
code. `tools/sheets/mock-front.png` and `mock-back.png` show every screen of the cards, `mock-melody-front.png`
and `mock-melody-back.png` every screen of the tunes; `notes-<clef>.png` show every note of a clef;
`neighbors.png` is the test of the staff. Sections 1 to 14 are about the cards unless they say otherwise.

## 1. What the design is built around

- **The staff is exact and never moves.** Five lines two rows apart (rows 3, 5, 7, 9, 11): one step of the scale
  is one row. A note head is three rows tall and its widest row is the note's own row. So a note **on a line** is
  threaded on it like a bead, and a note **in a space** is held between two lines. One ledger line fits on each
  side (rows 13 and 1). That gives 13 places per clef, from the ledger line below to the ledger line above.
  A staff with lines three rows apart reads a little larger, but then a ledger note needs 17 rows: it was tried
  and dropped, because the staff had to jump and middle C lost a row.
- **A note only ever moves along its own row.** It slides in from the right and stops. In every frame, moving or
  still, its line or space is the true one (asserted). Nothing ever moves up or down.
- **Amber asks, sky blue answers.** The note is amber while it is the question. With the answer it turns sky blue,
  three arcs ring out of it (the bar is playing it), and its name appears in the same blue. Staff and clef are
  ivory and stay out of the way.
- **Hands on the instrument.** By default the bar runs by itself: note, a few seconds, answer, next note. The
  wheel sets the pace, down to "I press Start myself".
- **Nothing that moves is drawn by JS.** The slide, the ring and the countdown are inside animations. The code
  only says which sections play: one `DisplayDraw` per state change.
- **Two animation layers, never a rectangle.** A clef's file plays under, a note's file over, both the size of the
  display and both at 0, 0, as Coin Flip's two dice do. The firmware's text is only drawn where no animation ever
  lights a px (asserted).

## 2. Controls

| Input | `READY` | `NOTE` (the question) | `ANSWER` |
| --- | --- | --- | --- |
| **Start** `short` | begin a run | answer now | next note now |
| **Start** `long` | the other mode: the tunes' ready screen (section 16) | end the run: `READY` | end the run: `READY` |
| **OK** `short` | nothing | "I don't know": answer now, marked as missed | mark this note as missed; again: take the mark back |
| **Wheel** step | change the pace | change the pace: the countdown starts over at the new pace | change the pace: from the next note on |
| **Back** `short` | save, quit | save, quit | save, quit |
| **Back** held | the firmware closes the app | | |

- With a pace set, nobody has to touch the bar: Start only hurries things along. At the pace `TAP` nothing moves
  until Start is pressed.
- Start acts on `short`, so that a `long` (about 300 ms into the press) is never also a short. `repeat` and
  `release` are ignored.
- **Start guard:** a Start `short` within 400 ms of the last one that did something is ignored, so a double
  press cannot skip a note unseen.
- **Wheel:** clockwise is faster, counterclockwise slower, through `TAP, 8, 6, 4, 3, 2` seconds; it stops at both
  ends. A burst of steps is one draw of the last value.
- OK is the wheel's press and may turn the wheel a step: a wheel step within 200 ms of an OK press is ignored.

## 3. A note, from question to answer

`t0` is when the `DisplayDraw` of the question resolves; both layers start on that frame.

### With a pace (hands-free), here 4 s

| ms from `t0` | Front display | Sound | Code |
| --- | --- | --- | --- |
| before | | | choose the note (section 5); one draw: lower layer `p4`, upper layer `in_<index>`, the back display |
| 0 | the staff is empty; four ivory pips in the answer's zone | | timer for the answer: `4000 - 150` ms |
| 40..200 | the note slides in along its row from the right: 13, 8, 4, 2, 1 px from its place | | |
| 240..320 | at its place, pale for two frames: the ping | | |
| 320 | the note at rest, amber. **This is the frame the player reads** | | |
| 1000, 2000, 3000 | the right-most pip turns white for three frames and goes out | | |
| 3850 | | | draw the answer: lower layer `staff`, upper layer `rv_<index>`, the name, the LED, the back display |
| 4000 | the last pip goes out; the answer is up about now | the note's tone, when the draw resolves (`t1`) | |
| `t1` + 40..120 | the note is white for two frames, then sky blue; the name is up | | |
| `t1` + 120..760 | three arcs ring out to the right of the note, one after the other, and go again | | |
| `t1` + 880 | the answer at rest: blue note, name | | |
| `t1` + 2000 | | | the next note: one draw |

- The pips count the seconds that are left: 4, 3, 2, 1, answer. They live in the lower layer's `p<pace>` section,
  so they tick on the firmware's clock, not on JS's.
- The answer's draw is sent 150 ms early (`reveal_lead_ms`), because a draw takes 100 to 300 ms to land.
- The tone is played when the answer's draw resolves, so name and tone come together whatever the draw took. It
  lasts 500 ms. The next note comes 2000 ms after `t1`: the tone has long ended, so **`AudioStop` is never
  called**.
- A cycle is pace + 2 s: 4, 5, 6, 8 or 10 s a note.

### At the pace `TAP` (your own pace)

The same, without the pips and without the two timers: the lower layer stays on `staff` and is not drawn again.
Start gives the answer; Start again gives the next note.

### Marking a miss

The bar cannot hear, so everything counts as played unless the player says otherwise. OK during the answer marks
the note as missed: `AGAIN` appears under the name in rose, `miss.snd` plays, the LED turns rose. The note comes
back after two other notes (`again_after`). OK during the question means "I don't know": the answer comes at once
(with its tone, without `miss.snd`) and is marked. A second OK takes the mark back. With a pace on, marking does
not hold the answer longer.

## 4. States

| State | Lower layer (`<clef>.anim`) | Upper layer (note file) | Code's text on the front | Ends when |
| --- | --- | --- | --- | --- |
| `INTRO` | none | `ui.anim` `intro` (one-shot) | none | 1760 ms: `READY`. Start or the wheel: `READY` at once |
| `READY` | `ready` (loop) | none | the pace, and `PACE` under it | Start `short` |
| `NOTE` | `p<pace>` (one-shot), or `staff` at the pace `TAP` | `in_<index>` (one-shot; its last frame stays) | none | the pace's time, Start `short`, or OK |
| `ANSWER` | `staff` | `rv_<index>` (one-shot; its last frame stays) | the name; `AGAIN` if marked | 2000 ms, or Start `short` |
| `CLEF` (setting "Treble and bass" only) | the new clef's `staff` | none | none | 600 ms: `NOTE` |

```
INTRO -> READY -Start-> NOTE -time or Start-> ANSWER -2 s or Start-> NOTE ...
                         NOTE -OK-> ANSWER (marked)
NOTE, ANSWER -Start held-> READY
ANSWER -> CLEF -> NOTE          when the clef changes (piano)
any state -Back short-> save, quit
```

- The app always opens on `INTRO`, then the ready screen of the mode it was last in (`mode` in section 21; the
  first time that is the tunes' `TUNE_READY`, section 17): a run never starts by itself.
- `READY` after a run shows the same screen; the back display has the run's numbers.
- A new section, or the same one again, needs a new element id (ids `s0`/`s1` for the lower layer, `n0`/`n1` for
  the upper): draw the new one first, then clear the old. Lower layers of one clef all show the same staff, so
  nothing flickers when one replaces another.

## 5. Which notes are asked

- **The pool** is every step of the `range` setting (table in section 7) on the clef of the `clef` setting.
- **Accidentals** (setting): when on, one note in three (`accidental_one_in`) gets a sharp or a flat, if its
  letter has one (`variants` in `notes.json`). Only the five black keys exist, each under both names: C# D# F# G#
  A# and Db Eb Gb Ab Bb. E#, B#, Cb and Fb are left out. The highest place (step 10) takes no accidental: its sign
  would be cut off by the top of the display. With "Sharps and flats", choose between the two at random.
- **Never the same place twice in a row.**
- **Again:** a note marked as missed is asked again after two other notes, once.
- **Tricky notes** (section 6) are twice as likely as the others.
- **Treble and bass in turn** (`clef = piano`): a run of 4 to 6 notes in one clef (drawn anew each time), then the
  other. At the change: `clef.snd`, the new clef's empty staff for 600 ms (state `CLEF`), then its first note.
  Middle C is in both: on the ledger line below the treble staff and on the one above the bass staff.

## 6. Numbers kept

- **Seen:** a note counts when its answer is shown. **Missed:** when it is marked.
- **Streak:** answers since the last miss, in this run. **Best** is the longest ever.
- **Today:** seen and missed since the bar's local midnight.
- **Tricky:** a count per note (`<clef letter><index><accidental>`, e.g. `t8n`). A miss adds 1; an answer that is
  not marked takes 1 off; at 0 the entry goes. At most 12 entries: the smallest goes first. The back display names
  the three highest.

### Saved (`localStorage`, one key, `primavista`)

```json
{"v":1,"pace":4,"seen":310,"miss":21,"best":34,"day":"2026-12-05","dseen":42,"dmiss":3,"hard":{"t8n":4,"t10n":3,"t0n":2}}
```

The tunes add five fields to the same key (section 21).

`pace` is the wheel's value (0 is `TAP`); it is not a setting, because the wheel changes it. Write when a run ends,
on quit, and when the pace changed and nothing happened for 5 s; not on every note (every write rewrites flash).

## 7. Settings (`src/appmeta/settings.json`)

`version` is **2** (it was 1): three fields are new, and the bar only shows a new field once the version is
raised. It then sets every value of this app back to its default, once.

| Field | Type | Label | Options / default |
| --- | --- | --- | --- |
| `click` | boolean | Tunes: click on the beat | default `true` |
| `my_tune` | string | My tune | default empty, `max_length` 255. The player's own tune in the format of section 20 |
| `my_tune_2` | string | My tune, continued | default empty, `max_length` 255. Joined to `my_tune` with a space |
| `clef` | enum | Cards: clef | `treble` "Treble" (default), `bass` "Bass", `alto` "Alto (viola)", `piano` "Treble and bass in turn (piano)" |
| `range` | enum | Cards: notes | `ledger` "Staff and one ledger line each side" (default), `staff` "No ledger lines", `lines` "The five lines only", `spaces` "The four spaces only" |
| `accidentals` | enum | Cards: sharps and flats | `none` "None" (default), `sharps` "Sharps", `flats` "Flats", `both` "Sharps and flats" |
| `names` | enum | Note names | `letters` "C D E F G A B" (default), `solfege` "Do Re Mi Fa Sol La Si" |
| `tone` | enum | Note tone | `concert` "As written (piano, violin, flute)" (default), `octave_down` "Octave lower (guitar, bass)", `bb` "B-flat instrument (clarinet, trumpet)", `eb` "E-flat instrument (alto sax)", `f` "F instrument (horn)", `off` "Off" |
| `sound` | boolean | Button sounds | default `true` |

The tunes' fields come first, because tunes is the main mode. `clef`, `range` and `accidentals` are for the cards
only (a tune is always in the treble clef, with the signs it needs); `names`, `tone` and `sound` are for both
modes. The tune and the tempo are not settings: the wheel picks them, and they are saved (section 21).
A string field holds no line breaks and has no hint beside it but its `description`, so the format's short form
is written there. Each field's `description` is in `notes.json` (`settings`), and `settings_version` beside it.

| `range` | Steps | Treble | Bass | Alto |
| --- | --- | --- | --- | --- |
| `ledger` | -2..10 | C4..A5 | E2..C4 | D3..B4 |
| `staff` | -1..9 | D4..G5 | F2..B3 | E3..A4 |
| `lines` | 0, 2, 4, 6, 8 | E G B D F | G B D F A | F A C E G |
| `spaces` | 1, 3, 5, 7 | F A C E | A C E G | G B D F |

- **Solfège** is fixed do: C is always Do, and B is Si. The name is written in capitals: `DO RE MI FA SOL LA SI`.
- **The tone** is the written note moved by the instrument's transposition, so it sounds like the player's own
  note: 0, -12, -2, -9 or -7 semitones (`tones.shift`). If that leaves the keys there are files for (E flat 2 to
  A5), it is brought back by octaves. `off` plays nothing; the name and the LED still come.

## 8. Front display, 72x16

| Columns | Rows | Whose | What |
| --- | --- | --- | --- |
| 0..41 | 3, 5, 7, 9, 11 | lower layer | the five lines |
| 1..9 | all | lower layer | the clef, in front of the lines |
| 17..19 | the note's row -3..+2 | upper layer | the accidental |
| 22..30 | 13 or 1 | upper layer | the ledger line of the lowest and the highest note |
| 24..28 | the note's row -1..+1 | upper layer | the note at rest |
| 32..38 | the note's row -3..+3 | upper layer | the arcs of the answer |
| 42, 43 | all | nobody | always dark |
| 44..71 | 7, 8 | lower layer | the pips of a pace, centered |
| 44..65 | 3..9 | code | the name, right-aligned at x 65 |
| 67..71 | 3..9 | upper layer | the big sharp or flat of the name (in `rv_` only) |
| 44..71 | 11..14 | code | `AGAIN`, right-aligned at x 71 |
| 44..71 | 1..7 and 11..14 | code, in `READY` | the pace and `PACE` |

A step's row is `11 - step`. Line notes are on rows 11, 9, 7, 5, 3; space notes on 10, 8, 6, 4; the two ledger
notes on 13 and 1; the two notes just outside the staff on 12 and 2. Section 12 has the whole table.

The clefs mark their lines, as on paper (asserted): the G clef's curl is around row 9 (G, the second line), the F
clef's two dots are on rows 4 and 6, either side of row 5 (F, the fourth line), and the C clef is symmetric about
row 7 (middle C, the middle line).

### Elements

| Element | Id | What |
| --- | --- | --- |
| Lower layer | `s0`, `s1` in turn | animation, `animations/<clef>.anim`, `section`, `loop`, `x: 0, y: 0, z_index: 1` |
| Upper layer | `n0`, `n1` in turn | animation, `animations/notes.anim`, `sharps.anim` or `flats.anim` (`variants.<acc>.anim`), section `in_<index>` or `rv_<index>`, `loop: false`, `x: 0, y: 0, z_index: 2` |
| Intro | `n0` | animation, `animations/ui.anim`, section `intro`, `loop: false`, `x: 0, y: 0, z_index: 2` |
| Name | `nm` | text, font `bold`, `x: 65, y: 1`, `align: top_right` (glyphs on rows 3..9), `#3FD0FFFF`, `z_index: 3` |
| Again | `ag` | text `AGAIN`, font `tiny`, `x: 71, y: 10`, `align: top_right` (rows 11..14), `#FF4D6DFF`, `z_index: 3` |
| Pace | `pv` | text, font `bold`, `x: 58, y: -1`, `align: top_mid` (rows 1..7), `#F2E6C8FF`: `TAP`, `8s`, `6s`, `4s`, `3s`, `2s` |
| Pace label | `pl` | text `PACE`, font `tiny`, `x: 58, y: 10`, `align: top_mid`, `#80745CFF` |

The name is the letter (`C`) or the solfège syllable (`SOL`), never with `#` or `b`: for a sharp or a flat the
`rv_` section itself draws the sign at x 67..71, right of the name, from its fourth frame on. The longest name,
`SOL`, has x 47..65.

### What is drawn when

| Event | Elements that change | Requests |
| --- | --- | --- |
| Launch | `n0` = intro | 1 draw |
| Intro over | lower -> `ready` (loop); `pv`, `pl`; the back display | 1 draw (+ clear of the intro) |
| Wheel in `READY` | `pv`; back line | 1 draw |
| Start in `READY`, or the next note | lower -> `p<pace>` (at `TAP`: `staff`, and only if it is not up already); upper -> `in_<index>`; `pv`, `pl`, `nm`, `ag` removed; LED off; back | 1 draw (+ clear) |
| The answer | lower -> `staff` (not at `TAP`); upper -> `rv_<index>`; `nm`; LED; back | 1 draw (+ clear), then the tone |
| OK (missed, or taken back) | `ag` on or off; LED; back line | 1 draw |
| Wheel in `NOTE` | lower -> the new `p<pace>` or `staff`; back line; the answer's timer starts over | 1 draw (+ clear) |
| Wheel in `ANSWER` | back line only | 1 draw |
| The clef changes | lower -> the new clef's `staff`; upper removed; `nm`, `ag` removed; back | 1 draw (+ clear) |
| Start held | lower -> `ready`; upper removed; `pv`, `pl`; back | 1 draw (+ clear) |

## 9. Back display, 160x80, gray

Everything stays in x 0..136. Text colors: bright `#FFFFFFFF`, plain `#AAAAAAFF`, quiet `#777777FF`. The back
display is the same note on a full-size staff with a real clef, for whoever sits on that side, and the numbers.

### `READY` (and `INTRO`): text only

| Element | Id | Where |
| --- | --- | --- |
| `PRIMA VISTA` | `b_t` | font `bold`, `x: 0, y: 0`, bright |
| Lines 1..7 | `b_l1`..`b_l7` | font `small`, `x: 0`, `y: 12, 21, 30, 39, 48, 57, 66` |

| Line | Text | Color |
| --- | --- | --- |
| 1 | the settings: `TREBLE  C4 TO A5  SHARPS` (the clef; the range's lowest and highest note, or `LINES`, `SPACES`; `SHARPS`, `FLATS`, `SHARPS+FLATS` or nothing) | plain |
| 2 | `START  GO / ANSWER / NEXT` | bright |
| 3 | `HOLD START  STOP / TUNES` (held in a run it stops the run; held here it opens the tunes) | bright |
| 4 | `WHEEL  PACE: 4 S` (or `PACE: TAP`) | bright |
| 5 | `OK  MISSED THAT ONE` | bright |
| 6 | `TODAY 42  MISSED 3  BEST 34` | plain |
| 7 | `TRICKY  F5  A4  C4` (the three highest counts, as `spelled`; nothing when there are none) | quiet |

### `NOTE`, `ANSWER`, `CLEF`: the staff and a column of text

| Element | Id | Where |
| --- | --- | --- |
| The staff and its clef | `b_staff` | image `images/back_staff_<clef>.png` (92x80), `x: 0, y: 0`, `align: top_left`, `z_index: 0`. Its lines are at y 56, 48, 40, 32, 24 |
| The note | `b_note` | image `images/back_note.png` (13x9) at `x: 56, y: 52 - 4 * step`; for the two ledger notes `images/back_note_ledger.png` (23x9) at `x: 51`. `z_index: 1`. (`back.x`, `back.y` of each note in `notes.json`) |
| The accidental | `b_acc` | image `images/back_sharp.png` (9x23) at `x: 38, y: 45 - 4 * step`, or `images/back_flat.png` (8x21) at `x: 39, y: 41 - 4 * step`; `z_index: 1`. Removed for a natural |
| Count | `b_c` | font `small`, `x: 96, y: 2`, plain: `NOTE 12` (the note's number in this run) |
| Name | `b_n` | font `bold`, `x: 96, y: 16`, bright: `?` in `NOTE`; in `ANSWER` the name in the chosen system with `#` or `b`: `F#5` (letters, with the octave) or `FA#` (solfège) |
| The other system | `b_o` | font `small`, `x: 96, y: 32`, plain, in `ANSWER`: `FA#` under letters, `F#5` under solfège |
| Mark | `b_m` | font `small`, `x: 96, y: 46`, bright: `MISSED` when marked |
| Streak | `b_s` | font `small`, `x: 96, y: 58`, quiet: `STREAK 9` |
| Pace | `b_p` | font `small`, `x: 96, y: 68`, quiet: `PACE 4 S`, `PACE TAP` |

The note on the back display is a whole note (an open oval, no stem), as on a flash card. It is drawn with the
question, so the back never shows less than the front. In `CLEF` only the staff and `b_s`, `b_p` are up.

## 10. Colors and LED

| Color | Its one job |
| --- | --- |
| `#80745CFF` dim ivory | what is always there and never asked about: the staff lines. Also a pip that is spent, and the word `PACE` |
| `#F2E6C8FF` ivory | what frames the question: the clef, a ledger line, the pips that are left, the pace, the wordmark |
| `#FFB81AFF` amber | **the question**: the note to play and its sharp or flat. Nothing else on the display is amber while a note is up |
| `#FFF1B8FF` pale gold | two frames as the note lands |
| `#FFFFFFFF` white | two frames as the answer comes; a pip's last three frames |
| `#3FD0FFFF` sky blue | **the answer**: the revealed note, its arcs, its name and the sign beside it |
| `#FF4D6DFF` rose | **missed**: the word `AGAIN` (code only, not in any animation) |
| `#2C8AAAFF` dim sky | tunes only: a note that has been played, or that waits in the count-in (pictures only, in no animation) |

Green is not used: the bar cannot know that the player was right, so nothing may look like "correct".

| LED (`led_notification_color`) | Color | With which draw |
| --- | --- | --- |
| The answer is up | `#3FD0FFFF` | the answer's draw: a cue for a player whose eyes are on the instrument |
| Marked as missed | `#FF4D6DFF` | OK's draw |
| The end of a tune | `#3FD0FFFF` | the `FINE` draw (section 21) |
| Off | `#00000000` | the next note's draw, the mark taken back (then sky blue again), `READY`, `TUNE_READY` |

## 11. Sounds

51 files, 2.03 MB, listed in section 12. All from `tools/make_sounds.py`. The three for the tunes (`tick`, `tock`,
`fine`) and the tones' part in practice are in section 21.

- **The tones**, `n_ds2.snd` .. `n_a5.snd`: 43 files, one per key from E flat 2 (the bass clef's lowest note with a
  flat) to A5 (the treble clef's highest), 500 ms each, equal temperament, A4 = 440 Hz. The file of a note is
  `variants.<acc>.sound`; with a transposition it is `tones.files[midi + shift]` (section 7). A sharp and the flat
  above it are one file, named by the sharp: `n_fs4.snd` is F sharp 4 and G flat 4.
- **Their character:** a soft pluck between a music box and an electric piano: a 6 ms felt-soft start, up to
  twelve partials that are weaker, shorter-lived and a hair sharp the higher they are, low notes ringing a little
  longer than high ones. It is no instrument in particular, so it suits them all. A small speaker gives little
  below about 350 Hz, so partials under that are turned down and a low note is carried by its overtones: the ear
  still hears the true pitch.
- `go`: Start begins a run. `stop`: Start held. `miss`: OK marks a miss in `ANSWER` (not when OK gives the answer:
  the tone plays then). `pace`: each wheel step that changes the pace. `clef`: the clef changes. These five obey
  the `sound` setting; the tones obey `tone`.
- Play the tone when the answer's draw resolves. Never call `AudioStop`.

## 12. Tables

### What the code needs at run time

`tools/notes.json` is the whole design of the cards as data, about 53 KB: too much to import into an app with a
128 KiB heap. Use it at build time (to generate a small `src/notes.ts`, as Morsel does with its lessons, or as the expected
values of a test), and let the app compute a note from five numbers. Everything in the `clefs` table follows from
these rules, and `make_art.py` asserts each of them:

| Wanted | Rule |
| --- | --- |
| A place on the staff | `step`, -2..10: 0 is the bottom line, each step is one line or space up |
| `<index>` in section names and in the saved "tricky" keys | `step + 2`, 0..12, the same in all three note files (`sharps.anim` and `flats.anim` stop at 11: the top place takes no accidental) |
| The note file | by accidental: none `animations/notes.anim`, sharp `sharps.anim`, flat `flats.anim` |
| The letter and octave | `d = bottom + step`, with `bottom` 30 for treble (E4), 18 for bass (G2), 24 for alto (F3); letter `"CDEFGAB"[d % 7]`, octave `floor(d / 7)` |
| Which accidentals a place may take | a sharp if the letter is one of C D F G A, a flat if it is one of D E G A B, and neither on step 10 |
| The key (MIDI number) | `12 * (octave + 1) + [0, 2, 4, 5, 7, 9, 11][d % 7] + acc`, with `acc` +1 for a sharp, -1 for a flat |
| The tone's file | `m = key + shift` (the `tone` setting), moved by whole octaves into 39..81; `sounds/n_<pc><o>.snd` with `pc = ["c","cs","d","ds","e","f","fs","g","gs","a","as","b"][m % 12]` and `o = floor(m / 12) - 1` |
| The syllable | `["DO","RE","MI","FA","SOL","LA","SI"][d % 7]` |
| On a line, and its ledger line | a line if `step` is even; a ledger line only for steps -2 and 10 (baked into the animations; the back uses `back_note_ledger.png` for those two) |
| Front row of the head's center | `11 - step` (baked into the animations: the code never needs it) |
| Back display | the positions of section 9, all linear in `step` |

### The notes of each clef

A note's sections are `in_<index>` and `rv_<index>` in `notes.anim` (plain), `sharps.anim` or `flats.anim`, with
`<index>` = step + 2. The accidentals a note has in a clef are in brackets.

| Index | Step | Row | Head rows | On | Ledger line | Treble | Bass | Alto | Back y |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 12 | 10 | 1 | 0..2 | ledger line | row 1 | A5 | C4 | B4 | 16 |
| 11 | 9 | 2 | 1..3 | above the staff |  | G5 (G#5, Gb5) | B3 (Bb3) | A4 (A#4, Ab4) | 20 |
| 10 | 8 | 3 | 2..4 | line 5 |  | F5 (F#5) | A3 (A#3, Ab3) | G4 (G#4, Gb4) | 24 |
| 9 | 7 | 4 | 3..5 | space 4 |  | E5 (Eb5) | G3 (G#3, Gb3) | F4 (F#4) | 28 |
| 8 | 6 | 5 | 4..6 | line 4 |  | D5 (D#5, Db5) | F3 (F#3) | E4 (Eb4) | 32 |
| 7 | 5 | 6 | 5..7 | space 3 |  | C5 (C#5) | E3 (Eb3) | D4 (D#4, Db4) | 36 |
| 6 | 4 | 7 | 6..8 | line 3 |  | B4 (Bb4) | D3 (D#3, Db3) | C4 (C#4) | 40 |
| 5 | 3 | 8 | 7..9 | space 2 |  | A4 (A#4, Ab4) | C3 (C#3) | B3 (Bb3) | 44 |
| 4 | 2 | 9 | 8..10 | line 2 |  | G4 (G#4, Gb4) | B2 (Bb2) | A3 (A#3, Ab3) | 48 |
| 3 | 1 | 10 | 9..11 | space 1 |  | F4 (F#4) | A2 (A#2, Ab2) | G3 (G#3, Gb3) | 52 |
| 2 | 0 | 11 | 10..12 | line 1 |  | E4 (Eb4) | G2 (G#2, Gb2) | F3 (F#3) | 56 |
| 1 | -1 | 12 | 11..13 | below the staff |  | D4 (D#4, Db4) | F2 (F#2) | E3 (Eb3) | 60 |
| 0 | -2 | 13 | 12..14 | ledger line | row 13 | C4 (C#4) | E2 (Eb2) | D3 (D#3, Db3) | 64 |

"Back y" is the y of the note's center on the back display. The accidental on the front: a sharp has the note's
row -2..+2, a flat -3..+1 (its bowl is on the note's row); on step 9 the flat is a row shorter (-2..+1).

What `make_art.py` asserts about the music: treble lines E G B D F and spaces F A C E, bottom line E4, top line
F5, middle C on the ledger line below; bass lines G B D F A and spaces A C E G, bottom line G2, top line A3,
middle C on the ledger line above; alto lines F A C E G with middle C on the middle line; middle C is MIDI 60 in
all three; A4 is 440 Hz; the octave number turns at C; a flat and the sharp below it share a file; only black
keys take an accidental; Do Re Mi Fa Sol La Si; one ledger line for steps -2 and 10 and none between.

### Sections

| File | Section | Frames (first..last) | Count | Length | Kind | Bytes |
| --- | --- | --- | --- | --- | --- | --- |
| `treble.anim` | `staff` | 0..1 | 2 | 80 ms | one-shot | 631 |
| `treble.anim` | `ready` | 2..181 | 180 | 7200 ms | loop | 3742 |
| `treble.anim` | `p2` | 182..232 | 51 | 2040 ms | one-shot | 1028 |
| `treble.anim` | `p3` | 233..308 | 76 | 3040 ms | one-shot | 1211 |
| `treble.anim` | `p4` | 309..409 | 101 | 4040 ms | one-shot | 1394 |
| `treble.anim` | `p6` | 410..560 | 151 | 6040 ms | one-shot | 1763 |
| `treble.anim` | `p8` | 561..761 | 201 | 8040 ms | one-shot | 2108 |
| `bass.anim` | `staff` | 0..1 | 2 | 80 ms | one-shot | 372 |
| `bass.anim` | `ready` | 2..181 | 180 | 7200 ms | loop | 3483 |
| `bass.anim` | `p2` | 182..232 | 51 | 2040 ms | one-shot | 769 |
| `bass.anim` | `p3` | 233..308 | 76 | 3040 ms | one-shot | 952 |
| `bass.anim` | `p4` | 309..409 | 101 | 4040 ms | one-shot | 1135 |
| `bass.anim` | `p6` | 410..560 | 151 | 6040 ms | one-shot | 1515 |
| `bass.anim` | `p8` | 561..761 | 201 | 8040 ms | one-shot | 1866 |
| `alto.anim` | `staff` | 0..1 | 2 | 80 ms | one-shot | 533 |
| `alto.anim` | `ready` | 2..181 | 180 | 7200 ms | loop | 3644 |
| `alto.anim` | `p2` | 182..232 | 51 | 2040 ms | one-shot | 930 |
| `alto.anim` | `p3` | 233..308 | 76 | 3040 ms | one-shot | 1113 |
| `alto.anim` | `p4` | 309..409 | 101 | 4040 ms | one-shot | 1296 |
| `alto.anim` | `p6` | 410..560 | 151 | 6040 ms | one-shot | 1665 |
| `alto.anim` | `p8` | 561..761 | 201 | 8040 ms | one-shot | 2010 |
| `notes.anim` | `in_0`..`in_12` | 0..380 | 9 each | 360 ms | one-shot | 321..388 each |
| `notes.anim` | `rv_0`..`rv_12` | 9..402 | 22 each | 880 ms | one-shot | 309..354 each |
| `sharps.anim` | `in_0`..`in_11` | 0..349 | 9 each | 360 ms | one-shot | 648..695 each |
| `sharps.anim` | `rv_0`..`rv_11` | 9..371 | 22 each | 880 ms | one-shot | 475..489 each |
| `flats.anim` | `in_0`..`in_11` | 0..349 | 9 each | 360 ms | one-shot | 568..646 each |
| `flats.anim` | `rv_0`..`rv_11` | 9..371 | 22 each | 880 ms | one-shot | 530..560 each |
| `ui.anim` | `intro` | 0..43 | 44 | 1760 ms | one-shot | 3417 |

In a note file the sections alternate: `in_0`, `rv_0`, `in_1`, `rv_1`, ... `notes.json` (`files`) has the first
and last frame of every one.

| File | Size | Frames | Sections | Bytes |
| --- | --- | --- | --- | --- |
| `src/animations/treble.anim` | 72x16 | 762 | 7 | 12042 |
| `src/animations/bass.anim` | 72x16 | 762 | 7 | 10257 |
| `src/animations/alto.anim` | 72x16 | 762 | 7 | 11356 |
| `src/animations/notes.anim` | 72x16 | 403 | 26 | 9020 |
| `src/animations/sharps.anim` | 72x16 | 372 | 24 | 14112 |
| `src/animations/flats.anim` | 72x16 | 372 | 24 | 14441 |
| `src/animations/ui.anim` | 72x16 | 44 | 1 | 3489 |

Seven files, 74717 bytes. Region of each section:

| Section | Kind | Region it lights | What it shows |
| --- | --- | --- | --- |
| `staff` | one-shot, 2 equal frames | x 0..41 | the clef and the five lines, still |
| `ready` | loop | x 0..41 | the same; a pale note drifts from x 37 to x 11 along step 1, then step 6, then step 3, a px every second frame, one every 2.4 s |
| `p<n>` | one-shot, n s + 1 frame | x 0..41, and x 44..71 on rows 7, 8 | the staff; n pips 2x2, 3 px apart, centered on the zone. Each second the right-most turns white for 3 frames and then dim. The last frame has every pip dim |
| `in_<index>` | one-shot | x 17..41, the note's rows | frame 0 nothing; frames 1..5 the note 13, 8, 4, 2, 1 px right of its place; frames 6, 7 at its place, pale; frame 8 at rest, amber |
| `rv_<index>` | one-shot | x 17..38, and x 67..71 on rows 3..9 | frame 0 the amber note; frames 1, 2 white; from 3 sky blue, and the big sign for a sharp or a flat; arcs on at frames 3, 6, 9 and off at 15, 17, 19; frames 19..21 the blue note at rest |
| `intro` | one-shot | x 9..62, rows 1..13 | the wordmark (dim for 3 frames, then ivory) over one staff line; an amber note rides the line from right to left (frames 6..33); the last two frames are empty |

### Cues (`cues` in `notes.json`)

| Cue | ms | What |
| --- | --- | --- |
| `intro_ms` | 1760 | the intro's length |
| `in_ms` | 360 | a question's section |
| `in_landed_ms` | 240 | the note is at its place from here on |
| `rv_ms` | 880 | an answer's section |
| `rv_name_ms` | 120 | the big sign comes on; the name should be up by then |
| `reveal_hold_ms` | 2000 | with a pace: from the answer's draw resolving to the next note's draw |
| `reveal_lead_ms` | 150 | with a pace: the answer's draw is sent this long before the last pip goes out |
| `start_guard_ms` | 400 | a second Start `short` this soon is ignored |
| `wheel_after_ok_ms` | 200 | a wheel step this soon after an OK press is ignored |
| `clef_pause_ms` | 600 | the new clef's empty staff, before its first note |
| `tone_ms` | 500 | a tone's length |

### Palette of the animations

| Color | Use |
| --- | --- |
| `#80745CFF` | the five staff lines; a countdown pip that is spent; the wordmark as it fades, and the line under it |
| `#F2E6C8FF` | the clef; a ledger line; a pip that is left; the wordmark; the notes that drift over the ready screen |
| `#FFB81AFF` | the question: the note you are asked, and its sharp or flat |
| `#FFF1B8FF` | the note for two frames as it lands |
| `#FFFFFFFF` | the note for two frames as the answer comes; a pip in its last three frames |
| `#3FD0FFFF` | the answer: the note once revealed, the arcs that ring out of it, the big sharp or flat beside its name |

### Pictures

| File | Size | What |
| --- | --- | --- |
| `src/images/back_staff_treble.png`, `_bass`, `_alto` | 92x80, gray + alpha | five lines 8 px apart (y 24..56) and the clef, drawn as curves and averaged down |
| `src/images/back_note.png` | 13x9, gray + alpha | a whole note |
| `src/images/back_note_ledger.png` | 23x9, gray + alpha | a whole note on its ledger line |
| `src/images/back_sharp.png` | 9x23, gray + alpha | a sharp; its middle is on the note's line or space |
| `src/images/back_flat.png` | 8x21, gray + alpha | a flat; its bowl (row 15 of the picture) is on the note's line or space |
| `src/images/icon_source.png` | 16x16 RGBA | an amber note with its stem on three staff lines, in 2x2 blocks: the 8x8 icon made from it is exact |

The back pictures use only the 16 grays and alpha 0 or 255 (asserted). In the cards there are no pictures on the
front display: everything there is an animation or the firmware's text. The tunes' pictures are in section 23.

### Sounds

| File | Length | When | Character |
| --- | --- | --- | --- |
| `n_ds2.snd` .. `n_a5.snd`, 43 files | 500 ms each (44100 bytes) | with the answer | the note itself: a soft plucked tone, between a music box and an electric piano |
| `go.snd` | 240 ms | Start on the ready screen: a run begins | two soft plucked notes going up a fifth |
| `stop.snd` | 240 ms | Start held: the run ends, back to the ready screen | the same two notes coming down |
| `miss.snd` | 180 ms | OK: the note is marked as missed | one low, round, short note: a shrug, not a buzzer |
| `pace.snd` | 30 ms | a wheel step changes the pace | a dry little click |
| `clef.snd` | 220 ms | treble and bass: the clef has changed; and Start held between runs: the other mode | three quick light notes, a turn |
| `tick.snd` | 40 ms | a tune at a tempo: every beat | a dry woodblock |
| `tock.snd` | 40 ms | a tune at a tempo: every beat of the count-in | the same block a fifth higher |
| `fine.snd` | 520 ms | the end of a tune | two soft notes up to the octave, with the third under the last: a bow |

## 13. To check on the bar

Assumptions the emulator or the hardware has to confirm; each is one number or one line to turn. These are the
cards' (all still open or confirmed as noted); the tunes' are in section 24.

1. **Two animations at once: test this before writing anything else.** A clef's file under (`z_index: 1`), a
   note's file over (`z_index: 2`), both 72x16 at 0, 0. Coin Flip's two dice are drawn this way on the real bar,
   so two animations in one draw and transparent px showing the layer below are known to work. What Coin Flip
   does not show is a lit px over a lit px: here the note's head covers the staff line, and the firmware has
   drawn overlapping rectangles in the wrong order before. The test: `treble.anim` `staff` with `notes.anim`
   `in_4` over it (G4, on the second line). Right is an amber head 5 px wide on row 9 with no gray in it, in the
   emulator and on the bar. If the line shows through the head, try the elements in the other order; if nothing
   helps, stamp the staff into the note files (`on_staff` in `make_art.py` does it for the sheets). That takes
   one file per clef and accidental, nine files of 24 or 26 sections and about 25 KB each, to stay inside the
   50 KB and 29 sections a file is held to here; the pips then become a small animation of their own at x 44.
2. **A one-shot that has ended keeps its last frame**: `in_`, `rv_`, `p<n>` and the two-frame `staff` all rely on
   it, as Throwdown and Morsel do.
3. **Both layers start on the same frame** when they are in one draw. If the pips run visibly ahead of or behind
   the answer, turn `reveal_lead_ms`.
4. **The staff's brightness.** `#80745C` has to be clearly there and clearly dimmer than the amber note on the
   real LEDs. It is one constant (`STAFF`); the clef (`IVORY`) should stay the brighter of the two.
5. **Line or space at reading distance.** One step is one LED row. `tools/sheets/neighbors.png` shows it holds at
   1x and 2x on a screen; on the real bar, check E4 against F4 and B4 against C5 from a meter away.
6. **The low tones on the bar's speaker.** The bass clef goes down to 78 Hz; the tones lean on their overtones
   (section 11). If E2..B2 are too thin or too quiet, raise `SPEAKER_FLOOR_HZ` or the level in `make_sounds.py`.
7. **Text positions**: the name must end at x 65 (one dark column before the sign at x 67) on rows 3..9, and
   `AGAIN` must sit on rows 11..14. Check with a screenshot of `SOL` beside a sharp and shift `x` or `y` by one
   if not. The small `s` of `4s` is assumed to exist in `bold`.
8. **The LED**: whether `#00000000` turns it off, and whether it stays lit between draws.
9. **A tone still sounding when another sound starts** (OK right after the answer plays `miss.snd` over the
   tone): assumed to cut it or mix, not to fail.
10. **Size**: 2 MB of sounds. If installs are slow or the catalog has a limit, shorten `TONE_SECONDS` (0.35 s is
    1.4 MB) before cutting notes.
11. **OK's wobble**: whether pressing OK ever turns the wheel. If never, drop the 200 ms rule of section 2.

## 14. Left out

- **Hearing the player.** No microphone: the player judges, the bar only keeps the misses they mark.
- **More than one ledger line.** The 16 rows hold the staff and one ledger line each side: treble C4..A5, bass
  E2..C4, alto D3..B4. The violin's G3, A3 and B3, the guitar's low E3 to B3 and the flute's notes above A5 do
  not fit.
- **Accidentals on the highest place** (A5, bass middle C, alto B4): the sign would be cut off.
- **Key signatures, naturals, double sharps and flats, E# B# Cb Fb.**
- **In the cards: a run of notes, rhythm, note lengths.** One note at a time there. Notes in a row are the tunes
  (section 15).
- **The grand staff** (both clefs at once): "Treble and bass in turn" asks them one after the other.
- **Tenor clef, movable do, the German H and B.**
- **Transposing for the eye.** The staff always shows the written note; only the answer's tone is transposed.
- What the tunes leave out is in section 24.

## 15. Tunes: what the mode is built around

Tunes is the app's main mode: a melody to read and play, its notes in a row as in sheet music. The cards of
sections 1 to 14 are the second mode. `tools/songs.json` is this mode's data; `tools/sheets/mock-melody-front.png`
and `mock-melody-back.png` show every screen, `tune-<id>.png` every page of every tune, `melody-notes.png` every
note picture in its three states, `anim-melody-*.png` the runner and the final barline.

- **The same staff, all the way across.** Lines on rows 3, 5, 7, 9, 11 from x 0 to x 71, the cards' G clef at the
  left, the cards' note head (5x3, its widest row on the note's own row). One step is one row, a ledger line for
  C4 and A5: C4 to A5, treble clef only.
- **Distance is time.** There are no stems, beams or rests. A note sits where it starts: a page is cut into equal
  **units** (an eighth each; a sixteenth each if the tune has sixteenths), and the gap after a note is its
  length. A rest and a tie are simply more gap.
- **A page is a bar.** The display shows one **page** at a time. `narrow`: 8 units of 7 px (a 4/4 bar in eighths).
  `wide`: 6 units of 10 px (a 3/4 bar in eighths, a 3/8 bar in sixteenths). A beat is always two units.
- **Two ways to move on**, chosen with the tempo: `TAP` is **practice**, the bar waits and Start moves on;
  a number is **tempo**, the tune moves on by itself at that many beats a minute.
- **In practice the note to play is amber**, as in the cards. The notes behind it are a dim sky blue (they have
  had their answer), the notes ahead ivory.
- **At a tempo nothing is recolored. A runner shows the place:** an amber dash 5 px wide on row 15, under the
  staff, sliding at a constant speed from the first unit to the end of the page, then again. Because distance is
  time, the runner is under each note exactly when that note is due. It is a looping section of an animation, so
  the firmware moves it at 25 fps and **the code draws nothing per note**.
- **At a tempo the page turns in halves.** When the runner is in the right half, the left half already shows the
  next page; when the runner comes round to the left, the right half follows. What is being played is never
  touched, each turn changes at most four pictures, and the eye has two beats ahead in `narrow`; in `wide` it is
  one beat for the left half, which is little at the fast tempos (section 17 has the numbers, section 24 a cure).
- **In practice the page turns whole**, as on paper, when its last note is left.
- **One picture per note**, with its sharp or flat and its ledger line inside it, over the staff animation. No
  key signature: every note that needs a sign carries it.
- **The bar still never judges.** In practice it plays each note as the player leaves it, so the ear checks. At a
  tempo it only clicks.

## 16. Tunes: controls, and how the two modes swap

The states are in section 17. `READY` here is the tunes' ready screen (`TUNE_READY`).

| Input | `TUNE_READY` | `PRACTICE` (tempo `TAP`) | `COUNT`, `PLAY` (a tempo) | `FINE` |
| --- | --- | --- | --- | --- |
| **Start** `short` | play the tune: `PRACTICE` at `TAP`, else `COUNT` | the next note; the bar plays the note just left. On the last note: `FINE` | this bar again, after a count-in. In `COUNT`: the bar before | `TUNE_READY` |
| **Start** `long` | **the other mode**: the cards' `READY` | stop: `TUNE_READY` | stop: `TUNE_READY` | `TUNE_READY` |
| **Wheel** step | the tune; after OK, the tempo | clockwise the next note, counterclockwise the note before, silently | the tempo, one step; then a count-in on the bar that was playing | `TUNE_READY` (the step is not used) |
| **OK** `short` | swaps what the wheel sets: tune or tempo | this bar again: its first note. Already there: the bar before | nothing | `TUNE_READY` |
| **Back** `short` | save, quit | save, quit | save, quit | save, quit |

- **The mode switch is Start held on a ready screen**, in both directions: tunes' `TUNE_READY` to the cards'
  `READY` and back. It plays `clef.snd`, saves the mode, and the app opens in it next time (the first time: tunes).
  This replaces "nothing" in the cards' table of section 2. Act on `long` once and ignore the `repeat`s that
  follow every 150 ms while Start stays down. There is no `mode` setting: a setting cannot be changed from the bar.
- **The tune wheel** goes round: the ten tunes of section 20 in their order, then `MY TUNE`, then the first again.
- **The tempo wheel** stops at both ends: `TAP`, 50, 60, 75, 100, 125. Clockwise is faster. In `COUNT` and `PLAY`
  it stops at 50: `TAP` is only on the ready screen. The tempo is one value for all tunes and is saved.
- **What the wheel sets is ivory**, the other of the two is dim. The wheel is on the tune each time the app opens.
- **Start guard** (400 ms, as in section 2) in `TUNE_READY`, `COUNT` and `PLAY`. **None in `PRACTICE`**: there
  every Start is a note. If several arrive during one draw, the cursor moves by all of them, one draw shows where
  it is, and only the last note left is played.
- **The wheel in `PRACTICE`** moves the cursor without a tone and without counting anything; it stops at the first
  and at the last note and never ends the tune. A burst of steps is one draw.
- **`MY TUNE` with no notes in it** cannot be played: Start gives `miss.snd` and nothing else, and the back
  display says how to type one.
- OK may turn the wheel a step: the 200 ms rule of section 2 holds here too.

## 17. Tunes: states and timing

| State | Lower layer (`melody.anim`) | Note slots | Code's text on the front | Ends when |
| --- | --- | --- | --- | --- |
| `TUNE_READY` | none | none | title, tempo, `BPM`, the tune's number | Start |
| `PRACTICE` | `staff` | the page of the note to play: `done`, one `now`, `next` | none | Start on the last note; Start held |
| `COUNT` | the runner, `<layout><bpm>`, looped | the page to start on, `done`; it turns `next` in halves | none | one page's time: `PLAY` |
| `PLAY` | the same element, never sent again | `next`; in halves, the page after | none | the tune's end: `FINE`; Start held |
| `FINE` | `fin` (one-shot: the final barline) | the last page, all `done` | none | 4000 ms, or any input: `TUNE_READY` |

```
INTRO -> TUNE_READY -Start, TAP-> PRACTICE -Start on the last note-> FINE -> TUNE_READY
         TUNE_READY -Start, a tempo-> COUNT -one page-> PLAY -the end-> FINE
         COUNT, PLAY -Start-> COUNT (this bar; from COUNT the bar before)     -wheel-> COUNT (new tempo, this bar)
         PRACTICE, COUNT, PLAY -Start held-> TUNE_READY
         TUNE_READY -Start held-> READY (cards) -Start held-> TUNE_READY
any state -Back short-> save, quit
```

`INTRO` is the one of section 4; it ends in the ready screen of the saved mode.

### Practice

- The cursor is a note's number, 0 at the first. The page shown is that note's page, whole.
- **Start:** the note at the cursor becomes `done`, the next one `now`; one draw. When that draw resolves, the bar
  plays the tone of the note just left (the `tone` setting, section 7), unless a newer Start is already waiting.
  The back display names it (section 19).
- A new page: every slot is sent again (the new page's notes; slots without a note are taken away).
- Start on the last note: its tone, then `FINE`.

### At a tempo

`P` is a page's time: `page_frames[layout][bpm]` frames of 40 ms (table in section 23). `U = P / units` is a
unit, `B = 2 U` a beat. `s` is the page to start on (0, or the page that was playing).

1. **The first draw** puts up the runner loop under a new element id, and the slots of page `s` in `done`.
   `t0` is when that draw resolves: the loop starts on that frame (the assumption of section 13.3).
2. **Everything after is at an absolute time** from `t0`, read from `Date.now()`. A timer that fires late does
   its job late and does not move the ones after it. The runner element is never sent again.
3. **Pass `k`** is the runner's k-th time across, `t0 + k P` to `t0 + (k + 1) P`. Pass 0 is the count-in
   (`COUNT`); pass `k >= 1` plays page `s + k - 1` (`PLAY`).
4. **The click** (setting `click`): at `t0 + i B` for every beat `i`: `tock.snd` in pass 0, `tick.snd` after.
   One `AudioPlay` a beat at most, and no tones.
5. **The left half turns** right after the click on unit 4 of a pass (`t0 + k P + 4 U`; 4 in both layouts: the
   first beat at or after half way): the left slots (units 0..3 narrow, 0..2 wide) get the left notes of page
   `s + k`, as `next`. In pass 0 that is page `s` itself: its left half turns from `done` to `next`. On the last
   page there is no page after it: nothing is sent.
6. **The right half turns** right after the click that starts pass `k >= 1` (`t0 + k P`): the right slots (units
   4..7 narrow, 3..5 wide) get the right notes of page `s + k - 1`, as `next`, and the back display's bar number
   changes in the same draw.
7. **The end** is at `t0 + P + (end - s * units) U`, with `end` the tune's length in units (`end` in
   `songs.json`): the `FINE` draw. No turn is sent in the last half page before it.

A turn draw is sent just after a click and has a whole beat before the next one: at the fastest tempo a beat is
480 ms, and a draw takes 100 to 330 ms. The notes it changes are never the ones being played: when the left half
turns the runner is in the right half, and the other way round.

**How far ahead the eye can read**: from a half being up (its draw done, 100 to 330 ms after it was sent) to the
runner reaching it.

| Tempo | `narrow`, both halves (2 beats) | `wide`, left half (1 beat) | `wide`, right half (1.5 beats) |
| --- | --- | --- | --- |
| 50 | 2070..2300 ms | 870..1100 ms | 1470..1700 ms |
| 60 | 1670..1900 ms | 670..900 ms | 1170..1400 ms |
| 75 | 1270..1500 ms | 470..700 ms | 870..1100 ms |
| 100 | 870..1100 ms | 270..500 ms | 570..800 ms |
| 125 | 630..860 ms | 150..380 ms | 390..620 ms |

`narrow` is comfortable everywhere. In `wide` (Amazing Grace, Greensleeves, Minuet, Für Elise) the first half of
the next bar comes up only a beat before it is due: fine up to 75, short at 100 and 125. The mock-ups are still
pictures and cannot show this; it is one of the first things to try on the bar (section 24.3), and the cure is
there.

- **An empty slot at a tempo** is the picture `images/m_none.png` (one clear px) under the slot's id, so a turn is
  one draw and nothing has to be cleared (a clear is a second request). In `PRACTICE` a slot without a note is
  simply left out.
- **Never send a draw that changes only the LED** while the runner loops: the screen helper resends the first
  element with it, and that may start the loop again. Nothing in `COUNT` or `PLAY` changes the LED.
- **Start (this bar again)** and **the wheel (a new tempo)** are step 1 again: a new loop under the other id, a
  new `t0`, all timers of the old one dropped.
- **If a draw fails**, the screen helper clears the display and sends everything again, and the runner starts
  over. Treat that as step 1 too: a count-in on the page that was playing, with a new `t0`.
- **A pickup** (Amazing Grace, Greensleeves, Für Elise) is the end of page 0: the units before it are empty, so
  the count-in and the empty units together give the player a bar and a bit.

## 18. Tunes: front display, 72x16

| Columns | Rows | Whose | What |
| --- | --- | --- | --- |
| 0..71 | 3, 5, 7, 9, 11 | lower layer | the five lines, the whole width |
| 1..9 | all | lower layer | the G clef of the cards, in front of the lines |
| from 14 | the note's rows | note slots | unit `u` has its head at x `14 + px * u` .. `+4`: narrow 14, 21, 28, 35, 42, 49, 56, 63; wide 14, 24, 34, 44, 54, 64. A sharp or a flat is the 3 columns ending a column before the head; a ledger line is a column longer than the head on each side |
| 14..71 | 15 | lower layer, runner sections | the runner, 5 px, at x `14 + px * units * frame / frames` (rounded down). In `wide` it runs off the right edge for the last frames of a page |
| 68, and 70..71 | 3..11 | lower layer, `fin` | the final barline: a thin line and a thick one. They come on white and settle to ivory in 8 frames |

A note's row is `11 - step`, as in section 8.

### Elements

| Element | Id | What |
| --- | --- | --- |
| Lower layer | `m0`, `m1` in turn | animation `animations/melody.anim`, `x: 0, y: 0, z_index: 1`. Section `staff` (`loop: false`), `n50`..`n125` or `w50`..`w125` (`loop: true`), or `fin` (`loop: false`) |
| Note slot | `h0`..`h7`: `h<unit>` | image `images/m_<shape>_<state>.png`, `x: 14 + px * unit + dx`, `y: 11 - step + dy`, `align: top_left`, `z_index: 2`. `x` and `y` are in each note's row of `songs.json`; `dx`, `dy` and the sizes are in section 23 |
| Title | `mt` | text, font `small`, `x: 36, y: -1`, `align: top_mid` (glyphs on rows 1..5): `ODE TO JOY`. The longest, `TWINKLE TWINKLE`, is 63 px (asserted with the font's measured widths) |
| Tempo | `mv` | text, font `bold`, `x: 0, y: 6` (rows 8..14): `TAP`, `50`, `60`, `75`, `100`, `125` |
| Tempo's unit | `ml` | text `BPM`, font `tiny`, `x: 15` after two digits, `22` after three, `y: 10` (rows 11..14), `#80745CFF`. Not at `TAP` |
| Tune's number | `mn` | text, font `tiny`, `x: 71, y: 10`, `align: top_right`, `#80745CFF`: `3/11` |

`mt` is ivory and `mv` dim while the wheel sets the tune; the other way round after OK.

The three states of a note picture:

| State | Head and sign | Ledger line | Where |
| --- | --- | --- | --- |
| `next` | ivory `#F2E6C8FF` | ivory | not played yet; and every note at a tempo |
| `now` | amber `#FFB81AFF` | ivory | the note to play, in `PRACTICE` |
| `done` | dim sky `#2C8AAAFF` | dim ivory `#80745CFF` | played, in `PRACTICE`; the page waiting in `COUNT`; the last page in `FINE` |

### What is drawn when

| Event | Elements that change | Requests |
| --- | --- | --- |
| Start held on a ready screen | the other mode's ready screen in place of this one; back | 1 draw (+ clear) |
| Wheel in `TUNE_READY` | `mt`, `mn` (the tune) or `mv`, `ml` (the tempo); back lines | 1 draw |
| OK in `TUNE_READY` | `mt`, `mv` (their colors); back lines 3, 4 | 1 draw |
| Start at `TAP` | lower = `staff`; the slots of page 0 (at most 6 in the built-in tunes, 8 possible); the texts removed; back: the book | 1 draw (+ clear) |
| **`PRACTICE`: a note step on the same page** | **2 slots** (the old one `done`, the new one `now`); back: `b_c`, `b_n`, `b_o` | 1 draw of 5 elements, then the tone |
| `PRACTICE`: a step onto a new page | every slot of the new page; back: `b_c`, `b_n`, `b_o`, `b_p0`, `b_p1`, and on every second page the back's 16 slots | 1 draw (+ clear of the slots now empty), then the tone |
| Start at a tempo, or again, or the wheel | lower = the runner loop; the slots of page `s`, `done`; back: text | 1 draw (+ clear) |
| **A tempo: per note** | **nothing** | none |
| A tempo: per beat | nothing | 1 `AudioPlay` (none with `click` off) |
| A tempo: the left half turns, once a page | the left slots: at most 4 (narrow), 3 (wide) | 1 draw |
| A tempo: the right half turns, once a page | the right slots: at most 4, 3; back: `b_c` | 1 draw |
| The end | lower = `fin`; the page's slots `done`; LED; back: text | 1 draw (+ clear), then `fine.snd` |

Pass the lower layer's element unchanged in every frame of a state, so that the screen helper does not send it.

## 19. Tunes: back display

Everything stays in x 0..136, text colors as in section 9.

### `TUNE_READY`: text only

`b_t` is `PRIMA VISTA` in `bold` at 0, 0; lines `b_l1`..`b_l7` in `small` at y 12, 21, 30, 39, 48, 57, 66, as in
section 9.

| Line | Text | Color |
| --- | --- | --- |
| 1 | `3/11  ODE TO JOY` | bright |
| 2 | `BEETHOVEN, 1824  62 NOTES` (`by` and the number of notes; `MY TUNE`: `23 NOTES`) | plain |
| 3 | `WHEEL  TUNE`; after OK `WHEEL  TEMPO: 75` (or `TEMPO: TAP`) | bright |
| 4 | `OK  WHEEL SETS THE TEMPO`; after OK `OK  WHEEL PICKS THE TUNE` | bright |
| 5 | `START  PLAY, NOTE BY NOTE` at `TAP`; else `START  PLAY AT 75` | bright |
| 6 | `HOLD START  NOTE CARDS` | bright |
| 7 | `PLAYED 4X  TOP 75  TODAY 2` (`TOP` only once the tune was finished at a tempo). For `MY TUNE`, before that: what the reader did with the text (section 20) | quiet |

`MY TUNE` with no notes: line 2 `NO NOTES YET. TYPE THEM IN`, line 3 `THE APP'S SETTINGS, LIKE` (both plain),
line 4 `G4/8 C5/4 Eb5/8 D5/2` (bright), line 5 nothing, line 6 `HOLD START  NOTE CARDS`, line 7
`WHEEL  ANOTHER TUNE` (bright).

The cards' ready screen (section 9) says the way back on its line 3: `HOLD START  STOP / TUNES`.

### `PRACTICE`: the open book

Two pages side by side, small, for whoever sits on that side and for looking ahead: pages `2j` and `2j + 1`, with
`j = floor(page / 2)` of the note to play.

| Element | Id | Where |
| --- | --- | --- |
| Title | `b_t` | font `small`, `x: 0, y: 0`, bright |
| Count | `b_c` | font `small`, `x: 136, y: 0`, `align: top_right`, plain: `NOTE 6/62` (the note to play) |
| The two staves | `b_staff` | image `images/back_staff_mn.png` (narrow) or `back_staff_mw.png` (wide), 137x34, `x: 0, y: 11`, `z_index: 0`: five lines 4 px apart (y 19, 23, 27, 31, 35), a small G clef, a thin line between the pages at x 70 (narrow) or 74 (wide) |
| A note | `g0`..`g15`: `g<unit + 8 * (page % 2)>` | image `images/bm_<shape>.png`, `x: 14 + px * unit + (px * units + 7) * (page % 2) + dx`, `y: 35 - 2 * step + dy`, `z_index: 1` (`dx`, `dy` in section 23) |
| Page numbers | `b_p0`, `b_p1` | font `small`, `align: top_mid`, `y: 47`, `x: 38` and `101` (narrow), `40` and `107` (wide): the page's number from 1 (a pickup's page is 1); bright for the page in play, quiet for the other |
| The note just left | `b_n` | font `bold`, `x: 0, y: 54`, bright: its name as in section 9, `D#5` (letters) or `RE#` (solfège). Nothing before the first Start |
| Its other name | `b_o` | font `small`, `x: 30, y: 58`, plain: `RE#` under letters, `D#5` under solfège |
| Hint | `b_h` | font `small`, `x: 0, y: 70`, quiet: `START NEXT  OK BAR AGAIN` |

All notes on the back are one gray: the amber cursor is on the front only, so a note step changes three texts
there and no picture.

### `COUNT`, `PLAY`, `FINE`: words only

A draw delays the click, so at a tempo the back shows no notes.

| Element | Id | `COUNT`, `PLAY` | `FINE` |
| --- | --- | --- | --- |
| Title | `b_t`, `small`, 0, 0 | the title | the title |
| Count | `b_c`, `small`, `x: 136, y: 0`, `top_right`, plain | `BAR 7/16`: the page in play, from 1, of all pages. A page is a bar here, and a pickup's page counts: Greensleeves and Amazing Grace show 17, Für Elise 9 | nothing |
| Big | `b_n`, `bold`, `x: 0, y: 14`, bright | `100 BPM` | `FINE` |
| Line 1 | `b_l1`, `small`, y 34 | `COUNT IN` (bright), then `PLAYING` (plain) | `62 NOTES AT 100`, or `62 NOTES, NOTE BY NOTE` (bright) |
| Line 2 | `b_l2`, y 46 | `START  THIS BAR AGAIN` | `PLAYED 5X  TOP 100  TODAY 3` (plain) |
| Line 3 | `b_l3`, y 55 | `WHEEL  FASTER, SLOWER` | `START, WHEEL  THE TUNES` |
| Line 4 | `b_l4`, y 64 | `HOLD START  STOP` | nothing |

`COUNT IN` becomes `PLAYING` in the draw that turns the right half at the start of pass 1.

## 20. The tunes, and the text they are written in

### The built-in tunes

Ten tunes, all in the public domain: traditional, or by composers dead for more than 150 years. Each is one
melody line in my own arrangement of the notes of its source, easiest first. No tune under copyright can ship
(the Godfather theme, a film or pop song): that is what `MY TUNE` is for, typed in by the player for their own use.

| # | Tune | By | In | Bars | What to read in it |
| --- | --- | --- | --- | --- | --- |
| 1 | Twinkle Twinkle | French tune, 1761 | C major, 4/4 | 12 | steps and one leap, C4 to A4 |
| 2 | Frère Jacques | French round | G major, 4/4 | 8 | eighths, D4 below the staff |
| 3 | Ode to Joy | Beethoven, 1824 | G major, 4/4 | 16 | dotted quarter and eighth; the tie over the bar line in bar 12 |
| 4 | Jingle Bells (chorus) | traditional | C major, 4/4 | 16 | repeated notes, middle C on its ledger line, rests |
| 5 | Yankee Doodle | traditional | F major, 4/4 | 8 | one B flat |
| 6 | Amazing Grace | New Britain, 1829 | G major, 3/4 | 16 + pickup | three beats, a pickup, long notes |
| 7 | Canon in D (violin I, the first 4 bars) | Pachelbel | D major, 4/4 | 4 | F sharp and C sharp, the top of the staff |
| 8 | Greensleeves | English, 16th century | A minor, 3/4 | 16 + pickup | G sharp and F sharp, dotted rhythm |
| 9 | Minuet in G (bars 1 to 16) | Petzold, 1725 | G major, 3/4 | 16 | running eighths up to G5 |
| 10 | Für Elise (to the first ending) | Beethoven, 1810 | A minor, 3/8 | 8 + pickup | sixteenths, D sharp, the leap down to C4 |

Titles on the bar are in capitals without accents (`FRERE JACQUES`, `FUR ELISE`). The app opens on Ode to Joy the
first time. Section 23 has every tune as text and the generator's table.

**How every note is checked.** In `make_art.py` a tune is written twice: as bars in this app's format (`bars`),
and as the notes of a published score in that score's own notation (`ref`, LilyPond, with `moved` semitones and a
`stretch` of the note values where the tune is set in another key or in shorter values). A comment line above
each names the source. The generator compares the two note by note, key and length (asserted), checks that every
bar is full, that the short text reads back as the same notes, that nothing was respelled or moved by the layout,
and that no two pictures ever share a px. A second, separate reading of published scores is asserted bar by bar
in `TUNE_FACTS`. What differs from a source on purpose is in `changes`:

- **Minuet in G**: no mordents; the grace note of bar 8 is played as a quarter B, the A after it as a half.
- **Jingle Bells**: the long notes of bars 4 and 12 are a half and a half rest, the last a dotted half and a
  rest. It is listed as traditional: the chorus as sung today is not the one of Pierpont's 1857 song.
- **Ode to Joy**: the sung form, with the third note of the scale coming a beat early in bar 12 and tied over.
- **Greensleeves**: F sharp in bars 2 and 10 (some versions have F); the last A fills two bars.
- **Yankee Doodle** has the weakest sources (user-contributed scores only): the first to drop if one must go.

### The format

One format for the built-in tunes and for the player's own, read by one parser.

| Token | Means |
| --- | --- |
| `G4/8` | a note: a letter `A`..`G`, then `#` or `b` if any, then the octave, then `/` and the value. `C4` is middle C; the octave turns at C |
| `/1 /2 /4 /8 /16` | whole, half, quarter, eighth, sixteenth. A dot after it makes it half as long again: `/4.` |
| `G` or `G5` or `G/2` | octave and value stay as they were until one is written again. At the start they are 4 and `/4` |
| `-` (or `_`, `R`), `-/2` | a wait: a rest, or the rest of a tied note. The gap before the next note grows. Its value stays too |
| `3/4` | the meter, before the first note. Without one: `4/4` |
| `\|` | a bar line. The first one ends the pickup; the others are for the writer's eye and are ignored |
| space, comma, semicolon | between tokens |

Capitals or not is the same (`eb5`, `EB5`: E flat 5). Examples: `G4/8 C5/4 Eb5/8 D5/2`, and with a pickup and
three beats `3/4 G4/4 | C5/2 Eb/8 D | C/4 Ab4 Bb | G/2.`

### What happens with what the player types

The app never refuses a tune and never stops on one. `songs.json` has these cases with their results (`tests`).

| Typed | What the app does | What the player sees |
| --- | --- | --- |
| A token that is no note (`H4`, `play`), a value that is none (`E/3`), a dotted sixteenth | skips it: it takes no time | ready screen, back, line 7: `SKIPPED 2: H4 E/3` (the first ones that fit, then `...`) |
| Nothing, or no note at all | `MY TUNE` stays on the wheel but cannot be played | the back says how to type one |
| A tune too low or too high (`C3 E3 G3`) | moves all of it by octaves, to where most of it fits C4..A5 (the smaller move if two are equal) | line 7: `MOVED 1 OCTAVE UP` |
| Single notes still outside C4..A5 | brings each back by octaves | they are simply on the staff |
| More than 128 notes | keeps the first 128 | line 7: `128 OF 140 NOTES` |
| A flat above E flat 5 (`Gb5`, `Ab5`) | writes it as the sharp below (`F#5`, `G#5`): a flat would stick out of the display | the sharp |
| `E#`, `B#`, `Cb`, `Fb` | writes the white key (F, C, B, E) | the plain note |
| A sharp or flat right after a note one unit before it | lays the whole tune out `wide`, 6 units a page: at 7 px the sign would touch the note before it | pages of three beats, even in 4/4 |
| Bar lines in the wrong places | nothing: pages are counted from the meter and the pickup | the tune, cut at regular bars |
| A meter that is not three beats (`2/4`, `5/4`) | pages of 8 units; of 6 units if the bar's units divide by 3 (`3/4`, `6/8`, `3/8`, `9/8`) | a page is not always a bar |
| Text longer than a field | goes on in `my_tune_2`: the two are joined with a space | |

Line 7 shows the first of these that applies: skipped, the 128, moved; else the `PLAYED` line.

## 21. Tunes: sounds, LED, numbers kept

- **`tick.snd`**: every beat in `PLAY`. **`tock.snd`**: every beat of the count-in, the same woodblock a fifth
  higher. Both 40 ms, both under the `click` setting. They are short and dry on purpose: `AudioPlay` blocks, and
  a click has to be over before the next thing.
- **`fine.snd`** (520 ms): the end of a tune, played when the `FINE` draw resolves. Under `sound`.
- **The tones** (section 11): in `PRACTICE` only, the note just left, moved by the `tone` setting as in section
  7. `off` plays nothing. At a tempo no tone is played: the player is the one playing.
- `go.snd`: Start in `TUNE_READY` at `TAP`. Not at a tempo: there the count-in is the start. `stop.snd`: Start
  held in `PRACTICE`, `COUNT`, `PLAY`. `pace.snd`: a wheel step in `TUNE_READY` that changes something.
  `clef.snd`: the mode switch. `miss.snd`: Start on an empty `MY TUNE`. All under `sound`.
- **LED**: sky blue `#3FD0FFFF` with the `FINE` draw, off (`#00000000`) with the next ready screen's draw.
  Nothing else in tunes touches the LED.
- **Numbers kept**, per tune: how often it was played to the end (`FINE` reached, either way), and the top tempo
  at which that happened (0 while only note by note). And how many tunes were finished today. The bar cannot
  hear, so "finished" is all it claims.

### Saved

The same key as the cards (`primavista`, `v` still 1); the new fields are optional when read:

```json
{"v":1,"pace":4,"seen":310,"miss":21,"best":34,"day":"2026-12-05","dseen":42,"dmiss":3,"hard":{"t8n":4,"t10n":3,"t0n":2},"mode":"m","tune":"ode","tempo":0,"dtunes":2,"tunes":{"ode":[4,75],"elise":[1,0]}}
```

| Field | What | When missing |
| --- | --- | --- |
| `mode` | `"m"` tunes, `"c"` cards | `"m"` |
| `tune` | the tune's id; `"my"` for the player's | `"ode"`; also if the id is unknown |
| `tempo` | 0 for `TAP`, or 50, 60, 75, 100, 125 | 0; also if it is not on the ladder |
| `dtunes` | tunes finished today (reset with `day`, as `dseen`) | 0 |
| `tunes` | `{id: [times finished, top tempo]}`, at most 11 entries | `{}` |

Write on `FINE`, on the mode switch, on quit, and when the tune or the tempo changed and nothing happened for 5 s.

## 22. Tunes: what the code needs at run time

`tools/songs.json` (38 KB) is the design as data and the expected values of a test, like `notes.json`: too much to
import. The app needs only each tune's `id`, `title`, `by` and `text` (1513 letters for all ten: generate a small
`src/tunes.ts`), the positions of sections 18 and 19, and **one parser**, used for the built-in tunes and for
`MY TUNE` alike. Lay out only the tune that is chosen. The rules, each asserted in `make_art.py` (`mel_parse`,
`mel_layout`):

| Step | Rule |
| --- | --- |
| Split | `\|` is a token of its own; commas and semicolons are spaces; split at spaces |
| Start | octave 4, length 4 sixteenths, time 0, meter 4/4, no pickup |
| `\|` | the first one: the pickup is the time so far (0 if no note yet). Others: nothing |
| Meter | `^(\d+)/(\d+)$`, only before the first note, numerator above 0, denominator one of 1 2 4 8 16 |
| Note | `^([A-Ga-g])([#bB]?)(\d?)(?:/(\d+)(\.?))?$`. A digit sets the octave. Key = `12 * (octave + 1) + [9, 11, 0, 2, 4, 5, 7]["ABCDEFG".indexOf(letter)]`, +1 for `#`, -1 for `b`. The note starts at the time so far |
| Wait | `^[-_Rr](?:/(\d+)(\.?))?$` |
| Value | 1 2 4 8 16 are 16 8 4 2 1 sixteenths, times 1.5 with a dot. Any other value, or a dotted sixteenth: the whole token is skipped. A value given becomes the length; then the time moves on by the length |
| Anything else | skipped, and kept for the `SKIPPED` line |
| The first 128 notes | are kept |
| Unit | a sixteenth if any note starts on an odd sixteenth, or the tune's end or the pickup is odd; else an eighth. All times are then in units |
| Units a page | `bar = numerator * 16 / denominator` in units; 6 if `bar % 3 == 0`, else 8 |
| Pickup | used only if it is above 0 and shorter than a bar |
| Octaves | the move `k` in -5..5 with the fewest keys outside 60..81, then the smallest, then down before up; then each key still outside is moved by 12 until it is inside |
| Lead | `(units - pickup % units) % units` empty units in front, so that the pickup ends page 0. Then `page = floor(at / units)`, `unit = at % units` |
| Step and sign | a white key: its step, no sign. A black key: a flat on the step above if it was typed as a flat and that step is 7 or lower; else a sharp on the step below. `step` as in section 12 with `bottom` 30 |
| Too tight | with 8 units: if a note with a sign has a note one unit before it on its page, or is on unit 4 with a note on unit 3 of the page after (the half turn puts those two side by side): 6 units a page, and lead, page and unit again |
| Picture | `n`, `s`, `f` by sign, plus `l` on steps -2 and 10 (`nl`, `sl`; a flat is never on a ledger line here) |
| Place | front `x = 14 + px * unit + dx`, `y = 11 - step + dy`; back as in section 19 |
| Length | `end` = the time after the last token, in units, plus the lead; `pages = ceil(end / units)` |

A test for the parser: every row of `tests` and every tune's `notes` in `songs.json` (columns in `note_columns`
and `test_columns`).

## 23. Tunes: tables

From `make_art.py --spec`.

### The tunes, as the generator lays them out

| # | Id | Title | Key | Meter | Layout | Pickup | Bars | Notes | Range | Tempo | From the source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `twinkle` | TWINKLE TWINKLE | C major | 4/4 | narrow | 0 | 12 | 42 | C4..A4 | 100 | as written |
| 2 | `frere` | FRERE JACQUES | G major | 4/4 | narrow | 0 | 8 | 32 | D4..E5 | 100 | +2 semitones |
| 3 | `ode` | ODE TO JOY | G major | 4/4 | narrow | 0 | 16 | 62 | D4..D5 | 125 | +5 semitones |
| 4 | `jingle` | JINGLE BELLS | C major | 4/4 | narrow | 0 | 16 | 51 | C4..G4 | 125 | -7 semitones, note values x2 |
| 5 | `yankee` | YANKEE DOODLE | F major | 4/4 | narrow | 0 | 8 | 28 | C4..Bb4 | 125 | -2 semitones, note values x2 |
| 6 | `grace` | AMAZING GRACE | G major | 3/4 | wide | 2 | 16 | 35 | D4..D5 | 75 | as written |
| 7 | `canon` | CANON IN D | D major | 4/4 | narrow | 0 | 4 | 16 | E4..F#5 | 50 | as written |
| 8 | `greensleeves` | GREENSLEEVES | A minor | 3/4 | wide | 2 | 16 | 37 | E4..F#5 | 100 | +2 semitones, note values x2 |
| 9 | `minuet` | MINUET IN G | G major | 3/4 | wide | 0 | 16 | 65 | F#4..G5 | 100 | as written |
| 10 | `elise` | FUR ELISE | A minor | 3/8 | wide | 2 | 8 | 35 | C4..E5 | 125 | as written |

`Pickup` is in units, `Bars` are pages after the pickup's. "From the source" is only the key and the note values;
what else differs is in section 20 (`changes` in `songs.json`). `Tempo` is the tempo the tune is usually taken at,
on the wheel's ladder: no screen uses it, it is there for a later "goal" line.

### The sections of `melody.anim`

| Section | Frames (first..last) | Count | Length | Kind | Bytes |
| --- | --- | --- | --- | --- | --- |
| `staff` | 0..1 | 2 | 80 ms | one-shot | 632 |
| `fin` | 2..9 | 8 | 320 ms | one-shot | 780 |
| `n50` | 10..129 | 120 | 4800 ms | loop | 2148 |
| `n60` | 130..229 | 100 | 4000 ms | loop | 2048 |
| `n75` | 230..309 | 80 | 3200 ms | loop | 1948 |
| `n100` | 310..369 | 60 | 2400 ms | loop | 1848 |
| `n125` | 370..417 | 48 | 1920 ms | loop | 1673 |
| `w50` | 418..507 | 90 | 3600 ms | loop | 2030 |
| `w60` | 508..582 | 75 | 3000 ms | loop | 1955 |
| `w75` | 583..642 | 60 | 2400 ms | loop | 1880 |
| `w100` | 643..687 | 45 | 1800 ms | loop | 1602 |
| `w125` | 688..723 | 36 | 1440 ms | loop | 1428 |

`src/animations/melody.anim`: 72x16, 724 frames, 12 sections, 20224 bytes.

### The pictures

| Shape | What | Front picture (three states) | Size | dx, dy | Back picture | Size | dx, dy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `n` | a head | `images/m_n_next.png`, `_now`, `_done` | 5x3 | 0, -1 | `images/bm_n.png` | 5x5 | 0, -2 |
| `nl` | a head on its ledger line (C4, A5) | `images/m_nl_next.png`, `_now`, `_done` | 7x3 | -1, -1 | `images/bm_nl.png` | 7x5 | -1, -2 |
| `s` | a sharp and a head | `images/m_s_next.png`, `_now`, `_done` | 9x5 | -4, -2 | `images/bm_s.png` | 9x7 | -4, -3 |
| `sl` | a sharp and a head on the ledger line (C#4) | `images/m_sl_next.png`, `_now`, `_done` | 11x5 | -5, -2 | `images/bm_sl.png` | 11x7 | -5, -3 |
| `f` | a flat and a head | `images/m_f_next.png`, `_now`, `_done` | 9x5 | -4, -3 | `images/bm_f.png` | 9x8 | -4, -5 |

### The tunes as text

```
twinkle      C C G G | A A G/2 | F/4 F E E | D D C/2 | G/4 G F F | E E D/2 | G/4 G F F | E E D/2 | C/4 C G G | A A G/2 | F/4 F E E | D D C/2
frere        G A B G | G A B G | B C5 D/2 | B4/4 C5 D/2 | D/8 E D C B4/4 G | D5/8 E D C B4/4 G | G D G/2 | G/4 D G/2
ode          B B C5 D | D C B4 A | G G A B | B/4. A/8 A/2 | B/4 B C5 D | D C B4 A | G G A B | A/4. G/8 G/2 | A/4 A B G | A B/8 C5 B4/4 G | A B/8 C5 B4/4 A | G A D B | - B C5 D | D C B4 A | G G A B | A/4. G/8 G/2
jingle       E E E/2 | E/4 E E/2 | E/4 G C/4. D/8 | E/2 - | F/4 F F/4. F/8 | F/4 E E E/8 E | E/4 D D E | D/2 G | E/4 E E/2 | E/4 E E/2 | E/4 G C/4. D/8 | E/2 - | F/4 F F/4. F/8 | F/4 E E E/8 E | G/4 G F D | C/2. -/4
yankee       F F G A | F A G C | F F G A | F/2 E | F/4 F G A | Bb A G F | E C D E | F/2 F
grace        3/4 D | G/2 B/8 G | B/2 A/4 | G/2 E/4 | D/2 D/4 | G/2 B/8 G | B/2 A/4 | D5/2. | -/2 B4/4 | D5/4. B4/8 D5 B4 | G/2 D/4 | E/4. G/8 G E | D/2 D/4 | G/2 B/8 G | B/2 A/4 | G/2. | -/2
canon        F#5 E D C# | B4 A B C#5 | D C# B4 A | G F# G E
greensleeves 3/4 A | C5/2 D/4 | E/4. F#/8 E/4 | D/2 B4/4 | G/4. A/8 B/4 | C5/2 A4/4 | A/4. G#/8 A/4 | B/2 G#/4 | E/2 A/4 | C5/2 D/4 | E/4. F#/8 E/4 | D/2 B4/4 | G/4. A/8 B/4 | C5/4. B4/8 A/4 | G#/4. F#/8 G#/4 | A/2. | -
minuet       3/4 D5 G4/8 A B C5 | D/4 G4 G | E5 C/8 D E F# | G/4 G4 G | C5 D/8 C B4 A | B/4 C5/8 B4 A G | F#/4 G/8 A B G | B/4 A/2 | D5/4 G4/8 A B C5 | D/4 G4 G | E5 C/8 D E F# | G/4 G4 G | C5 D/8 C B4 A | B/4 C5/8 B4 A G | A/4 B/8 A G F# | G/2.
elise        3/8 E5/16 D# | E D# E B4 D5 C | A4/8 -/16 C E A | B/8 -/16 E G# B | C5/8 -/16 E4 E5 D# | E D# E B4 D5 C | A4/8 -/16 C E A | B/8 -/16 E C5 B4 | A/4
```

The runner tempos are the ones where a page is a whole number of frames in both layouts (asserted), and so is
a beat: that is why the ladder is 50, 60, 75, 100, 125 and not 40, 80, 120.

| Tempo | Beat | Shortest note (a unit) | Page, narrow | Page, wide |
| --- | --- | --- | --- | --- |
| 50 | 1200 ms | 600 ms | 4800 ms | 3600 ms |
| 60 | 1000 ms | 500 ms | 4000 ms | 3000 ms |
| 75 | 800 ms | 400 ms | 3200 ms | 2400 ms |
| 100 | 600 ms | 300 ms | 2400 ms | 1800 ms |
| 125 | 480 ms | 240 ms | 1920 ms | 1440 ms |

A beat is a quarter in every built-in tune but Für Elise, where it is an eighth (three clicks a bar).

Files added for tunes: `src/animations/melody.anim` (20224 bytes), 23 pictures in `src/images/` (2939 bytes:
15 `m_<shape>_<state>.png`, `m_none.png`, 5 `bm_<shape>.png`, `back_staff_mn.png`, `back_staff_mw.png`), three
sounds (`tick.snd` and `tock.snd` 3528 bytes each, `fine.snd` 45864 bytes), and `tools/songs.json`.

## 24. Tunes: to check on the bar, and left out

### To check, the first four before writing the rest

**Tried on the real bar (firmware 1.5.1, Dec 5 2026):** point 1 works: a picture over `melody.anim` draws with
no line through it. Points 2 and 3: a turn shows on the display about 450 ms after its click (the click's
`AudioPlay` plus the draw), still inside a beat at 125. That leaves `narrow` about 0.5 s of reading ahead at 125,
but a `wide` page's first beat would come up just as it is due, so **`wide` pages turn in three parts** (the cure
of point 3), as `src/main.ts` does. Point 4 (runner drift over a minute) is not checked yet.

1. **A picture over an animation.** Section 13.1 covers two animations; here a note is a picture
   (`z_index: 2`) over `melody.anim` (`z_index: 1`). The test: `melody.anim` `staff` with `m_n_now.png` at
   x 28, y 8 (a G4): an amber head on row 9 with no line showing through it. If pictures over an animation do not
   work, `make_art.py --heads-anim` writes the same pictures as five small animations, `h_<shape>.anim` with the
   still sections `next`, `now`, `done`, for the same x and y.
2. **How long a draw of 4 pictures takes, and one of 8.** A turn at a tempo (at most 4 pictures, once 1 text
   more) has to fit in a beat with its click: 480 ms at 125. If it does not, take 125 off the wheel (one
   constant, `MEL_TEMPOS`), or leave the click out on the beats that turn. A whole page in practice (up to 8 on
   the front and 16 on the back) only has to feel quick: if it does not, draw the back's book a draw later.
3. **Reading ahead in `wide` at 100 and 125.** Play Für Elise and the Minuet at 100: is the next bar's first half
   up early enough to read (section 17: 270 to 500 ms before it is due)? If not, turn `wide` pages **in three
   parts, a beat each** instead of two halves: right after the click on unit 2 the slots `h0`, `h1` get the next
   page's notes, after the click on unit 4 `h2`, `h3`, and after the click that starts the next pass `h4`, `h5`.
   Each part is then up two beats before the runner reaches it, as in `narrow`, for one draw of at most 2
   pictures after every click. In the count-in the same three draws turn the page from `done` to `next`. The
   generator already checks that no two pictures share a px in these mixes (`check_tune_pictures`). The price is
   a draw on every beat, so try it together with point 2. If neither is good enough, keep `wide` tunes to 75.
4. **The runner against the clock.** Start `n100` and log `Date.now()` at each click for a minute, watching the
   runner: it must still be at the left edge on the first beat of each page. If the firmware's 25 fps is not
   exact, start the loop again (a new id, a new `t0`) at the start of every page, or every fourth.
5. **Sending the runner's element again unchanged** must not happen (section 17). Check that the screen helper
   really leaves it alone during the turns, and that no LED-only frame is sent.
6. **`m_none.png`**: a picture of one clear px must draw nothing. If it draws a dot or fails, leave empty slots
   out and let them be cleared.
7. **Click and draw together.** `AudioPlay` blocks for 33 to 300 ms. Listen at 125 for clicks that come late on
   the beats with a turn; the cure is in point 2.
8. **C sharp 4** (in no built-in tune): its sharp reaches row 15, the runner's row. The picture is above the
   animation, so the runner passes behind it.
9. **The string settings.** 255 is the most a string field takes (the emulator's check counts bytes and refuses
   more; the default is 64), so a tune has 511 characters in its two fields: about 130 notes written short. To
   see on the bar's settings page: that a 255-character field can really be typed and saved, what the keyboard
   does with `#`, `/` and `|`, and how much of a `description` is shown (the one of `my_tune` is 133 characters).
10. **A tone still sounding when the next starts** (quick Starts in practice): as section 13.9.
11. **The dim sky blue of played notes** (`#2C8AAA`) against the dim staff (`#80745C`) on the real LEDs: a played
    note must be clearly there and clearly quieter than an ivory one. One constant, `MEL_SPENT`.
12. **The `small` font's widths** on the front (`mt`): measured from busy-lib, not from a bar. Check that
    `TWINKLE TWINKLE` fits and is centered.
13. **Heap**: the chosen tune laid out (at most 128 notes) next to the cards' data, in 128 KiB. If it is tight,
    keep a note as five small numbers in arrays, not as an object.

### Left out

- **Stems, beams, flags, rests, ties as signs.** Length is distance; a rest and a tie look the same (a gap).
- **Chords and the left hand.** One line, the melody.
- **Key signatures and naturals.** Every sharp and flat is on its note, so a natural is never needed.
- **Triplets, thirty-seconds, dotted sixteenths.**
- **Notes below C4 or above A5.** One ledger line each side, as in the cards: a tune is moved by octaves.
- **Other clefs for tunes.** Treble only; the cards keep bass and alto.
- **The bar playing the tune** (a listen pass): at a tempo a tone on every note would need a second sound at once
  with the click and a draw-free path that was not tested. Practice plays each note as it is left.
- **A click that knows the meter** (a louder first beat; dotted-quarter beats in 6/8): every beat sounds the same,
  and a beat is always two units.
- **Tempos between the steps, and above 125.** Each needs its own runner section; above 125 a draw no longer
  fits between two clicks.
- **Hearing the player, scoring.** As in section 14.
- **Copyrighted tunes.** Not built in; `MY TUNE` holds one tune of the player's own typing.
