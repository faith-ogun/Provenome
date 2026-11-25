"""Command line.

  python -m provenome ingest 2306.15794     build store/2306.15794.rl from arXiv, GitHub and Hugging Face
  python -m provenome serve                 the site and API on http://localhost:8000
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="provenome")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="build the store for one or more arXiv papers")
    ing.add_argument("papers", nargs="+", help="arXiv ids or links")
    srv = sub.add_parser("serve", help="serve the site and API")
    srv.add_argument("--port", type=int, default=8000)
    srv.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args(argv)

    if a.cmd == "ingest":
        from .pipeline import ingest
        for p in a.papers:
            out = ingest(p)
            print(f"\n{out['arxiv']}: {out['store']} in {out['seconds']} s")
        return 0
    if a.cmd == "serve":
        import uvicorn
        uvicorn.run("provenome.api:app", host=a.host, port=a.port, log_level="info")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
