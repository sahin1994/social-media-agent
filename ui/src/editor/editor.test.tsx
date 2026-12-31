import { act, cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { Claim } from "../api";
import { type Desk, useDesk } from "./desk";
import { compare } from "./words";

const claim = (text: string, more: Partial<Claim> = {}): Claim => ({
  text, before: "", kind: "fact", result: "Supported", reason: "", settled: "", note: "", quotes: [], ...more,
});

let desk: Desk;
const done: string[] = [];
function Screen({ text, claims }: { text: string; claims: Claim[] }) {
  desk = useDesk({
    text, claims, editable: true,
    onKey: (key) => void done.push(key),
  });
  return <div ref={desk.host} />;
}
const open = (text: string, claims: Claim[] = []) => render(<Screen text={text} claims={claims} />);
afterEach(() => { cleanup(); done.length = 0; });

const spans = () => [...document.querySelectorAll<HTMLElement>("[data-sentence]")].map((s) => [s.textContent, [...s.classList].filter((c) => c !== "claim").sort().join(" ")]);
const type = (at: number, words: string) => act(() => desk.editor!.view.dispatch(desk.editor!.state.tr.insertText(words, at + 1)));
const press = (key: string, more: KeyboardEventInit = {}) =>
  act(() => void desk.editor!.view.dom.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...more })));

it.each(["One.", "One.\n\nTwo.", "One.\nTwo.\n\n\n\nThree.", "One.\n\n\nTwo.", ""])("gives back exactly the text it was given: %j", (text) => {
  open(text);
  expect(desk.text).toBe(text);
});

it("shows the result of each sentence, and only a changed one loses it", () => {
  open("It broke. We held.\n\nWhy?", [claim("It broke."), claim("We held.", { result: "Not found" }), claim("Why?", { kind: "other", result: null })]);
  expect(spans()).toEqual([["It broke.", "here supported"], ["We held.", "missing"], ["Why?", "plain"]]);
  type(5, "really ");
  expect(spans()[0]![1]).toBe("changed here");
  expect(spans()[1]![1]).toBe("missing");
});

it("knows the sentence with the cursor and the words that are selected", () => {
  open("It broke. It held.\n\nWhy?");
  act(() => desk.select(10, 12));
  expect(desk.place).toEqual({ sentences: [1], words: "It" });
  act(() => desk.select(0, 12));
  expect(desk.place).toEqual({ sentences: [0, 1], words: "" });
  act(() => desk.select(10, 18));
  expect(desk.place).toEqual({ sentences: [1], words: "" }); // all of it is not a part of it
  act(() => desk.select(21));
  expect(desk.place).toEqual({ sentences: [2], words: "" });
});

it("undoes typing first, and says so when there is none left", () => {
  open("It broke.");
  type(9, " Twice.");
  press("z", { ctrlKey: true });
  expect(desk.text).toBe("It broke.");
  expect(done).toEqual([]);
  press("z", { ctrlKey: true });
  expect(done).toEqual(["undo"]);
  press("z", { ctrlKey: true, shiftKey: true });
  expect(desk.text).toBe("It broke. Twice.");
  press("z", { ctrlKey: true, shiftKey: true });
  expect(done).toEqual(["undo", "redo"]);
});

it("passes on the keys for checking and for the menu", () => {
  open("It broke.");
  press("Enter", { ctrlKey: true });
  press("k", { ctrlKey: true });
  expect(done).toEqual(["check", "menu"]);
  expect(desk.text).toBe("It broke.");
});

it("takes another text without mixing it with the typing before, and keeps the cursor in its sentence", () => {
  open("It broke. It held. We left.");
  type(8, "n");
  act(() => desk.select(21));
  act(() => desk.take("It broke badly today. It held. We left."));
  expect(desk.text).toBe("It broke badly today. It held. We left.");
  expect(desk.place.sentences).toEqual([2]);
  expect([desk.canUndo, desk.canRedo]).toEqual([false, false]);
});

it("pastes paragraphs and line breaks, and nothing of the formatting", () => {
  open("Start. End.");
  act(() => desk.select(6));
  const read: string[] = [];
  const data = { getData: (kind: string) => { read.push(kind); return kind === "text/plain" ? " One.\r\nTwo.\n\nThree." : "<h1>One</h1><img src=x onerror=alert(1)>"; } };
  const event = Object.assign(new Event("paste", { bubbles: true, cancelable: true }), { clipboardData: data });
  act(() => void desk.editor!.view.dom.dispatchEvent(event));
  expect(desk.text).toBe("Start. One.\nTwo.\n\nThree. End.");
  expect(read).toEqual(["text/plain"]); // the page of a stranger is not even read
});

it("keeps room for a card below the paragraph of its sentence", () => {
  open("It broke. It held.\n\nWhy?");
  act(() => desk.keepRoom([{ key: "c0", sentence: 0, height: 120 }]));
  const room = document.querySelector<HTMLElement>('[data-room="c0"]')!;
  expect(room.style.height).toBe("120px");
  expect(room.previousElementSibling!.textContent).toBe("It broke. It held.");
  expect(desk.text).toBe("It broke. It held.\n\nWhy?");
});

it("marks the words that are new and the ones that are gone", () => {
  expect(compare("It failed in most runs.", "It often failed in runs.")).toEqual({
    old: [{ text: "It failed in ", other: false }, { text: "most ", other: true }, { text: "runs.", other: false }],
    now: [{ text: "It ", other: false }, { text: "often ", other: true }, { text: "failed in runs.", other: false }],
  });
  expect(compare("Old.", "").now).toEqual([]);
  // One or two words between changed ones would only make it hard to read
  expect(compare("Instead, it forgot to answer in the right format.", "Still, it couldn't match the structure I wanted.").now)
    .toEqual([{ text: "Still, it couldn't match the structure I wanted.", other: true }]);
  // But a word that is still there is never crossed out when words were only taken out
  expect(compare("Most of its agent steps worked just fine.", "Most of its steps worked fine.").old.filter((p) => p.other).map((p) => p.text))
    .toEqual(["agent ", "just "]);
});
