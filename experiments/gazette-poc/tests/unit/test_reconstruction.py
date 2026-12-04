from types import SimpleNamespace
import pytest

from gazette_poc.common.config import Config, parse_pages, using_config
from gazette_poc.enhancement.font_verifier import FontVerifier
from gazette_poc.enhancement.unicode_enhancer import build_glyph_units, find_candidates, reconstruct_region
from gazette_poc.enhancement.legacy_converter import LegacySinhalaConverter, run_reference_tests
from gazette_poc.layout.spatial_aligner import align_span
from gazette_poc.layout.line_reconstructor import compare_coverage
from gazette_poc.extraction.quality_checker import analyse_text, classify_quality


def glyph_unit(text="\ufffd", gid=1):
    return {"glyph_id": gid, "raw_text": text, "origin": [10, 20], "bbox": [10, 10, 20, 22]}


@pytest.mark.parametrize("status,accepted", [("VERIFIED", True), ("PARTIALLY_VERIFIED", True), ("MISMATCH", False), ("UNAVAILABLE", False)])
def test_unicode_changes_require_explicit_compatibility(status, accepted):
    verifier = SimpleNamespace(verify_sequence=lambda *args: status)
    results = find_candidates(None, "font", [glyph_unit()], 0, {"mappings": {(1,): ["ක"]}, "max_length": 1}, verifier)
    assert bool(results) == accepted
    if accepted:
        assert results[0]["compatibility"] == status


def test_ambiguous_reconstruction_preserves_original():
    verifier = SimpleNamespace(verify_sequence=lambda *args: "VERIFIED")
    result = reconstruct_region(None, "font", [glyph_unit()], {"mappings": {(1,): ["ක", "ග"]}, "max_length": 1}, verifier)
    assert result["status"] == "AMBIGUOUS_SEGMENTATION"
    assert result["enhanced"] == "\ufffd"
    assert set(result["alternatives"]) == {"ක", "ග"}
    assert not result["corrections"]


def test_unicode_continuations_attach_only_at_same_origin():
    units = build_glyph_units([(ord("ක"), 1, (10, 20), (10, 10, 20, 22)), (ord("ා"), -1, (10, 20), (10, 10, 20, 22)), (32, -1, (30, 20), (30, 10, 40, 22))])
    assert units[0]["raw_text"] == "කා"
    assert units[0]["trace_count"] == 2
    assert len(units) == 2


@pytest.mark.parametrize("statuses,expected", [(["MATCH", "MATCH"], "VERIFIED"), (["MATCH", "UNAVAILABLE"], "PARTIALLY_VERIFIED"), (["MATCH", "MISMATCH"], "MISMATCH"), (["UNAVAILABLE"], "UNAVAILABLE")])
def test_font_verifier_preserves_confidence(statuses, expected):
    verifier = FontVerifier(None)
    verifier.get_matching_fonts = lambda *args: list(range(len(statuses)))
    verifier.compare_glyph = lambda xref, *args: statuses[xref]
    assert verifier.verify_sequence(None, "font", [1]) == expected


def test_legacy_reference_examples_and_unsupported_reporting():
    converter = LegacySinhalaConverter(Config().resource_dir / "legacy_mappings/fm_sinhala_mapping.json")
    report = run_reference_tests(converter)
    assert report["summary"]["total_tests"] == 13
    assert report["summary"]["failed"] == 0
    assert converter.convert("fldgia")["converted"] == "කොටස්"
    result = converter.convert("🙂")
    assert result["converted"] == "🙂"
    assert result["status"] == "PARTIALLY_CONVERTED"
    assert result["unsupported"][0]["reason"] == "MAPPING_NOT_FOUND"


def test_spatial_correction_replay_and_coverage():
    source = {"span_id": 0, "font": "font", "font_size": 10, "bbox": [0, 0, 10, 10], "direction": [1, 0], "raw_text": "\ufffd", "enhanced_text": "කා", "glyphs": [{"character": "\ufffd", "glyph_id": 1, "origin": [0, 10], "bbox": [0, 0, 10, 10]}], "corrections": [{"glyph_ids": [1], "origin": [0, 10], "original": "\ufffd", "replacement": "කා", "method": "HARFBUZZ_SEQUENCE_V3"}]}
    result, stats = align_span(source)
    assert result["status"] == "ALIGNED"
    assert result["spatial_units"][0]["enhanced_text"] == "කා"
    assert stats["matched_corrections"] == 1
    assert result["validation"]["covered_trace_entries"] == 1
    source["corrections"][0]["origin"] = [99, 99]
    failed, _ = align_span(source)
    assert failed["status"] == "ALIGNMENT_FAILED"
    assert failed["issues"][0]["reason"] == "UNMATCHED_CORRECTION"


def test_coverage_detects_duplicate_and_missing_entries():
    coverage = compare_coverage([(0, 1), (0, 2)], [(0, 1), (0, 1)])
    assert not coverage["valid"]
    assert coverage["missing"] == coverage["duplicated"] == 1


def test_page_selection_and_quality_settings():
    assert parse_pages("1-2,5") == (1, 2, 5)
    assert Config().page_numbers(3) == (1, 2, 3)
    for value in ("2-1", "0", "1,1"):
        with pytest.raises(ValueError):
            parse_pages(value)
    with pytest.raises(ValueError):
        Config(pages=(4,)).page_numbers(3)
    with using_config(Config()):
        assert classify_quality(analyse_text(""))[0] == "OCR_REQUIRED"
        assert classify_quality(analyse_text("ක" * 100))[0] == "GOOD"
