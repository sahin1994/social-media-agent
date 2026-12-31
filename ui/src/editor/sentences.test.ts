import { Schema } from "@tiptap/pm/model";
import { EditorState } from "@tiptap/pm/state";
import { expect, it } from "vitest";
import leaning from "../../../tests/shared/leans.json";
import cases from "../../../tests/shared/sentences.json";
import { align, mark, split } from "./sentences";

it.each(cases as [string, string[]][])("splits %j like the agent does", (text, sentences) => {
  const found = split(text);
  expect(found.map((s) => s.text)).toEqual(sentences);
  for (const s of found) expect(text.slice(s.from, s.to)).toBe(s.text);
});

it("finds the same sentences again after one was changed, removed or added", () => {
  expect(align(["A", "B", "C"], ["A", "X", "C"])).toEqual([0, -1, 2]);
  expect(align(["A", "B", "C"], ["A", "C"])).toEqual([0, 2]);
  expect(align(["A", "B"], ["A", "X", "B"])).toEqual([0, -1, 1]);
  expect(align(["A", "B", "A"], ["B", "A"])).toEqual([1, 2]);
  expect(align([], ["A"])).toEqual([-1]);
  expect(align(["A"], [])).toEqual([]);
});

it("takes the result away when the sentence it leans on was changed", () => {
  const claims = [{ text: "It broke.", before: "" }, { text: "That hurt.", before: "It broke." }, { text: "We left.", before: "" }];
  expect(mark("It broke. That hurt. We left.", claims).map((s) => s.claim)).toEqual([0, 1, 2]);
  expect(mark("It held. That hurt. We left.", claims).map((s) => s.claim)).toEqual([-1, -1, 2]);
  // Another sentence in the same place, with a result of its own
  const taken = [{ text: "It held.", before: "" }, ...claims.slice(1)];
  expect(mark("It held. That hurt. We left.", taken).map((s) => s.claim)).toEqual([0, -1, 2]);
});

it.each(leaning as [string, boolean][])("takes the result of the first sentence away when a new one stands before it, if it leans on it: %s", (text, leans) => {
  expect(mark(text, [{ text, before: "" }])[0]!.claim).toBe(0);
  expect(mark(`We left. ${text}`, [{ text, before: "" }])[1]!.claim).toBe(leans ? -1 : 0);
});

const schema = new Schema({
  nodes: {
    doc: { content: "paragraph+" },
    paragraph: { content: "(text|br)*", toDOM: () => ["p", 0] },
    text: {},
    br: { inline: true, leafText: () => "\n" },
  },
});

it("keeps every color on its own sentence through thousands of random changes", () => {
  let seed = 7;
  const random = (n: number) => (seed = (seed * 48271) % 2147483647) % n;
  const words = ["Agents repeat fixes.", "It failed in 41% of tests.", "That hurt.", "We left 🚀 early.", "It failed in 41% of tests.", "Why?", "On Dec. 10 it shipped."];
  const bits = ["x", " ", ". ", "A", "🚀", "4", "\n", ". New one. "];
  for (let round = 0; round < 60; round++) {
    const claims = words.map((text, i) => ({ text, before: i === 2 ? words[1]! : "" }));
    const block = (list: string[]) => schema.node("paragraph", null, [schema.text(list.join(" "))]);
    let state = EditorState.create({ doc: schema.node("doc", null, [block(words.slice(0, 3)), block(words.slice(3))]) });
    for (let change = 0; change < 40; change++) {
      const size = state.doc.content.size;
      const at = random(size + 1);
      const tr = state.tr;
      const kind = random(4);
      const spot = tr.doc.resolve(at);
      if (kind === 0 && spot.parent.isTextblock) {
        const bit = bits[random(bits.length)]!;
        if (bit === "\n") tr.insert(at, schema.node("br"));
        else tr.insertText(bit, at);
      } else if (kind === 1) tr.delete(at, Math.min(size, at + random(12)));
      else if (kind === 2 && spot.parent.isTextblock) tr.split(at);
      state = state.apply(tr);

      const text = state.doc.textBetween(0, state.doc.content.size, "\n\n", (n) => n.type.spec.leafText?.(n) ?? "");
      let last = -1;
      for (const s of mark(text, claims)) {
        // The place in the text is the place in the document, one further
        expect(state.doc.textBetween(s.from + 1, s.to + 1, "\n\n", "\n")).toBe(s.text);
        if (s.claim < 0) continue;
        expect(s.text).toBe(claims[s.claim]!.text);
        expect(s.claim).toBeGreaterThan(last);
        last = s.claim;
      }
    }
  }
});
