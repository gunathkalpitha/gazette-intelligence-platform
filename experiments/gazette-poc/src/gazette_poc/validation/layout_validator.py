"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
import re
import time
from collections import Counter
VERSION = "1.0"
DATE_PATTERN = re.compile(
    r"(?<!\d)\d{4}[.\-/]\d{2}[.\-/]\d{2}(?!\d)"
)
SECTION_PATTERN = re.compile(
    r"^\s*\*?\s*(\d+(?:\.\d+)*)"
    r"(?:[.)]|\s|$)"
)


def issue(code, severity, message, details=None):
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "details": details or {}
    }


def validate_line_coverage(page):
    expected = [
        line["line_id"]
        for line in page["lines"]
    ]
    actual = [
        line_id
        for paragraph in page["paragraphs"]
        for line_id in paragraph[
            "source_line_ids"
        ]
    ]
    expected_counts = Counter(expected)
    actual_counts = Counter(actual)
    missing = list(
        (
            expected_counts - actual_counts
        ).elements()
    )
    unexpected = list(
        (
            actual_counts - expected_counts
        ).elements()
    )
    duplicated = [
        line_id
        for line_id, count
        in actual_counts.items()
        if count > 1
    ]
    covered = sum(
        (
            expected_counts & actual_counts
        ).values()
    )
    coverage_rate = (
        covered / len(expected) * 100
        if expected else None
    )
    valid = (
        not missing
        and not unexpected
        and not duplicated
        and len(set(expected)) == len(expected)
        and expected == actual
    )
    return {
        "valid": valid,
        "expected_lines": len(expected),
        "actual_lines": len(actual),
        "covered_lines": covered,
        "missing_lines": missing,
        "unexpected_lines": unexpected,
        "duplicated_lines": duplicated,
        "source_order_preserved":
            expected == actual,
        "coverage_rate": (
            round(coverage_rate, 4)
            if coverage_rate is not None
            else None
        )
    }


def validate_paragraph_text(page):
    lookup = {
        line["line_id"]: line["enhanced_text"]
        for line in page["lines"]
    }
    invalid_paragraphs = []
    inserted_spaces = 0
    for paragraph in page["paragraphs"]:
        paragraph_id = paragraph["paragraph_id"]
        ids = paragraph["source_line_ids"]
        if not ids or any(
            line_id not in lookup
            for line_id in ids
        ):
            invalid_paragraphs.append({
                "paragraph_id": paragraph_id,
                "reason": "INVALID_SOURCE_LINE"
            })
            continue
        joins = paragraph.get("joins", [])
        if len(joins) != len(ids) - 1:
            invalid_paragraphs.append({
                "paragraph_id": paragraph_id,
                "reason": "INVALID_JOIN_COUNT"
            })
            continue
        parts = [lookup[ids[0]]]
        offset = len(parts[0])
        valid = True
        for index, join in enumerate(joins):
            previous_id = ids[index]
            next_id = ids[index + 1]
            separator = join.get("separator", "")
            if separator not in ("", " "):
                valid = False
                break
            if (
                join.get("previous_line_id")
                != previous_id
                or join.get("next_line_id")
                != next_id
                or join.get("output_offset")
                != offset
            ):
                valid = False
                break
            parts.append(separator)
            parts.append(lookup[next_id])
            offset += (
                len(separator)
                + len(lookup[next_id])
            )
            inserted_spaces += len(separator)
        reconstructed = "".join(parts)
        if (
            not valid
            or reconstructed
            != paragraph["enhanced_text"]
        ):
            invalid_paragraphs.append({
                "paragraph_id": paragraph_id,
                "reason": "TEXT_REPLAY_MISMATCH"
            })
    return {
        "valid": not invalid_paragraphs,
        "checked_paragraphs": len(
            page["paragraphs"]
        ),
        "invalid_paragraphs":
            invalid_paragraphs,
        "recorded_inserted_spaces":
            inserted_spaces
    }


def validate_column_boundaries(page):
    lookup = {
        line["line_id"]: line
        for line in page["lines"]
    }
    invalid = []
    for paragraph in page["paragraphs"]:
        source_lines = [
            lookup[line_id]
            for line_id in paragraph[
                "source_line_ids"
            ]
            if line_id in lookup
        ]
        regions = {
            line.get("layout_region")
            for line in source_lines
        }
        columns = {
            line.get("layout_column")
            for line in source_lines
        }
        expected_region = paragraph.get(
            "layout_region"
        )
        expected_column = paragraph.get(
            "layout_column"
        )
        if (
            len(regions) > 1
            or len(columns) > 1
            or regions != {expected_region}
            or columns != {expected_column}
        ):
            invalid.append({
                "paragraph_id":
                    paragraph["paragraph_id"],
                "regions": sorted(
                    str(r) for r in regions
                ),
                "columns": sorted(
                    str(c) for c in columns
                )
            })
    return {
        "valid": not invalid,
        "cross_boundary_paragraphs": invalid
    }


def validate_reading_order(page):
    lines = page["lines"]
    method = page.get(
        "reading_order", {}
    ).get("method")
    violations = []
    previous_rank = -1
    ranks = {
        ("HEADER", "NONE"): 0,
        ("BODY", "LEFT"): 1,
        ("BODY", "RIGHT"): 2,
        ("FOOTER", "NONE"): 3
    }
    previous_baselines = {}
    if method == "HEADER_LEFT_RIGHT_FOOTER":
        for line in lines:
            region = line.get(
                "layout_region"
            )
            column = line.get(
                "layout_column"
            )
            key = (region, column)
            rank = ranks.get(key)
            if rank is None:
                violations.append({
                    "line_id": line["line_id"],
                    "reason":
                        "UNEXPECTED_LAYOUT_REGION"
                })
                continue
            if rank < previous_rank:
                violations.append({
                    "line_id": line["line_id"],
                    "reason":
                        "REGION_ORDER_VIOLATION"
                })
            previous_rank = max(
                previous_rank,
                rank
            )
            baseline = line.get("baseline")
            previous = previous_baselines.get(
                key
            )
            if (
                baseline is not None
                and previous is not None
                and baseline < previous - 0.75
            ):
                violations.append({
                    "line_id": line["line_id"],
                    "reason":
                        "BASELINE_ORDER_VIOLATION"
                })
            if baseline is not None:
                previous_baselines[key] = (
                    baseline
                )
        status = (
            "PASSED"
            if not violations
            else "FAILED"
        )
    else:
        status = "REVIEW_REQUIRED"
    return {
        "method": method,
        "status": status,
        "violations": violations
    }


def inspect_section_numbering(page):
    sections = []
    for paragraph in page["paragraphs"]:
        if paragraph.get(
            "layout_region"
        ) != "BODY":
            continue
        text = paragraph["enhanced_text"]
        match = SECTION_PATTERN.match(text)
        if match:
            number = match.group(1)
            sections.append({
                "paragraph_id":
                    paragraph["paragraph_id"],
                "section_number": number,
                "numeric_parts": [
                    int(part)
                    for part in number.split(".")
                ]
            })
    possible_regressions = []
    for previous, current in zip(
        sections,
        sections[1:]
    ):
        if (
            current["numeric_parts"]
            < previous["numeric_parts"]
        ):
            possible_regressions.append({
                "previous":
                    previous["section_number"],
                "current":
                    current["section_number"],
                "paragraph_id":
                    current["paragraph_id"]
            })
    return {
        "detected_sections": len(sections),
        "sections": sections,
        "possible_numbering_regressions":
            possible_regressions,
        "review_required": bool(
            possible_regressions
        )
    }


def inspect_header(page):
    diagnostic = (
        page.get("header_diagnostics")
        or {}
    )
    header_lines = [
        line["enhanced_text"]
        for line in page["lines"]
        if line.get("layout_region") == "HEADER"
    ]
    enhanced_header = "\n".join(
        header_lines
    )
    raw_dates = sorted(
        set(diagnostic.get("dates", []))
    )
    enhanced_dates = sorted(
        set(
            DATE_PATTERN.findall(
                enhanced_header
            )
        )
    )
    trace_dates = sorted({
        date
        for span in diagnostic.get("spans", [])
        for date in span.get("dates", [])
    })
    unexpected_dates = sorted(
        set(enhanced_dates)
        - set(raw_dates)
    )
    overlapping_spans = []
    for span in diagnostic.get("spans", []):
        if span.get(
            "later_overlapping_objects"
        ):
            overlapping_spans.append({
                "text": span.get("text"),
                "font": span.get("font"),
                "bbox": span.get("bbox"),
                "seqno": span.get("seqno"),
                "overlapping_object_count": len(
                    span[
                        "later_overlapping_objects"
                    ]
                )
            })
    return {
        "diagnostics_available": bool(
            diagnostic
        ),
        "raw_dates": raw_dates,
        "trace_dates": trace_dates,
        "enhanced_header_dates":
            enhanced_dates,
        "dates_not_in_raw_header":
            unexpected_dates,
        "invisible_hint_count":
            diagnostic.get(
                "invisible_hint_count", 0
            ),
        "overlapping_span_count":
            len(overlapping_spans),
        "overlapping_spans":
            overlapping_spans,
        "review_required": True,
        "note":
            "Date differences and overlap are "
            "diagnostic indicators, not proof "
            "of hidden or incorrect text."
    }


def inspect_unicode(page):
    text = page["full_text"]
    suspicious = set(
        "ɏȩɹɕ˘ˠˤ˪ˁ˟žĘ"
    )
    replacement_count = text.count(
        "\ufffd"
    )
    private_use_count = sum(
        (
            0xE000 <= ord(c) <= 0xF8FF
            or 0xF0000 <= ord(c) <= 0xFFFFD
            or 0x100000 <= ord(c) <= 0x10FFFD
        )
        for c in text
    )
    suspicious_counts = Counter(
        c for c in text
        if c in suspicious
    )
    return {
        "character_count": len(text),
        "replacement_character_count":
            replacement_count,
        "private_use_character_count":
            private_use_count,
        "suspicious_character_count":
            sum(suspicious_counts.values()),
        "suspicious_characters":
            dict(suspicious_counts),
        "review_required": bool(
            replacement_count
            or private_use_count
            or suspicious_counts
        )
    }


def validate_text_views(page):
    paragraphs = page["paragraphs"]
    expected_full = "\n\n".join(
        p["enhanced_text"]
        for p in paragraphs
    )
    expected_body = "\n\n".join(
        p["enhanced_text"]
        for p in paragraphs
        if p.get("layout_region") == "BODY"
    )
    expected_non_body = "\n\n".join(
        p["enhanced_text"]
        for p in paragraphs
        if p.get("layout_region") != "BODY"
    )
    checks = {
        "full_text_valid":
            expected_full == page["full_text"],
        "body_text_valid":
            expected_body == page["body_text"],
        "non_body_text_valid":
            expected_non_body
            == page["non_body_text"]
    }
    return {
        "valid": all(checks.values()),
        **checks
    }


def validate_page(page):
    issues = []
    coverage = validate_line_coverage(
        page
    )
    text = validate_paragraph_text(
        page
    )
    columns = validate_column_boundaries(
        page
    )
    order = validate_reading_order(
        page
    )
    numbering = inspect_section_numbering(
        page
    )
    header = inspect_header(
        page
    )
    unicode_report = inspect_unicode(
        page
    )
    text_views = validate_text_views(
        page
    )
    structural_checks = [
        (
            coverage["valid"],
            "LINE_COVERAGE_FAILURE",
            "Source line coverage or order mismatch."
        ),
        (
            text["valid"],
            "TEXT_PRESERVATION_FAILURE",
            "Paragraph text cannot be replayed."
        ),
        (
            columns["valid"],
            "COLUMN_BOUNDARY_FAILURE",
            "Paragraph crosses a layout boundary."
        ),
        (
            text_views["valid"],
            "TEXT_VIEW_FAILURE",
            "Generated text view is inconsistent."
        ),
        (
            order["status"] != "FAILED",
            "READING_ORDER_FAILURE",
            "Reading order violates layout rules."
        )
    ]
    for valid, code, message in structural_checks:
        if not valid:
            issues.append(
                issue(
                    code,
                    "ERROR",
                    message
                )
            )
    if order["status"] == "REVIEW_REQUIRED":
        issues.append(
            issue(
                "UNVERIFIED_READING_ORDER",
                "WARNING",
                "Reading order requires manual review."
            )
        )
    if numbering["review_required"]:
        issues.append(
            issue(
                "POSSIBLE_SECTION_REGRESSION",
                "WARNING",
                "Section numbering may be out of order."
            )
        )
    if header["dates_not_in_raw_header"]:
        issues.append(
            issue(
                "HEADER_DATE_DISCREPANCY",
                "WARNING",
                "Enhanced header contains dates "
                "not found in clipped raw extraction.",
                {
                    "dates": header[
                        "dates_not_in_raw_header"
                    ]
                }
            )
        )
    if header["invisible_hint_count"]:
        issues.append(
            issue(
                "POSSIBLE_INVISIBLE_TEXT",
                "WARNING",
                "Header contains invisible text hints."
            )
        )
    if header["overlapping_span_count"]:
        issues.append(
            issue(
                "HEADER_OVERLAP_DETECTED",
                "WARNING",
                "Header text overlaps later PDF objects."
            )
        )
    if unicode_report["review_required"]:
        issues.append(
            issue(
                "SUSPICIOUS_UNICODE",
                "WARNING",
                "Potential Unicode problems remain."
            )
        )
    for reason in page.get(
        "review_reasons", []
    ):
        issues.append(
            issue(
                reason,
                "WARNING",
                "Review flag inherited from "
                "layout reconstruction."
            )
        )
    error_count = sum(
        i["severity"] == "ERROR"
        for i in issues
    )
    warning_count = sum(
        i["severity"] == "WARNING"
        for i in issues
    )
    if error_count:
        status = "FAILED"
    elif warning_count:
        status = "PASSED_WITH_WARNINGS"
    else:
        status = "PASSED"
    return {
        "page_number": page["page_number"],
        "status": status,
        "structural_validation_passed":
            error_count == 0,
        "error_count": error_count,
        "warning_count": warning_count,
        "line_coverage": coverage,
        "text_preservation": text,
        "column_boundaries": columns,
        "reading_order": order,
        "section_numbering": numbering,
        "header_inspection": header,
        "unicode_inspection": unicode_report,
        "text_views": text_views,
        "issues": issues
    }


def validate_document(report):
    start = time.perf_counter()
    pages = [
        validate_page(page)
        for page in report["pages"]
    ]
    page_numbers = [
        page["page_number"]
        for page in pages
    ]
    total_document_pages = report.get(
        "summary", {}
    ).get("document_page_count")
    document_issues = []
    if len(set(page_numbers)) != len(page_numbers):
        document_issues.append(
            issue(
                "DUPLICATE_PAGES",
                "ERROR",
                "Duplicate page numbers detected."
            )
        )
    if not page_numbers:
        document_issues.append(
            issue(
                "NO_PROCESSED_PAGES",
                "ERROR",
                "Document contains no processed pages."
            )
        )
    if total_document_pages is not None:
        invalid_pages = [
            number
            for number in page_numbers
            if not 1 <= number <= total_document_pages
        ]
        if invalid_pages:
            document_issues.append(
                issue(
                    "INVALID_PAGE_NUMBERS",
                    "ERROR",
                    "Page numbers outside document range.",
                    {"pages": invalid_pages}
                )
            )
        missing_pages = sorted(
            set(
                range(1, total_document_pages + 1)
            )
            - set(page_numbers)
        )
    else:
        missing_pages = None
    if missing_pages:
        document_issues.append(
            issue(
                "PARTIAL_DOCUMENT_PROCESSING",
                "WARNING",
                "Only a subset of document pages "
                "has been processed.",
                {
                    "missing_pages": missing_pages
                }
            )
        )
    if total_document_pages is None:
        document_issues.append(
            issue(
                "UNKNOWN_DOCUMENT_PAGE_COUNT",
                "WARNING",
                "Document completeness cannot "
                "be verified."
            )
        )
    total_errors = (
        sum(p["error_count"] for p in pages)
        + sum(
            i["severity"] == "ERROR"
            for i in document_issues
        )
    )
    total_warnings = (
        sum(p["warning_count"] for p in pages)
        + sum(
            i["severity"] == "WARNING"
            for i in document_issues
        )
    )
    expected_lines = sum(
        p["line_coverage"]["expected_lines"]
        for p in pages
    )
    covered_lines = sum(
        p["line_coverage"]["covered_lines"]
        for p in pages
    )
    if total_errors:
        status = "FAILED"
    elif total_warnings:
        status = "PASSED_WITH_WARNINGS"
    else:
        status = "PASSED"
    elapsed = time.perf_counter() - start
    return {
        "document_id": report["document_id"],
        "validator_version": VERSION,
        "status": status,
        "structural_validation_passed":
            total_errors == 0,
        "production_ready": False,
        "summary": {
            "document_page_count":
                total_document_pages,
            "processed_pages": len(pages),
            "passed_pages": sum(
                p["status"] == "PASSED"
                for p in pages
            ),
            "passed_with_warnings_pages": sum(
                p["status"] == "PASSED_WITH_WARNINGS"
                for p in pages
            ),
            "failed_pages": sum(
                p["status"] == "FAILED"
                for p in pages
            ),
            "expected_lines": expected_lines,
            "covered_lines": covered_lines,
            "line_coverage_rate": (
                round(
                    covered_lines
                    / expected_lines
                    * 100,
                    4
                )
                if expected_lines
                else None
            ),
            "error_count": total_errors,
            "warning_count": total_warnings,
            "missing_pages": missing_pages
        },
        "document_issues": document_issues,
        "pages": pages,
        "validation_seconds": round(
            elapsed, 6
        ),
        "limitations": [
            "Structural validation does not "
            "measure linguistic accuracy.",
            "Reading order validation checks "
            "consistency with assigned layout regions.",
            "Section numbering detection is heuristic.",
            "Header visibility is not independently "
            "confirmed.",
            "No OCR fallback has been performed.",
            "No independent ground-truth comparison "
            "has been performed."
        ]
    }
