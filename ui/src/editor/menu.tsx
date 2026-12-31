/** The small menu at a sentence: what can be done with it, with what fits first. */
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Asked, How } from "../api";

const NAMES: Record<How, string> = {
  source: "Match the source",
  said: "Use what I said",
  view: "Make it my view",
  shorter: "Shorter",
  plainer: "Plainer words",
  ask: "Something else",
};

interface Props {
  ways: How[];
  several: boolean;
  words: string;
  below: number; // the sentence it stands below
  paper: RefObject<HTMLElement | null>;
  disabled: boolean;
  focus: boolean; // opened with the keyboard
  onAsk: (how: How, more?: Partial<Asked>) => void;
  onClose: () => void;
}

export function Menu({ ways, several, words, below, paper, disabled, focus, onAsk, onClose }: Props) {
  const [field, setField] = useState<"" | "view" | "ask">("");
  const [typed, setTyped] = useState("");
  const menu = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const spans = paper.current!.querySelectorAll(`[data-sentence="${below}"]`);
    const end = spans[spans.length - 1]?.getBoundingClientRect().bottom ?? 0;
    menu.current!.style.top = `${end - paper.current!.getBoundingClientRect().top + 10}px`;
    menu.current!.scrollIntoView({ block: "nearest" });
  }, [below, paper, field]);
  useEffect(() => {
    if (focus) menu.current!.querySelector("button")?.focus();
  }, [focus]);

  const about = words ? `Only for: ${words}` : several ? "For the selected sentences" : "";
  return (
    <div
      ref={menu} className="menu" role="group" aria-label={several ? "Change these sentences" : "Change this sentence"}
      onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}
    >
      {about && <p className="about">{about}</p>}
      {disabled && <p className="about" role="status">The agent is still busy. You can ask in a moment.</p>}
      {field ? (
        <form onSubmit={(e) => { e.preventDefault(); onAsk(field, field === "view" ? { why: typed.trim() } : { ask: typed.trim() }); }}>
          <label className="field">
            <span>{field === "view" ? "What makes you think so?" : "What should change?"}</span>
            <input className="input" autoFocus maxLength={500} value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={field === "view" ? "You can leave this empty" : "For example: less dramatic"} />
          </label>
          <div className="row">
            <button className="button main" disabled={disabled || (field === "ask" && !typed.trim())}>Write it</button>
            <button type="button" className="button" onClick={() => { setField(""); setTyped(""); }}>Back</button>
          </div>
        </form>
      ) : (
        <div className="row">
          {ways.map((how) => (
            <button key={how} className="button" disabled={disabled} onClick={() => (how === "view" || how === "ask" ? setField(how) : onAsk(how))}>{NAMES[how]}</button>
          ))}
        </div>
      )}
    </div>
  );
}
