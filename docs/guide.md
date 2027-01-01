# Guide

## Start

You need [uv](https://docs.astral.sh/uv/), [Node](https://nodejs.org) 22 or newer to build the screens once, [Ollama](https://ollama.com), and Docker if you want web search.

```bash
git clone https://github.com/sahin1994/social-media-agent
cd social-media-agent
ollama pull ornith:9b
npm --prefix ui ci
npm --prefix ui run build
uv run social-agent app
```

The browser opens at `http://127.0.0.1:8060`. Another port: `--port 9000`. Web search is turned on under Settings. The first time, Docker downloads about 400 MB. Without it the agent uses only your links and your words.

Your posts, sources and settings are kept in `~/.social-media-agent`. Set `SOCIAL_AGENT_HOME` to use another folder, and `SOCIAL_AGENT_MODEL` to use another Ollama model.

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

![Today: topics from papers and an own repo, each with a question](images/app-today.png)

Open Today once a day. The agent reads your places and shows up to five topics, most of them with a question for you.

- **Write this** makes a post with the page as its source. A topic from a note opens as an idea to edit, because only you know which words are yours.
- **Not for me** hides a topic. You can bring it back.
- **What you have seen does not come back.** Repos and notes can return after a week if something changed.
- **"You wrote about something close"** appears while you type an idea that is like an old post. It is only a hint.

Under Your voice, tick up to three old posts that sound like you. Posts you wrote alone work best.

![Your voice: old posts, rules, topics and private names, all made up here](images/app-voice.png)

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

![Agent activity: every step, and one of them opened](images/app-activity.png)

## The command line

The same agent and the same posts, without the screens.

```bash
uv run social-agent new "Agents repeat the same fix" --link https://example.com/a-study
```

| Command | What it does |
|---|---|
| `new "IDEA"` | Starts a post. `--link` gives a page to read, `--mine` gives your own page or repo |
| `today`, `new --topic N` | Finds topics at your places, and starts a post from one |
| `continue [ID]` | Carries on, also after a crash or Ctrl+C |
| `runs`, `show ID` | Lists posts, shows one |
| `steps ID [NUMBER]` | Shows what the agent did, what it sent and where, or one step in full |
| `delete ID` | Deletes a post with its sources, steps and searches |
| `search start`, `search stop` | The search service in Docker |
| `profile` | Shows the file with your topics, rules, old posts, places and private names |

When a draft is shown, `source 3` writes claim 3 again so that it says what its source says. `said 3`, `view 3 because ...`, `shorter 3`, `plainer 3` and `change 3 ...` work the same way. `u` and `r` undo and redo, and `versions` lists the versions.

## Working on the code

```bash
uv sync
uv run pytest
uv run ruff check .
npm --prefix ui test
npm --prefix ui run check
```

For the screens, run `uv run social-agent app --no-browser` and, in a second window, `npm --prefix ui run dev`.
