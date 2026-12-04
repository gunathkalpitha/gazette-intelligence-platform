"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
import re
from collections import Counter
from statistics import median
NUMBERED = re.compile(
    r"^\s*\*?\s*\d+(?:\.\d+)*(?:[.)]|\s|$)"
)


def local_spacing(page):
    groups = {}
    for a, b in zip(
        page["lines"],
        page["lines"][1:]
    ):
        key = (
            a["layout_region"],
            a["layout_column"]
        )
        dy = (
            b["baseline"]
            - a["baseline"]
        )
        size = max(
            a["font_size"],
            b["font_size"]
        )
        if (
            key == ("BODY", b["layout_column"])
            and b["layout_region"] == "BODY"
            and 0.7 * size <= dy <= 2 * size
        ):
            groups.setdefault(
                key, []
            ).append(dy)
    return {
        key: median(values)
        for key, values in groups.items()
    }


def split_reason(group, b, page, spacing):
    a = group[-1]
    key = (
        a["layout_region"],
        a["layout_column"]
    )
    # Preserve separate lines when reading order
    # has not been verified.
    if page["reading_order"]["review_required"]:
        return "UNVERIFIED_ORDER"
    # Prevent cross-region and cross-column merging.
    if key != (
        b["layout_region"],
        b["layout_column"]
    ):
        return "REGION_CHANGE"
    if key[0] != "BODY":
        return "NON_BODY"
    # Preserve whitespace-only lines.
    if (
        not a["enhanced_text"].strip()
        or not b["enhanced_text"].strip()
    ):
        return "WHITESPACE"
    # A new numbered section starts a paragraph.
    if NUMBERED.match(b["enhanced_text"]):
        return "NUMBERED_SECTION"
    size = max(
        a["font_size"],
        b["font_size"]
    )
    dy = (
        b["baseline"]
        - a["baseline"]
    )
    # Adaptive baseline threshold.
    maximum_gap = min(
        2.2 * size,
        max(
            1.65 * size,
            1.35 * spacing.get(key, size)
        )
    )
    if dy <= 0 or dy > maximum_gap:
        return "BASELINE_GAP"
    # Detect significant font size changes.
    if abs(
        a["font_size"] - b["font_size"]
    ) > 0.2 * size:
        return "FONT_SIZE_CHANGE"
    # Evaluate indentation changes.
    indent = (
        b["bbox"][0]
        - a["bbox"][0]
    )
    if abs(indent) > 0.65 * size:
        # Allow hanging indentation after
        # the first line of a numbered section.
        hanging = (
            len(group) == 1
            and NUMBERED.match(
                a["enhanced_text"]
            )
            and 0 < indent <= 6 * size
            and not a["enhanced_text"]
            .rstrip()
            .endswith((".", ":", "?", "!", "。"))
        )
        if not hanging:
            return "INDENT_CHANGE"
    return None


def reconstruct(page):
    groups = []
    spacing = local_spacing(page)
    for line in page["lines"]:
        if groups:
            reason = split_reason(
                groups[-1][1],
                line,
                page,
                spacing
            )
        else:
            reason = "PAGE_START"
        if reason:
            groups.append(
                (reason, [line])
            )
        else:
            groups[-1][1].append(line)
    paragraphs = []
    # =====================================================
    # Build paragraph text
    # =====================================================
    for i, (reason, lines) in enumerate(groups):
        parts = []
        joins = []
        offset = 0
        for j, line in enumerate(lines):
            text = line["enhanced_text"]
            if j:
                prev = lines[j - 1]["enhanced_text"]
                # Preserve existing whitespace.
                # Insert a space only when needed.
                if (
                    not prev
                    or not text
                    or prev[-1].isspace()
                    or text[0].isspace()
                ):
                    sep = ""
                else:
                    sep = " "
                joins.append({
                    "output_offset": offset,
                    "separator": sep,
                    "previous_line_id":
                        lines[j - 1]["line_id"],
                    "next_line_id":
                        line["line_id"]
                })
                parts.append(sep)
                offset += len(sep)
            parts.append(text)
            offset += len(text)
        boxes = [
            line["bbox"]
            for line in lines
        ]
        paragraphs.append({
            "paragraph_id": i,
            "start_reason": reason,
            "source_line_ids": [
                line["line_id"]
                for line in lines
            ],
            "layout_region":
                lines[0]["layout_region"],
            "layout_column":
                lines[0]["layout_column"],
            "bbox": [
                min(b[0] for b in boxes),
                min(b[1] for b in boxes),
                max(b[2] for b in boxes),
                max(b[3] for b in boxes)
            ],
            "enhanced_text": "".join(parts),
            "joins": joins
        })
    # =====================================================
    # Validate line coverage and reading order
    # =====================================================
    expected = [
        line["line_id"]
        for line in page["lines"]
    ]
    actual = [
        line_id
        for paragraph in paragraphs
        for line_id in paragraph["source_line_ids"]
    ]
    assert expected == actual, (
        "Source line order or coverage mismatch"
    )
    assert len(set(actual)) == len(actual), (
        "Duplicated source lines detected"
    )
    # =====================================================
    # Validate text preservation
    # =====================================================
    lookup = {
        line["line_id"]: line["enhanced_text"]
        for line in page["lines"]
    }
    for paragraph in paragraphs:
        replay = paragraph["enhanced_text"]
        # Remove recorded inferred spaces
        # in reverse order.
        for join in reversed(paragraph["joins"]):
            offset = join["output_offset"]
            separator = join["separator"]
            assert (
                replay[
                    offset:offset + len(separator)
                ] == separator
            ), "Separator validation failed"
            replay = (
                replay[:offset]
                + replay[offset + len(separator):]
            )
        original = "".join(
            lookup[line_id]
            for line_id in paragraph["source_line_ids"]
        )
        assert replay == original, (
            "Unexpected text modification detected"
        )
    # =====================================================
    # Generate page summary
    # =====================================================
    page["paragraphs"] = paragraphs
    page["paragraph_summary"] = {
        "input_lines": len(expected),
        "paragraphs": len(paragraphs),
        "merged_paragraphs": sum(
            len(p["source_line_ids"]) > 1
            for p in paragraphs
        ),
        "inserted_spaces": sum(
            len(j["separator"])
            for p in paragraphs
            for j in p["joins"]
        ),
        "line_coverage_rate": (
            100.0 if expected else None
        ),
        "boundary_reasons": dict(
            Counter(
                p["start_reason"]
                for p in paragraphs
            )
        ),
        "review_required": True
    }
    return page
