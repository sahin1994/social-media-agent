/** Small helpers for text. No screen code here. */
import type { Claim } from "./api";

export interface Piece {
  text: string;
  claim?: number;
}

/** The draft in paragraphs, with every checked sentence marked by the number of its claim. */
export function paragraphs(text: string, claims: Claim[]): Piece[][] {
  const pieces: Piece[] = [];
  let done = 0;
  // The claims stand in the order of the text, so two equal sentences are told apart
  let from = 0;
  claims.forEach((claim, i) => {
    const at = text.indexOf(claim.text, from);
    if (at < 0) return; // the claims of an older text
    from = at + claim.text.length;
    if (claim.kind === "other") return;
    if (at > done) pieces.push({ text: text.slice(done, at) });
    pieces.push({ text: claim.text, claim: i });
    done = from;
  });
  if (done < text.length) pieces.push({ text: text.slice(done) });

  const found: Piece[][] = [[]];
  for (const piece of pieces) {
    piece.text.split(/\n\s*\n/).forEach((part, i) => {
      if (i > 0) found.push([]);
      if (part) found.at(-1)!.push({ ...piece, text: part });
    });
  }
  return found.filter((p) => p.length > 0);
}

/** The model answers in JSON. This shows only its words, also when the answer is not finished. */
export function readable(json: string): string {
  const words: string[] = [];
  for (const [, inside = "", end] of json.matchAll(/"((?:[^"\\]|\\.)*)("\s*:|"|\\?$)/g)) {
    if (end?.endsWith(":")) continue; // the name of a field
    try {
      words.push(JSON.parse(`"${inside.replace(/\\u[\da-f]{0,3}$/i, "")}"`) as string);
    } catch {
      words.push(inside);
    }
  }
  return words.filter(Boolean).join("\n\n");
}

export function seconds(time: number): string {
  if (time < 10) return `${time.toFixed(1)} s`;
  if (time < 60) return `${Math.round(time)} s`;
  const whole = Math.round(time);
  return `${Math.floor(whole / 60)} min ${whole % 60} s`;
}

export const site = (url: string): string => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};

export const day = (time: number): string =>
  new Date(time * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

export const count = (n: number, one: string, many = `${one}s`): string => `${n} ${n === 1 ? one : many}`;
