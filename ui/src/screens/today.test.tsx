import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { app, open, profile, today, topic } from "../testing";

const answers = (map: Record<string, unknown>) => {
  app.answer = (path) => (path in map ? [200, map[path]] : undefined);
};

it("shows the topics, and makes a post of one", async () => {
  const user = open("/");
  const card = (await screen.findByText("Agents repeat fixes again")).closest("article")!;
  expect(within(card).getByText("Where did you see this?")).toBeTruthy();
  expect(within(card).getByText(/You wrote about something close/)).toBeTruthy();
  await user.click(within(card).getByRole("button", { name: /Write this/ }));
  expect(app.sent).toEqual([{ method: "POST", path: "/topics/1/start", body: {} }]);
});

it("looks for topics by itself once a day", async () => {
  answers({ "/today": today({ stale: true, search: null, topics: [] }) });
  open("/");
  await waitFor(() => expect(app.sent).toEqual([{ method: "POST", path: "/today", body: { again: false } }]));
});

it("does not look again when it already did today", async () => {
  const user = open("/");
  await user.click(await screen.findByRole("button", { name: "Look again" }));
  expect(app.sent).toEqual([{ method: "POST", path: "/today", body: { again: true } }]);
});

it("turning a topic down can be taken back", async () => {
  const user = open("/");
  const no = (await screen.findAllByRole("button", { name: /Not for me/ }))[0]!;
  answers({ "/topics/1": today({ topics: [topic({ state: "turned down" })] }) });
  await user.click(no);
  expect(app.sent.at(-1)).toEqual({ method: "PUT", path: "/topics/1", body: { turned_down: true } });
  await user.click(await screen.findByRole("button", { name: /Bring back/ }));
  expect(app.sent.at(-1)).toEqual({ method: "PUT", path: "/topics/1", body: { turned_down: false } });
});

it("says what to do first", async () => {
  answers({ "/today": today({ needs: "topics", search: null, topics: [] }) });
  open("/");
  const link = await screen.findByRole("link", { name: "Say what you write about" });
  expect(link.getAttribute("href")).toBe("/voice");
});

it("names the places that could not be read", async () => {
  open("/");
  expect(await screen.findByText(/gone.example.com/)).toBeTruthy();
  expect(screen.getByText(/The site was too slow/)).toBeTruthy();
});

it("starts from words, from a link, or from an own repo", async () => {
  const user = open("/");
  const box = await screen.findByLabelText("Start from your own idea, a link, or a GitHub repo");
  await user.type(box, "Agents forget https://example.com/a");
  await user.click(screen.getByRole("button", { name: "Start a post" }));
  expect(app.sent.at(-1)).toEqual({ method: "POST", path: "/posts", body: { idea: "Agents forget", links: ["https://example.com/a"], own_links: [] } });
});

it("an own repo is only an own one when the person says so", async () => {
  const user = open("/");
  const box = await screen.findByLabelText("Start from your own idea, a link, or a GitHub repo");
  await user.type(box, "github.com/me/judge");
  await user.click(screen.getByRole("checkbox", { name: /my own/ }));
  await user.click(screen.getByRole("button", { name: "Start a post" }));
  expect(app.sent.at(-1)).toEqual({ method: "POST", path: "/posts", body: { idea: "", links: [], own_links: ["https://github.com/me/judge"] } });
});

it("warns about an old post while typing", async () => {
  answers({ "/repeats": [{ text: "Agents repeat the same fixes.\n\nI saw it twice.", day: "2026-03-04", post: null }] });
  const user = open("/new");
  await user.type(await screen.findByLabelText("Your idea"), "Agents repeat fixes");
  expect(await screen.findByText(/4 March 2026/, {}, { timeout: 2000 })).toBeTruthy();
  expect(screen.getByText(/I saw it twice/)).toBeTruthy();
  expect(app.sent.filter((s) => s.path === "/repeats").length).toBeLessThan(4);
});

it("a note is never used as it is", async () => {
  answers({ "/today": today({ topics: [topic({ id: 5, kind: "folder", title: "Monday", text: "I saw it.", url: "file:///n.md" })] }) });
  const user = open("/");
  await user.click(await screen.findByRole("button", { name: /Write this/ }));
  const idea = (await screen.findByLabelText("Your idea")) as HTMLTextAreaElement;
  await waitFor(() => expect(idea.value).toBe("Monday\n\nI saw it."));
  await user.clear(idea);
  await user.type(idea, "My words");
  await user.click(screen.getByRole("button", { name: "Start" }));
  expect(app.sent.at(-1)).toEqual({ method: "POST", path: "/topics/5/start", body: { idea: "My words" } });
});

it("never links to a script, and never shows a title as page code", async () => {
  answers({ "/today": today({ topics: [topic({ title: "<img src=x>", url: "javascript:alert(1)" })] }) });
  open("/");
  const title = await screen.findByText("<img src=x>");
  expect(title.closest("a")).toBeNull();
});

it("saves the voice one change at a time", async () => {
  const user = open("/voice");
  const add = await screen.findByLabelText("Add a topic");
  await user.type(add, "Small models{Enter}");
  expect(app.sent.at(-1)).toEqual({ method: "PUT", path: "/profile", body: { topics: ["AI agents", "Small models"], was: { topics: ["AI agents"] } } });
  await user.click(screen.getByRole("button", { name: "Remove Acme" }));
  expect(app.sent.at(-1)).toEqual({ method: "PUT", path: "/profile", body: { never_mention: [], was: { never_mention: ["Acme"] } } });
});

it("lets three old posts set the voice", async () => {
  const posts = ["One", "Two", "Three", "Four"].map((text, i) => ({ text, day: "", voice: i < 3 }));
  answers({ "/profile": profile({ posts }) });
  const user = open("/voice");
  const boxes = (await screen.findAllByRole("checkbox")) as HTMLInputElement[];
  expect(boxes.map((b) => [b.checked, b.disabled])).toEqual([[true, false], [true, false], [true, false], [false, true]]);
  await user.click(boxes[0]!);
  const sent = app.sent.at(-1)!.body as { posts: { voice: boolean }[] };
  expect(sent.posts.map((p) => p.voice)).toEqual([false, true, true, false]);
});

it("adds and removes places", async () => {
  const user = open("/settings");
  await user.click(await screen.findByRole("button", { name: "Add arXiv: language (cs.CL)" }));
  expect(app.sent.at(-1)).toEqual({ method: "PUT", path: "/profile", body: { places: [...profile().places, { kind: "papers", where: "cs.CL" }], was: { places: profile().places } } });
  await user.selectOptions(screen.getByLabelText("Kind of place"), "repo");
  await user.type(screen.getByLabelText("Where it is"), "me/judge{Enter}");
  expect((app.sent.at(-1)!.body as { places: unknown[] }).places.at(-1)).toEqual({ kind: "repo", where: "me/judge" });
});

it("a search for topics has its own page of steps", async () => {
  app.now = { ...app.now, run: { ...app.now.run, id: "9", kind: "topics", state: "done", idea: "Topics for today" }, doing: "done", post: null };
  open("/activity/9");
  expect(await screen.findByText("The search is done")).toBeTruthy();
  expect(screen.queryByText("This post could not be written")).toBeNull();
});

it("puts a topic with a question first", async () => {
  answers({ "/today": today({ topics: [topic({ question: "" }), topic({ id: 2, title: "Asked about" })] }) });
  open("/");
  await screen.findByText("Asked about");
  expect(screen.getAllByRole("heading", { level: 3 }).slice(0, 2).map((h) => h.textContent)).toEqual(["Asked about", "Agents repeat fixes again"]);
});

it("says why topics have no question", async () => {
  answers({ "/today": today({ search: { ...today().search!, note: "The model gave no answer" } }) });
  open("/");
  expect(await screen.findByText("The model gave no answer")).toBeTruthy();
});

it("offers to look again when the first search could not start", async () => {
  app.answer = (path, body) => path === "/today" ? (body === undefined ? [200, today({ search: null, topics: [], stale: true })] : [503, { problem: "No model" }]) : undefined;
  open("/");
  expect(await screen.findByText("No model")).toBeTruthy();
  expect(screen.queryByText("Looking for topics")).toBeNull();
  expect(screen.getByRole("button", { name: "Look again" })).toBeTruthy();
});

it("names a post by its link when there is no idea", async () => {
  answers({ "/posts": [{ ...app.now.run, idea: "", links: ["https://gone.example.com/x"], doing: "failed" }] });
  open("/posts");
  expect(await screen.findByRole("button", { name: 'Delete "https://gone.example.com/x"' })).toBeTruthy();
});
