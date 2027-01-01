import { cleanup, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { app, claim, draft, open, post } from "./testing";

it("does not call a claim supported when the model was never tested", async () => {
  app.now = post({ post: draft({ claims: [claim("It works.")], open: [], why_not: [] }) });
  app.answer = (path) => path === "/status"
    ? [200, { model: { name: "m", problem: "", tested: false }, search: { on: true, busy: false, problem: "", engines: ["Google", "Yahoo"] }, memory_gb: 48, max_chars: 1300, folder: "/x" }]
    : undefined;
  open("/posts/7/draft");
  expect(await screen.findByText("Looks supported, read the quote")).toBeTruthy();
});

it("copies only what was approved", async () => {
  const user = open("/posts/7/publish");
  const approve = (await screen.findByRole("button", { name: "Approve this text" })) as HTMLButtonElement;
  expect(approve.disabled).toBe(true);
  expect(screen.queryByRole("button", { name: "Copy the post" })).toBeNull();
  cleanup();

  const claims = [claim("It works.")];
  app.now = post({ post: draft({ claims, open: [], why_not: [], approved: true }), run: { ...app.now.run, state: "approved" } });
  open("/posts/7/publish");
  await user.click(await screen.findByRole("button", { name: "Copy the post" }));
  expect(await navigator.clipboard.readText()).toBe(app.now.post!.final);
  await user.click(screen.getByRole("button", { name: "I posted it" }));
  expect(app.sent.at(-1)!.path).toBe("/posts/7/published");
});

it("saves answers while typing and brings them back", async () => {
  app.now = post({ wants: "answers", answers: [], kept_answers: ["Half", ""], post: null });
  const user = open("/posts/7");
  const first = (await screen.findByLabelText("Did you see it?")) as HTMLTextAreaElement;
  expect(first.value).toBe("Half");
  await user.type(first, " done");
  await waitFor(() => expect(app.sent).toEqual([{ method: "PUT", path: "/posts/7/answers", body: { answers: ["Half done", ""] } }]));
});

it("never shows text from a source as page code, and never links to a script", async () => {
  app.now = post({
    wants: "answers", answers: [], post: null,
    sources: [{ id: "s1", title: "<img src=x onerror=alert(1)>", url: "javascript:alert(1)", own: false }],
  });
  open("/posts/7/research");
  const title = await screen.findByText("<img src=x onerror=alert(1)>");
  expect(title.closest("a")?.getAttribute("href") ?? "").not.toContain("alert");
  expect(document.querySelector("img")).toBeNull();
});

it("asks before it deletes a post", async () => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  const user = open("/posts");
  await user.click(await screen.findByRole("button", { name: 'Delete "Agents repeat fixes"' }));
  expect(app.sent).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Delete it" }));
  await waitFor(() => expect(app.sent).toEqual([{ method: "DELETE", path: "/posts/7", body: undefined }]));
});

it("goes from one screen to the next", async () => {
  const user = open("/");
  await user.click(await screen.findByRole("link", { name: "Settings" }));
  expect(await screen.findByRole("heading", { name: "Web search" })).toBeTruthy();
});

it("says what happened when a screen breaks, instead of showing nothing", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  app.now = post({ sources: null as never });
  open("/posts/7/research");
  expect(await screen.findByText(/This screen could not be shown/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Settings" })).toBeTruthy();
});

it("does not call a draft settled before it was checked", async () => {
  app.now = post({ doing: "running", wants: "", post: draft({ claims: [], text: "New text.", open: [], why_not: ["x"] }) });
  open("/posts/7/draft");
  expect(await screen.findByText("The claims are being checked")).toBeTruthy();
  expect(screen.queryByText("Every claim is settled")).toBeNull();
  expect(screen.queryByRole("link", { name: "Preview and publish" })).toBeNull();
});

it("copies in the older way when the browser refuses the new one", async () => {
  app.now = post({ post: draft({ claims: [claim("It works.")], open: [], why_not: [], approved: true }) });
  const user = open("/posts/7/publish");
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("not allowed"));
  let copied = "";
  document.execCommand = () => {
    copied = (document.activeElement as HTMLTextAreaElement).value;
    return true;
  };
  await user.click(await screen.findByRole("button", { name: "Copy the post" }));
  expect(await screen.findByText(/and paste it/)).toBeTruthy();
  expect(copied).toBe(app.now.post!.final);
  expect(document.querySelector("body > textarea")).toBeNull();
});

const asking = () => post({ wants: "answers", answers: [], kept_answers: [], post: null });
const answerField = async () => (await screen.findByLabelText("Did you see it?")) as HTMLTextAreaElement;

it("keeps typed answers when another screen is opened at once", async () => {
  app.now = asking();
  const user = open("/posts/7/questions");
  await user.type(await answerField(), "My story");
  await user.click(screen.getByRole("link", { name: "Settings" }));
  expect(app.sent.at(-1)).toEqual({ method: "PUT", path: "/posts/7/answers", body: { answers: ["My story", ""] } });
  await user.click(screen.getByRole("link", { name: /^Posts/ }));
  await user.click(await screen.findByRole("link", { name: /Agents repeat fixes/ }));
  expect((await answerField()).value).toBe("My story");
  await user.click(screen.getAllByRole("button", { name: "Write the draft" })[0]!);
  expect(app.sent.at(-1)!.body).toEqual({ answers: ["My story", ""] });
});

it("says when typed answers could not be saved", async () => {
  app.now = asking();
  const user = open("/posts/7/questions");
  app.answer = (path) => (path.endsWith("/answers") ? [500, { problem: "The disk is full" }] : undefined);
  await user.type(await answerField(), "My story");
  expect((await screen.findByRole("alert")).textContent).toContain("The disk is full");
});

it("does not start the post when web search is turned on", async () => {
  app.answer = (path) => path === "/status"
    ? [200, { model: { name: "m", problem: "", tested: true }, search: { on: false, busy: false, problem: "", engines: [] }, memory_gb: 48, max_chars: 1300, folder: "/x" }]
    : undefined;
  const user = open("/new");
  await user.type(await screen.findByLabelText("Your idea"), "An idea");
  await user.click(await screen.findByRole("button", { name: "Turn on web search" }));
  expect(app.sent.map((s) => s.path)).toEqual(["/search"]);
});

it("does not say that the agent works when the app is gone", async () => {
  app.now = post({ doing: "running", wants: "", post: null });
  let events!: { onerror: () => void };
  vi.stubGlobal("EventSource", class { constructor() { events = this as never; } close() {} });
  open("/posts/7/research");
  expect(await screen.findByRole("button", { name: "Pause" })).toBeTruthy();
  app.answer = () => [500, { problem: "The app is not running any more" }];
  events.onerror();
  expect((await screen.findByRole("alert")).textContent).toContain("not running any more");
  expect(screen.queryByRole("button", { name: "Pause" })).toBeNull();
});

it("copies no source with a private name either", async () => {
  app.now = post({ post: draft({ claims: [claim("It works.")], open: [], names: ["Acme"], approved: true, cite: "comment", comment: "Sources: Acme" }) });
  open("/posts/7/publish");
  expect(((await screen.findByRole("button", { name: "Copy the sources for the comment" })) as HTMLButtonElement).disabled).toBe(true);
});

it("names every search engine that is used", async () => {
  app.answer = (path) => path === "/status"
    ? [200, { model: { name: "m", problem: "", tested: true }, search: { on: false, busy: false, problem: "", engines: ["Google", "Yahoo", "Tavily"] }, memory_gb: 48, max_chars: 1300, folder: "/x" }]
    : undefined;
  open("/settings");
  expect(await screen.findByText(/Tavily is used with your own key, also when this is off/)).toBeTruthy();
});

it("shows a long idea as a short title, with all of it below", async () => {
  const idea = `${"many words ".repeat(40)}\nand the end`;
  app.now = post({ run: { ...app.now.run, idea } });
  open("/posts/7/research");
  expect(await screen.findByText(/and the end/)).toBeTruthy();
  const title = screen.getByRole("heading", { level: 1 }).textContent!;
  expect(title).toMatch(/^many words .* \.\.\.$/);
  expect(title.length).toBeLessThan(150);
});
