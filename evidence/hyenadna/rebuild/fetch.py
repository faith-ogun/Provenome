"""Fetch the public parts the HyenaDNA rebuild used, at the exact revisions, and check every file.

  python3 fetch.py

Writes, beside this file:
  hyena-dna/   HazyResearch/hyena-dna at commit d553021 (the model code finetune.py imports)
  ckpt/        LongSafari/hyenadna-tiny-1k-seqlen at revision eed1f67 (config.json, weights.ckpt)
  data/        the two GenomicBenchmarks datasets from Hugging Face (train.parquet, test.parquet each)

Each downloaded file must match the SHA-256 of the copy the rebuild was run on (24 November 2026).
About 22 MB, plus the repository clone. Needs git and Python 3; nothing else.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO, COMMIT = "https://github.com/HazyResearch/hyena-dna", "d553021b483b82980aa4b868b37ec2d4332e198a"

FILES = [  # (url, saved as, SHA-256)
    ("models/LongSafari/hyenadna-tiny-1k-seqlen", "eed1f6737819a3f79b415a42fb1911fa61ef33e9", "config.json",
     "ckpt/config.json", "72207b69f882d47a0dcf1436d8769b57e1074a0c75468fa1e2fb83ffe822d246"),
    ("models/LongSafari/hyenadna-tiny-1k-seqlen", "eed1f6737819a3f79b415a42fb1911fa61ef33e9", "weights.ckpt",
     "ckpt/weights.ckpt", "1aab9cfb42b3c8deb60dfec94cc8df9dcacbe3a23b8e346e3c18cec3b764b0ad"),
    ("datasets/katarinagresova/Genomic_Benchmarks_demo_coding_vs_intergenomic_seqs", "85458172cab6cffad46cb172e64ca94780506ed6",
     "data/train-00000-of-00001-f67d678b4bed3eaa.parquet", "data/demo_coding_vs_intergenomic_seqs/train.parquet",
     "dae922332436bf74c6ffdd139e21f77fef44d10ff3f14b6db86a1b0033e7a2bb"),
    ("datasets/katarinagresova/Genomic_Benchmarks_demo_coding_vs_intergenomic_seqs", "85458172cab6cffad46cb172e64ca94780506ed6",
     "data/test-00000-of-00001-6fccc31405110e30.parquet", "data/demo_coding_vs_intergenomic_seqs/test.parquet",
     "dfe13715a0227204cbae1ff6a167b2138337b749ca4f748da7c5a838a0049afe"),
    ("datasets/katarinagresova/Genomic_Benchmarks_human_enhancers_cohn", "49ef8d0d80087ece7441096afcef0123b0781ce0",
     "data/train-00000-of-00001-308a8a054210be5f.parquet", "data/human_enhancers_cohn/train.parquet",
     "cb77822867ab7a607c84e2d0ffa04c71b5b3f9667035b8547ef7a548fe75df36"),
    ("datasets/katarinagresova/Genomic_Benchmarks_human_enhancers_cohn", "49ef8d0d80087ece7441096afcef0123b0781ce0",
     "data/test-00000-of-00001-b9d4d53093c06044.parquet", "data/human_enhancers_cohn/test.parquet",
     "0f1c92ae2047c4352b03374ab1945059f81b0c26c2c7e5888fda3e4dae90d002"),
]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    clone = HERE / "hyena-dna"
    if not clone.exists():
        subprocess.run(["git", "clone", "--quiet", REPO, str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "checkout", "--quiet", COMMIT], check=True)
    print(f"hyena-dna at {COMMIT[:7]}")
    bad = 0
    for repo, rev, path, dest, want in FILES:
        out = HERE / dest
        if not (out.exists() and sha256(out) == want):
            url = f"https://huggingface.co/{repo.removeprefix('models/')}/resolve/{rev}/{path}"
            out.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(url, out)
        ok = sha256(out) == want
        bad += not ok
        print(f"{'ok  ' if ok else 'DIFF'} {dest}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
