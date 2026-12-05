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

    def test_dataset_counts_match_insee_tables(self) -> None:
        counts = self.engine.metadata["counts"]
        self.assertEqual(counts["naf2008_classes"], 615)
        self.assertEqual(counts["naf2008_subclasses"], 732)
        self.assertEqual(counts["naf2025_classes"], 651)
        self.assertEqual(counts["naf2025_subclasses"], 747)
        self.assertEqual(counts["mappings"], 1243)
        self.assertIn("46.89Y", self.engine.unmapped_naf2025)

    def test_code_normalization(self) -> None:
        self.assertEqual(normalize_code("4791"), ("47.91", "class"))
        self.assertEqual(normalize_code("47.91"), ("47.91", "class"))
        self.assertEqual(normalize_code("4791b"), ("47.91B", "subclass"))
        self.assertEqual(normalize_code(" 47.91y "), ("47.91Y", "subclass"))
        self.assertEqual(normalize_code("not-a-code")[1], "invalid")

    def test_4791_edition_collision_is_flagged(self) -> None:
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
        self.assertIn("edition_shift", res)
        self.assertEqual(res["edition_shift"]["kind"], "semantic_shift_or_split")
        self.assertGreaterEqual(len(res["follow_up_questions"]), 2)

    def test_2051_full_code_reuse_collision(self) -> None:
        res = self.engine.lookup_code("20.51", edition="both")
        self.assertTrue(res["found"])
        self.assertEqual(res["editions"]["naf2008"]["label_fr"], "Fabrication de produits explosifs")
        self.assertEqual(res["editions"]["naf2025"]["label_en"], "Manufacture of liquid biofuels")
        self.assertEqual(res["edition_shift"]["kind"], "full_code_reuse_collision")

    def test_4791b_split_and_hints_preserve_human_review(self) -> None:
        shoes = self.engine.map_2008_to_2025("47.91B", activity_hint="vente en ligne de chaussures")
        self.assertTrue(shoes["found"])
        self.assertEqual(shoes["status"], "multiple")
        self.assertTrue(shoes["requires_human_review"])
        self.assertEqual(shoes["total_targets"], 36)
        self.assertEqual(shoes["targets"][0]["code"], "47.72G")

        books = self.engine.map_2008_to_2025("4791b", activity_hint="online books bookstore")
        self.assertEqual(books["targets"][0]["code"], "47.61Y")
        self.assertTrue(books["requires_human_review"])

    def test_unique_mappings(self) -> None:
        cereal = self.engine.map_2008_to_2025("01.11Z")
        self.assertEqual(cereal["status"], "unique")
        self.assertFalse(cereal["requires_human_review"])
        self.assertEqual(cereal["targets"][0]["code"], "01.11Y")

        dev = self.engine.map_2008_to_2025("62.01Z")
        self.assertEqual(dev["status"], "unique")
        self.assertFalse(dev["requires_human_review"])
        self.assertEqual(dev["targets"][0]["code"], "62.10Y")

    def test_reverse_mapping_and_unmapped_subclass(self) -> None:
        rev = self.engine.reverse_map_2025_to_2008("47.91Y")
        self.assertTrue(rev["found"])
        self.assertEqual(rev["status"], "multiple")
        self.assertGreaterEqual(rev["total_sources"], 12)
        source_codes = {s["code"] for s in rev["sources"]}
        self.assertIn("47.91A", source_codes)
        self.assertNotIn("47.91B", source_codes)

        unmapped = self.engine.reverse_map_2025_to_2008("46.89Y")
        self.assertTrue(unmapped["found"])
        self.assertEqual(unmapped["status"], "unmapped_new_subclass")
        self.assertEqual(unmapped["total_sources"], 0)
        self.assertIn("pas de correspondance", unmapped["insee_note"].lower())

    def test_bilingual_search(self) -> None:
        res_en = self.engine.search_labels("intermediation non-specialised retail", edition="2025")
        self.assertGreater(res_en["total_matches"], 0)
        self.assertEqual(res_en["results"][0]["code"], "47.91Y")

        res_fr = self.engine.search_labels("vente à distance", edition="2008")
        codes = [r["code"] for r in res_fr["results"]]
        self.assertIn("47.91", codes)

    def test_fictional_eval_suite(self) -> None:
        audit = self.engine.audit_portfolio(self.evals["cases"])
        self.assertEqual(audit["total_cases"], len(self.evals["cases"]))
        by_id = {f["id"]: f for f in audit["findings"]}
        for case in self.evals["cases"]:
            finding = by_id[case["id"]]
            self.assertEqual(finding["verdict"], case["expected_verdict"], msg=case["id"])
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


class TestMcpStdioProtocol(unittest.TestCase):
    def _run_session(self, messages: list[dict | str]) -> list[dict]:
        stdin_payload = "\n".join(
            m if isinstance(m, str) else json.dumps(m) for m in messages
        ) + "\n"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "server" / "naf2025_mcp.py")],
            input=stdin_payload,
            text=True,
            capture_output=True,
            timeout=15,
            check=True,
        )
        self.assertEqual(proc.stderr, "", msg=f"Unexpected stderr: {proc.stderr}")
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    def test_full_mcp_lifecycle_and_tools(self) -> None:
        responses = self._run_session(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "test-client", "version": "1.0"},
                    },
                },
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "ping"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "lookup_naf_code", "arguments": {"code": "47.91"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "map_naf2008_to_naf2025",
                        "arguments": {"code": "47.91B", "activity_hint": "chaussures"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "unknown_tool", "arguments": {}},
                },
                "{not valid json",
            ]
        )
        # Notification produces no response -> 7 responses total
        self.assertEqual(len(responses), 7)

        init_res = responses[0]["result"]
        self.assertEqual(init_res["serverInfo"]["name"], "naf2025-mcp")
        self.assertIn("tools", init_res["capabilities"])

        self.assertEqual(responses[1]["result"], {})

        tools = responses[2]["result"]["tools"]
        tool_names = {t["name"] for t in tools}
        self.assertEqual(
            tool_names,
            {
                "lookup_naf_code",
                "map_naf2008_to_naf2025",
                "reverse_map_naf2025_to_naf2008",
                "search_naf_labels",
                "audit_fictional_portfolio",
            },
        )

        lookup_payload = json.loads(responses[3]["result"]["content"][0]["text"])
        self.assertFalse(responses[3]["result"]["isError"])
        self.assertEqual(lookup_payload["editions"]["naf2008"]["label_fr"], "Vente à distance")
        self.assertEqual(
            lookup_payload["editions"]["naf2025"]["label_en"],
            "Intermediation service activities for non-specialised retail sale",
        )

        map_payload = json.loads(responses[4]["result"]["content"][0]["text"])
        self.assertEqual(map_payload["targets"][0]["code"], "47.72G")
        self.assertTrue(map_payload["requires_human_review"])

        self.assertEqual(responses[5]["error"]["code"], -32601)
        self.assertEqual(responses[6]["error"]["code"], -32700)


class TestGrokPluginManifest(unittest.TestCase):
    def test_plugin_json_and_mcp_json(self) -> None:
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

    def test_skill_frontmatter_conforms_to_grok_build(self) -> None:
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
