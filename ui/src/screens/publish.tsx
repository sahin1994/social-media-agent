import { useState } from "react";
import { Link, Navigate } from "react-router";
import type { Draft } from "../api";
import { Icon } from "../icons";
import { Title } from "../parts";
import { copyText } from "../copy";
import { isUnsaved } from "../editor/typing";
import { count, day } from "../text";
import { AgentNow, PostHeader, usePostFrame } from "./post";

const PLACES = [
  { where: "end", name: "At the end of the post", about: "Readers see at once where the facts come from." },
  { where: "comment", name: "In the first comment", about: "You copy them separately." },
  { where: "none", name: "Leave them out", about: "They stay saved here, if someone asks." },
] as const;

export function Publish() {
  const { post } = usePostFrame();
  return post.post ? <LastLook draft={post.post} /> : <Navigate to="../draft" relative="path" replace />;
}

function LastLook({ draft }: { draft: Draft }) {
  const { post, act, busy } = usePostFrame();
  const [copied, setCopied] = useState("");
  const yourTurn = post.wants === "review" && !busy;
  const published = post.run.state === "published";
  const unsaved = !published && isUnsaved(post.run.id, draft);
  const tell = (reply: object) => act("reply", { ...reply, shown: draft.text });

  const copy = async (text: string, what: string) => {
    setCopied((await copyText(text)) ? what : "failed");
  };

  return (
    <>
      <PostHeader />
      <div className="width stack">
        <Title>{published ? "This post is published" : "Last look before it goes out"}</Title>
        <AgentNow />
        <div className="columns" style={{ marginTop: 0 }}>
          <Preview text={draft.final} />
          <section className="card stack">
            <h2>Checks</h2>
            <Checks draft={draft} />
            {draft.sources.length > 0 && !published && (
              <fieldset style={{ margin: 0, padding: 0, border: 0 }}>
                <legend style={{ padding: 0 }}><h2>Where the sources stand</h2></legend>
                {PLACES.map(({ where, name, about }) => (
                  <label className="choice" key={where}>
                    <input type="radio" name="cite" checked={draft.cite === where} disabled={!yourTurn} onChange={() => { setCopied(""); void tell({ do: "cite", where }); }} />
                    <span>{name}<span className="small quiet" style={{ display: "block" }}>{about}</span></span>
                  </label>
                ))}
              </fieldset>
            )}
            {unsaved && <p className="problem">You typed something that is not checked yet. <Link to="../draft" relative="path">Check it or throw it away</Link> first.</p>}
            {!draft.approved && (
              <>
                {draft.why_not.length > 0 && <p><Link to="../draft" relative="path">Go back to the draft</Link> to settle what is open.</p>}
                <button className="button main wide" disabled={!yourTurn || draft.why_not.length > 0 || unsaved} onClick={() => { setCopied(""); void tell({ do: "approve" }); }}>Approve this text</button>
                <p className="small quiet">Approving publishes nothing. It holds this exact text, and any change asks you again.</p>
              </>
            )}
            {draft.approved && (
              <>
                {draft.names.length > 0 && <p className="problem">A name you added to your private list since then is in this text: {draft.names.join(", ")}</p>}
                <button className="button main wide" disabled={draft.names.length > 0 || unsaved} onClick={() => void copy(draft.final, "post")}>Copy the post</button>
                {draft.comment && <button className="button wide" disabled={draft.names.length > 0 || unsaved} onClick={() => void copy(draft.comment, "comment")}>Copy the sources for the comment</button>}
                <p role="status">
                  {copied === "post" && <>Copied. <a href="https://www.linkedin.com/feed/?shareActive=true" target="_blank" rel="noreferrer">Open LinkedIn</a> and paste it.</>}
                  {copied === "comment" && "Copied. Paste it as the first comment."}
                  {copied === "failed" && "The browser did not allow copying. Select the text on the left and copy it by hand."}
                </p>
                {published ? <p className="tag supported">You posted it</p> : <button className="button wide" onClick={() => void act("published")}>I posted it</button>}
              </>
            )}
            <p className="small quiet">Started on {day(post.run.created)}.</p>
          </section>
        </div>
      </div>
    </>
  );
}

function Preview({ text }: { text: string }) {
  const [wide, setWide] = useState(false);
  const [open, setOpen] = useState(true); // all of it, because it is the last look
  return (
    <section className="stage" aria-label="Preview">
      <div className="tabs">
        <button aria-pressed={!wide} onClick={() => setWide(false)}>Phone</button>
        <button aria-pressed={wide} onClick={() => setWide(true)}>Desktop</button>
      </div>
      <div className={`feed ${wide ? "desktop" : ""}`}>
        <div className="row"><span className="face"><Icon name="pen" /></span><strong>You</strong></div>
        <div className={`text ${open ? "" : "fold"}`}>{text}</div>
        <button aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Show only the first lines" : "...see more"}</button>
      </div>
      <p className="small">Readers see only the first lines until they choose "see more".</p>
    </section>
  );
}

function Checks({ draft }: { draft: Draft }) {
  const claims = draft.claims.filter((c) => c.kind !== "other");
  const n = (test: (c: (typeof claims)[number]) => boolean) => claims.filter(test).length;
  const parts = [
    [n((c) => c.result === "Supported"), "with a source"],
    [n((c) => c.result === "Your words" && c.settled !== "guess"), "in your words"],
    [n((c) => c.settled === "guess"), "as your view"],
    [n((c) => c.settled === "checked"), "checked by you"],
  ].filter(([many]) => many);
  const rows = [
    draft.open.length > 0
      ? { ok: false, name: `${count(draft.open.length, "claim")} still open`, about: "Settle them in the draft." }
      : { ok: true, name: "Every claim is settled", about: parts.map((p) => p.join(" ")).join(", ") || "There is nothing to check in this text." },
    draft.names.length > 0
      ? { ok: false, name: "A private name was found", about: `In the text or its sources: ${draft.names.join(", ")}` }
      : { ok: true, name: "No private names found", about: "Checked in the text and in the sources that are shown." },
  ];
  return (
    <ul className="checks">
      {rows.map(({ ok, name, about }) => (
        <li key={name}>
          <span className={`dot ${ok ? "supported" : "wrong"}`}><Icon name={ok ? "check" : "cross"} size={16} /></span>
          <div><h3>{name}</h3><p className="small quiet">{about}</p></div>
        </li>
      ))}
    </ul>
  );
}
