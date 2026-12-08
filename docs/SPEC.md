# Provenome: design

The product: **paste any arXiv paper and get the history of every number in it.** HyenaDNA (arXiv 2306.15794) is the reference case. Its numbers were checked by hand against both arXiv versions, the code repository and a laptop rebuild ([`evidence/hyenadna/`](../evidence/hyenadna/)), and `tests/test_hyenadna.py` requires the pipeline to find the same things by itself.

## What a user does

1. Opens the site (`./run.sh`, then http://localhost:8000, or https://provenome.web.app).
2. Pastes an arXiv id or link into "Add a paper". Nine stages tick off live, each with what it found.
3. Lands on the paper's pages: Overview, Numbers (every table cell across every version), Timeline, Checks, Rebuilds, Ask and Explore.
4. Clicks a number: its History (its value in each version, any hidden draft, any rebuild, the checks that fire on it, the answers that read it), its Graph, its Rebuild and the Query behind the panel.
5. Across papers lists every result two papers share, Census shows the 93-paper census, and Ledger lists every Ask answer with the numbers it read.

Judges get eight papers already ingested and committed in `store/`, so the site works offline with no key. Adding a paper needs the network and no key. Ask needs a Gemini key (README, "Setup and run").

## Pipeline (`provenome/`, Python, `relate-db==1.5.0`)

Each stage is deterministic code and reports its progress (`stage`, `status`, `detail`) to the site.

| Stage | Module | Source | Output |
|---|---|---|---|
| 1. Versions | `sources/arxiv.py` | arXiv OAI-PMH `arXivRaw` record: every version with its date and source type | `Paper`, `Version` |
| 2. Source | `sources/arxiv.py` | `https://arxiv.org/e-print/<id>v<n>` (a tar.gz, a single gzipped .tex, or a PDF) | unpacked LaTeX per version, cached in `.cache/` |
| 3. Tables | `latex.py` | flattened LaTeX: `table`, `table*`, `wraptable`, `sidewaystable`, printed and commented out | tables with cells, bold marks and printed margins |
| 4. Match | `align.py` | tables matched across versions by label, then caption, then headers; cells by row and column (fuzzy, so a renamed column still matches) | `Number` with one value per version, plus draft values |
| 5. Claims | `claims.py` | each version's abstract, from the LaTeX | `Claim` ("best on N of M", "all N", "+X points") |
| 6. Code | `sources/github.py` | the repository linked in the source; a blobless `git clone`, `git log` with dates and touched files; the GitHub issues API (`GITHUB_TOKEN` raises the rate limit; none is needed) | `Repo`, `Commit`, `File`, `Issue` (with `MENTIONS` to tables) |
| 7. Checkpoints | `sources/huggingface.py` | Hugging Face links in the repository's README and the paper; the model API and its commit history | `Checkpoint`, `Revision` |
| 8. Checks | `checks.py` | everything above | `Check` nodes that `FLAG` numbers and claims |
| 9. Store | `graph.py` | everything above | `store/<arxiv-id>.rl`, written to a temporary file and renamed into place |

Reviewer material that code cannot find (a laptop rebuild, a note checked by hand) lives in `store/attachments/<arxiv-id>.json` and is read in at stage 9 as `Rebuild` and `Note` nodes, each naming its source and author.

## Graph (Relate, one single-file store per paper)

Nodes: `Paper`, `Version {name, n, date}`, `Table {key, number, caption, lower_is_better}`, `Number {id, slug, row, column, ours, first, last, changed, has_draft}`, `Claim {phrase, text, version, kind, n, m}`, `Check {kind, severity, version, title, detail}`, `Repo {url}`, `Commit {sha, short, date, message, author}`, `File {path}`, `Issue {number, title, state, created, url}`, `Checkpoint {id, created, revisions}`, `Revision {date, title}`, `Rebuild {final, best, seeds, machine, date}`, `Note {title, text, source, author}`.

Relationships: `(Version)-[:OF]->(Paper)`, `(Table)-[:IN {number, caption, file}]->(Version)`, `(Number)-[:OF]->(Table)`, `(Number)-[:VALUE_IN {value, text, bold, margin}]->(Version)`, `(Number)-[:DRAFT_IN {value, text, file}]->(Version)`, `(Claim)-[:IN]->(Version)`, `(Claim)-[:CITES]->(Table)`, `(Check)-[:FLAGS]->(Number|Claim)`, `(Check)-[:ABOUT]->(Table)`, `(Repo)-[:CODE_FOR]->(Paper)`, `(Commit)-[:IN]->(Repo)`, `(Commit)-[:TOUCHES]->(File)`, `(Issue)-[:IN]->(Repo)`, `(Issue)-[:MENTIONS]->(Table)`, `(Checkpoint)-[:LINKED_FROM]->(Repo)`, `(Checkpoint)-[:REVISION]->(Revision)`, `(Rebuild)-[:REBUILDS]->(Number)`, `(Rebuild)-[:USED]->(Checkpoint|Commit)`, `(Note)-[:ABOUT]->(any)`.

"Which commits sit between v1 and v2" is a query on dates (an index on `Commit.date`), not a stored edge, so it stays true when a version is added. Uniqueness constraints hold `Number.id`, `Number.slug`, `Version.name`, `Table.key` and `Commit.sha`.

Two more stores are built from the paper stores when the server starts, in under a second:

- **`store/library.rl`** links the same result across papers: `(Report)-[:OF]->(Result)`, `(Report)-[:IN]->(Paper)`, and `(Report)-[:SAME_RESULT {verdict}]->(Report)` from another paper's report to the report of the paper that introduced the method (`latest`, `earlier` or `different`). A full-text index `table_text` covers every table's caption and row and column names.
- **`store/ledger.rl`** keeps every Ask answer: `(Answer)-[:RAN]->(Query)-[:READ]->(Number)`, each number with its value `VALUE_IN` every version, and the answer `AS_OF` the version current when it was asked. One query lists the answers given before a version that changed a number they read.

## Checks (all automatic, no model)

1. **Margin**: a printed margin such as "87.6 (+3.5)" must equal the cell minus a cell in its row.
2. **Bold is best**: the bold cell in a row must be the best value in that row, in the table's direction.
3. **Claim count**: "best on N of M" or "all N" in the abstract must match a count over the cited table.
4. **Two values**: one model on one task must not have two different values in one version.
5. **Hidden draft**: a commented-out table in the source whose value differs from the printed one, or a table that was never printed.
6. **Changed values**: values that changed between versions when the paper gives no erratum or changelog.

## Site (`web/`) and API (`provenome/api.py`, FastAPI)

- Papers: `GET /api/papers`, `POST /api/papers {arxiv}` (a background job), `GET /api/jobs/{id}`, and per paper `GET /api/papers/{id}`, `/tables`, `/numbers/{slug}`, `/timeline`, `/checks`, `/graph`, `/schema`, `/snapshot`, and `POST /query` (read-only Cypher from Explore).
- Library: `GET /api/library`, `/api/library/search`, `/api/census`.
- Ask: `GET /api/model`, `GET /api/papers/{id}/answers`, `POST /api/papers/{id}/asks` (a background job) and `GET /api/asks/{id}`.
- Every response carries the Cypher it ran, shown in the site's "Query" tab.
- The API opens a store read-only for each request and never writes; only ingestion writes.
- `./run.sh` creates `.venv`, installs `requirements.txt` and serves the committed site (`web/dist`) and the API from one process on port 8000. Node is needed only if `web/dist` is missing.
- Explore's "This tab" loads a store into Relate's WebAssembly build (`@relate/relate-wasm` 1.5.0) in a web worker, from the load script `/snapshot` exports; `tests/test_browser.py` checks that 136 queries return the same rows in the same order there and in Python.

## Agent and MCP

- **Ask** (`provenome/ask.py`): Gemini (Gemini 4 Neon by default; `PROVENOME_GEMINI_MODEL` picks another) answers with read-only tools: the store's schema, a Cypher query on the paper's store, and a Cypher query on the library store. Relate refuses writes on the read-only connection, each query stops after 20 seconds, and after 14 model calls an answer is written from what the queries found. Every call is counted and priced (`provenome/spend.py`), and an answer stops at EUR 0.50.
- **MCP** (`provenome/mcp_server.py`, started by `./mcp.sh`): ten read-only tools over the same functions as the site, for any MCP client.

## Evaluation

- **Recall on HyenaDNA** (`tests/test_hyenadna.py`): run on 2306.15794, the pipeline must find both versions; the 4 changed cells of Table 4.1 and the 14 of Table 4.2 with its new "Splice all" row; the 91.1 draft; the margin, claim, two-values and draft checks; the commits between the versions that the hand check named; issues #37, #38, #59 and #65; the checkpoint; and the two rebuilds and the hand-checked notes from `store/attachments/`.
- **Questions** (`evals/`): 36 questions about the committed papers, each with the Cypher that produced its answer, answered by a model alone, with keyword search over the same facts, and with the store. Results in `evals/RESULTS.md` and `evals/EQUAL_BUDGET.md`.
- **Census** (`census/`): 93 papers read end to end, results in `census/RESULTS.md`.

## Not automatic

- Rebuilds need the model's compute. Provenome holds the rebuilds a reviewer attaches, with their settings and source.
- Why a number moved. Provenome shows the candidates (commits, checkpoint revisions, drafts, issues) and never claims a cause.
- A version with only a PDF on arXiv gets its date and its place in the timeline, and no tables.
