"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.geometry import combine_bboxes as union_bboxes
from gazette_poc.common.text_utils import normalize_font_name
from gazette_poc.common.config import get_config
import statistics
from collections import Counter
import pymupdf


def round_values(values):
    return [
        round(float(value), 4)
        for value in values
    ]


def calculate_statistics(values):
    if not values:
        return None
    return {
        "count": len(values),
        "minimum": round(min(values), 4),
        "maximum": round(max(values), 4),
        "mean": round(
            statistics.mean(values), 4
        ),
        "median": round(
            statistics.median(values), 4
        ),
        "standard_deviation": round(
            statistics.pstdev(values), 4
        )
    }


def combine_bboxes(bboxes):
    return union_bboxes(bboxes) if bboxes else None


def inspect_glyphs(trace_span):
    glyphs = []
    horizontal_gaps = []
    vertical_differences = []
    previous_glyph = None
    for character in trace_span["chars"]:
        unicode_value = character[0]
        glyph_id = character[1]
        origin = round_values(character[2])
        bbox = round_values(character[3])
        if 0 <= unicode_value <= 0x10FFFF:
            text = chr(unicode_value)
        else:
            text = "\ufffd"
        glyph = {
            "character": text,
            "unicode": unicode_value,
            "glyph_id": glyph_id,
            "origin": origin,
            "bbox": bbox,
            "width": round(
                bbox[2] - bbox[0], 4
            ),
            "height": round(
                bbox[3] - bbox[1], 4
            ),
            "is_continuation": glyph_id == -1
        }
        if glyph_id >= 0:
            if previous_glyph is not None:
                vertical_difference = (
                    origin[1]
                    - previous_glyph["origin"][1]
                )
                horizontal_gap = (
                    bbox[0]
                    - previous_glyph["bbox"][2]
                )
                glyph["previous_horizontal_gap"] = (
                    round(horizontal_gap, 4)
                )
                glyph["previous_vertical_difference"] = (
                    round(vertical_difference, 4)
                )
                vertical_differences.append(
                    vertical_difference
                )
                # Only measure horizontal gaps
                # between approximately aligned glyphs.
                if abs(vertical_difference) <= 0.5:
                    horizontal_gaps.append(
                        horizontal_gap
                    )
            previous_glyph = glyph
        glyphs.append(glyph)
    return {
        "glyphs": glyphs,
        "horizontal_gaps": horizontal_gaps,
        "vertical_differences": vertical_differences
    }


def detect_baseline_groups(
    glyphs,
    tolerance=0.5
):
    physical_glyphs = [
        glyph
        for glyph in glyphs
        if glyph["glyph_id"] >= 0
    ]
    physical_glyphs.sort(
        key=lambda glyph: (
            glyph["origin"][1],
            glyph["origin"][0]
        )
    )
    groups = []
    for glyph in physical_glyphs:
        baseline = glyph["origin"][1]
        if (
            not groups
            or abs(
                baseline
                - groups[-1]["baseline"]
            ) > tolerance
        ):
            groups.append({
                "baseline": baseline,
                "glyphs": [glyph]
            })
        else:
            groups[-1]["glyphs"].append(
                glyph
            )
    results = []
    for index, group in enumerate(groups):
        members = sorted(
            group["glyphs"],
            key=lambda glyph: glyph["origin"][0]
        )
        results.append({
            "group_id": index,
            "baseline": group["baseline"],
            "glyph_count": len(members),
            "bbox": combine_bboxes([
                glyph["bbox"]
                for glyph in members
            ]),
            "glyph_ids": [
                glyph["glyph_id"]
                for glyph in members
            ]
        })
    return results


def match_unified_span(
    trace_span,
    raw_text,
    unified_spans,
    span_index,
    used_indices
):
    trace_font = normalize_font_name(
        trace_span["font"]
    )
    trace_bbox = trace_span["bbox"]
    def is_match(candidate):
        candidate_font = normalize_font_name(
            candidate["font"]
        )
        if candidate_font != trace_font:
            return False
        if candidate["raw_text"] != raw_text:
            return False
        differences = [
            abs(float(a) - float(b))
            for a, b in zip(
                trace_bbox,
                candidate["bbox"]
            )
        ]
        return (
            len(differences) == 4
            and max(differences) <= 0.1
        )
    candidates = [
        index
        for index, candidate
        in enumerate(unified_spans)
        if index not in used_indices
        and is_match(candidate)
    ]
    if len(candidates) != 1:
        return None, (
            "AMBIGUOUS"
            if candidates
            else "NOT_FOUND"
        )
    matched_index = candidates[0]
    used_indices.add(matched_index)
    return unified_spans[matched_index], (
        "MATCHED_BY_INDEX"
        if matched_index == span_index
        else "MATCHED_BY_GEOMETRY"
    )


def inspect_span(
    trace_span,
    span_index,
    unified_spans,
    used_indices
):
    glyph_result = inspect_glyphs(
        trace_span
    )
    glyphs = glyph_result["glyphs"]
    raw_text = "".join(
        glyph["character"]
        for glyph in glyphs
    )
    baseline_groups = detect_baseline_groups(
        glyphs
    )
    unified_span, match_status = (
        match_unified_span(
            trace_span,
            raw_text,
            unified_spans,
            span_index,
            used_indices
        )
    )
    result = {
        "span_id": span_index,
        "font": normalize_font_name(
            trace_span["font"]
        ),
        "font_size": round(
            trace_span["size"], 4
        ),
        "bbox": round_values(
            trace_span["bbox"]
        ),
        "direction": round_values(
            trace_span.get("dir", (1, 0))
        ),
        "raw_text": raw_text,
        "enhanced_text": (
            unified_span["enhanced_text"]
            if unified_span is not None
            else None
        ),
        "enhancement_method": (
            unified_span.get(
                "enhancement_method"
            )
            if unified_span is not None
            else None
        ),
        "unified_match_status": match_status,
        "character_count": len(glyphs),
        "physical_glyph_count": sum(
            glyph["glyph_id"] >= 0
            for glyph in glyphs
        ),
        "continuation_count": sum(
            glyph["glyph_id"] == -1
            for glyph in glyphs
        ),
        "baseline_group_count": len(
            baseline_groups
        ),
        "multi_baseline_span": (
            len(baseline_groups) > 1
        ),
        "baseline_groups": baseline_groups,
        "horizontal_gap_statistics":
            calculate_statistics(
                glyph_result["horizontal_gaps"]
            ),
        "vertical_difference_statistics":
            calculate_statistics(
                glyph_result["vertical_differences"]
            ),
        "corrections": (
            unified_span.get("corrections", [])
            if unified_span is not None
            else []
        ),
        "glyphs": glyphs
    }
    return result


def inspect_text_blocks(page):
    page_dictionary = page.get_text("dict")
    blocks = []
    for block in page_dictionary["blocks"]:
        if block["type"] != 0:
            continue
        lines = []
        for line in block["lines"]:
            text = "".join(
                span["text"]
                for span in line["spans"]
            )
            lines.append({
                "bbox": round_values(
                    line["bbox"]
                ),
                "direction": round_values(
                    line["dir"]
                ),
                "text": text,
                "span_count": len(
                    line["spans"]
                )
            })
        blocks.append({
            "block_number": block["number"],
            "bbox": round_values(
                block["bbox"]
            ),
            "line_count": len(lines),
            "lines": lines
        })
    return blocks


def analyse_column_candidates(
    page_width,
    blocks
):
    midpoint = page_width / 2
    tolerance = page_width * 0.015
    left_blocks = []
    right_blocks = []
    crossing_blocks = []
    for block in blocks:
        x0, y0, x1, y1 = block["bbox"]
        if x1 <= midpoint + tolerance:
            left_blocks.append(block)
        elif x0 >= midpoint - tolerance:
            right_blocks.append(block)
        else:
            crossing_blocks.append(block)
    left_boundary = (
        max(
            block["bbox"][2]
            for block in left_blocks
        )
        if left_blocks else None
    )
    right_boundary = (
        min(
            block["bbox"][0]
            for block in right_blocks
        )
        if right_blocks else None
    )
    estimated_gap = (
        right_boundary - left_boundary
        if left_boundary is not None
        and right_boundary is not None
        else None
    )
    return {
        "page_midpoint": round(midpoint, 4),
        "classification_tolerance": round(
            tolerance, 4
        ),
        "left_block_count": len(left_blocks),
        "right_block_count": len(right_blocks),
        "crossing_block_count": len(
            crossing_blocks
        ),
        "left_boundary": left_boundary,
        "right_boundary": right_boundary,
        "estimated_column_gap": estimated_gap,
        "possible_two_column_layout": (
            len(left_blocks) >= 2
            and len(right_blocks) >= 2
            and estimated_gap is not None
            and estimated_gap > 0
        ),
        "left_block_numbers": [
            block["block_number"]
            for block in left_blocks
        ],
        "right_block_numbers": [
            block["block_number"]
            for block in right_blocks
        ],
        "crossing_block_numbers": [
            block["block_number"]
            for block in crossing_blocks
        ]
    }


def inspect_page(page, unified_page):
    unified_spans = (
        unified_page.get("spans", [])
        if unified_page is not None
        else []
    )
    spans = []
    font_frequency = Counter()
    match_frequency = Counter()
    font_sizes = []
    baseline_counts = []
    used_indices = set()
    for index, trace_span in enumerate(
        page.get_texttrace()
    ):
        span = inspect_span(
            trace_span,
            index,
            unified_spans,
            used_indices
        )
        spans.append(span)
        font_frequency[span["font"]] += 1
        match_frequency[
            span["unified_match_status"]
        ] += 1
        font_sizes.append(
            span["font_size"]
        )
        baseline_counts.append(
            span["baseline_group_count"]
        )
    blocks = inspect_text_blocks(page)
    column_candidates = analyse_column_candidates(
        page.rect.width,
        blocks
    )
    summary = {
        "trace_spans": len(spans),
        "unified_spans": len(unified_spans),
        "matched_unified_spans": len(
            used_indices
        ),
        "unmatched_unified_spans": (
            len(unified_spans)
            - len(used_indices)
        ),
        "trace_characters": sum(
            span["character_count"]
            for span in spans
        ),
        "physical_glyphs": sum(
            span["physical_glyph_count"]
            for span in spans
        ),
        "continuation_characters": sum(
            span["continuation_count"]
            for span in spans
        ),
        "multi_baseline_spans": sum(
            span["multi_baseline_span"]
            for span in spans
        ),
        "total_baseline_groups": sum(
            baseline_counts
        ),
        "maximum_baselines_per_span": max(
            baseline_counts,
            default=0
        ),
        "text_blocks": len(blocks),
        "pymupdf_lines": sum(
            block["line_count"]
            for block in blocks
        ),
        "font_frequency": dict(
            font_frequency
        ),
        "unified_match_frequency": dict(
            match_frequency
        ),
        "font_size_statistics":
            calculate_statistics(font_sizes)
    }
    return {
        "page_number": page.number + 1,
        "width": page.rect.width,
        "height": page.rect.height,
        "rotation": page.rotation,
        "summary": summary,
        "column_candidates": column_candidates,
        "spans": spans,
        "text_blocks": blocks
    }


def render_layout_debug(
    source_document,
    page_index,
    report,
    output_file
):
    # Work on a temporary document.
    # Never modify the original Gazette PDF.
    with pymupdf.open() as debug_document:
        debug_document.insert_pdf(
            source_document,
            from_page=page_index,
            to_page=page_index
        )
        page = debug_document[0]
        # Blue: PyMuPDF text block bounding boxes.
        for block in report["text_blocks"]:
            page.draw_rect(
                pymupdf.Rect(block["bbox"]),
                color=(0, 0.35, 1),
                width=0.7,
                overlay=True
            )
        # Green: individual baseline groups.
        for span in report["spans"]:
            for group in span["baseline_groups"]:
                bbox = group["bbox"]
                if bbox is None:
                    continue
                page.draw_rect(
                    pymupdf.Rect(bbox),
                    color=(0, 0.65, 0.2),
                    width=0.35,
                    overlay=True
                )
        # Red: approximate page midpoint.
        midpoint = report[
            "column_candidates"
        ]["page_midpoint"]
        if page.rotation == 0:
            page.draw_line(
                pymupdf.Point(midpoint, 0),
                pymupdf.Point(
                    midpoint,
                    page.rect.height
                ),
                color=(1, 0, 0),
                width=0.8,
                dashes="[4 3] 0",
                overlay=True
            )
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(
                get_config().threshold("layout/inspection", "RENDER_SCALE"),
                get_config().threshold("layout/inspection", "RENDER_SCALE")
            ),
            alpha=False
        )
        pixmap.save(str(output_file))
