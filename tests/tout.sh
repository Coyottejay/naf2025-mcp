#!/usr/bin/env bash
# Script d'essais unique pour naf2025-mcp (agent, GitHub Actions, humain).
# Efface tous ses dossiers temporaires à la sortie. Échoue si python3 manque, si 0 essai est joué
# ou si un essai est sauté sans tests/sauts-autorises.txt.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1

T=$(mktemp -d "${TMPDIR:-/tmp}/essais-naf2025-XXXXXX")
mkdir -p "$T/tmp"
export TMPDIR="$T/tmp"
nettoyer() { rm -rf -- "$T"; }
trap nettoyer EXIT INT TERM HUP

lancer_python() {
  command -v python3 >/dev/null || { echo "ROUGE python : python3 absent" >&2; return 1; }
  python3 -B -c '
import ast, pathlib, sys
ig = {".git", ".venv", ".venv-essais", "node_modules", "__pycache__"}
for p in pathlib.Path(".").rglob("*.py"):
    if any(x in ig for x in p.parts) or not (p.name.startswith("test_") or p.name.endswith("_test.py")):
        continue
    try:
        a = ast.parse(p.read_text(encoding="utf-8-sig"))
    except SyntaxError:
        continue
    if any(
        (isinstance(n, ast.FunctionDef) and n.name.startswith("test_"))
        or (isinstance(n, ast.Import) and any(i.name == "pytest" for i in n.names))
        or (isinstance(n, ast.ImportFrom) and n.module == "pytest")
        for n in a.body
    ):
        sys.exit(f"ROUGE python : essais style pytest dans {p} mais pytest absent")
' || return 1

  local log="$T/unittest.log"
  python3 -B -m unittest discover -s tests -p 'test_*.py' -v >"$log" 2>&1
  local rc=$?
  cat "$log"
  [ "$rc" -eq 0 ] || return "$rc"
  grep -Eq '^Ran [1-9][0-9]* test' "$log" || { echo "ROUGE python : aucun essai joué" >&2; return 1; }
  if grep -Eq 'skipped=[1-9]' "$log" && [ ! -s tests/sauts-autorises.txt ]; then
    echo "ROUGE python : essai sauté sans tests/sauts-autorises.txt" >&2
    return 1
  fi
}

lancer_python
