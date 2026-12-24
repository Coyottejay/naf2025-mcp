---
name: verify
description: "Vérifier un changement sur naf2025-mcp en lançant le vrai serveur MCP stdio et la CLI, puis en cherchant les cas limites du diff. À utiliser avant tout commit modifiant le comportement, sauf docs ou tests seuls."
---

Avant tout commit qui modifie le comportement de `naf2025-mcp` :

## Démarrer le vrai produit
- Commande : `bash outils/essayer-produit.sh` (lance la vraie CLI `server/naf_engine.py` et le vrai serveur MCP stdio `server/naf2025_mcp.py` sur un protocole `2025-11-25`, vérifie les 5 outils et les parcours clés, s'arrête seul en moins de 5 s et échoue si le produit est cassé).

## Essayer de casser ce changement
1. Lancer `bash tests/tout.sh`.
2. Lancer `bash outils/essayer-produit.sh` puis `python3 -B outils/mesurer_evals.py --strict`.
3. Tester manuellement les cas limites propres au diff sur le serveur MCP stdio (`python3 -B server/naf2025_mcp.py`) ou la CLI (`python3 -B server/naf_engine.py`) : code mal formé ou vide, édition inconnue, classe 4 chiffres (`47.91`) passée à `map`, synonyme sans correspondance TF-IDF (`running shoes` -> `ranking_applied: false`), sous-classe sans correspondance (`46.89Y`), négociation `2024-11-05` vs version future (`2099-01-01`), JSON cassé suivi d'un `ping`.
4. Vérifier qu'aucun processus `naf2025_mcp.py` résiduel ne reste actif et que `stderr` reste vide.
5. Rapporter exactement ce qui a été lancé et ce que cela a montré. Si le produit ne démarre pas ou casse, coller l'erreur exacte et corriger avant de commiter.
