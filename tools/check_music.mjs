// Checks src/music.ts against every note of tools/notes.json (Fable's table, asserted by make_art.py).
// Run from the app folder with the emulator's Node 24: node tools/check_music.mjs
import { readFileSync } from "node:fs";
import * as m from "../src/music.ts";

const data = JSON.parse(readFileSync(new URL("./notes.json", import.meta.url), "utf8"));
let checked = 0;
const fail = (what) => {
  console.error("MISMATCH", what);
  process.exitCode = 1;
};
for (const [clef, c] of Object.entries(data.clefs)) {
  for (const n of c.notes) {
    const accs = Object.keys(n.variants).filter((a) => a !== "n");
    if (JSON.stringify(m.accidentalsOf(clef, n.step).sort()) !== JSON.stringify(accs.sort())) fail(`${clef} ${n.step} accidentals ${accs}`);
    for (const [acc, v] of Object.entries(n.variants)) {
      const note = { clef, step: n.step, acc };
      const got = { anim: m.noteFile(note), midi: m.midiOf(note), sound: m.toneOf(note, "concert"), spelled: m.spelled(note) };
      for (const k of Object.keys(got)) if (got[k] !== v[k]) fail(`${clef} ${n.step}${acc} ${k}: ${got[k]} != ${v[k]}`);
      if (m.indexOf(note) !== n.index || m.syllableOf(note) !== n.solfege || m.letterOf(note) !== n.letter || m.octaveOf(note) !== n.octave)
        fail(`${clef} ${n.step}${acc} names`);
      const b = m.backOf(note);
      if (b.note.path !== n.back.note || b.note.x !== n.back.x || b.note.y !== n.back.y) fail(`${clef} ${n.step} back note`);
      if (acc !== "n") {
        const want = n.back[acc === "s" ? "sharp" : "flat"];
        if (b.acc.x !== want.x || b.acc.y !== want.y) fail(`${clef} ${n.step}${acc} back acc`);
      }
      if (m.fromKey(m.keyOf(note))?.step !== n.step) fail("key round trip");
      checked++;
    }
  }
}
for (const [range, steps] of Object.entries(data.ranges)) if (JSON.stringify(m.STEPS[range]) !== JSON.stringify(steps)) fail(`range ${range}`);
// Transposed tones stay inside the files: every written note under every setting.
for (const [clef, c] of Object.entries(data.clefs))
  for (const n of c.notes)
    for (const acc of Object.keys(n.variants))
      for (const t of ["concert", "octave_down", "bb", "eb", "f"]) {
        const f = m.toneOf({ clef, step: n.step, acc }, t);
        if (!Object.values(data.tones.files).includes(f)) fail(`tone ${clef} ${n.step}${acc} ${t}: ${f}`);
      }
console.log(`${checked} notes checked${process.exitCode ? ", with mismatches" : ", all match"}`);
