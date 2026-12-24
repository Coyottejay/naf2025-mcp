#!/usr/bin/env bash
# Lance le vrai produit naf2025-mcp (serveur MCP stdio + CLI naf_engine.py),
# vérifie les parcours clés comme un utilisateur, puis s'arrête proprement (< 5 s).
set -euo pipefail
cd "$(dirname "$0")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1

python3 -B - <<'PY'
import json
import subprocess
import sys

def run_cli(*args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, "-B", "server/naf_engine.py", *args],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    if proc.stderr.strip():
        raise RuntimeError(f"stderr non vide sur CLI {args}: {proc.stderr}")
    return json.loads(proc.stdout)

# 1. Parcours CLI réel
lookup = run_cli("lookup", "47.91")
assert lookup["found"] is True, "lookup 47.91 introuvable"
assert lookup["edition_shift"]["kind"] == "scope_shift_or_split", "shift 47.91 manqué"

mapped = run_cli("map", "47.91B", "--hint", "retail sale of footwear", "--limit", "3")
assert mapped["status"] == "multiple_targets", "47.91B doit rester multiple_targets"
assert mapped["requires_human_review"] is True, "47.91B doit garder requires_human_review=True"
assert mapped["targets"][0]["code"] == "47.72G", f"top candidat inattendu: {mapped['targets'][0]}"

stats = run_cli("stats")
assert stats["naf2008_subclasses_splitting"] == 216, f"splits inattendus: {stats}"
assert stats["reassigned_class_numbers"] == 23, f"classes réaffectées inattendues: {stats}"

audit = run_cli("audit", "evals/fictional_cases.json")
assert audit["total_cases"] == 9, f"nombre de cas fictifs inattendu: {audit['total_cases']}"

# 2. Session réelle du serveur MCP stdio (protocole 2025-11-25)
messages = [
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "verify-smoke", "version": "1.0"},
        },
    },
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "lookup_naf_code", "arguments": {"code": "20.51"}},
    },
    {
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "map_naf2008_to_naf2025",
            "arguments": {"code": "47.91B", "activity_hint": "running shoes", "limit": 3},
        },
    },
    {
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {"name": "reverse_map_naf2025_to_naf2008", "arguments": {"code": "47.91Y"}},
    },
    {
        "jsonrpc": "2.0",
        "id": 6,
        "method": "tools/call",
        "params": {"name": "search_naf_labels", "arguments": {"query": "intermediation", "edition": "2025"}},
    },
    {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {
            "name": "audit_fictional_portfolio",
            "arguments": {"cases": [{"id": "SMOKE-1", "naf2008": "01.11Z"}]},
        },
    },
    {"jsonrpc": "2.0", "id": 8, "method": "ping"},
]
stdin_payload = "\n".join(json.dumps(m) for m in messages) + "\n"
proc = subprocess.run(
    [sys.executable, "-B", "server/naf2025_mcp.py"],
    input=stdin_payload,
    capture_output=True,
    text=True,
    timeout=10,
    check=True,
)
if proc.stderr.strip():
    raise RuntimeError(f"stderr non vide sur serveur MCP: {proc.stderr}")

responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
assert len(responses) == 8, f"attendu 8 réponses JSON-RPC, vu {len(responses)}"
assert responses[0]["result"]["protocolVersion"] == "2025-11-25"
tools = {t["name"] for t in responses[1]["result"]["tools"]}
assert len(tools) == 5, f"attendu 5 outils MCP, vu {sorted(tools)}"
assert responses[2]["result"]["structuredContent"]["edition_shift"]["kind"] == "reassigned_class_number"
assert responses[3]["result"]["structuredContent"]["ranking_applied"] is False
assert responses[3]["result"]["structuredContent"]["requires_human_review"] is True
assert responses[4]["result"]["structuredContent"]["total_sources"] == 13
assert responses[5]["result"]["structuredContent"]["total_matches"] > 0
assert responses[6]["result"]["structuredContent"]["findings"][0]["verdict"] == "single_target"
assert responses[7]["result"] == {}

print("OK : CLI naf_engine.py (4 commandes) + serveur MCP stdio (5 outils, 2025-11-25) vérifiés.")
PY
