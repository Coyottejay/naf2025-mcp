#!/usr/bin/env bash
# Prépare et vérifie l'environnement pour naf2025-mcp (Python 3.10+ stdlib uniquement, zéro dépendance pip).
# Fonctionne exécuté depuis le dépôt ou collé hors du dépôt (Setup script cloud). Aucun accès réseau ni écriture dans $HOME.
set -euo pipefail
if [ ! -f data/naf_data.json ]; then
  if git_root=$(git rev-parse --show-toplevel 2>/dev/null) && [ -f "$git_root/data/naf_data.json" ]; then
    cd "$git_root"
  elif [ -f "${BASH_SOURCE[0]:-}" ] && [ -f "$(dirname "${BASH_SOURCE[0]}")/../../data/naf_data.json" ]; then
    cd "$(dirname "${BASH_SOURCE[0]}")/../.."
  fi
fi
export DEBIAN_FRONTEND=noninteractive
export PYTHONDONTWRITEBYTECODE=1

command -v python3 >/dev/null || { echo "ROUGE : python3 absent" >&2; exit 1; }
python3 -B -c '
import json, pathlib, sys
if sys.version_info < (3, 10):
    sys.exit(f"ROUGE : Python 3.10+ requis (trouvé {sys.version.split()[0]})")
data_path = pathlib.Path("data/naf_data.json")
if not data_path.is_file():
    sys.exit("ROUGE : data/naf_data.json introuvable (lancer depuis le dépôt naf2025-mcp)")
raw = json.loads(data_path.read_text(encoding="utf-8"))
counts = raw.get("metadata", {}).get("counts", {})
n_mappings = counts.get("mappings", 0)
if not counts or n_mappings <= 0:
    sys.exit("ROUGE : data/naf_data.json incomplet")
print(f"OK : Python {sys.version.split()[0]}, {n_mappings} correspondances INSEE chargées.")
'
