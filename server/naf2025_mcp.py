#!/usr/bin/env python3
"""Zero-dependency MCP (Model Context Protocol) stdio server for French INSEE NAF 2025.

Speaks JSON-RPC 2.0 over newline-delimited UTF-8 stdio.
Supports MCP protocol versions 2024-11-05, 2025-03-26, 2025-06-18, and 2025-11-25
(including Grok Build's rmcp client).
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
SERVER_VERSION = "0.1.1"
SUPPORTED_PROTOCOL_VERSIONS = (
    "2024-11-05",
    "2025-03-26",
    "2025-06-18",
    "2025-11-25",
)
DEFAULT_PROTOCOL_VERSION = "2025-11-25"
STRUCTURED_CONTENT_VERSIONS = {"2025-06-18", "2025-11-25"}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "lookup_naf_code",
        "description": (
            "Look up a French INSEE NAF class (e.g. '47.91') or subclass (e.g. '47.91B', '47.72G', '47.91Y') "
            "across NAF rev. 2 (2008) and NAF 2025. Flags reassigned class numbers and scope shifts "
            "between editions, returning official FR/EN labels and INSEE URLs."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "NAF class (4 digits, e.g. '47.91' or '4791') or subclass (e.g. '47.91B', '47.72G').",
                },
                "edition": {
                    "type": "string",
                    "enum": ["both", "2008", "2025"],
                    "default": "both",
                    "description": "Edition scope to inspect. Defaults to 'both' to catch reused codes.",
                },
            },
            "required": ["code"],
        },
    },
    {
        "name": "map_naf2008_to_naf2025",
        "description": (
            "Map a NAF rev. 2 (2008) subclass (e.g. '47.91B', '01.11Z', '62.01Z') to its official "
            "INSEE NAF 2025 target subclass(es). Separates single-target mappings (1-to-1 vs many-to-1) "
            "from 1-to-N splits, returns official INSEE correspondence notes, and optionally ranks "
            "candidates by TF-IDF keyword overlap while keeping human review required on splits."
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
                    "description": "Optional activity keywords (FR or official INSEE EN terms) to rank split candidates.",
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
            "Reverse-map an official NAF 2025 subclass (e.g. '47.91Y', '47.72G', '46.89Y') back to "
            "all NAF rev. 2 (2008) subclasses that map into it, citing INSEE correspondence notes."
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
            "Search official INSEE NAF rev. 2 (FR) and NAF 2025 (FR + EN) class and subclass headings "
            "using accent-insensitive keyword matching."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search keywords in French or English (e.g. 'intermediation', 'footwear', 'chaussures').",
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
            "Batch-check a list of test or anonymized cases (each with id, naf2008, activity_description) "
            "against the official NAF 2008 -> NAF 2025 table. Named explicitly for synthetic/anonymized "
            "verification batches rather than live client databases."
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
                    "description": "List of fictional or anonymized cases to verify.",
                }
            },
            "required": ["cases"],
        },
    },
]


class McpSession:
    def __init__(self, engine: NafEngine) -> None:
        self.engine = engine
        self.protocol_version: str = DEFAULT_PROTOCOL_VERSION

    def _negotiate_protocol(self, requested: Any) -> str:
        if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS:
            return requested
        return DEFAULT_PROTOCOL_VERSION

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        method = req.get("method")
        req_id = req.get("id")

        # JSON-RPC notifications have no id and expect no response
        if req_id is None:
            return None

        if not isinstance(method, str):
            return _error_response(req_id, -32600, "Invalid Request: 'method' must be a string.")

        raw_params = req.get("params")
        if raw_params is None:
            params: dict[str, Any] = {}
        elif isinstance(raw_params, dict):
            params = raw_params
        else:
            return _error_response(req_id, -32602, "Invalid params: expected a JSON object.")

        if method == "initialize":
            self.protocol_version = self._negotiate_protocol(params.get("protocolVersion"))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": self.protocol_version,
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
            args = params.get("arguments")
            if args is None:
                args = {}
            elif not isinstance(args, dict):
                return _error_response(req_id, -32602, "Invalid params: 'arguments' must be an object.")

            try:
                if name == "lookup_naf_code":
                    if not isinstance(args.get("code"), str):
                        return _error_response(req_id, -32602, "Missing or non-string 'code' argument.")
                    data = self.engine.lookup_code(
                        code=args["code"],
                        edition=str(args.get("edition", "both")),
                    )
                elif name == "map_naf2008_to_naf2025":
                    if not isinstance(args.get("code"), str):
                        return _error_response(req_id, -32602, "Missing or non-string 'code' argument.")
                    hint = args.get("activity_hint")
                    if hint is not None and not isinstance(hint, str):
                        return _error_response(req_id, -32602, "'activity_hint' must be a string.")
                    data = self.engine.map_2008_to_2025(
                        code=args["code"],
                        activity_hint=hint,
                        limit=_parse_limit(args.get("limit"), default=10),
                    )
                elif name == "reverse_map_naf2025_to_naf2008":
                    if not isinstance(args.get("code"), str):
                        return _error_response(req_id, -32602, "Missing or non-string 'code' argument.")
                    data = self.engine.reverse_map_2025_to_2008(
                        code=args["code"],
                        limit=_parse_limit(args.get("limit"), default=25),
                    )
                elif name == "search_naf_labels":
                    if not isinstance(args.get("query"), str):
                        return _error_response(req_id, -32602, "Missing or non-string 'query' argument.")
                    data = self.engine.search_labels(
                        query=args["query"],
                        edition=str(args.get("edition", "both")),
                        limit=_parse_limit(args.get("limit"), default=10),
                    )
                elif name == "audit_fictional_portfolio":
                    cases = args.get("cases")
                    if not isinstance(cases, list):
                        return _error_response(req_id, -32602, "'cases' must be a JSON array.")
                    data = self.engine.audit_portfolio(cases)
                else:
                    return _error_response(req_id, -32602, f"Unknown tool: {name!r}")

                is_err = bool(data.get("error"))
                result: dict[str, Any] = {
                    "content": [
                        {"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}
                    ],
                    "isError": is_err,
                }
                if self.protocol_version in STRUCTURED_CONTENT_VERSIONS and not is_err:
                    result["structuredContent"] = data
                return {"jsonrpc": "2.0", "id": req_id, "result": result}
            except ValueError as exc:
                return _error_response(req_id, -32602, str(exc))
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


def _parse_limit(raw: Any, default: int) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError("'limit' must be an integer between 1 and 50.")
    if not (1 <= raw <= 50):
        raise ValueError("'limit' must be between 1 and 50.")
    return raw


def _write_message(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_request(engine: NafEngine, req: dict[str, Any]) -> dict[str, Any] | None:
    """Stateless convenience wrapper around McpSession.handle_request."""
    return McpSession(engine).handle_request(req)


def serve() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    session = McpSession(NafEngine())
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
        try:
            resp = session.handle_request(req)
        except Exception as exc:
            resp = _error_response(req.get("id"), -32603, f"Internal error: {exc}")
        if resp is not None:
            _write_message(resp)


if __name__ == "__main__":
    serve()
