#!/usr/bin/env bash
# Prépare et vérifie l'environnement pour naf2025-mcp (Python 3.10+ stdlib uniquement, zéro dépendance pip).
# Aucun accès réseau ni écriture dans $HOME.
set -euo pipefail
cd "$(dirname "$0")/../.." || exit 1
export PYTHONDONTWRITEBYTECODE=1

command -v python3 >/dev/null || { echo "ROUGE : python3 absent" >&2; exit 1; }
python3 -B -c '
import json, pathlib, sys
if sys.version_info < (3, 10):
    sys.exit(f"ROUGE : Python 3.10+ requis (trouvé {sys.version.split()[0]})")
data_path = pathlib.Path("data/naf_data.json")
if not data_path.is_file():
    sys.exit("ROUGE : data/naf_data.json introuvable")
raw = json.loads(data_path.read_text(encoding="utf-8"))
counts = raw.get("metadata", {}).get("counts", {})
n_mappings = counts.get("mappings", 0)
if not counts or n_mappings <= 0:
    sys.exit("ROUGE : data/naf_data.json incomplet")
print(f"OK : Python {sys.version.split()[0]}, {n_mappings} correspondances INSEE chargées.")
'
