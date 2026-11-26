"""The census's paper list: ICLR 2024's oral papers and the DNA language models, each with its arXiv id.

  .venv/bin/python census/papers.py        writes census/papers.json

ICLR 2024's orals come from the conference's own page (https://iclr.cc/virtual/2024/events/oral). The DNA
language models are the arXiv papers that report results on the shared DNA benchmarks (GenomicBenchmarks,
the Nucleotide Transformer tasks, GUE, BEND), so the library can link the same result across them.
Each title is looked up in OpenAlex (https://openalex.org, an open index of scholarly works that records a
work's arXiv copy), one request a second, and kept only when the title OpenAlex returns matches. arXiv's
own search API was tried first and asked us to slow down (429) on 26 Nov 2026, so it is not used here.
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx
from rapidfuzz import fuzz

OUT = Path(__file__).resolve().parent / "papers.json"
UA = {"User-Agent": "paper-history/0.1 (research client)"}
ATOM = "{http://www.w3.org/2005/Atom}"

# DNA language models and benchmarks on arXiv (bioRxiv-only papers such as the Nucleotide Transformer cannot be read).
DNA = [
    "HyenaDNA: Long-Range Genomic Sequence Modeling at Single Nucleotide Resolution",
    "Caduceus: Bi-Directional Equivariant Long-Range DNA Sequence Modeling",
    "BEND: Benchmarking DNA Language Models on Biologically Meaningful Tasks",
    "DNABERT-2: Efficient Foundation Model and Benchmark For Multi-Species Genome",
    "DNABERT-S: Pioneering Species Differentiation with Species-Aware DNA Embeddings",
    "VQDNA: Unleashing the Power of Vector Quantization for Multi-Species Genomic Sequence Modeling",
    "Model Decides How to Tokenize: Adaptive DNA Sequence Tokenization with MxDNA",
    "Bio-xLSTM: Generative modeling, representation and in-context learning of biological and chemical sequences",
    "GENERator: A Long-Context Generative Genomic Foundation Model",
    "HybriDNA: A Hybrid Transformer-Mamba2 Long-Range DNA Language Model",
    "Omni-DNA: A Unified Genomic Foundation Model for Cross-Modal and Multi-Task Learning",
    "GenBench: A Benchmarking Suite for Systematic Evaluation of Genomic Foundation Models",
    "DART-Eval: A Comprehensive DNA Language Model Evaluation Benchmark on Regulatory DNA",
    "BarcodeBERT: Transformers for Biodiversity Analysis",
    "Revisiting Convolution Architecture in the Realm of DNA Foundation Models",
    "Beyond Masked and Unmasked: Discrete Diffusion Models via Partial Masking",
    "Mamba: Linear-Time Sequence Modeling with Selective State Spaces",
    "Hyena Hierarchy: Towards Larger Convolutional Language Models",
    "Genomic Language Models: Opportunities and Challenges",
    "Understanding the Natural Language of DNA using Encoder-Decoder Foundation Models with Byte-level Precision",
    "JanusDNA: A Powerful Bi-directional Hybrid DNA Foundation Model",
    "Long-range gene expression prediction with token alignment of large language model",
]


def _clean(t: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t.lower()).split())


def arxiv_id(title: str) -> tuple[str | None, str | None]:
    # arXiv's title search drops common words, and a term it drops matches nothing, so leave them out.
    stop = {"with", "for", "and", "the", "from", "using", "via", "into", "are", "its", "our", "can", "not", "how", "what",
            "when", "why", "who", "does", "this", "that", "than", "through", "towards", "toward", "without", "all", "any"}
    words = [w for w in re.sub(r"[^A-Za-z0-9 ]+", " ", title).split() if len(w) > 2 and w.lower() not in stop][:10]
    q = " AND ".join(f"ti:{w}" for w in words)
    for attempt in range(3):
        try:
            r = httpx.get("https://export.arxiv.org/api/query", params={"search_query": q, "max_results": 5},
                          headers=UA, timeout=60)
            r.raise_for_status()
            break
        except httpx.HTTPError:
            time.sleep(10 * (attempt + 1))
    else:
        return None, None
    time.sleep(3.0)
    best, found = 0, (None, None)
    for e in ET.fromstring(r.text).iter(f"{ATOM}entry"):
        t = " ".join((e.findtext(f"{ATOM}title") or "").split())
        score = fuzz.ratio(_clean(t), _clean(title))
        if score > best:
            ident = (e.findtext(f"{ATOM}id") or "").rsplit("/abs/", 1)[-1]
            best, found = score, (re.sub(r"v\d+$", "", ident), t)
    return found if best >= 90 else (None, found[1])


def openalex_id(title: str) -> tuple[str | None, str | None]:
    """The arXiv id of the work whose title matches, from OpenAlex's search."""
    q = re.sub(r"[^A-Za-z0-9 ]+", " ", title)
    for attempt in range(4):
        try:
            r = httpx.get("https://api.openalex.org/works", params={"search": q, "per-page": 8, "select": "title,locations"},
                          headers=UA, timeout=60)
            if r.status_code == 429:
                raise httpx.HTTPError("429")
            r.raise_for_status()
            break
        except httpx.HTTPError:
            time.sleep(15 * (attempt + 1))
    else:
        return None, None
    time.sleep(1.0)
    best, found = 0, (None, None)
    for w in r.json().get("results", []):
        urls = [loc.get("landing_page_url") or "" for loc in (w.get("locations") or [])]
        ids = [m.group(1) for u in urls for m in [re.search(r"arxiv\.org/abs/(\d{4}\.\d{4,5})", u)] if m]
        score = fuzz.ratio(_clean(w.get("title") or ""), _clean(title))
        if ids and score > best:
            best, found = score, (ids[0], w.get("title"))
    return found if best >= 90 else (None, found[1])


def iclr_orals() -> list[str]:
    t = httpx.get("https://iclr.cc/virtual/2024/events/oral", headers=UA, timeout=60).text
    titles = {}
    for href, txt in re.findall(r'<a[^>]+href="(/virtual/2024/oral/\d+)"[^>]*>(.*?)</a>', t, flags=re.S):
        title = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", txt)).split())
        if len(title) > 8:
            titles.setdefault(href, title)
    return list(titles.values())


def main() -> int:
    done = {p["title"]: p for p in json.loads(OUT.read_text())["papers"]} if OUT.exists() else {}
    wanted = [("dna", t) for t in DNA] + [("iclr2024-oral", t) for t in iclr_orals()]
    papers = []
    for i, (group, title) in enumerate(wanted, 1):
        p = done.get(title)
        if not p or not p.get("arxiv"):
            ident, seen = openalex_id(title)
            p = {"group": group, "title": title, "arxiv": ident, "arxiv_title": seen}
        papers.append({**p, "group": group})
        print(f"{i:3}/{len(wanted)} {group:14} {p['arxiv'] or '-':12} {title[:70]}", flush=True)
        OUT.write_text(json.dumps({"about": __doc__.strip().splitlines()[0], "papers": papers}, indent=1))
    missing = [p for p in papers if not p["arxiv"]]
    print(f"\n{len(papers) - len(missing)} of {len(papers)} found on arXiv; not found: {len(missing)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
