import { Link } from "react-router";
import { StepIcon, Title } from "../parts";
import { count, firstLine, site } from "../text";
import { AgentNow, PostHeader, usePostFrame } from "./post";

export function Research() {
  const { post, steps } = usePostFrame();
  const seen = steps?.filter((s) => s.kind !== "waiting for you" && !["Write the draft", "List the claims", "Check a claim", "Change the draft"].includes(s.name));
  return (
    <>
      <PostHeader>
        {post.wants === "answers" && <Link className="button main" to="../questions" relative="path">Answer {count(post.questions.length, "question")}</Link>}
      </PostHeader>
      <div className="width stack">
        <div>
          <Title>{firstLine(post.run.idea)}</Title>
          <p className="lead">The agent looks for sources and reads them in full before it asks you anything.</p>
          {firstLine(post.run.idea) !== post.run.idea && (
            <details>
              <summary>Your whole idea</summary>
              <div className="box said" style={{ whiteSpace: "pre-line" }}>{post.run.idea}</div>
            </details>
          )}
        </div>
        <AgentNow />
        <div className="columns" style={{ marginTop: 0 }}>
          <section className="card did">
            <h2>What it did</h2>
            {seen?.length === 0 && <p className="quiet">Nothing yet.</p>}
            <ol className="checks">
              {seen?.map((step) => (
                <li key={step.number}>
                  <StepIcon step={step} />
                  <div style={{ minWidth: 0 }}>
                    <h3>{step.name}</h3>
                    <p className="small quiet" style={{ overflowWrap: "anywhere" }}>{step.error || step.about || (step.ended ? step.sent.map((s) => s.site).join(", ") : "Working on it now")}</p>
                  </div>
                </li>
              ))}
            </ol>
          </section>
          <Sources />
        </div>
      </div>
    </>
  );
}

/** What the agent read and kept, and what it could not read. */
export function Sources() {
  const { post } = usePostFrame();
  return (
    <aside className="stack">
      <section className="read on-color">
        <h2>What it read</h2>
        {post.sources.length === 0 && <p>No source yet.</p>}
        <ul>
          {post.sources.map((source) => (
            <li key={source.id}>
              <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
              {source.why && <p className="small">{source.why}</p>}
              <p className="small">{site(source.url)}{source.own ? ", your own page" : ""}</p>
            </li>
          ))}
        </ul>
      </section>
      {post.blocked.length > 0 && (
        <details className="card">
          <summary>{count(post.blocked.length, "page or search", "pages or searches")} did not work</summary>
          <ul className="stack small">{post.blocked.map((b) => <li key={b}>{b}</li>)}</ul>
        </details>
      )}
    </aside>
  );
}
