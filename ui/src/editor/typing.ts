/** Typed text that was not saved yet. It is kept until it is, also when the window is closed. */
import type { Draft } from "../api";

export interface Typing {
  text: string;
  shown: string; // the saved text it began with
}

const inMemory = new Map<string, Typing>(); // for a browser that stores nothing, until the window is closed

export function keptTyping(id: string): Typing | null {
  try {
    const kept = JSON.parse(localStorage.getItem(`typing-${id}`) ?? "null");
    if (typeof kept?.text === "string" && typeof kept.shown === "string") return kept;
  } catch { /* blocked or damaged */ }
  return inMemory.get(id) ?? null;
}

/** Says whether it would still be there after the window was closed. */
export function keepTyping(id: string, typing: Typing | null): boolean {
  if (typing) inMemory.set(id, typing);
  else inMemory.delete(id);
  try {
    if (typing) localStorage.setItem(`typing-${id}`, JSON.stringify(typing));
    else localStorage.removeItem(`typing-${id}`);
    return true;
  } catch {
    return typing === null;
  }
}

export function isUnsaved(id: string, draft: Draft): boolean {
  const kept = keptTyping(id);
  return kept !== null && kept.text.trim() !== draft.text;
}
