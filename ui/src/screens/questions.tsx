import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router";
import { call } from "../api";
import { Title } from "../parts";
import { AgentNow, PostHeader, usePostFrame } from "./post";
import { Sources } from "./research";

export function Questions() {
  const { post } = usePostFrame();
  return post.questions.length > 0 ? <Form /> : <Navigate to="../research" relative="path" replace />;
}

function Form() {
  const { id, post, act, busy } = usePostFrame();
  const go = useNavigate();
  const [answers, setAnswers] = useState(() => post.questions.map((_, i) => post.kept_answers[i] ?? ""));
  const typed = useRef(false);
  const given = post.answers.length > 0 || post.post !== null;
  const done = answers.filter((a) => a.trim()).length;

  // Kept while typing, so a closed window loses nothing
  useEffect(() => {
    if (!typed.current) return;
    const timer = setTimeout(() => void call("PUT", `/posts/${id}/answers`, { answers }).catch(() => {}), 400);
    return () => clearTimeout(timer);
  }, [id, answers]);

  const write = async () => {
    typed.current = false; // the answers go into the post itself now
    if (await act("reply", { answers })) void go(`/posts/${id}/draft`);
  };

  if (given) {
    return (
      <>
        <PostHeader />
        <div className="width stack">
          <Title>What you said</Title>
          <div className="columns" style={{ marginTop: 0 }}>
            <div className="stack">
              {post.answers.map((answer) => <p key={answer} className="card said" style={{ fontSize: 19 }}>{answer}</p>)}
              {post.answers.length === 0 && <p className="card">You skipped all questions, so the draft does not say "I".</p>}
            </div>
            <Sources />
          </div>
        </div>
      </>
    );
  }
  return (
    <>
      <PostHeader>
        <span className="quiet" role="status">{done} of {answers.length} answered</span>
        <button className="button main" disabled={busy || post.wants !== "answers"} onClick={() => void write()}>Write the draft</button>
      </PostHeader>
      <div className="width stack">
        <div>
          <Title>What do you think about it?</Title>
          <p className="lead">The post is built from your answers. Rough notes are fine, and you can skip any question.</p>
        </div>
        <AgentNow />
        <div className="columns" style={{ marginTop: 0 }}>
          <div className="stack">
            {post.questions.map((question, i) => (
              <div className="question" key={question}>
                <label htmlFor={`answer-${i}`}>{question}</label>
                <textarea
                  id={`answer-${i}`} className="input" rows={3} maxLength={3000} value={answers[i] ?? ""}
                  onChange={(e) => {
                    typed.current = true;
                    setAnswers(answers.map((a, n) => (n === i ? e.target.value : a)));
                  }}
                />
              </div>
            ))}
            <div className="only-narrow">
              <button className="button main wide" disabled={busy || post.wants !== "answers"} onClick={() => void write()}>Write the draft</button>
            </div>
          </div>
          <div className="stack">
            <Sources />
            {post.wants === "answers" && <AddSource />}
          </div>
        </div>
      </div>
    </>
  );
}

function AddSource() {
  const { act, busy } = usePostFrame();
  const [link, setLink] = useState("");
  const add = async (event: FormEvent) => {
    event.preventDefault();
    if (await act("reply", { links: [link.trim()] })) setLink("");
  };
  return (
    <form className="card stack" onSubmit={add}>
      <label className="field">
        <span>Something missing?</span>
        <input className="input" type="url" required placeholder="https://" value={link} onChange={(e) => setLink(e.target.value)} />
      </label>
      <button className="button" disabled={busy}>Add a source</button>
      <p className="small quiet">If a page is only for members, the agent cannot read it. <Link to="/settings">What the agent may do</Link></p>
    </form>
  );
}
