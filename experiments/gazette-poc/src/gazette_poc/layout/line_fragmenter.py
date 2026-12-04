"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.geometry import combine_bboxes
from gazette_poc.common.config import get_config
from gazette_poc.common.logging_config import debug as _debug
import json
import statistics
from collections import Counter


def get_baseline(unit):
    return unit["origin"][1]


def get_font_size(units):
    return statistics.median([
        unit["font_size"]
        for unit in units
    ])


def get_fragment_baseline(units):
    return statistics.median([
        get_baseline(unit)
        for unit in units
    ])


def analyse_column_hint(page):
    candidates = page["column_candidates"]
    left_count = candidates["left_block_count"]
    right_count = candidates["right_block_count"]
    crossing_count = candidates[
        "crossing_block_count"
    ]
    total = (
        left_count
        + right_count
        + crossing_count
    )
    crossing_ratio = (
        crossing_count / total
        if total else 1.0
    )
    left_boundary = candidates["left_boundary"]
    right_boundary = candidates["right_boundary"]
    gap = candidates["estimated_column_gap"]
    strong_candidate = (
        candidates["possible_two_column_layout"]
        and left_count >= get_config().threshold("layout/line_fragmenter", "MIN_COLUMN_BLOCKS")
        and right_count >= get_config().threshold("layout/line_fragmenter", "MIN_COLUMN_BLOCKS")
        and crossing_ratio <= get_config().threshold("layout/line_fragmenter", "MAX_CROSSING_BLOCK_RATIO")
        and gap is not None
        and gap > 0
        and left_boundary is not None
        and right_boundary is not None
    )
    gutter_midpoint = (
        (left_boundary + right_boundary) / 2
        if strong_candidate
        else None
    )
    return {
        "strong_two_column_candidate":
            strong_candidate,
        "left_block_count": left_count,
        "right_block_count": right_count,
        "crossing_block_count": crossing_count,
        "crossing_block_ratio": round(
            crossing_ratio, 6
        ),
        "left_boundary": left_boundary,
        "right_boundary": right_boundary,
        "gutter_width": gap,
        "gutter_midpoint": gutter_midpoint
    }


def crosses_column_gutter(
    previous_unit,
    current_unit,
    column_hint
):
    if not column_hint[
        "strong_two_column_candidate"
    ]:
        return False
    left_boundary = column_hint[
        "left_boundary"
    ]
    right_boundary = column_hint[
        "right_boundary"
    ]
    previous_right = previous_unit["bbox"][2]
    current_left = current_unit["bbox"][0]
    actual_gap = current_left - previous_right
    # Require a genuine spatial gap.
    # Continuous full-width headings should not
    # be split simply because they cross the gutter.
    return (
        previous_right <= left_boundary + 0.5
        and current_left >= right_boundary - 0.5
        and actual_gap >= max(
            3.0,
            column_hint["gutter_width"] * 0.75
        )
    )


def detect_split(
    current_fragment,
    current_unit,
    column_hint
):
    previous_unit = current_fragment[-1]
    font_size = max(
        previous_unit["font_size"],
        current_unit["font_size"]
    )
    baseline_tolerance = max(
        get_config().threshold("layout/line_fragmenter", "MIN_BASELINE_TOLERANCE"),
        font_size * get_config().threshold("layout/line_fragmenter", "BASELINE_FONT_RATIO")
    )
    horizontal_threshold = max(
        get_config().threshold("layout/line_fragmenter", "MIN_HORIZONTAL_GAP"),
        font_size * get_config().threshold("layout/line_fragmenter", "HORIZONTAL_GAP_FONT_RATIO")
    )
    backward_threshold = (
        font_size
        * get_config().threshold("layout/line_fragmenter", "BACKWARD_MOVEMENT_FONT_RATIO")
    )
    # Use the first unit as a stable baseline
    # reference to prevent gradual baseline drift.
    reference_baseline = get_baseline(
        current_fragment[0]
    )
    current_baseline = get_baseline(
        current_unit
    )
    baseline_difference = (
        current_baseline
        - reference_baseline
    )
    horizontal_gap = (
        current_unit["bbox"][0]
        - previous_unit["bbox"][2]
    )
    horizontal_movement = (
        current_unit["origin"][0]
        - previous_unit["origin"][0]
    )
    diagnostics = {
        "baseline_difference": round(
            baseline_difference, 4
        ),
        "horizontal_gap": round(
            horizontal_gap, 4
        ),
        "horizontal_movement": round(
            horizontal_movement, 4
        ),
        "baseline_tolerance": round(
            baseline_tolerance, 4
        ),
        "horizontal_threshold": round(
            horizontal_threshold, 4
        ),
        "backward_threshold": round(
            backward_threshold, 4
        )
    }
    # -----------------------------------------------------
    # Condition 1: Vertical baseline change
    # -----------------------------------------------------
    if abs(
        baseline_difference
    ) > baseline_tolerance:
        return "BASELINE_CHANGE", diagnostics
    # -----------------------------------------------------
    # Condition 2: Column gutter
    # -----------------------------------------------------
    if crosses_column_gutter(
        previous_unit,
        current_unit,
        column_hint
    ):
        return "COLUMN_GUTTER", diagnostics
    # -----------------------------------------------------
    # Condition 3: Large horizontal gap
    # -----------------------------------------------------
    if horizontal_gap > horizontal_threshold:
        return "HORIZONTAL_GAP", diagnostics
    # -----------------------------------------------------
    # Condition 4: Horizontal position reset
    # -----------------------------------------------------
    if horizontal_movement < -backward_threshold:
        return "HORIZONTAL_RESET", diagnostics
    return None, diagnostics


def create_fragment(
    span,
    units,
    fragment_index,
    start_reason,
    split_diagnostics
):
    original_text = "".join(
        unit["original_text"]
        for unit in units
    )
    enhanced_text = "".join(
        unit["enhanced_text"]
        for unit in units
    )
    bbox = combine_bboxes([
        unit["bbox"]
        for unit in units
    ])
    baseline = get_fragment_baseline(
        units
    )
    return {
        "fragment_id": (
            f'{span["span_id"]}_'
            f'{fragment_index}'
        ),
        "source_span_id": span["span_id"],
        "fragment_index": fragment_index,
        "font": span["font"],
        "font_size": get_font_size(units),
        "bbox": bbox,
        "baseline": round(baseline, 4),
        "baseline_min": min(
            get_baseline(unit)
            for unit in units
        ),
        "baseline_max": max(
            get_baseline(unit)
            for unit in units
        ),
        "width": round(
            bbox[2] - bbox[0], 4
        ),
        "height": round(
            bbox[3] - bbox[1], 4
        ),
        "original_text": original_text,
        "enhanced_text": enhanced_text,
        "unit_count": len(units),
        "corrected_unit_count": sum(
            unit["corrected"]
            for unit in units
        ),
        "trace_entry_count": sum(
            unit["trace_entry_count"]
            for unit in units
        ),
        "source_unit_ids": [
            unit["unit_id"]
            for unit in units
        ],
        "source_start": units[0][
            "source_start"
        ],
        "source_end": units[-1][
            "source_end"
        ],
        "start_reason": start_reason,
        "split_diagnostics": split_diagnostics,
        "whitespace_only": (
            not enhanced_text.strip()
        ),
        "units": units
    }


def validate_fragments(
    span,
    fragments
):
    expected_units = span["spatial_units"]
    expected_ids = [
        unit["unit_id"]
        for unit in expected_units
    ]
    actual_ids = [
        unit_id
        for fragment in fragments
        for unit_id in fragment[
            "source_unit_ids"
        ]
    ]
    frequencies = Counter(actual_ids)
    expected_set = set(expected_ids)
    actual_set = set(actual_ids)
    missing_ids = sorted(
        expected_set - actual_set
    )
    unexpected_ids = sorted(
        actual_set - expected_set
    )
    duplicated_ids = sorted(
        unit_id
        for unit_id, count in frequencies.items()
        if count > 1
    )
    reconstructed_raw = "".join(
        fragment["original_text"]
        for fragment in fragments
    )
    reconstructed_enhanced = "".join(
        fragment["enhanced_text"]
        for fragment in fragments
    )
    raw_match = (
        reconstructed_raw
        == span["raw_text"]
    )
    enhanced_match = (
        reconstructed_enhanced
        == span["enhanced_text"]
    )
    source_order_match = (
        expected_ids == actual_ids
    )
    valid = (
        raw_match
        and enhanced_match
        and source_order_match
        and not missing_ids
        and not unexpected_ids
        and not duplicated_ids
    )
    return {
        "valid": valid,
        "raw_text_match": raw_match,
        "enhanced_text_match": enhanced_match,
        "source_order_match": source_order_match,
        "expected_units": len(expected_ids),
        "covered_units": len(
            expected_set & actual_set
        ),
        "missing_unit_ids": missing_ids,
        "unexpected_unit_ids": unexpected_ids,
        "duplicated_unit_ids": duplicated_ids
    }


def fragment_span(
    span,
    column_hint
):
    counters = Counter()
    counters["total_spans"] = 1
    units = span["spatial_units"]
    counters["input_units"] = len(units)
    result = {
        "source_span_id": span["span_id"],
        "font": span["font"],
        "raw_text": span["raw_text"],
        "enhanced_text": span["enhanced_text"],
        "fragments": [],
        "validation": None
    }
    if span["status"] != "ALIGNED":
        result["status"] = "SOURCE_NOT_ALIGNED"
        counters["failed_spans"] += 1
        return result, counters
    if not units:
        validation = validate_fragments(
            span, []
        )
        result["validation"] = validation
        result["status"] = (
            "FRAGMENTED"
            if validation["valid"]
            else "VALIDATION_FAILED"
        )
        counters[
            "validated_spans"
            if validation["valid"]
            else "failed_spans"
        ] += 1
        return result, counters
    fragments = []
    current_fragment = []
    start_reason = "SPAN_START"
    start_diagnostics = None
    for unit in units:
        if not current_fragment:
            current_fragment.append(unit)
            continue
        reason, diagnostics = detect_split(
            current_fragment,
            unit,
            column_hint
        )
        if reason is not None:
            fragment = create_fragment(
                span,
                current_fragment,
                len(fragments),
                start_reason,
                start_diagnostics
            )
            fragments.append(fragment)
            counters[
                f"split_{reason.lower()}"
            ] += 1
            current_fragment = [unit]
            start_reason = reason
            start_diagnostics = diagnostics
        else:
            current_fragment.append(unit)
    # Save the final fragment.
    if current_fragment:
        fragments.append(
            create_fragment(
                span,
                current_fragment,
                len(fragments),
                start_reason,
                start_diagnostics
            )
        )
    validation = validate_fragments(
        span,
        fragments
    )
    result["fragments"] = fragments
    result["validation"] = validation
    result["status"] = (
        "FRAGMENTED"
        if validation["valid"]
        else "VALIDATION_FAILED"
    )
    counters["total_fragments"] = len(
        fragments
    )
    counters["output_units"] = sum(
        fragment["unit_count"]
        for fragment in fragments
    )
    counters["covered_units"] = (
        validation["covered_units"]
    )
    counters["missing_units"] = len(
        validation["missing_unit_ids"]
    )
    counters["duplicated_units"] = len(
        validation["duplicated_unit_ids"]
    )
    counters["unexpected_units"] = len(
        validation["unexpected_unit_ids"]
    )
    counters["whitespace_only_fragments"] = sum(
        fragment["whitespace_only"]
        for fragment in fragments
    )
    if len(fragments) > 1:
        counters["split_spans"] += 1
    if validation["enhanced_text_match"]:
        counters[
            "enhanced_text_matching_spans"
        ] += 1
    if validation["raw_text_match"]:
        counters[
            "raw_text_matching_spans"
        ] += 1
    if validation["source_order_match"]:
        counters[
            "source_order_matching_spans"
        ] += 1
    if validation["valid"]:
        counters["validated_spans"] += 1
    else:
        counters["failed_spans"] += 1
    return result, counters


def build_summary(counters):
    summary = dict(counters)
    required_keys = [
        "total_spans",
        "validated_spans",
        "failed_spans",
        "split_spans",
        "total_fragments",
        "input_units",
        "output_units",
        "covered_units",
        "missing_units",
        "duplicated_units",
        "unexpected_units",
        "raw_text_matching_spans",
        "enhanced_text_matching_spans",
        "source_order_matching_spans",
        "split_baseline_change",
        "split_horizontal_gap",
        "split_horizontal_reset",
        "split_column_gutter",
        "whitespace_only_fragments"
    ]
    for key in required_keys:
        summary.setdefault(key, 0)
    summary["total_split_events"] = sum(
        summary[key]
        for key in [
            "split_baseline_change",
            "split_horizontal_gap",
            "split_horizontal_reset",
            "split_column_gutter"
        ]
    )
    def percentage(numerator, denominator):
        return (
            round(
                numerator / denominator * 100,
                4
            )
            if denominator
            else None
        )
    summary["unit_coverage_rate"] = percentage(
        summary["covered_units"],
        summary["input_units"]
    )
    summary["text_consistency_rate"] = percentage(
        summary["enhanced_text_matching_spans"],
        summary["total_spans"]
    )
    summary["validation_rate"] = percentage(
        summary["validated_spans"],
        summary["total_spans"]
    )
    return summary


def fragment_page(page):
    column_hint = analyse_column_hint(
        page
    )
    counters = Counter()
    span_results = []
    _debug('\n' + '-' * 60)
    _debug('PAGE:', page['page_number'])
    _debug('\nCOLUMN HINT')
    _debug(json.dumps(column_hint, ensure_ascii=False, indent=4))
    for span in page["spans"]:
        result, span_counters = fragment_span(
            span,
            column_hint
        )
        counters.update(span_counters)
        span_results.append(result)
        if result["status"] != "FRAGMENTED":
            _debug('WARNING:', 'Span', span['span_id'], result['status'])
    summary = build_summary(counters)
    summary["maximum_fragments_per_span"] = max(
        (
            len(result["fragments"])
            for result in span_results
        ),
        default=0
    )
    page_result = {
        "page_number": page["page_number"],
        "width": page["width"],
        "height": page["height"],
        "rotation": page["rotation"],
        "column_hint": column_hint,
        "column_candidates":
            page["column_candidates"],
        "text_blocks": page["text_blocks"],
        "summary": summary,
        "spans": span_results
    }
    _debug('\nPAGE FRAGMENTATION SUMMARY')
    _debug(json.dumps(summary, ensure_ascii=False, indent=4))
    return page_result, counters
