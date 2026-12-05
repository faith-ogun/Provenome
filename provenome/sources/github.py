"""The paper's code: which repository, its commit history, and its issues.

Commits come from a blobless git clone (trees and commits, no file contents), so a full
history with the files each commit touched costs one clone and no API calls. Issues come
from the GitHub REST API; set GITHUB_TOKEN for a higher rate limit, but none is needed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

GH = re.compile(r"(?<![A-Za-z0-9.\-])(?:www\.)?github\.com/([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+)", re.I)
# A project page on github.io usually lives in the repository of the same name.
PAGES = re.compile(r"([A-Za-z0-9\-]+)\.github\.io/([A-Za-z0-9_.\-]+)", re.I)
# Repositories papers cite as tools, not as their own code.
NOT_OURS = {
    "pytorch/pytorch", "huggingface/transformers", "huggingface/datasets", "google-research/bert",
    "facebookresearch/fairseq", "openai/gpt-2", "tensorflow/tensorflow", "numpy/numpy",
    "scikit-learn/scikit-learn", "lightning-ai/lightning", "pytorchlightning/pytorch-lightning",
    "dao-ailab/flash-attention", "facebookresearch/hydra", "wandb/wandb", "google/jax", "jax-ml/jax",
}


def normalise(url: str) -> str | None:
    m = GH.search(url)
    if not m:
        return None
    owner, name = m.group(1), re.sub(r"\.git$", "", m.group(2)).rstrip(".")
    if owner.lower() in {"orgs", "topics", "features", "sponsors", "en", "settings", "marketplace", "apps", "login", "about", "pricing"}:
        return None
    return f"https://github.com/{owner}/{name}"


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def exists(url: str) -> bool:
    """Whether GitHub has this repository (one API call)."""
    owner, name = url.split("github.com/")[1].split("/")[:2]
    try:
        r = httpx.get(f"https://api.github.com/repos/{owner}/{name}", follow_redirects=True, timeout=30,
                      headers={"User-Agent": "paper-history/0.1 (research client)", **({"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"}
                                                              if os.environ.get("GITHUB_TOKEN") else {})})
        return r.status_code == 200
    except httpx.HTTPError:
        return False


def find_moved(url: str) -> str | None:
    """A repository whose owner renamed their account without a redirect (noahshinn024/reflexion is now
    noahshinn/reflexion): GitHub's search for the same name under an owner whose name starts the same way."""
    owner, name = url.split("github.com/")[1].split("/")[:2]
    stem = re.sub(r"[\d_\-]+$", "", owner).lower()
    if len(stem) < 4:
        return None
    try:
        r = httpx.get("https://api.github.com/search/repositories", params={"q": f"{name} in:name", "per_page": 30},
                      timeout=30, headers={"User-Agent": "paper-history/0.1 (research client)",
                                           **({"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"} if os.environ.get("GITHUB_TOKEN") else {})})
        items = r.json().get("items", []) if r.status_code == 200 else []
    except httpx.HTTPError:
        return None
    for it in items:
        o = it["owner"]["login"].lower()
        if it["name"].lower() == name.lower() and o != owner.lower() and (o.startswith(stem) or stem.startswith(o)):
            return it["html_url"]
    return None


def pick_repo(candidates: list[str], abstract: str, title: str, method: str | None = None) -> str | None:
    """The paper's own repository among the GitHub links it mentions.

    Order of preference: a GitHub link in the arXiv abstract or comments; a linked repository named after the
    paper's method; the repository behind a project page in the abstract or comments
    (ku-cvlab.github.io/DiffMatch is github.com/ku-cvlab/DiffMatch), when GitHub has it; the most often
    mentioned link. Well-known library
    repositories are never picked, and a paper that links many repositories without naming its own gets none.
    """
    urls = [u for u in (normalise(c) for c in candidates) if u]
    urls = [u for u in urls if u.split("github.com/")[1].lower() not in NOT_OURS]
    in_abstract = [u for u in (normalise(m.group(0)) for m in GH.finditer(abstract)) if u]
    if in_abstract:
        return in_abstract[0]
    names = {n for n in (_squash(method or ""), _squash(title.split(":")[0]) if ":" in title else "") if len(n) >= 3}

    def matches(u: str) -> bool:
        repo = _squash(u.rsplit("/", 1)[1])
        return any(n in repo or (len(repo) >= 4 and repo in n) for n in names)

    # A linked repository named after the paper's method is its own.
    for u in urls:
        if matches(u):
            return u
    # Else a project page in the abstract or comments: its repository, if the paper's links include it or GitHub has it.
    page = PAGES.search(abstract)
    if page and page.group(2).rstrip("/.").lower() not in {"", "index.html"}:
        guess = f"https://github.com/{page.group(1)}/{page.group(2).rstrip('/.')}"
        same = [u for u in urls if u.lower() == guess.lower()]
        if same:
            return same[0]
        if exists(guess):
            return guess
    if not urls:
        pages = next((m for c in candidates if (m := PAGES.search(c))), None)
        return f"https://github.com/{pages.group(1)}/{pages.group(2).rstrip('/.')}" if pages else None
    # A paper that links many repositories (datasets, tools, baselines) without naming its own: do not guess.
    if len(set(urls)) > 3:
        return None
    return Counter(urls).most_common(1)[0][0]


def _git(args: list[str], cwd: Path | None = None, timeout: int = 300) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout,
                         env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or f"git {' '.join(args)} failed")
    return out.stdout


def canonical(url: str) -> str:
    """The repository's current address, following renames of the repository or its owner."""
    owner, name = url.split("github.com/")[1].split("/")[:2]
    try:
        r = httpx.get(f"https://api.github.com/repos/{owner}/{name}", follow_redirects=True, timeout=30,
                      headers={"User-Agent": "paper-history/0.1 (research client)", **({"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"}
                                                              if os.environ.get("GITHUB_TOKEN") else {})})
        if r.status_code == 200:
            return r.json().get("html_url") or url
    except httpx.HTTPError:
        pass
    return url


def clone(url: str, cache: Path) -> Path:
    """A blobless clone in the cache, fetched again if it already exists."""
    owner, name = url.split("github.com/")[1].split("/")[:2]
    dest = cache / "github" / f"{owner}__{name}"
    if (dest / ".git").exists() or (dest / "HEAD").exists():
        try:
            _git(["fetch", "--quiet", "--filter=blob:none", "origin"], cwd=dest)
        except RuntimeError:
            pass
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    _git(["clone", "--quiet", "--filter=blob:none", "--no-checkout", url + ".git", str(dest)], timeout=600)
    return dest


def commits(repo: Path, limit: int = 5000) -> list[dict]:
    """Every commit on the default branch, oldest first, with the files it touched."""
    sep, end = "\x1f", "\x1e"
    log = _git(["log", f"--max-count={limit}", f"--format={end}%H{sep}%aI{sep}%an{sep}%s", "--name-only"], cwd=repo)
    out = []
    for block in log.split(end):
        block = block.strip("\n")
        if not block:
            continue
        head, *files = block.split("\n")
        sha, when, author, subject = (head.split(sep) + ["", "", "", ""])[:4]
        utc = datetime.fromisoformat(when).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.append({"sha": sha, "date": utc, "author": author, "message": subject,
                    "files": [f for f in files if f.strip()]})
    return list(reversed(out))


def read_file(repo: Path, names: tuple[str, ...] = ("README.md", "README.rst", "README.txt", "README")) -> str:
    """A file at HEAD from the blobless clone (git fetches just that one blob)."""
    for n in names:
        try:
            return _git(["show", f"HEAD:{n}"], cwd=repo, timeout=120)
        except RuntimeError:
            continue
    return ""


def _api(path: str, cache: Path, params: dict | None = None) -> object:
    key = re.sub(r"[^A-Za-z0-9]+", "_", path + json.dumps(params or {}, sort_keys=True))[:180]
    f = cache / "github-api" / f"{key}.json"
    if f.exists():
        return json.loads(f.read_text())
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "paper-history/0.1 (research client)"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    # follow_redirects: a repository that was renamed or moved answers 301 (DNABERT-2's did, 5 Dec 2026)
    r = httpx.get(f"https://api.github.com{path}", params=params, headers=headers, timeout=60, follow_redirects=True)
    r.raise_for_status()
    data = r.json()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data))
    return data


def repo_info(url: str, cache: Path) -> dict:
    owner, name = url.split("github.com/")[1].split("/")[:2]
    try:
        d = _api(f"/repos/{owner}/{name}", cache)
    except httpx.HTTPError:
        return {}
    assert isinstance(d, dict)
    return {"stars": d.get("stargazers_count"), "open_issues": d.get("open_issues_count"),
            "license": (d.get("license") or {}).get("spdx_id"), "created": d.get("created_at"),
            "default_branch": d.get("default_branch"), "description": d.get("description") or ""}


def issues(url: str, cache: Path, pages: int = 5) -> list[dict]:
    """Issues (not pull requests), oldest first, with the first 3,000 characters of each body."""
    owner, name = url.split("github.com/")[1].split("/")[:2]
    out: list[dict] = []
    for page in range(1, pages + 1):
        try:
            batch = _api(f"/repos/{owner}/{name}/issues", cache,
                         {"state": "all", "per_page": 100, "page": page, "direction": "asc"})
        except httpx.HTTPError:
            break
        assert isinstance(batch, list)
        for i in batch:
            if "pull_request" in i:
                continue
            out.append({"number": i["number"], "title": i["title"], "state": i["state"],
                        "created": i["created_at"], "closed": i.get("closed_at"), "comments": i.get("comments", 0),
                        "url": i["html_url"], "body": (i.get("body") or "")[:3000]})
        if len(batch) < 100:
            break
    return sorted(out, key=lambda i: i["created"])
