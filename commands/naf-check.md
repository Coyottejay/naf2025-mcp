Use the `naf2025` MCP server to check the NAF/APE code or activity provided by the user: `$ARGUMENTS`.

1. Call `lookup_naf_code` (with `edition: "both"`) if the input looks like a code, or `search_naf_labels` if it is a keyword/activity description.
2. If it is a NAF rev. 2 (2008) subclass, also call `map_naf2008_to_naf2025`.
3. Present both dated definitions whenever a code changed meaning between NAF rev. 2 (2008) and NAF 2025, cite the exact official INSEE URLs returned by the tools, give a one-sentence finding, and ask a follow-up question whenever the mapping is `multiple`.
4. Remind the reader that INSEE assigns official APE codes automatically on January 1, 2027; this output is for verification and human review.
