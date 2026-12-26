#!/usr/bin/env python3
"""Validate public bilingual PDF links and preserve historical Canva registry mappings.

Static validation only: public/anonymous Canva access is NOT checked here.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "presentations" / "documentation" / "canva-manifest.json"
PUBLISHED_INVENTORY = ROOT / "presentations" / "documentation" / "published-pdf-inventory.json"
DOI_PATTERN = re.compile(r"(?m)^- \*\*DOI\*\*:.*?https://doi\.org/(10\.[^\s\]\)]+)")
AUTHOR_LINE = re.compile(r"(?m)^- \*\*(?:Autor(?:a|as|es)?|Authors?)\*\*: (.+)")
HEADINGS = re.compile(r"(?m)^### ([^\r\n]+)")
PRESENTATION = re.compile(
    r"(?m)^- \*\*(?:Presentación académica|Academic presentation)\*\*: "
    r"\[(?:Ver PDF|View PDF)\]\((presentations/pdf/published/[^)]+\.pdf)\)"
)

PDF_REFERENCE = re.compile(
    r"(?m)^- \*\*(?:Preserved PDF \(author/group copy\)|PDF preservado \(copia del autor/grupo\))\*\*: "
    r"\[[^\]]+\]\(([^)]+\.pdf)\)"
)


def fail(message: str) -> None:
    raise ValueError(message)


def catalogue(text: str, filename: str) -> dict[str, dict[str, str]]:
    if re.search(r"https?://(?:www\.)?canva(?:\.com|\.link)/", text, re.IGNORECASE):
        fail(f"{filename}: Canva URLs belong only in the archive registry")
    boundaries = list(re.finditer(r"(?m)^(?:#{1,3} [^\r\n]+| {0,3}(?:-{3,}|\*{3,}|_{3,})[ \t]*$)", text))
    out: dict[str, dict[str, str]] = {}
    found = 0
    for i, match in enumerate(boundaries):
        block = text[match.start():boundaries[i + 1].start() if i + 1 < len(boundaries) else len(text)]
        presentations = list(PRESENTATION.finditer(block))
        if not presentations:
            continue
        heading = HEADINGS.match(block)
        doi = DOI_PATTERN.search(block)
        if not heading or not doi:
            fail(f"{filename}: presentation outside an article card near line {text.count(chr(10), 0, match.start()) + 1}")
        if len(presentations) != 1:
            fail(f"{filename}: multiple presentations in one article card")
        key = doi.group(1)
        if key in out:
            fail(f"{filename}: repeated presentation for DOI {key}")
        out[key] = {"title": heading.group(1).strip(), "link": presentations[0].group(1), "block": block}
        found += 1
    if found != len(PRESENTATION.findall(text)):
        fail(f"{filename}: presentation outside an article card")
    return out


def validate_manifest_pdf_mapping(block: str, source_pdf: str | None, doi: str, lang: str) -> None:
    """The manifest must point to exactly the PDF linked by the article card."""
    links = PDF_REFERENCE.findall(block)
    if len(links) != 1:
        fail(f"{doi} {lang}: expected exactly one preserved PDF link")
    if source_pdf != links[0]:
        fail(f"{doi} {lang}: manifest PDF path {source_pdf!r} differs from README path {links[0]!r}")


def validate_pdf_links(text: str, filename: str) -> None:
    """Check local PDF targets, including percent-encoded paths and URL fragments."""
    for target in re.findall(r"\[[^\]\n]*\]\(([^)]+)\)", text):
        url = urlsplit(target.strip().strip("<>"))
        if url.scheme or url.netloc:
            continue
        path = unquote(url.path)
        if path.lower().endswith(".pdf"):
            resolved = (ROOT / filename).parent / path
            if not resolved.is_file():
                fail(f"{filename}: PDF link does not exist: {path}")


def validate_published_presentations(expected: dict[str, dict]) -> None:
    """Check primary PDF links, bilingual DOI mappings and file integrity."""
    inventory = json.loads(PUBLISHED_INVENTORY.read_text(encoding="utf-8"))
    items = inventory["items"]
    keys = {(item["doi"], item["language"]) for item in items}
    wanted = {(doi, lang) for doi, record in expected.items()
              if record["status"] == "published" for lang in ("es", "en")}
    if len(items) != len(keys) or keys != wanted:
        fail("Published PDF inventory does not match the published DOI/language pairs")
    if inventory["presentations"] != len(items) or inventory["articles"] * 2 != len(items):
        fail("Published presentation inventory totals do not match entries")
    mapping = {(item["doi"], item["language"]): item for item in items}
    paths = {item["repo_path"] for item in items}
    if len(paths) != len(items):
        fail("Repeated PDF path in published inventory")
    for lang, filename in (("es", "README.ES.md"), ("en", "README.md")):
        text = (ROOT / filename).read_text(encoding="utf-8")
        label = "Presentación académica" if lang == "es" else "Academic presentation"
        for doi, entry in catalogue(text, filename).items():
            if (doi, lang) not in wanted:
                continue
            item = mapping[(doi, lang)]
            record = expected[doi]
            if any(item[field] != record[field] for field in ("title", "authors", "source_pdf")):
                fail(f"{doi} {lang}: PDF inventory bibliographic metadata differs")
            matches = re.findall(r"(?m)^- \*\*" + re.escape(label) + r"\*\*: \[[^\]]+\]\(([^)]+)\)", entry["block"])
            if matches != [item["repo_path"]]:
                fail(f"{doi} {lang}: primary presentation PDF link differs from inventory")
            pdf = ROOT / item["repo_path"]
            if not pdf.is_file() or pdf.parent != ROOT / "presentations" / "pdf" / "published":
                fail(f"{doi} {lang}: invalid published PDF path")
            data = pdf.read_bytes()
            if not data.startswith(b"%PDF-") or len(data) != item["size_bytes"] or hashlib.sha256(data).hexdigest() != item["sha256"]:
                fail(f"{doi} {lang}: published PDF integrity mismatch")
            if item["pages"] != inventory["pages_per_presentation"]:
                fail(f"{doi} {lang}: inconsistent recorded page count")
        linked = set(re.findall(r"\]\((presentations/pdf/published/[^)]+\.pdf)\)", text))
        if linked != {item["repo_path"] for item in items if item["language"] == lang}:
            fail(f"{filename}: primary presentation PDF coverage mismatch")
    print(f"OK: {len(items)} published presentation PDF files, DOI/language links and SHA-256 verified.")


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    records = manifest.get("records", [])
    if not records:
        fail("Manifest contains no records")
    expected = {r["doi"]: r for r in records}
    if len(expected) != len(records):
        fail("Repeated DOI in manifest")
    total = 0
    for lang, filename in (("es", "README.ES.md"), ("en", "README.md")):
        source = (ROOT / filename).read_text(encoding="utf-8")
        validate_pdf_links(source, filename)
        entries = catalogue(source, filename)
        published = {doi for doi, record in expected.items() if record["status"] == "published"}
        if set(entries) != published:
            missing = sorted(published - set(entries))
            extra = sorted(set(entries) - published)
            fail(f"{filename}: DOI mismatch; missing={missing}; extra={extra}")
        for doi in sorted(published):
            record = expected[doi]
            entry = entries[doi]
            authors = AUTHOR_LINE.search(entry["block"])
            if not authors or authors.group(1).strip() != record["authors"]:
                fail(f"{doi} {lang}: README and manifest authors differ")
            validate_manifest_pdf_mapping(entry["block"], record.get("source_pdf"), doi, lang)
            design = record["presentations"][lang]
            if design["readme"] != filename:
                fail(f"{doi}: wrong README language mapping")
            if not re.fullmatch(r"https://(?:www\.canva\.com/d/|canva\.link/)[A-Za-z0-9_-]+", design["link"]):
                fail(f"{doi} {lang}: unexpected archived Canva link format")
            if design.get("slides", 0) < 1:
                fail(f"{doi} {lang}: no recorded slide count")
            if lang == "es" and record["title"] != entry["title"]:
                fail(f"{doi}: manifest title differs from README.ES.md")
            if record["status"] == "pending_publication":
                expected_status = "Estado de publicación" if lang == "es" else "Publication status"
                if expected_status not in entry["block"]:
                    fail(f"{doi} {lang}: unpublished paper lacks explicit status warning")
            total += 1
    for doi, record in expected.items():
        if record["status"] == "published":
            path = record.get("source_pdf")
            if not path or not (ROOT / path).is_file():
                fail(f"{doi}: published record is missing the PDF copy: {path!r}")
        if record["relation_to_marianos_work"] == "academic_reviewer":
            if "Mariano Enrique Torres Ponce" in (record.get("authors") or ""):
                fail(f"{doi}: reviewer incorrectly classified as author")
        if record["status"] == "pending_publication" and record.get("evidence_basis") != "readme_abstract_only":
            fail(f"{doi}: manuscript not yet available for full-text review")
        if record["status"] == "published":
            if record.get("source_language") not in {"es", "en"}:
                fail(f"{doi}: missing or invalid original publication language")
            if record.get("evidence_basis") == "readme_abstract_only":
                if not record.get("editorial_note"):
                    fail(f"{doi}: prepublication presentations require an editorial note")
            else:
                for edition_lang in ("es", "en"):
                    edition = record["presentations"][edition_lang]
                    expected_fields = (
                        edition.get("edition_standard") == "V7"
                        and edition.get("original_title_first") is True
                        and edition.get("opposite_language_title_below") is True
                        and edition.get("original_language_disclosed") is True
                        and edition.get("alternative_language_presentation_noted") is True
                        and edition.get("presentation_language") == edition_lang
                    )
                    if not expected_fields:
                        fail(f"{doi} {edition_lang}: V7 original-title bilingual policy not recorded")
    validate_published_presentations(expected)
    print(
        f"OK: {len(records)} registry records, {total} bilingual presentation PDF links, "
        "no DOI or URL discrepancies; PDF sources and authorship metadata checked."
    )
    print("NOTE: archived Canva anonymous access and view-only permissions were not tested.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

