"""Any arXiv paper in, one Relate store out.

ingest() runs every stage in order and reports progress through a callback, so the command
line and the web page can show the same live list. Each stage that cannot run (no LaTeX
source, no repository found) is reported as skipped, and the rest carry on.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Callable

from rapidfuzz import fuzz

from . import checks as checks_mod
from . import claims as claims_mod
from .graph import write_store
from .models import MatchedTable
from .sources import arxiv, github, huggingface

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "store"
CACHE = ROOT / ".cache"

STAGES = [
    ("versions", "Find every version on arXiv"),
    ("source", "Download each version’s LaTeX source"),
    ("tables", "Read every table"),
    ("match", "Match each number across versions"),
    ("claims", "Read the abstract’s claims"),
    ("code", "Read the code’s history and issues"),
    ("checkpoints", "Find the model checkpoints"),
    ("checks", "Run the checks"),
    ("store", "Write the Relate store"),
]

Progress = Callable[[str, str, str], None]
GENERIC = {"table", "tables", "results", "result", "performance", "accuracy", "benchmark", "benchmarks", "transformer",
           "model", "models", "comparison", "ablation", "ablations", "dataset", "datasets", "pretrained", "baseline",
           "baselines", "hyperparameter", "hyperparameters", "matthews", "correlation", "coefficient", "default",
           "settings", "experiments", "evaluation", "average", "higher", "lower", "better"}
REPRODUCE = re.compile(r"reproduc|replicat|cannot get|can't get|can not get|unable to (?:get|match)|lower than (?:the )?report"
                       r"|differ\w* from (?:the )?(?:paper|report)|not (?:able|match)\w* (?:the )?(?:paper|report)", re.I)


def store_path(arxiv_id: str) -> Path:
    return STORE / f"{arxiv_id.replace('/', '_')}.rl"


# Abbreviations a field defines in passing, and other people's models, datasets and tools: never a paper's own method.
FIELD_TERMS = {
    "MLP", "MLPS", "FID", "CIFAR", "IMAGENET", "GPT", "BERT", "LLM", "LLMS", "NLP", "SOTA", "RL", "GAN", "VAE", "CNN", "RNN",
    "GNN", "GNNS", "VIT", "AUC", "MCC", "SNP", "SNPS", "DNA", "RNA", "NLI", "QA", "ASR", "OOD", "SSL", "MAE", "MSE", "DP", "NMF",
    "NAS", "MCMC", "HTML", "ICL", "OT", "WL", "SSM", "SSMS", "CI", "CT", "MRI", "SDE", "SDES", "ODE", "ODES", "PDE", "PDES", "KV",
    "MOE", "PEFT", "RLHF", "SFT", "MLM", "CLIP", "VQA", "RAG", "COT", "LORA", "SGD", "ADAM", "KL", "ELBO", "MDP", "MDPS", "POMDP",
    "MARL", "IID", "NTK", "SVD", "PCA", "GP", "GPS", "BO", "VI", "EM", "SAT", "SMT", "API", "APIS", "GPU", "GPUS", "TPU", "FLOPS",
    "IOU", "MAP", "PSNR", "SSIM", "LPIPS", "BLEU", "ROUGE", "WER", "AST", "GRN", "GRNS", "SCRNA", "TDA", "SDP", "QPU", "NERF",
    "OPENAI", "LLAMA", "CHATGPT", "GPT-3", "GPT-4", "RELU", "GFLOWNETS", "GFLOWNET", "PYTORCH", "ROBERTA", "T5", "COCO",
    "CUB-200-2011", "MNIST", "SVHN", "IMAGENET-1K", "LAION", "WIKITEXT", "HUGGINGFACE", "GITHUB", "ARXIV",
    "WEISFEILER-LEHMAN", "GRNI", "CUDA", "CO3D", "OPENCL", "TRITON", "JAX", "NUMPY", "SCIPY",
}
_PROPOSE = re.compile(r"\b(?:we|our|this (?:paper|work))\b[^.]*\b(?:propose|introduce|present|develop|design|devise|call|dub|name|"
                      r"term|coin|build|release|create|construct)|\b(?:called|named|dubbed|termed|coined)\b", re.I)


def method_name(title: str, abstract: str) -> str | None:
    """The paper's own method: a short name before the title's colon, else a name the abstract gives its own
    contribution. A name counts when the title uses it or the abstract introduces it ("we propose ... (DHVT)"),
    and never when it is a field term the abstract only defines, such as "(DP)" or "(HTML)"."""
    head = title.split(":")[0].strip()
    # "HyenaDNA: ..." or "SWE-bench: ...": a single coined word before the colon is the method's name.
    if ":" in title and len(head.split()) == 1:
        return head
    title_words = {w.lower() for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]*", title)}
    sentences = re.split(r"(?<=[.!?])\s+", abstract)
    plural = lambda w: w.endswith("s") and w[:-1].isupper()  # "LLMs", "GNNs"

    def score(w: str, sentence: str) -> int:
        if w.upper() in FIELD_TERMS or plural(w):
            return -10
        return (3 if w.lower() in title_words else 0) + (2 if _PROPOSE.search(sentence) else 0) + (1 if abstract.count(w) >= 2 else 0)

    # Names the abstract defines in brackets, such as "(DHVT)" or "(Prime)": the best scored, the last on a tie.
    best, pick = 0, None
    for sentence in sentences:
        for w in re.findall(r"\(([A-Z][A-Za-z0-9\-]{1,})\)", sentence):
            sc = score(w, sentence)
            if sc >= best:
                best, pick = sc, w
    if pick:
        return pick
    # Else a coined name with capitals inside it, such as "MDM-Prime" or "FastGen": used twice, introduced, or in the title.
    best, pick = 0, None
    for sentence in sentences:
        for w in re.findall(r"\b[A-Z][A-Za-z0-9]*(?:[A-Z][A-Za-z0-9]*|-[A-Z][A-Za-z0-9]*)+\b", sentence):
            sc = score(w, sentence) if len(w) >= 3 else -1
            if sc >= 1 and (pick is None or sc > best or (sc == best and abstract.count(w) > abstract.count(pick))):
                best, pick = sc, w
    if pick:
        return pick
    m = re.search(r"\b(?:we\s+(?:propose|present|introduce|call\s+it)|called|named|dubbed)\s+(?:the\s+|a\s+|an\s+)?"
                  r"([A-Z][\w\-]*[A-Z0-9][\w\-]*)", abstract)
    return m.group(1) if m and m.group(1).upper() not in FIELD_TERMS else None


def _terms(caption: str) -> list[str]:
    """Distinctive names in a caption, e.g. 'GenomicBenchmarks', 'Nucleotide Transformer'."""
    out = []
    for run in re.findall(r"(?:[A-Z][A-Za-z\-]+(?:\s+(?=[A-Z]))?)+", caption):
        words = [w for w in run.split() if w.lower().strip("-") not in GENERIC]
        term = "".join(words)
        if len(re.sub(r"[^A-Za-z]", "", term)) >= 8:
            out.append(re.sub(r"[^a-z0-9]", "", term.lower()))
    return out


def link_issues(issues: list[dict], tables: list[MatchedTable]) -> None:
    for i in issues:
        text = f"{i['title']}\n{i['body']}"
        flat = re.sub(r"[^a-z0-9]", "", text.lower())
        i["reproduce"] = bool(REPRODUCE.search(text))
        i["mentions"] = []
        for t in tables:
            numbers = {pt.number for pt in t.versions.values() if pt.number}
            how = None
            for num in numbers:
                if re.search(rf"\btable\s*{re.escape(num)}\b", text, re.I):
                    how = f"names Table {num}"
            if not how:
                caption = next(iter(t.versions.values())).caption if t.versions else t.caption
                for term in _terms(caption):
                    if fuzz.partial_ratio(term, flat) >= 90:
                        how = "names the benchmark"
                        break
            if how:
                i["mentions"].append((t.key, how))


def _resolve_number(ref: dict, tables: list[MatchedTable]) -> str | None:
    sq = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    for t in tables:
        if ref["table"].lower() not in (t.caption or "").lower() and ref["table"] != t.number:
            continue
        for n in t.numbers:
            if sq(n.row) == sq(ref["row"]) and sq(n.column).startswith(sq(ref["column"])):
                return n.id
    return None


def attachments(arxiv_id: str, tables: list[MatchedTable], commits: list[dict]) -> tuple[list[dict], list[dict]]:
    """Reviewer material kept beside the store: laptop rebuilds and hand-checked notes."""
    f = STORE / "attachments" / f"{arxiv_id.replace('/', '_')}.json"
    if not f.exists():
        return [], []
    data = json.loads(f.read_text())
    rebuilds = []
    for rb in data.get("rebuilds", []):
        nid = _resolve_number(rb["number"], tables)
        if nid:
            rebuilds.append({**rb, "number": nid})
    notes = []
    for note in data.get("notes", []):
        targets = []
        for ref in note.get("about", []):
            if "number" in ref and (nid := _resolve_number(ref["number"], tables)):
                targets.append(("Number", "id", nid))
            elif "table" in ref:
                key = next((t.key for t in tables if ref["table"].lower() in (t.caption or "").lower() or ref["table"] == t.number), None)
                if key:
                    targets.append(("Table", "key", key))
            elif "commit" in ref:
                sha = next((c["sha"] for c in commits if c["sha"].startswith(ref["commit"])), None)
                if sha:
                    targets.append(("Commit", "sha", sha))
            elif "issue" in ref:
                targets.append(("Issue", "number", ref["issue"]))
            elif "checkpoint" in ref:
                targets.append(("Checkpoint", "id", ref["checkpoint"]))
        notes.append({**note, "targets": targets})
    return rebuilds, notes


def ingest(text: str, progress: Progress | None = None, store_dir: Path = STORE, cache: Path = CACHE) -> dict:
    """Run every stage for one paper and write store/<id>.rl. Returns a short summary."""
    from .align import match_tables
    from .latex import parse_source

    say = progress or (lambda s, st, d: print(f"[{st:7}] {s}: {d}"))
    t0 = time.time()
    arxiv_id = arxiv.parse_id(text)

    say("versions", "running", f"arXiv {arxiv_id}")
    meta = arxiv.fetch_record(arxiv_id)
    order = [v.name for v in meta.versions]
    say("versions", "done", f"{len(order)} version{'s' if len(order) != 1 else ''}: " +
        ", ".join(f"{v.name} ({v.date[:10]})" for v in meta.versions))

    say("source", "running", "")
    sources = {}
    for v in meta.versions:
        kind, root = arxiv.fetch_source(arxiv_id, v.name, cache)
        sources[v.name] = (kind, root)
        say("source", "running", f"{v.name}: {'LaTeX' if kind == 'tex' else 'PDF only' if kind == 'pdf' else 'nothing'}")
    tex = [v for v in order if sources[v][0] == "tex"]
    say("source", "done" if tex else "failed", f"LaTeX for {len(tex)} of {len(order)} versions")

    say("tables", "running", "")
    by_version, abstracts, repo_urls, hf_urls = {}, {}, [], []
    for v in tex:
        tables, abstract, repos, hfs = parse_source(sources[v][1], v)
        by_version[v] = tables
        abstracts[v] = abstract or (meta.abstract if v == order[-1] else "")
        repo_urls += repos
        hf_urls += hfs
    printed = sum(1 for ts in by_version.values() for t in ts if not t.commented)
    drafts = sum(1 for ts in by_version.values() for t in ts if t.commented)
    say("tables", "done" if printed else "failed", f"{printed} printed tables, {drafts} hidden drafts")

    say("match", "running", "")
    tables = match_tables(by_version, [v for v in order if v in by_version]) if by_version else []
    numbers = [n for t in tables for n in t.numbers]
    changed = [n for n in numbers if len({round(c.value, 4) for c in n.values.values() if c.value is not None}) > 1]
    say("match", "done", f"{len(numbers)} numbers in {len(tables)} tables; {len(changed)} changed between versions")

    method = method_name(meta.title, meta.abstract)
    ours = {t.key: sorted({n.column for n in t.numbers if checks_mod.is_ours(n.column, method)}) for t in tables}

    say("claims", "running", f"method: {method or 'not found'}")
    claims = []
    for v in order:
        if abstracts.get(v):
            claims += claims_mod.extract(v, abstracts[v], tables)
    say("claims", "done", f"{len(claims)} testable claims")

    say("code", "running", "")
    repo_url = github.pick_repo(repo_urls, f"{meta.abstract} {meta.comments}", meta.title, method)
    repo, commits, issues, readme = None, [], [], ""
    if repo_url:
        try:
            try:
                clone = github.clone(repo_url, cache)
            except RuntimeError:
                moved = github.canonical(repo_url)
                if moved == repo_url:
                    moved = github.find_moved(repo_url) or repo_url  # an owner renamed without a redirect
                if moved == repo_url:
                    raise
                repo_url = moved
                clone = github.clone(repo_url, cache)
            commits = github.commits(clone)
            readme = github.read_file(clone)
            info = github.repo_info(repo_url, cache)
            issues = github.issues(repo_url, cache)
            link_issues(issues, tables)
            repo = {"url": repo_url, "name": repo_url.split("github.com/")[1], **{k: v for k, v in info.items() if v is not None}}
            between = [c for c in commits if len(order) > 1 and meta.versions[0].date < c["date"] < meta.versions[-1].date]
            say("code", "done", f"{repo['name']}: {len(commits)} commits ({len(between)} between the first and last version), "
                f"{len(issues)} issues, {sum(1 for i in issues if i['reproduce'])} about reproducing results")
        except Exception as e:  # a missing or private repository should not stop the rest
            say("code", "failed", f"{repo_url}: {e}")
    else:
        say("code", "skipped", "no repository link found in the paper")

    say("checkpoints", "running", "")
    ids = huggingface.find_ids(readme, " ".join(hf_urls))
    checkpoints = [c for c in (huggingface.checkpoint(i, cache) for i in ids["model"]) if c]
    checkpoints += [c for c in (huggingface.checkpoint(i, cache, "dataset") for i in ids["dataset"]) if c]
    say("checkpoints", "done" if checkpoints else "skipped",
        f"{len(checkpoints)} on Hugging Face" if checkpoints else "no Hugging Face links found")

    say("checks", "running", "")
    found = checks_mod.run(tables, claims, method, [v for v in order if v in by_version], meta.comments)
    fails = sum(1 for c in found if c["severity"] == "fail")
    say("checks", "done", f"{len(found)} findings, {fails} failures")

    say("store", "running", "")
    rebuilds, notes = attachments(arxiv_id, tables, commits)
    bundle = {
        "paper": {"arxiv": arxiv_id, "title": meta.title, "authors": meta.authors, "abstract": meta.abstract,
                  "comments": meta.comments, "categories": meta.categories, "method": method,
                  "license": meta.license or "http://arxiv.org/licenses/nonexclusive-distrib/1.0/",
                  "ingested": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "seconds": round(time.time() - t0, 1)},
        "versions": [{"name": v.name, "n": v.n, "date": v.date, "size": v.size, "source": sources[v.name][0],
                      "abstract": abstracts.get(v.name, ""),
                      "tables": sum(1 for t in by_version.get(v.name, []) if not t.commented)} for v in meta.versions],
        "tables": tables, "ours_columns": ours, "claims": claims, "checks": found,
        "repo": repo, "commits": commits, "issues": issues, "checkpoints": checkpoints,
        "rebuilds": rebuilds, "notes": notes,
    }
    path = store_dir / f"{arxiv_id.replace('/', '_')}.rl"
    counts = write_store(path, bundle)
    size = path.stat().st_size
    say("store", "done", f"{path.name}: {sum(v for k, v in counts.items() if k != 'relationships')} nodes, "
        f"{counts.get('relationships', 0)} relationships, {size / 1024:.0f} KB")
    return {"arxiv": arxiv_id, "store": str(path), "counts": counts, "seconds": round(time.time() - t0, 1)}
