# Build plan

The [design](design.md) says what the product does. This page says in what order it is built. Each part ends with something that works and can be tested. A part gets its own detailed plan just before it starts, because the result of part 1 changes the parts after it.

| Part | Result | Detailed plan |
|---|---|---|
| 1. Claim test | We know which local model can judge claims, with scores | [Done](plans/01-claim-test.md) |
| 2. Agent without a screen | One command turns a topic into a checked draft | [Done](plans/02-agent.md), see [the guide](agent.md) |
| 3. Web app | Questions, draft, claims, copy to LinkedIn, Agent activity | [Done](plans/03-web-app.md), then a [new editor](plans/04-editor.md), see [the guide](web-app.md) |
| 4. Topics and voice | Today and Your voice work from real sources | [Built](plans/05-voice-and-topics.md), see [Today and your voice](web-app.md#today-and-your-voice) |
| 5. Direct LinkedIn posting | One approved test post is published once | After part 3 |
| 6. Release | Hidden test, demo mode, fresh install | Last |

## 1. Claim test

**Finished 2026-12-30.** Builds the claim checker and tests it on 50 claims. The checker is the real one the product will use, not a throwaway. During this part, LinkedIn's current rules for posting are also read and noted.

**Decision:** `ornith:9b` is the default. It earned the green "Supported" label on labels that only one author wrote, so the hidden test in part 6 must be marked by a person ([scores](claim-test.md)).

## 2. Agent without a screen

**Finished 2026-12-30.** It works on the command line, with real web searches ([what the trials showed](agent.md#what-the-trials-showed)).

- Steps in LangGraph: find sources, ask, write, pull out claims, check claims, check private names, wait for review.
- The run waits for answers and carries on later, even after a restart.
- Search through SearXNG, then Yahoo, then Tavily, with the limits in the design. Every tool sits behind one small interface.
- Only normal web addresses are opened. The person's own network is refused.
- A claim with no match gets one new search before it is called "Not found".
- Blue "Your words", settling a claim, and approval of one exact text.
- One gate checks everything that leaves the computer against the "never mention" list.
- Every step is saved: input, output, reason, time, failures, and what was sent out.

**Done when** a topic and typed answers become a checked draft, a blocked search is reported as blocked, and a stopped run can continue.

## 3. Web app

**Built 2026-12-30** ([how it works and what the trial showed](web-app.md)). One point is open: nobody but the builder has tried it yet.

- FastAPI sends live steps to a React app. One Python process serves both.
- Screens: New post, Research, Questions, Draft and check, Publish, Agent activity and Settings. There is no separate first setup: the screens say what is missing and how to get it.
- **New editor, built 2026-12-31.** Typing happens in the colored text, and the agent writes versions to choose from. The first editor only put "My guess:" in front of a sentence or pasted the line of the source, and that read badly.
- Editing a sentence clears its result. Approval belongs to one exact text.
- The app accepts requests only from the same computer and its own pages.

**Done when** a person who has not seen the code can go from an idea to a copied post, and can open every step on the way.

## 4. Topics and voice

**Built 2027-01-01** ([what the trials showed](web-app.md#what-the-trials-showed)). Two points are open and need a person and time: the blind voice comparison, and two weeks of topic picks. The app counts the picks.

- Today: news feeds, arXiv, GitHub repos and chosen folders.
- Your voice: sample posts, rules and the "never mention" list.
- Tests: the blind voice comparison, invented experience, and two weeks of topic picks.

**Done when** the scores are written down, good or bad.

## 5. Direct LinkedIn posting

- First, try LinkedIn's setup by hand: whether a personal app needs its own LinkedIn Page, and whether it accepts a return address on the person's own computer ([notes](research/linkedin-posting.md)).
- Connecting a developer app, keychain storage, and a warning before access ends.
- The same approval can never be posted twice. An unclear reply is never retried.

**Done when** one approved test post is published once. If the setup is too hard for ordinary users, version 1 ships with copying only.

## 6. Release

- The hidden 100 claims are marked and scored once.
- Demo mode, install guide, and a fresh install on another computer.
- The README reports every score and its weak points.
- The final name is chosen before the repo is public.
