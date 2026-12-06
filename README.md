# Prima Vista

A sight-reading trainer for BUSY Bar. The front display is a little treble staff: read a tune off it bar by bar and play it on your piano, guitar or any instrument, at your own pace or at a tempo. Hold Start for the second mode, flash cards of single notes.

<img src="screenshots/front-1@8x.png" width="576" alt="Prima Vista on a BUSY Bar: Canon in D at 50 BPM, the runner under the staff">
<img src="screenshots/front-2@8x.png" width="576" alt="Prima Vista on a BUSY Bar: the next page at 75 BPM">
<img src="screenshots/front-3@8x.png" width="576" alt="Prima Vista on a BUSY Bar: the tune screen">
<img src="screenshots/front-4@8x.png" width="576" alt="Prima Vista on a BUSY Bar: the tune screen after playing it">
<img src="screenshots/front-5@8x.png" width="576" alt="Prima Vista on a BUSY Bar: a note card: C, again">
<img src="screenshots/back-1@4x.png" width="480" alt="Prima Vista on a BUSY Bar, the back display: playing, bar 1 of 4">
<img src="screenshots/back-2@4x.png" width="480" alt="Prima Vista on a BUSY Bar, the back display: playing, bar 2 of 4">
<img src="screenshots/back-3@4x.png" width="480" alt="Prima Vista on a BUSY Bar, the back display: the tune and the keys">
<img src="screenshots/back-4@4x.png" width="480" alt="Prima Vista on a BUSY Bar, the back display: played once, best tempo 75">
<img src="screenshots/back-5@4x.png" width="480" alt="Prima Vista on a BUSY Bar, the back display: the card: C5, missed">

## Tunes (the main mode)

Ten public-domain tunes: Twinkle Twinkle, Frère Jacques, Ode to Joy, Jingle Bells, Yankee Doodle, Amazing Grace, Canon in D, Greensleeves, Minuet in G and Für Elise. Each was checked against a published score. An eleventh, MY TUNE, is whatever you type in the settings.

- **Wheel**: picks the tune. **OK** switches the wheel to the tempo and back: TAP (practice) or 50, 60, 75, 100 or 125 BPM.
- **Start**: plays the tune.
- **Hold Start**: stops, or on the tune screen switches to the note cards.
- **Back**: quits.

**Practice (TAP).** The note to play is amber, the ones you have played turn blue. Press Start for the next note, at your own pace. The wheel steps back and forward, and OK goes back to the start of the bar. The back display shows the next two bars and the name of the note you just played.

**At a tempo.** One bar of count-in, then a runner slides under the staff on the beat and the pages turn by themselves. Start plays this bar again, and the wheel makes it faster or slower. At the end come a final barline and a blue light, and the bar keeps how often you played each tune and your best tempo.

Tunes are silent: the bar shows the music and you make the sound.

**MY TUNE.** Type notes like `G4/8 C5/4 Eb5/8 D5/2`: a letter, a sharp `#` or flat `b`, an octave, and `/` with the value (1, 2, 4, 8, 16, with `.` for dotted). The octave and the value stay until you change them, `-` is a rest, `|` marks the end of a pickup bar, and `3/4` at the start sets three beats to a bar. Up to 128 notes; the tune is moved by octaves to fit the staff, and anything the bar can't read is skipped and listed on the back display.

## Note cards (the second mode)

A note appears on the staff; name it in your head (or play it), then press Start to see its name and hear its tone. OK marks a card you missed, and missed notes come back more often. Treble, bass, alto, or treble and bass in turn; with or without ledger lines, sharps and flats. The wheel sets a pace, or TAP to go at your own.

## Settings

Change them in the BUSY Bar's local web interface.

- **My tune**, **My tune, continued**: your own tune, as above. Default: empty.
- **Cards: clef**: Treble, Bass, Alto (viola), or treble and bass in turn (piano). Default: Treble.
- **Cards: notes**: the staff and one ledger line each side, no ledger lines, the lines only, or the spaces only. Default: with ledger lines.
- **Cards: sharps and flats**: None, Sharps, Flats, or both. Default: None.
- **Note names**: C D E F G A B or Do Re Mi Fa Sol La Si. Default: letters.
- **Note tone**: the card's tone as written, an octave lower (guitar, bass), or for a B-flat, E-flat or F instrument, or off. Default: as written.
- **Button sounds**: the note cards' sounds. Default: on.

## How it was made

The interaction, the art and the tune data were designed by Fable 5.2: `tools/DESIGN.md` is the spec, `tools/make_art.py` draws the pictures and the animations (packed with the BUSY Bar firmware's seq2anim encoder), `tools/make_sounds.py` makes the tones, and `tools/songs.json` holds the tunes, which `tools/make_tunes.py` turns into `src/tunes.ts`. `tools/check_music.mjs` and `tools/check_melody.mjs` check the note rules and the tune reader against every note and tune in those files.

## Build and install

```sh
npm ci
npm run build         # dist/dev.mortzart.musicalnote.tgz
npm run app:install   # on a BUSY Bar connected over USB
```

Or open the folder in BUSY Bar Emulator and press Refresh.

## License

MIT: see [LICENSE](LICENSE).

Made for [BUSY Bar](https://busy.app).
