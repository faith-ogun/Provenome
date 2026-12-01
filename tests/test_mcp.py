"""The MCP server: an agent lists the tools, finds HyenaDNA's 87.6, reads its history, and cannot write."""

import asyncio
import json
from pathlib import Path

from mcp import Client, StdioServerParameters

from provenome import api, pipeline
from provenome.mcp_server import server

ROOT = Path(__file__).resolve().parent.parent


def _data(result) -> dict:
    """A tool's answer: its structured content, or the JSON in its text."""
    if getattr(result, "structured_content", None):
        return result.structured_content
    if getattr(result, "structuredContent", None):
        return result.structuredContent
    return json.loads(result.content[0].text)


async def _session(client: Client) -> dict:
    tools = {t.name for t in (await client.list_tools()).tools}
    found = _data(await client.call_tool("find_numbers", {"arxiv": "2306.15794", "text": "coding intergenomic hyenadna"}))
    first = next(n for n in found["numbers"] if n["table"] == "4.1")
    history = _data(await client.call_tool("number_history", {"arxiv": "2306.15794", "slug": first["slug"]}))
    write = await client.call_tool("read_cypher", {"store": "2306.15794", "query": "CREATE (:Number {row: 'x'})"})
    library = _data(await client.call_tool("read_cypher", {"store": "library", "query": "MATCH (r:Result) RETURN count(r) AS n"}))
    return {"tools": tools, "first": first, "history": history, "write": write, "library": library}


def test_tools_in_process(monkeypatch):
    monkeypatch.setattr(api, "STORE", ROOT / "store")
    monkeypatch.setattr(pipeline, "STORE", ROOT / "store")

    async def run():
        async with Client(server) as client:
            return await _session(client)

    out = asyncio.run(run())
    assert {"list_papers", "find_numbers", "number_history", "search_library", "read_cypher", "get_schema"} <= out["tools"]
    assert (out["first"]["first"], out["first"]["last"]) == (87.6, 91.3)
    assert [v["value"] for v in out["history"]["values"]] == [87.6, 91.3]
    assert any(d["value"] == 91.1 for d in out["history"]["drafts"]) and out["history"]["cypher"]
    write = json.dumps(_data(out["write"])) if not getattr(out["write"], "is_error", False) else str(out["write"].content)
    assert "read-only" in write
    assert out["library"]["rows"][0]["n"] > 0


def test_stdio_like_an_agent():
    """The way Claude Desktop or Claude Code runs it: ./mcp.sh over stdin and stdout."""
    async def run():
        async with Client(StdioServerParameters(command=str(ROOT / "mcp.sh"))) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            papers = _data(await client.call_tool("list_papers", {}))
            return tools, papers

    tools, papers = asyncio.run(run())
    assert "number_history" in tools
    assert any(p["arxiv"] == "2306.15794" for p in papers["papers"])
