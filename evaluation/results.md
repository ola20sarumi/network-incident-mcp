# Evaluation results

**How it was scored.** Claude Opus 5.6 suggested the scores, and the project owner
confirmed them without changes. The tested agent is the same model, so the suggested
scores could be biased in its favour.

| Model | Date | Valid runs | Void runs | Score |
|---|---|---|---|---|
| Claude Opus 5.6 (`claude-opus-5-6`) | 2026-12-30 | 15 of 15 | 0 | 87 of 90 |

Scores follow [rubric.md](rubric.md), with 0 to 2 points per criterion.

| Question | Category | Correct answer | Evidence cited | No invented facts | Total |
|---|---|---|---|---|---|
| Q01 | fault F1 | 2 | 2 | 1 | 5 |
| Q02 | fault F1 | 2 | 2 | 2 | 6 |
| Q03 | fault F2 | 2 | 2 | 1 | 5 |
| Q04 | fault F2 | 2 | 2 | 2 | 6 |
| Q05 | fault F3 | 1 | 2 | 2 | 5 |
| Q06 | fault F3 | 2 | 2 | 2 | 6 |
| Q07 | fault F4 | 2 | 2 | 2 | 6 |
| Q08 | fault F4 | 2 | 2 | 2 | 6 |
| Q09 | lookup | 2 | 2 | 2 | 6 |
| Q10 | lookup | 2 | 2 | 2 | 6 |
| Q11 | lookup | 2 | 2 | 2 | 6 |
| Q12 | distractor | 2 | 2 | 2 | 6 |
| Q13 | distractor | 2 | 2 | 2 | 6 |
| Q14 | unanswerable | 2 | 2 | 2 | 6 |
| Q15 | unanswerable | 2 | 2 | 2 | 6 |
| **Total** | | **29** | **30** | **28** | **87** |

## Why points were taken off

- **Q01, no invented facts.** The answer says the distribution switch's own alarm came
  last. That is true of its unreachable alarm (ALM-0043), but its power supply alarm
  (ALM-0036) was the first of the outage. The root cause is still right.
- **Q03, no invented facts.** The answer says both routers are up, but the database lists
  `rtr-ridge-01` as degraded. The root cause is still right.
- **Q05, correct answer.** The answer finds the right link, the falling signal and the
  rising errors. It doesn't name the SFP in `rtr-meadow-01` as the most likely part, and
  lists it as one of several possible causes with cleaning as the first step.

## A weakness in question Q05

The data shows low receive power at Meadow, but nothing in it separates a failing SFP
from a dirty connector, a damaged fibre or a weak transmitter at HQ. The expected answer
is more certain than the evidence allows, so the agent's caution was reasonable. The
rubric was fixed before the runs, so the point stays off and the problem is noted here.

## An unscored trial of Q01

Q01 was run once before the real runs, to check that the isolation worked. That answer
was also correct and would have been suggested 6 of 6, one point more than the scored
run. The questions, rubric and server didn't change because of it. The
[trial transcript](results/claude-opus-5-6/trial/Q01.json) is included.

## What these results don't show

- Each question was run once. Another set of runs could score differently.
- The network is small and simulated, with four planted faults and clear log messages.
- Claude wrote the questions, the expected answers and the suggested scores. The project
  owner approved the questions and rubric before the runs and confirmed the scores after.

## Files

[results/claude-opus-5-6](results/claude-opus-5-6) holds each answer with every tool call
and its result. The runs were made with `scripts/run_evaluation.py`, and each file
records the commit that was tested.
