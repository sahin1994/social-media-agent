/** Which sentence of the text belongs to which checked sentence. No screen code here. */
import type { Claim } from "../api";

export interface Sentence {
  text: string;
  from: number; // where it stands in the text
  to: number;
}

// The same rules as `split_draft` in claims.py. tests/shared/sentences.json keeps them together
const END = /(?<=[.!?])\s+(?=["'“‘([]?[A-Z0-9])/g;
const SHORT = /(?<![\p{L}\p{N}_])(?:vs|e\.g|i\.e|al|Dr|Mr|Mrs|Ms|approx|[A-Z])\.$/u;
const BEFORE_NUMBER = /(?<![\p{L}\p{N}_])(?:Fig|No|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.$/u;

// Words that only make sense with the sentence before, as `_LEANS` in claims.py. tests/shared/leans.json
const LEANS = /(?<![\p{L}\p{N}_])(?:it|its|this|that|these|those|they|them|their|he|him|his|she|her|both|same)(?![\p{L}\p{N}_])|^(?:But|And|So|Yet|Still|Then|Also|Instead|However)(?![\p{L}\p{N}_])/iu;

export function split(text: string): Sentence[] {
  const found: Sentence[] = [];
  for (const line of text.matchAll(/[^\n\r\v\f\x1c-\x1e\x85\u2028\u2029]+/g)) {
    const words = line[0].trim();
    if (!words) continue;
    const at = line.index + line[0].indexOf(words);
    let start = 0;
    const add = (end: number) => found.push({ text: words.slice(start, end), from: at + start, to: at + end });
    for (const end of words.matchAll(END)) {
      const before = words.slice(start, end.index);
      const next = words[end.index + end[0].length] ?? "";
      if (SHORT.test(before) || (/\d/.test(next) && BEFORE_NUMBER.test(before))) continue;
      add(end.index);
      start = end.index + end[0].length;
    }
    add(words.length);
  }
  return found;
}

/** For every new sentence the place of the same old one, or -1. Keeps the order of both. */
export function align(old: string[], now: string[]): number[] {
  const found = now.map(() => -1);
  let start = 0;
  while (start < old.length && start < now.length && old[start] === now[start]) found[start] = start++;
  let a = old.length;
  let b = now.length;
  while (a > start && b > start && old[a - 1] === now[b - 1]) found[--b] = --a;
  // The longest row of sentences that stand in both, for the part between
  const best = Array.from({ length: a - start + 1 }, () => new Array<number>(b - start + 1).fill(0));
  for (let i = a - 1; i >= start; i--) {
    for (let j = b - 1; j >= start; j--) {
      best[i - start]![j - start] = old[i] === now[j]
        ? best[i - start + 1]![j - start + 1]! + 1
        : Math.max(best[i - start + 1]![j - start]!, best[i - start]![j - start + 1]!);
    }
  }
  for (let i = start, j = start; i < a && j < b; ) {
    if (old[i] === now[j]) found[j++] = i++;
    else if (best[i - start + 1]![j - start]! >= best[i - start]![j - start + 1]!) i++;
    else j++;
  }
  return found;
}

export interface Marked extends Sentence {
  claim: number; // its place among the checked sentences, or -1 if it was changed since
}

/** A sentence keeps its result only while it, and the text it leans on, stand as they were checked. */
export function mark(text: string, claims: Pick<Claim, "text" | "before">[]): Marked[] {
  const now = split(text);
  const places = align(claims.map((c) => c.text), now.map((s) => s.text));
  const marked: Marked[] = [];
  now.forEach((sentence, i) => {
    const place = places[i]!;
    const before = claims[place]?.before ?? "";
    const same = !before ? i === 0 || !LEANS.test(sentence.text) : (i > 0 && marked[i - 1]!.claim === place - 1 && before.endsWith(now[i - 1]!.text));
    marked.push({ ...sentence, claim: place >= 0 && same ? place : -1 });
  });
  return marked;
}

/** A sentence as it was, and which one of several equal ones. */
export interface Old {
  old: string;
  nth: number;
  of: number;
}

export function oldOf(text: string, number: number): Old {
  const all = split(text).map((s) => s.text);
  const old = all[number - 1] ?? "";
  const same = (list: string[]) => list.filter((s) => s === old).length;
  return { old, nth: same(all.slice(0, number)), of: same(all) };
}

/** Where it stands now, or -1. Nothing is ever put in a place that only looks like it. */
export function placeOf(now: Sentence[], { old, nth, of }: Old): number {
  const all = now.flatMap((s, i) => (s.text === old ? [i] : []));
  return all.length === of ? (all[nth - 1] ?? -1) : -1;
}
