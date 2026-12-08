<!-- README open items (clear each line when done, delete the block when empty):
- Video link: the finished demo, after the unlisted YouTube upload on submission day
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
  and links <b>each number in its tables</b> to the versions, commits, hidden drafts and checks that explain it,<br>
  and to <b>the same result in every other paper</b> that reports it. Click a number and its whole history opens.
</p>

<p align="center">
  <b>Context, connected</b>&nbsp;·&nbsp;Relate by Neo4j Hackathon 2026&nbsp;·&nbsp;Public papers only, read-only agent
</p>
<p align="center">
  <b>Live:</b> <a href="https://provenome.web.app">provenome.web.app</a>&nbsp;·&nbsp;<b>Run:</b> <code>./run.sh</code>&nbsp;·&nbsp;<b>Video:</b> <i>link on submission</i>&nbsp;·&nbsp;<b>Devpost:</b> <i>link on submission</i>
</p>

<p align="center">
  <a href="#how-it-works-in-four-steps"><b>◆ See how it works in four steps&nbsp;→</b></a>&nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="#the-journey">The journey</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Relate_1.5.0-one_file_per_paper-018BFF" alt="Relate 1.5.0, one single-file store per paper">
  <img src="https://img.shields.io/badge/tests-92_passing-2ea043" alt="92 tests passing">
  <img src="https://img.shields.io/badge/library-8_papers%2C_16.8_MB-DD611C" alt="Library of 8 papers, 16.8 MB">
  <img src="https://img.shields.io/badge/API_key-only_for_Ask-5D6B7A" alt="An API key is needed only for Ask">
  <img src="https://img.shields.io/badge/agent-read--only_Cypher-5D6B7A" alt="The agent only reads, through Cypher">
</p>

<p align="center">
  <img src="assets/readme/hero.gif" width="86%" alt="Someone pastes the arXiv id 2106.09685 into Add a paper and Provenome reads LoRA in seconds, ticking off each stage from finding every arXiv version to writing the Relate store, then opens the paper: 12 numbers changed across 2 versions and 13 commits between them. They switch to HyenaDNA, open Table 4.1 and click Coding vs Intergenomic, where the panel shows 87.6 (+3.5) in version 1, 91.3 in version 2, a hidden draft of 91.1 and a laptop rebuild at 90.5. The Graph tab then draws the Relate nodes around that one number: its versions, its table, and the checks that flag it.">
</p>

---

## For judges

| Criterion | Where to look |
|---|---|
| Relate and connected context (30) | [How it uses Relate](#how-it-uses-relate): one single-file store per paper in [`store/`](./store/), a library store linking the same result across papers, the census library ([`census/library.rl`](./census/library.rl), 93 papers) and a ledger store of every answer. Every panel on the site shows the Cypher it ran; Explore runs your own, on the server or in the browser tab through Relate's WebAssembly build. Gemini 4 Hydrogen answered all 36 evaluation questions with the store and 28 with a keyword search over the same facts ([`evals/RESULTS.md`](./evals/RESULTS.md)); held to five queries per answer, Gemini 4 Neon answered 34 with the store and 29 with keyword search ([`evals/EQUAL_BUDGET.md`](./evals/EQUAL_BUDGET.md)). |
| Functionality and completeness (25) | `./run.sh`, then Add a paper with any arXiv id (LoRA reads in about 10 seconds). 92 tests run on Linux and macOS with Python 3.11 to 3.13 on every push. Or open [provenome.web.app](https://provenome.web.app) with nothing installed. |
| Usefulness (20) | [Use case](#use-case) and [What it found in 93 papers](#what-it-found-in-93-papers): for reviewers, for anyone choosing a model by its benchmark table, and for authors before they post a new version (`provenome check`). |
| Documentation and reproducibility (15) | [Setup and run](#setup-and-run). The 36 evaluation questions keep the Cypher behind each answer ([`evals/questions.json`](./evals/questions.json)); `python -m provenome.evaluate run` repeats the evaluation with your own Gemini key (`PROVENOME_GEMINI_MODEL` picks the model), and `--budget 5` the equal-budget test. |
| Creativity (10) | Every number of a published paper across its arXiv versions, the drafts its LaTeX hides, and the same result across papers; agents' answers kept with the numbers they read. |

## Use case

You are reviewing a machine-learning paper, teaching from it, or choosing a model by its benchmark table, and you need to know where a number in that table came from. ICLR 2026 alone received 19,525 submissions, nearly three times as many as two years earlier. The paper has several versions on arXiv and its numbers were updated between them, often for good reasons: a bug fixed, a longer run, a new seed. The code is on GitHub, the checkpoint on Hugging Face, the questions people asked in the repository's issues. Answering one question, "where did 91.3 come from?", means opening six sites and lining up their dates by hand.

Provenome does that lining up once and keeps it. It reads the paper's own LaTeX source for every version, so it sees what the PDF hides: the cell the authors put in bold, the margin they printed beside it, and the tables they commented out. It joins each number to the commits, checkpoint revisions and issues that sit between the versions where it changed, and it tests the arithmetic that numbers made from other numbers must obey.

On HyenaDNA (NeurIPS 2023), the paper this project was built against, it finds by itself that 70 printed values were updated between v1 and v2; that the v1 abstract's "all 8 datasets" is not borne out by its own Table 4.1; that the margin printed beside 87.6 differs from the gap to the next-best value; that v2's LaTeX source keeps a commented-out draft in which the same cell reads 91.1 (+3.5); and that 38 commits landed on the code between the two versions. Each of these is a node or a relationship you can click, and query.

## How it works, in four steps

1. **Paste a paper.** Provenome asks arXiv for every version with its date, and downloads each version’s LaTeX source.
2. **Read every table, printed and hidden.** It parses each table into cells, keeps bold marks and printed margins, finds tables that were commented out, and matches every number across versions, even when a column is renamed.
3. **Join the code.** It reads the repository’s full commit history, its issues and the Hugging Face checkpoints the code links to, so anything that changed between two versions sits beside the number that moved.
4. **Check and explore.** Six checks test the paper’s own arithmetic. You browse the tables as grids, open any number’s history, its graph and the Cypher behind it, and ask questions in plain English.

## What moves on the screen

"Add a paper" shows the nine stages ticking off live, each with what it found ("368 numbers in 16 tables; 70 changed between versions"). The Numbers page draws each table as the paper printed it; changed cells carry their earlier value struck through, and the switch at the top redraws the whole site as of any version. Clicking a cell opens its history: a card per version, the hidden draft if there is one, the rebuild if someone attached one, the checks that fire on it, and a Graph tab that draws its neighbourhood in the store. Across papers lists every result that two papers share, with a search over every table in the library, and Explore draws a store’s schema and runs your own Cypher on it, on the server or, with This tab, in Relate’s WebAssembly build inside the page. Ask answers in plain words and lists, under each answer, the numbers its queries read; a number’s panel lists the answers that read it.

## What it found in 93 papers

Provenome read every ICLR 2024 oral paper with an arXiv copy (71 of 86) and 22 DNA language models, with the benchmarks and architectures they build on. The full results are in [`census/RESULTS.md`](./census/RESULTS.md) and on the site’s Census page.

- **27 of the 65 papers whose tables can be compared across versions updated at least one printed number: 833 numbers in all.** arXiv’s comment line describes none of these updates, so a reader has to compare versions to find them.
- **6 papers keep a commented-out draft that disagrees with the printed value** (37 numbers), and 3 fail a check on their own arithmetic.
- **476 results appear in two or more papers.** Twelve later papers report HyenaDNA’s results, 182 values in all, most of them measurements of their own; 6 match HyenaDNA’s printed values. Before you build on a published number, Provenome shows you the numbers the rest of the field reports for it.

## How it uses Relate

- **Mode:** single file. Each paper is one store, `store/<arxiv-id>.rl`, and `store/library.rl` links them; it is rebuilt from the paper stores in under a second when the server starts or a paper is added. `store/ledger.rl` keeps every answer Ask has given, rebuilt from `store/answers/` the same way. Explore also runs Relate’s browser build (`@relate/relate-wasm` 1.5.0), which holds a graph in memory, so the page replays a load script exported from the store (`provenome/snapshot.py`); HyenaDNA’s store loads in about a second.
- **Why this mode:** a paper’s whole history fits in one file you can commit, email to a co-reviewer or attach to a review. It opens in milliseconds with no server, the site and the agent open it read-only, and the pipeline writes a fresh file and renames it into place, which respects Relate’s one-writer rule.
- **What the graph models:** `Paper`, `Version`, `Table`, `Number`, `Claim`, `Check`, `Repo`, `Commit`, `File`, `Issue`, `Checkpoint`, `Revision`, `Rebuild` and `Note`, joined by `VALUE_IN` and `DRAFT_IN` (a number’s printed and hidden values per version), `OF`, `IN`, `CITES`, `FLAGS`, `TOUCHES`, `MENTIONS`, `REVISION`, `REBUILDS` and `ABOUT`. The question only a traversal answers: for this number, which versions disagree, which commits and checkpoint revisions fall between them, which issues name its table, and which claims rest on that table. That is four hops with a time filter on every one. The library store adds `Result`, `Report`, `Name` and `Table` nodes: each paper’s value for the same result is a `Report` `OF` that `Result`, and `SAME_RESULT {verdict}` compares another paper’s report with every version of the paper that introduced the method. The ledger store holds each answer: `Answer` `RAN` `Query` `READ` `Number`, each number with its value `VALUE_IN` every version, and `AS_OF` the version that was current when the question was asked. So one query lists the answers given before a version that changed a number they read: the answers to ask again.
- **Relate features in use:** Cypher with `UNWIND` batches, `EXISTS` subqueries and `UNION`; a full-text (BM25) index over every table’s caption and row and column names, searched and then traversed in one statement (`SEARCH t IN (FULLTEXT INDEX table_text FOR $text LIMIT 25)`, then `MATCH (t)-[:IN]->(p:Paper)`); the schema procedures behind the Explore page; uniqueness constraints and an index on commit dates; read-only connections, which the engine enforces, so the agent’s write attempts are refused by Relate itself; and the WebAssembly build in the page, checked against Python on every push: 136 queries return the same rows in the same order in both (`tests/test_browser.py`).

<p align="center">
  <img src="assets/readme/schema.png" width="88%" alt="The schema of HyenaDNA's store as the Explore page draws it: 14 labels and 14 relationship types with their counts. Paper, Version, Claim and Check across the top; Table, Number (368) and Rebuild in the middle, with OF 368 from Number to Table and VALUE_IN 538 and DRAFT_IN 32 from Number to Version; Note between; Repo, Issue (76), Commit (44), Checkpoint (7), File and Revision along the bottom, with MENTIONS 341 from Issue to Table and TOUCHES 118 from Commit to File.">
</p>

## Architecture

| Layer | What |
|---|---|
| Site (`web/`) | Library, Add a paper, Across papers (the same result in every paper that reports it), Census (what Provenome found across 93 papers, `census/RESULTS.md`), Ledger (every Ask answer and the numbers it read), and per paper: Overview, Numbers, Timeline, Checks, Rebuilds, Ask, Explore. Shows the Cypher behind every panel; Explore draws the store’s schema and runs your own Cypher on it, on the server (read-only) or in the tab (Relate’s WebAssembly build in a web worker). |
| API (`provenome/api.py`) | Opens a paper’s store read-only for each request, runs Cypher, returns the answer with its queries. Runs ingestion jobs in the background. |
| Agent (`provenome/ask.py`) | Optional. Gemini with read-only Cypher on the paper’s store and the library store, on your own key: Gemini 4 Neon by default, Gemini 4 Hydrogen or another Gemini model if you choose. Every answer goes into the ledger store with its queries and the numbers they read. |
| Relate | One single-file store per paper: every number, version, draft, claim, check, commit, issue and checkpoint, and how they connect. The same graph loads into Relate’s WebAssembly build in the browser. |
| Pipeline (`provenome/`) | Reads arXiv, the LaTeX source, git, GitHub and Hugging Face; matches numbers across versions; runs the checks; writes the store. |

Read it from the bottom. The pipeline is ordinary code: it fetches, parses, matches and checks, and it is the only thing that writes. Relate holds the result. The API and the site read it, and every panel shows the query it ran. The agent sits beside the site, reads the same store through the same read-only door, and returns its queries with its answer so you can check them.

**Code writes the graph and runs every check; the model only reads it, through queries you can see.**

## Setup and run

```bash
# only for Ask: copy the example settings and fill in one key (see below)
cp .env.example .env

# set up and serve the site and API on http://localhost:8000; needs Python 3.11 or newer and no Node
# (CI runs this on Linux and macOS with Python 3.11, 3.12 and 3.13 on every push)
./run.sh

# add any arXiv paper from the command line (or use "Add a paper" in the site); LoRA takes about 10 seconds
.venv/bin/python -m provenome ingest 2106.09685

# query a store yourself
.venv/bin/python -c "import relate; c = relate.connect('store/2306.15794.rl', read_only=True); print([dict(r) for r in c.execute('MATCH (n:Number) WHERE n.changed RETURN count(n) AS changed')])"

# for a paper's authors, before posting a new version: what changed since arXiv, and the checks (exit 1 if one fails)
.venv/bin/python -m provenome check path/to/latex --against 2306.15794

# give an AI agent read-only access to the library over MCP (Claude Code shown; any MCP client works)
claude mcp add provenome -- "$PWD/mcp.sh"

# the tests, including the HyenaDNA scorecard
.venv/bin/python -m pytest tests
```

The MCP server (`provenome/mcp_server.py`) offers ten read-only tools that call the same functions as the site: `list_papers`, `paper_overview`, `find_numbers`, `number_history`, `paper_checks`, `search_library`, `shared_results`, `census_summary`, `get_schema` and `read_cypher`. Every answer carries the Cypher it ran. For Claude Desktop, add `"provenome": {"command": "/path/to/Provenome/mcp.sh"}` under `mcpServers` in its configuration file.

No account, key or server is needed for anything except Ask: the committed stores open offline, and adding a paper only needs the network. **Ask runs on Gemini, with your own key.** Put one line in `.env` (copied from [`.env.example`](./.env.example)), then run `./run.sh` again:

| Route | Model | Where the key goes |
|---|---|---|
| Gemini API | Gemini 4 Neon (`gemini-4-neon`) | `GEMINI_API_KEY=`, a key from aistudio.google.com/apikey |
| Google Cloud, Vertex AI | Gemini 4 Neon (`gemini-4-neon`) | `PROVENOME_GCP_PROJECT=`, your project, signed in with `gcloud auth application-default login` |

`PROVENOME_GEMINI_MODEL=gemini-4-hydrogen` switches to Gemini 4 Hydrogen, the evaluation's second model, at half Neon's price. Every model call is counted from Google's own usage figures, and each answer stops at EUR 0.50 (`provenome/spend.py`). Without a key, Ask shows the answers saved in [`store/answers/`](./store/answers/), each with the Cypher it ran, and [provenome.web.app](https://provenome.web.app) answers live, up to 40 questions or EUR 2 a day.

## Where the data lives

The persistent Relate stores are in [`store/`](./store/), committed so you can open and query them without running anything else: eight papers, 9,833 nodes, 33,331 relationships and 6,593 numbers, 16.8 MB in all (counted on 8 December 2026).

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

Sources: arXiv metadata (CC0) and each version’s LaTeX source, with the licence each paper’s authors chose on arXiv recorded in its store; the GitHub repositories’ commit history and issues; the Hugging Face model API. The stores keep short excerpts of these (captions, commit messages, issue titles) under their authors’ own licences. Material that code cannot find, such as HyenaDNA’s two laptop rebuilds and nine notes checked by hand, sits in [`store/attachments/`](./store/attachments/) and always names its source: the hand check itself, the rebuild script and its run logs are in [`evidence/hyenadna/`](./evidence/hyenadna/). Any store also opens in Neo4j Browser through Relate's command-line tool, which its documentation installs separately from the Python package: `relate serve --database store/2306.15794.rl --bolt 7687 --read-only`, then connect https://browser.neo4j.io to `neo4j://127.0.0.1:7687` (from Relate's guide; not part of the tests here). Downloads are cached in `.cache/`, which is not committed. `evals/questions.json` holds 36 questions about the committed papers, each with the Cypher query that produced its answer, and [`evals/RESULTS.md`](./evals/RESULTS.md) holds each model’s latest full run.

## The journey

Provenome started on 24 November 2026 with one paper checked by hand. Both HyenaDNA PDFs were compared cell by cell, the repository’s commits and issues were read, and one number was rebuilt on a laptop from public parts: Coding vs Intergenomic came out at 90.46 ± 0.06 over three seeds, against 87.6 printed in v1 and 91.3 in v2 ([`evidence/hyenadna/`](./evidence/hyenadna/), with the script and every epoch’s log).

A page made by hand proves nothing about the next paper, so the next day it became a pipeline for any arXiv id, with HyenaDNA as the test it must pass (`tests/test_hyenadna.py`). Reading the LaTeX source in place of the PDF changed what it could find: v2’s source keeps a commented-out draft of Table 4.1 that reads 91.1 (+3.5), exactly 87.6 + 3.5, consistent with a cell corrected between the versions.

Then it was measured. On 36 questions about facts no model could know, Gemini 4 Neon answered none alone and all 36 with the store. Given the same facts as text behind a keyword search it answered them too, with twice the tool calls and 3.5 times as much text read by the time it answered ([`evals/RESULTS.md`](./evals/RESULTS.md)). Gemini 4 Hydrogen, at half Neon's price, also answered none alone and all 36 with the store, but only 28 with keyword search: on four commit counts, three counts of changed numbers and the HyenaDNA rebuild, the search gave up after a median of 38 searches, where the store needed a median of 7.5 queries. Held to the same five queries per answer, the store answered 34 and keyword search 29: the search ran out on counts, mostly of commits between two posting dates, while none of the store's answers was wrong and its other two timed out at Google ([`evals/EQUAL_BUDGET.md`](./evals/EQUAL_BUDGET.md)). The census read 93 papers in 34 minutes with none failing ([`census/RESULTS.md`](./census/RESULTS.md)).

## What this is not

- **A verdict on why a number moved.** Provenome shows what changed in the same window: commits, checkpoint revisions, drafts, issues. It labels these as candidates and leaves the cause to the authors.
- **An automatic rebuild.** Rebuilds need the model’s compute; Provenome holds the ones a reviewer attaches, with their settings and source.
- **A complete table reader.** It reads tables from LaTeX. Tables drawn inside figures, single commented-out cells, and papers with no LaTeX source on arXiv are not read yet (those papers still get versions, code and checkpoints).
- **A benchmark against other products.** The evaluation asks 36 questions about 8 papers, generated from the stores themselves. It measures whether the store holds answers a model cannot know, and what the graph saves over the same facts behind a keyword search.

## Repo layout

```
provenome/          the pipeline, the checks, the Relate writer, the API and the agent
  sources/          arXiv, GitHub and Hugging Face
  latex.py          tables from LaTeX, printed and commented out
  align.py          each number matched across versions
  library.py        store/library.rl: the same result across papers, and full-text search
  ledger.py         store/ledger.rl: every Ask answer, its queries and the numbers they read
  snapshot.py       a store as a load script for Relate’s WebAssembly build in the browser
  mcp_server.py     the library for AI agents over MCP (./mcp.sh starts it)
  check.py          a draft checked before posting: changes since arXiv, and the checks
web/                the site: React, TypeScript, Vite (web/dist, the built site, is committed)
  src/relate/       Relate’s WebAssembly build in a web worker, for Explore’s This tab
store/              one Relate store per paper, committed for judges
  attachments/      rebuilds and hand-checked notes, each with its source
  answers/          Ask answers saved with the Cypher they ran, shown when no key is set
evals/              questions about the papers, with the Cypher behind each answer
evidence/hyenadna/  the hand check of HyenaDNA, and the laptop rebuild’s script and run logs
census/             the 93-paper census: the paper list, the scripts and the results
tests/              the store, API, library and census, the table reader, the browser build, and the HyenaDNA scorecard
docs/SPEC.md        the design: pipeline stages, graph model, checks and API
run.sh              one command: set up and serve on port 8000
Dockerfile, deploy/  the hosted copy: Cloud Run behind Firebase Hosting
assets/readme/      the logo, the GIF and the schema figure above
```

## Stack

| Layer | Technology |
|---|---|
| Graph | Relate by Neo4j 1.5.0, single-file stores, Cypher; `@relate/relate-wasm` 1.5.0 in the browser |
| Pipeline and API | Python, FastAPI, httpx, rapidfuzz, git |
| Site | React 18, TypeScript, Vite, dagre (graph layout), lucide icons, Figtree |
| Agent (optional) | Gemini 4 Neon or Gemini 4 Hydrogen through google-genai, on the Gemini API or Vertex AI |
| Sources | arXiv OAI-PMH and e-prints, GitHub, Hugging Face |

## License

[Apache-2.0](./LICENSE). Open source and free for commercial use.

---

<p align="center">
  <sub>Every number keeps its versions, its drafts and its code. The model reads; code writes.<br>
  Faith Ogundimu&nbsp;·&nbsp;Relate by Neo4j Hackathon&nbsp;·&nbsp;December 2026</sub>
</p>
