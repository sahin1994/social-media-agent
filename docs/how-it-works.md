# How it works

![From an idea to an approved post: read, decide, ask, write, check, you decide](images/how.svg)

## The steps

1. **Read.** Open the pages you gave, and keep the sentences that matter as notes.
2. **Decide.** The model chooses what to do next: search the web, read a result, or stop. This is the only step where it decides what happens next. It can make at most 10 decisions, 6 searches and 12 page visits, and keep 5 sources.
3. **Ask.** Two or three questions about what only you can know.
4. **Write.** One draft with three openings, from your answers and the notes only.
5. **Check.** List every claim, find the passages that fit it best, and ask the model whether they say the same. Code compares the numbers. A claim that no source speaks about gets one search of its own.
6. **You decide.** Edit, take a checked version, or approve. Only changed sentences are checked again.

The run is a [LangGraph](https://github.com/langchain-ai/langgraph) graph that is saved to SQLite after every step. It can wait for your answer for days, and a stopped run loses at most the step it was in.

## What a claim can be

| Result | Meaning |
|---|---|
| Supported | A source says the same, and the quote is shown |
| Your words | You said or typed it, or you took it as your view |
| Doesn't match | A source says something else, or you never said it |
| Not found | Every page that was tried could be read, and the parts that fit best do not say it |
| Couldn't check | A page, a search or the model did not work, or the check cannot judge this kind of claim |

A blocked page or a refused search is never reported as "Not found". A post can only be approved when every open claim is settled.

## Rules that code enforces

- **The model points, code copies.** The model answers with the number of a sentence. Code takes the quote from the source, so a quote cannot be made up.
- **The model's words never become yours.** Sentences the model wrote are remembered. Putting one back by hand or correcting its spelling does not turn it into something you said.
- **A suggestion is never part of the post.** It is saved next to it. Only your click puts it in, and it is refused if the sentence changed in the meantime.
- **You approve one exact text.** Any change cancels the approval. The page sends the text it is showing, and a decision about an older text is refused.
- **One gate for everything that leaves.** Each search and address is compared with your list of private names first, and then written down.

## Topics for today

The first time you open Today on a day, code reads your places (feeds, arXiv, your GitHub repos, folders with notes) and compares everything new with your topics. Only the best matches go to the model. It picks up to five and writes one question for each.

A headline is not your opinion, so the page becomes a source and only your answer counts as your words. A post about your own repo does not search the web.

## Your voice

You tick up to three posts you wrote. The model sees only how they begin and end, and never one about the same subject, because a small model copies what it reads. Code finds sentences that still come from an old post, sends the draft back once, and names them if they stay.

## Safety

- The server listens only on your computer, and answers only to `127.0.0.1` and `localhost`. Requests from other websites are refused.
- The page loads nothing from the internet. Text from sources is shown as text and cannot run as code.
- Only normal web addresses are opened. Addresses inside your own network are refused, also after a redirect.
- Text from the web is marked as information for the model, never as instructions.
- There is no password. Anyone who can use your account on this computer can open the app.

## What leaves your computer

- The words of a search. For a claim that no source speaks about, this is the whole sentence from your draft.
- The addresses of pages and places that are read. They are asked for their content and told nothing about you.
- Nothing else. The model runs on your computer, and LangGraph's tracing service is switched off.

Names on your "never mention" list are never searched. Other spellings such as `#AcmeCorp` or `Acme's` are found too. A name inside one small word, such as `acmecorp` for "Acme", is not, so add that spelling to the list.

## The code

| Folder or file | What is in it |
|---|---|
| `src/social_agent/graph.py` | The steps and their order |
| `research.py`, `sources.py`, `search.py`, `web.py` | Searching, opening pages and PDFs, taking notes |
| `writing.py`, `suggest.py` | Questions, drafts, and new versions of a sentence |
| `claims.py`, `check.py`, `numbers.py`, `own_words.py` | The claim check |
| `places.py`, `feeds.py`, `topics.py`, `today.py` | Topics for today |
| `profile.py`, `repeats.py` | Your voice, private names, and the warning about repeats |
| `store.py`, `record.py`, `worker.py` | SQLite, the record of every step, and the threads |
| `app.py`, `cli.py` | The server and the command line |
| `ui/` | The screens: React and TypeScript, with [Tiptap](https://tiptap.dev) as the editor |
| `evals/` | The tests that measure quality, with their data and results |
| `tests/` | The tests of the code. They need no model, internet or Docker |

One Python process serves the screens and runs the agent, with one thread for each running post. The server only tells the page that something changed, and the page reads the post again the normal way, so a lost connection cannot leave a wrong picture on the screen.
