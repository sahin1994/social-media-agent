import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { call, type Doing, type Run, usePosts, useStatus } from "../api";
import { Icon } from "../icons";
import { keepTyping } from "../editor/typing";
import { Confirm, Problem, Title } from "../parts";
import { day, firstLine } from "../text";

function Tag({ run }: { run: Run & { doing: Doing } }) {
  if (run.state === "published") return <span className="tag supported">Published</span>;
  if (run.state === "approved") return <span className="tag supported">Ready to copy</span>;
  if (run.doing === "running") return <span className="tag missing">Agent is working</span>;
  if (run.doing === "stopped") return <span className="tag wrong">Stopped</span>;
  if (run.doing === "done") return <span className="tag wrong">Could not be written</span>;
  return <span className="tag">{run.state === "in review" ? "Waiting for your review" : "Waiting for your answers"}</span>;
}

export function Posts() {
  const posts = usePosts();
  const status = useStatus();
  const client = useQueryClient();
  const [leaving, setLeaving] = useState<Run | null>(null);
  const [problem, setProblem] = useState("");

  const remove = async (run: Run) => {
    try {
      await call("DELETE", `/posts/${run.id}`);
      keepTyping(run.id, null);
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    void client.invalidateQueries({ queryKey: ["posts"] });
  };

  return (
    <div className="width narrow stack">
      <div>
        <Title>Your posts</Title>
        <p className="lead">Start with something you did or think. The agent reads about it, asks you questions, writes a draft and checks every claim.</p>
      </div>
      <Problem>{problem || posts.error?.message}</Problem>
      {status.data?.model.problem && (
        <p className="problem">{status.data.model.problem}. <Link to="/settings">See what to do</Link></p>
      )}
      {posts.data?.length === 0 && (
        <section className="card stack">
          <h2>Nothing here yet</h2>
          <p>One sentence is enough to begin, for example: "Our agent repeats its own mistakes".</p>
          <div><Link className="button main" to="/new">Start the first post</Link></div>
        </section>
      )}
      {posts.data && posts.data.length > 0 && (
        <ul className="card posts">
          {posts.data.map((run) => (
            <li key={run.id}>
              <Link to={`/posts/${run.id}`}>
                <strong>{firstLine(run.idea)}</strong>
                <span className="row small quiet"><Tag run={run} />{day(run.created)}</span>
              </Link>
              <button className="icon-button" aria-label={`Delete "${firstLine(run.idea)}"`} onClick={() => setLeaving(run)}><Icon name="bin" /></button>
            </li>
          ))}
        </ul>
      )}
      {leaving && (
        <Confirm
          text={<>Delete <b>{firstLine(leaving.idea)}</b> with its draft, sources and all records of the agent? This cannot be undone.</>}
          yes="Delete it" onYes={() => void remove(leaving)} onClose={() => setLeaving(null)}
        />
      )}
    </div>
  );
}
