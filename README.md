<!-- README open items (clear each line when done, delete the block when empty):
- Project: Provenome, every number in an ML paper with its history (chosen 24 Nov 2026). Fill the [brackets] as it is built
- Logo: make from the product's mark and wordmark; assets/readme/[name]-logo.png and [name]-logo-reversed.png
- Tagline and description: write once the project is chosen
- Badges: four to six facts the body restates (Relate mode, Relate version, tests passing, store size, one constraint)
- Hero GIF: record the graph answering a real question, 8 to 20 seconds; assets/readme/hero.gif
- Live URL: only if there is a browser (WebAssembly) build; otherwise remove the Live item
- Video link: 1 to 2 minute demo, after filming
- Devpost link: after submission (not before Faith says: the project gallery is public)
- GitHub topics: relate and relate-neo4j-hackathon are set; add domain topics once chosen
-->
<p align="center">
  <!-- Logo goes here once made:
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/[name]-logo-reversed.png">
    <img src="assets/readme/[name]-logo.png" width="440" alt="[Name], [one-line role]">
  </picture>
  -->
  <b>Provenome</b>
</p>

<p align="center"><i>[tagline: four to twelve words, lower case, no full stop]</i></p>

<p align="center">
  [Line one of the description with a <b>bold phrase</b>.]<br>
  [Line two, with <b>what Relate connects</b>.]<br>
  [Line three.] [A short closing sentence.]
</p>

<p align="center">
  <b>Context, connected</b>&nbsp;·&nbsp;Relate by Neo4j Hackathon 2026&nbsp;·&nbsp;[governance posture]
</p>
<p align="center">
  <b>Live:</b> <i>link on submission</i>&nbsp;·&nbsp;<b>Video:</b> <i>link on submission</i>
</p>

<p align="center">
  <a href="#how-it-works-in-four-steps"><b>◆ See how it works in four steps&nbsp;→</b></a>&nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="#the-journey">The journey</a>
</p>

<!-- Badges go here: four to six static shields.io badges, each a fact the body restates. -->

<!-- Hero GIF goes here at 84% width, with a full-sentence alt text. Until it exists, a still of the product. -->

---

## Use case

[Two or three paragraphs of prose. Who has the problem, what it costs them today, and which relationships matter. The reader as "you". No bullets.]

## How it works, in four steps

1. **[Step one.]** [One or two sentences.]
2. **[Step two.]** [One or two sentences.]
3. **[Step three.]** [One or two sentences.]
4. **[Step four.]** [One or two sentences.]

## How it uses Relate

- **Mode:** [in memory | directory | single file]
- **Why this mode:** [one or two sentences]
- **What the graph models:** [the node labels, the relationship types, and the question a traversal answers that a table or a vector search cannot]
- **Relate features in use:** [for example Cypher traversals, vector search, transactions shared by several agents, the MCP server, the WebAssembly build]

## Architecture

| Layer | What |
|---|---|
| [surface] | [what it does] |
| [agent or model] | [what it is allowed to do] |
| Relate | [what the graph holds and answers] |
| [code] | [what it decides] |

[One paragraph reading the table top to bottom.]

**[The split rule in one sentence: what the model may do and what only code decides.]**

## Setup and run

```bash
# install
[command]

# build the graph (optional: the committed store in store/ already holds it)
[command]

# first result
[command]
```

[One sentence on what you need: Python version, no account, no server.]

## Where the data lives

The persistent Relate store is [`store/[name]`](./store/), committed to this repository so you can open and query it without running anything else. [What it holds, how many nodes and relationships, where the source data came from and under which licence.]

## The journey

[Two or three honest paragraphs: the first version, what was tried and dropped, what was measured and when, what changed the design. Numbers with their source.]

## What this is not

- **[Misreading one.]** [Why it is wrong, plainly.]
- **[Misreading two.]** [Why.]
- **[What is unfinished.]** [Said plainly.]

## Repo layout

```
store/        the persistent Relate graph, committed for judges
assets/       README images
LICENSE       Apache-2.0
```

## Stack

| Layer | Technology |
|---|---|
| Graph | Relate by Neo4j ([version]) |
| [layer] | [technology] |

## License

[Apache-2.0](./LICENSE). Open source and free for commercial use.

---

<p align="center">
  <sub>[One-line hook.]<br>
  Faith Ogundimu&nbsp;·&nbsp;Relate by Neo4j Hackathon&nbsp;·&nbsp;December 2026</sub>
</p>
