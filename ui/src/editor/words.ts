/** Which words of a sentence are new, and which are gone. */
import { align } from "./sentences";

export interface Piece {
  text: string;
  other: boolean; // stands only on this side
}

export function compare(old: string, now: string): { old: Piece[]; now: Piece[] } {
  const before = old.match(/\S+\s*/g) ?? [];
  const after = now.match(/\S+\s*/g) ?? [];
  const found = align(before.map((w) => w.trim()), after.map((w) => w.trim()));
  const kept = new Set(found);
  return {
    old: join(before, (i) => !kept.has(i)),
    now: join(after, (i) => found[i] === -1),
  };
}

function join(words: string[], other: (i: number) => boolean): Piece[] {
  const pieces: Piece[] = [];
  words.forEach((text, i) => {
    const last = pieces.at(-1);
    if (last && last.other === other(i)) last.text += text;
    else pieces.push({ text, other: other(i) });
  });
  return pieces;
}
