"""arXiv: every version of a paper with its date, and each version's source.

Versions come from arXiv's OAI-PMH service (metadata format arXivRaw), which lists every
version with its submission date and source type. Sources come from /e-print/, which serves
a tar.gz of the LaTeX, a single gzipped .tex file, or a PDF when no source was uploaded.
"""

from __future__ import annotations

import gzip
import io
import re
import tarfile
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from ..models import PaperMeta, VersionMeta

# A generic client name: requests must not name the project or its owner while the repository is private.
UA = {"User-Agent": "paper-history/0.1 (research client)"}
OAI = "https://oaipmh.arxiv.org/oai"
NS = {"oai": "http://www.openarchives.org/OAI/2.0/", "raw": "http://arxiv.org/OAI/arXivRaw/"}
_ID = re.compile(r"(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?", re.I)


def parse_id(text: str) -> str:
    """'https://arxiv.org/abs/2306.15794v2', 'arXiv:2306.15794' or '2306.15794' -> '2306.15794'."""
    m = _ID.search(text.strip())
    if not m:
        raise ValueError(f"Not an arXiv id or link: {text!r}")
    return m.group(1)


def _client() -> httpx.Client:
    return httpx.Client(headers=UA, timeout=60, follow_redirects=True)


def _get(url: str, params: dict | None = None) -> httpx.Response:
    """GET with arXiv's manners: when it says to slow down (429, 503), wait as long as it asks and try again."""
    with _client() as c:
        for attempt in range(5):
            r = c.get(url, params=params)
            if r.status_code not in (429, 503):
                return r
            wait = r.headers.get("Retry-After", "")
            time.sleep(int(wait) if wait.isdigit() else 15 * (attempt + 1))
    return r


def fetch_record(arxiv_id: str) -> PaperMeta:
    """Title, authors, abstract and every version with its date."""
    r = _get(OAI, params={"verb": "GetRecord", "identifier": f"oai:arXiv.org:{arxiv_id}", "metadataPrefix": "arXivRaw"})
    r.raise_for_status()
    root = ET.fromstring(r.text)
    err = root.find("oai:error", NS)
    if err is not None:
        raise LookupError(f"arXiv has no record for {arxiv_id}: {err.text}")
    raw = root.find(".//raw:arXivRaw", NS)
    if raw is None:
        raise LookupError(f"arXiv returned no metadata for {arxiv_id}")

    def text(tag: str) -> str:
        el = raw.find(f"raw:{tag}", NS)
        return re.sub(r"\s+", " ", el.text or "").strip() if el is not None else ""

    versions = []
    for el in raw.findall("raw:version", NS):
        name = el.get("version", "")
        when = parsedate_to_datetime(el.findtext("raw:date", "", NS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        versions.append(VersionMeta(
            name=name, n=int(name.lstrip("v") or 0), date=when,
            size=el.findtext("raw:size", "", NS), source_type=el.findtext("raw:source_type", "", NS)))
    versions.sort(key=lambda v: v.n)
    authors = [a.strip() for a in re.split(r",\s*|\s+and\s+", text("authors")) if a.strip()]
    return PaperMeta(arxiv=arxiv_id, title=text("title"), authors=authors, abstract=text("abstract"),
                     comments=text("comments"), categories=text("categories").split(), versions=versions,
                     license=text("license"))


def fetch_source(arxiv_id: str, version: str, cache: Path) -> tuple[str, Path | None]:
    """Download and unpack one version's source. Returns ("tex", dir), ("pdf", file) or ("none", None).

    Cached: a second call for the same version reads from disk and makes no request.
    """
    dest = cache / "arxiv" / arxiv_id.replace("/", "_") / version
    done = dest / ".kind"
    if done.exists():
        kind = done.read_text().strip()
        return kind, (dest / "paper.pdf" if kind == "pdf" else dest / "src" if kind == "tex" else None)
    dest.mkdir(parents=True, exist_ok=True)
    r = _get(f"https://arxiv.org/e-print/{arxiv_id}{version}")
    time.sleep(3.0)  # arXiv asks automated clients for one request every 3 seconds
    if r.status_code in (429, 503):
        raise RuntimeError(f"arXiv is asking for fewer requests ({r.status_code}); try {arxiv_id}{version} later")
    if r.status_code != 200 or not r.content:
        done.write_text("none")  # remembered: this version has no source to download
        return "none", None
    data = r.content
    kind, out = _unpack(data, dest)
    done.write_text(kind)
    return kind, out


def _unpack(data: bytes, dest: Path) -> tuple[str, Path | None]:
    if data[:4] == b"%PDF":
        p = dest / "paper.pdf"
        p.write_bytes(data)
        return "pdf", p
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    src = dest / "src"
    src.mkdir(exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            for m in tf.getmembers():
                # Never write outside the folder, and skip links and devices.
                if not m.isfile() or m.name.startswith("/") or ".." in Path(m.name).parts:
                    continue
                target = src / m.name
                target.parent.mkdir(parents=True, exist_ok=True)
                f = tf.extractfile(m)
                if f is not None:
                    target.write_bytes(f.read())
        return "tex", src
    except tarfile.ReadError:
        if data[:4] == b"%PDF":
            p = dest / "paper.pdf"
            p.write_bytes(data)
            return "pdf", p
        (src / "main.tex").write_bytes(data)   # a single gzipped .tex file
        return "tex", src
