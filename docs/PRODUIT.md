# Produit — naf2025-mcp

## Pour qui et pourquoi
- **Utilisateurs** : professionnels, assistants IA (via MCP stdio ou plugin Grok Build) et vérificateurs humains qui contrôlent des codes NAF/APE français avant la bascule NAF 2025 du 1er janvier 2027 (source : `README.md`, `skills/naf2025-check/SKILL.md`).
- **Problème résolu** : éviter les contresens sur les codes réutilisés ou éclatés entre NAF rév. 2 (2008) et NAF 2025 (216 sous-classes en éclatement 1-vers-N, 23 classes à 4 chiffres entièrement réaffectées, ex. `47.91` et `20.51`).
- **Valeur attendue** : réponses déterministes lues exclusivement dans les tables officielles INSEE embarquées (`data/naf_data.json`), liens exacts vers les pages de métadonnées INSEE et maintien de la revue humaine en cas d'ambiguïté.

## Principes produit
- **Zéro dépendance tierce et fonctionnement hors ligne** : Python 3.10+ bibliothèque standard uniquement, sans clé API ni appel réseau à l'exécution (`server/naf_engine.py`, `server/naf2025_mcp.py`).
- **Double édition systématique** : `lookup_naf_code` inspecte par défaut les éditions 2008 et 2025 pour détecter les collisions et changements de périmètre (`edition_shift`, `parent_class_shift`).
- **Honnêteté sur les éclatements et le classement** : tout éclatement 1-vers-N garde `requires_human_review: true` ; un indice d'activité sans terme discriminant dans les libellés INSEE retourne `ranking_applied: false` au lieu d'un faux classement.
- **Traçabilité INSEE vérifiable** : chaque code cité porte son URL officielle `insee.fr`, et `data/naf_data.json` embarque les empreintes SHA-256 des 5 fichiers sources INSEE (Licence Ouverte 2.0, vérifiables par `scripts/build_data.py --refresh --verify-checksums`).

## Hors périmètre
- Ne jamais attribuer ni certifier un code APE officiel à valeur juridique (seul l'INSEE affecte les codes NAF 2025 le 1er janvier 2027).
- Ne jamais stocker, commiter ni exposer de données réelles d'entreprises ou de clients (les lots d'`evals/fictional_cases.json` restent 100 % fictifs).
- Ne jamais deviner un libellé ou une correspondance hors des tables officielles INSEE embarquées, ni ajouter de dépendance `pip` ou d'appel réseau caché dans le serveur MCP.

## Objectif chiffré
- Mesure : nombre d'écarts sur les 13 contrôles de référence produit (9 cas fictifs d'`evals/fictional_cases.json`, 2 collisions de classes `47.91` et `20.51`, 2 invariants structurels INSEE `216` éclatements et `23` classes réaffectées)
- Cible : `== 0`
- Unité : écarts
- Commande : `python3 -B outils/mesurer_evals.py`
