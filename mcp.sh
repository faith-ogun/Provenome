#!/usr/bin/env bash
# Provenome's MCP server, from anywhere: claude mcp add provenome -- /path/to/Provenome/mcp.sh
cd "$(dirname "$0")"
exec .venv/bin/python -m provenome mcp
