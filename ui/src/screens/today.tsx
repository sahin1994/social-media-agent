/** The first screen: what is worth writing about today, and a place to start from an own idea. */
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { call, type Kind, type Post, type Today, type Topic, useLive, usePosts, useStatus, useToday } from "../api";
import { Icon } from "../icons";
import { Problem, Title } from "../parts";
import { KINDS, placeName } from "../places";
import { Repeats } from "../repeats";
import { ago, count, day, firstLine, ideaAndLinks, isRepo } from "../text";

export function TodayScreen() {
  const { data, error } = useToday();
  const status = useStatus();
  const client = useQueryClient();
  const go = useNavigate();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  const change = async (method: string, path: string, body: unknown) => {
    setBusy(true);
    try {
      client.setQueryData(["today"], await call<Today>(method, path, body));
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };

  // One search a day begins by itself. `asked` is the search that was too old
  const asked = useRef<string | null>(null);
  const last = data?.search?.id ?? "none";
  const stale = data?.stale ?? false;
  useEffect(() => {
    if (!stale || asked.current === last) return;
    asked.current = last;
    void change("POST", "/today", { again: false });
  });

  const write = async (topic: Topic) => {
    if (topic.post) return void go(`/posts/${topic.post}`);
    if (topic.kind === "folder") return void go("/new", { state: { topic } });
    setBusy(true);
    try {
      open(client, go, await call<Post>("POST", `/topics/${topic.id}/start`, {}));
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };
  const turnDown = (topic: Topic, down: boolean) => void change("PUT", `/topics/${topic.id}`, { turned_down: down });
  const acts = { busy, write, turnDown };

  return (
    <div className="width">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <Title>Worth writing about today</Title>
        <span className="quiet">{day(Date.now() / 1000)}</span>
      </div>
      <StartBox />
      <Problem>{problem || error?.message}</Problem>
      {status.data?.model.problem && (
        <p className="problem">{status.data.model.problem}. <Link to="/settings">See what to do</Link></p>
      )}
      {data && (
        <div className="columns">
          <div className="stack">
            {data.needs ? <Needs what={data.needs} />
              : !data.search && problem && !busy ? <div><button className="button" onClick={() => void change("POST", "/today", { again: true })}>Look again</button></div>
                : <Topics data={data} {...acts} />}
            {data.earlier.length > 0 && (
              <details className="card">
                <summary>Earlier topics you did not use, {data.earlier.length}</summary>
                <ul className="stack">{data.earlier.map((t) => <li key={t.id}><Card topic={t} {...acts} /></li>)}</ul>
              </details>
            )}
          </div>
          <aside className="stack">
            {data.search && data.search.doing !== "running" && !data.needs && <Search search={data.search} kept={data.topics.length} busy={busy} onAgain={() => void change("POST", "/today", { again: true })} />}
            <Waiting />
            {data.counts.shown > 0 && (
              <section className="card">
                <h2>The last 14 days</h2>
                <dl className="facts" style={{ marginTop: 8 }}>
                  <div><dt>Topics shown</dt><dd>{data.counts.shown}</dd></div>
                  <div><dt>You wrote about</dt><dd>{data.counts.written}</dd></div>
                  <div><dt>You turned down</dt><dd>{data.counts.turned_down}</dd></div>
                </dl>
              </section>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

/** Go to a post that was just made. */
export function open(client: ReturnType<typeof useQueryClient>, go: ReturnType<typeof useNavigate>, post: Post) {
  client.setQueryData(["post", post.run.id], post);
  for (const key of ["posts", "today"]) void client.invalidateQueries({ queryKey: [key] });
  void go(`/posts/${post.run.id}/research`);
}

function StartBox() {
  const client = useQueryClient();
  const go = useNavigate();
  const [line, setLine] = useState("");
  const [own, setOwn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const { idea, links } = ideaAndLinks(line);
  const repos = links.filter(isRepo);

  const start = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    const mine = own ? repos : [];
    try {
      open(client, go, await call<Post>("POST", "/posts", { idea, links: links.filter((l) => !mine.includes(l)), own_links: mine }));
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <form className="start" onSubmit={start}>
      <div className="line">
        <input
          className="input" aria-label="Start from your own idea, a link, or a GitHub repo" placeholder="Start from your own idea, a link, or a GitHub repo"
          maxLength={2000} value={line} onChange={(e) => setLine(e.target.value)}
        />
        <button className="button" disabled={busy || !line.trim()}>{busy ? "Starting" : "Start a post"}</button>
      </div>
      {repos.length > 0 && (
        <label className="choice">
          <input type="checkbox" checked={own} onChange={(e) => setOwn(e.target.checked)} />
          <span>This is my own repo. What it plainly shows can be said as "I".</span>
        </label>
      )}
      <Problem>{problem}</Problem>
      <Repeats idea={idea} />
    </form>
  );
}

function Needs({ what }: { what: "topics" | "places" }) {
  return (
    <section className="topic top">
      <h2>{what === "topics" ? "What do you write about?" : "Where should it look?"}</h2>
      <p>
        {what === "topics"
          ? "Name a few topics, and each day this page shows what is new about them: papers, news, and changes in your own repos."
          : "Choose some places, for example a list of papers, a blog you like or your own repo. The agent looks there once a day."}
      </p>
      <div>
        {what === "topics"
          ? <Link className="button main" to="/voice">Say what you write about</Link>
          : <Link className="button main" to="/settings#places">Choose the places</Link>}
      </div>
    </section>
  );
}

interface Acts {
  busy: boolean;
  write: (topic: Topic) => void;
  turnDown: (topic: Topic, down: boolean) => void;
}

function Topics({ data, ...acts }: { data: Today } & Acts) {
  const [only, setOnly] = useState<Kind | "all">("all");
  const kinds = (Object.keys(KINDS) as Kind[]).filter((k) => data.topics.some((t) => t.kind === k));
  const picked = only !== "all" && kinds.includes(only) ? only : "all";
  const fitting = data.topics.filter((t) => picked === "all" || t.kind === picked);
  const fresh = fitting.filter((t) => t.state === "new");
  const best = fresh.find((t) => t.question) ?? fresh[0]; // a question shows what the person could add
  const seen = best ? [best, ...fitting.filter((t) => t !== best)] : fitting;
  const doing = data.search?.doing;

  if (!data.search || doing === "running") return <Looking search={data.search} />;
  return (
    <>
      {kinds.length > 1 && (
        <div className="tabs" role="group" aria-label="Kind of topic">
          <button aria-pressed={picked === "all"} onClick={() => setOnly("all")}>All</button>
          {kinds.map((k) => <button key={k} aria-pressed={picked === k} onClick={() => setOnly(k)}>{KINDS[k]}</button>)}
        </div>
      )}
      {data.topics.length === 0 && (
        <section className="card stack">
          <h2>{doing === "done" ? "Nothing new fits your topics" : "The search did not finish"}</h2>
          <p>{data.search.note || (doing === "done" ? "More topics or more places give it more to choose from. You can also start from your own idea above." : "You can let it look again.")}</p>
          <div className="row"><Link className="button" to="/voice">Your topics</Link><Link className="button" to="/settings#places">Places it reads</Link></div>
        </section>
      )}
      <ul className="stack">{seen.map((t) => <li key={t.id}><Card topic={t} top={t === best} {...acts} /></li>)}</ul>
    </>
  );
}

function Looking({ search }: { search: Today["search"] }) {
  useLive(search?.id ?? "", search ? "the topics" : "");
  const read = search?.places.filter((p) => p.found !== null || p.problem) ?? [];
  return (
    <section className="now" aria-label="Agent">
      <div>
        <strong role="status">Looking for topics</strong>
        <p>{read.length > 0 ? `${count(read.length, "place")} read so far. ` : ""}This takes about a minute. You can already start a post.</p>
      </div>
      {search && <Link className="button" to={`/activity/${search.id}`}>See every step</Link>}
    </section>
  );
}

function Card({ topic, top = false, busy, write, turnDown }: { topic: Topic; top?: boolean } & Acts) {
  const named = <h3 className="said">{/^https?:/.test(topic.url) ? <a href={topic.url} target="_blank" rel="noreferrer">{topic.title}</a> : topic.title}</h3>;
  if (topic.state === "turned down") {
    return (
      <article className="topic down">
        <p className="quiet">Not for you: {topic.title}</p>
        <button className="link" disabled={busy} onClick={() => turnDown(topic, false)}>Bring back<span className="hidden"> "{topic.title}"</span></button>
      </article>
    );
  }
  const about = [topic.place, topic.at && ago(topic.at), topic.fits && `fits ${topic.fits}`].filter(Boolean).join(", ");
  return (
    <article className={`topic ${top ? "top" : ""}`}>
      <div><span className={`tag ${topic.kind}`}>{KINDS[topic.kind]}</span></div>
      {named}
      {topic.question ? <p>{topic.question}</p> : topic.text && <p className="short">{topic.text}</p>}
      <p className="small meta">{about}</p>
      {topic.close_to && <p className="small">You wrote about something close: "{topic.close_to}"</p>}
      <div className="row">
        <button className={`button ${top ? "main" : ""}`} disabled={busy} onClick={() => write(topic)}>
          {topic.post ? "Open the post" : "Write this"}<span className="hidden">: {topic.title}</span>
        </button>
        {topic.state === "new" && <button className="link" disabled={busy} onClick={() => turnDown(topic, true)}>Not for me<span className="hidden">: {topic.title}</span></button>}
      </div>
    </article>
  );
}

function Search({ search, kept, busy, onAgain }: { search: NonNullable<Today["search"]>; kept: number; busy: boolean; onAgain: () => void }) {
  const wrong = search.places.filter((p) => p.problem);
  const found = search.places.reduce((n, p) => n + (p.found ?? 0), 0);
  const when = ago(search.created);
  return (
    <section className="card stack">
      <div>
        <h2>{when === "today" ? "Today's search" : `Last search, ${when}`}</h2>
        <p>Looked at {count(found, "new thing")} from {count(search.places.length - wrong.length, "place")} and kept {kept}.</p>
        {kept > 0 && search.note && <p className="small">{search.note}</p>}
      </div>
      {wrong.length > 0 && (
        <div>
          <h3>Could not be read</h3>
          <ul className="small stack" style={{ gap: 6, marginTop: 4 }}>
            {wrong.map((p) => <li key={p.kind + p.where} style={{ overflowWrap: "anywhere" }}>{placeName(p)}: <span>{p.problem}</span></li>)}
          </ul>
        </div>
      )}
      <div className="row">
        <button className="button" disabled={busy} onClick={onAgain}>Look again</button>
        <Link className="link" to={`/activity/${search.id}`}>See what the agent did</Link>
      </div>
    </section>
  );
}

function Waiting() {
  const posts = usePosts();
  const waiting = posts.data?.filter((p) => p.doing === "waiting" && !["approved", "published"].includes(p.state)) ?? [];
  if (waiting.length === 0) return null;
  return (
    <section>
      <h2>Waiting for you</h2>
      <ul className="waiting">
        {waiting.slice(0, 3).map((p) => (
          <li key={p.id}>
            <Link to={`/posts/${p.id}`}>
              <strong className="said">{firstLine(p.idea)}</strong>
              <span className="row"><Icon name="pen" size={15} />{p.state === "in review" ? "A draft to review" : "Questions to answer"}</span>
            </Link>
          </li>
        ))}
      </ul>
      {waiting.length > 3 && <Link className="link" to="/posts">See all {waiting.length}</Link>}
    </section>
  );
}

