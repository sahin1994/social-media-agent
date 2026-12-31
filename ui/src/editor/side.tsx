/** Next to the text: what was found for the sentence with the cursor, and what is still open. */
import { useState } from "react";
import type { Claim, Draft, Reply } from "../api";
import { Icon } from "../icons";
import { colorOf } from "./paint";

const ICONS = { supported: "check", wrong: "cross", missing: "question", unsure: "minus", yours: "pen", checking: "busy", changed: "pen", plain: "minus" } as const;
const SETTLED = { source: "The source's words", guess: "Your view", checked: "You checked it yourself" };

const iconOf = (claim: Claim | undefined) => ICONS[colorOf(claim) as keyof typeof ICONS];

interface Props {
  draft: Draft;
  sentence: string;
  number: number; // of the claim, -1 if the sentence was changed, or if there is none
  tested: boolean;
  disabled: boolean;
  tell: (reply: Reply) => void;
  onGo: (claim: number) => void;
}

export function Side({ draft, sentence, number, tested, disabled, tell, onGo }: Props) {
  const claim = draft.claims[number];
  const others = draft.open.map((n) => n - 1).filter((n) => n !== number);
  return (
    <>
      <section className={`note on-color ${sentence ? colorOf(claim) : "plain"}`} aria-label="The sentence you are in">
        {!sentence ? <p>Click a sentence to see where it comes from, or to change it.</p>
          : claim && claim.kind !== "other" ? <Finding key={claim.before + claim.text} claim={claim} number={number + 1} titles={draft.titles} tested={tested} disabled={disabled} tell={tell} />
          : claim ? <p>There is nothing to check in this sentence.</p>
          : <><p className="result"><Icon name="pen" size={17} />Not checked yet</p><p>This sentence is new or was changed.</p></>}
      </section>
      {others.length > 0 && (
        <section aria-label="Still open">
          <h2>Still open</h2>
          <ul className="open">
            {others.map((n) => (
              <li key={n}>
                <button className={`on-color ${colorOf(draft.claims[n])}`} onClick={() => onGo(n)}>
                  <span className="result"><Icon name={iconOf(draft.claims[n])} size={17} />{draft.claims[n]!.result}</span>
                  <span className="sentence">{draft.claims[n]!.text}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

interface FindingProps {
  claim: Claim;
  number: number;
  titles: Record<string, string>;
  tested: boolean;
  disabled: boolean;
  tell: (reply: Reply) => void;
}

function Finding({ claim, number, titles, tested, disabled, tell }: FindingProps) {
  const unsettled = !claim.settled && claim.result !== null && claim.result !== "Supported" && claim.result !== "Your words";
  const word = claim.result === "Supported" && !tested && !claim.settled ? "Looks supported, read the quote" : (claim.result ?? "Checking");
  return (
    <>
      <div role="status">
        <p className="result"><Icon name={iconOf(claim)} size={17} /><span>{word}</span></p>
        {claim.settled ? <p>{SETTLED[claim.settled]}{claim.note ? `: ${claim.note}` : ""}</p> : claim.reason && <p>{claim.reason}</p>}
      </div>
      {claim.quotes.slice(0, 4).map((q, i) => (
        <figure key={i}>
          <blockquote>{q.text}</blockquote>
          <figcaption><cite>{q.source_id === "you" ? "What you said" : titles[q.source_id]}{q.page && q.source_id !== "you" ? `, page ${q.page}` : ""}</cite></figcaption>
        </figure>
      ))}
      {unsettled && <Settle claim={claim} number={number} disabled={disabled} tell={tell} />}
    </>
  );
}

function Settle({ claim, number, disabled, tell }: Omit<FindingProps, "titles" | "tested">) {
  const [proving, setProving] = useState(false);
  const [note, setNote] = useState("");
  const settle = (how: string, more = {}) => tell({ do: "settle", claim: number, how, ...more });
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
      {claim.result === "Couldn't check" && <button className="button main" disabled={disabled} onClick={() => tell({ do: "check_again" })}>Check again</button>}
      {claim.kind === "own"
        ? <button className="button" disabled={disabled} onClick={() => settle("checked")}>It is true</button>
        : <button className="button" disabled={disabled} onClick={() => setProving(true)}>I checked this myself</button>}
      <button className="button" disabled={disabled} onClick={() => settle("remove")}>Remove it</button>
    </div>
  );
}
