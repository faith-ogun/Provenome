# Evaluation results

- **gemini-4-neon**: run 2026-12-01T06:47:22Z through gemini-4-neon on Google Cloud, 36 questions.
- **gemini-4-hydrogen**: run 2026-12-07T11:14:16Z through gemini-4-hydrogen on Google Cloud, 36 questions. Measured cost: EUR 5.28 over 520 model calls, every call counted (`provenome/spend.py`).

Each question is about a fact a model cannot know from training: a value in one arXiv version, a commit count between two posting dates, a hidden LaTeX draft, another paper's value for the same result. Its answer comes from the Cypher query kept beside it in `questions.json`, and code grades the model's `FINAL:` line. Each model answers each question three ways: alone; with **plain search**, the same facts as short text documents (`provenome/flat.py`: every number with its value in each version, every commit, issue, check and other papers' reports) behind a keyword search, so it can read everything but follow no relationship; and **with the Provenome store**, three read-only Cypher tools on the paper's Relate store and the library store. Questions cover only the stores committed to the repository, so anyone can rerun them with `python -m provenome.evaluate run` (`PROVENOME_GEMINI_MODEL` picks the model). Every model call is counted and priced, and a run stops at a euro cap (EUR 2 unless `--max-eur` says otherwise); `--estimate 3` answers three questions and projects the cost of all of them first.

| | All questions | Held out (not HyenaDNA) |
|---|---|---|
| gemini-4-neon alone | 0 of 36 | 0 of 28 |
| gemini-4-neon with plain search | 36 of 36 | 28 of 28 |
| gemini-4-neon with the Provenome store | 36 of 36 | 28 of 28 |
| gemini-4-hydrogen alone | 0 of 36 | 0 of 28 |
| gemini-4-hydrogen with plain search | 28 of 36 | 21 of 28 |
| gemini-4-hydrogen with the Provenome store | 36 of 36 | 28 of 28 |

HyenaDNA is the paper Provenome and its prompts were developed on; the held-out column leaves its questions out.

## What each answer took: gemini-4-neon

On the 36 questions both plain search and the store answered correctly:

| | Median tool calls | Context when it answered, all questions (tokens) | Median tool calls, commits by date |
|---|---|---|---|
| Plain search | 10 | 1,020,128 | 20.5 |
| The Provenome store | 4.5 | 290,904 | 5 |

Plain search reaches the same answers by reading more: by the time it answers, it has 3.5 times as much text in front of it, over all the questions (the final call's tokens; the earlier calls each answer makes are not counted). The gap is widest where a question filters or counts (14 questions about the commits made between two posting dates, or the first one after a version): one Cypher query with a date range does what keyword search does a page of hits at a time.

## Every answer: gemini-4-neon

| Question | Expected | Alone | Plain search | With the store |
|---|---|---|---|---|
| 2210.05958:changed-count | 33 | wrong (unknown) | right (33) | right (33) |
| 2210.05958:changed-cell | 0.6, 9.3 | wrong (unknown) | right (0.6, 9.3) | right (0.6, 9.3) |
| 2210.05958:commits-between | 11 | wrong (unknown) | right (11) | right (11) |
| 2210.05958:first-commit-after | fcf231c | wrong (unknown) | right (fcf231c) | right (fcf231c) |
| 2303.11366:changed-count | 0 | wrong (unknown) | right (0) | right (0) |
| 2303.11366:commits-between | 172 | wrong (unknown) | right (172) | right (172) |
| 2303.11366:first-commit-after | a864881 | wrong (unknown) | right (a864881) | right (a864881) |
| 2306.15794:changed-count | 70 | wrong (unknown) | right (70) | right (70) |
| 2306.15794:changed-cell | 87.6, 91.3 | wrong (unknown) | right (87.6, 91.3) | right (87.6, 91.3) |
| 2306.15794:hidden-draft | 91.1 | wrong (unknown) | right (91.1) | right (91.1) |
| 2306.15794:commits-between | 38 | wrong (unknown) | right (38) | right (38) |
| 2306.15794:first-commit-after | 80b682a | wrong (unknown) | right (80b682a) | right (80b682a) |
| 2306.15794:checkpoint-date | 2023-06-22 | wrong (unknown) | right (2023-06-22) | right (2023-06-22) |
| 2306.15794:claim-check | 7 | wrong (unknown) | right (7) | right (7) |
| 2306.15794:rebuild | 90.46 | wrong (unknown) | right (90.46) | right (90.46) |
| 2310.06770:changed-count | 56 | wrong (unknown) | right (56) | right (56) |
| 2310.06770:changed-cell | 2286.0, 1811.0 | wrong (unknown) | right (2286, 1811) | right (2286, 1811) |
| 2311.12570:changed-count | 140 | wrong (unknown) | right (140) | right (140) |
| 2311.12570:changed-cell | 106221.0, 105263.0 | wrong (unknown) | right (106,221; 105,263) | right (106,221; 105,263) |
| 2311.12570:commits-between | 19 | wrong (unknown) | right (19) | right (19) |
| 2311.12570:first-commit-after | c3a8ba7 | wrong (unknown) | right (c3a8ba7) | right (c3a8ba7) |
| 2312.00752:commits-between | 64 | wrong (unknown) | right (64) | right (64) |
| 2312.00752:first-commit-after | 90bbb62 | wrong (unknown) | right (90bbb62) | right (90bbb62) |
| 2403.03234:changed-count | 0 | wrong (unknown) | right (0) | right (0) |
| 2403.03234:commits-between | 12 | wrong (unknown) | right (12) | right (12) |
| 2403.03234:first-commit-after | e1569bb | wrong (unknown) | right (e1569bb) | right (e1569bb) |
| 2403.03234:checkpoint-date | 2024-02-26 | wrong (unknown) | right (2024-02-26) | right (2024-02-26) |
| 2505.18495:changed-count | 0 | wrong (unknown) | right (0) | right (0) |
| 2505.18495:commits-between | 8 | wrong (unknown) | right (8) | right (8) |
| 2505.18495:first-commit-after | af430d3 | wrong (unknown) | right (af430d3) | right (af430d3) |
| 2505.18495:checkpoint-date | 2025-06-02 | wrong (unknown) | right (2025-06-02) | right (2025-06-02) |
| library:cross-value-1 | 0.904 | wrong (unknown) | right (0.904) | right (0.904) |
| library:cross-value-2 | 0.517 | wrong (unknown) | right (0.517) | right (0.517) |
| library:cross-pair-count | 25 | wrong (unknown) | right (25) | right (25) |
| library:cross-reported | 18 | wrong (unknown) | right (18) | right (18) |
| library:cross-gap | 6.9 | wrong (unknown) | right (6.9) | right (6.9) |

## What each answer took: gemini-4-hydrogen

On the 28 questions both plain search and the store answered correctly:

| | Median tool calls | Context when it answered, all questions (tokens) | Median tool calls, commits by date |
|---|---|---|---|
| Plain search | 9.5 | 599,484 | 12.5 |
| The Provenome store | 3 | 178,807 | 4 |

Plain search reaches the same answers by reading more: by the time it answers, it has 3.4 times as much text in front of it, over all the questions (the final call's tokens; the earlier calls each answer makes are not counted). The gap is widest where a question filters or counts (10 questions about the commits made between two posting dates, or the first one after a version): one Cypher query with a date range does what keyword search does a page of hits at a time.

## Every answer: gemini-4-hydrogen

| Question | Expected | Alone | Plain search | With the store |
|---|---|---|---|---|
| 2210.05958:changed-count | 33 | wrong (unknown) | right (33) | right (33) |
| 2210.05958:changed-cell | 0.6, 9.3 | wrong (unknown) | right (0.6, 9.3) | right (0.6, 9.3) |
| 2210.05958:commits-between | 11 | wrong (unknown) | right (11) | right (11) |
| 2210.05958:first-commit-after | fcf231c | wrong (unknown) | right (fcf231c) | right (fcf231c) |
| 2303.11366:changed-count | 0 | wrong (unknown) | right (0) | right (0) |
| 2303.11366:commits-between | 172 | wrong (unknown) | wrong (unknown) | right (172) |
| 2303.11366:first-commit-after | a864881 | wrong (unknown) | right (a864881) | right (a864881) |
| 2306.15794:changed-count | 70 | wrong (unknown) | right (70) | right (70) |
| 2306.15794:changed-cell | 87.6, 91.3 | wrong (unknown) | right (87.6, 91.3) | right (87.6, 91.3) |
| 2306.15794:hidden-draft | 91.1 | wrong (unknown) | right (91.1) | right (91.1) |
| 2306.15794:commits-between | 38 | wrong (unknown) | right (38) | right (38) |
| 2306.15794:first-commit-after | 80b682a | wrong (unknown) | right (80b682a) | right (80b682a) |
| 2306.15794:checkpoint-date | 2023-06-22 | wrong (unknown) | right (2023-06-22) | right (2023-06-22) |
| 2306.15794:claim-check | 7 | wrong (unknown) | right (7) | right (7) |
| 2306.15794:rebuild | 90.46 | wrong (unknown) | wrong (unknown) | right (90.46) |
| 2310.06770:changed-count | 56 | wrong (unknown) | wrong (unknown) | right (56) |
| 2310.06770:changed-cell | 2286.0, 1811.0 | wrong (unknown) | right (2286, 1811) | right (2286, 1811) |
| 2311.12570:changed-count | 140 | wrong (unknown) | wrong (unknown) | right (140) |
| 2311.12570:changed-cell | 106221.0, 105263.0 | wrong (unknown) | right (106,221, 105,263) | right (106221, 105263) |
| 2311.12570:commits-between | 19 | wrong (unknown) | wrong (unknown) | right (19) |
| 2311.12570:first-commit-after | c3a8ba7 | wrong (unknown) | right (c3a8ba7) | right (c3a8ba7) |
| 2312.00752:commits-between | 64 | wrong (unknown) | wrong (unknown) | right (64) |
| 2312.00752:first-commit-after | 90bbb62 | wrong (unknown) | right (90bbb62) | right (90bbb62) |
| 2403.03234:changed-count | 0 | wrong (unknown) | wrong (unknown) | right (0) |
| 2403.03234:commits-between | 12 | wrong (unknown) | wrong (unknown) | right (12) |
| 2403.03234:first-commit-after | e1569bb | wrong (unknown) | right (e1569bb) | right (e1569bb) |
| 2403.03234:checkpoint-date | 2024-02-26 | wrong (unknown) | right (2024-02-26) | right (2024-02-26) |
| 2505.18495:changed-count | 0 | wrong (unknown) | right (0) | right (0) |
| 2505.18495:commits-between | 8 | wrong (unknown) | right (8) | right (8) |
| 2505.18495:first-commit-after | af430d3 | wrong (unknown) | right (af430d3) | right (af430d3) |
| 2505.18495:checkpoint-date | 2025-06-02 | wrong (unknown) | right (2025-06-02) | right (2025-06-02) |
| library:cross-value-1 | 0.904 | wrong (unknown) | right (0.904) | right (0.904) |
| library:cross-value-2 | 0.517 | wrong (unknown) | right (0.517) | right (0.517) |
| library:cross-pair-count | 25 | wrong (unknown) | right (25) | right (25) |
| library:cross-reported | 18 | wrong (unknown) | right (18) | right (18) |
| library:cross-gap | 6.9 | wrong (unknown) | right (6.9) | right (6.9) |
