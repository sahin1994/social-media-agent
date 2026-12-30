import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { call, useStatus } from "../api";
import { Problem, Title } from "../parts";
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
      <PrivateNames />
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

function PrivateNames() {
  const client = useQueryClient();
  const names = useQuery({ queryKey: ["names"], queryFn: () => call<{ names: string[] }>("GET", "/names") });
  const [text, setText] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const [problem, setProblem] = useState("");
  const saved = names.data?.names.join("\n") ?? "";
  useEffect(() => setSaid(""), [text]);
  const save = async () => {
    try {
      const kept = await call<{ names: string[] }>("PUT", "/names", { names: (text ?? "").split("\n") });
      client.setQueryData(["names"], kept);
      void client.invalidateQueries({ queryKey: ["post"] });
      setText(null);
      setProblem("");
      setTimeout(() => setSaid("Saved"));
    } catch (e) {
      setProblem((e as Error).message);
    }
  };
  return (
    <section className="card stack">
      <h2>Private names</h2>
      <p>Clients, projects or people you never want to mention. A search or a post with one of these names is stopped. The list stays on this computer, and the model does not see it either.</p>
      <Problem>{problem || names.error?.message}</Problem>
      <label className="field">
        <span>One name on each line</span>
        <textarea className="input" rows={4} disabled={!names.data} value={text ?? saved} onChange={(e) => setText(e.target.value)} />
      </label>
      <div className="row">
        <button className="button main" disabled={text === null || text === saved} onClick={() => void save()}>Save names</button>
        <span role="status">{said}</span>
      </div>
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
