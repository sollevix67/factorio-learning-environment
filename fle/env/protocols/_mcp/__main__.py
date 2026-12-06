#!/usr/bin/env python3
"""
MCP Server entry point for Factorio Learning Environment
Run with: python -m fle.env.protocols._mcp
"""

from fle.env.protocols._mcp import mcp


if __name__ == "__main__":
    if mcp is None:
        raise SystemExit(
            "Install factorio-learning-environment[mcp] to run this server."
        )
    mcp.run()
