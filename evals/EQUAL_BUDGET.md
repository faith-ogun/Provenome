# The same budget of queries for both arms

Each tool arm gets the same number of queries per answer, then must answer from what they returned. Plain search reads the same facts as short text documents behind a keyword search; the store answers with read-only Cypher on the paper's Relate store and the library store. Same 36 questions, same model, graded by code (`python -m provenome.evaluate run --budget N`). With no budget both arms answer all 36 ([RESULTS.md](./RESULTS.md)).

| Queries per answer | Plain search | The Provenome store | Held out: plain search | Held out: the store | Cost |
|---|---|---|---|---|---|
| 5 | 29 of 36 | 34 of 36 | 22 of 28 | 26 of 28 | EUR 4.96 |

With 5 queries, 3 answers stopped on an error from the model's provider before reaching the grader and were run again; an answer that reached the grader is never rerun. 2 of the store's answers still end in a provider error and count as misses (the same command retries them).

Model: gemini-4-neon on Google Cloud. Every model call was counted and priced (`provenome/spend.py`); the cost covers every run.

## Where the two differ, with 5 queries

| Question | Expected | Plain search | With the store |
|---|---|---|---|
| 2303.11366:commits-between | 172 | wrong (unknown) | right (172) |
| 2306.15794:commits-between | 38 | wrong (unknown) | right (38) |
| 2310.06770:changed-count | 56 | wrong (57) | right (56) |
| 2312.00752:commits-between | 64 | wrong (unknown) | right (64) |
| 2403.03234:changed-count | 0 | right (0) | error |
| 2403.03234:commits-between | 12 | wrong (unknown) | right (12) |
| 2403.03234:first-commit-after | e1569bb | right (e1569bb) | error |
| 2505.18495:changed-count | 0 | wrong (unknown) | right (0) |
| library:cross-reported | 18 | wrong (unknown) | right (18) |
