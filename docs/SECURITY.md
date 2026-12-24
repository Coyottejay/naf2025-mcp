# Sécurité et modèle de menace — naf2025-mcp

## Données et règles du dépôt
- **Dépôt public (licence MIT)** : seules les tables officielles publiques INSEE (Licence Ouverte / Etalab 2.0, `data/naf_data.json`) et des cas 100 % fictifs (`evals/fictional_cases.json`) sont versionnés.
- **Zéro donnée réelle ni secret** : aucune donnée de client ou d'entreprise réelle, aucun SIREN/SIRET réel, aucune clé API ni chemin local privé dans le code, les tests, les commits ou les journaux.
- **Hors ligne à l'exécution** : `server/naf_engine.py` et `server/naf2025_mcp.py` lisent uniquement `data/naf_data.json` localement ; seul `scripts/build_data.py --refresh` télécharge manuellement les 5 fichiers officiels `insee.fr` avec vérification SHA-256.

## Menaces bloquées par essai négatif
- **Faux classement ou suppression de la revue humaine** : `test_4791b_split_ranking_and_zero_match_honesty` et `test_fictional_eval_suite_all_assertions` bloquent tout faux `ranking_applied: true` sur un synonyme absent des libellés INSEE (`running shoes`) et le retrait de `requires_human_review` sur `map_2008_to_2025` ; `tests/test_product_guardrails.py` bloque en plus le retrait de `requires_human_review` sur les classes à 4 chiffres et dans `audit_portfolio`, l'altération des URL INSEE des cibles, la troncature de la liste de cibles et l'altération de l'avertissement officiel `OFFICIAL_DISCLAIMER`.
- **Confusion silencieuse entre éditions ou code invalide** : `test_4791_scope_shift_is_flagged_with_both_urls`, `test_2051_reassigned_class_number`, `test_edition_shift_warnings_non_empty`, `test_audit_portfolio_handles_class_input_and_non_dict_entry` et `test_bilingual_search_and_error_validation` vérifient les alertes de collision (`warnings` non vide), le refus d'édition invalide (`2099`) et les requêtes vides.
- **Plantage ou dérive du serveur MCP stdio sur entrée malveillante** : `test_mcp_2025_11_25_all_five_tools_and_error_recovery` et `test_mcp_2024_11_05_omits_structured_content_and_rejects_future_version` bloquent JSON cassé (`-32700`), paramètres non-objet (`-32602`), outil inconnu (`-32602`), version de protocole future (`2099-01-01`), erreur silencieuse sur `stderr`, et vérifient que le serveur reste vivant (`ping`).
- **Altération des sources INSEE** : `scripts/build_data.py --verify-checksums` échoue si les SHA-256 des 5 fichiers INSEE divergent des empreintes enregistrées dans `data/naf_data.json`.

## Hors modèle de menace
- Déni de service réseau ou authentification HTTP : le serveur communique uniquement en stdio local avec le client hôte (aucun port réseau ouvert).
- Contestation juridique du code APE officiel attribué par l'INSEE (hors périmètre de l'outil, rappelé dans `OFFICIAL_DISCLAIMER`).
