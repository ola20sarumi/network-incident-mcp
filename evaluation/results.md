# Evaluation results

**How it was scored.** Claude Opus 5.6 suggested every score. The project owner confirmed
all four sets without changes. Opus also scored its own answers, so the suggested scores
could be biased in its favour.

| Model | Run | Date | Valid | Void | Score | Confirmed by a person |
|---|---|---|---|---|---|---|
| Claude Opus 5.6 | 1 | 2026-12-30 | 15 | 0 | 87 of 90 | yes |
| Claude Opus 5.6 | 2 | 2026-12-30 | 15 | 0 | 89 of 90 | yes |
| Claude Opus 5.6 | 3 | 2026-12-30 | 15 | 0 | 88 of 90 | yes |
| Claude Sonnet 5.6 | 1 | 2026-12-30 | 15 | 0 | 89 of 90 | yes |

## What the repeats show

- **Scores were stable.** The three Opus runs scored 87 to 89.
- **The two models can't be ranked.** Sonnet's single run falls inside the range of the
  Opus runs. Nearly every answer gets full marks, so these questions are too easy to
  separate the models.
- **Q05 lost the same point in all four sets.** Every answer said that the data can't show
  which optical part is failing. That supports the view that the question is at fault.
- **One mistake came back.** Opus runs 1 and 3 both said in Q03 that both routers were up,
  although `rtr-ridge-01` is degraded.
- **Citations were real.** A script checked all 487 alarm, log and incident IDs cited in
  the 60 answers. Each one appears in the tool results of the same session.

| Question | Opus run 1 | Opus run 2 | Opus run 3 | Sonnet run 1 |
|---|---|---|---|---|
| Q01 | 5 | 6 | 6 | 6 |
| Q03 | 5 | 6 | 5 | 6 |
| Q05 | 5 | 5 | 5 | 5 |
| The other 12 questions | 6 each | 6 each | 6 each | 6 each |
| **Total** | **87** | **89** | **88** | **89** |

## Opus run 1 in detail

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

## Why points were taken off in Opus run 1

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

- Opus answered each question three times and Sonnet once. That is enough to see some
  variation, but too few for a precise measure.
- The network is small and simulated, with four planted faults and clear log messages.
- Claude wrote the questions, the expected answers and the suggested scores. The project
  owner approved the questions and rubric before the runs.

## Files

[results](results) has one folder per model and run. Each file holds an answer with every
tool call and its result, and records the commit that was tested. The runs were made with
`scripts/run_evaluation.py`.
