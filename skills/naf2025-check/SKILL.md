---
name: naf2025-check
description: Verify French INSEE NAF rev. 2 (2008) vs NAF 2025 activity codes, flag reused code collisions (such as 47.91), inspect official 1-to-N correspondence splits, and cite dated INSEE source URLs.
when-to-use: Use when the user asks about a French NAF or APE code, NAF 2025 transition (January 1, 2027), code correspondence between NAF rev. 2 and NAF 2025, or whether a code changed meaning.
argument-hint: <naf-code-or-activity>
user-invocable: true
license: MIT
compatibility: Requires python3 (standard library only, no pip packages)
metadata:
  author: Jay (Coyottejay)
  short-description: Official INSEE NAF 2008 <-> NAF 2025 verifier and split analyzer
---

# NAF 2025 Verification Skill

Verify French business activity codes (NAF / APE) strictly against the bundled official INSEE tables via the `naf2025` MCP server. Never rely on model memory for NAF definitions or correspondences.

## Rules

1. **Always query the MCP server first.**
   - For a 4-digit class (e.g. `47.91`) or any code whose edition is unspecified, call `lookup_naf_code` with `edition: "both"`.
   - For a 5-character NAF rev. 2 (2008) subclass (e.g. `47.91B`, `62.01Z`), call `map_naf2008_to_naf2025` (pass `activity_hint` if the user described the business activity).
   - For a NAF 2025 subclass (e.g. `47.91Y`, `46.89Y`), call `reverse_map_naf2025_to_naf2008`.
   - For keyword lookup in French or English, call `search_naf_labels`.
   - For a batch of fictional/anonymized records, call `audit_fictional_portfolio`.

2. **Flag edition collisions explicitly.**
   - When `edition_shift` or `parent_class_shift` is present (for example `47.91` or `20.51`), display **both** dated definitions side by side:
     - **NAF rev. 2 (2008)** label + official INSEE URL
     - **NAF 2025 (effective 2027-01-01)** FR & EN labels + official INSEE URL

3. **Keep human review on every `multiple` split.**
   - Never declare an "official" APE code. INSEE automatically assigns the official NAF 2025 APE code on January 1, 2027 (`https://www.insee.fr/fr/information/6790269`).
   - When `status == "multiple"`, state the exact number of official targets, summarize the top candidates with their INSEE URLs, give a **one-sentence rationale**, and ask a concrete follow-up question about the company's actual principal activity.

4. **Cite the exact INSEE URL returned by the tool** for every code mentioned.
