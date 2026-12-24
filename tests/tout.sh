#!/usr/bin/env bash
# Script d'essais unique pour naf2025-mcp (agent, GitHub Actions, humain).
# Efface tous ses dossiers temporaires à la sortie. Échoue si python3 manque, si 0 essai est joué
# ou si un essai sauté/retiré/attendu en échec n'est pas nommé en entier avec sa raison dans tests/sauts-autorises.txt.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1

T=$(mktemp -d "${TMPDIR:-/tmp}/essais-naf2025-XXXXXX")
mkdir -p "$T/tmp"
export TMPDIR="$T/tmp"
nettoyer() { rm -rf -- "$T"; }
trap nettoyer EXIT INT TERM HUP

verifier_sauts() {
  local log="$1" f=""
  [ -f tests/sauts-autorises.txt ] && f="tests/sauts-autorises.txt"
  awk -v f="$f" '
  BEGIN {
    if (f != "") {
      while ((getline l < f) > 0) {
        sub(/\r$/, "", l)
        if (l ~ /^[[:space:]]*($|#)/) continue
        p = index(l, "|")
        if (p > 0) {
          k = substr(l, 1, p - 1); r = substr(l, p + 1)
          gsub(/^[[:space:]]+|[[:space:]]+$/, "", k)
          gsub(/^[[:space:]]+|[[:space:]]+$/, "", r)
          if (k != "" && r != "") ok[k] = 1
        }
      }
      close(f)
    }
    n_tot = 0; n_nom = 0; prev = ""; prev_fq = ""
  }
  {
    sub(/\r$/, "")
    gsub(/\033\[[0-9;]*[A-Za-z]/, "")
    if ($0 ~ /^[^[:space:]].*::.+[[:space:]]+(SKIPPED|XFAIL|XPASS)([[:space:]]|$)/) {
      s = $0; sub(/[[:space:]]+(SKIPPED|XFAIL|XPASS).*$/, "", s); gsub(/[[:space:]]+$/, "", s)
      noms[++n_nom] = s; fqs[n_nom] = s; prev = ""; next
    }
    if ($0 ~ /^[^[:space:]]+[[:space:]]+\([^)]+\)[[:space:]]+\.\.\.[[:space:]]+(skipped|expected failure|unexpected success)([[:space:]]|$)/) {
      noms[++n_nom] = $1
      fq = $2; gsub(/^\(|\)$/, "", fq); fqs[n_nom] = fq; prev = ""; next
    }
    if (prev != "" && $0 ~ /\.\.\.[[:space:]]+(skipped|expected failure|unexpected success)([[:space:]]|$)/) {
      noms[++n_nom] = prev; fqs[n_nom] = prev_fq; prev = ""; next
    }
    if ($0 ~ /^[^[:space:]]+[[:space:]]+\([^)]+\)[[:space:]]*$/) {
      prev = $1; prev_fq = $2; gsub(/^\(|\)$/, "", prev_fq); next
    }
    prev = ""
    if ($0 ~ /^[[:space:]]*ok[[:space:]]+[0-9]+[[:space:]]+-[[:space:]]+.+[[:space:]]+#[[:space:]]*(SKIP|TODO)([[:space:]]|$)/) {
      s = $0
      sub(/^[[:space:]]*ok[[:space:]]+[0-9]+[[:space:]]+-[[:space:]]+/, "", s)
      sub(/[[:space:]]+#[[:space:]]*(SKIP|TODO).*$/, "", s)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", s)
      if (s != "") { noms[++n_nom] = s; fqs[n_nom] = s }
      next
    }
    if ($0 ~ /^OK \(/) {
      s = $0
      while (match(s, /(skipped|expected failures|unexpected successes)=[0-9]+/)) {
        t = substr(s, RSTART, RLENGTH); sub(/^[^=]+=/, "", t); n_tot += t + 0
        s = substr(s, RSTART + RLENGTH)
      }
    } else if ($0 ~ /^(#|ℹ)[[:space:]]+(skipped|todo|cancelled)[[:space:]]+[0-9]+$/) {
      n_tot += $NF + 0
    } else if ($0 ~ /^=*[[:space:]]*[0-9]+ .* in [0-9.]+s( \([0-9:]+\))?[[:space:]]*=*$/) {
      s = $0
      while (match(s, /[0-9]+[[:space:]]+(skipped|xfailed|xpassed|deselected)/)) {
        t = substr(s, RSTART, RLENGTH); sub(/[[:space:]].*$/, "", t); n_tot += t + 0
        s = substr(s, RSTART + RLENGTH)
      }
    } else if ($0 ~ /[1-9][0-9]*[[:space:]]+(skipped|todo|pending)([[:space:],;]|$)/) {
      s = $0
      while (match(s, /[0-9]+[[:space:]]+(skipped|todo|pending)/)) {
        t = substr(s, RSTART, RLENGTH); sub(/[[:space:]].*$/, "", t); n_tot += t + 0
        s = substr(s, RSTART + RLENGTH)
      }
    }
  }
  END {
    if (n_tot == 0 && n_nom == 0) exit 0
    if (n_tot > n_nom) {
      printf "ROUGE : %d essai(s) sauté(s)/retiré(s)/attendu(s) en échec sans nom complet dans la sortie du lanceur\n", n_tot - n_nom > "/dev/stderr"
      exit 1
    }
    rc = 0
    for (i = 1; i <= n_nom; i++) {
      nom = noms[i]; fq = fqs[i]; court = nom; sub(/^.*::/, "", court)
      if (!(nom in ok) && !(fq in ok) && !(court in ok)) {
        printf "ROUGE : essai sauté/attendu en échec non autorisé dans tests/sauts-autorises.txt : %s\n", nom > "/dev/stderr"
        rc = 1
      }
    }
    exit rc
  }' "$log"
}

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
  verifier_sauts "$log" || return 1
}

lancer_python
