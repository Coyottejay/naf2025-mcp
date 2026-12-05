#!/usr/bin/env python3
"""Deterministic query engine for French INSEE NAF rev. 2 (2008) <-> NAF 2025.

Zero third-party dependencies (Python 3.10+ standard library only).
All outputs cite official INSEE metadata pages and preserve human review on ambiguous mappings.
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
    "(https://www.insee.fr/fr/information/6790269). This tool checks official tables "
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
    """
    cleaned = re.sub(r"[\s.-]+", "", (raw or "").strip().upper())
    if re.fullmatch(r"\d{4}", cleaned):
        return f"{cleaned[:2]}.{cleaned[2:4]}", "class"
    if re.fullmatch(r"\d{4}[A-Z]", cleaned):
        return f"{cleaned[:2]}.{cleaned[2:4]}{cleaned[4]}", "subclass"
    return (raw or "").strip().upper(), "invalid"


def _parse_edition(edition: str) -> tuple[str, bool, bool] | None:
    edition_norm = (edition or "both").strip().lower()
    if edition_norm == "both":
        return "both", True, True
    if edition_norm in {"2008", "naf2008"}:
        return "2008", True, False
    if edition_norm in {"2025", "naf2025"}:
        return "2025", False, True
    return None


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
        new_subs = self.subclasses_2025_by_class.get(class_code, [])

        outgoing_classes = sorted(
            {m["naf2025"][:5] for sub in old_subs for m in self.by_2008.get(sub, [])}
        )
        incoming_classes = sorted(
            {m["naf2008"][:5] for sub in new_subs for m in self.by_2025.get(sub, [])}
        )
        outgoing_other = [c for c in outgoing_classes if c != class_code]
        incoming_other = [c for c in incoming_classes if c != class_code]
        label_changed = normalize_text(c08["label_fr"]) != normalize_text(c25["label_fr"])

        base = {
            "class_code": class_code,
            "naf2008_label_fr": c08["label_fr"],
            "naf2008_url": c08["url"],
            "naf2025_label_fr": c25["label_fr"],
            "naf2025_label_en": c25.get("label_en", ""),
            "naf2025_url": c25["url"],
            "label_changed": label_changed,
            "outgoing_target_classes": outgoing_classes,
            "incoming_source_classes": incoming_classes,
        }

        if class_code not in outgoing_classes:
            return {
                **base,
                "kind": "reassigned_class_number",
                "severity": "high",
                "summary": (
                    f"Class number {class_code} was reassigned between NAF rev. 2 (2008) "
                    f"and NAF 2025: none of the 2008 subclasses under {class_code} map into "
                    f"NAF 2025 class {class_code}. 2008: '{c08['label_fr']}' -> "
                    f"2025: '{c25['label_fr']}' ({c25.get('label_en', '')})."
                ),
            }

        if outgoing_other or incoming_other:
            parts = []
            if outgoing_other:
                parts.append(f"2008 subclasses map into {len(outgoing_classes)} NAF 2025 classes")
            if incoming_other:
                parts.append(
                    f"NAF 2025 class {class_code} receives activities from {len(incoming_other)} other 2008 class(es)"
                )
            detail = "; ".join(parts)
            return {
                **base,
                "kind": "scope_shift_or_split",
                "severity": "high" if (outgoing_other and label_changed) else "medium",
                "summary": (
                    f"Class {class_code} changed scope between NAF rev. 2 (2008) "
                    f"('{c08['label_fr']}') and NAF 2025 ('{c25['label_fr']}' / "
                    f"{c25.get('label_en', '')}): {detail}."
                ),
            }

        if label_changed:
            return {
                **base,
                "kind": "label_rewording_only",
                "severity": "low",
                "summary": (
                    f"Class {class_code} kept the same correspondence scope, with an updated "
                    f"heading: 2008 '{c08['label_fr']}' -> 2025 '{c25['label_fr']}'."
                ),
            }
        return None

    def compute_summary_stats(self) -> dict[str, int]:
        """Compute verifiable structural counts directly from the loaded tables."""
        split_subclasses = sum(
            1 for code in self.naf2008_subclasses if len(self.by_2008.get(code, [])) > 1
        )
        reassigned_classes = 0
        scope_shift_classes = 0
        for cls in sorted(set(self.naf2008_classes) & set(self.naf2025_classes)):
            shift = self._detect_class_shift(cls)
            if not shift:
                continue
            if shift["kind"] == "reassigned_class_number":
                reassigned_classes += 1
            elif shift["kind"] == "scope_shift_or_split":
                scope_shift_classes += 1
        return {
            "naf2008_classes": len(self.naf2008_classes),
            "naf2008_subclasses": len(self.naf2008_subclasses),
            "naf2025_classes": len(self.naf2025_classes),
            "naf2025_subclasses": len(self.naf2025_subclasses),
            "mappings": len(self.mappings),
            "naf2008_subclasses_splitting": split_subclasses,
            "reassigned_class_numbers": reassigned_classes,
            "scope_shift_classes": scope_shift_classes,
        }

    def lookup_code(self, code: str, edition: str = "both") -> dict[str, Any]:
        parsed_ed = _parse_edition(edition)
        if parsed_ed is None:
            return {
                "input": code,
                "found": False,
                "error": f"Invalid edition {edition!r}. Expected 'both', '2008', or '2025'.",
                "official_note": OFFICIAL_DISCLAIMER,
            }
        _, want_2008, want_2025 = parsed_ed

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
                if shift["kind"] != "label_rewording_only":
                    result["warnings"].append(shift["summary"])
                    result["follow_up_questions"].extend(
                        [
                            f"Which edition does the document or registry refer to for {canonical} (NAF rev. 2 / 2008 vs NAF 2025)?",
                            "What is the company's actual principal activity (exact product sold or service delivered, and whether it acts on its own account or as an intermediary)?",
                        ]
                    )

        else:
            if want_2008 and canonical in self.naf2008_subclasses:
                entry = dict(self.naf2008_subclasses[canonical])
                entry["edition"] = self.metadata["editions"]["naf2008"]
                entry["parent_class"] = self.naf2008_classes.get(entry["class_code"])
                outgoing = self.by_2008.get(canonical, [])
                entry["naf2025_target_count"] = len(outgoing)
                if len(outgoing) == 0:
                    entry["naf2025_mapping_status"] = "unmapped"
                elif len(outgoing) == 1:
                    entry["naf2025_mapping_status"] = "single_target"
                else:
                    entry["naf2025_mapping_status"] = "multiple_targets"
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

            shift = self._detect_class_shift(canonical[:5])
            if shift and result["found"] and shift["kind"] != "label_rewording_only":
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
                    "normalized_code": canonical,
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
                "follow_up_questions": [
                    f"Which 5-character NAF rev. 2 subclass under {canonical} applies ({', '.join(subs)})?"
                ],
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
        if not raw_targets:
            return {
                "input": code,
                "normalized_code": canonical,
                "found": True,
                "status": "unmapped",
                "requires_human_review": True,
                "rationale": f"No INSEE NAF 2025 correspondence row found for {canonical}.",
                "naf2008": source,
                "total_targets": 0,
                "returned_targets": 0,
                "targets": [],
                "follow_up_questions": [
                    "Verify the company's principal activity directly in the NAF 2025 structure."
                ],
                "official_note": OFFICIAL_DISCLAIMER,
            }

        is_single_target = len(raw_targets) == 1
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

            incoming_count = len(self.by_2025.get(target_info["code"], []))
            candidates.append(
                {
                    "code": target_info["code"],
                    "label_fr": target_info["label_fr"],
                    "label_en": target_info.get("label_en", ""),
                    "url": target_info["url"],
                    "insee_forward_mapping_type": m["mapping_type"],
                    "target_incoming_2008_count": incoming_count,
                    "common_content_fr": m["common_content"],
                    "matched_hint_terms": matched_tokens,
                    "hint_score": round(score, 2),
                }
            )

        ranking_applied = False
        ranking_note = ""
        if hint_tokens and not is_single_target:
            max_score = max(c["hint_score"] for c in candidates)
            distinct_scores = {c["hint_score"] for c in candidates}
            # Only claim ranking worked if at least one non-boilerplate term separated candidates
            top_terms = {
                t
                for c in candidates
                if c["hint_score"] == max_score
                for t in c["matched_hint_terms"]
                if heading_df.get(t, n_docs) < n_docs
            }
            if max_score > 0 and len(distinct_scores) > 1 and top_terms:
                candidates.sort(key=lambda item: (-item["hint_score"], item["code"]))
                ranking_applied = True
                ranking_note = (
                    "Candidates ordered by deterministic TF-IDF keyword overlap against official "
                    "INSEE FR/EN headings and correspondence notes."
                )
            else:
                ranking_note = (
                    "No discriminating keyword match found in official INSEE FR/EN labels for this hint; "
                    "returning official targets in code order. Ask what exact product or service is sold "
                    "using official INSEE terms (e.g. 'footwear'/'chaussures', 'books'/'livres')."
                )

        shown = candidates[: max(1, min(limit, len(candidates)))]
        follow_ups: list[str] = []
        if not is_single_target:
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

        if is_single_target:
            t0 = candidates[0]
            incoming = t0["target_incoming_2008_count"]
            if incoming == 1:
                relation = "bijective_1_to_1"
                rationale = (
                    f"Single official target (1-to-1): NAF rev. 2 {canonical} ('{source['label_fr']}') "
                    f"maps solely to NAF 2025 {t0['code']} ('{t0['label_fr']}'), which has no other 2008 source."
                )
            else:
                relation = "single_target_many_to_one"
                rationale = (
                    f"Single official target for this source (many-to-1): NAF rev. 2 {canonical} "
                    f"('{source['label_fr']}') maps solely to NAF 2025 {t0['code']} ('{t0['label_fr']}'), "
                    f"which consolidates {incoming} NAF rev. 2 subclasses."
                )
        else:
            relation = "one_to_many_split"
            rationale = (
                f"Multiple official targets: NAF rev. 2 {canonical} ('{source['label_fr']}') "
                f"maps to {len(candidates)} NAF 2025 subclasses and requires human verification "
                "of the actual principal activity."
            )

        return {
            "input": code,
            "normalized_code": canonical,
            "found": True,
            "status": "single_target" if is_single_target else "multiple_targets",
            "relation": relation,
            "requires_human_review": not is_single_target,
            "rationale": rationale,
            "naf2008": source,
            "total_targets": len(candidates),
            "returned_targets": len(shown),
            "activity_hint": activity_hint or "",
            "ranking_applied": ranking_applied,
            "ranking_note": ranking_note,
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
                "returned_sources": 0,
                "sources": [],
                "insee_note": self.unmapped_naf2025[canonical],
                "official_note": OFFICIAL_DISCLAIMER,
            }

        sources = [
            {
                "code": m["naf2008"],
                "label_fr": self.naf2008_subclasses[m["naf2008"]]["label_fr"],
                "url": self.naf2008_subclasses[m["naf2008"]]["url"],
                "insee_forward_mapping_type": m["mapping_type"],
                "source_outgoing_2025_count": len(self.by_2008.get(m["naf2008"], [])),
                "common_content_fr": m["common_content"],
            }
            for m in incoming
        ]
        shown = sources[: max(1, min(limit, len(sources)))] if sources else []
        status = "single_source" if len(sources) == 1 else "multiple_sources"
        return {
            "input": code,
            "normalized_code": canonical,
            "found": True,
            "status": status,
            "naf2025": target,
            "total_sources": len(sources),
            "returned_sources": len(shown),
            "sources": shown,
            "official_note": OFFICIAL_DISCLAIMER,
        }

    def search_labels(
        self, query: str, edition: str = "both", limit: int = 10
    ) -> dict[str, Any]:
        parsed_ed = _parse_edition(edition)
        if parsed_ed is None:
            return {
                "query": query,
                "found": False,
                "error": f"Invalid edition {edition!r}. Expected 'both', '2008', or '2025'.",
                "results": [],
                "official_note": OFFICIAL_DISCLAIMER,
            }
        edition_norm, want_2008, want_2025 = parsed_ed

        tokens = tokenize(query)
        raw_norm = normalize_text(query)
        if not raw_norm:
            return {
                "query": query,
                "found": False,
                "error": "Query must not be empty.",
                "results": [],
                "official_note": OFFICIAL_DISCLAIMER,
            }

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

    def audit_portfolio(self, cases: list[Any]) -> dict[str, Any]:
        """Run a verifiable audit over a batch of synthetic/test cases."""
        findings: list[dict[str, Any]] = []
        counts = {"single_target": 0, "needs_review": 0, "subclass_required": 0, "invalid": 0}

        for idx, case in enumerate(cases, start=1):
            if not isinstance(case, dict):
                counts["invalid"] += 1
                findings.append(
                    {
                        "id": f"CASE-{idx:03d}",
                        "input_naf2008": "",
                        "verdict": "invalid_record",
                        "requires_human_review": True,
                        "one_sentence_reason": "Case entry must be a JSON object with a 'naf2008' field.",
                        "candidates": [],
                    }
                )
                continue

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
            elif mapped["status"] == "class_level_input":
                counts["subclass_required"] += 1
                findings.append(
                    {
                        "id": case_id,
                        "input_naf2008": mapped["normalized_code"],
                        "verdict": "subclass_required",
                        "requires_human_review": True,
                        "one_sentence_reason": mapped["summary"],
                        "naf2008_url": mapped["naf2008_class"]["url"],
                        "subclasses": mapped["subclasses"],
                        "follow_up_questions": mapped.get("follow_up_questions", []),
                    }
                )
            elif mapped["status"] == "single_target":
                counts["single_target"] += 1
                t0 = mapped["targets"][0]
                findings.append(
                    {
                        "id": case_id,
                        "input_naf2008": mapped["normalized_code"],
                        "verdict": "single_target",
                        "relation": mapped["relation"],
                        "requires_human_review": False,
                        "one_sentence_reason": mapped["rationale"],
                        "naf2008_url": mapped["naf2008"]["url"],
                        "total_official_targets": 1,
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
                        "ranking_applied": mapped.get("ranking_applied", False),
                        "ranking_note": mapped.get("ranking_note", ""),
                        "one_sentence_reason": mapped.get("rationale", ""),
                        "total_official_targets": mapped.get("total_targets", len(top_candidates)),
                        "naf2008_url": mapped["naf2008"]["url"],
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
    p_map.add_argument("--hint", default=None, help="Optional activity keywords for TF-IDF ranking")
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

    sub.add_parser("stats", help="Print verifiable structural counts computed from the INSEE tables.")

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
    elif args.cmd == "stats":
        out = engine.compute_summary_stats()
    else:
        raise SystemExit(2)

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
