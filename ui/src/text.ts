/** Small helpers for text. No screen code here. */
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
