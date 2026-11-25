# Provenome: build spec

Written 25 Nov 2026. The product: **paste any arXiv paper and get the history of every number in it.** HyenaDNA (arXiv 2306.15794) is the reference case: everything in `research/06 HyenaDNA - verified.md` was checked by hand, and the pipeline must rediscover what can be found automatically.

## What a user does

1. Opens the site (`./run.sh`, then http://localhost:8000).
2. Pastes an arXiv id or URL into "Add a paper". A progress list shows each stage as it runs.
3. Lands on the paper's page: Overview, Numbers (every table cell across every version), Timeline, Checks, Rebuilds, Graph.
4. Clicks a number: its value in each version, the drafts hidden in the LaTeX source, the commits and checkpoints that changed between versions, the issues that mention its table, the checks that fire on it, any rebuild, and the Cypher query behind the panel.

Judges get papers already ingested and committed in `store/`, so the site works offline with no keys. Adding a new paper needs the network; no API key is required.

## Pipeline (`provenome/`, Python, `relate-db==1.2.0`)

Each stage is deterministic code. Each emits progress events (`stage`, `status`, `detail`) for the UI.

| Stage | Module | Source | Output |
|---|---|---|---|
| 1. Versions | `sources/arxiv.py` | arXiv OAI-PMH `arXivRaw` record: every version with date and source type | `Paper`, `Version` |
| 2. Source | `sources/arxiv.py` | `https://arxiv.org/e-print/<id>v<n>` (tar.gz, a single gzipped .tex, or a PDF) | unpacked source per version, cached in `.cache/` |
| 3. Tables | `latex.py` | flattened LaTeX: `table`, `table*`, `wraptable`, `sidewaystable`; printed and commented-out (drafts) | `ParsedTable` with cells, bold flags, printed margins |
| 4. Matching | `align.py` | tables matched across versions by label, then caption, then headers; cells by row and column header (fuzzy, handles renamed columns) | `Number` with one value per version, plus draft values |
| 5. Claims | `claims.py` | the abstract of each version (from the LaTeX) | `Claim` ("best on N of M", "all N", "+X points") |
| 6. Code | `sources/github.py` | repository link found in the source; blobless `git clone`, `git log` with dates and touched files; GitHub issues API | `Repo`, `Commit`, `File`, `Issue` (with `MENTIONS` to tables) |
| 7. Checkpoints | `sources/huggingface.py` | Hugging Face links in the README; model API and commit history | `Checkpoint` with created date, revisions, weight hashes |
| 8. Checks | `checks.py` | the graph so far | `Check` nodes that `FLAG` numbers and claims |
| 9. Store | `graph.py` | all of the above | `store/<arxiv-id>.rl`, written to a temp file then renamed |

Reviewer material that code cannot find (a laptop rebuild, a hand-verified note) is attached with `provenome attach`, as `Rebuild` and `Note` nodes that always say who added them and from what source.

## Graph (Relate, one single-file store per paper)

Nodes: `Paper {arxiv, title, authors, abstract}`, `Version {name, n, date}`, `Table {key, title, caption, lower_is_better}`, `Number {id, table, row, column, ours}`, `Claim {id, text, kind, n, m}`, `Check {id, kind, severity, title, detail}`, `Repo {url}`, `Commit {sha, date, message}`, `File {path}`, `Issue {number, title, state, created, url}`, `Checkpoint {id, created, sha}`, `Rebuild {id, final, best, seeds, machine, date}`, `Note {id, text, source, author}`.

Relationships: `(Version)-[:OF]->(Paper)`, `(Table)-[:IN {caption, file}]->(Version)`, `(Number)-[:OF]->(Table)`, `(Number)-[:VALUE_IN {value, raw, bold, margin}]->(Version)`, `(Number)-[:DRAFT_IN {value, raw, file}]->(Version)`, `(Claim)-[:IN]->(Version)`, `(Claim)-[:CITES]->(Table)`, `(Check)-[:FLAGS]->(Number|Claim)`, `(Repo)-[:CODE_FOR]->(Paper)`, `(Commit)-[:IN]->(Repo)`, `(Commit)-[:TOUCHES]->(File)`, `(Issue)-[:IN]->(Repo)`, `(Issue)-[:MENTIONS]->(Table)`, `(Checkpoint)-[:LINKED_FROM]->(Repo)`, `(Rebuild)-[:REBUILDS]->(Number)`, `(Rebuild)-[:USED]->(Checkpoint|Commit)`, `(Note)-[:ABOUT]->(any)`.

"Which commits sit between v1 and v2" is a query on dates, not a stored edge, so it stays true when versions are added.

## Checks (all automatic)

1. **Margin**: a printed margin such as "87.6 (+3.5)" must equal the cell minus its baseline.
2. **Bold is best**: the bold cell in a row must be the best value in that row, in the table's direction.
3. **Claim count**: "best on N of M" must match a count over the cited table.
4. **One model, two values**: the same model and task must not have two different values in one version.
5. **Hidden draft**: a commented-out table in the source with a value that differs from the printed one.
6. **Silent change**: a value that changed between versions with no erratum or changelog in the paper.

## Site (`web/`) and API (`provenome/api.py`, FastAPI)

- `GET /api/papers`, `POST /api/papers {arxiv}`, `GET /api/jobs/{id}`, `GET /api/papers/{id}`, `/tables`, `/numbers/{nid}`, `/timeline`, `/checks`, `/graph?around=`.
- Every response carries the Cypher it ran, shown in the "Query" tab.
- The API opens the store per request (Relate allows one connection per store per thread) and never writes; ingestion writes.
- `./run.sh` creates `.venv`, installs `requirements.txt`, builds `web/`, and serves site and API from one process on port 8000.

## Evaluation

- **Recall on HyenaDNA:** the pipeline, run on 2306.15794, must find the 26 numbers, the 18 changed values, the new Splice-all row, the 91.1 draft, the margin check, the "all 8" claim check, the GPT two-values check, the 8 commits between versions and issues #37, #38, #59 and #65. Scored in `tests/test_hyenadna.py`.
- **Generality:** run on the other papers from `research/05` (MDM-Prime 2505.18495, BEND 2311.12570, DHVT 2210.05958 and others), and report per paper how many tables parsed and how many numbers matched across versions.

## Not automatic, said plainly in the UI

- Rebuilds (they need the model's compute); Provenome gives the recipe and holds rebuilds people attach.
- Why a number moved: Provenome shows candidates (commits, checkpoints, drafts, issues) and never claims a cause.
- Papers with no LaTeX source on arXiv fall back to the PDF, with fewer findings.
