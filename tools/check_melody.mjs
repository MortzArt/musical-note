// Checks src/melody.ts against every test and every tune of tools/songs.json (Fable's tables, asserted by make_art.py).
// Run from the app folder with the emulator's Node 24: node tools/check_melody.mjs
import { readFileSync } from "node:fs";
import { parseTune } from "../src/melody.ts";
import { TUNES } from "../src/tunes.ts";

const data = JSON.parse(readFileSync(new URL("./songs.json", import.meta.url), "utf8"));
let checked = 0;
let failed = 0;
const fail = (what) => {
  if (failed++ < 30) console.error("MISMATCH", what);
  process.exitCode = 1;
};
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

for (const t of data.tests) {
  const got = parseTune(t.text);
  checked++;
  if (t.layout === null) {
    if (got !== null) fail(`${t.what}: expected no tune`);
    continue;
  }
  if (!got) {
    fail(`${t.what}: no tune`);
    continue;
  }
  for (const k of ["bad", "layout", "units", "unit", "pickup", "lead", "shift", "fallback", "end", "pages"])
    if (!same(got[k], t[k])) fail(`${t.what}: ${k} ${JSON.stringify(got[k])} != ${JSON.stringify(t[k])}`);
  const cols = data.test_columns;
  const rows = got.notes.map((n) => cols.map((c) => n[c]));
  if (!same(rows, t.notes)) fail(`${t.what}: notes\n  got  ${JSON.stringify(rows)}\n  want ${JSON.stringify(t.notes)}`);
}

for (const t of data.tunes) {
  const info = TUNES.find((x) => x.id === t.id);
  if (!info || info.text !== t.text) fail(`${t.id}: tunes.ts out of date`);
  const got = parseTune(t.text);
  checked++;
  for (const k of ["layout", "units", "unit", "pickup", "lead", "end", "pages"])
    if (!same(got[k], t[k])) fail(`${t.id}: ${k} ${JSON.stringify(got[k])} != ${JSON.stringify(t[k])}`);
  if (got.notes.length !== t.count) fail(`${t.id}: count ${got.notes.length} != ${t.count}`);
  const cols = data.note_columns;
  got.notes.forEach((n, i) => {
    const want = t.notes[i];
    const row = cols.map((c) => n[c]);
    if (!same(row, want)) fail(`${t.id} note ${i}: ${JSON.stringify(row)} != ${JSON.stringify(want)}`);
  });
}
console.log(`${checked} tunes and tests checked${process.exitCode ? ", with mismatches" : ", all match"}`);
