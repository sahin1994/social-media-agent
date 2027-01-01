/** The names of the places where the agent looks for topics. */
import type { Kind, Place } from "./api";
import { site } from "./text";

export const KINDS: Record<Kind, string> = { papers: "Papers", news: "News", repo: "Your repos", folder: "Your notes" };

export function placeName({ kind, where }: Place): string {
  if (kind === "news") return site(where);
  if (kind === "papers") return where === "daily" ? "Hugging Face daily papers" : `arXiv ${where}`;
  return where;
}
