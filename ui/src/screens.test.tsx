import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Claim, Draft, Post } from "./api";
import { App } from "./app";

const claim = (text: string, more: Partial<Claim> = {}): Claim => ({
  text, before: "", kind: "fact", result: "Supported", reason: "", settled: "", note: "",
  quotes: [{ text: `Quote for ${text}`, source_id: "s1", page: null }], ...more,
});

const draft = (more: Partial<Draft> = {}): Draft => {
  const claims = more.claims ?? [
    claim("I saw it.", { result: "Your words", kind: "own", quotes: [{ text: "I saw it", source_id: "you", page: null }] }),
    claim("It failed in 41% of tests.", { result: "Doesn't match", reason: "The source says 14%" }),
  ];
  const text = claims.map((c) => c.text).join(" ");
  return {
    text, final: `${text}\n\nSources:\nA study`, comment: "", openings: ["I saw it."], opening: "I saw it.", claims,
    open: [2], names: [], why_not: ["One claim is open"], problems: [], sources: [{ title: "A study", url: "https://example.com" }],
    titles: { s1: "A study" }, cite: "end", approved: false, can_undo: false, ...more,
  };
};

const post = (more: Partial<Post> = {}): Post => ({
  run: { id: "7", created: 1, idea: "Agents repeat fixes", state: "in review", note: "" },
  doing: "waiting", wants: "review", questions: ["Did you see it?", "And then?"], answers: ["I saw it"], kept_answers: [],
  sources: [{ id: "s1", title: "A study", url: "https://example.com", own: false }], blocked: [], post: draft(), ...more,
});

let now: Post;
let sent: { method: string; path: string; body: unknown }[];
let answer: (path: string, body: unknown) => [number, unknown] | undefined;

beforeEach(() => {
  now = post();
  sent = [];
  answer = () => undefined;
  vi.stubGlobal("EventSource", class { close() {} });
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  window.scrollTo = (() => Promise.resolve()) as unknown as typeof window.scrollTo; // as in new browsers
  Element.prototype.scrollIntoView = () => {};
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const path = url.replace("/api", "");
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    if (init.method !== "GET") sent.push({ method: init.method!, path, body });
    const [status, data] = answer(path, body) ?? [200,
      path === "/status" ? { model: { name: "m", problem: "", tested: true }, search: { on: true, busy: false, problem: "" }, memory_gb: 48, max_chars: 1300, folder: "/x" }
        : path === "/posts" ? [{ ...now.run, doing: now.doing }]
        : path === "/names" ? { names: ["Acme"] }
        : path.endsWith("/steps") ? []
        : now];
    return { ok: status === 200, status, json: async () => data };
  });
});
afterEach(cleanup);

function open(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

it("shows every claim with its result in words, and the open one with what can be done", async () => {
  const user = open("/posts/7/draft");
  const notes = await screen.findByRole("group", { name: "What was found for each sentence" });
  expect(within(notes).getByText("Your words")).toBeTruthy();
  expect(within(notes).getByText("Doesn't match")).toBeTruthy();
  expect(within(notes).getByText("Quote for It failed in 41% of tests.")).toBeTruthy();
  await user.click(within(notes).getByRole("button", { name: "Use the source's words" }));
  expect(sent).toEqual([{ method: "POST", path: "/posts/7/reply", body: { do: "settle", claim: 2, how: "source", shown: now.post!.text } }]);
});

it("does not call a claim supported when the model was never tested", async () => {
  now = post({ post: draft({ claims: [claim("It works.")], open: [], why_not: [] }) });
  answer = (path) => path === "/status"
    ? [200, { model: { name: "m", problem: "", tested: false }, search: { on: true, busy: false, problem: "" }, memory_gb: 48, max_chars: 1300, folder: "/x" }]
    : undefined;
  open("/posts/7/draft");
  expect(await screen.findByText("Looks supported, read the quote")).toBeTruthy();
});

it("asks for a change of the picked sentence only, and keeps the words if it fails", async () => {
  const user = open("/posts/7/draft");
  const field = await screen.findByLabelText("Ask for a change");
  await user.type(field, "Shorter");
  answer = (path) => (path.endsWith("/reply") ? [422, { problem: "The text has changed" }] : undefined);
  await user.click(screen.getByRole("button", { name: "Change it" }));
  expect(sent[0]!.body).toMatchObject({ do: "change", ask: "Shorter", claim: 2 });
  expect((await screen.findByRole("alert")).textContent).toBe("The text has changed");
  expect((field as HTMLInputElement).value).toBe("Shorter");
});

it("keeps an edited text on the screen when it could not be saved", async () => {
  const user = open("/posts/7/draft");
  await user.click(await screen.findByRole("button", { name: "Edit the text" }));
  const field = screen.getByLabelText("The text of the post") as HTMLTextAreaElement;
  await user.type(field, " More.");
  answer = (path) => (path.endsWith("/reply") ? [409, { problem: "Busy" }] : undefined);
  await user.click(screen.getByRole("button", { name: "Save and check" }));
  await screen.findByRole("alert");
  expect((screen.getByLabelText("The text of the post") as HTMLTextAreaElement).value).toContain("More.");
});

it("copies only what was approved", async () => {
  const user = open("/posts/7/publish");
  const approve = (await screen.findByRole("button", { name: "Approve this text" })) as HTMLButtonElement;
  expect(approve.disabled).toBe(true);
  expect(screen.queryByRole("button", { name: "Copy the post" })).toBeNull();
  cleanup();

  const claims = [claim("It works.")];
  now = post({ post: draft({ claims, open: [], why_not: [], approved: true }), run: { ...now.run, state: "approved" } });
  open("/posts/7/publish");
  await user.click(await screen.findByRole("button", { name: "Copy the post" }));
  expect(await navigator.clipboard.readText()).toBe(now.post!.final);
  await user.click(screen.getByRole("button", { name: "I posted it" }));
  expect(sent.at(-1)!.path).toBe("/posts/7/published");
});

it("saves answers while typing and brings them back", async () => {
  now = post({ wants: "answers", answers: [], kept_answers: ["Half", ""], post: null });
  const user = open("/posts/7");
  const first = (await screen.findByLabelText("Did you see it?")) as HTMLTextAreaElement;
  expect(first.value).toBe("Half");
  await user.type(first, " done");
  await waitFor(() => expect(sent).toEqual([{ method: "PUT", path: "/posts/7/answers", body: { answers: ["Half done", ""] } }]));
});

it("never shows text from a source as page code, and never links to a script", async () => {
  now = post({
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
  const user = open("/");
  await user.click(await screen.findByRole("button", { name: 'Delete "Agents repeat fixes"' }));
  expect(sent).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Delete it" }));
  await waitFor(() => expect(sent).toEqual([{ method: "DELETE", path: "/posts/7", body: undefined }]));
});

it("goes from one screen to the next", async () => {
  const user = open("/");
  await user.click(await screen.findByRole("link", { name: "Settings" }));
  expect(await screen.findByRole("heading", { name: "Private names" })).toBeTruthy();
});

it("says what happened when a screen breaks, instead of showing nothing", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  now = post({ sources: null as never });
  open("/posts/7/research");
  expect(await screen.findByText(/This screen could not be shown/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Settings" })).toBeTruthy();
});

it("does not call a draft settled before it was checked", async () => {
  now = post({ doing: "running", wants: "", post: draft({ claims: [], text: "New text.", open: [], why_not: ["x"] }) });
  open("/posts/7/draft");
  expect(await screen.findByText("The claims are being checked")).toBeTruthy();
  expect(screen.queryByText("Every claim is settled")).toBeNull();
  expect(screen.queryByRole("link", { name: "Preview and publish" })).toBeNull();
});

it("copies in the older way when the browser refuses the new one", async () => {
  now = post({ post: draft({ claims: [claim("It works.")], open: [], why_not: [], approved: true }) });
  const user = open("/posts/7/publish");
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("not allowed"));
  let copied = "";
  document.execCommand = () => {
    copied = (document.activeElement as HTMLTextAreaElement).value;
    return true;
  };
  await user.click(await screen.findByRole("button", { name: "Copy the post" }));
  expect(await screen.findByText(/and paste it/)).toBeTruthy();
  expect(copied).toBe(now.post!.final);
  expect(document.querySelector("body > textarea")).toBeNull();
});
