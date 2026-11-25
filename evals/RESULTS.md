# Evaluation results

Run 2026-11-25T22:14:05Z through gemini-4-neon on Google Cloud, 29 questions.

Each question is about a fact a model cannot know from training: a value in one arXiv version, a commit count between two posting dates, a hidden LaTeX draft. Its answer comes from the Cypher query kept beside it in `questions.json`. The model answers every question twice, once alone and once with two read-only tools on the paper's Relate store, and ends with a `FINAL:` line that code grades. Questions cover only the stores committed to the repository, so anyone can rerun them with `python -m provenome.evaluate run`.

With the store, the median answer took 4 queries and 27 seconds.

| | Correct |
|---|---|
| gemini-4-neon alone | 0 of 29 |
| gemini-4-neon with the Provenome store | 29 of 29 |

| Question | Expected | Alone | With the store |
|---|---|---|---|
| 2210.05958:changed-count | 33 | wrong (unknown) | right (33) |
| 2210.05958:changed-cell | 0.6, 9.3 | wrong (unknown) | right (0.6, 9.3) |
| 2210.05958:commits-between | 11 | wrong (unknown) | right (11) |
| 2210.05958:first-commit-after | fcf231c | wrong (unknown) | right (fcf231c) |
| 2303.11366:changed-count | 0 | wrong (unknown) | right (0) |
| 2306.15794:changed-count | 70 | wrong (unknown) | right (70) |
| 2306.15794:changed-cell | 87.6, 91.3 | wrong (unknown) | right (87.6, 91.3) |
| 2306.15794:hidden-draft | 91.1 | wrong (unknown) | right (91.1) |
| 2306.15794:commits-between | 38 | wrong (unknown) | right (38) |
| 2306.15794:first-commit-after | 80b682a | wrong (unknown) | right (80b682a) |
| 2306.15794:checkpoint-date | 2023-06-22 | wrong (unknown) | right (2023-06-22) |
| 2306.15794:claim-check | 7 | wrong (unknown) | right (7) |
| 2306.15794:rebuild | 90.46 | wrong (unknown) | right (90.46) |
| 2310.06770:changed-count | 56 | wrong (unknown) | right (56) |
| 2310.06770:changed-cell | 2286.0, 1811.0 | wrong (unknown) | right (2286, 1811) |
| 2311.12570:changed-count | 140 | wrong (unknown) | right (140) |
| 2311.12570:changed-cell | 106221.0, 105263.0 | wrong (unknown) | right (106,221, 105,263) |
| 2311.12570:commits-between | 19 | wrong (unknown) | right (19) |
| 2311.12570:first-commit-after | c3a8ba7 | wrong (unknown) | right (c3a8ba7) |
| 2312.00752:commits-between | 64 | wrong (unknown) | right (64) |
| 2312.00752:first-commit-after | 90bbb62 | wrong (unknown) | right (90bbb62) |
| 2403.03234:changed-count | 0 | wrong (unknown) | right (0) |
| 2403.03234:commits-between | 12 | wrong (unknown) | right (12) |
| 2403.03234:first-commit-after | e1569bb | wrong (unknown) | right (e1569bb) |
| 2403.03234:checkpoint-date | 2024-02-26 | wrong (unknown) | right (2024-02-26) |
| 2505.18495:changed-count | 0 | wrong (unknown) | right (0) |
| 2505.18495:commits-between | 8 | wrong (unknown) | right (8) |
| 2505.18495:first-commit-after | af430d3 | wrong (unknown) | right (af430d3) |
| 2505.18495:checkpoint-date | 2025-06-02 | wrong (unknown) | right (2025-06-02) |
