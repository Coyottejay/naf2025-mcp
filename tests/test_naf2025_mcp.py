"""End-to-end unit, eval, manifest, and stdio MCP protocol tests for naf2025-mcp."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from naf_engine import NafEngine, normalize_code  # noqa: E402


class TestNafEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = NafEngine(ROOT / "data" / "naf_data.json")
        cls.evals = json.loads((ROOT / "evals" / "fictional_cases.json").read_text(encoding="utf-8"))

    def test_dataset_collections_and_structural_stats(self) -> None:
        # Verify actual collections directly, not just metadata["counts"]
        self.assertEqual(len(self.engine.naf2008_classes), 615)
        self.assertEqual(len(self.engine.naf2008_subclasses), 732)
        self.assertEqual(len(self.engine.naf2025_classes), 651)
        self.assertEqual(len(self.engine.naf2025_subclasses), 747)
        self.assertEqual(len(self.engine.mappings), 1243)
        self.assertIn("46.89Y", self.engine.unmapped_naf2025)

        # Verify every NAF 2025 entry has official INSEE English labels
        self.assertTrue(all(v["label_en"] for v in self.engine.naf2025_classes.values()))
        self.assertTrue(all(v["label_en"] for v in self.engine.naf2025_subclasses.values()))

        # Recompute published README numbers directly from the loaded INSEE tables
        stats = self.engine.compute_summary_stats()
        self.assertEqual(stats["naf2008_subclasses_splitting"], 216)
        self.assertEqual(stats["reassigned_class_numbers"], 23)

    def test_code_normalization(self) -> None:
        self.assertEqual(normalize_code("4791"), ("47.91", "class"))
        self.assertEqual(normalize_code("47.91"), ("47.91", "class"))
        self.assertEqual(normalize_code("4791b"), ("47.91B", "subclass"))
        self.assertEqual(normalize_code(" 47.91y "), ("47.91Y", "subclass"))
        self.assertEqual(normalize_code("not-a-code")[1], "invalid")

    def test_4791_scope_shift_is_flagged_with_both_urls(self) -> None:
        res = self.engine.lookup_code("4791", edition="both")
        self.assertTrue(res["found"])
        self.assertEqual(res["normalized_code"], "47.91")
        self.assertEqual(res["editions"]["naf2008"]["label_fr"], "Vente à distance")
        self.assertEqual(
            res["editions"]["naf2025"]["label_en"],
            "Intermediation service activities for non-specialised retail sale",
        )
        self.assertEqual(
            res["editions"]["naf2008"]["url"],
            "https://www.insee.fr/fr/metadonnees/nafr2/classe/47.91",
        )
        self.assertEqual(
            res["editions"]["naf2025"]["url"],
            "https://www.insee.fr/fr/metadonnees/naf2025/classe/47.91",
        )
        self.assertEqual(res["edition_shift"]["kind"], "scope_shift_or_split")
        self.assertGreaterEqual(len(res["follow_up_questions"]), 2)

    def test_2051_reassigned_class_number(self) -> None:
        res = self.engine.lookup_code("20.51", edition="both")
        self.assertTrue(res["found"])
        self.assertEqual(res["editions"]["naf2008"]["label_fr"], "Fabrication de produits explosifs")
        self.assertEqual(res["editions"]["naf2025"]["label_en"], "Manufacture of liquid biofuels")
        self.assertEqual(res["edition_shift"]["kind"], "reassigned_class_number")

    def test_subclass_lookup_exposes_both_parent_class_urls_on_shift(self) -> None:
        res = self.engine.lookup_code("47.72G", edition="both")
        self.assertTrue(res["found"])
        self.assertIn("naf2025", res["editions"])
        self.assertNotIn("naf2008", res["editions"])

        res_4791b = self.engine.lookup_code("47.91B", edition="both")
        self.assertIn("parent_class_shift", res_4791b)
        self.assertEqual(
            res_4791b["parent_class_shift"]["naf2008_url"],
            "https://www.insee.fr/fr/metadonnees/nafr2/classe/47.91",
        )
        self.assertEqual(
            res_4791b["parent_class_shift"]["naf2025_url"],
            "https://www.insee.fr/fr/metadonnees/naf2025/classe/47.91",
        )

    def test_4791b_split_ranking_and_zero_match_honesty(self) -> None:
        shoes_fr = self.engine.map_2008_to_2025("47.91B", activity_hint="vente en ligne de chaussures")
        self.assertTrue(shoes_fr["found"])
        self.assertEqual(shoes_fr["status"], "multiple_targets")
        self.assertTrue(shoes_fr["requires_human_review"])
        self.assertTrue(shoes_fr["ranking_applied"])
        self.assertEqual(shoes_fr["total_targets"], 36)
        self.assertEqual(shoes_fr["targets"][0]["code"], "47.72G")

        footwear_en = self.engine.map_2008_to_2025("47.91B", activity_hint="online retail sale of footwear")
        self.assertTrue(footwear_en["ranking_applied"])
        self.assertEqual(footwear_en["targets"][0]["code"], "47.72G")

        # Natural English synonym not present in INSEE wording must NOT pretend to rank
        unmatched = self.engine.map_2008_to_2025("47.91B", activity_hint="running shoes", limit=3)
        self.assertFalse(unmatched["ranking_applied"])
        self.assertIn("No discriminating keyword match", unmatched["ranking_note"])
        self.assertTrue(unmatched["requires_human_review"])

    def test_single_target_bijective_vs_many_to_one(self) -> None:
        cereal = self.engine.map_2008_to_2025("01.11Z")
        self.assertEqual(cereal["status"], "single_target")
        self.assertEqual(cereal["relation"], "bijective_1_to_1")
        self.assertFalse(cereal["requires_human_review"])
        self.assertEqual(cereal["targets"][0]["code"], "01.11Y")
        self.assertEqual(cereal["targets"][0]["target_incoming_2008_count"], 1)

        # 01.13Z maps solely to 01.13Y, which consolidates 3 old subclasses (many-to-1)
        veg = self.engine.map_2008_to_2025("01.13Z")
        self.assertEqual(veg["status"], "single_target")
        self.assertEqual(veg["relation"], "single_target_many_to_one")
        self.assertEqual(veg["targets"][0]["code"], "01.13Y")
        self.assertGreater(veg["targets"][0]["target_incoming_2008_count"], 1)

    def test_reverse_mapping_counts_and_unmapped_subclass(self) -> None:
        rev_4791y = self.engine.reverse_map_2025_to_2008("47.91Y")
        self.assertTrue(rev_4791y["found"])
        self.assertEqual(rev_4791y["status"], "multiple_sources")
        self.assertEqual(rev_4791y["total_sources"], 13)
        source_codes = {s["code"] for s in rev_4791y["sources"]}
        self.assertIn("47.91A", source_codes)
        self.assertNotIn("47.91B", source_codes)

        # Single incoming source must have status="single_source" even if the 2008 source split forward
        rev_0111y = self.engine.reverse_map_2025_to_2008("01.11Y")
        self.assertEqual(rev_0111y["status"], "single_source")
        self.assertEqual(rev_0111y["total_sources"], 1)

        unmapped = self.engine.reverse_map_2025_to_2008("46.89Y")
        self.assertTrue(unmapped["found"])
        self.assertEqual(unmapped["status"], "unmapped_new_subclass")
        self.assertEqual(unmapped["total_sources"], 0)
        self.assertIn("pas de correspondance", unmapped["insee_note"].lower())

    def test_bilingual_search_and_error_validation(self) -> None:
        res_en = self.engine.search_labels("intermediation non-specialised retail", edition="2025")
        self.assertGreater(res_en["total_matches"], 0)
        self.assertEqual(res_en["results"][0]["code"], "47.91Y")

        res_fr = self.engine.search_labels("vente à distance", edition="2008")
        codes = [r["code"] for r in res_fr["results"]]
        self.assertIn("47.91", codes)

        bad_ed = self.engine.search_labels("footwear", edition="2099")
        self.assertIn("error", bad_ed)
        empty_q = self.engine.search_labels("   ")
        self.assertIn("error", empty_q)

    def test_fictional_eval_suite_all_assertions(self) -> None:
        audit = self.engine.audit_portfolio(self.evals["cases"])
        self.assertEqual(audit["total_cases"], len(self.evals["cases"]))
        by_id = {f["id"]: f for f in audit["findings"]}
        for case in self.evals["cases"]:
            finding = by_id[case["id"]]
            self.assertEqual(finding["verdict"], case["expected_verdict"], msg=case["id"])
            if "expected_relation" in case:
                self.assertEqual(finding.get("relation"), case["expected_relation"], msg=case["id"])
            if case.get("expected_total_targets") is not None:
                if case["expected_verdict"] != "invalid_code":
                    self.assertEqual(
                        finding.get("total_official_targets"),
                        case["expected_total_targets"],
                        msg=case["id"],
                    )
            if "expected_ranking_applied" in case:
                self.assertEqual(
                    finding.get("ranking_applied"),
                    case["expected_ranking_applied"],
                    msg=case["id"],
                )
            if case["expected_top_candidate"] is not None:
                cands = finding.get("candidates") or finding.get("top_candidates") or []
                self.assertEqual(cands[0]["code"], case["expected_top_candidate"], msg=case["id"])

        for check in self.evals["class_collision_checks"]:
            res = self.engine.lookup_code(check["code"], edition="both")
            self.assertEqual(res["edition_shift"]["kind"], check["expected_shift_kind"])
            self.assertEqual(res["editions"]["naf2008"]["label_fr"], check["expected_2008_fr"])
            if "expected_2025_fr" in check:
                self.assertEqual(res["editions"]["naf2025"]["label_fr"], check["expected_2025_fr"])
            self.assertEqual(res["editions"]["naf2025"]["label_en"], check["expected_2025_en"])

    def test_audit_portfolio_handles_class_input_and_non_dict_entry(self) -> None:
        audit = self.engine.audit_portfolio([{"id": "CLS", "naf2008": "47.91"}, "bad-item"])
        self.assertEqual(audit["summary_counts"]["subclass_required"], 1)
        self.assertEqual(audit["summary_counts"]["invalid"], 1)
        cls_finding = audit["findings"][0]
        self.assertEqual(cls_finding["verdict"], "subclass_required")
        self.assertEqual(
            cls_finding["naf2008_url"], "https://www.insee.fr/fr/metadonnees/nafr2/classe/47.91"
        )
        self.assertEqual([s["code"] for s in cls_finding["subclasses"]], ["47.91A", "47.91B"])


class TestMcpStdioProtocol(unittest.TestCase):
    def _run_session(self, messages: list[dict | str]) -> list[dict]:
        stdin_payload = "\n".join(
            m if isinstance(m, str) else json.dumps(m) for m in messages
        ) + "\n"
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "server" / "naf2025_mcp.py")],
            input=stdin_payload,
            text=True,
            capture_output=True,
            timeout=15,
            check=True,
        )
        self.assertEqual(proc.stderr, "", msg=f"Unexpected stderr: {proc.stderr}")
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    def test_mcp_2025_11_25_all_five_tools_and_error_recovery(self) -> None:
        """Matches Grok Build's rmcp client (protocolVersion 2025-11-25)."""
        responses = self._run_session(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "rmcp-test", "version": "1.0"},
                    },
                },
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "lookup_naf_code", "arguments": {"code": "47.91"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "map_naf2008_to_naf2025",
                        "arguments": {"code": "47.91B", "activity_hint": "footwear"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "reverse_map_naf2025_to_naf2008", "arguments": {"code": "47.91Y"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "search_naf_labels", "arguments": {"query": "intermediation", "edition": "2025"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {
                        "name": "audit_fictional_portfolio",
                        "arguments": {"cases": [{"id": "T1", "naf2008": "01.11Z"}]},
                    },
                },
                # Invalid edition -> must set isError: true
                {
                    "jsonrpc": "2.0",
                    "id": 8,
                    "method": "tools/call",
                    "params": {"name": "lookup_naf_code", "arguments": {"code": "47.91", "edition": "invalid"}},
                },
                # Empty search -> must set isError: true
                {
                    "jsonrpc": "2.0",
                    "id": 9,
                    "method": "tools/call",
                    "params": {"name": "search_naf_labels", "arguments": {"query": ""}},
                },
                # Non-object params -> must return -32602 without crashing the server
                {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": ["bad"]},
                # Unknown tool -> -32602
                {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
                # Malformed JSON -> -32700
                "{not valid json",
                # Server must stay alive and answer ping cleanly after all errors
                {"jsonrpc": "2.0", "id": 12, "method": "ping"},
            ]
        )
        self.assertEqual(len(responses), 13)
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2025-11-25")

        tool_names = {t["name"] for t in responses[1]["result"]["tools"]}
        self.assertEqual(len(tool_names), 5)

        # All 5 tools succeed and include structuredContent under 2025-11-25
        for idx in (2, 3, 4, 5, 6):
            res = responses[idx]["result"]
            self.assertFalse(res["isError"], msg=f"tool response {idx} failed")
            self.assertIn("structuredContent", res)

        self.assertEqual(responses[3]["result"]["structuredContent"]["targets"][0]["code"], "47.72G")
        self.assertEqual(responses[4]["result"]["structuredContent"]["total_sources"], 13)
        self.assertGreater(responses[5]["result"]["structuredContent"]["total_matches"], 0)
        self.assertEqual(responses[6]["result"]["structuredContent"]["findings"][0]["verdict"], "single_target")

        # Invalid edition & empty search return isError=True (and no structuredContent)
        self.assertTrue(responses[7]["result"]["isError"])
        self.assertNotIn("structuredContent", responses[7]["result"])
        self.assertTrue(responses[8]["result"]["isError"])

        # Protocol-level errors do not kill the server
        self.assertEqual(responses[9]["error"]["code"], -32602)
        self.assertEqual(responses[10]["error"]["code"], -32602)
        self.assertEqual(responses[11]["error"]["code"], -32700)
        self.assertEqual(responses[12]["result"], {})

    def test_mcp_2024_11_05_omits_structured_content_and_rejects_future_version(self) -> None:
        responses = self._run_session(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05"},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "lookup_naf_code", "arguments": {"code": "47.91"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "initialize",
                    "params": {"protocolVersion": "2099-01-01"},
                },
            ]
        )
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2024-11-05")
        self.assertNotIn("structuredContent", responses[1]["result"])
        self.assertNotEqual(responses[2]["result"]["protocolVersion"], "2099-01-01")
        self.assertEqual(responses[2]["result"]["protocolVersion"], "2025-11-25")


class TestPluginFiles(unittest.TestCase):
    def test_plugin_manifest_and_mcp_paths_exist(self) -> None:
        manifest = json.loads((ROOT / ".grok-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertRegex(manifest["name"], r"^[a-z0-9][a-z0-9-]{1,63}$")
        self.assertTrue((ROOT / manifest["logo"]).is_file())

        mcp_cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))
        srv = mcp_cfg["mcpServers"]["naf2025"]
        self.assertEqual(srv["command"], "python3")
        script_arg = srv["args"][0]
        self.assertTrue(script_arg.startswith("${GROK_PLUGIN_ROOT}/"))
        rel_path = script_arg.removeprefix("${GROK_PLUGIN_ROOT}/")
        self.assertTrue((ROOT / rel_path).is_file())

    def test_skill_frontmatter_fields_present(self) -> None:
        skill_text = (ROOT / "skills" / "naf2025-check" / "SKILL.md").read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", skill_text, flags=re.S)
        self.assertIsNotNone(m, "SKILL.md must start with YAML frontmatter")
        fm = m.group(1)
        self.assertRegex(fm, r"(?m)^name:\s*naf2025-check\s*$")
        self.assertRegex(fm, r"(?m)^description:\s*.+$")
        self.assertRegex(fm, r"(?m)^when-to-use:\s*.+$")
        self.assertRegex(fm, r"(?m)^user-invocable:\s*true\s*$")


if __name__ == "__main__":
    unittest.main()
