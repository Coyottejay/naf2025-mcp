---
name: naf2025-check
description: Check French INSEE NAF rev. 2 (2008) vs NAF 2025 activity codes, flag reassigned class numbers and scope shifts (such as 47.91 and 20.51), inspect official 1-to-N correspondence splits, and link each code's official INSEE page.
when-to-use: Use when the user asks about a French NAF or APE code, the January 1, 2027 NAF 2025 transition, code correspondence between NAF rev. 2 and NAF 2025, or whether a code changed meaning.
argument-hint: <naf-code-or-activity>
user-invocable: true
license: MIT
compatibility: Requires python3 3.10+ (standard library only, no pip packages; macOS/Linux)
metadata:
  author: Jay (Coyottejay)
  short-description: Official INSEE NAF 2008 <-> NAF 2025 verifier and split analyzer
---

# NAF 2025 Verification Skill

Verify French business activity codes (NAF / APE) strictly against the bundled official INSEE tables via the `naf2025` MCP server. Do not rely on model memory for NAF headings or correspondences.

## Rules

1. **Always start with `lookup_naf_code` (`edition: "both"`).**
   - Do not guess a subclass's edition from its suffix letter (`47.72G` is a NAF 2025 code, not 2008).
   - Call `lookup_naf_code(code, edition="both")` first for any 4-digit class or 5-character subclass.
   - If the code exists in `naf2008`, follow up with `map_naf2008_to_naf2025` (pass `activity_hint` if the user described the business activity).
   - If the code exists in `naf2025`, follow up with `reverse_map_naf2025_to_naf2008`.
   - If the user gave an activity description instead of a code, call `search_naf_labels`.

2. **Show both editions whenever a code number changed meaning or scope.**
   - When `edition_shift` or `parent_class_shift` is present (for example `47.91` or `20.51`), show both official headings and both INSEE links side by side:
     - **NAF rev. 2 (2008)** heading + `naf2008_url`
     - **NAF 2025 (effective 2027-01-01)** FR & EN headings + `naf2025_url`

3. **Keep human review on every split (`multiple_targets`) and unranked hint.**
   - Never claim an "official" APE code. INSEE assigns official NAF 2025 APE codes automatically on January 1, 2027 (`https://www.insee.fr/fr/information/6790269`).
   - When `status == "multiple_targets"`, state the exact number of official targets, distinguish single-target many-to-1 vs 1-to-1 mappings accurately, note if `ranking_applied` is `false`, and ask a concrete follow-up question about the company's actual principal activity.

4. **Link the exact INSEE metadata URL returned by the tool** for every code cited.
