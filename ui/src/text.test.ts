import { describe, expect, it } from "vitest";
import type { Claim } from "./api";
import { paragraphs, readable, seconds } from "./text";

const claim = (text: string, kind: Claim["kind"] = "fact"): Claim => ({
  text, kind, before: "", result: "Supported", reason: "", quotes: [], settled: "", note: "",
});

describe("paragraphs", () => {
  it("marks the claims and keeps all other text", () => {
    const found = paragraphs("One. Two is 5.\n\nThree.", [claim("One.", "other"), claim("Two is 5."), claim("Three.")]);
    expect(found).toEqual([
      [{ text: "One. " }, { text: "Two is 5.", claim: 1 }],
      [{ text: "Three.", claim: 2 }],
    ]);
  });

  it("tells two equal sentences apart", () => {
    const [only] = paragraphs("It fails. More. It fails.", [claim("It fails."), claim("More.", "other"), claim("It fails.")]);
    expect(only!.map((p) => p.claim)).toEqual([0, undefined, 2]);
  });

  it("shows the whole text when the claims belong to an older one", () => {
    const found = paragraphs("New text.", [claim("Old text.")]);
    expect(found).toEqual([[{ text: "New text." }]]);
  });
});

describe("readable", () => {
  it("shows the words of an answer that is still being written", () => {
    expect(readable('{"openings": ["One \\"two\\".", "Thr')).toBe('One "two".\n\nThr');
    expect(readable('{"body": "First.\\n\\nSec\\')).toBe("First.\n\nSec");
    expect(readable("")).toBe("");
  });
});

it("says how long something took", () => {
  expect(seconds(0.04)).toBe("0.0 s");
  expect(seconds(12.34)).toBe("12 s");
  expect(seconds(204)).toBe("3 min 24 s");
});
