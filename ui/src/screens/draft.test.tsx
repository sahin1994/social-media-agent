import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import type { Editor } from "@tiptap/core";
import { expect, it, vi } from "vitest";
import type { Change, Suggestion, Version } from "../api";
import { app, claim, draft, open, post } from "../testing";

const TEXT = "I saw it. It failed in 41% of tests.";
const field = async () => {
  const element = await screen.findByRole("textbox", { name: "The text of the post" });
  return (element as unknown as { editor: Editor }).editor;
};
const text = (editor: Editor) => editor.getText({ blockSeparator: "\n\n" });
const type = (editor: Editor, words: string, at = editor.state.doc.content.size - 1) =>
  act(() => editor.view.dispatch(editor.state.tr.insertText(words, at)));
const cursor = (editor: Editor, from: number, to = from) => act(() => void editor.commands.setTextSelection({ from: from + 1, to: to + 1 }));
const press = (editor: Editor, key: string, more = {}) =>
  act(() => void editor.view.dom.dispatchEvent(new KeyboardEvent("keydown", { key, ctrlKey: true, bubbles: true, cancelable: true, ...more })));
const button = (name: string | RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;
const last = () => app.sent.at(-1)!;

const version = (words: string, more: Partial<Version> = {}): Version => ({ text: words, state: "fits", reason: "", added: "", ...more });
const change = (number: number, old: string, versions: Version[], more: Partial<Change> = {}): Change => ({ number, old, nth: 1, of: 1, versions, done: false, ...more });
const suggestion = (changes: Change[], more: Partial<Suggestion> = {}, how: Suggestion["request"]["how"] = "source"): Suggestion => ({
  id: "x1", state: "ready", problem: "", changes,
  request: { how, sentences: changes.map((c) => c.number), text: TEXT, shown: TEXT, words: "", ask: "", why: "" }, ...more,
});
const BAD = "It failed in 41% of tests.";
const two = () => suggestion([change(2, BAD, [version("It failed in 14% of tests."), version("In 14% of tests it failed every time.", { state: "look", reason: "The source does not say: every time" })])]);

it("starts at the sentence that is open, with its result, its quote and what can be done", async () => {
  open("/posts/7/draft");
  const side = await screen.findByRole("region", { name: "The sentence you are in" });
  expect(within(side).getByText("Doesn't match")).toBeTruthy();
  expect(within(side).getByText("The source says 14%")).toBeTruthy();
  expect(within(side).getByText(`Quote for ${BAD}`)).toBeTruthy();
  expect(within(side).getByRole("button", { name: "I checked this myself" })).toBeTruthy();
  cursor(await field(), 2);
  expect(within(side).getByText("Your words")).toBeTruthy();
  expect(within(side).queryByRole("button", { name: "Remove it" })).toBeNull();
});

it("offers what fits first, and asks for new versions without touching the text", async () => {
  const user = open("/posts/7/draft");
  const editor = await field();
  press(editor, "k");
  const menu = await screen.findByRole("group", { name: "Change this sentence" });
  expect(within(menu).getAllByRole("button").map((b) => b.textContent)).toEqual(["Match the source", "Make it my view", "Shorter", "Plainer words", "Something else"]);
  expect(document.activeElement).toBe(within(menu).getByRole("button", { name: "Match the source" }));
  await user.click(within(menu).getByRole("button", { name: "Match the source" }));
  expect(last()).toEqual({ method: "POST", path: "/posts/7/suggest", body: { how: "source", sentences: [2], text: TEXT, shown: TEXT, words: "", ask: "", why: "" } });
  expect(text(editor)).toBe(TEXT);
});

it("asks for the reason behind a view, which can be left out", async () => {
  const user = open("/posts/7/draft");
  press(await field(), "k");
  await user.click(await screen.findByRole("button", { name: "Make it my view" }));
  await user.type(screen.getByLabelText("What makes you think so?"), "I ran it twice");
  await user.click(button("Write it"));
  expect(last().body).toMatchObject({ how: "view", sentences: [2], why: "I ran it twice" });
});

it("changes only the selected words when some are selected", async () => {
  const user = open("/posts/7/draft");
  const editor = await field();
  cursor(editor, 10, 19);
  press(editor, "k");
  await user.click(await screen.findByRole("button", { name: "Something else" }));
  expect(button("Write it").disabled).toBe(true);
  await user.type(screen.getByLabelText("What should change?"), "softer");
  await user.click(button("Write it"));
  expect(last().body).toMatchObject({ how: "ask", sentences: [2], words: "It failed", ask: "softer" });
});

it("goes back to the text with Escape", async () => {
  open("/posts/7/draft");
  const editor = await field();
  press(editor, "k");
  const first = await screen.findByRole("button", { name: "Match the source" });
  act(() => void first.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
  expect(screen.queryByRole("group", { name: "Change this sentence" })).toBeNull();
  expect(document.activeElement).toBe(editor.view.dom);
});

it("shows the versions one by one with their check, and takes the chosen one with all that was typed", async () => {
  app.now = post({ suggestion: two() });
  const user = open("/posts/7/draft");
  const editor = await field();
  const card = await screen.findByRole("region", { name: `New versions of: ${BAD}` });
  expect(within(card).getByText("1 of 2")).toBeTruthy();
  expect(within(card).getByText("Fits the source")).toBeTruthy();
  expect([...card.querySelectorAll("ins")].map((w) => w.textContent?.trim())).toEqual(["14%"]);
  expect([...card.querySelectorAll("del")].map((w) => w.textContent?.trim())).toEqual(["41%"]);
  await user.click(within(card).getByRole("button", { name: "Next version" }));
  expect(within(card).getByText("2 of 2")).toBeTruthy();
  expect(within(card).getByText("The source does not say: every time")).toBeTruthy();
  type(editor, " More.");
  await user.click(within(card).getByRole("button", { name: "Use this" }));
  expect(last().body).toEqual({ do: "accept", suggestion: "x1", picks: [[0, 1]], text: `${TEXT} More.`, shown: TEXT });
  expect(document.activeElement).toBe(editor.view.dom);
});

it("keeps the own sentence, or asks again", async () => {
  app.now = post({ suggestion: two() });
  const user = open("/posts/7/draft");
  await user.click(await screen.findByRole("button", { name: "Try again" }));
  expect(last()).toMatchObject({ path: "/posts/7/suggest", body: { how: "source", sentences: [2] } });
  await user.click(button("Keep mine"));
  expect(last()).toMatchObject({ method: "DELETE", path: "/posts/7/suggest?change=0" });
});

it("shows changes of the whole post one by one, and takes all that fit", async () => {
  const changes = [change(1, "I saw it.", [version("I saw that.")]), change(2, BAD, [version("", { state: "look", reason: "The sentence would be gone" })])];
  app.now = post({ suggestion: suggestion(changes, { request: { ...two().request, how: "shorter", sentences: [] } }) });
  const user = open("/posts/7/draft");
  expect(await screen.findAllByRole("region", { name: /^New versions of/ })).toHaveLength(2);
  expect(screen.getByText("Take this sentence out")).toBeTruthy();
  // It stands where the request was made, so it is seen wherever the page is
  expect(within(screen.getByRole("region", { name: "Change the whole post" })).getByText(/2 changes below/)).toBeTruthy();
  await user.click(button("Use the 1 that fits"));
  expect(last().body).toMatchObject({ do: "accept", picks: [[0, 0]] });
  await user.click(button("Keep all of mine"));
  expect(last()).toMatchObject({ method: "DELETE", path: "/posts/7/suggest" });
});

it("does not offer a version for a sentence that was changed meanwhile", async () => {
  app.now = post({ suggestion: two() });
  const user = open("/posts/7/draft");
  type(await field(), "really ", 14);
  expect(screen.queryByRole("button", { name: "Use this" })).toBeNull();
  expect(screen.getByText(/You changed this sentence, so its new versions do not fit any more/)).toBeTruthy();
  await user.click(button("Throw them away"));
  expect(last().path).toBe("/posts/7/suggest");
});

it("says why nothing could be written, and lets the person stop it before", async () => {
  app.now = post({ suggestion: suggestion([], { state: "writing", request: two().request }) });
  let user = open("/posts/7/draft");
  await screen.findByText("Writing three versions");
  await user.click(button("Stop"));
  expect(last()).toMatchObject({ method: "DELETE", path: "/posts/7/suggest" });
  cleanup();
  app.now = post({ suggestion: suggestion([], { state: "failed", problem: "Is Ollama running?", request: two().request }) });
  user = open("/posts/7/draft");
  expect(await screen.findByText("Is Ollama running?")).toBeTruthy();
  await user.click(button("Try again"));
  expect(last().body).toMatchObject({ how: "source" });
});

it("checks typed text only when asked, and says that it is not checked yet", async () => {
  const user = open("/posts/7/draft");
  const editor = await field();
  type(editor, " More.");
  expect(app.sent).toEqual([]);
  expect(screen.getByText("Your changes are not checked yet")).toBeTruthy();
  expect(button("Remove it").disabled).toBe(true);
  await user.click(button("Check the changes"));
  expect(last().body).toEqual({ do: "edit", text: `${TEXT} More.`, shown: TEXT });
  press(editor, "Enter");
  expect(app.sent).toHaveLength(2);
});

it("keeps what was typed when it could not be saved, on another screen, and in a new window", async () => {
  const user = open("/posts/7/draft");
  type(await field(), " More.");
  app.answer = (path) => (path.endsWith("/reply") ? [409, { problem: "Busy" }] : undefined);
  await user.click(button("Check the changes"));
  expect((await screen.findByRole("alert")).textContent).toBe("Busy");
  expect(text(await field())).toBe(`${TEXT} More.`);
  cleanup();
  open("/posts/7/draft");
  expect(text(await field())).toBe(`${TEXT} More.`);
  await user.click(button("Throw my changes away"));
  expect(text(await field())).toBe(TEXT);
  expect(localStorage).toHaveLength(0);
});

it("approves nothing while typed text was not checked", async () => {
  app.now = post({ post: draft({ open: [], why_not: [] }) });
  open("/posts/7/draft");
  type(await field(), " More.");
  expect(screen.queryByRole("link", { name: "Preview and publish" })).toBeNull();
  cleanup();
  open("/posts/7/publish");
  expect(((await screen.findByRole("button", { name: "Approve this text" })) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText(/You typed something that is not checked yet/)).toBeTruthy();
});

it("goes on with what was typed after the check began", async () => {
  const user = open("/posts/7/draft");
  const editor = await field();
  type(editor, " More.");
  const saved = `${TEXT} More.`;
  app.answer = (path) => {
    if (!path.endsWith("/reply")) return undefined;
    app.now = post({ doing: "running", wants: "", post: draft({ text: saved, claims: [], open: [] }) });
    return [200, app.now];
  };
  const checking = user.click(button("Check the changes"));
  type(editor, " And more.");
  await checking;
  await waitFor(() => expect(screen.queryByText(/changed in another window/)).toBeNull());
  expect(text(editor)).toBe(`${saved} And more.`);
  expect(JSON.parse(localStorage.getItem("typing-7")!)).toEqual({ text: `${saved} And more.`, shown: saved });
});

it("shows the new text after a decision, and leaves typed text alone when another window changed it", async () => {
  const user = open("/posts/7/draft");
  const editor = await field();
  app.answer = (path) => (path.endsWith("/reply") ? [200, (app.now = post({ post: draft({ claims: [claim("I saw it.")], open: [] }) }))] : undefined);
  await user.click(button("Remove it"));
  await waitFor(() => expect(text(editor)).toBe("I saw it."));

  type(editor, " Mine.");
  app.answer = (path) => {
    if (!path.endsWith("/reply")) return undefined;
    app.now = post({ post: draft({ claims: [claim("Another text.")], open: [] }) });
    return [422, { problem: "The text has changed" }];
  };
  await user.click(button("Check the changes"));
  expect(await screen.findByText(/changed in another window/)).toBeTruthy();
  expect(text(editor)).toBe("I saw it. Mine.");
  expect(button("Check the changes").disabled).toBe(true);
  await user.click(button("Keep my text"));
  expect(button("Check the changes").disabled).toBe(false);
  app.answer = () => undefined;
  await user.click(button("Check the changes"));
  expect(last().body).toMatchObject({ text: "I saw it. Mine.", shown: "Another text." });
});

it("undoes typing first, then the versions", async () => {
  app.now = post({ post: draft({ can_undo: true, can_redo: true }) });
  const user = open("/posts/7/draft");
  const editor = await field();
  type(editor, " More.");
  await user.click(button("Undo"));
  expect(text(editor)).toBe(TEXT);
  expect(app.sent).toEqual([]);
  await user.click(button("Undo"));
  expect(last().body).toMatchObject({ do: "undo" });
  press(editor, "z", { shiftKey: true });
  expect(text(editor)).toBe(`${TEXT} More.`);
});

it("goes back one version, not one keystroke, once typed text is saved", async () => {
  const user = open("/posts/7/draft");
  const editor = await field();
  const saved = `${TEXT} More.`;
  type(editor, " More.");
  app.answer = (path) => {
    if (!path.endsWith("/reply")) return undefined;
    app.now = post({ post: draft({ text: saved, can_undo: true }) });
    return [200, app.now];
  };
  await user.click(button("Check the changes"));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Check the changes" })).toBeNull());
  await user.click(button("Undo"));
  expect(last().body).toMatchObject({ do: "undo" });
  expect(text(editor)).toBe(saved);
});

it("lets the person type while the agent checks, but decides nothing", async () => {
  app.now = post({ doing: "running", wants: "" });
  open("/posts/7/draft");
  const editor = await field();
  expect(editor.isEditable).toBe(true);
  type(editor, " More.");
  expect(button("Check the changes").disabled).toBe(true);
  expect(text(editor)).toBe(`${TEXT} More.`);
});

it("does not carry a reason over to the next claim", async () => {
  const both = [claim("One failed.", { result: "Not found", quotes: [] }), claim("Two failed.", { result: "Not found", quotes: [] })];
  app.now = post({ post: draft({ claims: both, open: [1, 2] }) });
  const user = open("/posts/7/draft");
  await user.click(await screen.findByRole("button", { name: "I checked this myself" }));
  await user.type(screen.getByLabelText("How do you know it is true?"), "I counted");
  cursor(await field(), 14);
  await user.click(button("I checked this myself"));
  expect((screen.getByLabelText("How do you know it is true?") as HTMLInputElement).value).toBe("");
  await user.type(screen.getByLabelText("How do you know it is true?"), "I saw");
  await user.click(button("Save"));
  expect(last().body).toMatchObject({ do: "settle", claim: 2, how: "checked", note: "I saw" });
});

it("lists all versions, shows one, and goes back to it", async () => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  const versions = [{ number: 1, parent: 0, what: "First draft", created: 1 }, { number: 2, parent: 1, what: "You changed the text", created: 2 }];
  app.now = post({ post: draft({ versions, version: 2 }) });
  app.answer = (path) => (path.endsWith("/versions/1") ? [200, { number: 1, text: "The first text." }] : undefined);
  const user = open("/posts/7/draft");
  await user.click(await screen.findByRole("button", { name: "2 versions" }));
  await user.click(screen.getByRole("button", { name: /First draft/ }));
  expect(await screen.findByText("The first text.")).toBeTruthy();
  await user.click(button("Go back to this one"));
  expect(last().body).toMatchObject({ do: "restore", version: 1 });
});

it("still warns about another window after something was saved", async () => {
  const user = open("/posts/7/draft");
  const editor = await field();
  const saved = `${TEXT} More.`;
  const other = { shown: draft({ text: saved }) };
  app.answer = (path) => (path.endsWith("/reply") ? [200, (app.now = post({ post: other.shown }))] : undefined);
  type(editor, " More.");
  await user.click(button("Check the changes"));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Check the changes" })).toBeNull());

  type(editor, " Mine.");
  app.answer = (path) => (path.endsWith("/suggest") ? [200, (app.now = post({ post: draft({ claims: [claim("Another text.")], open: [] }) }))] : undefined);
  await user.click(button("Shorter"));
  expect(await screen.findByText(/changed in another window/)).toBeTruthy();
  expect(button("Check the changes").disabled).toBe(true);
  expect(text(editor)).toBe(`${saved} Mine.`);
});

it("keeps working when the browser cannot store what is typed", async () => {
  const full = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("full", "QuotaExceededError"); });
  open("/posts/7/draft");
  const editor = await field();
  type(editor, " More.");
  expect(text(editor)).toBe(`${TEXT} More.`);
  expect(screen.getByText(/cannot keep what you type/)).toBeTruthy();
  full.mockRestore();
});

it("opens the draft when what was stored is damaged", async () => {
  localStorage.setItem("typing-7", "{not json");
  open("/posts/7/draft");
  expect(text(await field())).toBe(TEXT);
});

it("offers no versions on a published post", async () => {
  app.now = post({ run: { ...post().run, state: "published" }, suggestion: two() });
  open("/posts/7/draft");
  await field();
  expect(screen.queryByRole("button", { name: "Use this" })).toBeNull();
});

it("takes the focus to a new card only once", async () => {
  const user = open("/posts/7/draft");
  const editor = await field();
  cursor(editor, 14);
  press(editor, "k");
  app.answer = (path) => (path.endsWith("/suggest") ? [200, (app.now = post({ suggestion: two() }))] : undefined);
  await user.click(await screen.findByRole("button", { name: "Match the source" }));
  const card = () => document.querySelector<HTMLElement>("[data-card]");
  await waitFor(() => expect(document.activeElement).toBe(card()));
  act(() => editor.view.focus());
  type(editor, "x", 14);
  expect(card()).toBeNull();
  act(() => editor.view.dispatch(editor.state.tr.delete(14, 15)));
  await waitFor(() => expect(card()).toBeTruthy());
  expect(document.activeElement).not.toBe(card());
});

it("offers a new check when the sentences of an old post are cut another way now", async () => {
  const halves = [claim("It came on Dec.", { result: "Not found" }), claim("10, 2025 with a list.", { result: "Not found" })];
  app.now = post({ post: draft({ text: "It came on Dec. 10, 2025 with a list.", claims: halves, open: [1, 2] }) });
  const user = open("/posts/7/draft");
  await user.click(await screen.findByRole("button", { name: "Check the claims again" }));
  expect(last().body).toMatchObject({ do: "check_again" });
});
