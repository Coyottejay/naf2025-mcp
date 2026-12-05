#!/usr/bin/env python3
"""Build data/naf_data.json from official public INSEE NAF rev. 2 and NAF 2025 files.

Zero third-party dependencies (Python 3.10+ standard library only).
All source files are published by INSEE under Licence Ouverte / Open Licence 2.0:
- https://www.insee.fr/fr/information/8181066 (NAF 2025)
- https://www.insee.fr/fr/information/2120875 (NAF rev. 2 / 2008)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "naf_data.json"

INSEE_SOURCES = {
    "correspondances_nafrev2_naf2025": {
        "filename": "Correspondances_NAFrev2-NAF2025.xlsx",
        "url": "https://www.insee.fr/fr/statistiques/fichier/8181066/Correspondances_NAFrev2-NAF2025.xlsx",
        "page": "https://www.insee.fr/fr/information/8181066",
    },
    "structure_naf2025_fr": {
        "filename": "Structure_NAF_2025.xlsx",
        "url": "https://www.insee.fr/fr/statistiques/fichier/8181066/Structure%20NAF%202025%20Maj%202026-10.xlsx",
        "page": "https://www.insee.fr/fr/information/8181066",
    },
    "structure_naf2025_en": {
        "filename": "Structure_NAF_2025_EN.ods",
        "url": "https://www.insee.fr/fr/statistiques/fichier/8181066/Structure%20NAF%202025%20EN.ods",
        "page": "https://www.insee.fr/fr/information/8181066",
    },
    "naf2008_classes_n4": {
        "filename": "naf2008_liste_n4.dbf",
        "url": "https://www.insee.fr/fr/statistiques/fichier/2120875/naf2008_liste_n4.dbf",
        "page": "https://www.insee.fr/fr/information/2120875",
    },
    "naf2008_subclasses_n5": {
        "filename": "naf2008_liste_n5.dbf",
        "url": "https://www.insee.fr/fr/statistiques/fichier/2120875/naf2008_liste_n5.dbf",
        "page": "https://www.insee.fr/fr/information/2120875",
    },
}

XLSX_NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
ODS_NS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
}
COL_RE = re.compile(r"^([A-Z]+)")
CLASS_CODE_RE = re.compile(r"^\d{2}\.\d{2}$")
SUBCLASS_2008_RE = re.compile(r"^\d{2}\.\d{2}[A-Z]$")
SUBCLASS_2025_RE = re.compile(r"^\d{2}\.\d{2}[A-Z]$")


def col_to_index(cell_ref: str) -> int:
    match = COL_RE.match(cell_ref or "")
    if not match:
        return 0
    idx = 0
    for ch in match.group(1):
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def clean_text(value: str) -> str:
    return re.sub(r"[ \t]+", " ", value.replace("\r\n", "\n")).strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_sources(cache_dir: Path, refresh: bool = False) -> dict[str, Path]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for key, spec in INSEE_SOURCES.items():
        dest = cache_dir / spec["filename"]
        if refresh or not dest.exists():
            req = urllib.request.Request(
                spec["url"], headers={"User-Agent": "naf2025-mcp-builder/0.1"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                dest.write_bytes(resp.read())
        paths[key] = dest
    return paths


def read_xlsx_sheet(path: Path, sheet_name: str, max_cols: int = 8) -> list[list[str]]:
    with zipfile.ZipFile(path) as zf:
        sst: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sst_root.findall("s:si", XLSX_NS):
                sst.append("".join(t.text or "" for t in si.findall(".//s:t", XLSX_NS)))

        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {r.attrib["Id"]: r.attrib["Target"] for r in rels}

        target = None
        for sheet in wb.findall(".//s:sheet", XLSX_NS):
            if sheet.attrib.get("name") == sheet_name:
                rid = sheet.attrib[
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
                ]
                target = "xl/" + rel_map[rid].lstrip("/")
                break
        if target is None:
            raise KeyError(f"Sheet {sheet_name!r} not found in {path}")

        root = ET.fromstring(zf.read(target))
        rows: list[list[str]] = []
        for row_el in root.findall(".//s:sheetData/s:row", XLSX_NS):
            row = [""] * max_cols
            for cell in row_el.findall("s:c", XLSX_NS):
                col_idx = col_to_index(cell.attrib.get("r", ""))
                if col_idx >= max_cols:
                    continue
                ctype = cell.attrib.get("t")
                val_el = cell.find("s:v", XLSX_NS)
                if ctype == "s" and val_el is not None and val_el.text is not None:
                    text = sst[int(val_el.text)]
                elif ctype == "inlineStr":
                    text = "".join(t.text or "" for t in cell.findall(".//s:t", XLSX_NS))
                elif val_el is not None and val_el.text is not None:
                    text = val_el.text
                else:
                    text = ""
                row[col_idx] = clean_text(text)
            if any(row):
                rows.append(row)
        return rows


def read_ods_en(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    classes_en: dict[str, str] = {}
    subclasses_en: dict[str, str] = {}
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("content.xml"))
        table = root.find(".//table:table", ODS_NS)
        if table is None:
            return classes_en, subclasses_en
        for row_el in table.findall("table:table-row", ODS_NS):
            vals: list[str] = []
            for cell in row_el.findall("table:table-cell", ODS_NS):
                rep = int(
                    cell.attrib.get(
                        "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}number-columns-repeated",
                        "1",
                    )
                )
                txt = clean_text(
                    " ".join("".join(p.itertext()).strip() for p in cell.findall("text:p", ODS_NS))
                )
                if rep > 20 and not txt:
                    continue
                vals.extend([txt] * min(rep, 4))
                if len(vals) >= 4:
                    break
            if len(vals) < 3:
                continue
            nace_code, sub_code, label_en = vals[0], vals[1], vals[2]
            if not label_en:
                continue
            if CLASS_CODE_RE.match(nace_code):
                classes_en.setdefault(nace_code, label_en)
            if SUBCLASS_2025_RE.match(sub_code):
                subclasses_en[sub_code] = label_en
    return classes_en, subclasses_en


def read_dbf(path: Path) -> list[dict[str, str]]:
    with path.open("rb") as f:
        header = f.read(32)
        num_records, header_len, rec_len = struct.unpack("<IHH", header[4:12])
        fields: list[tuple[str, int]] = []
        while True:
            fd = f.read(32)
            if not fd or fd[0] == 0x0D:
                break
            name = fd[:11].split(b"\x00", 1)[0].decode("cp850", errors="replace")
            fields.append((name, fd[16]))
        f.seek(header_len)
        rows: list[dict[str, str]] = []
        for _ in range(num_records):
            rec = f.read(rec_len)
            if not rec or rec[0] == 0x2A:
                continue
            pos = 1
            row: dict[str, str] = {}
            for name, flen in fields:
                raw = rec[pos : pos + flen]
                pos += flen
                row[name] = clean_text(raw.decode("cp850"))
            rows.append(row)
        return rows


def build_dataset(
    cache_dir: Path,
    out_path: Path,
    refresh: bool = False,
    verify_checksums: bool = False,
    built_on: str | None = None,
) -> dict:
    files = ensure_sources(cache_dir, refresh=refresh)

    if verify_checksums:
        if not out_path.exists():
            raise FileNotFoundError(f"Cannot verify checksums: {out_path} does not exist.")
        existing = json.loads(out_path.read_text(encoding="utf-8"))
        expected_sources = existing.get("metadata", {}).get("sources", {})
        mismatches = []
        for key, path in files.items():
            actual = sha256_file(path)
            expected = (expected_sources.get(key) or {}).get("sha256")
            if expected != actual:
                mismatches.append(f"{key}: expected {expected}, got {actual}")
        if mismatches:
            raise ValueError("INSEE source SHA-256 mismatch:\n  " + "\n  ".join(mismatches))

    # Preserve existing built_on timestamp during deterministic rebuilds unless overridden
    if built_on is None:
        if out_path.exists():
            try:
                built_on = json.loads(out_path.read_text(encoding="utf-8"))["metadata"]["built_on"]
            except Exception:
                built_on = date.today().isoformat()
        else:
            built_on = date.today().isoformat()

    # 1. NAF rev. 2 (2008) classes and subclasses
    naf2008_classes: dict[str, dict] = {}
    for row in read_dbf(files["naf2008_classes_n4"]):
        code = row.get("CODE", "")
        label = row.get("LIBELLÉ", "")
        if CLASS_CODE_RE.match(code) and label:
            naf2008_classes[code] = {
                "code": code,
                "label_fr": label,
                "url": f"https://www.insee.fr/fr/metadonnees/nafr2/classe/{code}",
            }

    naf2008_subclasses: dict[str, dict] = {}
    for row in read_dbf(files["naf2008_subclasses_n5"]):
        code = row.get("CODE", "")
        label = row.get("LIBELLÉ", "")
        if SUBCLASS_2008_RE.match(code) and label:
            naf2008_subclasses[code] = {
                "code": code,
                "class_code": code[:5],
                "label_fr": label,
                "url": f"https://www.insee.fr/fr/metadonnees/nafr2/sousClasse/{code}",
            }

    # 2. NAF 2025 classes and subclasses (FR Maj 2026-10 + EN ODS)
    classes_en, subclasses_en = read_ods_en(files["structure_naf2025_en"])

    naf2025_classes: dict[str, dict] = {}
    for row in read_xlsx_sheet(files["structure_naf2025_fr"], "Classes", max_cols=3)[1:]:
        code, label_fr = row[0], row[1]
        if CLASS_CODE_RE.match(code) and label_fr:
            naf2025_classes[code] = {
                "code": code,
                "label_fr": label_fr,
                "label_en": classes_en.get(code, ""),
                "url": f"https://www.insee.fr/fr/metadonnees/naf2025/classe/{code}",
            }

    naf2025_subclasses: dict[str, dict] = {}
    for row in read_xlsx_sheet(files["structure_naf2025_fr"], "Sous-classes", max_cols=3)[1:]:
        code, label_fr = row[0], row[1]
        if SUBCLASS_2025_RE.match(code) and label_fr:
            naf2025_subclasses[code] = {
                "code": code,
                "class_code": code[:5],
                "label_fr": label_fr,
                "label_en": subclasses_en.get(code, ""),
                "url": f"https://www.insee.fr/fr/metadonnees/naf2025/sousClasse/{code}",
            }

    # 3. Official NAF rev. 2 -> NAF 2025 correspondence table
    mappings: list[dict] = []
    unmapped_naf2025: dict[str, str] = {}
    for row in read_xlsx_sheet(
        files["correspondances_nafrev2_naf2025"], "NAF rév. 2 vers NAF 2025", max_cols=6
    )[1:]:
        code_2008, label_2008, common_content, code_2025, label_2025, mtype = row[:6]
        if not code_2008 and SUBCLASS_2025_RE.match(code_2025):
            unmapped_naf2025[code_2025] = common_content or (
                "No correspondence determined from NAF rev. 2 to this new NAF 2025 subclass."
            )
            continue
        if not (SUBCLASS_2008_RE.match(code_2008) and SUBCLASS_2025_RE.match(code_2025)):
            continue
        mappings.append(
            {
                "naf2008": code_2008,
                "naf2025": code_2025,
                "mapping_type": mtype or "Multiple",
                "common_content": common_content,
            }
        )
        # Ensure label fallback if any subclass exists only in correspondence table
        naf2008_subclasses.setdefault(
            code_2008,
            {
                "code": code_2008,
                "class_code": code_2008[:5],
                "label_fr": label_2008,
                "url": f"https://www.insee.fr/fr/metadonnees/nafr2/sousClasse/{code_2008}",
            },
        )
        naf2025_subclasses.setdefault(
            code_2025,
            {
                "code": code_2025,
                "class_code": code_2025[:5],
                "label_fr": label_2025,
                "label_en": subclasses_en.get(code_2025, ""),
                "url": f"https://www.insee.fr/fr/metadonnees/naf2025/sousClasse/{code_2025}",
            },
        )

    dataset = {
        "metadata": {
            "built_on": built_on,
            "editions": {
                "naf2008": "NAF rev. 2 (2008)",
                "naf2025": "NAF 2025 (official INSEE update 2026-10, effective 2027-01-01)",
            },
            "license": "Official INSEE reference tables — Licence Ouverte / Open Licence 2.0 (Etalab)",
            "official_note": (
                "INSEE automatically assigns the official NAF 2025 APE code on January 1, 2027 "
                "(https://www.insee.fr/fr/information/6790269). This dataset is for verification, "
                "comparison, and human-reviewed preparation — never an official legal assignment."
            ),
            "counts": {
                "naf2008_classes": len(naf2008_classes),
                "naf2008_subclasses": len(naf2008_subclasses),
                "naf2025_classes": len(naf2025_classes),
                "naf2025_subclasses": len(naf2025_subclasses),
                "mappings": len(mappings),
            },
            "sources": {
                key: {
                    "url": spec["url"],
                    "page": spec["page"],
                    "sha256": sha256_file(files[key]),
                }
                for key, spec in INSEE_SOURCES.items()
            },
        },
        "naf2008_classes": dict(sorted(naf2008_classes.items())),
        "naf2008_subclasses": dict(sorted(naf2008_subclasses.items())),
        "naf2025_classes": dict(sorted(naf2025_classes.items())),
        "naf2025_subclasses": dict(sorted(naf2025_subclasses.items())),
        "mappings": mappings,
        "unmapped_naf2025": dict(sorted(unmapped_naf2025.items())),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(dataset, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Build data/naf_data.json from official INSEE files.")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("/tmp/naf2025-insee"),
        help="Directory for downloaded INSEE spreadsheets",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output JSON path")
    parser.add_argument("--refresh", action="store_true", help="Re-download INSEE source files")
    parser.add_argument(
        "--verify-checksums",
        action="store_true",
        help="Fail if downloaded/cached INSEE files do not match the SHA-256 hashes recorded in --out",
    )
    parser.add_argument(
        "--built-on",
        default=None,
        help="Override metadata.built_on ISO date (defaults to existing value if --out exists)",
    )
    args = parser.parse_args()

    dataset = build_dataset(
        args.cache_dir,
        args.out,
        refresh=args.refresh,
        verify_checksums=args.verify_checksums,
        built_on=args.built_on,
    )
    print("Built", args.out)
    print(json.dumps(dataset["metadata"]["counts"], indent=2))


if __name__ == "__main__":
    main()
