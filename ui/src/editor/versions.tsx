/** All versions of a post. Each one can be looked at, and can come back. */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { call, type Claim, type Draft } from "../api";
import { Problem } from "../parts";

const clock = (time: number) => new Date(time * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

interface Props {
  id: string;
  draft: Draft;
  disabled: boolean;
  why: string; // it cannot be used now
  onRestore: (version: number) => void;
  onClose: () => void;
}

export function Versions({ id, draft, disabled, why, onRestore, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [number, setNumber] = useState(draft.version);
  const { data, error } = useQuery({
    queryKey: ["version", id, number, draft.version],
    queryFn: () => call<{ text: string; claims: Claim[] }>("GET", `/posts/${id}/versions/${number}`),
    enabled: number !== draft.version,
  });
  useEffect(() => dialog.current?.showModal(), []);
  const text = number === draft.version ? draft.text : data?.text;
  return (
    <dialog ref={dialog} className="versions" onClose={onClose} aria-label="Versions of this post">
      <div className="stack">
        <h2>Versions of this post</h2>
        <div className="pair">
          <ol className="list" reversed>
            {draft.versions.toReversed().map((v) => (
              <li key={v.number}>
                <button aria-pressed={v.number === number} onClick={() => setNumber(v.number)}>
                  <strong>{v.what}</strong>
                  <span>{v.number === draft.version ? "The text now" : clock(v.created)}{v.parent > 0 && v.parent !== v.number - 1 ? `, made from version ${v.parent}` : ""}</span>
                </button>
              </li>
            ))}
          </ol>
          <div className="look">{text ?? ""}<Problem>{error?.message}</Problem></div>
        </div>
        {why && <p className="small">{why}</p>}
        <div className="row">
          <button className="button main" disabled={disabled || number === draft.version || !data} onClick={() => { onRestore(number); dialog.current?.close(); onClose(); }}>Go back to this one</button>
          <button className="button" onClick={() => { dialog.current?.close(); onClose(); }}>Close</button>
        </div>
      </div>
    </dialog>
  );
}
