/**
 * The music of Prima Vista as rules (tools/DESIGN.md section 12): a note is a clef, a step and an accidental, and
 * everything else is computed. tools/check_music.mjs compares these rules with every note in tools/notes.json.
 */

export type Clef = "treble" | "bass" | "alto";
export type Acc = "n" | "s" | "f";
export type Range = "ledger" | "staff" | "lines" | "spaces";
export type ToneSetting = "concert" | "octave_down" | "bb" | "eb" | "f" | "off";

/** The diatonic number of each clef's bottom line: E4, G2 and F3 (letter = d % 7 from C, octave = d / 7). */
const BOTTOM: Record<Clef, number> = { treble: 30, bass: 18, alto: 24 };

export const STEPS: Record<Range, number[]> = {
  ledger: [-2, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
  staff: [-1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  lines: [0, 2, 4, 6, 8],
  spaces: [1, 3, 5, 7],
};

const LETTERS = "CDEFGAB";
const SOLFEGE = ["DO", "RE", "MI", "FA", "SOL", "LA", "SI"];
const SEMITONE = [0, 2, 4, 5, 7, 9, 11];
const PITCH = ["c", "cs", "d", "ds", "e", "f", "fs", "g", "gs", "a", "as", "b"];
const SIGN: Record<Acc, string> = { n: "", s: "#", f: "b" };
const SHIFT: Record<Exclude<ToneSetting, "off">, number> = { concert: 0, octave_down: -12, bb: -2, eb: -9, f: -7 };
/** The tone files cover E flat 2 to A5. */
const TONE_LOW = 39;
const TONE_HIGH = 81;

export type Note = { clef: Clef; step: number; acc: Acc };

const diatonic = (n: Note) => BOTTOM[n.clef] + n.step;
export const letterOf = (n: Note) => LETTERS[diatonic(n) % 7]!;
export const octaveOf = (n: Note) => Math.floor(diatonic(n) / 7);
export const syllableOf = (n: Note) => SOLFEGE[diatonic(n) % 7]!;
export const sign = (n: Note) => SIGN[n.acc];

/** The accidentals a place may take: only the five black keys, and nothing on the top place (step 10). */
export function accidentalsOf(clef: Clef, step: number): Acc[] {
  if (step >= 10) return [];
  const letter = LETTERS[(BOTTOM[clef] + step) % 7]!;
  const out: Acc[] = [];
  if ("CDFGA".includes(letter)) out.push("s");
  if ("DEGAB".includes(letter)) out.push("f");
  return out;
}

export function midiOf(n: Note): number {
  const d = diatonic(n);
  return 12 * (Math.floor(d / 7) + 1) + SEMITONE[d % 7]! + (n.acc === "s" ? 1 : n.acc === "f" ? -1 : 0);
}

/** The tone to play, moved by the instrument's transposition and brought back by octaves into the files there are. */
export function toneOf(n: Note, tone: ToneSetting): string | null {
  if (tone === "off") return null;
  let m = midiOf(n) + SHIFT[tone];
  while (m < TONE_LOW) m += 12;
  while (m > TONE_HIGH) m -= 12;
  return `sounds/n_${PITCH[m % 12]}${Math.floor(m / 12) - 1}.snd`;
}

/** Index of the note's sections, `in_<index>` and `rv_<index>`. */
export const indexOf = (n: Note) => n.step + 2;
export const noteFile = (n: Note) => `animations/${n.acc === "s" ? "sharps" : n.acc === "f" ? "flats" : "notes"}.anim`;

/** `F#5`, `Bb2`, `C4`. */
export const spelled = (n: Note) => `${letterOf(n)}${sign(n)}${octaveOf(n)}`;
/** `FA#`, `SIb`. */
export const solfege = (n: Note) => `${syllableOf(n)}${sign(n)}`;

/** The key the "tricky" counts are kept under: `t8n` is treble, index 8, natural. */
export const keyOf = (n: Note) => `${n.clef[0]}${indexOf(n)}${n.acc}`;
export function fromKey(key: string): Note | null {
  const m = /^([tba])(\d+)([nsf])$/.exec(key);
  if (!m) return null;
  const clef: Clef = m[1] === "t" ? "treble" : m[1] === "b" ? "bass" : "alto";
  return { clef, step: Number(m[2]) - 2, acc: m[3] as Acc };
}

/** The back display (section 9): the note's picture and its accidental's, all linear in the step. */
export function backOf(n: Note) {
  const ledger = n.step === -2 || n.step === 10;
  return {
    note: { path: ledger ? "images/back_note_ledger.png" : "images/back_note.png", x: ledger ? 51 : 56, y: 52 - 4 * n.step },
    acc:
      n.acc === "s"
        ? { path: "images/back_sharp.png", x: 38, y: 45 - 4 * n.step }
        : n.acc === "f"
          ? { path: "images/back_flat.png", x: 39, y: 41 - 4 * n.step }
          : null,
  };
}

/** The range's lowest and highest note, for the ready screen: `C4 TO A5`. */
export function rangeText(clef: Clef, range: Range): string {
  if (range === "lines") return "LINES";
  if (range === "spaces") return "SPACES";
  const s = STEPS[range];
  return `${spelled({ clef, step: s[0]!, acc: "n" })} TO ${spelled({ clef, step: s[s.length - 1]!, acc: "n" })}`;
}
