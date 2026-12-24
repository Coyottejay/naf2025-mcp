# Travail dans le cloud et mode Projet — naf2025-mcp

Un fil cloud Claude charge `CLAUDE.md` (`@AGENTS.md`) et `.claude/skills/`, mais ni hooks, ni permissions `.claude/settings.json`, ni `.mcp.json`.

## Environnement cloud (Project settings > Environment)
- **Network access** : Disabled (ou Limited) — le dépôt n'a aucune dépendance tierce et fonctionne 100 % hors ligne sur `data/naf_data.json`.
- **Environment variables** : `PYTHONDONTWRITEBYTECODE=1`.
- **Setup script** : contenu de `outils/cloud/installer.sh`.

## Instructions du projet (Project settings > General > Project instructions)
```text
Ce projet construit naf2025-mcp dans le dépôt public Coyottejay/naf2025-mcp.
Lis d'abord : AGENTS.md, docs/PRODUIT.md, docs/SECURITY.md et docs/CLOUD.md.

- Un fil par travail. Pars de `main`, ouvre une demande de fusion en brouillon vers `main`. Jamais d'écriture directe sur `main` : le pilote fusionne après GitHub Actions et relecture.
- Pousse ta branche souvent. Avant « fini » : lance `bash tests/tout.sh`, `/verify` (`bash outils/essayer-produit.sh`) et `python3 -B outils/mesurer_evals.py --strict`, puis colle la sortie exacte.
- Un fil neuf relit la demande de fusion avec le but et le diff, sans ta conclusion (deux passes de correction au plus).
- Si un outil, accès ou donnée manque : dis quoi au premier message et arrête-toi, sans simuler.
- Politique de données : dépôt public MIT — aucune donnée réelle d'entreprise ou de client, aucun secret, aucun chemin privé, aucune dépense ni publication externe.
- Réponds en français simple et court, résultat en tête.
```

## Routine hebdomadaire d'entretien
```text
Entretien hebdomadaire de naf2025-mcp depuis `main` :
1. Repérer code mort, essais instables et écarts entre code, `README.md`, `skills/naf2025-check/SKILL.md` et `docs/`.
2. Mesurer l'objectif chiffré de `docs/PRODUIT.md` avec `python3 -B outils/mesurer_evals.py --strict` et vérifier `bash outils/essayer-produit.sh`.
3. Ouvrir une demande de fusion en brouillon vers `main` pour les nettoyages sûrs prouvés par `bash tests/tout.sh`.
```
