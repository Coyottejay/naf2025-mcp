# naf2025-mcp

**Grok Build plugin and zero-dependency MCP server for verifying French INSEE NAF rev. 2 (2008) ↔ NAF 2025 business activity codes ahead of the January 1, 2027 transition.**

Zero `pip` packages, zero API keys, Python 3.10+ standard library only. Grounded in the official public INSEE reference tables (updated October 2026) with exact INSEE metadata URLs on every answer.

---

## The 30-Second Test

Ask Grok Build after installing the plugin:

> **"Does code `47.91` still mean distance selling?"**

Without official tables, models frequently conflate the 2008 and 2025 editions. `naf2025-mcp` flags the semantic shift immediately and returns both dated INSEE definitions:

| Edition | Code | Official INSEE Heading | Source |
|---|---|---|---|
| **NAF rev. 2 (2008)** | `47.91` | *Vente à distance* (Mail order / Internet retail) | [insee.fr/fr/metadonnees/nafr2/classe/47.91](https://www.insee.fr/fr/metadonnees/nafr2/classe/47.91) |
| **NAF 2025** (effective 2027-01-01) | `47.91` | *Activités de service d’intermédiation pour le commerce de détail non spécialisé* (*Intermediation service activities for non-specialised retail sale*) | [insee.fr/fr/metadonnees/naf2025/classe/47.91](https://www.insee.fr/fr/metadonnees/naf2025/classe/47.91) |

And if you check `47.91B` (*Vente à distance sur catalogue spécialisé*), the server shows that it splits into **36** NAF 2025 subclasses (reclassified by product sold rather than sales channel), ranks candidates if you pass an activity hint (`chaussures` → `47.72G`, `livres` → `47.61Y`), keeps `requires_human_review: true`, and prompts for the business's actual principal activity.

Across the full nomenclature:
- **216 / 732** NAF rev. 2 subclasses split into multiple NAF 2025 subclasses.
- **23** 4-digit class numbers undergo a **full code-reuse collision** (for example `20.51`: *Explosives* in 2008 → *Liquid biofuels* in 2025; `25.30`: *Steam generators* → *Weapons and ammunition*).

---

## Install in Grok Build

```bash
grok plugin install Coyottejay/naf2025-mcp --trust
```

This registers:
- The **`naf2025`** stdio MCP server (`.mcp.json`, using `${GROK_PLUGIN_ROOT}`)
- The **`naf2025-check`** skill (`skills/naf2025-check/SKILL.md`)
- The **`/naf-check`** slash command (`commands/naf-check.md`)

> Requires `python3` (3.10+) on `PATH`. No virtual environment or third-party dependencies needed.

---

## Try It Locally Without Installing Anything

```bash
# 1. Inspect the 47.91 edition collision
python3 server/naf_engine.py lookup 47.91

# 2. Check a 1-to-36 split with an activity hint
python3 server/naf_engine.py map 47.91B --hint "vente en ligne de chaussures" --limit 3

# 3. Reverse-map a NAF 2025 subclass (13 incoming 2008 subclasses)
python3 server/naf_engine.py reverse 47.91Y

# 4. Run the fictional verification suite
python3 server/naf_engine.py audit evals/fictional_cases.json

# 5. Run all unit, eval, manifest, and live stdio MCP protocol tests
python3 -m unittest discover -s tests -v
```

---

## MCP Tools Exposed

| Tool | Purpose |
|---|---|
| `lookup_naf_code` | Look up any 4-digit class (`47.91`, `20.51`) or 5-char subclass (`47.91B`, `47.91Y`) across NAF rev. 2 (2008) and NAF 2025. Flags code-reuse collisions and semantic shifts. |
| `map_naf2008_to_naf2025` | Map a NAF rev. 2 subclass to official NAF 2025 target(s), distinguishing `unique` (1-to-1) vs `multiple` (1-to-N) splits with official INSEE disambiguation notes and optional activity-hint ranking. |
| `reverse_map_naf2025_to_naf2008` | List all NAF rev. 2 subclasses feeding into a NAF 2025 subclass (including INSEE's explicit note for new unmapped subclasses like `46.89Y`). |
| `search_naf_labels` | Accent-insensitive bilingual (French + official INSEE English) keyword search across classes and subclasses. |
| `audit_fictional_portfolio` | Batch-audit a list of synthetic/anonymized cases, returning a one-sentence grounded rationale, INSEE links, and a `requires_human_review` flag for each entry. |

---

## Data Provenance & Reproducibility

`data/naf_data.json` is built directly from five official public INSEE files (Licence Ouverte / Open Licence 2.0) and embeds their SHA-256 checksums:

- **NAF 2025 structure (Maj 2026-10, FR & EN)** and **official correspondence table (`NAF rév. 2 -> NAF 2025`)**: [insee.fr/fr/information/8181066](https://www.insee.fr/fr/information/8181066)
- **NAF rev. 2 (2008) classes (N4) & subclasses (N5)**: [insee.fr/fr/information/2120875](https://www.insee.fr/fr/information/2120875)

Rebuild the dataset from scratch at any time:

```bash
python3 scripts/build_data.py --refresh
```

## Official Scope & Disclaimer

INSEE automatically assigns the official NAF 2025 APE code to every registered French business on **January 1, 2027** ([INSEE FAQ](https://www.insee.fr/fr/information/6790269?question=ai-je-des-demarches-a-effectuer-suite-a-l-entree-en-vigueur-de-la-naf-2025)). This plugin is a verification, comparison, and explanation aid — it never assigns an official legal APE code, and all test records in `evals/fictional_cases.json` are 100% fictional.

## License

- Code & plugin files: [MIT](LICENSE)
- Bundled INSEE nomenclature tables: French Open Licence 2.0 (*Licence Ouverte / Etalab 2.0*)
