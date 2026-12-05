# naf2025-mcp

**Grok Build plugin and zero-dependency Python MCP server for checking French INSEE NAF rev. 2 (2008) ↔ NAF 2025 business activity codes ahead of the January 1, 2027 transition.**

Python 3.10+ standard library only (no `pip` packages, no API keys). Every answer is read from the bundled official public INSEE reference tables (October 2026 release) and links to the official INSEE metadata pages for each edition.

---

## Why This Matters (`47.91` in 30 Seconds)

Ask what French activity code **`47.91`** means:

| Edition | Code | Official INSEE Heading | Official INSEE Page |
|---|---|---|---|
| **NAF rev. 2 (2008)** | `47.91` | *Vente à distance* (Mail order / Internet retail) | [insee.fr/fr/metadonnees/nafr2/classe/47.91](https://www.insee.fr/fr/metadonnees/nafr2/classe/47.91) |
| **NAF 2025** (effective 2027-01-01) | `47.91` | *Activités de service d’intermédiation pour le commerce de détail non spécialisé* (*Intermediation service activities for non-specialised retail sale*) | [insee.fr/fr/metadonnees/naf2025/classe/47.91](https://www.insee.fr/fr/metadonnees/naf2025/classe/47.91) |

In the same transition:
- The 2008 subclass **`47.91B`** (*Vente à distance sur catalogue spécialisé*) maps to **36** different NAF 2025 subclasses (reclassified by product sold rather than sales channel) — and none of `47.91B` maps into `47.91Y`.
- Across the full nomenclature (verified by `python3 -B server/naf_engine.py stats`):
  - **216 / 732** NAF rev. 2 subclasses map to multiple NAF 2025 subclasses.
  - **23** four-digit class numbers are completely reassigned (none of their 2008 subclasses map back into the same class number — for example `20.51`: *Explosives* in 2008 → *Liquid biofuels* in 2025; `25.30`: *Steam generators* → *Weapons and ammunition*).

---

## Try It Locally Right Now

```bash
# 1. Inspect the 47.91 edition scope shift
python3 -B server/naf_engine.py lookup 47.91

# 2. Check the 1-to-36 split for 47.91B (optional TF-IDF keyword hint)
python3 -B server/naf_engine.py map 47.91B --hint "retail sale of footwear" --limit 3

# 3. Reverse-map NAF 2025 subclass 47.91Y (13 incoming 2008 subclasses)
python3 -B server/naf_engine.py reverse 47.91Y

# 4. Run the fictional verification batch
python3 -B server/naf_engine.py audit evals/fictional_cases.json

# 5. Recompute the structural counts (216 splits, 23 reassigned classes)
python3 -B server/naf_engine.py stats

# 6. Run all unit, eval, manifest, and live stdio MCP tests
python3 -B -m unittest discover -s tests -v
```

Example excerpt from `python3 -B server/naf_engine.py lookup 47.91`:

```json
{
  "normalized_code": "47.91",
  "editions": {
    "naf2008": {
      "code": "47.91",
      "label_fr": "Vente à distance",
      "url": "https://www.insee.fr/fr/metadonnees/nafr2/classe/47.91"
    },
    "naf2025": {
      "code": "47.91",
      "label_fr": "Activités de service d’intermédiation pour le commerce de détail non spécialisé",
      "label_en": "Intermediation service activities for non-specialised retail sale",
      "url": "https://www.insee.fr/fr/metadonnees/naf2025/classe/47.91"
    }
  },
  "edition_shift": {
    "kind": "scope_shift_or_split",
    "severity": "high"
  }
}
```

---

## Install in Grok Build

```bash
grok plugin install Coyottejay/naf2025-mcp --trust
```

This bundles:
- **`.mcp.json`** — `naf2025` stdio MCP server (`python3 ${GROK_PLUGIN_ROOT}/server/naf2025_mcp.py`, supporting MCP protocol versions `2024-11-05` through `2025-11-25`)
- **`skills/naf2025-check/SKILL.md`** — verification workflow instructing the model to check both editions first, show both INSEE links on shifts, and keep human review on splits
- **`commands/naf-check.md`** — `/naf-check <code-or-activity>` slash command

> Requires `python3` (3.10+) on `PATH` (macOS / Linux). No virtual environment or third-party packages required.

### Verified on Grok Build `1.0.104`

```text
$ grok --version
grok 1.0.104 (c886b8920efa)

$ grok plugin validate .
Plugin manifest is valid.
  name: naf2025-mcp
  version: 0.1.0
  components: 1 skill dir(s), 1 command dir(s), 0 agent dir(s), MCP servers

$ grok mcp doctor
  naf2025 (stdio: python3 .../naf2025-mcp/server/naf2025_mcp.py)
    ✓ command found
    ✓ server started (0.0s)
    ✓ handshake OK (protocol 2025-11-25)
    ✓ 5 tools discovered

$ grok mcp list-tools naf2025
Tools for naf2025 (5):
- audit_fictional_portfolio (cases)
- lookup_naf_code (code, edition)
- map_naf2008_to_naf2025 (code, activity_hint, limit)
- reverse_map_naf2025_to_naf2008 (code, limit)
- search_naf_labels (query, edition, limit)
```

### Live Session Trace (`grok-4.7`, `--disable-web-search`)

Executed from `/tmp` with the plugin installed from `Coyottejay/naf2025-mcp` and web search disabled (forcing all answers to come strictly from the MCP server):

```bash
grok -p --disable-web-search --no-memory --cwd /tmp \
  "Answer in English: Does French NAF code 47.91 still mean distance selling? Use the naf2025 plugin."
```

Observed tool calls (18 s, exit 0):
1. Read `skills/naf2025-check/SKILL.md`
2. `naf2025__lookup_naf_code({"code": "47.91", "edition": "both"})`
3. `naf2025__map_naf2008_to_naf2025({"code": "47.91A", "limit": 50})`
4. `naf2025__map_naf2008_to_naf2025({"code": "47.91B", "limit": 50})`
5. `naf2025__reverse_map_naf2025_to_naf2008({"code": "47.91Y", "limit": 50})`

Observed answer excerpt:
> No. In NAF 2025 the number **47.91** no longer means distance selling. Until 31 December 2026 the code in force is still NAF rev. 2 (2008), where it does.
> - **NAF rev. 2 (2008):** *Vente à distance* — `insee.fr/fr/metadonnees/nafr2/classe/47.91`
> - **NAF 2025 (effective 1 January 2027):** *Intermediation service activities for non-specialised retail sale* — `insee.fr/fr/metadonnees/naf2025/classe/47.91`
> - **47.91A** maps to 3 NAF 2025 subclasses (`47.11L`, `47.12H`, `47.91Y`); **47.91B** maps to 36 NAF 2025 subclasses (reclassified by product sold); **47.91Y** receives intermediation from 13 NAF 2008 subclasses.
> - Ends by reminding the user that INSEE assigns official APE codes automatically on 1 January 2027 and asking whether the business sells goods on its own account or only intermediates.

---

## MCP Tools

| Tool | What it does |
|---|---|
| `lookup_naf_code` | Look up a 4-digit class (`47.91`, `20.51`) or 5-char subclass (`47.91B`, `47.72G`, `47.91Y`) across NAF rev. 2 (2008) and NAF 2025, flagging reassigned class numbers and scope shifts. |
| `map_naf2008_to_naf2025` | Map a NAF rev. 2 subclass to official NAF 2025 target(s), distinguishing exact 1-to-1, single-target many-to-1, and 1-to-N splits. Optional `activity_hint` uses deterministic TF-IDF keyword overlap over official FR/EN INSEE headings (explicitly reports `ranking_applied: false` when no discriminating term matches). |
| `reverse_map_naf2025_to_naf2008` | List all NAF rev. 2 subclasses feeding into a NAF 2025 subclass (including INSEE's explicit unmapped note for `46.89Y`). |
| `search_naf_labels` | Accent-insensitive keyword search across official FR (2008 + 2025) and EN (2025) INSEE headings. |
| `audit_fictional_portfolio` | Batch-check a JSON list of fictional or anonymized cases, returning a verdict (`single_target`, `needs_human_review`, `subclass_required`, `invalid_code`), one-sentence reason, and official INSEE URLs. |

---

## Data Provenance & Verification

`data/naf_data.json` is generated from five public INSEE reference files (French Open Licence 2.0 / *Licence Ouverte Etalab 2.0*) and records the SHA-256 hash of each source file:

- **NAF 2025 structure (Maj 2026-10 FR + EN)** and **correspondence table (`NAF rév. 2 -> NAF 2025`)**: [insee.fr/fr/information/8181066](https://www.insee.fr/fr/information/8181066)
- **NAF rev. 2 (2008) classes (N4) & subclasses (N5)**: [insee.fr/fr/information/2120875](https://www.insee.fr/fr/information/2120875)

Rebuild and verify checksums against the committed hashes:

```bash
python3 scripts/build_data.py --refresh --verify-checksums
```

## Official Scope & Disclaimer

INSEE automatically assigns the official NAF 2025 APE code to registered French businesses on **January 1, 2027** ([INSEE FAQ](https://www.insee.fr/fr/information/6790269?question=ai-je-des-demarches-a-effectuer-suite-a-l-entree-en-vigueur-de-la-naf-2025)). This tool is a verification and comparison aid for human reviewers; it never assigns an official legal APE code, and every case in `evals/fictional_cases.json` is fictional.

## License

- Code and plugin files: [MIT](LICENSE)
- Bundled INSEE reference tables: French Open Licence 2.0 (*Licence Ouverte / Etalab 2.0*)
