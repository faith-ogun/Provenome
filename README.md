<!-- README open items (clear each line when done, delete the block when empty):
- Video link: 1 to 2 minute demo, after filming
- Devpost link: after submission (not before Faith says: the project gallery is public)
-->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/provenome-logo-reversed.png">
    <img src="assets/readme/provenome-logo.png" width="480" alt="Provenome, the history behind every number in a machine-learning paper">
  </picture>
</p>

<p align="center"><i>every number in a paper has a history</i></p>

<p align="center">
  Paste any arXiv paper. Provenome reads <b>every version’s LaTeX source</b>, its code, its issues and its checkpoints,<br>
  and links <b>each number in its tables</b> to the versions, commits, hidden drafts and checks that explain it.<br>
  <b>One Relate file per paper.</b> Click a number and its whole history opens.
</p>

<p align="center">
  <b>Context, connected</b>&nbsp;·&nbsp;Relate by Neo4j Hackathon 2026&nbsp;·&nbsp;Public papers only, read-only agent
</p>
<p align="center">
  <b>Run:</b> <code>./run.sh</code>&nbsp;·&nbsp;<b>Video:</b> <i>link on submission</i>&nbsp;·&nbsp;<b>Devpost:</b> <i>link on submission</i>
</p>

<p align="center">
  <a href="#how-it-works-in-four-steps"><b>◆ See how it works in four steps&nbsp;→</b></a>&nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="#the-journey">The journey</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Relate_1.3.0-one_file_per_paper-018BFF" alt="Relate 1.3.0, one single-file store per paper">
  <img src="https://img.shields.io/badge/tests-42_passing-2ea043" alt="42 tests passing">
  <img src="https://img.shields.io/badge/library-8_papers%2C_16.8_MB-DD611C" alt="Library of 8 papers, 16.8 MB">
  <img src="https://img.shields.io/badge/API_keys-none_needed-5D6B7A" alt="No API keys needed">
  <img src="https://img.shields.io/badge/agent-read--only_Cypher-5D6B7A" alt="The agent only reads, through Cypher">
</p>

<p align="center">
  <img src="assets/readme/hero.gif" width="86%" alt="Someone pastes the arXiv id 2106.09685 into Add a paper and Provenome reads LoRA in seconds, ticking off each stage from finding every arXiv version to writing the Relate store, then opens the paper: 12 numbers changed across 2 versions and 13 commits between them. They switch to HyenaDNA, open Table 4.1 and click Coding vs Intergenomic, where the panel shows 87.6 (+3.5) in version 1, 91.3 in version 2, a hidden draft of 91.1 and a laptop rebuild at 90.5. The Graph tab then draws the Relate nodes around that one number: its versions, its table, and the checks that flag it.">
</p>

---

## Use case

You are reviewing a machine-learning paper, or building on its benchmark, and you need to know whether a number in its table is real. The paper has three versions on arXiv. The numbers moved between them, and nobody said why. The code is on GitHub, the checkpoint on Hugging Face, the complaints in the repository's issues, and the settings that produced the table were never published. Answering one question, "where did 91.3 come from?", means opening six sites and lining up their dates by hand.

Provenome does that lining up once and keeps it. It reads the paper's own LaTeX source for every version, so it sees what the PDF hides: the cell the authors put in bold, the margin they printed beside it, and the tables they commented out. It joins each number to the commits, checkpoint revisions and issues that sit between the versions where it changed, and it tests the arithmetic that numbers made from other numbers must obey.

On HyenaDNA (NeurIPS 2023), the paper this project was built against, it finds by itself that 70 printed values changed between v1 and v2 with no changelog; that the v1 abstract's claim to be best on all 8 GenomicBenchmarks datasets fails on its own Table 4.1; that the printed margin "87.6 (+3.5)" does not add up; that v2's LaTeX source keeps a commented-out draft in which the same cell reads 91.1 (+3.5); and that 38 commits landed on the code between the two versions. Each of these is a node or a relationship you can click, and query.

## How it works, in four steps

1. **Paste a paper.** Provenome asks arXiv for every version with its date, and downloads each version’s LaTeX source.
2. **Read every table, printed and hidden.** It parses each table into cells, keeps bold marks and printed margins, finds tables that were commented out, and matches every number across versions, even when a column is renamed.
3. **Join the code.** It reads the repository’s full commit history, its issues and the Hugging Face checkpoints the code links to, so anything that changed between two versions sits beside the number that moved.
4. **Check and explore.** Six checks test the paper’s own arithmetic. You browse the tables as grids, open any number’s history, its graph and the Cypher behind it, and ask questions in plain English.

## What moves on the screen

"Add a paper" shows the nine stages ticking off live, each with what it found ("368 numbers in 16 tables; 70 changed between versions"). The Numbers page draws each table as the paper printed it; changed cells carry their earlier value struck through, and the switch at the top redraws the whole site as of any version. Clicking a cell opens its history: a card per version, the hidden draft if there is one, the rebuild if someone attached one, the checks that fire on it, and a Graph tab that draws its neighbourhood in the store.

## How it uses Relate

- **Mode:** single file. Each paper is one store, `store/<arxiv-id>.rl`.
- **Why this mode:** a paper’s whole history fits in one file you can commit, email to a co-reviewer or attach to a review. It opens in milliseconds with no server, the site and the agent open it read-only, and the pipeline writes a fresh file and renames it into place, which respects Relate’s one-writer rule.
- **What the graph models:** `Paper`, `Version`, `Table`, `Number`, `Claim`, `Check`, `Repo`, `Commit`, `File`, `Issue`, `Checkpoint`, `Revision`, `Rebuild` and `Note`, joined by `VALUE_IN` and `DRAFT_IN` (a number’s printed and hidden values per version), `OF`, `IN`, `CITES`, `FLAGS`, `TOUCHES`, `MENTIONS`, `REVISION`, `REBUILDS` and `ABOUT`. The question only a traversal answers: for this number, which versions disagree, which commits and checkpoint revisions fall between them, which issues name its table, and which claims rest on that table. That is four hops with a time filter on every one.
- **Relate features in use:** Cypher with `UNWIND` batches, `EXISTS` subqueries and `UNION`; uniqueness constraints and an index on commit dates; read-only connections, which the engine enforces, so the agent’s write attempts are refused by Relate itself.

## Architecture

| Layer | What |
|---|---|
| Site (`web/`) | Library, Add a paper, Across papers (the same result in every paper that reports it), Census (what Provenome found across 93 papers, `census/RESULTS.md`), and per paper: Overview, Numbers, Timeline, Checks, Rebuilds, Ask, Explore. Shows the Cypher behind every panel; Explore draws the store’s schema and runs your own read-only Cypher on it. |
| API (`provenome/api.py`) | Opens a paper’s store read-only for each request, runs Cypher, returns the answer with its queries. Runs ingestion jobs in the background. |
| Agent (`provenome/ask.py`) | Optional. A language model with two tools, the store’s schema and a read-only Cypher query: Gemini 4 Neon on Google Cloud, or Claude Opus 5.5 with an Anthropic key. |
| Relate | One single-file store per paper: every number, version, draft, claim, check, commit, issue and checkpoint, and how they connect. |
| Pipeline (`provenome/`) | Reads arXiv, the LaTeX source, git, GitHub and Hugging Face; matches numbers across versions; runs the checks; writes the store. |

Read it from the bottom. The pipeline is ordinary code: it fetches, parses, matches and checks, and it is the only thing that writes. Relate holds the result. The API and the site read it, and every panel shows the query it ran. The agent sits beside the site, reads the same store through the same read-only door, and returns its queries with its answer so you can check them.

**Code writes the graph and runs every check; the model only reads it, through queries you can see.**

## Setup and run

```bash
# set up and serve the site and API on http://localhost:8000; needs Python 3.11 or newer and no Node
# (CI runs this on Linux and macOS with Python 3.11, 3.12 and 3.13 on every push)
./run.sh

# add any arXiv paper from the command line (or use "Add a paper" in the site); LoRA takes about 9 seconds
.venv/bin/python -m provenome ingest 2106.09685

# query a store yourself
.venv/bin/python -c "import relate; c = relate.connect('store/2306.15794.rl', read_only=True); print([dict(r) for r in c.execute('MATCH (n:Number) WHERE n.changed RETURN count(n) AS changed')])"

# the tests, including the HyenaDNA scorecard
.venv/bin/python -m pytest tests
```

No account, key or server is needed: the committed stores open offline, and adding a paper only needs the network. Ask is the one optional part. It uses Gemini on Google Cloud (set `PROVENOME_GCP_PROJECT`, signed in with `gcloud auth application-default login`) or Claude through the Anthropic API (set `ANTHROPIC_API_KEY`).

## Where the data lives

The persistent Relate stores are in [`store/`](./store/), committed so you can open and query them without running anything else: eight papers, 9,833 nodes, 33,331 relationships and 6,593 numbers, 16.8 MB in all (counted on 26 November 2026).

| Paper | Versions | Numbers | Changed | Findings |
|---|---|---|---|---|
| HyenaDNA (2306.15794) | 2 | 368 | 70 | 5, two of them failures |
| BEND (2311.12570) | 4 | 3,845 | 140 | 11 |
| SWE-bench (2310.06770) | 3 | 643 | 57 | 1 |
| DHVT (2210.05958) | 2 | 480 | 33 | 1 |
| Caduceus (2403.03234) | 2 | 566 | 0 | 1, a table that was never printed |
| MDM-Prime (2505.18495) | 2 | 310 | 0 | 2 |
| Mamba (2312.00752) | 2 | 325 | 0 | 0 |
| Reflexion (2303.11366) | 4 | 56 | 0 | 0 |

Sources: arXiv metadata (CC0) and each version’s LaTeX source, with the licence each paper’s authors chose on arXiv recorded in its store; the GitHub repositories’ commit history and issues; the Hugging Face model API. The stores keep short excerpts of these (captions, commit messages, issue titles) under their authors’ own licences. Material that code cannot find, such as HyenaDNA’s two laptop rebuilds and nine notes checked by hand, sits in [`store/attachments/`](./store/attachments/) and always names its source. Downloads are cached in `.cache/`, which is not committed. `evals/questions.json` holds 29 questions about the committed papers, each with the Cypher query that produced its answer, and [`evals/RESULTS.md`](./evals/RESULTS.md) holds the last run.

## The journey

The project began on 24 November 2026 as mock-ups on real data, built to choose a direction by looking. The direction was HyenaDNA, checked by hand first: both arXiv PDFs compared cell by cell (14 of 17 HyenaDNA values in Table 4.2 changed, plus 4 of 8 in Table 4.1), the repository’s 44 commits read, and the issues that report failures to reproduce. Then one number was rebuilt on a laptop from public parts only: Coding vs Intergenomic came out at 90.46 ± 0.06 over three seeds after ten epochs, on an Apple M4 in about fifteen minutes a seed, against 87.6 printed in v1 and 91.3 in v2.

The first site showed that one paper, assembled by hand. A paper typed in by hand proves nothing about the next one, so on 25 November the product was rebuilt as a pipeline that takes any arXiv id, with HyenaDNA kept as the test it must pass: `tests/test_hyenadna.py` asks the pipeline to rediscover the hand-checked facts, and it does. Reading the LaTeX source in place of the PDF turned out to matter more than expected. It is how Provenome found the commented-out draft of Table 4.1 that reads 91.1 (+3.5), which is exactly 87.6 + 3.5 and the strongest evidence that v1’s 87.6 was the baseline’s value pasted into the wrong cell.

The checks were tuned against the other papers. The first run flagged 74 bold cells in BEND and 242 "two values" warnings in RealMLP; reading them showed bold that marks the best of one group, and appendix tables run under different settings. The bold check now follows whichever direction a table bolds in and reports one note per table, and the two-values check fires only when the main text and an appendix disagree, which is HyenaDNA’s case. A cold ingest of HyenaDNA, network included, takes 7.6 seconds on the same Mac.

The evaluation came last. Each question asks for a fact a model cannot have learned, such as a cell's value in one arXiv version or the number of commits between two posting dates, and its answer comes from a Cypher query kept beside it. On 25 November 2026 Gemini 4 Neon on Google Cloud answered 29 of 29 correctly with the store and 0 of 29 alone, where it said each time that it did not know; with the store the median answer took 4 queries and 27 seconds. The first run, on 34 questions, scored 32. One miss was a wrong question: Mamba's v1 is on arXiv as a PDF only, so "how many numbers changed since v1" compared nothing, and the set now compares from the first version whose tables were read. The other was RealMLP's change count, where the model used up its 14 tool calls before answering; RealMLP's store is kept out of git, so its questions left the set and anyone who clones the repository can rerun every one. That run also showed that a query the model writes can run for minutes, since Relate has no query timeout, so each one now runs in a child process that is stopped after 20 seconds.

## What this is not

- **A verdict on why a number moved.** Provenome shows what changed in the same window: commits, checkpoint revisions, drafts, issues. It labels these as candidates and leaves the cause to the authors.
- **An automatic rebuild.** Rebuilds need the model’s compute; Provenome holds the ones a reviewer attaches, with their settings and source.
- **A complete table reader.** It reads tables from LaTeX. Tables drawn inside figures, single commented-out cells, and papers with no LaTeX source on arXiv are not read yet (those papers still get versions, code and checkpoints).
- **A comparison with other tools.** The evaluation asks 29 questions about 8 papers, generated from the stores themselves. It measures whether the store holds answers a model cannot know.

## Repo layout

```
provenome/          the pipeline, the checks, the Relate writer, the API and the agent
  sources/          arXiv, GitHub and Hugging Face
  latex.py          tables from LaTeX, printed and commented out
  align.py          each number matched across versions
web/                the site: React, TypeScript, Vite
store/              one Relate store per paper, committed for judges
  attachments/      rebuilds and hand-checked notes, each with its source
evals/              questions about the papers, with the Cypher behind each answer
tests/              the store and API, the table reader, and the HyenaDNA scorecard
docs/SPEC.md        the build spec
run.sh              one command: set up and serve on port 8000
assets/readme/      the logo and the screenshot above
```

## Stack

| Layer | Technology |
|---|---|
| Graph | Relate by Neo4j 1.3.0, single-file stores, Cypher |
| Pipeline and API | Python, FastAPI, httpx, rapidfuzz, git |
| Site | React 18, TypeScript, Vite, lucide icons, Figtree |
| Agent (optional) | Gemini 4 Neon on Vertex AI (google-genai), or Claude Opus 5.5 through the Anthropic SDK tool runner |
| Sources | arXiv OAI-PMH and e-prints, GitHub, Hugging Face |

## License

[Apache-2.0](./LICENSE). Open source and free for commercial use.

---

<p align="center">
  <sub>Every number keeps its versions, its drafts and its code. The model reads; code writes.<br>
  Faith Ogundimu&nbsp;·&nbsp;Relate by Neo4j Hackathon&nbsp;·&nbsp;December 2026</sub>
</p>
