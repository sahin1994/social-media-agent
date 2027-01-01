import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { call, type Post, type Topic, useStatus } from "../api";
import { Problem, Title } from "../parts";
import { Repeats } from "../repeats";
import { SearchSwitch } from "./settings";
import { open } from "./today";

const addresses = (text: string) => text.split(/\s+/).filter(Boolean);

export function NewPost() {
  const status = useStatus();
  const client = useQueryClient();
  const go = useNavigate();
  // A note of the person can be the beginning. They say which words of it stay
  const note = (useLocation().state as { topic?: Topic } | null)?.topic;
  const [idea, setIdea] = useState(note ? `${note.title}\n\n${note.text}`.trim().slice(0, 2000) : "");
  const [links, setLinks] = useState("");
  const [own, setOwn] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const noPages = status.data && !status.data.search.on && !links.trim() && !own.trim();

  const start = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      open(client, go, note
        ? await call<Post>("POST", `/topics/${note.id}/start`, { idea })
        : await call<Post>("POST", "/posts", { idea, links: addresses(links), own_links: addresses(own) }));
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="width narrow stack">
      <div>
        <Title>What is the post about?</Title>
        <p className="lead">{note ? "This is from your note. Take out what others wrote: what stays here counts as your own words." : "Rough words are fine. What you write here counts as your own words."}</p>
      </div>
      <Problem>{problem}</Problem>
      {status.data?.model.problem && (
        <p className="problem">{status.data.model.problem}. <Link to="/settings">See what to do</Link></p>
      )}
      <form className="card stack" onSubmit={start}>
        <label className="field">
          <span>Your idea</span>
          <textarea className="input" rows={3} maxLength={2000} required value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="AI agent benchmark scores can be misleading" />
        </label>
        <Repeats idea={idea} />
        {!note && <label className="field">
          <span>Pages to read</span>
          <span className="small quiet" style={{ fontWeight: 400 }}>Up to five addresses, one on each line. You can leave this empty.</span>
          <textarea className="input plain" rows={2} value={links} onChange={(e) => setLinks(e.target.value)} placeholder="https://" />
        </label>}
        {!note && <label className="field">
          <span>Your own pages or repos</span>
          <span className="small quiet" style={{ fontWeight: 400 }}>What they plainly show can be said as "I".</span>
          <textarea className="input plain" rows={2} value={own} onChange={(e) => setOwn(e.target.value)} placeholder="https://github.com/you/project" />
        </label>}
        {noPages && (
          <div className="box stack">
            <p>Web search is off. Without it and without a page to read, the post can only use your own words.</p>
            <div><SearchSwitch /></div>
          </div>
        )}
        <div><button className="button main" disabled={busy || !idea.trim()}>{busy ? "Starting" : "Start"}</button></div>
      </form>
    </div>
  );
}
