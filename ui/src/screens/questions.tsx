import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router";
import { call, type Post } from "../api";
import { Problem, Title } from "../parts";
import { AgentNow, PostHeader, usePostFrame } from "./post";
import { Sources } from "./research";

export function Questions() {
  const { post } = usePostFrame();
  return post.questions.length > 0 ? <Form /> : <Navigate to="../research" relative="path" replace />;
}

function Form() {
  const { id, post, act, busy } = usePostFrame();
  const go = useNavigate();
  const { answers, type, problem, given: sent } = useAnswers(id, post);
  const given = post.answers.length > 0 || post.post !== null;
  const done = answers.filter((a) => a.trim()).length;

  const write = async () => {
    if (!(await act("reply", { answers }))) return;
    sent();
    void go(`/posts/${id}/draft`);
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
        <Problem>{problem && `Your answers are not saved yet. ${problem}`}</Problem>
        <div className="columns" style={{ marginTop: 0 }}>
          <div className="stack">
            {post.questions.map((question, i) => (
              <div className="question" key={question}>
                <label htmlFor={`answer-${i}`}>{question}</label>
                <textarea
                  id={`answer-${i}`} className="input" rows={3} maxLength={3000} value={answers[i] ?? ""}
                  onChange={(e) => type(i, e.target.value)}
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

/** What the person types. It is saved after a short rest, and at once when the screen is left. */
function useAnswers(id: string, post: Post) {
  const client = useQueryClient();
  const saved = () => post.questions.map((_, i) => post.kept_answers[i] ?? "");
  const [answers, setAnswers] = useState(saved);
  const [problem, setProblem] = useState("");
  const typed = useRef(false);
  const unsaved = useRef<string[] | null>(null);

  const save = async () => {
    const answers = unsaved.current;
    if (!answers) return;
    unsaved.current = null;
    // The next visit begins with what is known here, so it has to know this too
    client.setQueryData<Post>(["post", id], (old) => old && { ...old, kept_answers: answers });
    try {
      await call("PUT", `/posts/${id}/answers`, { answers });
      setProblem("");
    } catch (e) {
      unsaved.current ??= answers;
      setProblem((e as Error).message);
    }
  };
  const latest = useRef(save);
  latest.current = save;

  useEffect(() => {
    const timer = setTimeout(() => void latest.current(), 400);
    return () => clearTimeout(timer);
  }, [answers]);
  useEffect(() => () => void latest.current(), []);
  useEffect(() => {
    // Another window may have saved more. Only empty fields are filled, so nothing typed is lost
    if (!typed.current) setAnswers((now) => saved().map((a, i) => now[i] || a));
  }, [post.kept_answers]);

  const type = (at: number, text: string) => {
    typed.current = true;
    unsaved.current = answers.map((a, i) => (i === at ? text : a));
    setAnswers(unsaved.current);
  };
  /** The answers are in the post itself now. */
  const given = () => {
    unsaved.current = null;
  };
  return { answers, type, problem, given };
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
