import { describe, expect, it } from "vitest";
import { readable, seconds } from "./text";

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
