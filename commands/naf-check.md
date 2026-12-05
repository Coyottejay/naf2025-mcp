Use the `naf2025` MCP server to check the NAF/APE code or activity provided by the user: `$ARGUMENTS`.

1. If the input looks like a code (4 digits or 4 digits + letter), call `lookup_naf_code` with `edition: "both"` first — do not guess the edition from the suffix letter. Otherwise call `search_naf_labels`.
2. Based on what `lookup_naf_code` returns:
   - If the code is a NAF rev. 2 (2008) subclass, call `map_naf2008_to_naf2025`.
   - If the code is a NAF 2025 subclass, call `reverse_map_naf2025_to_naf2008`.
3. Whenever `edition_shift` or `parent_class_shift` is present, show both official headings (NAF rev. 2 / 2008 and NAF 2025) with their exact INSEE URLs returned by the tool.
4. For any `multiple_targets` split (or 4-digit class input), state the target count, give a one-sentence summary, and ask a follow-up question about the business's main activity. Remind the reader that INSEE assigns official APE codes automatically on January 1, 2027.
