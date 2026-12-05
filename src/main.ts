import { device } from "@shared/device";
import { loadValues, type SettingsValues } from "@shared/settings";
import manifest from "./appmeta/manifest.json";
import { createScreen, errorText, text, type Element } from "./screen";
import { X0, backPlace, parseTune, type MelNote, type Tune } from "./melody";
import { DEFAULT_TUNE, TUNES } from "./tunes";
import {
  STEPS,
  accidentalsOf,
  backOf,
  fromKey,
  indexOf,
  keyOf,
  letterOf,
  noteFile,
  rangeText,
  solfege,
  spelled,
  syllableOf,
  toneOf,
  type Acc,
  type Clef,
  type Note,
  type Range,
  type ToneSetting,
} from "./music";

/**
 * Prima Vista: a sight-reading trainer. Two modes: tunes (the main one), a melody to read and play, its notes in a
 * row on the staff; and note cards, one note at a time, then its name and tone. The design, and every number here,
 * is tools/DESIGN.md (section numbers below are its: 1 to 14 the cards, 15 to 24 the tunes).
 */

const APP = manifest.id;
const STORE_KEY = "primavista";

/** Cues (section 12). */
const INTRO_MS = 1760;
const REVEAL_HOLD = 2000;
const REVEAL_LEAD = 150;
const START_GUARD = 400;
const WHEEL_AFTER_OK = 200;
const CLEF_PAUSE = 600;
const SAVE_WHEN_IDLE = 5000;
/** The wheel's paces, slow to fast; 0 is TAP (your own pace). */
const PACES = [0, 8, 6, 4, 3, 2];
/** Section 5. */
const ACCIDENTAL_ONE_IN = 3;
const AGAIN_AFTER = 2;
const TRICKY_MAX = 12;

/** Tunes (sections 16, 17, 23). */
const MEL_ANIM = "animations/melody.anim";
const MEL_TEMPOS = [0, 50, 60, 75, 100, 125];
const PAGE_FRAMES: Record<"n" | "w", Record<number, number>> = {
  n: { 50: 120, 60: 100, 75: 80, 100: 60, 125: 48 },
  w: { 50: 90, 60: 75, 75: 60, 100: 45, 125: 36 },
};
const FRAME_MS = 40;
const TURN_LEFT_AT = 4;
const FINE_MS = 4000;
const MY_ID = "my";
const TUNE_IDS = [...TUNES.map((t) => t.id), MY_ID];

const C = {
  staff: "#80745CFF",
  ivory: "#F2E6C8FF",
  sky: "#3FD0FFFF",
  rose: "#FF4D6DFF",
  bright: "#FFFFFFFF",
  plain: "#AAAAAAFF",
  quiet: "#777777FF",
};
const LED = { answer: "#3FD0FFFF", missed: "#FF4D6DFF", off: "#00000000" };
const CLEF_WORD: Record<Clef, string> = { treble: "TREBLE", bass: "BASS", alto: "ALTO" };

// ------------------------------------------------------------------------------------------------- settings

type Settings = {
  clef: Clef | "piano";
  range: Range;
  accidentals: "none" | "sharps" | "flats" | "both";
  solfege: boolean;
  tone: ToneSetting;
  sound: boolean;
  myTune: string;
};

function readSettings(v: SettingsValues | null): Settings {
  const pick = <T extends string>(value: unknown, options: readonly T[], fallback: T): T =>
    options.includes(value as T) ? (value as T) : fallback;
  return {
    clef: pick(v?.clef, ["treble", "bass", "alto", "piano"] as const, "treble"),
    range: pick(v?.range, ["ledger", "staff", "lines", "spaces"] as const, "ledger"),
    accidentals: pick(v?.accidentals, ["none", "sharps", "flats", "both"] as const, "none"),
    solfege: v?.names === "solfege",
    tone: pick(v?.tone, ["concert", "octave_down", "bb", "eb", "f", "off"] as const, "concert"),
    sound: v?.sound !== false,
    myTune: [v?.my_tune, v?.my_tune_2].filter((x): x is string => typeof x === "string").join(" ").trim(),
  };
}

// ------------------------------------------------------------------------------------------------- saved

/** One localStorage key (section 6). */
type Save = {
  v: 1;
  pace: number;
  seen: number;
  miss: number;
  best: number;
  day: string;
  dseen: number;
  dmiss: number;
  hard: Record<string, number>;
  /** Section 21: tunes ("m") or cards ("c"); the tune, the tempo, tunes finished today, and per tune [finished, top tempo]. */
  mode: "m" | "c";
  tune: string;
  tempo: number;
  dtunes: number;
  tunes: Record<string, [number, number]>;
};

const pad = (n: number) => String(n).padStart(2, "0");
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

function loadSave(): Save {
  const empty: Save = {
    v: 1, pace: 4, seen: 0, miss: 0, best: 0, day: today(), dseen: 0, dmiss: 0, hard: {},
    mode: "m", tune: DEFAULT_TUNE, tempo: 0, dtunes: 0, tunes: {},
  };
  try {
    const raw = JSON.parse(localStorage.getItem(STORE_KEY) ?? "null") as Partial<Save> | null;
    if (!raw || raw.v !== 1) return empty;
    const save = { ...empty, ...raw, hard: { ...(raw.hard ?? {}) }, tunes: { ...(raw.tunes ?? {}) } };
    if (!PACES.includes(save.pace)) save.pace = 4;
    if (save.mode !== "c") save.mode = "m";
    if (!TUNE_IDS.includes(save.tune)) save.tune = DEFAULT_TUNE;
    if (!MEL_TEMPOS.includes(save.tempo)) save.tempo = 0;
    return save;
  } catch {
    return empty;
  }
}

// ------------------------------------------------------------------------------------------------- app

type Mode = "intro" | "ready" | "note" | "answer" | "clef" | "tready" | "practice" | "count" | "play" | "fine";
type SlotState = "next" | "now" | "done";
const TUNE_MODES: Mode[] = ["tready", "practice", "count", "play", "fine"];

function main(): void {
  const screen = createScreen(APP);
  let settings = readSettings(null);
  let save = loadSave();
  let ready = false;
  let stopped = false;
  let dirty = false;

  let mode: Mode = "intro";
  /** The clef shown now (the piano setting switches between treble and bass). */
  let clef: Clef = "treble";
  let note: Note | null = null;
  let marked = false;
  let count = 0;
  let streak = 0;
  let clefRun = 0;
  let clefRunLength = 5;
  let lastPlace = "";
  /** Missed notes waiting to be asked again: the note and how many others come first. */
  const again: { note: Note; wait: number }[] = [];

  /** Tunes (sections 16 and 17). */
  let tuneIdx = Math.max(0, TUNE_IDS.indexOf(save.tune));
  let tune: Tune | null = null;
  /** What the wheel sets on the tunes' ready screen. */
  let wheelOnTempo = false;
  /** PRACTICE: the note to play, and the note just left (for its name and tone). */
  let cursor = 0;
  let left: MelNote | null = null;
  /** At a tempo: the page the count-in started on, the runner's pass, and the run (a new one drops the old). */
  let tempoStart = 0;
  let pass = 0;
  let run = 0;
  /** The front's note slots, `h<unit>`, as they are drawn now. */
  let slots: Element[] = [];

  /** The two layers (section 8): a new section takes the other id, so it replaces the old one without a gap. */
  let lower: { path: string; section: string; loop: boolean; id: string } | null = null;
  let upper: { path: string; section: string; id: string } | null = null;

  let lastStartAt = 0;
  let lastOkAt = 0;
  const timers: ReturnType<typeof setTimeout>[] = [];
  let saveTimer: ReturnType<typeof setTimeout> | undefined;

  const report = (err: unknown) => console.error(`${APP}: ${errorText(err)}`);

  /** A timer of the run. Once it has fired it leaves the list: clearing a fired timer is an error on the bar. */
  function later(ms: number, fn: () => void): void {
    const id = setTimeout(() => {
      const i = timers.indexOf(id);
      if (i >= 0) timers.splice(i, 1);
      fn();
    }, Math.max(0, ms));
    timers.push(id);
  }
  function clearTimers(): void {
    for (const t of timers.splice(0)) clearTimeout(t);
  }

  function ui(name: string): void {
    if (settings.sound) void device.AudioPlay({ application_name: APP, path: `sounds/${name}.snd` } as never).catch(report);
  }
  function tone(n: Note): void {
    const path = toneOf(n, settings.tone);
    if (path) void device.AudioPlay({ application_name: APP, path } as never).catch(report);
  }

  function store(): void {
    if (!dirty) return;
    localStorage.setItem(STORE_KEY, JSON.stringify(save));
    dirty = false;
  }
  function rollDay(): void {
    if (save.day === today()) return;
    Object.assign(save, { day: today(), dseen: 0, dmiss: 0, dtunes: 0 });
    dirty = true;
  }

  function setLower(section: string, loop: boolean, path = `animations/${clef}.anim`, fresh = false): void {
    if (!fresh && lower && lower.path === path && lower.section === section && lower.loop === loop) return;
    const p = path === MEL_ANIM ? "m" : "s";
    lower = { path, section, loop, id: lower?.id === `${p}0` ? `${p}1` : `${p}0` };
  }
  function setUpper(path: string, section: string): void {
    upper = { path, section, id: upper?.id === "n0" ? "n1" : "n0" };
  }

  const pace = () => save.pace;
  const paceWord = () => (pace() === 0 ? "TAP" : `${pace()}s`);
  const paceLong = () => (pace() === 0 ? "TAP" : `${pace()} S`);

  // --------------------------------------------------------------------------------------------- notes

  const clefOf = (): Clef => (settings.clef === "piano" ? clef : settings.clef);

  /** Section 5: the pool of the range, tricky notes twice as likely, never the same place twice, misses again. */
  function nextNote(c: Clef): Note {
    for (const a of again) a.wait--;
    const due = again.findIndex((a) => a.wait < 0 && a.note.clef === c);
    if (due >= 0) return again.splice(due, 1)[0]!.note;

    const steps = STEPS[settings.range].filter((s) => `${c}${s}` !== lastPlace || STEPS[settings.range].length === 1);
    const weights = steps.map((s) => (Object.keys(save.hard).some((k) => fromKey(k)?.clef === c && fromKey(k)?.step === s) ? 2 : 1));
    let r = Math.random() * weights.reduce((a, b) => a + b, 0);
    let step = steps[steps.length - 1]!;
    for (let i = 0; i < steps.length; i++) {
      r -= weights[i]!;
      if (r < 0) {
        step = steps[i]!;
        break;
      }
    }
    let acc: Acc = "n";
    if (settings.accidentals !== "none" && Math.random() < 1 / ACCIDENTAL_ONE_IN) {
      const allowed = accidentalsOf(c, step).filter(
        (a) => settings.accidentals === "both" || (settings.accidentals === "sharps" ? a === "s" : a === "f"),
      );
      if (allowed.length > 0) acc = allowed[Math.floor(Math.random() * allowed.length)]!;
    }
    return { clef: c, step, acc };
  }

  // --------------------------------------------------------------------------------------------- drawing

  function front(): Element[] {
    const out: Element[] = [];
    if (lower) out.push({ id: lower.id, type: "animation", path: lower.path, section: lower.section, loop: lower.loop, x: 0, y: 0, z_index: 1 });
    if (upper) out.push({ id: upper.id, type: "animation", path: upper.path, section: upper.section, loop: false, x: 0, y: 0, z_index: 2 });
    out.push(...slots);
    if (mode === "tready") {
      const t = TUNE_IDS[tuneIdx] === MY_ID ? "MY TUNE" : TUNES[tuneIdx]!.title;
      out.push(text("mt", t, "small", wheelOnTempo ? C.staff : C.ivory, 36, -1, { align: "top_mid" }));
      out.push(text("mv", save.tempo ? String(save.tempo) : "TAP", "bold", wheelOnTempo ? C.ivory : C.staff, 0, 6));
      if (save.tempo) out.push(text("ml", "BPM", "tiny", C.staff, save.tempo >= 100 ? 22 : 15, 10));
      out.push(text("mn", `${tuneIdx + 1}/${TUNE_IDS.length}`, "tiny", C.staff, 71, 10, { align: "top_right" }));
    }
    if (mode === "ready") {
      out.push(text("pv", paceWord(), "bold", C.ivory, 58, -1, { align: "top_mid" }));
      out.push(text("pl", "PACE", "tiny", C.staff, 58, 10, { align: "top_mid" }));
    }
    if (mode === "answer" && note) {
      out.push(text("nm", settings.solfege ? syllableOf(note) : letterOf(note), "bold", C.sky, 65, 1, { align: "top_right", z_index: 3 }));
      if (marked) out.push(text("ag", "AGAIN", "tiny", C.rose, 71, 10, { align: "top_right", z_index: 3 }));
    }
    return out;
  }

  function back(): Element[] {
    const on = { display: "back" };
    const out: Element[] = [];
    const line = (id: string, s: string, font: string, color: string, x: number, y: number) =>
      s && out.push(text(id, s, font, color, x, y, on));

    if (TUNE_MODES.includes(mode) || (mode === "intro" && save.mode === "m")) return tuneBack(out, line);
    if (mode === "intro" || mode === "ready") {
      line("b_t", "PRIMA VISTA", "bold", C.bright, 0, 0);
      const acc = { none: "", sharps: "SHARPS", flats: "FLATS", both: "SHARPS+FLATS" }[settings.accidentals];
      const where =
        settings.clef === "piano"
          ? `TREBLE+BASS${{ ledger: "", staff: "  NO LEDGER", lines: "  LINES", spaces: "  SPACES" }[settings.range]}`
          : `${CLEF_WORD[settings.clef]}  ${rangeText(settings.clef, settings.range)}`;
      const tricky = Object.entries(save.hard)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 3)
        .map(([k]) => fromKey(k))
        .filter((n): n is Note => n !== null)
        .map((n) => (settings.solfege ? solfege(n) : spelled(n)));
      const Y = [12, 21, 30, 39, 48, 57, 66];
      const lines: [string, string][] = [
        // The small font is about 4.3 px a letter and x 0..136 is free: past 30 letters the sign is written short.
        [(`${where}  ${acc}`.length > 30 ? `${where}  ${acc.replace("SHARPS", "#").replace("FLATS", "b")}` : `${where}  ${acc}`).trim(), C.plain],
        ["START  GO / ANSWER / NEXT", C.bright],
        ["HOLD START  STOP / TUNES", C.bright],
        [`WHEEL  PACE: ${paceLong()}`, C.bright],
        ["OK  MISSED THAT ONE", C.bright],
        [`TODAY ${save.dseen}  MISSED ${save.dmiss}  BEST ${save.best}`, C.plain],
        [tricky.length ? `TRICKY  ${tricky.join("  ")}` : "", C.quiet],
      ];
      lines.forEach(([s, color], i) => line(`b_l${i + 1}`, s, "small", color, 0, Y[i]!));
      return out;
    }

    out.push({ id: "b_staff", type: "image", path: `images/back_staff_${clef}.png`, x: 0, y: 0, align: "top_left", z_index: 0, ...on });
    const shownStreak = mode === "answer" ? (marked ? 0 : streak + 1) : streak;
    line("b_s", `STREAK ${shownStreak}`, "small", C.quiet, 96, 58);
    line("b_p", `PACE ${paceLong()}`, "small", C.quiet, 96, 68);
    if (mode === "clef" || !note) return out;

    const b = backOf(note);
    out.push({ id: "b_note", type: "image", path: b.note.path, x: b.note.x, y: b.note.y, align: "top_left", z_index: 1, ...on });
    if (b.acc) out.push({ id: "b_acc", type: "image", path: b.acc.path, x: b.acc.x, y: b.acc.y, align: "top_left", z_index: 1, ...on });
    line("b_c", `NOTE ${count}`, "small", C.plain, 96, 2);
    if (mode === "answer") {
      line("b_n", settings.solfege ? solfege(note) : spelled(note), "bold", C.bright, 96, 16);
      line("b_o", settings.solfege ? spelled(note) : solfege(note), "small", C.plain, 96, 32);
      if (marked) line("b_m", "MISSED", "small", C.bright, 96, 46);
    } else line("b_n", "?", "bold", C.bright, 96, 16);
    return out;
  }

  function render(led?: string): Promise<void> {
    if (stopped || !ready) return Promise.resolve();
    return screen.show([...front(), ...back()], led);
  }

  // --------------------------------------------------------------------------------------------- states

  function toReady(): void {
    clearTimers();
    mode = "ready";
    note = null;
    upper = null;
    clef = settings.clef === "piano" ? "treble" : settings.clef;
    setLower("ready", true);
    void render(LED.off);
  }

  function beginRun(): void {
    rollDay();
    count = 0;
    streak = 0;
    clefRun = 0;
    clefRunLength = 4 + Math.floor(Math.random() * 3);
    lastPlace = "";
    again.length = 0;
    ui("go");
    void askNote();
  }

  /** The question: lower layer `p<pace>` (or `staff`), upper layer `in_<index>`, one draw. */
  async function askNote(): Promise<void> {
    clearTimers();
    if (settings.clef === "piano" && clefRun >= clefRunLength) {
      clefRun = 0;
      clefRunLength = 4 + Math.floor(Math.random() * 3);
      clef = clef === "treble" ? "bass" : "treble";
      mode = "clef";
      note = null;
      upper = null;
      setLower("staff", false);
      ui("clef");
      void render(LED.off);
      later(CLEF_PAUSE, () => void askNote());
      return;
    }
    clefRun++;
    const n = nextNote(clefOf());
    clef = n.clef;
    note = n;
    marked = false;
    count++;
    lastPlace = `${n.clef}${n.step}`;
    mode = "note";
    setLower(pace() ? `p${pace()}` : "staff", false);
    setUpper(noteFile(n), `in_${indexOf(n)}`);
    await render(LED.off);
    if (mode === "note" && note === n) armAnswer(n);
  }

  /** With a pace, the answer is drawn 150 ms before the last pip goes out (section 3). */
  function armAnswer(n: Note): void {
    clearTimers();
    if (pace()) later(pace() * 1000 - REVEAL_LEAD, () => note === n && mode === "note" && void showAnswer(false));
  }

  async function showAnswer(missed: boolean): Promise<void> {
    if (!note || mode !== "note") return;
    clearTimers();
    const n = note;
    mode = "answer";
    marked = missed;
    if (pace()) setLower("staff", false);
    setUpper(noteFile(n), `rv_${indexOf(n)}`);
    await render(marked ? LED.missed : LED.answer);
    if (stopped || note !== n) return;
    tone(n);
    if (pace() && mode === "answer") later(REVEAL_HOLD, () => note === n && mode === "answer" && void nextFromAnswer());
  }

  /** Leaving an answer: its numbers are settled (section 6), then the next note. */
  function settle(): void {
    if (mode !== "answer" || !note) return;
    rollDay();
    save.seen++;
    save.dseen++;
    const key = keyOf(note);
    if (marked) {
      save.miss++;
      save.dmiss++;
      streak = 0;
      save.hard[key] = (save.hard[key] ?? 0) + 1;
      const entries = Object.entries(save.hard).sort((a, b) => b[1] - a[1]);
      if (entries.length > TRICKY_MAX) save.hard = Object.fromEntries(entries.slice(0, TRICKY_MAX));
      again.push({ note, wait: AGAIN_AFTER });
    } else {
      streak++;
      save.best = Math.max(save.best, streak);
      if (save.hard[key] !== undefined && --save.hard[key]! <= 0) delete save.hard[key];
    }
    dirty = true;
  }

  function nextFromAnswer(): Promise<void> {
    settle();
    return askNote();
  }

  function endRun(): void {
    settle();
    ui("stop");
    toReady();
    store();
  }

  function toggleMark(): void {
    if (mode !== "answer") return;
    marked = !marked;
    if (marked) ui("miss");
    void render(marked ? LED.missed : LED.answer);
  }

  function changePace(dir: 1 | -1): void {
    const i = PACES.indexOf(pace());
    const j = Math.max(0, Math.min(PACES.length - 1, i + dir));
    if (j === i) return;
    save.pace = PACES[j]!;
    dirty = true;
    ui("pace");
    if (saveTimer !== undefined) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = undefined;
      store();
    }, SAVE_WHEN_IDLE);
    if (mode === "note" && note) {
      // The countdown starts over at the new pace.
      const n = note;
      setLower(pace() ? `p${pace()}` : "staff", false);
      if (lower) lower = { ...lower, id: lower.id === "s0" ? "s1" : "s0" };
      void render().then(() => mode === "note" && note === n && armAnswer(n));
    } else if (mode === "answer") {
      clearTimers();
      const n = note;
      if (pace()) later(REVEAL_HOLD, () => note === n && mode === "answer" && void nextFromAnswer());
      void render();
    } else void render();
  }

  // --------------------------------------------------------------------------------------------- tunes

  const tuneId = () => TUNE_IDS[tuneIdx]!;
  const tuneTitle = () => (tuneId() === MY_ID ? "MY TUNE" : TUNES[tuneIdx]!.title);
  function loadTune(): Tune | null {
    return parseTune(tuneId() === MY_ID ? settings.myTune : TUNES[tuneIdx]!.text);
  }
  const trebleNote = (n: MelNote): Note => ({ clef: "treble", step: n.step, acc: n.acc });
  const nameOf = (n: MelNote) => (settings.solfege ? solfege(trebleNote(n)) : n.name);
  const otherOf = (n: MelNote) => (settings.solfege ? n.name : solfege(trebleNote(n)));
  const notesOn = (page: number) => (tune ? tune.notes.filter((n) => n.page === page) : []);

  function saveSoon(): void {
    dirty = true;
    if (saveTimer !== undefined) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = undefined;
      store();
    }, SAVE_WHEN_IDLE);
  }

  const slotEl = (n: MelNote, state: SlotState): Element => ({
    id: `h${n.unit}`,
    type: "image",
    path: `images/m_${n.shape}_${state}.png`,
    x: n.x,
    y: n.y,
    align: "top_left",
    z_index: 2,
  });
  const emptyEl = (unit: number): Element => ({
    id: `h${unit}`,
    type: "image",
    path: "images/m_none.png",
    x: X0 + (tune ? tune.px : 7) * unit,
    y: 0,
    align: "top_left",
    z_index: 2,
  });

  /** PRACTICE: the page of the note to play, whole (section 17). */
  function practiceSlots(): void {
    if (!tune) return;
    const page = tune.notes[cursor]!.page;
    slots = notesOn(page).map((n) => {
      const i = tune!.notes.indexOf(n);
      return slotEl(n, i < cursor ? "done" : i === cursor ? "now" : "next");
    });
  }

  /** At a tempo every slot is there, a note or the clear picture, so a turn is one draw (section 17). */
  function tempoSlots(page: number, state: SlotState, from: number, to: number): void {
    if (!tune) return;
    const byUnit = new Map(notesOn(page).map((n) => [n.unit, n]));
    if (slots.length !== tune.units || !slots.every((e) => typeof e.id === "string")) slots = Array.from({ length: tune.units }, (_, u) => emptyEl(u));
    for (let u = from; u < to; u++) {
      const n = byUnit.get(u);
      slots[u] = n ? slotEl(n, state) : emptyEl(u);
    }
    slots = [...slots];
  }

  function playedLine(): string {
    const [times, top] = save.tunes[tuneId()] ?? [0, 0];
    return `PLAYED ${times}X${top ? `  TOP ${top}` : ""}  TODAY ${save.dtunes}`;
  }
  /** Line 7 of the ready screen (section 20): what the reader did with MY TUNE, else the numbers. */
  function noteLine(): string {
    if (tune && tuneId() === MY_ID) {
      if (tune.bad.length) {
        let out = `SKIPPED ${tune.bad.length}:`;
        for (const b of tune.bad) {
          if ((out + " " + b).length > 28) return `${out} ...`;
          out += ` ${b}`;
        }
        return out;
      }
      if (tune.typed > tune.notes.length) return `${tune.notes.length} OF ${tune.typed} NOTES`;
      if (tune.shift) {
        const k = Math.abs(tune.shift);
        return `MOVED ${k} OCTAVE${k > 1 ? "S" : ""} ${tune.shift > 0 ? "UP" : "DOWN"}`;
      }
    }
    return playedLine();
  }

  function tuneBack(out: Element[], line: (id: string, s: string, font: string, color: string, x: number, y: number) => unknown): Element[] {
    const on = { display: "back" };
    const T = tune;
    if (mode === "tready" || mode === "intro") {
      line("b_t", "PRIMA VISTA", "bold", C.bright, 0, 0);
      const Y = [12, 21, 30, 39, 48, 57, 66];
      const n = `${tuneIdx + 1}/${TUNE_IDS.length}  ${tuneTitle()}`;
      const lines: [string, string][] = !T
        ? [
            [n, C.bright],
            ["NO NOTES YET. TYPE THEM IN", C.plain],
            ["THE APP'S SETTINGS, LIKE", C.plain],
            ["G4/8 C5/4 Eb5/8 D5/2", C.bright],
            ["", C.bright],
            ["HOLD START  NOTE CARDS", C.bright],
            ["WHEEL  ANOTHER TUNE", C.bright],
          ]
        : [
            [n, C.bright],
            [tuneId() === MY_ID ? `${T.notes.length} NOTES` : `${TUNES[tuneIdx]!.by}  ${T.notes.length} NOTES`, C.plain],
            [wheelOnTempo ? `WHEEL  TEMPO: ${save.tempo || "TAP"}` : "WHEEL  TUNE", C.bright],
            [wheelOnTempo ? "OK  WHEEL PICKS THE TUNE" : "OK  WHEEL SETS THE TEMPO", C.bright],
            [save.tempo ? `START  PLAY AT ${save.tempo}` : "START  PLAY, NOTE BY NOTE", C.bright],
            ["HOLD START  NOTE CARDS", C.bright],
            [noteLine(), C.quiet],
          ];
      lines.forEach(([s, color], i) => line(`b_l${i + 1}`, s, "small", color, 0, Y[i]!));
      return out;
    }
    if (!T) return out;
    line("b_t", tuneTitle(), "small", C.bright, 0, 0);
    if (mode === "practice") {
      out.push(text("b_c", `NOTE ${cursor + 1}/${T.notes.length}`, "small", C.plain, 136, 0, { align: "top_right", ...on }));
      out.push({ id: "b_staff", type: "image", path: `images/back_staff_m${T.layout}.png`, x: 0, y: 11, align: "top_left", z_index: 0, ...on });
      const page = T.notes[cursor]!.page;
      const first = page - (page % 2);
      for (const n of T.notes) {
        if (n.page !== first && n.page !== first + 1) continue;
        const p = backPlace(T, n);
        out.push({ id: `g${n.unit + 8 * (n.page % 2)}`, type: "image", path: `images/bm_${n.shape}.png`, x: p.x, y: p.y, align: "top_left", z_index: 1, ...on });
      }
      const xs = T.layout === "n" ? [38, 101] : [40, 107];
      for (const k of [0, 1]) {
        if (first + k >= T.pages) continue;
        out.push(text(`b_p${k}`, String(first + k + 1), "small", first + k === page ? C.bright : C.quiet, xs[k]!, 47, { align: "top_mid", ...on }));
      }
      if (left) {
        line("b_n", nameOf(left), "bold", C.bright, 0, 54);
        line("b_o", otherOf(left), "small", C.plain, 30, 58);
      }
      line("b_h", "START NEXT  OK BAR AGAIN", "small", C.quiet, 0, 70);
      return out;
    }
    if (mode === "fine") {
      line("b_n", "FINE", "bold", C.bright, 0, 14);
      line("b_l1", save.tempo ? `${T.notes.length} NOTES AT ${save.tempo}` : `${T.notes.length} NOTES, NOTE BY NOTE`, "small", C.bright, 0, 34);
      line("b_l2", playedLine(), "small", C.plain, 0, 46);
      line("b_l3", "START, WHEEL  THE TUNES", "small", C.bright, 0, 55);
      return out;
    }
    // COUNT, PLAY: words only, a draw delays the click.
    const page = mode === "count" ? tempoStart : tempoStart + pass - 1;
    out.push(text("b_c", `BAR ${page + 1}/${T.pages}`, "small", C.plain, 136, 0, { align: "top_right", ...on }));
    line("b_n", `${save.tempo} BPM`, "bold", C.bright, 0, 14);
    line("b_l1", mode === "count" ? "COUNT IN" : "PLAYING", "small", mode === "count" ? C.bright : C.plain, 0, 34);
    line("b_l2", "START  THIS BAR AGAIN", "small", C.bright, 0, 46);
    line("b_l3", "WHEEL  FASTER, SLOWER", "small", C.bright, 0, 55);
    line("b_l4", "HOLD START  STOP", "small", C.bright, 0, 64);
    return out;
  }

  function toSavedReady(): void {
    if (save.mode === "c") toReady();
    else toTuneReady();
  }

  function toTuneReady(): void {
    clearTimers();
    run++;
    mode = "tready";
    lower = null;
    upper = null;
    slots = [];
    left = null;
    tune = loadTune();
    void render(LED.off);
  }

  /** Start held on a ready screen: the other mode (section 16). */
  function switchMode(to: "m" | "c"): void {
    save.mode = to;
    dirty = true;
    if (to === "c") ui("clef");
    store();
    if (to === "m") {
      wheelOnTempo = false;
      toTuneReady();
    } else toReady();
  }

  function startTune(): void {
    if (!tune) return;
    rollDay();
    if (save.tempo === 0) {
      mode = "practice";
      cursor = 0;
      left = null;
      setLower("staff", false, MEL_ANIM);
      practiceSlots();
      void render();
    } else void startTempo(0);
  }

  /** PRACTICE, Start: the next note. Tunes are silent: the person plays them. */
  function practiceNext(): void {
    if (!tune) return;
    const leaving = tune.notes[cursor]!;
    left = leaving;
    if (cursor >= tune.notes.length - 1) {
      void finish();
      return;
    }
    cursor++;
    practiceSlots();
    void render();
  }

  function practiceMove(to: number): void {
    if (!tune) return;
    const c = Math.max(0, Math.min(tune.notes.length - 1, to));
    if (c === cursor) return;
    cursor = c;
    practiceSlots();
    void render();
  }

  /** OK in PRACTICE: this bar's first note; already there, the bar before's. */
  function barAgain(): void {
    if (!tune) return;
    const page = tune.notes[cursor]!.page;
    let first = tune.notes.findIndex((n) => n.page === page);
    if (first === cursor && first > 0) {
      const before = tune.notes[first - 1]!.page;
      first = tune.notes.findIndex((n) => n.page === before);
    }
    practiceMove(first);
  }

  /** At a tempo (section 17): one draw puts up the runner, then everything is timed from when that draw is up. */
  async function startTempo(s: number): Promise<void> {
    if (!tune) return;
    clearTimers();
    const my = ++run;
    const T = tune;
    mode = "count";
    tempoStart = Math.max(0, Math.min(T.pages - 1, s));
    pass = 0;
    setLower(`${T.layout}${save.tempo}`, true, MEL_ANIM, true);
    slots = [];
    tempoSlots(tempoStart, "done", 0, T.units);
    void render();
    await screen.idle();
    if (my !== run || stopped) return;
    const t0 = Date.now();
    const P = PAGE_FRAMES[T.layout]![save.tempo]! * FRAME_MS;
    const U = P / T.units;
    const B = 2 * U;
    const half = T.units / 2;
    const tEnd = t0 + P + (T.end - tempoStart * T.units) * U;

    const beat = (i: number) => {
      if (my !== run || stopped) return;
      const at = t0 + i * B;
      if (at >= tEnd - 1) return;
      const k = Math.floor((2 * i) / T.units);
      const u = (2 * i) % T.units;
      let turned = false;
      if (T.layout === "w") {
        // Wide pages turn in three parts, a beat each (section 24.3): on the real bar a turn is up about 450 ms
        // after its click, so two halves would leave the next bar's first beat no time to be read at 100 and 125.
        if ((u === 2 || u === 4) && tempoStart + k < T.pages) {
          tempoSlots(tempoStart + k, "next", u - 2, u);
          turned = true;
        }
        if (u === 0 && k >= 1) {
          mode = "play";
          pass = k;
          tempoSlots(tempoStart + k - 1, "next", 4, 6);
          turned = true;
        }
      } else {
        if (u === TURN_LEFT_AT && tempoStart + k < T.pages) {
          tempoSlots(tempoStart + k, "next", 0, half);
          turned = true;
        }
        if (u === 0 && k >= 1) {
          mode = "play";
          pass = k;
          tempoSlots(tempoStart + k - 1, "next", half, T.units);
          turned = true;
        }
      }
      if (turned) void render();
      later(t0 + (i + 1) * B - Date.now(), () => beat(i + 1));
    };
    beat(0);
    later(tEnd - Date.now(), () => my === run && void finish());
  }

  function tempoAgain(page: number): void {
    void startTempo(page);
  }

  async function finish(): Promise<void> {
    if (!tune) return;
    clearTimers();
    run++;
    const T = tune;
    const lastPage = T.notes[T.notes.length - 1]!.page;
    mode = "fine";
    setLower("fin", false, MEL_ANIM);
    slots = notesOn(lastPage).map((n) => slotEl(n, "done"));
    rollDay();
    const [times, top] = save.tunes[tuneId()] ?? [0, 0];
    save.tunes[tuneId()] = [times + 1, Math.max(top, save.tempo)];
    save.dtunes++;
    dirty = true;
    store();
    void render(LED.answer);
    await screen.idle();
    if (mode !== "fine" || stopped) return;
    later(FINE_MS, () => mode === "fine" && toTuneReady());
  }

  function tuneWheel(dir: 1 | -1): void {
    if (wheelOnTempo) {
      const i = MEL_TEMPOS.indexOf(save.tempo);
      const j = Math.max(0, Math.min(MEL_TEMPOS.length - 1, i + dir));
      if (j === i) return;
      save.tempo = MEL_TEMPOS[j]!;
    } else {
      tuneIdx = (tuneIdx + dir + TUNE_IDS.length) % TUNE_IDS.length;
      save.tune = tuneId();
      tune = loadTune();
    }
    saveSoon();
    void render();
  }

  function tuneInput(event: { key: string; action?: string; delta?: number }, now: number): void {
    const start = event.key === "start";
    if (mode === "fine") {
      if (event.key === "encoder" || event.action === "short" || event.action === "long") toTuneReady();
      return;
    }
    if (start && event.action === "long") {
      if (mode === "tready") switchMode("c");
      else {
        toTuneReady();
      }
      return;
    }
    if (event.key === "encoder") {
      if (now - lastOkAt < WHEEL_AFTER_OK) return;
      const dir = (event.delta ?? 0) > 0 ? 1 : -1;
      if (mode === "tready") tuneWheel(dir);
      else if (mode === "practice") practiceMove(cursor + dir);
      else if (mode === "count" || mode === "play") {
        const i = MEL_TEMPOS.indexOf(save.tempo);
        const j = Math.max(1, Math.min(MEL_TEMPOS.length - 1, i + dir));
        if (j === i) return;
        save.tempo = MEL_TEMPOS[j]!;
        saveSoon();
        tempoAgain(mode === "count" ? tempoStart : tempoStart + pass - 1);
      }
      return;
    }
    if (event.key === "ok" && event.action === "short") {
      if (mode === "tready" && tune) {
        wheelOnTempo = !wheelOnTempo;
        void render();
      } else if (mode === "practice") barAgain();
      return;
    }
    if (!start || event.action !== "short") return;
    if (mode === "practice") {
      void practiceNext();
      return;
    }
    if (now - lastStartAt < START_GUARD) return;
    lastStartAt = now;
    if (mode === "tready") startTune();
    else if (mode === "count") tempoAgain(tempoStart - 1);
    else if (mode === "play") tempoAgain(tempoStart + pass - 1);
  }

  // --------------------------------------------------------------------------------------------- input

  function quit(): void {
    if (mode === "answer") settle();
    stopped = true;
    run++;
    clearTimers();
    if (saveTimer !== undefined) clearTimeout(saveTimer);
    store();
    setTimeout(unbind, 0);
  }

  const unbind = listen("input", (event) => {
    if (stopped || !ready) return;
    const now = Date.now();
    if (event.key === "back") {
      if (event.action === "short") quit();
      return;
    }
    if (mode === "intro") {
      if (event.key === "encoder" || (event.key === "start" && event.action === "short")) toSavedReady();
      return;
    }
    if (event.key === "ok" && event.action === "press") lastOkAt = now;
    if (TUNE_MODES.includes(mode)) {
      tuneInput(event, now);
      return;
    }
    if (event.key === "start" && event.action === "long" && mode === "ready") {
      switchMode("m");
      return;
    }
    if (event.key === "encoder") {
      // OK is the wheel's press and may turn it a step.
      if (now - lastOkAt < WHEEL_AFTER_OK) return;
      changePace(event.delta);
      return;
    }
    if (event.key === "ok") {
      if (event.action !== "short") return;
      if (mode === "note") void showAnswer(true);
      else if (mode === "answer") toggleMark();
      return;
    }
    if (event.key === "start") {
      if (event.action === "long") {
        if (mode === "note" || mode === "answer" || mode === "clef") endRun();
        return;
      }
      if (event.action !== "short" || now - lastStartAt < START_GUARD) return;
      lastStartAt = now;
      if (mode === "ready") beginRun();
      else if (mode === "note") void showAnswer(false);
      else if (mode === "answer") void nextFromAnswer();
    }
  });

  void loadValues()
    .catch((err: unknown) => {
      report(err);
      return null;
    })
    .then((values) => {
      if (stopped) return;
      settings = readSettings(values);
      save = loadSave();
      rollDay();
      clef = settings.clef === "piano" ? "treble" : settings.clef;
      ready = true;
      mode = "intro";
      setUpper("animations/ui.anim", "intro");
      void render(LED.off);
      tune = loadTune();
      later(INTRO_MS, () => mode === "intro" && toSavedReady());
    });
}

main();
