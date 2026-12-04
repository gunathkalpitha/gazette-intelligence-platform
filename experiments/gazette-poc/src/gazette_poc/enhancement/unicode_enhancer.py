"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.geometry import combine_bboxes as union_bboxes
from gazette_poc.common.text_utils import normalize_font_name, normalize_text
import math
from collections import Counter
from functools import lru_cache
DEBUG_STATS = Counter()


def combine_bboxes(units):
    return union_bboxes([unit["bbox"] for unit in units])


def build_glyph_units(characters):
    units = []
    for character in characters:
        unicode_value, glyph_id, origin, bbox = character
        raw_character = chr(unicode_value)
        # Attach Unicode continuation to its
        # corresponding physical glyph.
        if (
            glyph_id == -1
            and units
            and units[-1]["glyph_id"] >= 0
            and math.dist(
                units[-1]["origin"],
                origin
            ) < 0.01
        ):
            units[-1]["raw_text"] += raw_character
            units[-1]["trace_count"] += 1
            continue
        units.append({
            "glyph_id": glyph_id,
            "raw_text": raw_character,
            "origin": list(origin),
            "bbox": list(bbox),
            "trace_count": 1
        })
    return units


def is_contiguous(units, font_size):
    for previous, current in zip(
        units,
        units[1:]
    ):
        previous_x, previous_y = previous["origin"]
        current_x, current_y = current["origin"]
        if abs(current_y - previous_y) > 0.5:
            return False
        if current_x < previous_x - 0.1:
            return False
        if current_x - previous_x > font_size * 1.5:
            return False
    return True


def is_reconstruction_unit(unit, mapped_glyph_ids):
    raw_text = unit["raw_text"]
    if unit["glyph_id"] < 0:
        return False
    if unit["glyph_id"] not in mapped_glyph_ids:
        return False
    if not raw_text:
        return False
    if any(character.isspace() for character in raw_text):
        return False
    return all(
        "\u0d80" <= character <= "\u0dff"
        or character in "\ufffd\u200c\u200d"
        for character in raw_text
    )


def split_regions(units, mapped_glyph_ids, font_size):
    regions = []
    current = []
    for unit in units:
        eligible = is_reconstruction_unit(
            unit,
            mapped_glyph_ids
        )
        if not eligible:
            if current:
                regions.append((True, current))
                current = []
            regions.append((False, [unit]))
            continue
        if current and not is_contiguous(
            [current[-1], unit],
            font_size
        ):
            regions.append((True, current))
            current = []
        current.append(unit)
    if current:
        regions.append((True, current))
    return regions


def find_candidates(page, font_name, units, index, database, verifier):
    results = []
    mappings = database["mappings"]
    max_length = database["max_length"]
    for length in range(1, min(max_length, len(units) - index) + 1):
        selected = units[index:index + length]
        sequence = tuple(unit["glyph_id"] for unit in selected)
        candidates = mappings.get(sequence)
        if not candidates:
            continue
        DEBUG_STATS["sequence_matches"] += 1
        original = "".join(unit["raw_text"] for unit in selected)
        compatibility = verifier.verify_sequence(page, font_name, sequence)
        DEBUG_STATS[compatibility] += 1
        for candidate in candidates:
            changed = normalize_text(original) != candidate
            # Experimental policy: partial matches are provisional.
            if changed and compatibility not in {
                "VERIFIED", "PARTIALLY_VERIFIED"
            }:
                DEBUG_STATS["rejected_candidates"] += 1
                continue
            DEBUG_STATS["accepted_candidates"] += 1
            DEBUG_STATS["changed_candidates" if changed else "unchanged_candidates"] += 1
            results.append({
                "length": length,
                "glyph_ids": list(sequence),
                "original": original,
                "replacement": candidate if changed else original,
                "compatibility": compatibility,
                "changed": changed,
                "origin": selected[0]["origin"],
                "bbox": combine_bboxes(selected)
            })
    return results


def reconstruct_region(
    page,
    font_name,
    units,
    database,
    verifier
):
    size = len(units)
    options = [
        find_candidates(
            page,
            font_name,
            units,
            index,
            database,
            verifier
        )
        for index in range(size)
    ]
    @lru_cache(maxsize=None)
    def solve(index):
        if index == size:
            return 0, ("",), ()
        # Fallback: preserve the original glyph unit.
        unit = units[index]
        tail_score, tail_texts, tail_path = solve(
            index + 1
        )
        best_score = tail_score
        best_texts = {
            unit["raw_text"] + text
            for text in tail_texts
        }
        best_path = (
            {
                "original": unit["raw_text"],
                "replacement": unit["raw_text"],
                "glyph_ids": [unit["glyph_id"]],
                "length": 1,
                "changed": False,
                "compatibility": "FALLBACK",
                "origin": unit["origin"],
                "bbox": unit["bbox"]
            },
        ) + tail_path
        # Evaluate all candidate segmentations.
        for candidate in options[index]:
            next_index = (
                index + candidate["length"]
            )
            tail_score, tail_texts, tail_path = solve(
                next_index
            )
            # Maximize mapped physical glyph coverage.
            # Do not blindly prefer longer sequences.
            score = (
                candidate["length"] + tail_score
            )
            texts = {
                candidate["replacement"] + text
                for text in tail_texts
            }
            if score > best_score:
                best_score = score
                best_texts = texts
                best_path = (candidate,) + tail_path
            elif score == best_score:
                best_texts.update(texts)
            # Two distinct outputs are sufficient
            # to identify an ambiguous reconstruction.
            if len(best_texts) > 2:
                best_texts = set(
                    sorted(best_texts)[:2]
                )
        return (
            best_score,
            tuple(sorted(best_texts)),
            best_path
        )
    score, outputs, path = solve(0)
    original = "".join(
        unit["raw_text"]
        for unit in units
    )
    normalized_outputs = sorted({
        normalize_text(output)
        for output in outputs
    })
    # Preserve original text when equally supported
    # segmentations produce different Unicode outputs.
    if len(normalized_outputs) != 1:
        return {
            "original": original,
            "enhanced": original,
            "status": "AMBIGUOUS_SEGMENTATION",
            "alternatives": normalized_outputs,
            "mapped_glyphs": 0,
            "corrections": [],
            "bbox": combine_bboxes(units)
        }
    enhanced = "".join(item["replacement"] for item in path)
    corrections = []
    for item in path:
        if not item["changed"]:
            continue
        corrections.append({
            "font": font_name,
            "glyph_ids": item["glyph_ids"],
            "original": item["original"],
            "replacement": item["replacement"],
            "method": "HARFBUZZ_SEQUENCE_V3",
            "compatibility": item["compatibility"],
            "origin": item["origin"],
            "bbox": item["bbox"]
        })
    return {
        "original": original,
        "enhanced": enhanced,
        "status": "RECONSTRUCTED",
        "mapped_glyphs": score,
        "corrections": corrections,
        "bbox": combine_bboxes(units)
    }


def enhance_page(page, databases, verifier):
    statistics = Counter()
    enhanced_spans = []
    for span in page.get_texttrace():
        font_name = normalize_font_name(
            span["font"]
        )
        characters = span["chars"]
        raw_text = "".join(
            chr(character[0])
            for character in characters
        )
        units = build_glyph_units(characters)
        statistics["trace_characters"] += len(
            characters
        )
        statistics["physical_glyphs"] += sum(
            unit["glyph_id"] >= 0
            for unit in units
        )
        statistics["unknown_before"] += raw_text.count(
            "\ufffd"
        )
        database = databases.get(font_name)
        if database is None:
            statistics["unsupported_spans"] += 1
            statistics["unknown_after"] += raw_text.count(
                "\ufffd"
            )
            enhanced_spans.append({
                "font": font_name,
                "bbox": list(span["bbox"]),
                "raw_text": raw_text,
                "enhanced_text": raw_text,
                "status": "UNSUPPORTED_FONT",
                "corrections": [],
                "ambiguities": []
            })
            continue
        mapped_glyph_ids = database["mapped_glyph_ids"]
        regions = split_regions(
            units,
            mapped_glyph_ids,
            span["size"]
        )
        enhanced_parts = []
        corrections = []
        ambiguities = []
        for eligible, region in regions:
            original = "".join(
                unit["raw_text"]
                for unit in region
            )
            if not eligible:
                enhanced_parts.append(original)
                statistics["preserved_units"] += len(
                    region
                )
                continue
            statistics["eligible_glyphs"] += len(region)
            result = reconstruct_region(
                page,
                font_name,
                region,
                database,
                verifier
            )
            enhanced_parts.append(
                result["enhanced"]
            )
            if result["status"] == "AMBIGUOUS_SEGMENTATION":
                statistics["ambiguous_regions"] += 1
                ambiguities.append({
                    "original": result["original"],
                    "alternatives": result["alternatives"],
                    "bbox": result["bbox"]
                })
                continue
            statistics["mapped_glyphs"] += (
                result["mapped_glyphs"]
            )
            for correction in result["corrections"]:
                statistics["sequence_corrections"] += 1
                unknown_count = correction[
                    "original"
                ].count("\ufffd")
                if unknown_count:
                    statistics[
                        "unknown_sequence_corrections"
                    ] += 1
                else:
                    statistics[
                        "valid_unicode_corrections"
                    ] += 1
                corrections.append(correction)
        enhanced_text = "".join(enhanced_parts)
        statistics["unknown_after"] += (
            enhanced_text.count("\ufffd")
        )
        if enhanced_text != raw_text:
            statistics["modified_spans"] += 1
        enhanced_spans.append({
            "font": font_name,
            "bbox": list(span["bbox"]),
            "raw_text": raw_text,
            "enhanced_text": enhanced_text,
            "status": "PROCESSED",
            "corrections": corrections,
            "ambiguities": ambiguities
        })
    unknown_before = statistics["unknown_before"]
    unknown_after = statistics["unknown_after"]
    recovered = unknown_before - unknown_after
    eligible = statistics["eligible_glyphs"]
    mapped = statistics["mapped_glyphs"]
    summary = {
        "trace_characters":
            statistics["trace_characters"],
        "physical_glyphs":
            statistics["physical_glyphs"],
        "unknown_before":
            unknown_before,
        "unknown_after":
            unknown_after,
        "unknown_recovered":
            recovered,
        "unknown_recovery_rate": (
            recovered / unknown_before * 100
            if unknown_before else None
        ),
        "eligible_glyphs":
            eligible,
        "mapped_glyphs":
            mapped,
        "mapping_coverage": (
            mapped / eligible * 100
            if eligible else None
        ),
        "sequence_corrections":
            statistics["sequence_corrections"],
        "unknown_sequence_corrections":
            statistics["unknown_sequence_corrections"],
        "valid_unicode_corrections":
            statistics["valid_unicode_corrections"],
        "modified_spans":
            statistics["modified_spans"],
        "ambiguous_regions":
            statistics["ambiguous_regions"],
        "unsupported_spans":
            statistics["unsupported_spans"],
        "preserved_units":
            statistics["preserved_units"]
    }
    return {
        "page_number": page.number + 1,
        "raw_text": "\n".join(
            span["raw_text"]
            for span in enhanced_spans
        ),
        "enhanced_text": "\n".join(
            span["enhanced_text"]
            for span in enhanced_spans
        ),
        "statistics": summary,
        "spans": enhanced_spans
    }
