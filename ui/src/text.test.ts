import { describe, expect, it } from "vitest";
import { ago, dayOf, firstLine, ideaAndLinks, isRepo, readable, seconds } from "./text";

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

it("splits one line into an idea and addresses", () => {
  expect(ideaAndLinks("Look at this: github.com/me/judge, and node.js/react")).toEqual({ idea: "Look at this: and node.js/react", links: ["https://github.com/me/judge"] });
  expect(ideaAndLinks("http://a.example/x.")).toEqual({ idea: "", links: ["http://a.example/x"] });
  expect([isRepo("https://github.com/me/judge"), isRepo("https://github.com/me"), isRepo("https://example.com/me/judge")]).toEqual([true, false, false]);
});

it("counts days on the clock of the person", () => {
  const noon = new Date(2027, 0, 2, 12).getTime() / 1000;
  const at = (day: number, hour: number) => new Date(2027, 0, day, hour).getTime() / 1000;
  expect([ago(at(2, 1), noon), ago(at(1, 23), noon), ago(at(1, 1) - 86400, noon)]).toEqual(["today", "yesterday", "2 days ago"]);
  expect(dayOf("2026-03-04")).toBe("4 March 2026");
});

it("cuts a long first line between two words", () => {
  expect(firstLine("One two three\nfour", 9)).toBe("One two ...");
  expect(firstLine("One two\nthree", 9)).toBe("One two");
});
