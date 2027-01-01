/** What the person told the agent about themselves. Everything here is typed by the person. */
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { type OldPost, type Profile, useProfile } from "../api";
import { Icon } from "../icons";
import { Confirm, Problem, Title } from "../parts";
import { count, dayOf } from "../text";

const MAX_VOICE = 3;
const FIRST = 6; // old posts shown before "Show all"

export function Voice() {
  const { profile, save, problem, busy } = useProfile();
  return (
    <div className="width">
      <Title>How you write</Title>
      <p className="lead">The agent learns this only from what you put here, and it stays on this computer.</p>
      <div style={{ marginTop: 14 }}><Problem>{problem}</Problem></div>
      {profile && (
        <div className="columns">
          <div className="stack">
            <OldPosts posts={profile.posts} save={save} busy={busy} />
            <Lines title="Rules" name="rule" items={profile.rules} busy={busy} onSave={(rules) => save({ rules })}>
              Each draft should follow these, for example "End with a question" or "No hashtags".
            </Lines>
          </div>
          <div className="stack">
            <Lines title="Topics you write about" name="topic" color="supported" items={profile.topics} busy={busy} onSave={(topics) => save({ topics })}>
              Used to choose what appears on Today.
            </Lines>
            <Lines title="Never mention" name="name" color="wrong" items={profile.never_mention} busy={busy} onSave={(never_mention) => save({ never_mention })}>
              Clients, projects or people. A search or a post with one of these names is stopped. The model does not see the list either.
            </Lines>
          </div>
        </div>
      )}
    </div>
  );
}

interface LinesProps {
  title: string;
  name: string;
  items: string[];
  busy: boolean;
  onSave: (items: string[]) => Promise<boolean>;
  children: ReactNode;
  color?: "supported" | "wrong";
}

/** A short list that is saved with every change. */
function Lines({ title, name, items, busy, onSave, children, color }: LinesProps) {
  const [line, setLine] = useState("");
  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (line.trim() && (await onSave([...items, line.trim()]))) setLine("");
  };
  return (
    <section className={color ? `lines on-color ${color}` : "lines card"}>
      <h2>{title}</h2>
      <p className="small">{children}</p>
      <ul>
        {items.map((item) => (
          <li key={item}>
            <span>{item}</span>
            <button className="icon-button" aria-label={`Remove ${item}`} disabled={busy} onClick={() => void onSave(items.filter((i) => i !== item))}><Icon name="cross" size={16} /></button>
          </li>
        ))}
      </ul>
      <form onSubmit={add}>
        <input className="input" aria-label={`Add a ${name}`} placeholder={`Add a ${name}`} value={line} onChange={(e) => setLine(e.target.value)} />
        <button className="button" disabled={busy || !line.trim()}>Add</button>
      </form>
    </section>
  );
}

function OldPosts({ posts, save, busy }: { posts: OldPost[]; save: (changes: Partial<Profile>) => Promise<boolean>; busy: boolean }) {
  const [all, setAll] = useState(false);
  const [leaving, setLeaving] = useState<OldPost | null>(null);
  const chosen = posts.filter((p) => p.voice).length;
  const shown = posts.filter((p, i) => all || i < FIRST || p.voice);
  const turn = (post: OldPost) => void save({ posts: posts.map((p) => (p === post ? { ...p, voice: !p.voice } : p)) });
  return (
    <section className="card stack">
      <div>
        <h2>Posts you wrote</h2>
        <p>Tick up to three that sound most like you. A draft takes their tone, and never their sentences. All of them are used to warn you when you write about the same thing twice.</p>
      </div>
      {posts.length > 0 && (
        <>
          <p className="small quiet" role="status">{chosen} of {MAX_VOICE} chosen to sound like</p>
          <ul className="old">{shown.map((post) => <li key={post.text}><Old post={post} full={!post.voice && chosen >= MAX_VOICE} busy={busy} onTurn={() => turn(post)} onRemove={() => setLeaving(post)} /></li>)}</ul>
          {shown.length < posts.length && <div><button className="link" onClick={() => setAll(true)}>Show all {count(posts.length, "post")}</button></div>}
        </>
      )}
      <NewPost onAdd={(post) => save({ posts: [post, ...posts] })} busy={busy} />
      {leaving && (
        <Confirm
          text={<>Take <b>{firstLine(leaving)}</b> out of this list? Nothing changes where you published it.</>}
          yes="Take it out" onYes={() => void save({ posts: posts.filter((p) => p !== leaving) })} onClose={() => setLeaving(null)}
        />
      )}
    </section>
  );
}

const firstLine = (post: OldPost) => post.text.split("\n")[0]!.slice(0, 140);

function Old({ post, full, busy, onTurn, onRemove }: { post: OldPost; full: boolean; busy: boolean; onTurn: () => void; onRemove: () => void }) {
  const id = useId();
  return (
    <>
      <input id={id} type="checkbox" checked={post.voice} disabled={full || busy} onChange={onTurn} />
      <div>
        <label htmlFor={id} className="said">{firstLine(post)}</label>
        <details>
          <summary className="small">{post.day ? `Read it, ${dayOf(post.day)}` : "Read it"}</summary>
          <div className="box said" style={{ whiteSpace: "pre-line" }}>{post.text}</div>
        </details>
      </div>
      <button className="icon-button" aria-label={`Take out "${firstLine(post)}"`} disabled={busy} onClick={onRemove}><Icon name="bin" /></button>
    </>
  );
}

function NewPost({ onAdd, busy }: { onAdd: (post: OldPost) => Promise<boolean>; busy: boolean }) {
  const [text, setText] = useState("");
  const [day, setDay] = useState("");
  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (await onAdd({ text, day, voice: false })) {
      setText("");
      setDay("");
    }
  };
  return (
    <details className="add">
      <summary>Add a post you wrote</summary>
      <form className="stack" onSubmit={add}>
        <label className="field"><span>The text</span><textarea className="input" rows={5} maxLength={10000} value={text} onChange={(e) => setText(e.target.value)} /></label>
        <label className="field" style={{ maxWidth: 220 }}><span>The day, if you know it</span><input className="input" type="date" value={day} onChange={(e) => setDay(e.target.value)} /></label>
        <div><button className="button main" disabled={busy || !text.trim()}>Add the post</button></div>
      </form>
    </details>
  );
}
