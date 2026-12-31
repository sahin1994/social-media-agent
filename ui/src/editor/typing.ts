/** Typed text that was not saved yet. It is kept until it is, also when the window is closed. */
import type { Draft } from "../api";

export interface Typing {
  text: string;
  shown: string; // the saved text it began with
}

export const keptTyping = (id: string): Typing | null => JSON.parse(localStorage.getItem(`typing-${id}`) ?? "null");

export const keepTyping = (id: string, typing: Typing | null) =>
  typing ? localStorage.setItem(`typing-${id}`, JSON.stringify(typing)) : localStorage.removeItem(`typing-${id}`);

export function isUnsaved(id: string, draft: Draft): boolean {
  const kept = keptTyping(id);
  return kept !== null && kept.text.trim() !== draft.text;
}
