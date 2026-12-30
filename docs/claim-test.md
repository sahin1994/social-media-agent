# The claim test

Can a model on an ordinary computer tell whether a source really supports a claim? This has to work before anything else is built.

**Result:** `ornith:9b` is the default model. It passes, and it showed no wrong claim as supported, which is the mistake that matters most.

**The labels were not checked by a second person.** One author (an AI coding assistant) wrote the claims and their labels. A person marked only 5 of the 50, and saw one of those 5 differently: supported instead of wrong meaning. Read these scores as a check on the tool while building it, not as its proven accuracy.

## How it works

- 50 claims about 15 public sources: 20 true, 10 with a wrong number, 10 with a wrong meaning, and 10 about something the source does not say.
- To pass, at most 1 of the 30 wrong claims may be shown as supported, and at least 16 of the 20 true ones must be.
- The simple method to beat finds the closest passage and only compares the numbers.

## Scores

| Round | Checker | Wrong shown as supported | True shown as supported | Middle time |
|---|---|---|---|---|
| | Numbers only | 17 of 30 | 19 of 20 | |
| 1 | `ornith:9b` | 0 of 30 | 15 of 20 | 3.7 s |
| 1 | `qwen3.5:latest` | 0 of 30 | 12 of 20 | 4.0 s |
| 2 | `ornith:9b` | 0 of 30 | 17 of 20 | 5.2 s |
| 2 | `qwen3.5:latest` | 1 of 30 | 18 of 20 | 5.6 s |

Between the rounds, a code review led to these changes: the model sees the title and more of each source, more kinds of numbers are compared, a difference the model cannot place is never ignored, and two unclear claims were reworded.

## What these scores do not show

- 50 claims is a small test. One claim more or less can decide between passing and failing.
- The checker was improved with these same claims, so new claims will probably score lower. Before release it is tested on 100 claims nobody has tuned it on.

## Run it

```bash
uv run python -m evals.mark first
uv run python -m evals.run_claims first --model ornith:9b --round 2
```
