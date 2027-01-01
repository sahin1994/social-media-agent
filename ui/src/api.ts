/** Everything the screens ask the server for. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

export type Result = "Supported" | "Doesn't match" | "Not found" | "Couldn't check" | "Your words";
export type Doing = "running" | "waiting" | "stopped" | "done";

export interface Run {
  id: string;
  created: number;
  idea: string;
  links?: string[];
  own_links?: string[];
  state: string;
  note: string;
  kind?: "post" | "topics"; // a search for topics is a run too, with steps to look at
}

export type Kind = "news" | "papers" | "repo" | "folder";

export interface Place {
  kind: Kind;
  where: string;
}

export interface OldPost {
  text: string;
  day: string; // as 2026-05-31, or empty
  voice: boolean;
}

/** What the person told the agent about themselves. */
export interface Profile {
  topics: string[];
  rules: string[];
  posts: OldPost[];
  places: Place[];
  never_mention: string[];
}

export interface Topic {
  id: number;
  kind: Kind;
  title: string;
  url: string;
  text: string;
  at: number | null;
  place: string;
  fits: string;
  question: string;
  close_to: string;
  state: "new" | "written" | "turned down";
  shown: number;
  post: string | null;
}

export interface Today {
  needs: "" | "topics" | "places";
  stale: boolean; // no search was made today
  search: {
    id: string;
    created: number;
    doing: Doing;
    note: string;
    places: (Place & { found: number | null; problem: string })[];
  } | null;
  topics: Topic[];
  earlier: Topic[];
  counts: { shown: number; written: number; turned_down: number };
}

export interface Repeat {
  text: string;
  day: string;
  post: string | null;
}

export interface Quote {
  text: string;
  source_id: string;
  page: number | null;
}

export interface Claim {
  text: string;
  before: string;
  kind: "fact" | "own" | "other";
  result: Result | null;
  reason: string;
  quotes: Quote[];
  settled: "" | "source" | "guess" | "checked";
  note: string;
}

export interface Draft {
  text: string;
  final: string;
  comment: string;
  openings: string[];
  opening: string;
  claims: Claim[];
  open: number[];
  names: string[];
  why_not: string[];
  problems: string[];
  ways: How[][]; // for each claim, what fits first
  version: number;
  versions: { number: number; parent: number; what: string; created: number }[];
  sources: { title: string; url: string }[];
  titles: Record<string, string>;
  cite: "end" | "comment" | "none";
  approved: boolean;
  can_undo: boolean;
  can_redo: boolean;
}

/** A decision of the person. */
export type Reply = { do: string; [more: string]: unknown };

export type How = "source" | "said" | "view" | "shorter" | "plainer" | "ask";

/** What was asked for. The numbers are the sentences of `text`, and none means all. */
export interface Asked {
  how: How;
  sentences: number[];
  text: string;
  shown: string;
  words: string;
  ask: string;
  why: string;
}

export interface Version {
  text: string; // empty to take the sentence out
  state: "checking" | "fits" | "look" | "unsure";
  reason: string;
  added: string;
}

export interface Change {
  number: number;
  old: string;
  nth: number;
  of: number;
  versions: Version[];
  done: boolean;
}

/** New versions that stand next to the text until the person takes one. */
export interface Suggestion {
  id: string;
  request: Asked;
  state: "writing" | "checking" | "ready" | "failed";
  problem: string;
  changes: Change[];
}

/** What the agent works on now, or nothing. Everything new has another name. */
export function workOf(post: Post | undefined): string {
  if (!post) return "";
  if (post.doing === "running") return "the post";
  const { suggestion } = post;
  return suggestion?.state === "writing" || suggestion?.state === "checking" ? suggestion.id : "";
}

export interface Post {
  run: Run;
  doing: Doing;
  wants: "" | "answers" | "review";
  questions: string[];
  answers: string[];
  kept_answers: string[];
  sources: { id: string; title: string; url: string; own: boolean; why?: string }[];
  blocked: string[];
  post: Draft | null;
  suggestion: Suggestion | null;
}

export interface Step {
  number: number;
  name: string;
  kind: "AI model" | "search and reading" | "plain code" | "waiting for you";
  why: string;
  about: string;
  error: string;
  started: number;
  ended: number | null;
  sent: { site: string; words: string }[];
  calls: number;
}

export interface FullStep extends Omit<Step, "calls" | "about"> {
  input: unknown;
  output: unknown;
  calls: {
    model: string;
    prompt: string;
    answer: string;
    tokens_in: number;
    tokens_out: number;
    seconds: number;
    error: string;
  }[];
}

export interface Status {
  model: { name: string; problem: string; tested: boolean };
  search: { on: boolean; busy: boolean; problem: string; engines: string[] };
  memory_gb: number;
  max_chars: number;
  folder: string;
}

export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? {} : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("The app is not running any more. Start it again with: social-agent app");
  }
  const data = await reply.json().catch(() => null);
  if (!reply.ok) throw new Error(data?.problem ?? "Something went wrong in the app");
  return data as T;
}

const get = <T>(path: string) => () => call<T>("GET", path);

export const usePosts = () =>
  useQuery({
    queryKey: ["posts"],
    queryFn: get<(Run & { doing: Doing })[]>("/posts"),
    refetchInterval: (q) => (q.state.data?.some((run) => run.doing === "running") ? 3000 : false),
  });

export const usePost = (id: string) =>
  useQuery({ queryKey: ["post", id], queryFn: get<Post>(`/posts/${id}`), enabled: id !== "" });

export const useSteps = (id: string) =>
  useQuery({ queryKey: ["steps", id], queryFn: get<Step[]>(`/posts/${id}/steps`), enabled: id !== "" });

export const useStep = (id: string, step: Step | undefined) =>
  useQuery({
    // A step that ended has more to show than while it ran
    queryKey: ["step", id, step?.number, step?.ended],
    queryFn: get<FullStep>(`/posts/${id}/steps/${step?.number}`),
    enabled: step !== undefined,
    placeholderData: (old) => (old?.number === step?.number ? old : undefined),
  });

export const useStatus = () =>
  useQuery({
    queryKey: ["status"],
    queryFn: get<Status>("/status"),
    refetchInterval: (q) => (q.state.data?.search.busy ? 1500 : false),
  });

export const useToday = () => useQuery({ queryKey: ["today"], queryFn: get<Today>("/today") });

/** The profile, and a way to change only a part of it. What this window showed before goes along,
 * so that a change of another window is not lost. */
export function useProfile() {
  const client = useQueryClient();
  const { data: profile, error } = useQuery({ queryKey: ["profile"], queryFn: get<Profile>("/profile") });
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(changes: Partial<Profile>): Promise<boolean> {
    setBusy(true);
    const was = profile && Object.fromEntries(Object.keys(changes).map((name) => [name, profile[name as keyof Profile]]));
    try {
      client.setQueryData(["profile"], await call<Profile>("PUT", "/profile", { ...changes, was }));
      for (const key of ["today", "post", "repeats"]) void client.invalidateQueries({ queryKey: [key] });
      setProblem("");
      return true;
    } catch (e) {
      setProblem((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { profile, save, problem: problem || (error?.message ?? ""), busy };
}

/** Follows a run while the agent works. Gives the text the model is writing now.
 * `work` names what it works on, so that something new is followed from its beginning. */
export function useLive(id: string, work: string): string {
  const [text, setText] = useState("");
  const client = useQueryClient();
  useEffect(() => {
    if (!work) return;
    const events = new EventSource(`/api/posts/${id}/live`);
    const refresh = () => {
      for (const key of ["post", "steps"]) void client.invalidateQueries({ queryKey: [key, id] });
      for (const key of ["posts", "today"]) void client.invalidateQueries({ queryKey: [key] });
    };
    let change = "";
    events.onmessage = (event) => {
      const seen = JSON.parse(event.data) as { running: boolean; change: string; text: string };
      setText(seen.text);
      if (!seen.running) events.close();
      if (!seen.running || seen.change !== change) refresh();
      change = seen.change;
    };
    events.onerror = refresh; // the browser connects again by itself
    return () => {
      events.close();
      setText("");
    };
  }, [id, work, client]);
  return text;
}

/** Send something about a post, and show at once what came of it. */
export function useAct(id: string) {
  const client = useQueryClient();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  async function act(path: string, body?: unknown, method = "POST"): Promise<Post | null> {
    setBusy(true);
    setProblem("");
    try {
      const post = await call<Post>(method, `/posts/${id}/${path}`, body);
      if (post.run) client.setQueryData(["post", id], post);
      void client.invalidateQueries({ queryKey: ["steps", id] });
      void client.invalidateQueries({ queryKey: ["posts"] });
      return post;
    } catch (e) {
      setProblem((e as Error).message);
      void client.invalidateQueries({ queryKey: ["post", id] }); // another window may have changed it
      return null;
    } finally {
      setBusy(false);
    }
  }
  return { act, problem, busy };
}
