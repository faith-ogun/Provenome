"""Command line.

  python -m provenome ingest 2306.15794     build store/2306.15794.rl from arXiv, GitHub and Hugging Face
  python -m provenome serve                 the site and API on http://localhost:8000
  python -m provenome link                  rebuild store/library.rl, which links the same result across papers
  python -m provenome mcp                   the library as an MCP server (stdio) for Claude, Gemini CLI or Cursor
  python -m provenome check paper/ --against 2306.15794
                                            before posting a new version: what changed since arXiv, and the checks
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="provenome")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="build the store for one or more arXiv papers")
    ing.add_argument("papers", nargs="+", help="arXiv ids or links")
    lnk = sub.add_parser("link", help="rebuild store/library.rl from every paper's store")
    lnk.add_argument("--store", help="the folder of paper stores (default: store/)")
    sub.add_parser("mcp", help="serve the library to AI agents over MCP (stdio)")
    chk = sub.add_parser("check", help="check a LaTeX draft before posting it to arXiv")
    chk.add_argument("folder", help="the folder with the paper's LaTeX source")
    chk.add_argument("--against", help="the paper's arXiv id, to list what changed since its last version")
    srv = sub.add_parser("serve", help="serve the site and API")
    srv.add_argument("--port", type=int, default=8000)
    srv.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args(argv)

    if a.cmd == "ingest":
        from .pipeline import ingest
        for p in a.papers:
            out = ingest(p)
            print(f"\n{out['arxiv']}: {out['store']} in {out['seconds']} s")
        from .library import build
        lib = build()
        print(f"library: {lib['results']} results shared by two or more of {lib['papers']} papers")
        return 0
    if a.cmd == "link":
        from pathlib import Path
        from .library import build
        lib = build(Path(a.store) if a.store else None)
        print(f"{lib['store']}: {lib['papers']} papers, {lib['results']} results shared by two or more, "
              f"{lib['links']} compared with the method's own paper {lib['verdicts']}")
        return 0
    if a.cmd == "check":
        from pathlib import Path
        from .check import check, report
        r = check(Path(a.folder), a.against)
        print(report(r))
        return 1 if r["fails"] else 0
    if a.cmd == "mcp":
        from .library import build, current
        if not current():
            build()
        from .ledger import build as build_ledger, ledger_path
        if not ledger_path().exists():
            build_ledger()
        from .mcp_server import main as serve_mcp
        serve_mcp()
        return 0
    if a.cmd == "serve":
        import uvicorn
        from .library import build
        lib = build()  # store/library.rl links the same result across papers; it is rebuilt from the paper stores
        print(f"Library: {lib['papers']} papers, {lib['results']} results reported in two or more")
        from .ledger import build as build_ledger
        led = build_ledger()  # store/ledger.rl: every saved answer, its queries and the numbers they read
        print(f"Ledger: {led['answers']} answers, {led['queries']} queries, {led['numbers']} numbers read")
        uvicorn.run("provenome.api:app", host=a.host, port=a.port, log_level="info")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
