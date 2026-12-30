/** Everything the screens ask the server for. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

export type Result = "Supported" | "Doesn't match" | "Not found" | "Couldn't check" | "Your words";
export type Doing = "running" | "waiting" | "stopped" | "done";

export interface Run {
  id: string;
  created: number;
  idea: string;
  state: string;
  note: string;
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
  not_changed: string;
  sources: { title: string; url: string }[];
  titles: Record<string, string>;
  cite: "end" | "comment" | "none";
  approved: boolean;
  can_undo: boolean;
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

/** Follows a run while the agent works. Gives the text the model is writing now. */
export function useLive(id: string, running: boolean): string {
  const [text, setText] = useState("");
  const client = useQueryClient();
  useEffect(() => {
    if (!running) return;
    const events = new EventSource(`/api/posts/${id}/live`);
    const refresh = () => {
      for (const key of ["post", "steps"]) void client.invalidateQueries({ queryKey: [key, id] });
      void client.invalidateQueries({ queryKey: ["posts"] });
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
  }, [id, running, client]);
  return text;
}

/** Send something about a post, and show at once what came of it. */
export function useAct(id: string) {
  const client = useQueryClient();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  async function act(path: string, body?: unknown): Promise<Post | null> {
    setBusy(true);
    setProblem("");
    try {
      const post = await call<Post>("POST", `/posts/${id}/${path}`, body);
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
