import { type FormEvent, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { type Asked, type Draft, type How, type Reply, useStatus } from "../api";
import { Cards, type Pick, Strip } from "../editor/cards";
import { type Desk, type Key, useDesk } from "../editor/desk";
import { Menu } from "../editor/menu";
import { Side } from "../editor/side";
import { keepTyping, keptTyping } from "../editor/typing";
import { Versions } from "../editor/versions";
import { Icon } from "../icons";
import { Problem, Title } from "../parts";
import { count, firstLine, readable } from "../text";
import { AgentNow, PostHeader, usePostFrame } from "./post";

const ALWAYS: How[] = ["shorter", "plainer", "ask"];

export function DraftScreen() {
  const { post, live } = usePostFrame();
  if (post.post) return <Review draft={post.post} />;
  const running = post.doing === "running";
  return (
    <>
      <PostHeader />
      <div className="width stack">
        <Title>{firstLine(post.run.idea)}</Title>
        <AgentNow />
        {running && <div className="writing live" aria-label="The draft while it is written">{readable(live)}</div>}
      </div>
    </>
  );
}

function Review({ draft }: { draft: Draft }) {
  const { id, post, act, busy, problem } = usePostFrame();
  const { data: status } = useStatus();
  const [menu, setMenu] = useState<"" | "mouse" | "keys">("");
  const [asked, setAsked] = useState(false);
  const [listed, setListed] = useState(false);
  const paper = useRef<HTMLDivElement>(null);
  const published = post.run.state === "published";
  const yourTurn = post.wants === "review" && !busy;

  const onKey = (key: Key) => ({ check, undo, redo, menu: () => setMenu("keys") })[key]();
  const typing = useTyping(id, draft, !published, onKey);
  const { desk, changed, old } = typing;
  const { sentences, words } = desk.place;
  const ready = yourTurn && !changed;

  const tell = (reply: Reply) => typing.send(reply, () => act("reply", { shown: draft.text, ...reply }));
  function check() {
    if (changed && !old && yourTurn && desk.text.trim()) void tell({ do: "edit", text: desk.text });
  }
  // Typing first, then the versions
  function undo() {
    if (desk.canUndo) desk.editor!.commands.undo();
    else if (ready && draft.can_undo) void tell({ do: "undo" });
  }
  function redo() {
    if (desk.canRedo) desk.editor!.commands.redo();
    else if (ready && draft.can_redo) void tell({ do: "redo" });
  }

  const focusText = () => desk.editor?.view.focus();
  const ask = async (how: How, more: Partial<Asked> = {}) => {
    setMenu("");
    setAsked(true);
    const request = { how, sentences: sentences.map((i) => i + 1), words, ask: "", why: "", ...more };
    return act("suggest", { ...request, text: desk.text, shown: draft.text });
  };
  const use = (picks: Pick[], sentence: number) => {
    desk.select(desk.marked[sentence]?.from ?? 0);
    void tell({ do: "accept", suggestion: post.suggestion!.id, picks, text: desk.text });
    focusText();
  };
  const drop = (change?: number) => {
    void act(change === undefined ? "suggest" : `suggest?change=${change}`, undefined, "DELETE");
    focusText();
  };
  const again = () => {
    const { how, sentences, words, ask: said, why } = post.suggestion!.request;
    // The sentence may have another number by now
    const spot = desk.marked.findIndex((s) => s.text === post.suggestion!.changes[0]?.old);
    void ask(how, { sentences: sentences.length === 1 && spot >= 0 ? [spot + 1] : sentences, words, ask: said, why });
  };
  const go = (claim: number) => {
    const at = desk.marked.findIndex((s) => s.claim === claim);
    if (at < 0) return;
    desk.select(desk.marked[at]!.from);
    const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    paper.current!.querySelector(`[data-sentence="${at}"]`)?.scrollIntoView({ block: "nearest", behavior: smooth ? "smooth" : "auto" });
  };

  // While the person is not in the text, the next open sentence is shown
  const first = draft.open[0];
  useEffect(() => {
    if (desk.editor && first !== undefined && !changed && !desk.editor.view.hasFocus()) go(first - 1);
  }, [desk.editor, draft.text, first]);
  useEffect(() => setMenu(""), [desk.text]);

  const at = sentences[0] ?? -1;
  const claim = desk.marked[at]?.claim ?? -1;
  // Older rules cut some sentences another way, so such a claim stands nowhere in the text
  const lost = !changed && draft.open.some((n) => !desk.marked.some((s) => s.claim === n - 1));
  const next = draft.open.find((n) => n - 1 > claim) ?? first;
  const checking = draft.claims.filter((c) => c.kind !== "other" && !c.result).length;
  const checked = draft.claims.length > 0 && checking === 0 && post.doing !== "running";
  const max = status?.max_chars ?? 1300;
  const length = desk.text.trim().length;
  const cards = !published && post.suggestion && {
    suggestion: post.suggestion, desk, disabled: !yourTurn || old, onUse: use, onDrop: drop, onAgain: again,
  };

  return (
    <>
      <PostHeader>
        <span className="quiet" role="status">
          {changed ? "Your changes are not checked yet"
            : checking > 0 ? `${count(checking, "claim")} still to check`
            : !checked ? "The claims are being checked"
            : draft.open.length > 0 ? `${count(draft.open.length, "claim")} to settle before you can publish`
            : draft.names.length > 0 ? "A private name is in the text" : "Every claim is settled"}
        </span>
        {changed && <button className="button" onClick={typing.throwAway}>Throw my changes away</button>}
        {changed && <button className="button main" disabled={!yourTurn || old || !desk.text.trim()} onClick={check}>Check the changes</button>}
        {!published && checked && lost && <button className="button main" disabled={!ready} onClick={() => void tell({ do: "check_again" })}>Check the claims again</button>}
        {!changed && !lost && checked && next !== undefined && <button className="button" onClick={() => { go(next - 1); focusText(); }}>Go to next claim</button>}
        {!changed && checked && next === undefined && <Link className="button main" to="../publish" relative="path">Preview and publish</Link>}
      </PostHeader>
      <div className="width stack">
        <div>
          <Title>{firstLine(post.run.idea)}</Title>
          <p className="lead" style={length > max ? { color: "var(--wrong-ink)" } : undefined}>
            LinkedIn post, {length} characters{length > max ? `. Aim for less than ${max}` : ""}. Type in it, or click a sentence to see where it comes from and to change it.
          </p>
        </div>
        <Problem>{problem}</Problem>
        {changed && !typing.stored && <p className="problem" role="status">This browser cannot keep what you type. Check your changes before you close or reload this page.</p>}
        <Problems draft={draft} />
        {draft.names.map((name) => (
          <div className="problem row" key={name}>
            <span><b>{name}</b> is on your private list and stands in the text or its sources.</span>
            <button className="button" disabled={!ready} onClick={() => void tell({ do: "allow_name", name })}>Allow it in this post</button>
          </div>
        ))}
        {old && (
          <div className="problem row" role="alert">
            <span>This post was changed in another window while you were typing.</span>
            <button className="button" onClick={typing.keepMine}>Keep my text</button>
            <button className="button" onClick={typing.throwAway}>Take the other one</button>
          </div>
        )}
        <div className="columns" style={{ marginTop: 0 }}>
          <div
            className="paper" ref={paper}
            onMouseUp={(e) => { if (!published && desk.host.current!.contains(e.target as Node)) setMenu("mouse"); }}
            onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setMenu(""); }}
          >
            <div ref={desk.host} />
            {menu && at >= 0 && (
              <Menu
                key={sentences.join()} ways={sentences.length === 1 ? (draft.ways[claim] ?? ALWAYS) : ALWAYS} several={sentences.length > 1} words={words}
                below={sentences.at(-1)!} paper={paper} disabled={!yourTurn || old} focus={menu === "keys"}
                onAsk={(how, more) => void ask(how, more)} onClose={() => { setMenu(""); focusText(); }}
              />
            )}
            {cards && desk.editor && <Cards {...cards} paper={paper} focus={asked} onClose={focusText} />}
          </div>
          <div className="side-notes stack">
            <AgentNow quiet />
            <Side draft={draft} sentence={desk.marked[at]?.text ?? ""} number={claim} tested={status?.model.tested ?? true} disabled={!ready} tell={(reply) => void tell(reply)} onGo={(n) => { go(n); focusText(); }} />
            <Link className="link" to={`/activity/${id}`}>Show what the agent did</Link>
          </div>
        </div>
        {!published && (
          <Bar draft={draft} desk={desk} disabled={!yourTurn || old} ready={ready} onAsk={(how, said) => ask(how, { sentences: [], words: "", ask: said })} onOpening={(number) => void tell({ do: "open_with", number })} onUndo={undo} onRedo={redo} onVersions={() => setListed(true)}>
            {cards && <Strip {...cards} />}
          </Bar>
        )}
        {listed && <Versions id={id} draft={draft} disabled={!ready} why={changed ? "Check your changes or throw them away first." : ""} onRestore={(version) => void tell({ do: "restore", version })} onClose={() => setListed(false)} />}
      </div>
    </>
  );
}

/** The text field, and what was typed in it since the text was saved. */
function useTyping(id: string, draft: Draft, editable: boolean, onKey: (key: Key) => void) {
  const [kept] = useState(() => (editable ? keptTyping(id) : null));
  const [base, setBase] = useState(kept?.shown ?? draft.text); // the saved text the typing began with
  const wrote = useRef(kept !== null);
  const [stored, setStored] = useState(true);
  const sent = useRef<{ text: string; edit: boolean } | null>(null);
  const desk = useDesk({ text: kept?.text ?? draft.text, claims: draft.claims, editable, onKey });
  const text = desk.text.trim();
  const changed = text !== draft.text;

  const take = (now = draft.text) => {
    desk.take(now);
    setBase(draft.text);
  };
  useLayoutEffect(() => {
    if (draft.text === base) return;
    if (!changed) take(desk.text); // it is a version now, so undo goes from version to version
    else if (sent.current?.edit && text !== base) setBase(draft.text); // typed on after it was sent
    else if (text === base || text === sent.current?.text) take();
    // Otherwise another window was faster, and the person decides
    sent.current = null;
  }, [draft.text, desk.editor]);

  useEffect(() => {
    if (changed) setStored(keepTyping(id, { text: desk.text, shown: base }));
    else if (wrote.current) keepTyping(id, null);
    wrote.current = changed;
  }, [id, changed, desk.text, base]);

  return {
    desk, changed, stored,
    old: changed && base !== draft.text,
    keepMine: () => setBase(draft.text),
    throwAway: () => take(),
    async send<T>(reply: Reply, go: () => Promise<T | null>) {
      sent.current = { text, edit: reply.do === "edit" };
      const done = await go();
      if (!done) sent.current = null;
      return done;
    },
  };
}

function Problems({ draft }: { draft: Draft }) {
  // The length is shown next to the title, always for the newest text
  const problems = draft.problems.filter((p) => !/^It has \d+ characters/.test(p));
  if (problems.length === 0) return null;
  return (
    <details className="card">
      <summary>{count(problems.length, "note")} about the text</summary>
      <ul className="stack small">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
    </details>
  );
}

interface BarProps {
  draft: Draft;
  desk: Desk;
  disabled: boolean;
  ready: boolean; // nothing typed that was not checked
  onAsk: (how: How, ask: string) => Promise<unknown>;
  onOpening: (number: number) => void;
  onUndo: () => void;
  onRedo: () => void;
  onVersions: () => void;
  children: ReactNode;
}

/** What concerns the whole post. */
function Bar({ draft, desk, disabled, ready, onAsk, onOpening, onUndo, onRedo, onVersions, children }: BarProps) {
  const [ask, setAsk] = useState("");
  const { openings } = draft;
  const at = openings.indexOf(draft.opening);
  const canTurn = openings.length > 1 && at >= 0 && draft.text.startsWith(draft.opening);
  const turn = (by: number) => onOpening(((at + by + openings.length) % openings.length) + 1);
  const change = async (event: FormEvent) => {
    event.preventDefault();
    if (await onAsk("ask", ask.trim())) setAsk(""); // it stays if nothing came of it
  };
  return (
    <section className="bar" aria-label="Change the whole post">
      {children}
      <form onSubmit={change}>
        <input aria-label="Ask for a change of the whole post" placeholder="Change the whole post" maxLength={500} value={ask} onChange={(e) => setAsk(e.target.value)} />
        {ask.trim() ? <button className="button main" disabled={disabled}>Write it</button> : (
          <>
            <button type="button" className="button" disabled={disabled} onClick={() => void onAsk("shorter", "")}>Shorter</button>
            <button type="button" className="button" disabled={disabled} onClick={() => void onAsk("plainer", "")}>Plainer</button>
          </>
        )}
      </form>
      {canTurn && (
        <span className="turn">
          <button className="icon-button" aria-label="Previous opening" disabled={!ready} onClick={() => turn(-1)}><Icon name="left" /></button>
          <span role="status">Opening {at + 1} of {openings.length}</span>
          <button className="icon-button" aria-label="Next opening" disabled={!ready} onClick={() => turn(1)}><Icon name="right" /></button>
        </span>
      )}
      <span className="turn">
        <button className="icon-button" aria-label="Undo" title="Undo" disabled={!desk.canUndo && !(ready && draft.can_undo)} onClick={onUndo}><Icon name="undo" size={20} /></button>
        <button className="icon-button" aria-label="Redo" title="Redo" disabled={!desk.canRedo && !(ready && draft.can_redo)} onClick={onRedo}><Icon name="redo" size={20} /></button>
      </span>
      {draft.versions.length > 0 && <button className="button" onClick={onVersions}>{count(draft.versions.length, "version")}</button>}
    </section>
  );
}
