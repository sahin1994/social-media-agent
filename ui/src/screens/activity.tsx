import { useMemo, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router";
import { type FullStep, type Step, useAct, useLive, usePost, usePosts, useStep, useSteps, workOf } from "../api";
import { Now, Problem, StepIcon, Title } from "../parts";
import { count, day, readable, seconds } from "../text";

export function Activity() {
  const { id } = useParams();
  const posts = usePosts();
  const go = useNavigate();
  const run = usePost(id ?? "").data?.run;
  const isSearch = run?.kind === "topics"; // it is not in the list of posts
  const newest = posts.data?.[0]?.id;
  if (!id && newest) return <Navigate to={`/activity/${newest}`} replace />;
  return (
    <div className="width stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <Title>Agent activity</Title>
          <p className="lead">See each step as it happens. Select one to see what went in, what came out and why.</p>
        </div>
        {posts.data && id && (
          <label className="field" style={{ flex: "0 1 380px", minWidth: 0 }}>
            <span className="small">{isSearch ? "Search" : "Post"}</span>
            <select className="input" value={id} onChange={(e) => void go(`/activity/${e.target.value}`)}>
              {isSearch && <option value={id}>{run.idea}, {day(run.created)}</option>}
              {posts.data.map((p) => <option key={p.id} value={p.id}>{p.idea.slice(0, 80)}</option>)}
            </select>
          </label>
        )}
      </div>
      {id ? <Steps key={id} id={id} /> : posts.data && <p className="card">There is nothing to show yet. <Link to="/new">Start a post</Link></p>}
    </div>
  );
}

const took = (s: Step) => (s.ended ?? s.started) - s.started;

function Steps({ id }: { id: string }) {
  const { data: post, error } = usePost(id);
  const { data: steps = [] } = useSteps(id);
  const live = useLive(id, workOf(post));
  const { act, problem } = useAct(id);
  const [picked, setPicked] = useState<number | null>(null);
  // Until the person picks one, the newest step is shown
  const step = steps.find((s) => s.number === picked) ?? steps.at(-1);
  const detail = useRef<HTMLDivElement>(null);
  const pick = (number: number) => {
    setPicked(number);
    // In a narrow window the details stand below all steps
    if (matchMedia("(max-width: 1080px)").matches) detail.current?.scrollIntoView();
  };
  const total = steps.reduce((sum, s) => sum + took(s), 0) || 1;
  let before = 0;

  if (error || !post) return <Problem>{error?.message}</Problem>;
  return (
    <>
      <Problem>{problem}</Problem>
      <Now
        id={id} doing={post.doing} note={post.run.note} steps={steps} onCarryOn={() => void act("continue")}
        isSearch={post.run.kind === "topics"}
        link={post.run.kind === "topics" ? <Link className="button" to="/">Open Today</Link> : <Link className="button" to={`/posts/${id}`}>Open the post</Link>}
      />
      <div className="columns" style={{ marginTop: 0 }}>
        <div className="stack">
          <section className="card did">
            <h2>Steps</h2>
            <ol style={{ margin: "10px -10px 0" }}>
              {steps.map((s) => {
                const left = (before / total) * 100;
                before += took(s);
                const color = s.error ? "failed" : s.kind === "search and reading" ? "search" : s.kind === "AI model" ? "" : "code";
                return (
                  <li key={s.number}>
                    <button aria-pressed={s === step} onClick={() => pick(s.number)}>
                      <StepIcon step={s} />
                      <span className="what">
                        <span style={{ fontWeight: 600 }}>{s.name}</span>
                        <span className="small quiet">{s.ended ? `${seconds(took(s))}${s.about ? `, ${s.about}` : ""}` : post.doing === "running" ? "Working on it now" : "Cut off"}</span>
                      </span>
                      <span className="track" aria-hidden="true">{s.kind !== "waiting for you" && <i className={color} style={{ left: `${left}%`, width: `${(took(s) / total) * 100}%` }} />}</span>
                    </button>
                  </li>
                );
              })}
            </ol>
            <p className="small quiet" style={{ marginTop: 10 }}>The bars show when each step ran and how long it took, {seconds(total)} in all. Time spent waiting for you is not counted.</p>
          </section>
          <div className="pair">
            <Can />
            <Left steps={steps} />
          </div>
        </div>
        <div ref={detail} className="detail">{step && <Detail id={id} step={step} live={step.ended ? "" : live} />}</div>
      </div>
    </>
  );
}

const VIEWS = ["In plain words", "What went in", "What came out"] as const;

function Detail({ id, step, live }: { id: string; step: Step; live: string }) {
  const { data: full, error } = useStep(id, step);
  const [view, setView] = useState<(typeof VIEWS)[number]>("In plain words");
  const tokens = full?.calls.reduce((n, c) => n + c.tokens_in + c.tokens_out, 0) ?? 0;
  return (
    <section className="card stack" aria-label="One step" style={{ paddingInline: 20 }}>
      <div>
        <span className="tag">{step.kind === "AI model" ? "AI model" : step.kind[0]!.toUpperCase() + step.kind.slice(1)}</span>
        <h2 style={{ marginTop: 10, fontSize: 24 }}>{step.name}</h2>
      </div>
      <div className="tabs" role="group" aria-label="What to show">
        {VIEWS.map((v) => <button key={v} aria-pressed={view === v} onClick={() => setView(v)}>{v}</button>)}
      </div>
      <Problem>{error?.message}</Problem>
      {view === "In plain words" && (
        <>
          {step.why && <div><h3>Why it did this</h3><p>{step.why}</p></div>}
          {step.error && <div><h3>What went wrong</h3><p>{step.error}</p></div>}
          {step.about && <div><h3>What came of it</h3><p style={{ overflowWrap: "anywhere" }}>{step.about}</p></div>}
          {live && <div><h3>Writing now</h3><div className="box said" style={{ whiteSpace: "pre-wrap", marginTop: 8 }}>{readable(live)}</div></div>}
          <dl className="facts">
            <div><dt>Time</dt><dd>{step.ended ? seconds(took(step)) : "Still running"}</dd></div>
            {step.calls > 0 && full && <div><dt>Model</dt><dd>{full.calls[0]?.model}, on this computer</dd></div>}
            {step.calls > 0 && <div><dt>Questions to the model</dt><dd>{step.calls}</dd></div>}
            {tokens > 0 && <div><dt>Tokens read and written</dt><dd>{tokens.toLocaleString("en")}</dd></div>}
            <div><dt>Left this computer</dt><dd>{step.sent.length > 0 ? count(step.sent.length, "request") : "Nothing"}</dd></div>
          </dl>
        </>
      )}
      {full && view === "What went in" && <WentIn step={full} />}
      {full && view === "What came out" && <CameOut step={full} />}
    </section>
  );
}

function WentIn({ step }: { step: FullStep }) {
  return (
    <div className="stack">
      {step.input !== null && <div className="box"><Value of={step.input} /></div>}
      {step.sent.map((s, i) => <p key={i} className="box"><b>Sent to {s.site}</b><br />{s.words}</p>)}
      {step.calls.map((c, i) => (
        <details key={i}>
          <summary>Question {i + 1} to the model, word for word</summary>
          <div className="box long" tabIndex={0}>{c.prompt}</div>
        </details>
      ))}
      {step.input === null && step.sent.length === 0 && step.calls.length === 0 && <p>Only what earlier steps had saved.</p>}
    </div>
  );
}

function CameOut({ step }: { step: FullStep }) {
  return (
    <div className="stack">
      {step.output !== null ? <div className="box long"><Value of={step.output} /></div> : <p>Nothing yet.</p>}
      {step.calls.map((c, i) => (
        <details key={i}>
          <summary>Answer {i + 1} of the model, word for word ({seconds(c.seconds)})</summary>
          {c.error && <p className="problem">{c.error}</p>}
          <div className="box long" tabIndex={0}>{c.answer}</div>
        </details>
      ))}
    </div>
  );
}

/** Any saved value, in a form a person can read. */
function Value({ of }: { of: unknown }) {
  if (of === null || of === "" || (Array.isArray(of) && of.length === 0)) return <span className="quiet">nothing</span>;
  if (Array.isArray(of)) return <div className="value"><ul>{of.map((v, i) => <li key={i}><Value of={v} /></li>)}</ul></div>;
  if (typeof of === "object") {
    const told = Object.entries(of).filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && v.length === 0));
    if (told.length === 0) return <span className="quiet">nothing</span>;
    return (
      <dl className="value">
        {told.map(([name, v]) => <div key={name}><dt>{name.replaceAll("_", " ")}</dt><dd><Value of={v} /></dd></div>)}
      </dl>
    );
  }
  if (typeof of === "boolean") return of ? "yes" : "no";
  return <span style={{ whiteSpace: "pre-wrap" }}>{String(of)}</span>;
}

function Can() {
  const things = [["Search and read web pages", "Yes"], ["Change your files", "No"], ["Publish or reply", "Only you"]];
  return (
    <section className="read">
      <h2>What it can do</h2>
      <ul>{things.map(([what, may]) => <li key={what} className="row" style={{ justifyContent: "space-between" }}><span>{what}</span><b>{may}</b></li>)}</ul>
    </section>
  );
}

function Left({ steps }: { steps: Step[] }) {
  const sites = useMemo(() => {
    const found = new Map<string, string[]>();
    for (const { site, words } of steps.flatMap((s) => s.sent)) found.set(site, [...(found.get(site) ?? []), words]);
    return [...found];
  }, [steps]);
  return (
    <section className="read on-color" style={{ background: "var(--yours)" }}>
      <h2>What left this computer</h2>
      <ul>
        {sites.map(([site, words]) => (
          <li key={site}>
            <details>
              <summary>{site}, {count(words.length, "request")}</summary>
              <ul className="stack small">{words.map((w, i) => <li key={i} style={{ border: 0, padding: 0 }}>{w}</li>)}</ul>
            </details>
          </li>
        ))}
        <li><b>{sites.length > 0 ? "Nothing else" : "Nothing"}</b><p className="small">A sentence of the draft with no source is searched for, also when it comes from your answers. You see it above. Everything else stays here.</p></li>
      </ul>
    </section>
  );
}
