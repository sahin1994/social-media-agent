/** Says while the person types that they wrote about this before. Nothing is blocked. */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { call, type Repeat } from "./api";
import { dayOf } from "./text";

const WAIT = 500; // ms without typing

export function Repeats({ idea }: { idea: string }) {
  const [asked, setAsked] = useState("");
  const words = idea.trim();
  useEffect(() => {
    const timer = setTimeout(() => setAsked(words), WAIT);
    return () => clearTimeout(timer);
  }, [words]);
  const { data } = useQuery({
    queryKey: ["repeats", asked],
    queryFn: () => call<Repeat[]>("POST", "/repeats", { idea: asked }),
    enabled: asked.includes(" "),
    placeholderData: (old) => old, // no flicker between two words
  });
  const found = words && asked.includes(" ") ? data ?? [] : [];
  return (
    <div role="status">
      {found.length > 0 && (
        <section className="note missing">
          <strong>You wrote about this before</strong>
          <ul>{found.map((post) => <li key={post.text}><Old post={post} /></li>)}</ul>
          <span>A new angle is fine. This is only so that you know.</span>
        </section>
      )}
    </div>
  );
}

function Old({ post }: { post: Repeat }) {
  const [first, ...rest] = post.text.split("\n");
  return (
    <details>
      <summary>{first!.slice(0, 120)}{post.day && `, ${dayOf(post.day)}`}</summary>
      <blockquote style={{ whiteSpace: "pre-line" }}>{rest.join("\n").trim() || first}</blockquote>
      {post.post && <Link className="link" to={`/posts/${post.post}`}>Open it</Link>}
    </details>
  );
}
