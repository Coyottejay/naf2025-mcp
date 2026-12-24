# naf2025-mcp

## But
Plugin Grok Build et serveur MCP stdio Python 3.10+ sans dépendance tierce pour vérifier et comparer les codes d'activité INSEE NAF rév. 2 (2008) et NAF 2025 (en vigueur le 1er janvier 2027), signaler les classes réaffectées (`20.51`), les changements de périmètre (`47.91`) et les éclatements 1-vers-N (`47.91B`), avec liens officiels INSEE (source : `README.md`, `.grok-plugin/plugin.json`).

## Lancer en local
- Environnement (bibliothèque standard uniquement, zéro `pip`, tables embarquées dans `data/naf_data.json`) : `bash outils/cloud/installer.sh`
- CLI directe : `python3 -B server/naf_engine.py lookup 47.91` (ou `map`, `reverse`, `search`, `audit evals/fictional_cases.json`, `stats`)
- Serveur MCP stdio (JSON-RPC 2.0) : `python3 -B server/naf2025_mcp.py`
- Vérification complète du produit : `bash outils/essayer-produit.sh`

## Effort et mode
- Piloter et relire : `high` ; construire : `medium` ; problème dur : `xhigh`.
- Fils locaux : mode `Auto` ; ne jamais affaiblir un contrôle.

## Vérifier
- Avant tout commit ou demande de fusion : `bash tests/tout.sh`, `/verify` (`bash outils/essayer-produit.sh`) et `python3 -B outils/mesurer_evals.py --strict`.
- Tout défaut corrigé a un essai rouge avant, vert après. Aucun essai sauté sans raison écrite dans `tests/sauts-autorises.txt`.
- La CI GitHub (`.github/workflows/ci.yml`) joue la suite sur Python 3.10, 3.11, 3.12 et 3.13 en moins de 5 minutes.

## Règles non négociables
- **Dépôt public MIT** : aucune donnée réelle d'entreprise ou de client, aucun secret, aucun chemin privé ni identifiant personnel dans Git, les tests ou `evals/`.
- **Zéro dépendance tierce** : conserver la compatibilité Python 3.10+ bibliothèque standard uniquement.
- **Vérité INSEE et revue humaine** : ne jamais attribuer de code APE légal officiel (attribué automatiquement par l'INSEE le 1er janvier 2027), toujours garder `requires_human_review: true` sur les éclatements 1-vers-N, ne jamais simuler un classement quand aucun mot-clé discriminant ne correspond (`ranking_applied: false`), et toujours renvoyer les URL officielles INSEE.

## Principes du dépôt
- Documentation publique et traces Grok Build : `README.md`
- Skill utilisateur de vérification NAF : `skills/naf2025-check/SKILL.md`
- Produit et objectif chiffré : `docs/PRODUIT.md`
- Modèle de menace : `docs/SECURITY.md`
- Cloud et routine hebdomadaire : `docs/CLOUD.md`
