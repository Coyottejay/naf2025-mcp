"""Guardrail tests verifying non-negotiable product invariants of naf2025-mcp."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from naf_engine import NafEngine  # noqa: E402


class TestProductGuardrails(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = NafEngine(ROOT / "data" / "naf_data.json")
        cls.evals = json.loads((ROOT / "evals" / "fictional_cases.json").read_text(encoding="utf-8"))

    def test_target_insee_urls_present_and_well_formed(self) -> None:
        mapped = self.engine.map_2008_to_2025("47.91B", limit=50)
        self.assertTrue(mapped["targets"])
        for target in mapped["targets"]:
            expected_url = f"https://www.insee.fr/fr/metadonnees/naf2025/sousClasse/{target['code']}"
            self.assertEqual(target.get("url"), expected_url, msg=target["code"])

        audit = self.engine.audit_portfolio(self.evals["cases"])
        for finding in audit["findings"]:
            if finding["verdict"] in {"single_target", "needs_human_review"}:
                self.assertTrue(
                    str(finding.get("naf2008_url", "")).startswith(
                        "https://www.insee.fr/fr/metadonnees/nafr2/sousClasse/"
                    ),
                    msg=finding["id"],
                )
                candidates = finding.get("candidates") or finding.get("top_candidates") or []
                self.assertTrue(candidates, msg=finding["id"])
                for cand in candidates:
                    expected_url = f"https://www.insee.fr/fr/metadonnees/naf2025/sousClasse/{cand['code']}"
                    self.assertEqual(cand.get("url"), expected_url, msg=f"{finding['id']}:{cand['code']}")

    def test_edition_shift_warnings_non_empty(self) -> None:
        for code, expected_class in (("47.91", "47.91"), ("47.91B", "47.91"), ("20.51", "20.51")):
            res = self.engine.lookup_code(code, edition="both")
            warnings = res.get("warnings") or []
            self.assertTrue(warnings, msg=f"Missing edition shift warning for {code}")
            self.assertTrue(
                any(expected_class in w for w in warnings),
                msg=f"Warning for {code} does not reference class {expected_class}: {warnings}",
            )

    def test_class_level_mapping_flags_edition_shift(self) -> None:
        for code in ("47.91", "20.51"):
            res = self.engine.map_2008_to_2025(code)
            self.assertEqual(res["status"], "class_level_input")
            self.assertTrue(res["edition_shift"], msg=f"Missing edition shift for class {code}")

    def test_four_digit_class_requires_human_review(self) -> None:
        mapped = self.engine.map_2008_to_2025("47.91")
        self.assertEqual(mapped["status"], "class_level_input")
        self.assertIs(mapped.get("requires_human_review"), True)

        audit = self.engine.audit_portfolio([{"id": "CLS-4791", "naf2008": "47.91"}])
        finding = audit["findings"][0]
        self.assertEqual(finding["verdict"], "subclass_required")
        self.assertIs(finding.get("requires_human_review"), True)

    def test_audit_preserves_human_review_on_splits(self) -> None:
        audit = self.engine.audit_portfolio(self.evals["cases"])
        split_findings = [f for f in audit["findings"] if f["verdict"] == "needs_human_review"]
        self.assertGreaterEqual(len(split_findings), 1)
        for finding in audit["findings"]:
            if finding["verdict"] in {"needs_human_review", "subclass_required", "invalid_code", "invalid_record"}:
                self.assertIs(finding.get("requires_human_review"), True, msg=finding["id"])
            elif finding["verdict"] == "single_target":
                self.assertIs(finding.get("requires_human_review"), False, msg=finding["id"])

    def test_official_disclaimer_never_claims_ape_assignment(self) -> None:
        responses = [
            self.engine.lookup_code("47.91", edition="both"),
            self.engine.map_2008_to_2025("47.91B"),
            self.engine.reverse_map_2025_to_2008("47.91Y"),
            self.engine.search_labels("intermediation", edition="2025"),
            self.engine.audit_portfolio(self.evals["cases"]),
        ]
        for idx, resp in enumerate(responses):
            note = str(resp.get("official_note") or "")
            self.assertIn("INSEE", note, msg=f"response {idx}")
            self.assertIn("2027", note, msg=f"response {idx}")
            self.assertIn("https://www.insee.fr/fr/information/6790269", note, msg=f"response {idx}")
            self.assertIn("never assigns", note.lower(), msg=f"response {idx}")

    def test_split_returns_expected_target_list_length(self) -> None:
        default_res = self.engine.map_2008_to_2025("47.91B")
        self.assertEqual(default_res["total_targets"], 36)
        self.assertEqual(default_res["returned_targets"], 10)
        self.assertEqual(len(default_res["targets"]), 10)

        full_res = self.engine.map_2008_to_2025("47.91B", limit=50)
        self.assertEqual(full_res["total_targets"], 36)
        self.assertEqual(full_res["returned_targets"], 36)
        self.assertEqual(len(full_res["targets"]), 36)
        self.assertEqual(len({t["code"] for t in full_res["targets"]}), 36)


if __name__ == "__main__":
    unittest.main()
