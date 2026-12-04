"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.geometry import combine_bboxes
from gazette_poc.common.config import get_config
from gazette_poc.common.logging_config import debug as _debug
import json
import statistics
from collections import Counter


def fragment_key(fragment):
    return (
        fragment["source_span_id"],
        fragment["fragment_id"]
    )


def get_direction(fragment):
    units = fragment.get("units", [])
    if not units:
        return [1.0, 0.0]
    return units[0].get(
        "direction",
        [1.0, 0.0]
    )


def is_horizontal_ltr(fragment):
    direction = get_direction(fragment)
    return (
        direction[0] >= 0.99
        and abs(direction[1]) <= 0.01
    )


def classify_fragment(fragment, column_hint):
    if not column_hint.get(
        "strong_two_column_candidate", False
    ):
        return "UNCLASSIFIED"
    bbox = fragment["bbox"]
    left_boundary = column_hint["left_boundary"]
    right_boundary = column_hint["right_boundary"]
    if bbox[2] <= left_boundary + get_config().threshold("layout/line_reconstructor", "GUTTER_TOLERANCE"):
        return "LEFT"
    if bbox[0] >= right_boundary - get_config().threshold("layout/line_reconstructor", "GUTTER_TOLERANCE"):
        return "RIGHT"
    if (
        bbox[0] < left_boundary
        and bbox[2] > right_boundary
    ):
        return "CROSSING"
    return "GUTTER_OR_UNKNOWN"


def columns_compatible(first, second):
    if (
        first == "UNCLASSIFIED"
        and second == "UNCLASSIFIED"
    ):
        return True
    # Conservative policy:
    # do not extend crossing fragments into
    # independently classified column fragments.
    return (
        first == second
        and first in {
            "LEFT",
            "RIGHT",
            "CROSSING"
        }
    )


def baseline_tolerance(first, second):
    font_size = min(
        first["font_size"],
        second["font_size"]
    )
    return max(
        get_config().threshold("layout/line_reconstructor", "MIN_BASELINE_TOLERANCE"),
        font_size * get_config().threshold("layout/line_reconstructor", "BASELINE_FONT_RATIO")
    )


def baselines_compatible(first, second):
    difference = abs(
        first["baseline"] - second["baseline"]
    )
    return difference <= baseline_tolerance(
        first,
        second
    )


def cluster_baselines(fragments):
    ordered = sorted(
        fragments,
        key=lambda fragment: (
            fragment["baseline"],
            fragment["bbox"][0],
            fragment["fragment_id"]
        )
    )
    clusters = []
    for fragment in ordered:
        if not is_horizontal_ltr(fragment):
            clusters.append({
                "anchor": fragment,
                "fragments": [fragment],
                "merge_allowed": False
            })
            continue
        compatible_clusters = []
        for cluster in clusters:
            if not cluster["merge_allowed"]:
                continue
            anchor = cluster["anchor"]
            if baselines_compatible(
                anchor,
                fragment
            ):
                difference = abs(
                    anchor["baseline"]
                    - fragment["baseline"]
                )
                compatible_clusters.append(
                    (difference, cluster)
                )
        if not compatible_clusters:
            clusters.append({
                "anchor": fragment,
                "fragments": [fragment],
                "merge_allowed": True
            })
            continue
        compatible_clusters.sort(
            key=lambda item: item[0]
        )
        selected = compatible_clusters[0][1]
        selected["fragments"].append(fragment)
    return clusters


def evaluate_merge(
    current_fragments,
    candidate,
    column_hint
):
    previous = current_fragments[-1]
    first = current_fragments[0]
    current_bbox = combine_bboxes([
        fragment["bbox"]
        for fragment in current_fragments
    ])
    gap = (
        candidate["bbox"][0]
        - current_bbox[2]
    )
    minimum_font_size = min(
        previous["font_size"],
        candidate["font_size"]
    )
    maximum_font_size = max(
        previous["font_size"],
        candidate["font_size"]
    )
    maximum_gap = max(
        get_config().threshold("layout/line_reconstructor", "MIN_MERGE_GAP"),
        maximum_font_size * get_config().threshold("layout/line_reconstructor", "MERGE_GAP_FONT_RATIO")
    )
    maximum_overlap = (
        minimum_font_size
        * get_config().threshold("layout/line_reconstructor", "MAX_OVERLAP_FONT_RATIO")
    )
    previous_column = classify_fragment(
        previous,
        column_hint
    )
    candidate_column = classify_fragment(
        candidate,
        column_hint
    )
    diagnostics = {
        "horizontal_gap": round(gap, 4),
        "maximum_gap": round(maximum_gap, 4),
        "maximum_overlap": round(
            maximum_overlap, 4
        ),
        "baseline_difference": round(
            abs(
                previous["baseline"]
                - candidate["baseline"]
            ),
            4
        ),
        "previous_column": previous_column,
        "candidate_column": candidate_column
    }
    if not (
        is_horizontal_ltr(previous)
        and is_horizontal_ltr(candidate)
    ):
        return False, "UNSUPPORTED_DIRECTION", diagnostics
    # Preserve the original fragmentation
    # decision within an individual source span.
    if any(
        fragment["source_span_id"]
        == candidate["source_span_id"]
        for fragment in current_fragments
    ):
        return False, "SAME_SOURCE_SPAN", diagnostics
    # Prevent gradual baseline drift.
    if not baselines_compatible(
        first,
        candidate
    ):
        return False, "BASELINE_MISMATCH", diagnostics
    if not baselines_compatible(
        previous,
        candidate
    ):
        return False, "BASELINE_MISMATCH", diagnostics
    if not columns_compatible(
        previous_column,
        candidate_column
    ):
        return False, "COLUMN_BOUNDARY", diagnostics
    if gap > maximum_gap:
        return False, "LARGE_HORIZONTAL_GAP", diagnostics
    if gap < -maximum_overlap:
        return False, "EXCESSIVE_OVERLAP", diagnostics
    # Reject fragments that are substantially
    # contained within an existing fragment.
    if candidate["bbox"][2] <= current_bbox[2]:
        return False, "CONTAINED_FRAGMENT", diagnostics
    return True, "COMPATIBLE", diagnostics


def determine_separator(previous, current):
    previous_text = previous["enhanced_text"]
    current_text = current["enhanced_text"]
    gap = (
        current["bbox"][0]
        - previous["bbox"][2]
    )
    font_size = min(
        previous["font_size"],
        current["font_size"]
    )
    threshold = max(
        get_config().threshold("layout/line_reconstructor", "MIN_SPACE_THRESHOLD"),
        font_size * get_config().threshold("layout/line_reconstructor", "SPACE_FONT_RATIO")
    )
    if not previous_text or not current_text:
        separator = ""
        reason = "EMPTY_TEXT"
    elif (
        previous_text[-1].isspace()
        or current_text[0].isspace()
    ):
        separator = ""
        reason = "EXISTING_WHITESPACE"
    elif gap >= threshold:
        separator = " "
        reason = "INFERRED_GEOMETRIC_SPACE"
    else:
        separator = ""
        reason = "CONTIGUOUS_TEXT"
    return {
        "previous_fragment_id":
            previous["fragment_id"],
        "current_fragment_id":
            current["fragment_id"],
        "separator": separator,
        "reason": reason,
        "horizontal_gap": round(gap, 4),
        "space_threshold": round(
            threshold, 4
        )
    }


def create_line(
    fragments,
    line_index,
    column_hint
):
    parts = []
    separators = []
    offset = 0
    for index, fragment in enumerate(fragments):
        if index > 0:
            separator = determine_separator(
                fragments[index - 1],
                fragment
            )
            separator["output_offset"] = offset
            separators.append(separator)
            parts.append(separator["separator"])
            offset += len(
                separator["separator"]
            )
        text = fragment["enhanced_text"]
        parts.append(text)
        offset += len(text)
    enhanced_text = "".join(parts)
    source_text = "".join(
        fragment["enhanced_text"]
        for fragment in fragments
    )
    original_text = "".join(
        fragment["original_text"]
        for fragment in fragments
    )
    bbox = combine_bboxes([
        fragment["bbox"]
        for fragment in fragments
    ])
    columns = sorted({
        classify_fragment(
            fragment,
            column_hint
        )
        for fragment in fragments
    })
    return {
        "line_id": line_index,
        "bbox": bbox,
        "baseline": round(
            statistics.median([
                fragment["baseline"]
                for fragment in fragments
            ]),
            4
        ),
        "font_size": statistics.median([
            fragment["font_size"]
            for fragment in fragments
        ]),
        "fonts": sorted({
            fragment["font"]
            for fragment in fragments
        }),
        "column_hint": (
            columns[0]
            if len(columns) == 1
            else "MIXED"
        ),
        "original_text": original_text,
        "source_enhanced_text": source_text,
        "enhanced_text": enhanced_text,
        "fragment_count": len(fragments),
        "source_fragment_ids": [
            fragment["fragment_id"]
            for fragment in fragments
        ],
        "source_span_ids": sorted({
            fragment["source_span_id"]
            for fragment in fragments
        }),
        "unit_count": sum(
            fragment["unit_count"]
            for fragment in fragments
        ),
        "trace_entry_count": sum(
            fragment["trace_entry_count"]
            for fragment in fragments
        ),
        "corrected_unit_count": sum(
            fragment["corrected_unit_count"]
            for fragment in fragments
        ),
        "inserted_spaces": sum(
            len(separator["separator"])
            for separator in separators
        ),
        "separators": separators,
        "whitespace_only": (
            not enhanced_text.strip()
        ),
        "fragments": fragments
    }


def merge_cluster(
    cluster,
    column_hint,
    counters
):
    fragments = sorted(
        cluster["fragments"],
        key=lambda fragment: (
            fragment["bbox"][0],
            fragment["bbox"][2],
            fragment["fragment_id"]
        )
    )
    groups = []
    current = []
    for fragment in fragments:
        if not current:
            current = [fragment]
            continue
        compatible, reason, diagnostics = evaluate_merge(
            current,
            fragment,
            column_hint
        )
        if compatible:
            current.append(fragment)
            counters["successful_merges"] += 1
        else:
            groups.append(current)
            current = [fragment]
            counters[
                f"rejected_{reason.lower()}"
            ] += 1
    if current:
        groups.append(current)
    return groups


def collect_unit_keys(fragments):
    return [
        (
            fragment["source_span_id"],
            unit["unit_id"]
        )
        for fragment in fragments
        for unit in fragment["units"]
    ]


def collect_trace_keys(fragments):
    return [
        (
            fragment["source_span_id"],
            trace_index
        )
        for fragment in fragments
        for unit in fragment["units"]
        for trace_index in unit["trace_indices"]
    ]


def compare_coverage(expected, actual):
    expected_counts = Counter(expected)
    actual_counts = Counter(actual)
    missing = expected_counts - actual_counts
    unexpected = actual_counts - expected_counts
    duplicated = {
        key: count
        for key, count in actual_counts.items()
        if count > 1
    }
    return {
        "valid": (
            expected_counts == actual_counts
            and not duplicated
        ),
        "expected": len(expected),
        "actual": len(actual),
        "covered": sum(
            (
                expected_counts
                & actual_counts
            ).values()
        ),
        "missing": sum(missing.values()),
        "unexpected": sum(
            unexpected.values()
        ),
        "duplicated": sum(
            count - 1
            for count in duplicated.values()
        )
    }


def validate_line_text(line):
    fragments = line["fragments"]
    separators = line["separators"]
    if len(separators) != max(
        0, len(fragments) - 1
    ):
        return False
    reconstructed = []
    offset = 0
    for index, fragment in enumerate(fragments):
        if index > 0:
            event = separators[index - 1]
            separator = event["separator"]
            if separator not in {"", " "}:
                return False
            if event["output_offset"] != offset:
                return False
            if (
                event["previous_fragment_id"]
                != fragments[index - 1]["fragment_id"]
            ):
                return False
            if (
                event["current_fragment_id"]
                != fragment["fragment_id"]
            ):
                return False
            reconstructed.append(separator)
            offset += len(separator)
        text = fragment["enhanced_text"]
        reconstructed.append(text)
        offset += len(text)
    return (
        "".join(reconstructed)
        == line["enhanced_text"]
    )


def validate_page(
    input_fragments,
    reconstructed_lines
):
    output_fragments = [
        fragment
        for line in reconstructed_lines
        for fragment in line["fragments"]
    ]
    fragment_coverage = compare_coverage(
        [
            fragment_key(fragment)
            for fragment in input_fragments
        ],
        [
            fragment_key(fragment)
            for fragment in output_fragments
        ]
    )
    unit_coverage = compare_coverage(
        collect_unit_keys(input_fragments),
        collect_unit_keys(output_fragments)
    )
    trace_coverage = compare_coverage(
        collect_trace_keys(input_fragments),
        collect_trace_keys(output_fragments)
    )
    original_lookup = {
        fragment_key(fragment): fragment
        for fragment in input_fragments
    }
    modified_fragments = 0
    for fragment in output_fragments:
        original = original_lookup.get(
            fragment_key(fragment)
        )
        if original != fragment:
            modified_fragments += 1
    invalid_text_lines = sum(
        not validate_line_text(line)
        for line in reconstructed_lines
    )
    cross_column_lines = 0
    for line in reconstructed_lines:
        if line["column_hint"] == "MIXED":
            cross_column_lines += 1
    valid = (
        fragment_coverage["valid"]
        and unit_coverage["valid"]
        and trace_coverage["valid"]
        and modified_fragments == 0
        and invalid_text_lines == 0
        and cross_column_lines == 0
    )
    return {
        "valid": valid,
        "fragment_coverage": fragment_coverage,
        "unit_coverage": unit_coverage,
        "trace_coverage": trace_coverage,
        "modified_source_fragments":
            modified_fragments,
        "invalid_text_lines":
            invalid_text_lines,
        "mixed_column_lines":
            cross_column_lines
    }


def reconstruct_page(page):
    counters = Counter()
    input_fragments = [
        fragment
        for span in page["spans"]
        for fragment in span["fragments"]
    ]
    column_hint = page["column_hint"]
    counters["input_fragments"] = len(
        input_fragments
    )
    clusters = cluster_baselines(
        input_fragments
    )
    counters["baseline_clusters"] = len(
        clusters
    )
    groups = []
    for cluster in clusters:
        groups.extend(
            merge_cluster(
                cluster,
                column_hint,
                counters
            )
        )
    lines = []
    for group in groups:
        lines.append(
            create_line(
                group,
                len(lines),
                column_hint
            )
        )
    # This is diagnostic geometric order only.
    # Final reading order is resolved later.
    lines.sort(
        key=lambda line: (
            line["baseline"],
            line["bbox"][0]
        )
    )
    for index, line in enumerate(lines):
        line["line_id"] = index
    validation = validate_page(
        input_fragments,
        lines
    )
    counters["reconstructed_lines"] = len(lines)
    counters["merged_lines"] = sum(
        line["fragment_count"] > 1
        for line in lines
    )
    counters["single_fragment_lines"] = sum(
        line["fragment_count"] == 1
        for line in lines
    )
    counters["mixed_font_lines"] = sum(
        len(line["fonts"]) > 1
        for line in lines
    )
    counters["whitespace_only_lines"] = sum(
        line["whitespace_only"]
        for line in lines
    )
    counters["inserted_spaces"] = sum(
        line["inserted_spaces"]
        for line in lines
    )
    for coverage_type in [
        "fragment",
        "unit",
        "trace"
    ]:
        coverage = validation[
            f"{coverage_type}_coverage"
        ]
        for metric in [
            "expected",
            "actual",
            "covered",
            "missing",
            "unexpected",
            "duplicated"
        ]:
            counters[
                f"{coverage_type}_{metric}"
            ] = coverage[metric]
    counters["modified_source_fragments"] = (
        validation["modified_source_fragments"]
    )
    counters["invalid_text_lines"] = (
        validation["invalid_text_lines"]
    )
    counters["mixed_column_lines"] = (
        validation["mixed_column_lines"]
    )
    counters["validated_pages"] = int(
        validation["valid"]
    )
    counters["failed_pages"] = int(
        not validation["valid"]
    )
    result = {
        "page_number": page["page_number"],
        "width": page["width"],
        "height": page["height"],
        "rotation": page["rotation"],
        "column_hint": column_hint,
        "column_candidates":
            page["column_candidates"],
        "text_blocks": page["text_blocks"],
        "status": (
            "RECONSTRUCTED"
            if validation["valid"]
            else "VALIDATION_FAILED"
        ),
        "summary": build_summary(counters),
        "validation": validation,
        "lines": lines
    }
    _debug('\n' + '-' * 60)
    _debug('PAGE:', page['page_number'])
    _debug('\nPAGE RECONSTRUCTION SUMMARY')
    _debug(json.dumps(result['summary'], ensure_ascii=False, indent=4))
    return result, counters


def build_summary(counters):
    summary = dict(counters)
    required_keys = [
        "input_fragments",
        "baseline_clusters",
        "reconstructed_lines",
        "successful_merges",
        "merged_lines",
        "single_fragment_lines",
        "mixed_font_lines",
        "whitespace_only_lines",
        "inserted_spaces",
        "modified_source_fragments",
        "invalid_text_lines",
        "mixed_column_lines",
        "validated_pages",
        "failed_pages",
        "rejected_same_source_span",
        "rejected_baseline_mismatch",
        "rejected_column_boundary",
        "rejected_large_horizontal_gap",
        "rejected_excessive_overlap",
        "rejected_contained_fragment",
        "rejected_unsupported_direction"
    ]
    for key in required_keys:
        summary.setdefault(key, 0)
    for coverage_type in [
        "fragment",
        "unit",
        "trace"
    ]:
        expected = summary.get(
            f"{coverage_type}_expected", 0
        )
        covered = summary.get(
            f"{coverage_type}_covered", 0
        )
        summary[
            f"{coverage_type}_coverage_rate"
        ] = (
            round(covered / expected * 100, 4)
            if expected
            else None
        )
    summary["line_count_consistent"] = (
        summary["input_fragments"]
        - summary["successful_merges"]
        == summary["reconstructed_lines"]
    )
    return summary
