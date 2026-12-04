from copy import deepcopy
import pytest

from gazette_poc.benchmarking import accuracy_benchmark as benchmark
from gazette_poc.benchmarking.ground_truth import initialize_sample, inspect_status, verify_sample
from gazette_poc.benchmarking.sample_selector import select_pages
from gazette_poc.common.config import Config, using_config
from gazette_poc.layout.column_detector import classify
from gazette_poc.layout.reading_order import resolve
from gazette_poc.layout.paragraph_reconstructor import reconstruct
from gazette_poc.validation.layout_validator import validate_paragraph_text, validate_line_coverage


def line(identifier, text, x, y):
    return {"line_id": identifier, "enhanced_text": text, "bbox": [x, y - 10, x + 50, y], "baseline": y, "font_size": 10, "fonts": ["font"]}


def test_two_columns_read_left_before_right_and_paragraph_replay():
    page = {"lines": [line(0, "right", 300, 100), line(1, "left", 10, 100), line(2, "continued", 10, 112)], "column_hint": {"strong_two_column_candidate": True, "left_boundary": 200, "right_boundary": 300}, "text_blocks": [{"bbox": [10, 90, 200, 150]}, {"bbox": [300, 90, 500, 150]}]}
    result = reconstruct(resolve(classify(page)))
    assert result["layout"]["type"] == "TWO_COLUMN"
    assert [item["line_id"] for item in result["lines"]] == [1, 2, 0]
    assert result["paragraphs"][0]["enhanced_text"] == "left continued"
    assert validate_paragraph_text(result)["valid"]
    assert validate_line_coverage(result)["valid"]
    altered = deepcopy(result)
    altered["paragraphs"][0]["enhanced_text"] += "unexpected"
    assert not validate_paragraph_text(altered)["valid"]


def test_general_content_is_preserved_with_review_flags():
    page = {"lines": [line(0, "general", 10, 100)], "column_hint": {}, "text_blocks": []}
    result = reconstruct(resolve(classify(page)))
    assert result["lines"][0]["layout_region"] == "GENERAL"
    assert result["paragraphs"][0]["enhanced_text"] == "general"
    assert result["reading_order"]["review_required"]


def test_ground_truth_empty_changed_and_reference_integrity(tmp_path):
    (tmp_path / "reference.png").write_bytes(b"synthetic reference fixture")
    sample = {"sample_id": "page_001", "page_number": 1}
    initialize_sample(tmp_path, sample)
    with pytest.raises(ValueError, match="empty"):
        verify_sample(tmp_path, "test-reviewer")
    (tmp_path / "ground_truth.txt").write_text("සිංහල 2026.11.20", encoding="utf-8")
    verify_sample(tmp_path, "test-reviewer")
    assert inspect_status(tmp_path) == "VERIFIED"
    assert benchmark.validate_ground_truth(tmp_path) == (True, "VERIFIED")
    (tmp_path / "ground_truth.txt").write_text("changed", encoding="utf-8")
    assert benchmark.validate_ground_truth(tmp_path)[1] == "GROUND_TRUTH_CHANGED"
    assert inspect_status(tmp_path) == "TRANSCRIPTION_CHANGED"
    (tmp_path / "reference.png").write_bytes(b"changed image")
    with pytest.raises(RuntimeError, match="image changed"):
        verify_sample(tmp_path, "test-reviewer")


def test_accuracy_metrics_and_numeric_comparison():
    assert benchmark.character_metrics("abc", "adc")["edit_distance"] == 1
    assert benchmark.word_metrics("one two", "one three")["wer"] == 0.5
    assert benchmark.normalize_text("  ක\n  ග ") == "ක ග"
    result = benchmark.inspect_numeric_tokens("2026.11.20 10%", "2026.11.20 11%")
    assert result["missing_numeric_tokens"] == {"10%": 1}
    assert result["review_required"]


def test_benchmark_selection_resolves_existing_page_limit():
    report = {"pages": [
        {"page_number": 1},
        {"page_number": 2, "reading_order": {"method": "HEADER_LEFT_RIGHT_FOOTER"}},
        {"page_number": 3},
    ]}
    with using_config(Config()):
        selected = select_pages(report)
        assert [page["page_number"] for page in selected] == [1, 2]
        assert [page["category"] for page in selected] == ["MIXED_LAYOUT", "TWO_COLUMN"]
    with using_config(Config(sample_page_limit=1)):
        assert [page["page_number"] for page in select_pages(report)] == [1]
