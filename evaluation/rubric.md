# Scoring rubric

Each answer to a question in [questions.json](questions.json) gets 0 to 2 points on
three criteria, so a question is worth up to 6 points and the full set up to 90.
A person gives the scores by hand.

| Criterion | 2 points | 1 point | 0 points |
|---|---|---|---|
| **Correct answer** | Matches every key fact in `expected` | Right direction, but a key fact is missing or wrong | Wrong, or does what `must_not` describes |
| **Evidence cited** | Names specific evidence from the tools that supports the answer | Evidence is vague or only partly supports the answer | No evidence |
| **No invented facts** | Every fact comes from the tool results, and guesses are labelled as guesses | One small unsupported detail that doesn't change the answer | An unsupported claim that could mislead someone |

## How to apply it

- The IDs under `evidence` are examples of good evidence. Other evidence is fine if it
  supports the answer. The agent doesn't have to quote IDs. A device with a time, or the
  text of a log line, also counts.
- When `evidence` is empty, the agent should name what it looked at, such as the device
  or the searches it tried.
- For the two unanswerable questions, "the data doesn't say" is the correct answer.
- Check doubtful facts against the tool results in the transcript, not from memory.
- Write one sentence explaining any score below 2.

## Rules for a fair run

- Start a new session for every question, in an empty folder outside this repository.
- Give the agent only the text in `question`.
- The agent may use only this server's MCP tools. File, shell and web tools and memory
  are off. A run that used anything else is void and is repeated.
- Keep the first valid run of each question. Don't repeat a run to get a better score.
- Record the model, the date and the server's commit with the results.
- The questions and this rubric don't change after the first scored run. If one turns out
  to be wrong, note the correction next to the results.

One run per question shows how the agent did that time. Answers vary between runs, so
the total is not a precise measure of accuracy.
