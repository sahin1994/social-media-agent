/** The frame of one post: it loads the post, follows the agent, and shows the four steps. */
import type { ReactNode } from "react";
import { Link, Navigate, NavLink, Outlet, useOutletContext, useParams } from "react-router";
import { type Post, type Step, useAct, useLive, usePost, useSteps, workOf } from "../api";
import { Now, Problem, Title } from "../parts";

interface Context {
  id: string;
  post: Post;
  steps: Step[] | undefined;
  live: string;
  act: ReturnType<typeof useAct>["act"];
  problem: string;
  gone: boolean; // the app does not answer, so nobody knows what the agent does
  busy: boolean;
}

export const usePostFrame = () => useOutletContext<Context>();

export function PostFrame() {
  const { id = "" } = useParams();
  return <Frame key={id} id={id} />;
}

function Frame({ id }: { id: string }) {
  const { data: post, error } = usePost(id);
  const { data: steps } = useSteps(id);
  const live = useLive(id, workOf(post));
  const { act, problem, busy } = useAct(id);
  if (!post) {
    return (
      <div className="width stack">
        <Title>{error ? "This post cannot be shown" : "Loading"}</Title>
        <Problem>{error?.message}</Problem>
      </div>
    );
  }
  if (post.run.kind === "topics") return <Navigate to="/" replace />;
  return <Outlet context={{ id, post, steps, live, act, problem: problem || (error?.message ?? ""), gone: error !== null, busy } satisfies Context} />;
}

/** Where the person should be now. */
export function placeOf(post: Post): string {
  if (post.post?.approved) return "publish";
  if (post.post) return "draft";
  if (post.answers.length > 0 || post.run.state === "writing") return "draft";
  return post.questions.length > 0 ? "questions" : "research";
}

export const ToRightScreen = () => <Navigate to={placeOf(usePostFrame().post)} replace />;

/** The steps of the post, what comes next, and what the agent is doing. */
export function PostHeader({ children }: { children?: ReactNode }) {
  const { post } = usePostFrame();
  const answered = placeOf(post) === "draft" || placeOf(post) === "publish";
  const steps = [
    { to: "research", name: "Research", open: true },
    { to: "questions", name: "Questions", open: post.questions.length > 0 },
    { to: "draft", name: "Draft and check", open: answered },
    { to: "publish", name: "Publish", open: post.post !== null },
  ];
  return (
    <header className="steps">
      <nav aria-label="Steps of this post">
        <ol>
          {steps.map(({ to, name, open }) => (
            <li key={to}>{open ? <NavLink to={`../${to}`} relative="path">{name}</NavLink> : <span>{name}</span>}</li>
          ))}
        </ol>
      </nav>
      <div className="row">{children}</div>
    </header>
  );
}

export function AgentNow({ quiet = false }: { quiet?: boolean }) {
  const { id, post, steps, act, problem, gone } = usePostFrame();
  return (
    <>
      {!quiet && <Problem>{problem}</Problem>}
      {!gone && (
        <Now
          id={id} doing={post.doing} note={post.run.note} steps={steps}
          onCarryOn={() => void act("continue")}
          link={<Link className="button" to={`/activity/${id}`}>See every step</Link>}
        />
      )}
    </>
  );
}
