/**
 * Tunes (tools/DESIGN.md sections 15 to 24): one parser for the built-in tunes and for MY TUNE, and the layout of
 * a tune on pages. tools/check_melody.mjs compares it with every test and every tune of tools/songs.json.
 */

import type { Acc } from "./music";

export type Shape = "n" | "nl" | "s" | "sl" | "f";
export type Layout = "n" | "w";

/** A note laid out: its time in units from the start of page 0, and where it is drawn. */
export type MelNote = {
  at: number;
  name: string;
  midi: number;
  step: number;
  acc: Acc;
  shape: Shape;
  page: number;
  unit: number;
  x: number;
  y: number;
};

export type Tune = {
  notes: MelNote[];
  bad: string[];
  layout: Layout;
  units: number;
  px: number;
  /** 8 if a unit is an eighth, 16 if a sixteenth. */
  unit: number;
  pickup: number;
  lead: number;
  shift: number;
  fallback: boolean;
  end: number;
  pages: number;
  /** How many notes were typed before the first 128 were kept. */
  typed: number;
};

export const MAX_NOTES = 128;
export const X0 = 14;
export const LAYOUTS: Record<Layout, { units: number; px: number }> = { n: { units: 8, px: 7 }, w: { units: 6, px: 10 } };
/** Section 23: each shape's offset from the head's place, on the front and on the back. */
export const PICTURE: Record<Shape, { dx: number; dy: number; bdx: number; bdy: number }> = {
  n: { dx: 0, dy: -1, bdx: 0, bdy: -2 },
  nl: { dx: -1, dy: -1, bdx: -1, bdy: -2 },
  s: { dx: -4, dy: -2, bdx: -4, bdy: -3 },
  sl: { dx: -5, dy: -2, bdx: -5, bdy: -3 },
  f: { dx: -4, dy: -3, bdx: -4, bdy: -5 },
};

const VALUES: Record<string, number> = { "1": 16, "2": 8, "4": 4, "8": 2, "16": 1 };
const PC = [9, 11, 0, 2, 4, 5, 7]; // A B C D E F G
const WHITE: Record<number, number> = { 0: 0, 2: 1, 4: 2, 5: 3, 7: 4, 9: 5, 11: 6 };
const TREBLE_BOTTOM = 30;
/** `Eb5`, `F#4`: kept here rather than imported, so that tools/check_melody.mjs runs under plain Node. */
const nameOf = (step: number, acc: Acc) =>
  `${"CDEFGAB"[(TREBLE_BOTTOM + step) % 7]}${acc === "s" ? "#" : acc === "f" ? "b" : ""}${Math.floor((TREBLE_BOTTOM + step) / 7)}`;
const LOW = 60;
const HIGH = 81;

/** A value and its dot in sixteenths, or null if there is no such value. */
function valueOf(v: string | undefined, dot: string | undefined): number | null | undefined {
  if (v === undefined) return undefined;
  const base = VALUES[v];
  if (base === undefined) return null;
  if (!dot) return base;
  return base === 1 ? null : base * 1.5;
}

/** The diatonic step on the treble staff of a white key. */
const stepOfWhite = (key: number) => 7 * (Math.floor(key / 12) - 1) + WHITE[key % 12]! - TREBLE_BOTTOM;

export function parseTune(text: string): Tune | null {
  const tokens = text.replace(/[,;]/g, " ").replace(/\|/g, " | ").split(/\s+/).filter(Boolean);
  let octave = 4;
  let len = 4;
  let t = 0;
  let num = 4;
  let den = 4;
  let pickup: number | null = null;
  const raw: { at: number; key: number; flat: boolean }[] = [];
  const bad: string[] = [];
  let typed = 0;
  let endAt = 0;

  for (const tok of tokens) {
    if (tok === "|") {
      if (pickup === null) pickup = raw.length ? t : 0;
      continue;
    }
    const meter = /^(\d+)\/(\d+)$/.exec(tok);
    if (meter && typed === 0) {
      const n = Number(meter[1]);
      const d = Number(meter[2]);
      if (n > 0 && [1, 2, 4, 8, 16].includes(d)) {
        num = n;
        den = d;
        continue;
      }
    }
    const note = /^([A-Ga-g])([#bB]?)(\d?)(?:\/(\d+)(\.?))?$/.exec(tok);
    if (note) {
      const value = valueOf(note[4], note[5]);
      if (value === null) {
        bad.push(tok);
        continue;
      }
      if (note[3]) octave = Number(note[3]);
      if (value !== undefined) len = value;
      typed++;
      if (raw.length < MAX_NOTES) {
        const sign = note[2] === "#" ? 1 : note[2] ? -1 : 0;
        const key = 12 * (octave + 1) + PC["ABCDEFG".indexOf(note[1]!.toUpperCase())]! + sign;
        raw.push({ at: t, key, flat: sign < 0 });
        t += len;
        endAt = t;
      } else t += len;
      continue;
    }
    const wait = /^[-_Rr](?:\/(\d+)(\.?))?$/.exec(tok);
    if (wait) {
      const value = valueOf(wait[1], wait[2]);
      if (value === null) {
        bad.push(tok);
        continue;
      }
      if (value !== undefined) len = value;
      t += len;
      if (raw.length < MAX_NOTES) endAt = t;
      continue;
    }
    bad.push(tok);
  }
  if (raw.length === 0) return null;

  const pick = pickup ?? 0;
  const sixteenth = raw.some((r) => r.at % 2 !== 0) || endAt % 2 !== 0 || pick % 2 !== 0;
  const per = sixteenth ? 1 : 2;
  const bar = (num * 16) / den / per;
  const pickupUnits = pick / per > 0 && pick / per < bar ? pick / per : 0;

  // Octaves: the move with the fewest keys outside, then the smallest, then down before up.
  let shift = 0;
  let bestOut = Infinity;
  for (const k of [0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5]) {
    const out = raw.filter((r) => r.key + 12 * k < LOW || r.key + 12 * k > HIGH).length;
    if (out < bestOut) {
      bestOut = out;
      shift = k;
    }
  }
  const placed = raw.map((r) => {
    let key = r.key + 12 * shift;
    while (key < LOW) key += 12;
    while (key > HIGH) key -= 12;
    let step: number;
    let acc: Acc = "n";
    if (WHITE[key % 12] !== undefined) step = stepOfWhite(key);
    else if (r.flat && stepOfWhite(key + 1) <= 7) {
      step = stepOfWhite(key + 1);
      acc = "f";
    } else {
      step = stepOfWhite(key - 1);
      acc = "s";
    }
    const ledger = step === -2 || step === 10;
    const shape = (acc === "n" ? "n" : acc) + (ledger ? "l" : "");
    return { at: r.at / per, key, step, acc, shape: shape as Shape };
  });

  const lay = (units: number) => {
    const lead = (units - (pickupUnits % units)) % units;
    return { lead, pos: placed.map((p) => ({ page: Math.floor((p.at + lead) / units), unit: (p.at + lead) % units })) };
  };
  let units = bar % 3 === 0 ? 6 : 8;
  let fallback = false;
  let l = lay(units);
  if (units === 8) {
    const at = new Set(l.pos.map((p) => p.page * 8 + p.unit));
    const tight = placed.some((p, i) => {
      if (p.acc === "n") return false;
      const { page, unit } = l.pos[i]!;
      return (unit > 0 && at.has(page * 8 + unit - 1)) || (unit === 4 && at.has((page + 1) * 8 + 3));
    });
    if (tight) {
      units = 6;
      fallback = true;
      l = lay(units);
    }
  }
  const layout: Layout = units === 8 ? "n" : "w";
  const px = LAYOUTS[layout].px;
  const notes: MelNote[] = placed.map((p, i) => {
    const { page, unit } = l.pos[i]!;
    const pic = PICTURE[p.shape];
    return {
      at: p.at + l.lead,
      name: nameOf(p.step, p.acc),
      midi: p.key,
      step: p.step,
      acc: p.acc,
      shape: p.shape,
      page,
      unit,
      x: X0 + px * unit + pic.dx,
      y: 11 - p.step + pic.dy,
    };
  });
  const end = endAt / per + l.lead;
  return {
    notes,
    bad,
    layout,
    units,
    px,
    unit: sixteenth ? 16 : 8,
    pickup: pickupUnits,
    lead: l.lead,
    shift,
    fallback,
    end,
    pages: Math.ceil(end / units),
    typed,
  };
}

/** The back display's place of a note (section 19): two pages side by side. */
export function backPlace(tune: Tune, n: MelNote) {
  const pic = PICTURE[n.shape];
  return {
    x: X0 + tune.px * n.unit + (tune.px * tune.units + 7) * (n.page % 2) + pic.bdx,
    y: 35 - 2 * n.step + pic.bdy,
  };
}
