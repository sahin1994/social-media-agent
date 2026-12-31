/** New versions below the sentence they are for. They are never part of the text. */
import { type ReactNode, type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Change, How, Suggestion, Version } from "../api";
import { Icon } from "../icons";
import { count } from "../text";
import type { Desk } from "./desk";
import { oldOf, placeOf } from "./sentences";
import { compare, type Piece } from "./words";

const FITS: Record<How, string> = {
  source: "Fits the source",
  said: "Fits what you said",
  view: "Reads as your view",
  shorter: "Keeps the meaning",
  plainer: "Keeps the meaning",
  ask: "Adds no new claim",
};

export type Pick = [change: number, version: number];

interface Props {
  suggestion: Suggestion;
  desk: Desk;
  paper: RefObject<HTMLElement | null>;
  disabled: boolean;
  focus: boolean; // just asked for in this window
  onUse: (picks: Pick[], sentence: number) => void;
  onDrop: (change?: number) => void;
  onAgain: () => void;
  onClose: () => void; // back to the text, and the card stays
}

const isSingle = (s: Suggestion) => s.request.sentences.length === 1;
const left = (s: Suggestion) => s.changes.flatMap((change, i) => (change.done ? [] : [{ change, i }]));

/** One card below each sentence with new versions, and one for a sentence that is being written. */
export function Cards(props: Props) {
  const { suggestion, desk, paper, disabled, focus, onUse, onDrop, onAgain, onClose } = props;
  const layer = useRef<HTMLDivElement>(null);
  const { id, request } = suggestion;

  const cards = left(suggestion)
    .map(({ change, i }) => ({ i, old: change.old, at: placeOf(desk.marked, change), change }))
    .filter((card) => card.at >= 0);
  const single = isSingle(suggestion);
  const waiting = single && suggestion.changes.length === 0 ? oldOf(request.text, request.sentences[0]!) : undefined;
  const waitingAt = waiting ? placeOf(desk.marked, waiting) : -1;

  // Room is kept in the text, and each card is laid over its room
  useLayoutEffect(() => {
    const place = () => {
      const all = [...(layer.current?.querySelectorAll<HTMLElement>("[data-card]") ?? [])];
      desk.keepRoom(all.map((card) => ({ key: card.dataset.card!, sentence: Number(card.dataset.at), height: card.offsetHeight + 28 })));
      const top = paper.current!.getBoundingClientRect().top;
      for (const card of all) {
        const room = paper.current!.querySelector(`[data-room="${card.dataset.card}"]`);
        if (room) card.style.top = `${room.getBoundingClientRect().top - top + 14}px`;
      }
    };
    place();
    const watch = new ResizeObserver(place);
    for (const element of [paper.current!, ...layer.current!.children]) watch.observe(element);
    return () => watch.disconnect();
  });
  const { keepRoom } = desk;
  const clear = useRef(keepRoom);
  clear.current = keepRoom;
  useEffect(() => () => clear.current([]), []);

  const shown = useRef(""); // a card that comes back while the person types leaves them alone
  useEffect(() => { if (focus && layer.current!.children.length > 0) shown.current = id; });
  const card = (i: number, at: number, old: string, inside: ReactNode) => (
    <Card key={`${id}-${i}`} name={`${id}-${i}`} at={at} old={old} focus={focus && single && shown.current !== id} onClose={onClose}>{inside}</Card>
  );
  return (
    <div ref={layer}>
      {waitingAt >= 0 && card(0, waitingAt, waiting!.old, suggestion.state === "failed" ? (
        <Failed suggestion={suggestion} disabled={disabled} onAgain={onAgain} onDrop={() => onDrop()} />
      ) : (
        <Writing text="Writing three versions" onStop={() => onDrop()} />
      ))}
      {cards.map(({ i, at, old, change }) => card(i, at, old, (
        <Versions
          change={change} how={request.how} problem={single ? suggestion.problem : ""} disabled={disabled}
          onUse={(version) => onUse([[i, version]], at)} onKeep={() => onDrop(i)} onAgain={single ? onAgain : undefined}
        />
      )))}
    </div>
  );
}

function Card({ name, at, old, focus, onClose, children }: { name: string; at: number; old: string; focus: boolean; onClose: () => void; children: ReactNode }) {
  const card = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!focus) return;
    card.current!.focus({ preventScroll: true });
    card.current!.scrollIntoView({ block: "nearest" });
  }, []);
  return (
    <section ref={card} className="version stack" data-card={name} data-at={at} tabIndex={-1} aria-label={`New versions of: ${old}`} onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}>
      {children}
    </section>
  );
}

const Writing = ({ text, onStop }: { text: string; onStop: () => void }) => (
  <div className="row">
    <p role="status" className="result"><Icon name="busy" />{text}</p>
    <button className="button" onClick={onStop}>Stop</button>
  </div>
);

const Failed = ({ suggestion, disabled, onAgain, onDrop }: { suggestion: Suggestion; disabled: boolean; onAgain: () => void; onDrop: () => void }) => (
  <>
    <p role="alert">{suggestion.problem || "Nothing could be written"}</p>
    <div className="row">
      <button className="button main" disabled={disabled} onClick={onAgain}>Try again</button>
      <button className="button" onClick={onDrop}>Close</button>
    </div>
  </>
);

interface VersionsProps {
  change: Change;
  how: How;
  problem: string;
  disabled: boolean;
  onUse: (version: number) => void;
  onKeep: () => void;
  onAgain?: () => void;
}

function Versions({ change, how, problem, disabled, onUse, onKeep, onAgain }: VersionsProps) {
  const [chosen, setChosen] = useState<number | null>(null);
  const { versions, old } = change;
  // The first one is shown until it is known that another one fits better
  const best = versions[0]?.state === "checking" ? 0 : Math.max(0, versions.findIndex((v) => v.state === "fits"));
  const at = Math.min(chosen ?? best, versions.length - 1);
  const version = versions[at]!;
  const words = compare(old, version.text);
  const turn = (by: number) => setChosen((at + by + versions.length) % versions.length);
  return (
    <>
      {version.text ? (
        <div className="words">
          <p className="old"><span className="hidden">Now: </span><Words pieces={words.old} as="del" /></p>
          <p className="new"><span className="hidden">New: </span><Words pieces={words.now} as="ins" /></p>
        </div>
      ) : (
        <p className="new">Take this sentence out</p>
      )}
      <State version={version} how={how} />
      {problem && <p className="small">{problem}</p>}
      <div className="row">
        <button className={`button ${version.state === "fits" ? "main" : ""}`} disabled={disabled} onClick={() => onUse(at)}>Use this</button>
        <button className="button" onClick={onKeep}>Keep mine</button>
        {onAgain && <button className="button" disabled={disabled} onClick={onAgain}>Try again</button>}
        {versions.length > 1 && (
          <span className="turn">
            <button className="icon-button" aria-label="Previous version" onClick={() => turn(-1)}><Icon name="left" /></button>
            <span role="status">{at + 1} of {versions.length}</span>
            <button className="icon-button" aria-label="Next version" onClick={() => turn(1)}><Icon name="right" /></button>
          </span>
        )}
      </div>
    </>
  );
}

const STATES = {
  checking: { color: "checking", icon: "busy", name: "Checking" },
  fits: { color: "supported", icon: "check", name: "" },
  look: { color: "wrong", icon: "question", name: "Look at this one" },
  unsure: { color: "unsure", icon: "minus", name: "Couldn't check" },
} as const;

function State({ version, how }: { version: Version; how: How }) {
  const { color, icon, name } = STATES[version.state];
  return (
    <p className={`state on-color ${color}`} role="status">
      <span className="result"><Icon name={icon} size={17} /><span>{name || FITS[how]}</span></span>
      {version.reason && <span>{version.reason}</span>}
    </p>
  );
}

const Words = ({ pieces, as: As }: { pieces: Piece[]; as: "ins" | "del" }) =>
  pieces.map((piece, i) => (piece.other ? <As key={i}>{piece.text}</As> : <span key={i}>{piece.text}</span>));

/** Above the text: what concerns several sentences, or a sentence that is not there any more. */
export function Strip({ suggestion, desk, disabled, onUse, onDrop, onAgain }: Omit<Props, "paper" | "focus" | "onClose">) {
  const single = isSingle(suggestion);
  const open = left(suggestion);
  const lost = open.filter(({ change }) => placeOf(desk.marked, change) < 0);
  if (suggestion.changes.length === 0) {
    if (single && placeOf(desk.marked, oldOf(suggestion.request.text, suggestion.request.sentences[0]!)) >= 0) return null; // it has a card
    return (
      <section className="strip" aria-label="New versions">
        {suggestion.state === "failed"
          ? <Failed suggestion={suggestion} disabled={disabled} onAgain={onAgain} onDrop={() => onDrop()} />
          : <Writing text={single ? "Writing three versions" : "Reading the text and writing changes"} onStop={() => onDrop()} />}
      </section>
    );
  }
  if (single) {
    if (lost.length === 0) return null;
    return (
      <section className="strip" aria-label="New versions">
        <p>You changed this sentence, so its new versions do not fit any more.</p>
        <button className="button" onClick={() => onDrop()}>Throw them away</button>
      </section>
    );
  }
  const fit = open.flatMap(({ change, i }) => {
    const version = change.versions.findIndex((v) => v.state === "fits");
    return version >= 0 && !lost.some((l) => l.i === i) ? [[i, version] satisfies Pick] : [];
  });
  const checking = suggestion.state === "checking";
  return (
    <section className="strip" aria-label="New versions">
      <p role="status">
        {checking ? "Checking the changes. " : ""}{count(open.length - lost.length, "change")} below the sentences.
        {lost.length > 0 && ` ${count(lost.length, "more was", "more were")} for a sentence you have changed.`}
        {suggestion.problem && ` ${suggestion.problem}`}
      </p>
      <div className="row">
        {fit.length > 0 && !checking && <button className="button main" disabled={disabled} onClick={() => onUse(fit, 0)}>Use the {fit.length} that {fit.length === 1 ? "fits" : "fit"}</button>}
        <button className="button" onClick={() => onDrop()}>Keep all of mine</button>
      </div>
    </section>
  );
}
