#!/usr/bin/env python3
"""Mesure l'objectif chiffré de naf2025-mcp sur le jeu de référence evals/fictional_cases.json.

Évalue 13 contrôles de justesse produit sans accès réseau :
- 9 cas fictifs d'evals/fictional_cases.json (verdict, relation, nombre de cibles,
  honnêteté du classement ranking_applied, revue humaine sur les éclatements, premier candidat),
- 2 collisions de classes entre éditions (47.91 et 20.51),
- 2 invariants structurels INSEE (216 sous-classes en éclatement, 23 classes réaffectées).

Affiche le nombre d'écarts sur la dernière ligne (cible : == 0).
Avec --strict, sort en code 1 si au moins un écart est détecté.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from naf_engine import NafEngine  # noqa: E402


def mesurer() -> tuple[int, list[str]]:
    engine = NafEngine(ROOT / "data" / "naf_data.json")
    evals = json.loads((ROOT / "evals" / "fictional_cases.json").read_text(encoding="utf-8"))
    ecarts: list[str] = []

    audit = engine.audit_portfolio(evals["cases"])
    by_id = {f["id"]: f for f in audit["findings"]}
    for case in evals["cases"]:
        cid = case["id"]
        finding = by_id.get(cid)
        if not finding:
            ecarts.append(f"{cid}: absent des résultats")
            continue
        if finding.get("verdict") != case["expected_verdict"]:
            ecarts.append(
                f"{cid}: verdict {finding.get('verdict')!r} != {case['expected_verdict']!r}"
            )
            continue
        if "expected_relation" in case and finding.get("relation") != case["expected_relation"]:
            ecarts.append(
                f"{cid}: relation {finding.get('relation')!r} != {case['expected_relation']!r}"
            )
            continue
        if (
            case.get("expected_total_targets") is not None
            and case["expected_verdict"] != "invalid_code"
            and finding.get("total_official_targets") != case["expected_total_targets"]
        ):
            ecarts.append(
                f"{cid}: total_official_targets {finding.get('total_official_targets')} != {case['expected_total_targets']}"
            )
            continue
        if (
            "expected_ranking_applied" in case
            and finding.get("ranking_applied") != case["expected_ranking_applied"]
        ):
            ecarts.append(
                f"{cid}: ranking_applied {finding.get('ranking_applied')} != {case['expected_ranking_applied']}"
            )
            continue
        if case["expected_verdict"] == "needs_human_review" and not finding.get("requires_human_review"):
            ecarts.append(f"{cid}: requires_human_review doit rester True")
            continue
        if case["expected_top_candidate"] is not None:
            cands = finding.get("candidates") or finding.get("top_candidates") or []
            top = cands[0]["code"] if cands else None
            if top != case["expected_top_candidate"]:
                ecarts.append(f"{cid}: top_candidate {top!r} != {case['expected_top_candidate']!r}")

    for check in evals["class_collision_checks"]:
        code = check["code"]
        res = engine.lookup_code(code, edition="both")
        shift_kind = (res.get("edition_shift") or {}).get("kind")
        if shift_kind != check["expected_shift_kind"]:
            ecarts.append(f"collision {code}: shift {shift_kind!r} != {check['expected_shift_kind']!r}")
        elif res["editions"]["naf2008"]["label_fr"] != check["expected_2008_fr"]:
            ecarts.append(f"collision {code}: libellé 2008 inattendu")
        elif res["editions"]["naf2025"]["label_en"] != check["expected_2025_en"]:
            ecarts.append(f"collision {code}: libellé EN 2025 inattendu")

    stats = engine.compute_summary_stats()
    if stats["naf2008_subclasses_splitting"] != 216:
        ecarts.append(f"invariant splits: {stats['naf2008_subclasses_splitting']} != 216")
    if stats["reassigned_class_numbers"] != 23:
        ecarts.append(f"invariant classes réaffectées: {stats['reassigned_class_numbers']} != 23")

    total = len(evals["cases"]) + len(evals["class_collision_checks"]) + 2
    return total, ecarts


def main() -> int:
    parser = argparse.ArgumentParser(description="Mesure l'objectif chiffré de naf2025-mcp.")
    parser.add_argument("--strict", action="store_true", help="Échoue (code 1) si au moins un écart existe.")
    args = parser.parse_args()

    total, ecarts = mesurer()
    print(f"Contrôles de justesse produit : {total - len(ecarts)}/{total} conformes.")
    for item in ecarts:
        print(f"ECART : {item}")
    print(len(ecarts))
    if args.strict and ecarts:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
