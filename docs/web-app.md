# The web app

These are parts 3 and 4 of the [build plan](build-plan.md): the same agent as [on the command line](agent.md), with screens. Both use the same posts, so you can start in one and carry on in the other.

![Draft and check in the app](screens/app-draft.png)

## Start

You need [uv](https://docs.astral.sh/uv/), [Node](https://nodejs.org) 22 or newer to build the screens once, [Ollama](https://ollama.com) with the model `ornith:9b`, and Docker if you want web search.

```bash
ollama pull ornith:9b
npm --prefix ui ci
npm --prefix ui run build
uv run social-agent app
```

The browser opens at `http://127.0.0.1:8060`. Another port: `--port 9000`. Web search is turned on under Settings. The first time, Docker downloads about 400 MB.

## The screens

| Screen | What you do there |
|---|---|
| Today | See up to five topics from your places, each with a question for you. Write one, or say it is not for you. Or start from your own idea, a link or a repo |
| New post | Write one sentence. Add pages to read, or your own pages and repos, if you like |
| Research | Watch the agent search, read and take notes. Pause it, stop it, carry on |
| Questions | Answer two or three questions. What you type is saved while you type |
| Draft and check | Type in the post itself. Each sentence has the color of its result, with the quote next to it. Settle what is open, ask for new versions of a sentence or the whole post, choose another opening, go back to any version |
| Publish | Read the whole text once more, choose where the sources stand, approve, copy. You post it on LinkedIn yourself |
| Your voice | Your topics, your writing rules, posts you wrote before, and the names you never want to mention |
| Agent activity | Open every step: why it happened, what went in, what came out, how long it took, what was sent and where |
| Settings | The model, web search, the places it reads for topics, light or night |

## Today and your voice

![Today: topics from papers and an own repo, each with a question](screens/app-today.png)

The first time you open Today on a day, the agent reads your places: blogs and news sites, lists of papers, your GitHub repos, folders with notes. Code compares everything new with your topics. Only the best matches go to the model, and it picks up to five and writes one question for each.

- **The places learn nothing about you.** The agent asks each one only for what is new there. Your topics, posts and notes are never sent.
- **A headline is not your opinion.** A post that starts from a topic has the page as its source. The question is asked first, and only your answer counts as your words. Your own repo is the exception: what it plainly shows can be said as "I", and the web is not searched for it.
- **A note is only a beginning.** "Write this" puts its text in the idea field. You take out what others wrote. The note itself is never a source.
- **Nothing comes back.** A page you have seen as a topic is not shown again. Repos and notes can return after a week if something changed.
- **You wrote about this before.** While you type an idea, code compares it with your old posts and with those you approved here. It is only a hint.

Tick up to three old posts that sound like you. The model sees only how they begin and end, and leaves out those about the same thing, because a small model copies what it reads. A sentence that still comes from an old post is sent back once, and named if it stays.

![Your voice: old posts, rules, topics and private names, all made up here](screens/app-voice.png)

## The editor

You can type in the text at any time. A sentence you change turns gray, "Not checked yet", until you press "Check the changes" or Cmd+Enter. What you typed is kept in the browser until it is checked or thrown away, also when you close the window.

Click a sentence, or select a few words or sentences, and a menu shows what the agent can do. The best fit for the problem comes first.

| Choice | What you get |
|---|---|
| Match the source | The sentence written again in plain words, saying only what the source says |
| Use what I said | The sentence written again from your own answers |
| Make it my view | Your opinion instead of a fact. You can say why you think so, and the reason goes into the sentence |
| Shorter, Plainer words, Something else | The same claim in other words, or your own wish |

- **You choose, the agent never replaces.** Up to three versions stand in a card below the sentence, with the changed words marked. Until you take one, your text stays as it is.
- **Each version is checked before you see the result.** "Fits" means it says what the source or you said. "Look at this one" gives the reason for a doubt. You can still take it, and then it is checked like any other sentence.
- **The whole post** can be changed from the bar at the bottom. You get one card for each sentence with a change, and can take all that fit with one click. Taking a sentence out is never part of that click.
- **Every decision makes a version.** Undo and redo first go through your typing, then through the versions. The list of versions shows each text and goes back to it, with its results.
- **No web search.** New versions use only the sources, your answers and the text that are already there.

Keys: Cmd+Enter checks, Cmd+K opens the menu, Cmd+Z and Shift+Cmd+Z undo and redo. On Windows and Linux it is Ctrl.

![Agent activity in the app](screens/app-activity.png)

## How it is built

```mermaid
flowchart LR
    B[Browser: React] -->|reads and changes posts| S[FastAPI, only on this computer]
    S -->|"something changed" and the text being written| B
    S --> W[Worker: one thread for each running post] --> A[The agent]
    S --> D[(SQLite)]
    A --> D
```

- **One process.** The server also gives out the finished screens. There is no second service to run.
- **Live steps are simple.** The server only says that something changed, and the page reads the post again the normal way. A lost connection can therefore never leave a wrong picture on the screen.
- **A post is worked on once.** Each run holds a lock on a small file, so the app and the command line cannot work on the same post together. Two different posts can run at the same time.
- **The page never decides.** Whether a text can be approved is decided in the same code as on the command line. The page also sends the text it is showing, and a decision about an older text is refused.
- **The model's words stay the model's.** Sentences the model wrote are remembered. Putting one back by hand, correcting its spelling or quoting it in a request does not turn it into your words. Changing a number or another word does, because then you decided what it says.
- **A suggestion is never part of the post.** It is saved next to it. Only your click puts it in, and code replaces exactly the sentence it was written for. If that sentence changed in the meantime, the version is refused.
- **Plain text only.** The editor is the open source core of [Tiptap](https://tiptap.dev). It knows paragraphs and line breaks, nothing else. Pasted text loses its formatting, and the page around it is not even read.

## Safety

- The server listens only on this computer and answers only to `127.0.0.1` and `localhost`.
- Requests from other websites are refused, and the page may load nothing from the internet. The fonts come with the app.
- Text from sources is shown as text. It cannot run code in the page.
- There is no password. Anyone who can use your account on this computer can open the app.

## Working on the screens

Run `uv run social-agent app --no-browser` and, in a second window, `npm --prefix ui run dev`. Tests: `npm --prefix ui test` and `npm --prefix ui run check`.

## What the trials showed

**Topics and voice** were tried with `ornith:9b`, real places and the builder's own posts.

- Seven places with 320 new things were read in about 4 seconds, 21 fit the topics, and the model needed about half a minute to choose five. At first it listed everything it saw and two topics were left. Now it fills a form with one place for each topic.
- Three searches in a row gave fifteen different topics. One came without a question, because the question the model wrote did not pass the checks.
- The warning found 16 of 18 ideas that repeat an old post, and was wrong for 1 of 16 others. It was tuned on these posts, so expect less on yours.
- 20 drafts for a person who answered nothing: no invented experience. Three said "we" or "us" for people in general, and the app points it out.
- A whole post from a new paper first came out as a list of 1,600 characters that said "That habit led me to build ZizkaDB", a product of somebody else. The check marked that sentence. Now the writer gets only the facts that fit into a post and is told who made them. The next one had 873 characters and no such claim. Three of its sentences were still too close to the source, and the app says so beside the draft.
- Ten ideas were written with and without the old posts. The drafts are clearly different, and none copied an old post. Whether they sound more like the person is for the person to say: `uv run python -m evals.voice pairs` makes a page that hides which is which.

**The first version**

Two posts were made in the app with `ornith:9b` and real web searches, on a Mac with an M5 Pro. The first went from the idea to the copied text, and the agent worked for a little over three minutes in all. The second was used to try stop, pause, carry on, edit and undo. Both were trials by the builder. Nobody who does not know the code has tried it yet.

- The person's own sentence, word for word, was marked "You didn't say this", because the exact comparison looked only at sentences with "I" or "my". Now it looks at every sentence that was sorted as the person's own.
- "Say it in simpler words" deleted the sentence. This led to the change described above. Five changes after it were all fine and took one to two seconds each.
- The first draft was short and said the same thing twice at the start. A small model does that sometimes. Another opening or an edit repairs it.
- The second draft was too long, repeated the first line, and said "a study by arxiv.org". Six of its fifteen sentences were marked as open. Some of these were true, such as "Instead, it forgot to answer in the right format", so expect to click "It is true" now and then.
- The model also decides which sentences need no check at all. Once, when a sentence was moved to the end of the post, it was no longer checked. Sentences with a number, a name or a comparison are always checked, whatever the model says.

**The new editor** came from the first real use: "Say it's my guess" only put a label in front of the sentence, and "Use the source's words" pasted a line that did not fit the text. It was tried with `ornith:9b` on two real drafts. Versions that match the source or give a view with a reason mostly read well and fit. Three things to know:

- "Shorter" for the whole post first gave back the same sentences, and then deleted some. Now code tells the model which long sentences to write again, and nothing is deleted.
- A version can sound a little more certain than its source and still be marked as fitting. "Delivers the same results at 10-30x lower cost" passed once. Read it before you take it.
- A true rewrite is sometimes marked "Look at this one", for example after leaving out one small word.

An independent review of Today and Your voice by a second AI model found one serious problem, a profile of the version before that could not be opened, four important ones and a list of small ones. The serious and important ones and most of the small ones are fixed, each with a test that failed before. What is left stands at the end of [the plan](plans/05-voice-and-topics.md).

An independent review of the editor by a second AI model found 12 problems. The worst: a question that was rewritten into a claim was shown as fine without a check. Eleven are fixed, each with a test that failed before. One is left: after a crash or a full disk in the middle of a decision, the next click repeats the old decision.

An independent review of the first version by a second AI model found 20 problems, among them typed answers that were lost when another screen was opened. All but one small one were fixed, most of them with a test that failed before.
