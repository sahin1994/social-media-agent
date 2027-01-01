/** The frame around all screens, and which address shows which screen. */
import { useEffect } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router";
import { usePosts } from "./api";
import { Icon } from "./icons";
import { NAME } from "./name";
import { Guard, Title } from "./parts";
import { Activity } from "./screens/activity";
import { DraftScreen } from "./screens/draft";
import { NewPost } from "./screens/new-post";
import { PostFrame, ToRightScreen } from "./screens/post";
import { Posts } from "./screens/posts";
import { Publish } from "./screens/publish";
import { Questions } from "./screens/questions";
import { Research } from "./screens/research";
import { Settings } from "./screens/settings";
import { TodayScreen } from "./screens/today";
import { Voice } from "./screens/voice";

export function App() {
  const { pathname } = useLocation();
  const posts = usePosts();
  const yourTurn = posts.data?.filter((p) => p.doing === "waiting" && !["approved", "published"].includes(p.state));

  useEffect(() => {
    window.scrollTo(0, 0); // not returned: new browsers give a promise here
  }, [pathname]);

  return (
    <div className="app">
      <a className="button skip" href="#main">Skip to the content</a>
      <nav className="side" aria-label="Main">
        <div className="top">
          <Link className="brand" to="/">{NAME}</Link>
          <Link className="button sun" to="/new"><Icon name="plus" />New post</Link>
        </div>
        <ul>
          <li><NavLink to="/" end><Icon name="today" />Today</NavLink></li>
          <li>
            <Link to="/posts" aria-current={pathname.startsWith("/posts") ? "page" : undefined}>
              <Icon name="pen" />Posts
              {yourTurn && yourTurn.length > 0 && <b>{yourTurn.length}<span className="hidden"> waiting for you</span></b>}
            </Link>
          </li>
          <li><NavLink to="/voice"><Icon name="voice" />Your voice</NavLink></li>
          <li><NavLink to="/activity"><Icon name="activity" />Agent activity</NavLink></li>
          <li><NavLink to="/settings"><Icon name="settings" />Settings</NavLink></li>
        </ul>
        <footer>
          <strong>Running on this computer</strong>
          The agent works and saves everything here. Only searches and page visits leave it.
        </footer>
      </nav>
      <main id="main" tabIndex={-1}>
        <Guard key={pathname}>
        <Routes>
          <Route index element={<TodayScreen />} />
          <Route path="posts" element={<Posts />} />
          <Route path="voice" element={<Voice />} />
          <Route path="new" element={<NewPost />} />
          <Route path="posts/:id" element={<PostFrame />}>
            <Route index element={<ToRightScreen />} />
            <Route path="research" element={<Research />} />
            <Route path="questions" element={<Questions />} />
            <Route path="draft" element={<DraftScreen />} />
            <Route path="publish" element={<Publish />} />
          </Route>
          <Route path="activity/:id?" element={<Activity />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<div className="width"><Title>There is no such page</Title><p className="lead"><Link to="/">Go to Today</Link></p></div>} />
        </Routes>
        </Guard>
      </main>
    </div>
  );
}
