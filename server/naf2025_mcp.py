#!/usr/bin/env python3
"""Zero-dependency MCP (Model Context Protocol) stdio server for French INSEE NAF 2025.

Speaks JSON-RPC 2.0 over newline-delimited stdio (compatible with Grok Build / rmcp,
Claude Code, Codex, Cursor, and MCP Inspector).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

# Allow running both as `python3 server/naf2025_mcp.py` and imported as a module
sys.path.insert(0, str(Path(__file__).resolve().parent))
from naf_engine import NafEngine  # noqa: E402

SERVER_NAME = "naf2025-mcp"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "lookup_naf_code",
        "description": (
            "Look up a French INSEE NAF class (e.g. '47.91') or subclass (e.g. '47.91B', '47.91Y') "
            "across NAF rev. 2 (2008) and NAF 2025. Automatically flags code-reuse collisions and "
            "semantic shifts between editions, returning official FR/EN labels and INSEE URLs."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "NAF class (4 digits, e.g. '47.91' or '4791') or subclass (e.g. '47.91B', '47.91Y').",
                },
                "edition": {
                    "type": "string",
                    "enum": ["both", "2008", "2025"],
                    "default": "both",
                    "description": "Edition scope to inspect. Defaults to 'both' to catch code reuse.",
                },
            },
            "required": ["code"],
        },
    },
    {
        "name": "map_naf2008_to_naf2025",
        "description": (
            "Map a NAF rev. 2 (2008) subclass (e.g. '47.91B', '01.11Z', '62.01Z') to its official "
            "INSEE NAF 2025 target subclass(es). Distinguishes 1-to-1 unique mappings from 1-to-N "
            "splits, includes official INSEE disambiguation notes, and optionally ranks candidates "
            "using an activity hint while keeping the final decision with a human reviewer."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "NAF rev. 2 (2008) subclass code (e.g. '47.91B' or '6201Z').",
                },
                "activity_hint": {
                    "type": "string",
                    "description": "Optional real activity description (FR or EN) to rank split candidates.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                    "description": "Maximum number of target candidates to return.",
                },
            },
            "required": ["code"],
        },
    },
    {
        "name": "reverse_map_naf2025_to_naf2008",
        "description": (
            "Reverse-map an official NAF 2025 subclass (e.g. '47.91Y' or '46.89Y') back to all "
            "NAF rev. 2 (2008) subclasses that feed into it, citing INSEE correspondence notes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "NAF 2025 subclass code (e.g. '47.91Y').",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 25,
                },
            },
            "required": ["code"],
        },
    },
    {
        "name": "search_naf_labels",
        "description": (
            "Search official INSEE NAF rev. 2 (FR) and NAF 2025 (FR + EN) class and subclass labels "
            "using accent-insensitive keyword matching."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search keywords in French or English (e.g. 'intermediation', 'chaussures', 'software').",
                },
                "edition": {
                    "type": "string",
                    "enum": ["both", "2008", "2025"],
                    "default": "both",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "audit_fictional_portfolio",
        "description": (
            "Run a deterministic NAF 2008 -> NAF 2025 transition check over a list of cases "
            "(each with id, naf2008, activity_description), producing a one-sentence grounded "
            "rationale, official INSEE links, and a human-review flag per case."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "cases": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "naf2008": {"type": "string"},
                            "activity_description": {"type": "string"},
                        },
                        "required": ["naf2008"],
                    },
                    "description": "List of cases to check (synthetic/anonymized records recommended).",
                }
            },
            "required": ["cases"],
        },
    },
]


def _write_message(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_request(engine: NafEngine, req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    # JSON-RPC notifications have no id and expect no response
    if req_id is None:
        return None

    if method == "initialize":
        client_version = params.get("protocolVersion") or PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            if name == "lookup_naf_code":
                data = engine.lookup_code(
                    code=str(args.get("code", "")),
                    edition=str(args.get("edition", "both")),
                )
            elif name == "map_naf2008_to_naf2025":
                data = engine.map_2008_to_2025(
                    code=str(args.get("code", "")),
                    activity_hint=args.get("activity_hint"),
                    limit=int(args.get("limit", 10)),
                )
            elif name == "reverse_map_naf2025_to_naf2008":
                data = engine.reverse_map_2025_to_2008(
                    code=str(args.get("code", "")),
                    limit=int(args.get("limit", 25)),
                )
            elif name == "search_naf_labels":
                data = engine.search_labels(
                    query=str(args.get("query", "")),
                    edition=str(args.get("edition", "both")),
                    limit=int(args.get("limit", 10)),
                )
            elif name == "audit_fictional_portfolio":
                cases = args.get("cases")
                if not isinstance(cases, list):
                    raise ValueError("'cases' must be a list of objects.")
                data = engine.audit_portfolio(cases)
            else:
                return _error_response(req_id, -32601, f"Unknown tool: {name!r}")

            is_err = bool(data.get("error")) and not data.get("found", True)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}
                    ],
                    "structuredContent": data,
                    "isError": is_err,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Tool error: {exc}"}],
                    "isError": True,
                },
            }

    return _error_response(req_id, -32601, f"Method not found: {method!r}")


def serve() -> None:
    engine = NafEngine()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as exc:
            _write_message(_error_response(None, -32700, f"Parse error: {exc}"))
            continue
        if not isinstance(req, dict):
            _write_message(_error_response(None, -32600, "Invalid Request: expected JSON object"))
            continue
        resp = handle_request(engine, req)
        if resp is not None:
            _write_message(resp)


if __name__ == "__main__":
    serve()
