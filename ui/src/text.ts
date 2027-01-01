/** Small helpers for text. No screen code here. */
import type { Run } from "./api";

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

/** A day written as 2026-05-31. Noon, so that no time zone makes another day of it. */
export const dayOf = (iso: string): string => day(Date.parse(`${iso}T12:00`) / 1000);

export function ago(time: number, now = Date.now() / 1000): string {
  const midnight = (t: number) => new Date(t * 1000).setHours(0, 0, 0, 0);
  const days = Math.round((midnight(now) - midnight(time)) / 86_400_000);
  return days <= 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
}

const ADDRESS = /^(?:https?:\/\/|www\.|github\.com\/)\S+$/i;
const REPO = /^https?:\/\/(?:www\.)?github\.com\/[\w-]+\/[\w.-]+\/?$/i;

/** One line can hold an idea, addresses, or both. */
export function ideaAndLinks(line: string): { idea: string; links: string[] } {
  const words = line.split(/\s+/).filter(Boolean);
  const links = words.filter((w) => ADDRESS.test(w)).map((w) => w.replace(/[.,;:)]+$/, ""));
  return {
    idea: words.filter((w) => !ADDRESS.test(w)).join(" "),
    links: links.map((w) => (/^https?:/i.test(w) ? w : `https://${w}`)),
  };
}

export const isRepo = (url: string): boolean => REPO.test(url);

/** The first line of a post, cut between two words when it is long. */
export function firstLine(text: string, most = 140): string {
  const line = text.trimStart().split("\n")[0]!;
  return line.length <= most ? line : `${line.slice(0, most).replace(/\s+\S*$/, "")} ...`;
}

/** A post from a link alone has no idea until its page was read. */
export const nameOf = (run: Run): string => firstLine(run.idea || run.links?.[0] || run.own_links?.[0] || "A post without a title");

export const count = (n: number, one: string, many = `${one}s`): string => `${n} ${n === 1 ? one : many}`;
