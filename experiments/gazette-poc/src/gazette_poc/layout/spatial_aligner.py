"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.geometry import combine_bboxes
from gazette_poc.common.config import get_config
from gazette_poc.common.logging_config import debug as _debug
import json
from collections import Counter


def origins_match(first, second):
    return all(
        abs(a - b) <= get_config().threshold("layout/spatial_aligner", "ORIGIN_TOLERANCE")
        for a, b in zip(first, second)
    )


def build_physical_units(glyphs):
    units = []
    for index, glyph in enumerate(glyphs):
        glyph_id = glyph["glyph_id"]
        character = glyph["character"]
        # Attach continuation characters to their
        # original physical glyph.
        if (
            glyph_id == -1
            and units
            and origins_match(
                units[-1]["origin"],
                glyph["origin"]
            )
        ):
            unit = units[-1]
            unit["original_text"] += character
            unit["source_end"] = index + 1
            unit["trace_indices"].append(index)
            unit["bbox"] = combine_bboxes([
                unit["bbox"],
                glyph["bbox"]
            ])
            continue
        units.append({
            "glyph_id": glyph_id,
            "original_text": character,
            "source_start": index,
            "source_end": index + 1,
            "trace_indices": [index],
            "origin": glyph["origin"],
            "bbox": glyph["bbox"]
        })
    return units


def match_unicode_correction(
    correction,
    physical_units
):
    target_ids = correction["glyph_ids"]
    target_origin = correction["origin"]
    target_text = correction["original"]
    sequence_length = len(target_ids)
    matches = []
    for index, unit in enumerate(physical_units):
        if unit["glyph_id"] != target_ids[0]:
            continue
        if not origins_match(
            unit["origin"],
            target_origin
        ):
            continue
        sequence = physical_units[
            index:index + sequence_length
        ]
        if len(sequence) != sequence_length:
            continue
        actual_ids = [
            item["glyph_id"]
            for item in sequence
        ]
        if actual_ids != target_ids:
            continue
        actual_text = "".join(
            item["original_text"]
            for item in sequence
        )
        if actual_text != target_text:
            continue
        matches.append({
            "source_start": sequence[0][
                "source_start"
            ],
            "source_end": sequence[-1][
                "source_end"
            ]
        })
    return matches


def match_legacy_correction(
    correction,
    raw_text
):
    start = correction["index"]
    original = correction["original"]
    end = start + len(original)
    if start < 0 or end > len(raw_text):
        return []
    if raw_text[start:end] != original:
        return []
    return [{
        "source_start": start,
        "source_end": end
    }]


def resolve_corrections(
    span,
    physical_units
):
    resolved = []
    issues = []
    raw_text = span["raw_text"]
    for index, correction in enumerate(
        span.get("corrections", [])
    ):
        if correction.get("engine") == "LEGACY_FM":
            matches = match_legacy_correction(
                correction,
                raw_text
            )
        else:
            matches = match_unicode_correction(
                correction,
                physical_units
            )
        if len(matches) != 1:
            issues.append({
                "correction_index": index,
                "reason": (
                    "AMBIGUOUS_CORRECTION"
                    if matches
                    else "UNMATCHED_CORRECTION"
                ),
                "match_count": len(matches),
                "correction": correction
            })
            continue
        resolved.append({
            **matches[0],
            "correction_index": index,
            "correction": correction
        })
    resolved.sort(
        key=lambda item: item["source_start"]
    )
    # Check for overlapping source ranges.
    previous_end = 0
    for item in resolved:
        if item["source_start"] < previous_end:
            issues.append({
                "reason": "OVERLAPPING_CORRECTION",
                "correction_index":
                    item["correction_index"],
                "source_start":
                    item["source_start"],
                "source_end":
                    item["source_end"]
            })
        previous_end = max(
            previous_end,
            item["source_end"]
        )
    return resolved, issues


def create_spatial_unit(
    span,
    start,
    end,
    correction=None
):
    source_glyphs = span["glyphs"][start:end]
    original_text = "".join(
        glyph["character"]
        for glyph in source_glyphs
    )
    physical_glyphs = [
        glyph
        for glyph in source_glyphs
        if glyph["glyph_id"] >= 0
    ]
    enhanced_text = (
        correction["replacement"]
        if correction is not None
        else original_text
    )
    return {
        "source_span_id": span["span_id"],
        "source_start": start,
        "source_end": end,
        "trace_indices": list(
            range(start, end)
        ),
        "trace_entry_count": end - start,
        "physical_glyph_count": len(
            physical_glyphs
        ),
        "glyph_ids": [
            glyph["glyph_id"]
            for glyph in physical_glyphs
        ],
        "font": span["font"],
        "font_size": span["font_size"],
        "direction": span["direction"],
        "original_text": original_text,
        "enhanced_text": enhanced_text,
        "origin": source_glyphs[0]["origin"],
        "bbox": combine_bboxes([
            glyph["bbox"]
            for glyph in source_glyphs
        ]),
        "baseline_positions": sorted({
            glyph["origin"][1]
            for glyph in source_glyphs
        }),
        "corrected": correction is not None,
        "method": (
            correction["method"]
            if correction is not None
            else "PRESERVED"
        ),
        "correction": correction
    }


def validate_spatial_units(
    span,
    spatial_units
):
    expected_raw = span["raw_text"]
    expected_enhanced = span["enhanced_text"]
    reconstructed_raw = "".join(
        unit["original_text"]
        for unit in spatial_units
    )
    reconstructed_enhanced = "".join(
        unit["enhanced_text"]
        for unit in spatial_units
    )
    source_indices = [
        index
        for unit in spatial_units
        for index in unit["trace_indices"]
    ]
    frequencies = Counter(source_indices)
    expected_indices = set(
        range(len(span["glyphs"]))
    )
    actual_indices = set(source_indices)
    missing_indices = sorted(
        expected_indices - actual_indices
    )
    unexpected_indices = sorted(
        actual_indices - expected_indices
    )
    duplicated_indices = sorted(
        index
        for index, count in frequencies.items()
        if count > 1
    )
    raw_match = (
        reconstructed_raw == expected_raw
    )
    enhanced_match = (
        reconstructed_enhanced
        == expected_enhanced
    )
    source_coverage_valid = (
        not missing_indices
        and not unexpected_indices
        and not duplicated_indices
    )
    valid = (
        raw_match
        and enhanced_match
        and source_coverage_valid
    )
    return {
        "valid": valid,
        "raw_text_match": raw_match,
        "enhanced_text_match": enhanced_match,
        "source_coverage_valid":
            source_coverage_valid,
        "expected_trace_entries": len(
            span["glyphs"]
        ),
        "covered_trace_entries": len(
            expected_indices & actual_indices
        ),
        "missing_trace_indices": missing_indices,
        "unexpected_trace_indices":
            unexpected_indices,
        "duplicated_trace_indices":
            duplicated_indices,
        "expected_enhanced_text":
            expected_enhanced,
        "reconstructed_enhanced_text":
            reconstructed_enhanced
    }


def align_span(span):
    glyphs = span["glyphs"]
    physical_units = build_physical_units(
        glyphs
    )
    resolved, issues = resolve_corrections(
        span,
        physical_units
    )
    statistics = Counter()
    statistics["total_spans"] = 1
    statistics["total_corrections"] = len(
        span.get("corrections", [])
    )
    statistics["matched_corrections"] = len(
        resolved
    )
    statistics["total_trace_entries"] = len(
        glyphs
    )
    for issue in issues:
        reason = issue["reason"]
        if reason == "UNMATCHED_CORRECTION":
            statistics[
                "unmatched_corrections"
            ] += 1
        elif reason == "AMBIGUOUS_CORRECTION":
            statistics[
                "ambiguous_corrections"
            ] += 1
        elif reason == "OVERLAPPING_CORRECTION":
            statistics[
                "overlapping_corrections"
            ] += 1
    result = {
        "span_id": span["span_id"],
        "font": span["font"],
        "font_size": span["font_size"],
        "bbox": span["bbox"],
        "raw_text": span["raw_text"],
        "enhanced_text": span["enhanced_text"],
        "issues": issues,
        "spatial_units": []
    }
    # Do not silently publish partially aligned text.
    if issues:
        result["status"] = "ALIGNMENT_FAILED"
        result["validation"] = None
        statistics["failed_spans"] += 1
        return result, statistics
    correction_lookup = {
        item["source_start"]: item
        for item in resolved
    }
    physical_lookup = {
        unit["source_start"]: unit
        for unit in physical_units
    }
    correction_starts = set(
        correction_lookup
    )
    spatial_units = []
    index = 0
    # Replay corrections in original source order.
    while index < len(glyphs):
        if index in correction_lookup:
            item = correction_lookup[index]
            end = item["source_end"]
            unit = create_spatial_unit(
                span,
                index,
                end,
                item["correction"]
            )
        else:
            physical_unit = physical_lookup.get(
                index
            )
            end = (
                physical_unit["source_end"]
                if physical_unit is not None
                else index + 1
            )
            # Never consume the beginning of
            # another recorded correction.
            internal_starts = [
                start
                for start in correction_starts
                if index < start < end
            ]
            if internal_starts:
                end = min(internal_starts)
            unit = create_spatial_unit(
                span,
                index,
                end
            )
        unit["unit_id"] = len(spatial_units)
        spatial_units.append(unit)
        index = end
    validation = validate_spatial_units(
        span,
        spatial_units
    )
    result["spatial_units"] = spatial_units
    result["validation"] = validation
    result["status"] = (
        "ALIGNED"
        if validation["valid"]
        else "VALIDATION_FAILED"
    )
    statistics["spatial_units"] = len(
        spatial_units
    )
    statistics["corrected_units"] = sum(
        unit["corrected"]
        for unit in spatial_units
    )
    statistics["preserved_units"] = sum(
        not unit["corrected"]
        for unit in spatial_units
    )
    statistics["covered_trace_entries"] = (
        validation["covered_trace_entries"]
    )
    statistics["missing_trace_entries"] = len(
        validation["missing_trace_indices"]
    )
    statistics["duplicated_trace_entries"] = len(
        validation["duplicated_trace_indices"]
    )
    statistics["unexpected_trace_entries"] = len(
        validation["unexpected_trace_indices"]
    )
    if validation["raw_text_match"]:
        statistics["raw_text_matching_spans"] += 1
    if validation["enhanced_text_match"]:
        statistics[
            "enhanced_text_matching_spans"
        ] += 1
    if validation["valid"]:
        statistics["aligned_spans"] += 1
    else:
        statistics["failed_spans"] += 1
    return result, statistics


def build_summary(statistics):
    summary = dict(statistics)
    required_keys = [
        "total_spans",
        "aligned_spans",
        "failed_spans",
        "total_corrections",
        "matched_corrections",
        "unmatched_corrections",
        "ambiguous_corrections",
        "overlapping_corrections",
        "spatial_units",
        "corrected_units",
        "preserved_units",
        "total_trace_entries",
        "covered_trace_entries",
        "missing_trace_entries",
        "duplicated_trace_entries",
        "unexpected_trace_entries",
        "raw_text_matching_spans",
        "enhanced_text_matching_spans"
    ]
    for key in required_keys:
        summary.setdefault(key, 0)
    def percentage(numerator, denominator):
        return (
            round(numerator / denominator * 100, 4)
            if denominator
            else None
        )
    summary["correction_alignment_rate"] = percentage(
        summary["matched_corrections"],
        summary["total_corrections"]
    )
    summary["span_alignment_rate"] = percentage(
        summary["aligned_spans"],
        summary["total_spans"]
    )
    summary["enhanced_text_consistency_rate"] = percentage(
        summary["enhanced_text_matching_spans"],
        summary["total_spans"]
    )
    summary["source_coverage_rate"] = percentage(
        summary["covered_trace_entries"],
        summary["total_trace_entries"]
    )
    return summary


def align_page(page):
    statistics = Counter()
    aligned_spans = []
    _debug('\n' + '-' * 60)
    _debug('PAGE:', page['page_number'])
    for span in page["spans"]:
        result, span_statistics = align_span(
            span
        )
        aligned_spans.append(result)
        statistics.update(span_statistics)
        if result["status"] != "ALIGNED":
            _debug('WARNING:', 'Span', result['span_id'], result['status'])
    summary = build_summary(statistics)
    page_result = {
        "page_number": page["page_number"],
        "width": page["width"],
        "height": page["height"],
        "rotation": page["rotation"],
        "column_candidates":
            page["column_candidates"],
        "text_blocks": page["text_blocks"],
        "summary": summary,
        "spans": aligned_spans
    }
    _debug('\nPAGE ALIGNMENT SUMMARY')
    _debug(json.dumps(summary, ensure_ascii=False, indent=4))
    return page_result, statistics
