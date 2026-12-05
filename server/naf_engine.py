#!/usr/bin/env python3
"""Deterministic query engine for French INSEE NAF rev. 2 (2008) <-> NAF 2025.

Zero third-party dependencies (Python 3.10+ standard library only).
All outputs cite official INSEE metadata URLs and preserve human review on ambiguous mappings.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Any

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "naf_data.json"

STOPWORDS = {
    "de",
    "du",
    "des",
    "la",
    "le",
    "les",
    "et",
    "ou",
    "en",
    "au",
    "aux",
    "pour",
    "par",
    "sur",
    "avec",
    "sans",
    "dans",
    "une",
    "un",
    "d",
    "l",
    "a",
    "the",
    "of",
    "and",
    "or",
    "for",
    "in",
    "on",
    "to",
    "by",
    "with",
}

OFFICIAL_DISCLAIMER = (
    "INSEE automatically assigns official NAF 2025 APE codes on January 1, 2027 "
    "(https://www.insee.fr/fr/information/6790269). This tool verifies official tables "
    "and flags ambiguities for human review; it never assigns an official code."
)


def normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", stripped.lower()).strip()


def tokenize(text: str) -> list[str]:
    return [tok for tok in normalize_text(text).split() if len(tok) >= 2 and tok not in STOPWORDS]


def normalize_code(raw: str) -> tuple[str, str]:
    """Normalize a NAF class or subclass code into canonical dotted format.

    Returns (canonical_code, level) where level is 'class', 'subclass', or 'invalid'.
    Examples:
        '4791'   -> ('47.91', 'class')
        '47.91'  -> ('47.91', 'class')
        '4791b'  -> ('47.91B', 'subclass')
        '47.91Y' -> ('47.91Y', 'subclass')
    """
    cleaned = re.sub(r"[\s.-]+", "", (raw or "").strip().upper())
    if re.fullmatch(r"\d{4}", cleaned):
        return f"{cleaned[:2]}.{cleaned[2:4]}", "class"
    if re.fullmatch(r"\d{4}[A-Z]", cleaned):
        return f"{cleaned[:2]}.{cleaned[2:4]}{cleaned[4]}", "subclass"
    return (raw or "").strip().upper(), "invalid"


class NafEngine:
    def __init__(self, data_path: Path = DEFAULT_DATA_PATH) -> None:
        raw = json.loads(data_path.read_text(encoding="utf-8"))
        self.metadata: dict[str, Any] = raw["metadata"]
        self.naf2008_classes: dict[str, dict[str, Any]] = raw["naf2008_classes"]
        self.naf2008_subclasses: dict[str, dict[str, Any]] = raw["naf2008_subclasses"]
        self.naf2025_classes: dict[str, dict[str, Any]] = raw["naf2025_classes"]
        self.naf2025_subclasses: dict[str, dict[str, Any]] = raw["naf2025_subclasses"]
        self.mappings: list[dict[str, Any]] = raw["mappings"]
        self.unmapped_naf2025: dict[str, str] = raw.get("unmapped_naf2025", {})

        self.by_2008: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.by_2025: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for m in self.mappings:
            self.by_2008[m["naf2008"]].append(m)
            self.by_2025[m["naf2025"]].append(m)

        self.subclasses_2008_by_class: dict[str, list[str]] = defaultdict(list)
        for code, entry in self.naf2008_subclasses.items():
            self.subclasses_2008_by_class[entry["class_code"]].append(code)

        self.subclasses_2025_by_class: dict[str, list[str]] = defaultdict(list)
        for code, entry in self.naf2025_subclasses.items():
            self.subclasses_2025_by_class[entry["class_code"]].append(code)

    def _detect_class_shift(self, class_code: str) -> dict[str, Any] | None:
        c08 = self.naf2008_classes.get(class_code)
        c25 = self.naf2025_classes.get(class_code)
        if not (c08 and c25):
            return None

        old_subs = self.subclasses_2008_by_class.get(class_code, [])
        mapped_target_classes: set[str] = set()
        mapped_into_same_class_subs: list[str] = []
        mapped_elsewhere_subs: list[str] = []
        for sub in old_subs:
            targets = [m["naf2025"][:5] for m in self.by_2008.get(sub, [])]
            mapped_target_classes.update(targets)
            if class_code in targets:
                mapped_into_same_class_subs.append(sub)
            if any(t != class_code for t in targets):
                mapped_elsewhere_subs.append(sub)

        if class_code not in mapped_target_classes:
            return {
                "kind": "full_code_reuse_collision",
                "severity": "high",
                "summary": (
                    f"Code {class_code} was completely reassigned between NAF rev. 2 (2008) "
                    f"and NAF 2025: none of the 2008 subclasses under {class_code} map to "
                    f"NAF 2025 class {class_code}."
                ),
                "naf2008_label_fr": c08["label_fr"],
                "naf2025_label_fr": c25["label_fr"],
                "naf2025_label_en": c25.get("label_en", ""),
            }

        label_changed = normalize_text(c08["label_fr"]) != normalize_text(c25["label_fr"])
        if mapped_elsewhere_subs or label_changed:
            return {
                "kind": "semantic_shift_or_split",
                "severity": "high" if mapped_elsewhere_subs else "medium",
                "summary": (
                    f"Class {class_code} exists in both editions with a different scope: "
                    f"in NAF rev. 2 (2008) it is '{c08['label_fr']}', whereas in NAF 2025 "
                    f"it is '{c25['label_fr']}' ({c25.get('label_en', '')}). "
                    f"Subclasses from 2008 split across {len(mapped_target_classes)} NAF 2025 classes."
                ),
                "naf2008_label_fr": c08["label_fr"],
                "naf2025_label_fr": c25["label_fr"],
                "naf2025_label_en": c25.get("label_en", ""),
                "target_class_count": len(mapped_target_classes),
            }
        return None

    def lookup_code(self, code: str, edition: str = "both") -> dict[str, Any]:
        edition_norm = (edition or "both").strip().lower()
        if edition_norm not in {"both", "2008", "naf2008", "2025", "naf2025"}:
            return {
                "error": f"Invalid edition {edition!r}. Expected 'both', '2008', or '2025'.",
                "official_note": OFFICIAL_DISCLAIMER,
            }

        canonical, level = normalize_code(code)
        if level == "invalid":
            return {
                "input": code,
                "found": False,
                "error": (
                    f"Invalid NAF code format {code!r}. Expected 4 digits (e.g. '47.91' or '4791') "
                    "or 4 digits + 1 letter (e.g. '47.91B' or '47.91Y')."
                ),
                "official_note": OFFICIAL_DISCLAIMER,
            }

        want_2008 = edition_norm in {"both", "2008", "naf2008"}
        want_2025 = edition_norm in {"both", "2025", "naf2025"}

        result: dict[str, Any] = {
            "input": code,
            "normalized_code": canonical,
            "level": level,
            "found": False,
            "editions": {},
            "warnings": [],
            "follow_up_questions": [],
            "official_note": OFFICIAL_DISCLAIMER,
        }

        if level == "class":
            if want_2008 and canonical in self.naf2008_classes:
                entry = dict(self.naf2008_classes[canonical])
                entry["edition"] = self.metadata["editions"]["naf2008"]
                entry["subclasses"] = [
                    self.naf2008_subclasses[s]
                    for s in self.subclasses_2008_by_class.get(canonical, [])
                ]
                result["editions"]["naf2008"] = entry
                result["found"] = True

            if want_2025 and canonical in self.naf2025_classes:
                entry = dict(self.naf2025_classes[canonical])
                entry["edition"] = self.metadata["editions"]["naf2025"]
                entry["subclasses"] = [
                    self.naf2025_subclasses[s]
                    for s in self.subclasses_2025_by_class.get(canonical, [])
                ]
                result["editions"]["naf2025"] = entry
                result["found"] = True

            shift = self._detect_class_shift(canonical)
            if shift and want_2008 and want_2025:
                result["edition_shift"] = shift
                result["warnings"].append(shift["summary"])
                result["follow_up_questions"].extend(
                    [
                        f"Which edition does the document or registry refer to for {canonical} (NAF rev. 2 / 2008 vs NAF 2025)?",
                        "What is the company's actual principal activity (products sold or services delivered, and whether it acts as an intermediary or principal)?",
                    ]
                )

        else:
            if want_2008 and canonical in self.naf2008_subclasses:
                entry = dict(self.naf2008_subclasses[canonical])
                entry["edition"] = self.metadata["editions"]["naf2008"]
                entry["parent_class"] = self.naf2008_classes.get(entry["class_code"])
                outgoing = self.by_2008.get(canonical, [])
                entry["naf2025_mapping_count"] = len(outgoing)
                entry["naf2025_mapping_status"] = (
                    "unique" if len(outgoing) == 1 and outgoing[0]["mapping_type"] == "Unique" else "multiple"
                )
                result["editions"]["naf2008"] = entry
                result["found"] = True

            if want_2025 and canonical in self.naf2025_subclasses:
                entry = dict(self.naf2025_subclasses[canonical])
                entry["edition"] = self.metadata["editions"]["naf2025"]
                entry["parent_class"] = self.naf2025_classes.get(entry["class_code"])
                incoming = self.by_2025.get(canonical, [])
                entry["naf2008_source_count"] = len(incoming)
                if canonical in self.unmapped_naf2025:
                    entry["unmapped_insee_note"] = self.unmapped_naf2025[canonical]
                result["editions"]["naf2025"] = entry
                result["found"] = True

            # Check if the parent class shifted meaning between 2008 and 2025
            shift = self._detect_class_shift(canonical[:5])
            if shift and result["found"]:
                result["parent_class_shift"] = shift
                result["warnings"].append(shift["summary"])

        if not result["found"]:
            result["error"] = f"Code {canonical} not found in the requested INSEE edition(s)."
        return result

    def map_2008_to_2025(
        self, code: str, activity_hint: str | None = None, limit: int = 10
    ) -> dict[str, Any]:
        canonical, level = normalize_code(code)
        if level == "class":
            subs = self.subclasses_2008_by_class.get(canonical, [])
            if not subs:
                return {
                    "input": code,
                    "found": False,
                    "error": f"NAF rev. 2 class {canonical} not found.",
                    "official_note": OFFICIAL_DISCLAIMER,
                }
            return {
                "input": code,
                "normalized_code": canonical,
                "level": "class",
                "found": True,
                "status": "class_level_input",
                "requires_human_review": True,
                "summary": (
                    f"{canonical} is a 4-digit NAF rev. 2 class with {len(subs)} subclass(es): "
                    f"{', '.join(subs)}. Official INSEE correspondences are defined at the 5-character subclass level."
                ),
                "naf2008_class": self.naf2008_classes[canonical],
                "subclasses": [
                    {
                        "code": s,
                        "label_fr": self.naf2008_subclasses[s]["label_fr"],
                        "url": self.naf2008_subclasses[s]["url"],
                        "naf2025_target_count": len(self.by_2008.get(s, [])),
                    }
                    for s in subs
                ],
                "edition_shift": self._detect_class_shift(canonical),
                "official_note": OFFICIAL_DISCLAIMER,
            }

        if level != "subclass" or canonical not in self.naf2008_subclasses:
            return {
                "input": code,
                "normalized_code": canonical,
                "found": False,
                "error": (
                    f"Code {code!r} is not a valid NAF rev. 2 (2008) subclass "
                    "(example: '01.11Z', '47.91B', '62.01Z')."
                ),
                "official_note": OFFICIAL_DISCLAIMER,
            }

        source = self.naf2008_subclasses[canonical]
        raw_targets = self.by_2008.get(canonical, [])
        is_unique = len(raw_targets) == 1 and raw_targets[0]["mapping_type"] == "Unique"

        hint_tokens = tokenize(activity_hint or "")
        prepared: list[tuple[dict[str, Any], dict[str, Any], set[str], set[str]]] = []
        heading_df: dict[str, int] = defaultdict(int)
        content_df: dict[str, int] = defaultdict(int)
        for m in raw_targets:
            target_info = self.naf2025_subclasses[m["naf2025"]]
            heading_words = set(
                normalize_text(f"{target_info['label_fr']} {target_info.get('label_en', '')}").split()
            )
            content_words = set(normalize_text(m.get("common_content", "")).split())
            for w in heading_words:
                heading_df[w] += 1
            for w in content_words:
                content_df[w] += 1
            prepared.append((m, target_info, heading_words, content_words))

        n_docs = max(1, len(prepared))

        def h_idf(word: str) -> float:
            return math.log((n_docs + 1.0) / (heading_df.get(word, 0) + 1.0)) + 1.0

        def c_idf(word: str) -> float:
            return math.log((n_docs + 1.0) / (content_df.get(word, 0) + 1.0)) + 1.0

        candidates: list[dict[str, Any]] = []
        for m, target_info, heading_words, content_words in prepared:
            h_len_norm = math.sqrt(max(4, len(heading_words)))
            score = 0.0
            matched_tokens: list[str] = []
            for tok in hint_tokens:
                if tok in heading_words:
                    score += (18.0 * h_idf(tok)) / h_len_norm
                    matched_tokens.append(tok)
                else:
                    pref_h = [
                        w
                        for w in heading_words
                        if len(tok) >= 4 and len(w) >= 4 and (w.startswith(tok) or tok.startswith(w))
                    ]
                    if pref_h:
                        score += (12.0 * max(h_idf(w) for w in pref_h)) / h_len_norm
                        matched_tokens.append(tok)
                    elif tok in content_words:
                        score += 1.5 * c_idf(tok)
                        matched_tokens.append(tok)
                    else:
                        pref_c = [w for w in content_words if len(tok) >= 4 and w.startswith(tok)]
                        if pref_c:
                            score += 0.75 * max(c_idf(w) for w in pref_c)
                            matched_tokens.append(tok)

            candidates.append(
                {
                    "code": target_info["code"],
                    "label_fr": target_info["label_fr"],
                    "label_en": target_info.get("label_en", ""),
                    "url": target_info["url"],
                    "mapping_type": m["mapping_type"],
                    "common_content_fr": m["common_content"],
                    "matched_hint_terms": matched_tokens,
                    "hint_score": round(score, 2),
                }
            )

        if hint_tokens:
            candidates.sort(key=lambda item: (-item["hint_score"], item["code"]))

        shown = candidates[: max(1, min(limit, len(candidates)))] if candidates else []
        follow_ups: list[str] = []
        if not is_unique:
            follow_ups.append(
                f"{canonical} maps to {len(candidates)} different NAF 2025 subclasses. "
                "Confirm the company's main revenue-generating activity (exact product/service and role) before selecting a candidate."
            )
            if canonical.startswith("47.91"):
                follow_ups.append(
                    "In NAF 2025, online/distance retail is no longer grouped under 47.91: "
                    "does the business sell specific goods on its own account (classified by product) "
                    "or act as an intermediation platform/marketplace (47.91Y / 47.92x)?"
                )

        if is_unique:
            t0 = candidates[0]
            rationale = (
                f"Official INSEE unique correspondence: NAF rev. 2 {canonical} "
                f"('{source['label_fr']}') maps 1-to-1 to NAF 2025 {t0['code']} "
                f"('{t0['label_fr']}')."
            )
        else:
            rationale = (
                f"Official INSEE multiple correspondence: NAF rev. 2 {canonical} "
                f"('{source['label_fr']}') splits across {len(candidates)} NAF 2025 subclasses "
                "and requires human verification of the actual principal activity."
            )

        return {
            "input": code,
            "normalized_code": canonical,
            "found": True,
            "status": "unique" if is_unique else "multiple",
            "requires_human_review": not is_unique,
            "rationale": rationale,
            "naf2008": source,
            "total_targets": len(candidates),
            "returned_targets": len(shown),
            "activity_hint": activity_hint or "",
            "targets": shown,
            "follow_up_questions": follow_ups,
            "official_note": OFFICIAL_DISCLAIMER,
        }

    def reverse_map_2025_to_2008(self, code: str, limit: int = 25) -> dict[str, Any]:
        canonical, level = normalize_code(code)
        if level != "subclass" or canonical not in self.naf2025_subclasses:
            return {
                "input": code,
                "normalized_code": canonical,
                "found": False,
                "error": (
                    f"Code {code!r} is not a valid NAF 2025 subclass "
                    "(example: '01.11Y', '47.91Y', '62.10Y')."
                ),
                "official_note": OFFICIAL_DISCLAIMER,
            }

        target = self.naf2025_subclasses[canonical]
        incoming = self.by_2025.get(canonical, [])
        if not incoming and canonical in self.unmapped_naf2025:
            return {
                "input": code,
                "normalized_code": canonical,
                "found": True,
                "status": "unmapped_new_subclass",
                "naf2025": target,
                "total_sources": 0,
                "sources": [],
                "insee_note": self.unmapped_naf2025[canonical],
                "official_note": OFFICIAL_DISCLAIMER,
            }

        sources = [
            {
                "code": m["naf2008"],
                "label_fr": self.naf2008_subclasses[m["naf2008"]]["label_fr"],
                "url": self.naf2008_subclasses[m["naf2008"]]["url"],
                "mapping_type": m["mapping_type"],
                "common_content_fr": m["common_content"],
            }
            for m in incoming
        ]
        shown = sources[: max(1, min(limit, len(sources)))] if sources else []
        return {
            "input": code,
            "normalized_code": canonical,
            "found": True,
            "status": "unique" if len(sources) == 1 and sources[0]["mapping_type"] == "Unique" else "multiple",
            "naf2025": target,
            "total_sources": len(sources),
            "returned_sources": len(shown),
            "sources": shown,
            "official_note": OFFICIAL_DISCLAIMER,
        }

    def search_labels(
        self, query: str, edition: str = "both", limit: int = 10
    ) -> dict[str, Any]:
        tokens = tokenize(query)
        raw_norm = normalize_text(query)
        if not raw_norm:
            return {"query": query, "results": [], "error": "Empty query."}

        edition_norm = (edition or "both").strip().lower()
        want_2008 = edition_norm in {"both", "2008", "naf2008"}
        want_2025 = edition_norm in {"both", "2025", "naf2025"}

        scored: list[tuple[int, str, dict[str, Any]]] = []

        def score_text(label_fr: str, label_en: str = "") -> int:
            norm = normalize_text(f"{label_fr} {label_en}")
            words = set(norm.split())
            score = 0
            if raw_norm in norm:
                score += 12
            matched = 0
            for tok in tokens:
                if tok in words:
                    score += 5
                    matched += 1
                elif len(tok) >= 4 and any(w.startswith(tok) for w in words):
                    score += 3
                    matched += 1
            if tokens and matched == len(tokens):
                score += 8
            return score

        if want_2025:
            for code, entry in self.naf2025_subclasses.items():
                sc = score_text(entry["label_fr"], entry.get("label_en", ""))
                if sc > 0:
                    scored.append((sc, code, {"edition": "naf2025", "level": "subclass", **entry}))
            for code, entry in self.naf2025_classes.items():
                sc = score_text(entry["label_fr"], entry.get("label_en", ""))
                if sc > 0:
                    scored.append((sc, code, {"edition": "naf2025", "level": "class", **entry}))

        if want_2008:
            for code, entry in self.naf2008_subclasses.items():
                sc = score_text(entry["label_fr"])
                if sc > 0:
                    scored.append((sc, code, {"edition": "naf2008", "level": "subclass", **entry}))
            for code, entry in self.naf2008_classes.items():
                sc = score_text(entry["label_fr"])
                if sc > 0:
                    scored.append((sc, code, {"edition": "naf2008", "level": "class", **entry}))

        scored.sort(
            key=lambda item: (
                -item[0],
                item[2]["edition"] != "naf2025",
                item[2]["level"] != "subclass",
                item[1],
            )
        )
        top = [item[2] for item in scored[: max(1, min(limit, 50))]]
        return {
            "query": query,
            "edition": edition_norm,
            "total_matches": len(scored),
            "results": top,
            "official_note": OFFICIAL_DISCLAIMER,
        }

    def audit_portfolio(self, cases: list[dict[str, Any]]) -> dict[str, Any]:
        """Run a verifiable audit over a batch of fictional/test cases."""
        findings: list[dict[str, Any]] = []
        counts = {"unique": 0, "needs_review": 0, "invalid": 0}

        for idx, case in enumerate(cases, start=1):
            case_id = str(case.get("id") or f"CASE-{idx:03d}")
            raw_code = str(case.get("naf2008") or "")
            activity = str(case.get("activity_description") or "")
            mapped = self.map_2008_to_2025(raw_code, activity_hint=activity, limit=3)

            if not mapped.get("found"):
                counts["invalid"] += 1
                findings.append(
                    {
                        "id": case_id,
                        "input_naf2008": raw_code,
                        "verdict": "invalid_code",
                        "requires_human_review": True,
                        "one_sentence_reason": mapped.get("error", "Invalid NAF rev. 2 code."),
                        "candidates": [],
                    }
                )
            elif mapped["status"] == "unique":
                counts["unique"] += 1
                t0 = mapped["targets"][0]
                findings.append(
                    {
                        "id": case_id,
                        "input_naf2008": mapped["normalized_code"],
                        "verdict": "unique_mapping",
                        "requires_human_review": False,
                        "one_sentence_reason": mapped["rationale"],
                        "naf2008_url": mapped["naf2008"]["url"],
                        "candidates": [
                            {
                                "code": t0["code"],
                                "label_fr": t0["label_fr"],
                                "label_en": t0["label_en"],
                                "url": t0["url"],
                            }
                        ],
                    }
                )
            else:
                counts["needs_review"] += 1
                top_candidates = [
                    {
                        "code": t["code"],
                        "label_fr": t["label_fr"],
                        "label_en": t["label_en"],
                        "url": t["url"],
                        "hint_score": t["hint_score"],
                    }
                    for t in mapped.get("targets", [])
                ]
                findings.append(
                    {
                        "id": case_id,
                        "input_naf2008": mapped["normalized_code"],
                        "verdict": "needs_human_review",
                        "requires_human_review": True,
                        "one_sentence_reason": mapped.get("rationale") or mapped.get("summary", ""),
                        "total_official_targets": mapped.get("total_targets", len(top_candidates)),
                        "naf2008_url": (mapped.get("naf2008") or {}).get("url", ""),
                        "top_candidates": top_candidates,
                        "follow_up_questions": mapped.get("follow_up_questions", []),
                    }
                )

        return {
            "total_cases": len(cases),
            "summary_counts": counts,
            "findings": findings,
            "official_note": OFFICIAL_DISCLAIMER,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="CLI for INSEE NAF rev. 2 <-> NAF 2025 verification.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lookup = sub.add_parser("lookup", help="Look up a class or subclass across 2008 and 2025.")
    p_lookup.add_argument("code")
    p_lookup.add_argument("--edition", default="both", choices=["both", "2008", "2025"])

    p_map = sub.add_parser("map", help="Map a NAF rev. 2 (2008) subclass to NAF 2025.")
    p_map.add_argument("code")
    p_map.add_argument("--hint", default=None, help="Optional activity description for ranking splits")
    p_map.add_argument("--limit", type=int, default=10)

    p_rev = sub.add_parser("reverse", help="Reverse-map a NAF 2025 subclass to NAF rev. 2 (2008).")
    p_rev.add_argument("code")
    p_rev.add_argument("--limit", type=int, default=25)

    p_search = sub.add_parser("search", help="Search official FR/EN NAF labels.")
    p_search.add_argument("query")
    p_search.add_argument("--edition", default="both", choices=["both", "2008", "2025"])
    p_search.add_argument("--limit", type=int, default=10)

    p_audit = sub.add_parser("audit", help="Run batch audit on a JSON file of fictional cases.")
    p_audit.add_argument("cases_file", type=Path)

    args = parser.parse_args()
    engine = NafEngine()

    if args.cmd == "lookup":
        out = engine.lookup_code(args.code, edition=args.edition)
    elif args.cmd == "map":
        out = engine.map_2008_to_2025(args.code, activity_hint=args.hint, limit=args.limit)
    elif args.cmd == "reverse":
        out = engine.reverse_map_2025_to_2008(args.code, limit=args.limit)
    elif args.cmd == "search":
        out = engine.search_labels(args.query, edition=args.edition, limit=args.limit)
    elif args.cmd == "audit":
        payload = json.loads(args.cases_file.read_text(encoding="utf-8"))
        cases = payload["cases"] if isinstance(payload, dict) and "cases" in payload else payload
        out = engine.audit_portfolio(cases)
    else:
        raise SystemExit(2)

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
