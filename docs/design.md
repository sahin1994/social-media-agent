# Social media agent: design

Status: approved 2026-12-30.
Working name: "Byline". It is a placeholder. It is already used by other projects, so a final name is needed before release.

## 1. What it is and why

An open source web app that helps engineers and researchers write LinkedIn posts from their own work and views. It finds topics, asks a few questions, writes a draft, checks every outside claim against its source, and publishes only what the person approves. Every step the agent takes can be opened and inspected.

Why build it: Existing tools mostly schedule posts or generate text. In our trial of a topic finder, the numbers were often right while the words around them were wrong. That is the problem this product takes seriously.

It has worked if:
- The maintainer uses it for real posts for a month.
- Someone else can install it from GitHub and get a checked draft without creating any account.
- The README shows honest test scores, including what the agent gets wrong.

## 2. Goals and limits

**Goals**
1. A finished draft sounds like the person and uses only what they said or what a source says.
2. Every outside claim has a result the person can check in one click.
3. The person can watch, pause, stop and inspect the agent.
4. It works for free, on the person's own computer, with no keys.

**Not in this product**
- Automatic likes, comments, connection requests or mass messages. LinkedIn does not allow them.
- Scraping LinkedIn. Comments are pasted in by the person.
- Teams, accounts or a hosted version. One person, one computer.
- Languages other than English in version 1.

**It has failed, even if it runs, if**
- it publishes something the person did not approve,
- it invents an experience or opinion for the person,
- it says "no source found" when the search was really blocked,
- it shows a claim as supported without a real quote behind it.

## 3. Approaches considered

| Approach | Good | Bad |
|---|---|---|
| **A. Own web app (chosen)** | Full control of the checking and activity screens; an independent project | Most to build |
| B. Add to Postiz | Posting to many networks already works | Large codebase with AGPL terms; the interesting part becomes a plugin |
| C. Skills for a coding assistant | Quick to make | No real product or interface; close to an existing project |

The features, screens and tools below follow from A.

## 4. Releases

**Version 1: one good, checked LinkedIn post**
- Profile: topics, sample posts, writing rules, "never mention" list
- Topic finder, plus the person's own idea, link or GitHub repo
- Two or three short questions
- Draft editor with three opening lines to choose from
- Claim check and private name check
- Approve, then copy to LinkedIn or post directly
- Agent activity

**Version 2:** calendar and scheduled posts, blog articles, images, replies to pasted comments, writing rules learned from edits (each needs a yes), detection of names missing from the list.

**Version 3:** results typed in by hand, weekly review, more networks, add-ons.

This document specifies version 1. Later versions get their own design.

## 5. How a post is made

1. **Start.** The person picks a topic from Today, or gives an idea, a link or a GitHub repo.
2. **Find sources.** The agent searches, opens the best pages and reads them in full. It keeps up to 5 and gives a reason for each one kept or dropped. It follows links back to the original source where it can.
3. **Ask.** It asks 2 or 3 questions about the person's own experience or view. Any can be skipped. The run waits here, for days if needed.
4. **Write.** One draft under 1,300 characters and three opening lines, using only the answers and the sources.
5. **Pull out claims.** Every outside fact is listed.
6. **Check claims.** See section 6.
7. **Check private names.** A word match against the "never mention" list. Capital letters, accents, signs between the words and forms such as #AcmeCorp do not matter. No AI is involved. A match blocks approval until the person removes the name or allows it for this one post.
8. **Review.** The person edits, settles each claim and approves.
9. **Publish.** Only the approved text can be published.

**What counts as the person's words.** Their answers, their starting idea, and anything they type into the draft themselves. Files and repos they choose count as sources, not as their words. The agent may say what a repo or file plainly shows ("I replaced a model call with twelve lines of code"), but how it felt or why it was done must come from the person.

If every question is skipped, the draft may not use "I" or "we" for experiences. If there is no usable source, the agent says so and writes only from the answers.

**Editing.** Changing a sentence removes its result, and the person can check it again. Any change after approval cancels the approval. The private name check runs again at approval.

## 6. Claim check

This is the core of the project.

**Results**

| Result | Meaning | Color |
|---|---|---|
| Supported | The numbers and the meaning match a quote | Green |
| Doesn't match | The source says something different | Pink |
| Not found | The sources were read and none says this | Yellow |
| Couldn't check | Blocked page, table without Docling, or a power such as 10^18 | Grey |
| Your words | The person's own experience or opinion | Blue |

An outside fact is always checked, no matter who wrote it. If an answer says "X is twice as fast as Y", that part is checked like any other claim. Only the person's own experiences and opinions are blue.

A claim can be Supported by the person's own file or repo. If that source is private, it carries the note "readers can't see this source".

**When results are mixed**
- If one source supports the claim and another disagrees, the result is "Doesn't match", and both quotes are shown. The model is asked once more whether both can be true, because a source about something else is easily taken for a disagreement.
- "Not found" is used only when every search worked and at least one source was read in full.
- If nothing was found and any search or page was blocked, the result is "Couldn't check", with the reason.

**How each claim is checked**
1. The model lists claims. Code confirms that each one is an exact piece of the draft.
2. Code also flags any sentence with a number, a name or a comparison that the model left out.
3. Code finds likely passages by text search and by matching numbers.
4. Every sentence gets a number. The model points to the sentences that state the fact and says whether they mean the same thing.
5. Code takes the quote from the saved source, so it can't be invented, and checks that the claim's numbers appear in it. If not, the claim can't be green.
6. If nothing is found in the cleaned text, the full page text is searched.
7. If there is still nothing, the agent runs one new search for that claim. The same applies to claims added while editing. Four of the ten searches per post are kept for this.

If the agent writes an experience such as "I tested this", it must match something the person said, or something their own repo or file plainly shows. If it doesn't, it shows as "Doesn't match" with the note "you didn't say this".

**Settling a claim.** The person can use the source's wording, mark it as their guess (this changes the sentence so readers can tell), remove it, or choose "I checked this myself" and give a reason or link. The last choice is saved and stays visible. Publishing opens only when every claim is Supported, Your words, or settled.

## 7. Agent activity

Each step saves: its name and type (AI model, search and reading, plain code, or waiting for you), start and end time, exact input and output, model and token counts, result, errors and retries, and what was sent outside the computer.

- **Live view:** current step, text as it is written, pause, stop.
- **Pause** takes effect after the current step. **Stop** cancels the current step. Both keep finished work.
- **Run again from a step** makes a new run linked to the old one. The old run is kept. Not built yet.
- **Why:** for fixed steps, code gives the reason. When a model made a choice, its reason is labeled "the model's own explanation", because it may not be the true cause.
- **Failures are shown plainly,** for example "Google refused this search, used Yahoo".
- **What left this computer** lists each site and the words sent.
- Keys never appear in a record. Records stay on the computer until the person deletes them, one run or all at once.

Real runs will be slower than the prototype shows. Expect a few minutes for a draft with a local model.

## 8. Finding topics

- Sources the person picks: news feeds, arXiv subjects, public GitHub repos, and folders on the computer. Folders are read only.
- Runs when the person opens Today, at most once a day, or on request. Overnight runs come with the version 2 calendar.
- Code removes repeats and picks the 25 most relevant items by matching words with the profile. The model scores only those.
- Shows up to 5 topics, with the kinds of sources taking turns, each with a reason tied to the person's work.
- Topic summaries are leads only. A post is always based on the full source.

Horizon was useful as inspiration, but it is not used. It took 7.5 minutes for 68 items, and its summaries had small errors.

## 9. Tools

All were tested on one Mac on 2026-12-30 unless marked. Scores are in [research](research/).

| Job | Tool | Test result |
|---|---|---|
| Search | SearXNG through Google, then Yahoo | Right source in the top 3 for 17 of 20 hard searches |
| Backup search | Tavily, with the person's own key | Not tested |
| Web pages | Trafilatura | 61 of 70 pages, 0.7 s each |
| PDFs | pypdfium2 | 25 of 25 table rows, 11 of 12 sentences, 0.3 s for 8 files |
| PDF tables | Docling, optional download of about 1.6 GB | Every check right, 60 s for 8 files |
| Models | Ollama with `ornith:9b`, local | 0 of 30 wrong claims shown as supported, 17 of 20 true ones ([claim test](claim-test.md)) |
| Agent steps | LangGraph | Used in earlier projects |
| Backend | Python, FastAPI, Pydantic | Used in earlier projects |
| Data and text search | SQLite | Not tested here |
| Web app | React, TypeScript, Vite, TanStack Query | Used in earlier projects |
| Editor | Tiptap (the open source core), kept to plain text. Part 3 began with a plain text field, but colors in the text, typing in it and new versions below a sentence need a real editor | Tested with the [new editor](web-app.md#the-editor) |

**Search rules**
- At most 10 searches per post and 30 an hour, at least 5 seconds apart. Google began refusing after about 60 in 30 minutes.
- Results are saved for a day, so the same search is not sent twice.
- A blocked search is reported as blocked, never as "not found".
- SearXNG's route to Google is unofficial and may stop working. Search, page reading and PDF reading each sit behind one small interface, so a tool can be swapped with a setting.

**Page rules.** If a site refuses, the agent does not try to get around it. It looks for another source or asks the person to paste the text.

**One gate for everything that leaves.** Searches, text sent to a paid model, copied posts and published posts all pass through the same check against the "never mention" list. A match stops the action and shows the name. For a paid model, the person can run that step on a local model instead. The list itself is never sent anywhere.

**Paid models** are off by default. Turning one on shows what will be sent and to whom.

## 10. How it runs

- One command installs it and one starts it. The app runs directly on the computer, not in Docker, so that it can use the system's keychain and read chosen folders.
- One Python process serves the web app and runs the agent. Data sits in one folder in the person's home directory.
- Ollama is installed separately. The setup screen checks for it and for enough memory. The default 9B model needs about 16 GB.
- SearXNG runs in Docker, and the app starts it. Without Docker, the person can add a Tavily key or paste links. Everything else still works.
- **Demo mode** opens a recorded sample run with no model, Docker or account.
- Built and tested on macOS first. Automated tests also run on Linux. Windows is not promised.

**Main data**

| Record | Holds |
|---|---|
| Profile | Topics, sample posts, writing rules, never mention list |
| Topic | Title, reason, sources, score |
| Post | Text, openings, answers, state, approval |
| Source | Link, date read, cleaned and full text, page numbers |
| Claim | Text, place in the post, result, quote, how it was settled |
| Run and step | Everything in section 7 |

A post is in one of these states: researching, waiting for answers, writing, in review, approved, published, failed.

## 11. Publishing

- **Without a key:** "Copy and open LinkedIn". The person then confirms "I posted it".
- **With a key:** the person creates their own free LinkedIn developer app and connects it. Access lasts 60 days, and the app warns a week before it ends. Longer access is only for apps LinkedIn approves for it. The setup also asks for a LinkedIn Page, a logo and a privacy policy address, so copying stays the main way ([what LinkedIn asks for](research/linkedin-posting.md)).
- The publish function needs a saved approval for that exact text, and it refuses to post the same approval twice. If LinkedIn's reply is unclear, the app asks the person to check their profile and does not retry.
- Keys are kept in the system keychain. If there is none, they are kept only until the app closes.

## 12. Safety

- Text from pages, PDFs and feeds is treated as information, never as instructions. Steps that read it cannot publish, change files or change settings.
- Only normal web addresses are opened. Addresses inside the person's own network are refused. Pages over 20 MB or slower than 20 seconds are dropped.
- The app is reachable only from the same computer, and it rejects requests that come from other websites.
- No usage data is collected.

## 13. Screens

Pictures of every screen are in [screens](screens/). Where a picture and this document differ, this document wins. Anything in a picture that belongs to version 2 or 3 in section 4 is left out.

| Screen | Version 1 |
|---|---|
| Today | As drawn, without the week plan |
| Questions | As drawn |
| Draft and check | As drawn, plus the grey "Couldn't check" result |
| Publish | "Now" only. Scheduling comes with the calendar, and comment replies come in version 2 |
| Your voice | Rules added by hand. Suggested rules come in version 2 |
| Agent activity | As drawn |
| Settings and first setup | New: model, search, sources, LinkedIn, delete data |
| Calendar | Version 2 |

Look: the cobalt theme with highlighter colors, and Night as dark mode. The person's words are in a serif typeface and the agent's in a plain one. Color never carries meaning alone, because each result also has its name. Everything works by keyboard and on a phone-sized window.

## 14. Tests and scores

**Claim test.** Each claim is paired with a real source and marked by a person as supported, wrong number, wrong meaning, or not in the source.

| Set | Supported | Wrong number | Wrong meaning | Not in source | Use |
|---|---|---|---|---|---|
| First, 50 claims | 20 | 10 | 10 | 10 | Choose the model and improve the checker |
| Hidden, 100 claims | 40 | 20 | 20 | 20 | Scored once, before release |

- The builder collects the claims and sources. The maintainer marks each one without seeing the builder's expected answer. Where they disagree, they reread the source together, or the claim is replaced.
- The hidden claims are collected in a separate session and are not opened while the checker is being improved.
- The mistake that matters most is showing a wrong claim as supported.

**Pass mark**

| Set | Wrong claims shown as supported | True claims shown as supported |
|---|---|---|
| First | At most 1 of 30 | At least 16 of 20 |
| Hidden | At most 3 of 60 | At least 32 of 40 |

**What happens next**
- The default is the smallest local model that passes the first set.
- A model that passed shows green "Supported". Any other model the person picks, local or paid, shows "Looks supported, read the quote", and the person must open each quote before publishing.
- If no local model passes the first set, or the default fails the hidden set, the default also uses that weaker label. The product still ships, and the README says why. The checker is not tuned on the hidden set. A second try needs a new one.

**Other scores**
- Claims found: how many outside facts in 20 drafts the agent listed. The target is 9 in 10.
- Invented experience: 20 drafts with skipped answers. The target is none.
- Voice: the maintainer compares 10 pairs of drafts, with and without their profile, without knowing which is which.
- Topics: how many suggested topics the maintainer would really write about over two weeks.

Normal code is covered by automated tests that need no model or internet. The README reports every score, how it was measured and its weak points. Test material comes only from public sources.

## 15. Order of work

| Step | Done when |
|---|---|
| 1. Claim test and model choice | `ornith:9b` and one larger model are scored on the 50 claims |
| 2. Agent without a screen | A topic becomes a checked draft, and every step is saved |
| 3. Web app | Questions, draft, claims, copy to LinkedIn and Agent activity work from start to finish |
| 4. Topics and voice | Today and Your voice work from real sources |
| 5. Direct LinkedIn posting | An approved test post is published once. If LinkedIn's setup proves too hard for ordinary users, version 1 ships with copying only |
| 6. Release | Hidden test scored, demo mode, README, fresh install on another computer |

Step 1 comes first because the rest depends on it.

## 16. Main risks

| Risk | Plan |
|---|---|
| The local model misjudges meaning | Test first, code checks on numbers and quotes, person decides |
| Free search gets blocked | Slow pace, saved results, Yahoo, Tavily, pasted links |
| LinkedIn changes its rules | Copying by hand always works |
| Too much to build | Version 1 is one kind of post on one network |

## 17. Left to the builder

Folder layout, database details, prompt wording, exact library versions, and small interface details not shown in the prototype.

## 18. Open before release

The final name.
