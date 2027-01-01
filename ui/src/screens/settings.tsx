import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import { call, type Kind, type Place, useProfile, useStatus } from "../api";
import { Icon } from "../icons";
import { Problem, Title } from "../parts";
import { KINDS, placeName } from "../places";
import { showTheme, type Theme, theme } from "../theme";

export function SearchSwitch() {
  const { data: status } = useStatus();
  const client = useQueryClient();
  const [problem, setProblem] = useState("");
  const turn = async (on: boolean) => {
    try {
      await call("POST", "/search", { on });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    void client.invalidateQueries({ queryKey: ["status"] });
  };
  if (!status) return null;
  const { on, busy } = status.search;
  return (
    <div className="stack">
      <Problem>{problem || status.search.problem}</Problem>
      <div className="row">
        <button type="button" className="button" disabled={busy} onClick={() => void turn(!on)}>{busy ? "Please wait" : on ? "Turn off web search" : "Turn on web search"}</button>
        <span className="small quiet" role="status">{busy ? "The first time, Docker downloads about 400 MB." : on ? "It is on." : "It needs Docker."}</span>
      </div>
    </div>
  );
}

export function Settings() {
  const { data: status, error, refetch } = useStatus();
  return (
    <div className="width narrow stack">
      <Title>Settings</Title>
      <Problem>{error?.message}</Problem>
      {status && (
        <section className="card stack">
          <h2>The model</h2>
          {status.model.problem ? (
            <>
              <p className="problem">{status.model.problem}.</p>
              <p>{status.model.problem.includes("installed") ? <>Run <code>ollama pull {status.model.name}</code> in a terminal, then check again.</> : <>Start the Ollama app. If you do not have it, get it from <a href="https://ollama.com/download" target="_blank" rel="noreferrer">ollama.com</a>.</>}</p>
              <div><button className="button" onClick={() => void refetch()}>Check again</button></div>
            </>
          ) : (
            <p><b>{status.model.name}</b> is ready. It runs on this computer, so no company reads along while it writes.</p>
          )}
          {!status.model.tested && <p>This model has not passed the claim test, so "Supported" is shown as "Looks supported, read the quote".</p>}
          {status.memory_gb < 16 && <p>This computer has {status.memory_gb} GB of memory. The model needs about 16 GB, so it may be very slow.</p>}
        </section>
      )}
      <section className="card stack">
        <h2>Web search</h2>
        <p>Searches go from this computer to Google and Yahoo. They hold words from your idea, and a sentence of the draft if it has no source yet. Without web search you can still give pages to read.</p>
        {status?.search.engines.includes("Tavily") && <p>Tavily is used with your own key, also when this is off.</p>}
        <SearchSwitch />
      </section>
      <Places />
      <Look />
      {status && (
        <section className="card stack">
          <h2>Your data</h2>
          <p>Everything is in <code style={{ overflowWrap: "anywhere" }}>{status.folder}</code>. Delete a post in the list of posts, and all its records go with it.</p>
        </section>
      )}
    </div>
  );
}

/** Good places to begin with. Others can be typed. */
const IDEAS: [name: string, place: Place][] = [
  ["arXiv: AI (cs.AI)", { kind: "papers", where: "cs.AI" }],
  ["arXiv: language (cs.CL)", { kind: "papers", where: "cs.CL" }],
  ["arXiv: machine learning (cs.LG)", { kind: "papers", where: "cs.LG" }],
  ["Hugging Face daily papers", { kind: "papers", where: "daily" }],
  ["Hugging Face blog", { kind: "news", where: "https://huggingface.co/blog/feed.xml" }],
  ["GitHub blog", { kind: "news", where: "https://github.blog/feed/" }],
];

const TYPED: Record<Kind, [name: string, hint: string]> = {
  news: ["A blog or news site", "https://example.com/blog"],
  papers: ["A subject on arXiv", "cs.AI"],
  repo: ["Your repo on GitHub", "owner/name"],
  folder: ["A folder with your notes", "/Users/you/notes"],
};

const isSame = (a: Place, b: Place) => a.kind === b.kind && a.where.toLowerCase() === b.where.toLowerCase();

function Places() {
  const { profile, save, problem, busy } = useProfile();
  const [kind, setKind] = useState<Kind>("news");
  const [where, setWhere] = useState("");
  const { hash } = useLocation();
  const section = useRef<HTMLElement>(null);
  const isLoaded = profile !== undefined;
  useEffect(() => {
    if (isLoaded && hash === "#places") section.current?.scrollIntoView();
  }, [isLoaded, hash]);
  const places = profile?.places ?? [];
  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (where.trim() && (await save({ places: [...places, { kind, where: where.trim() }] }))) setWhere("");
  };
  const ideas = IDEAS.filter(([, place]) => !places.some((p) => isSame(p, place)));
  return (
    <section className="card stack" id="places" ref={section}>
      <div>
        <h2>Places it reads for topics</h2>
        <p>The agent opens these once a day when you look at Today. It asks only for what is new there, and tells them nothing about you or your topics. A folder is read on this computer only.</p>
      </div>
      <Problem>{problem}</Problem>
      {places.length > 0 && (
        <ul className="lines">
          {places.map((place) => (
            <li key={place.kind + place.where}>
              <span>{placeName(place)}<span className="small quiet" style={{ display: "block" }}>{KINDS[place.kind]}</span></span>
              <button className="icon-button" aria-label={`Remove ${placeName(place)}`} disabled={busy} onClick={() => void save({ places: places.filter((p) => p !== place) })}><Icon name="cross" size={16} /></button>
            </li>
          ))}
        </ul>
      )}
      {profile && ideas.length > 0 && (
        <div className="row">
          {ideas.map(([name, place]) => (
            <button key={name} className="button" aria-label={`Add ${name}`} disabled={busy} onClick={() => void save({ places: [...places, place] })}><Icon name="plus" size={15} />{name}</button>
          ))}
        </div>
      )}
      <form className="place" onSubmit={add}>
        <label className="field"><span>Kind of place</span>
          <select className="input" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
            {(Object.keys(TYPED) as Kind[]).map((k) => <option key={k} value={k}>{TYPED[k][0]}</option>)}
          </select>
        </label>
        <label className="field"><span>Where it is</span>
          <input className="input" value={where} placeholder={TYPED[kind][1]} onChange={(e) => setWhere(e.target.value)} />
        </label>
        <button className="button" disabled={busy || !where.trim()}>Add</button>
      </form>
    </section>
  );
}

function Look() {
  const [chosen, setChosen] = useState<Theme>(theme);
  const looks = [["auto", "Like the computer"], ["light", "Light"], ["night", "Night"]] as const;
  return (
    <section className="card">
      <fieldset style={{ margin: 0, padding: 0, border: 0 }}>
        <legend style={{ padding: 0 }}><h2>Look</h2></legend>
        {looks.map(([value, name]) => (
          <label className="choice" key={value}>
            <input type="radio" name="theme" checked={chosen === value} onChange={() => { setChosen(value); showTheme(value); }} />
            {name}
          </label>
        ))}
      </fieldset>
    </section>
  );
}
