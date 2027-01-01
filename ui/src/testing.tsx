/** What the tests of the screens share: a post, and an app that answers. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, vi } from "vitest";
import type { Claim, Draft, Post, Profile, Today, Topic } from "./api";
import { App } from "./app";
import { keepTyping } from "./editor/typing";

export const claim = (text: string, more: Partial<Claim> = {}): Claim => ({
  text, before: "", kind: "fact", result: "Supported", reason: "", settled: "", note: "",
  quotes: [{ text: `Quote for ${text}`, source_id: "s1", page: null }], ...more,
});

export const draft = (more: Partial<Draft> = {}): Draft => {
  const claims = more.claims ?? [
    claim("I saw it.", { result: "Your words", kind: "own", quotes: [{ text: "I saw it", source_id: "you", page: null }] }),
    claim("It failed in 41% of tests.", { before: "I saw it.", result: "Doesn't match", reason: "The source says 14%" }),
  ];
  const text = claims.map((c) => c.text).join(" ");
  return {
    text, final: `${text}\n\nSources:\nA study`, comment: "", openings: ["I saw it."], opening: "I saw it.", claims,
    open: [2], names: [], why_not: ["One claim is open"], problems: [], ways: claims.map((c) => (c.result === "Supported" || c.result === "Your words" ? ["shorter", "plainer", "ask"] : ["source", "view", "shorter", "plainer", "ask"])), versions: [{ number: 1, parent: 0, what: "First draft", created: 1 }], version: 1, can_redo: false, sources: [{ title: "A study", url: "https://example.com" }],
    titles: { s1: "A study" }, cite: "end", approved: false, can_undo: false, ...more,
  };
};

export const post = (more: Partial<Post> = {}): Post => ({
  run: { id: "7", created: 1, idea: "Agents repeat fixes", state: "in review", note: "" },
  doing: "waiting", wants: "review", questions: ["Did you see it?", "And then?"], answers: ["I saw it"], kept_answers: [],
  sources: [{ id: "s1", title: "A study", url: "https://example.com", own: false }], blocked: [], post: draft(), suggestion: null, ...more,
});

export const profile = (more: Partial<Profile> = {}): Profile => ({
  topics: ["AI agents"], rules: ["No hashtags"], never_mention: ["Acme"],
  posts: [{ text: "Tests are not enough.\n\nI learned it twice.", day: "2026-03-04", voice: true }],
  places: [{ kind: "news", where: "https://news.example.com/feed" }], ...more,
});

export const topic = (more: Partial<Topic> = {}): Topic => ({
  id: 1, kind: "papers", title: "Agents repeat fixes again", url: "https://example.com/paper", text: "A study.", at: null,
  place: "arXiv cs.AI", fits: "AI agents", question: "Where did you see this?", close_to: "Agents forget what failed.",
  state: "new", shown: 1, post: null, ...more,
});

export const today = (more: Partial<Today> = {}): Today => ({
  needs: "", stale: false, earlier: [], counts: { shown: 2, written: 0, turned_down: 0 },
  search: { id: "9", created: 1, doing: "done", note: "", places: [
    { kind: "papers", where: "cs.AI", found: 30, problem: "" },
    { kind: "news", where: "https://gone.example.com/feed", found: null, problem: "The site was too slow" },
  ] },
  topics: [topic(), topic({ id: 2, kind: "news", title: "A benchmark leaked", close_to: "" })], ...more,
});

/** What the app answers, and what it was sent. */
export const app = {
  now: post(),
  sent: [] as { method: string; path: string; body: unknown }[],
  answer: (() => undefined) as (path: string, body: unknown) => [number, unknown] | undefined,
};

beforeEach(() => {
  app.now = post();
  app.sent = [];
  app.answer = () => undefined;
  vi.stubGlobal("EventSource", class { close() {} });
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  window.scrollTo = (() => Promise.resolve()) as unknown as typeof window.scrollTo; // as in new browsers
  Element.prototype.scrollIntoView = () => {};
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const path = url.replace("/api", "");
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    if (init.method !== "GET") app.sent.push({ method: init.method!, path, body });
    const [status, data] = app.answer(path, body) ?? [200,
      path === "/status" ? { model: { name: "m", problem: "", tested: true }, search: { on: true, busy: false, problem: "", engines: ["Google", "Yahoo"] }, memory_gb: 48, max_chars: 1300, folder: "/x" }
        : path === "/posts" ? [{ ...app.now.run, doing: app.now.doing }]
        : path === "/profile" ? profile()
        : path === "/today" || (init.method === "PUT" && path.startsWith("/topics")) ? today()
        : path === "/repeats" ? []
        : path.endsWith("/steps") ? []
        : app.now];
    return { ok: status === 200, status, json: async () => data };
  });
});
afterEach(() => { cleanup(); keepTyping("7", null); localStorage.clear(); });

export function open(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
