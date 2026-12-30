import { type FormEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { type Claim, type Draft, useStatus } from "../api";
import { Icon } from "../icons";
import { Problem, Title } from "../parts";
import { count, paragraphs, readable } from "../text";
import { AgentNow, PostHeader, usePostFrame } from "./post";

const LOOKS = {
  Supported: { color: "supported", icon: "check" },
  "Doesn't match": { color: "wrong", icon: "cross" },
  "Not found": { color: "missing", icon: "question" },
  "Couldn't check": { color: "unsure", icon: "minus" },
  "Your words": { color: "yours", icon: "pen" },
} as const;
const CHECKING = { color: "checking", icon: "busy" } as const;
const SETTLED = { source: "The source's words", guess: "Marked as your guess", checked: "You checked it yourself" };

const look = (claim: Claim) => (claim.result ? LOOKS[claim.result] : CHECKING);

export function DraftScreen() {
  const { post, live } = usePostFrame();
  if (post.post) return <Review draft={post.post} />;
  const running = post.doing === "running";
  return (
    <>
      <PostHeader />
      <div className="width stack">
        <Title>{post.run.idea}</Title>
        <AgentNow />
        {running && <div className="writing live" aria-label="The draft while it is written">{readable(live)}</div>}
      </div>
    </>
  );
}

function Review({ draft }: { draft: Draft }) {
  const { id, post, act, busy } = usePostFrame();
  const { data: status } = useStatus();
  const [picked, setPicked] = useState<number | null>(null);
  const [editing, setEditing] = useState(() => keptEdit(id) !== null);
  const paper = useRef<HTMLDivElement>(null);
  const yourTurn = post.wants === "review" && !busy;
  const max = status?.max_chars ?? 1300;
  const firstOpen = draft.open[0];

  // After every change the next open claim is shown
  useEffect(() => setPicked(firstOpen === undefined ? null : firstOpen - 1), [draft.text, firstOpen]);

  const tell = (reply: object) => act("reply", { shown: draft.text, ...reply });
  const pick = (i: number, from: "text" | "note") => {
    setPicked(i);
    const other = document.getElementById(from === "text" ? `note-${i}` : `claim-${i}`);
    other?.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
  const next = () => {
    const after = draft.open.find((n) => n - 1 > (picked ?? -1)) ?? firstOpen;
    if (after) pick(after - 1, "text");
  };
  const closeEditor = () => {
    keepEdit(id, null);
    setEditing(false);
    setTimeout(() => paper.current?.focus()); // or the keyboard would start at the top again
  };
  const checking = draft.claims.filter((c) => c.kind !== "other" && !c.result).length;
  const ready = draft.claims.length > 0 && checking === 0 && post.doing !== "running";

  return (
    <>
      <PostHeader>
        <span className="quiet" role="status">
          {checking > 0 ? `${count(checking, "claim")} still to check`
            : !ready ? "The claims are being checked"
            : draft.open.length > 0 ? `${count(draft.open.length, "claim")} to settle before you can publish`
            : draft.names.length > 0 ? "A private name is in the text" : "Every claim is settled"}
        </span>
        {draft.open.length > 0 && ready && <button className="button" onClick={next}>Go to next claim</button>}
        {draft.open.length === 0 && ready && <Link className="button main" to="../publish" relative="path">Preview and publish</Link>}
      </PostHeader>
      <div className="width stack">
        <div>
          <Title>{post.run.idea}</Title>
          <p className="lead" style={draft.text.length > max ? { color: "var(--wrong-ink)" } : undefined}>
            LinkedIn post, {draft.text.length} characters{draft.text.length > max ? `. Aim for less than ${max}` : ""}. Select a sentence to see why it has its color.
          </p>
        </div>
        <AgentNow />
        <Problem>{draft.not_changed}</Problem>
        <Problems draft={draft} />
        {draft.names.map((name) => (
          <div className="problem row" key={name}>
            <span><b>{name}</b> is on your private list and stands in the text or its sources.</span>
            <button className="button" disabled={!yourTurn} onClick={() => void tell({ do: "allow_name", name })}>Allow it in this post</button>
          </div>
        ))}
        {editing ? (
          <Editor draft={draft} disabled={!yourTurn} onSave={(edit) => tell({ do: "edit", ...edit })} onClose={closeEditor} />
        ) : (
          <div className="columns" style={{ marginTop: 0 }}>
            <div className="paper" ref={paper} tabIndex={-1}>
              {paragraphs(draft.text, draft.claims).map((pieces, p) => (
                <p key={p}>
                  {pieces.map((piece, i) => {
                    if (piece.claim === undefined) return <span key={i}>{piece.text}</span>;
                    const n = piece.claim;
                    const claim = draft.claims[n]!;
                    return (
                      <span
                        key={i} id={`claim-${n}`} role="button" tabIndex={0} aria-pressed={picked === n}
                        className={`claim ${look(claim).color}`} data-claim={n} title={claim.result ?? "Not checked yet"}
                        onClick={() => pick(n, "text")}
                        onKeyDown={(e) => {
                          if (e.key !== "Enter" && e.key !== " ") return;
                          e.preventDefault();
                          pick(n, "text");
                        }}
                      >{piece.text}</span>
                    );
                  })}
                </p>
              ))}
            </div>
            <Notes draft={draft} picked={picked} paper={paper} tested={status?.model.tested ?? true} disabled={!yourTurn} onPick={(i) => pick(i, "note")} tell={tell} />
          </div>
        )}
        {!editing && <Bar draft={draft} picked={picked} disabled={!yourTurn} tell={tell} onEdit={() => setEditing(true)} onNobody={() => setPicked(null)} />}
      </div>
    </>
  );
}

function Problems({ draft }: { draft: Draft }) {
  // The length is shown next to the title, always for the newest text
  const problems = draft.problems.filter((p) => !/^It has \d+ characters/.test(p));
  if (problems.length === 0) return null;
  return (
    <details className="card">
      <summary>{count(problems.length, "note")} about the draft as the agent wrote it</summary>
      <ul className="stack small">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
    </details>
  );
}

interface NotesProps {
  draft: Draft;
  picked: number | null;
  paper: React.RefObject<HTMLDivElement | null>;
  tested: boolean;
  disabled: boolean;
  onPick: (i: number) => void;
  tell: (reply: object) => Promise<unknown>;
}

/** One note for each checked sentence, as near to it as the other notes allow. */
function Notes({ draft, picked, paper, tested, disabled, onPick, tell }: NotesProps) {
  const list = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const place = () => {
      if (!paper.current || !list.current) return;
      const top = paper.current.getBoundingClientRect().top;
      let end = 0;
      for (const note of list.current.querySelectorAll<HTMLElement>("[data-note]")) {
        const claim = paper.current.querySelector(`[data-claim="${note.dataset.note}"]`);
        const wanted = claim ? claim.getBoundingClientRect().top - top - end : 0;
        const gap = Math.max(end ? 12 : 0, Math.round(wanted));
        note.style.marginTop = `${gap}px`;
        end += gap + note.offsetHeight;
      }
    };
    place();
    const watch = new ResizeObserver(place);
    if (paper.current) watch.observe(paper.current);
    return () => watch.disconnect();
  }, [draft, picked, paper]);

  return (
    <div ref={list} role="group" aria-label="What was found for each sentence">
      {draft.claims.map((claim, i) =>
        claim.kind === "other" ? null : (
          <Note key={i} number={i} claim={claim} titles={draft.titles} open={picked === i} tested={tested} disabled={disabled} onPick={() => onPick(i)} tell={tell} />
        ),
      )}
    </div>
  );
}

interface NoteProps {
  number: number;
  claim: Claim;
  titles: Record<string, string>;
  open: boolean;
  tested: boolean;
  disabled: boolean;
  onPick: () => void;
  tell: (reply: object) => Promise<unknown>;
}

function Note({ number, claim, titles, open, tested, disabled, onPick, tell }: NoteProps) {
  const { color, icon } = look(claim);
  const unsettled = !claim.settled && claim.result !== null && claim.result !== "Supported" && claim.result !== "Your words";
  const word = claim.result === "Supported" && !tested && !claim.settled ? "Looks supported, read the quote" : (claim.result ?? "Checking");
  return (
    <article id={`note-${number}`} data-note={number} className={`note on-color ${color} ${open ? "picked" : ""}`}>
      <button aria-expanded={open} onClick={onPick}>
        <span className="sentence">{claim.text}</span>
        <span className="result"><Icon name={icon} size={17} />{word}</span>
        {claim.settled ? <span>{SETTLED[claim.settled]}{claim.note ? `: ${claim.note}` : ""}</span> : claim.reason && (open || unsettled) ? <span>{claim.reason}</span> : null}
        {!open && !unsettled && !claim.settled && claim.quotes[0] && <span>{from(claim, titles)}</span>}
      </button>
      {open && (
        <div className="more">
          {claim.quotes.slice(0, 4).map((q, i) => (
            <figure key={i}>
              <blockquote>{q.text}</blockquote>
              <figcaption><cite>{q.source_id === "you" ? "What you said" : titles[q.source_id]}{q.page && q.source_id !== "you" ? `, page ${q.page}` : ""}</cite></figcaption>
            </figure>
          ))}
          {unsettled && <Settle key={claim.before + claim.text} claim={claim} number={number + 1} disabled={disabled} tell={tell} />}
        </div>
      )}
    </article>
  );
}

const from = (claim: Claim, titles: Record<string, string>) => {
  const id = claim.quotes[0]!.source_id;
  return id === "you" ? "From what you said" : titles[id];
};

function Settle({ claim, number, disabled, tell }: { claim: Claim; number: number; disabled: boolean; tell: (reply: object) => Promise<unknown> }) {
  const [proving, setProving] = useState(false);
  const [note, setNote] = useState("");
  const settle = (how: string, more = {}) => void tell({ do: "settle", claim: number, how, ...more });
  const own = claim.kind === "own";
  if (proving) {
    return (
      <form className="stack" onSubmit={(e) => { e.preventDefault(); settle("checked", { note }); }}>
        <label className="field">
          <span>How do you know it is true?</span>
          <input className="input" autoFocus required value={note} onChange={(e) => setNote(e.target.value)} placeholder="A reason or a link" />
        </label>
        <div className="row">
          <button className="button main" disabled={disabled || !note.trim()}>Save</button>
          <button type="button" className="button" onClick={() => setProving(false)}>Back</button>
        </div>
      </form>
    );
  }
  return (
    <div className="row">
      {claim.result === "Couldn't check" && <button className="button main" disabled={disabled} onClick={() => void tell({ do: "check_again" })}>Check again</button>}
      {claim.quotes.length > 0 && (
        <button className="button main" disabled={disabled} onClick={() => settle("source")}>{claim.quotes[0]!.source_id === "you" ? "Use what I said" : "Use the source's words"}</button>
      )}
      {own ? (
        <button className="button" disabled={disabled} onClick={() => settle("checked")}>It is true</button>
      ) : (
        <button className="button" disabled={disabled} onClick={() => setProving(true)}>I checked this myself</button>
      )}
      <button className="button" disabled={disabled} onClick={() => settle("guess")}>Say it's my guess</button>
      <button className="button" disabled={disabled} onClick={() => settle("remove")}>Remove it</button>
    </div>
  );
}

interface Edit {
  text: string;
  shown: string; // the text it began with. The server refuses it if that is not the newest
}

const keptEdit = (id: string): Edit | null => JSON.parse(sessionStorage.getItem(`edit-${id}`) ?? "null");
const keepEdit = (id: string, edit: Edit | null) =>
  edit ? sessionStorage.setItem(`edit-${id}`, JSON.stringify(edit)) : sessionStorage.removeItem(`edit-${id}`);

/** What is typed here is kept until it is saved or left, also when another screen is opened. */
function Editor({ draft, disabled, onSave, onClose }: { draft: Draft; disabled: boolean; onSave: (edit: Edit) => Promise<unknown>; onClose: () => void }) {
  const { id } = usePostFrame();
  const [edit, setEdit] = useState(() => keptEdit(id) ?? { text: draft.text, shown: draft.text });
  const { text } = edit;
  const old = edit.shown !== draft.text;
  const type = (text: string) => {
    setEdit({ ...edit, text });
    keepEdit(id, { ...edit, text });
  };
  return (
    <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await onSave(edit)) onClose(); }}>
      {old && <p className="problem">The post was changed while you were editing. Copy what you want to keep, choose "Leave it as it was", and edit the new text.</p>}
      <div className="paper"><textarea autoFocus aria-label="The text of the post" value={text} onChange={(e) => type(e.target.value)} /></div>
      <div className="row">
        <button className="button main" disabled={disabled || old || !text.trim()}>Save and check</button>
        <button type="button" className="button" onClick={onClose}>Leave it as it was</button>
        <span className="quiet">{text.trim().length} characters. Only sentences you change are checked again.</span>
      </div>
    </form>
  );
}

interface BarProps {
  draft: Draft;
  picked: number | null;
  disabled: boolean;
  tell: (reply: object) => Promise<unknown>;
  onEdit: () => void;
  onNobody: () => void;
}

function Bar({ draft, picked, disabled, tell, onEdit, onNobody }: BarProps) {
  const { id } = usePostFrame();
  const [ask, setAsk] = useState("");
  const chosen = picked === null ? undefined : draft.claims[picked];
  const at = draft.openings.indexOf(draft.opening);
  const canTurn = draft.openings.length > 1 && at >= 0 && draft.text.startsWith(draft.opening);
  const turn = (by: number) => void tell({ do: "open_with", number: ((at + by + draft.openings.length) % draft.openings.length) + 1 });
  const asked = useRef(false);
  const change = async (event: FormEvent) => {
    event.preventDefault();
    asked.current = true;
    if (!(await tell({ do: "change", ask, claim: chosen ? picked! + 1 : 0 }))) asked.current = false;
  };
  // The request goes away when it was done. If it could not be done, it stays
  useEffect(() => {
    if (asked.current) setAsk("");
    asked.current = false;
  }, [draft.text]);
  return (
    <section className="bar" aria-label="Change the draft">
      {chosen && (
        <p className="about"><span>A change is only for: {chosen.text}</span>
          <button className="link" onClick={onNobody}>Whole post</button></p>
      )}
      <form onSubmit={change}>
        <input aria-label="Ask for a change" placeholder={chosen ? "Ask for a change of this sentence" : "Ask for a change"} maxLength={500} value={ask} onChange={(e) => setAsk(e.target.value)} />
        {ask.trim() && <button className="button main" disabled={disabled}>Change it</button>}
      </form>
      {canTurn && (
        <span className="row" style={{ gap: 0, flexWrap: "nowrap" }}>
          <button className="icon-button" aria-label="Previous opening" disabled={disabled} onClick={() => turn(-1)}><Icon name="left" /></button>
          <span role="status">Opening {at + 1} of {draft.openings.length}</span>
          <button className="icon-button" aria-label="Next opening" disabled={disabled} onClick={() => turn(1)}><Icon name="right" /></button>
        </span>
      )}
      <button className="button" disabled={disabled || !draft.can_undo} onClick={() => void tell({ do: "undo" })}>Undo</button>
      <button className="button" disabled={disabled} onClick={onEdit}>Edit the text</button>
      <Link className="button" to={`/activity/${id}`}>Show what the agent did</Link>
    </section>
  );
}
