/** Pieces that several screens share. */
import { Component, type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { call, type Doing, type Step } from "./api";
import { Icon } from "./icons";
import { NAME } from "./name";
import { seconds } from "./text";

export function Title({ children }: { children: string }) {
  useEffect(() => {
    document.title = `${children} | ${NAME}`;
  }, [children]);
  return <h1>{children}</h1>;
}

/** A mistake in one screen must not leave an empty window. */
export class Guard extends Component<{ children: ReactNode }, { problem: string }> {
  state = { problem: "" };
  static getDerivedStateFromError = (error: unknown) => ({ problem: String(error) });
  render() {
    if (!this.state.problem) return this.props.children;
    return (
      <div className="width stack">
        <Title>This screen could not be shown</Title>
        <p>Nothing is lost, everything is saved in the app. Load the page again, or open another screen.</p>
        <p className="small quiet">{this.state.problem}</p>
        <div><button className="button main" onClick={() => location.reload()}>Load again</button></div>
      </div>
    );
  }
}

export const Problem = ({ children }: { children: ReactNode }) =>
  children ? <p className="problem" role="alert">{children}</p> : null;

/** Asks again every second, for times that go on. */
function useClock(on: boolean): number {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!on) return;
    setNow(Date.now() / 1000);
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, [on]);
  return now;
}

interface NowProps {
  id: string;
  doing: Doing;
  note: string;
  steps: Step[] | undefined;
  onCarryOn: () => void;
  link?: ReactNode;
  isSearch?: boolean; // for topics, and not for a post
}

/** What the agent is doing, with pause and stop. Shows nothing while the person has the turn. */
export function Now({ id, doing, note, steps, onCarryOn, link, isSearch = false }: NowProps) {
  const now = useClock(doing === "running");
  const [asked, setAsked] = useState("");
  const [problem, setProblem] = useState("");
  useEffect(() => {
    setAsked("");
    setProblem("");
  }, [doing]);

  if (doing === "waiting") return null;
  if (doing !== "running") {
    return (
      <section className="now calm" aria-label="Agent">
        <div role="status">
          <strong>{doing === "stopped" ? "The agent has stopped" : isSearch ? "The search is done" : "This post could not be written"}</strong>
          <p>{note || (isSearch && doing === "done" ? "What it found is on Today." : "Everything up to here is saved.")}</p>
        </div>
        <div className="row">
          {link}
          {doing === "stopped" && <button className="button" onClick={onCarryOn}>Carry on from here</button>}
          {doing === "done" && !isSearch && <Link className="button" to="/new">Start a new post</Link>}
        </div>
      </section>
    );
  }
  const step = steps?.findLast((s) => s.ended === null);
  const tell = async (what: "pause" | "stop") => {
    setAsked(what);
    try {
      await call("POST", `/posts/${id}/${what}`);
    } catch (e) {
      setAsked("");
      setProblem((e as Error).message);
    }
  };
  return (
    <section className="now" aria-label="Agent">
      <div>
        <strong role="status">{step?.name ?? "Starting"}</strong>
        <p>
          {step ? `Step ${step.number}, ${seconds(Math.max(0, Math.round(now - step.started)))} so far. ` : ""}
          {asked === "pause" && "It will pause after this step."}
          {asked === "stop" && "Stopping now."}
          {problem}
        </p>
      </div>
      <div className="row">
        {link}
        <button className="button" disabled={asked !== ""} onClick={() => tell("pause")}>Pause</button>
        <button className="button" disabled={asked === "stop"} onClick={() => tell("stop")}>Stop</button>
      </div>
    </section>
  );
}

/** Asks before something that cannot be undone. */
export function Confirm({ text, yes, onYes, onClose }: { text: ReactNode; yes: string; onYes: () => void; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => dialog.current?.showModal(), []);
  return (
    <dialog ref={dialog} onClose={onClose} aria-label={yes}>
      <div className="stack">
        <div>{text}</div>
        <div className="row">
          <button className="button main" onClick={() => { onYes(); onClose(); }}>{yes}</button>
          <button className="button" onClick={onClose}>Keep it</button>
        </div>
      </div>
    </dialog>
  );
}

export function StepIcon({ step }: { step: Step }) {
  if (step.ended === null) return <span className="dot missing"><Icon name="busy" size={15} /></span>;
  if (step.error) return <span className="dot wrong"><Icon name="cross" size={15} /></span>;
  if (step.kind === "waiting for you") return <span className="dot yours"><Icon name="pen" size={15} /></span>;
  return <span className="dot supported"><Icon name="check" size={15} /></span>;
}
