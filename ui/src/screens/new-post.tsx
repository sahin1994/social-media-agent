import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";
import { call, type Post, useStatus } from "../api";
import { Problem, Title } from "../parts";
import { SearchSwitch } from "./settings";

const addresses = (text: string) => text.split(/\s+/).filter(Boolean);

export function NewPost() {
  const status = useStatus();
  const client = useQueryClient();
  const go = useNavigate();
  const [idea, setIdea] = useState("");
  const [links, setLinks] = useState("");
  const [own, setOwn] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const noPages = status.data && !status.data.search.on && !links.trim() && !own.trim();

  const start = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      const post = await call<Post>("POST", "/posts", { idea, links: addresses(links), own_links: addresses(own) });
      client.setQueryData(["post", post.run.id], post);
      void client.invalidateQueries({ queryKey: ["posts"] });
      void go(`/posts/${post.run.id}/research`);
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="width narrow stack">
      <div>
        <Title>What is the post about?</Title>
        <p className="lead">Rough words are fine. What you write here counts as your own words.</p>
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
        <label className="field">
          <span>Pages to read</span>
          <span className="small quiet" style={{ fontWeight: 400 }}>Up to five addresses, one on each line. You can leave this empty.</span>
          <textarea className="input plain" rows={2} value={links} onChange={(e) => setLinks(e.target.value)} placeholder="https://" />
        </label>
        <label className="field">
          <span>Your own pages or repos</span>
          <span className="small quiet" style={{ fontWeight: 400 }}>What they plainly show can be said as "I".</span>
          <textarea className="input plain" rows={2} value={own} onChange={(e) => setOwn(e.target.value)} placeholder="https://github.com/you/project" />
        </label>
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
