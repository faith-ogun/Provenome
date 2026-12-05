"""Hugging Face: the checkpoints and datasets a paper's code links to, with their history."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx

HF = re.compile(r"huggingface\.co/(datasets/|spaces/)?([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+)")
SKIP_OWNERS = {"docs", "blog", "papers", "settings", "join", "login", "models", "learn", "tasks"}


def find_ids(*texts: str, limit: int = 8) -> dict[str, list[str]]:
    """{'model': [...], 'dataset': [...]} in order of first mention."""
    found: dict[str, list[str]] = {"model": [], "dataset": []}
    for t in texts:
        for m in HF.finditer(t or ""):
            kind = "dataset" if m.group(1) == "datasets/" else "space" if m.group(1) == "spaces/" else "model"
            owner, name = m.group(2), re.sub(r"[.)\]}>,;]+$", "", m.group(3))
            if kind == "space" or owner.lower() in SKIP_OWNERS or name in {"tree", "blob", "resolve"}:
                continue
            rid = f"{owner}/{name}"
            if rid not in found[kind] and len(found[kind]) < limit:
                found[kind].append(rid)
    return found


def _get(path: str, cache: Path) -> object | None:
    f = cache / "huggingface" / (re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_") + ".json")
    if f.exists():
        return json.loads(f.read_text())
    try:
        r = httpx.get(f"https://huggingface.co{path}", timeout=60, follow_redirects=True, headers={"User-Agent": "paper-history/0.1 (research client)"})
    except httpx.HTTPError:
        return None
    if r.status_code != 200:
        return None
    data = r.json()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data))
    return data


def checkpoint(rid: str, cache: Path, kind: str = "model") -> dict | None:
    """Created date, latest revision, licence, weight files with their hashes, and every revision."""
    base = "/api/datasets/" if kind == "dataset" else "/api/models/"
    info = _get(f"{base}{rid}?blobs=true", cache)
    if not isinstance(info, dict):
        return None
    history = _get(f"{base}{rid}/commits/main", cache)
    revisions = [{"sha": c.get("id"), "date": c.get("date"), "title": c.get("title")}
                 for c in (history if isinstance(history, list) else [])]
    weights = [{"file": s.get("rfilename"), "size": s.get("size"),
                "sha256": ((s.get("lfs") or {}).get("sha256") or (s.get("lfs") or {}).get("oid"))}
               for s in info.get("siblings", [])
               if re.search(r"\.(ckpt|bin|safetensors|pt|pth|h5|parquet|arrow)$", s.get("rfilename", ""))]
    card = info.get("cardData") or {}
    return {"id": rid, "kind": kind, "created": info.get("createdAt"), "modified": info.get("lastModified"),
            "sha": info.get("sha"), "license": card.get("license") if isinstance(card, dict) else None,
            "downloads": info.get("downloads"), "weights": weights,
            "revisions": sorted(revisions, key=lambda r: r["date"] or "")}
