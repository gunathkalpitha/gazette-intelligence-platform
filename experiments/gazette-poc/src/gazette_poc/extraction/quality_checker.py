"""Evaluate encoding quality and aggregate processing validation evidence."""

import unicodedata

from gazette_poc.common.config import get_config


SUSPICIOUS_CHARACTERS = set("ɏȩɹɕ˘ˠˤ˪ˁ˟žĘ")


def analyse_text(text):

    characters = [
        char for char in text
        if not char.isspace()
    ]

    total = len(characters)
    denominator = max(total, 1)

    sinhala_count = sum(
        0x0D80 <= ord(char) <= 0x0DFF
        for char in characters
    )

    tamil_count = sum(
        0x0B80 <= ord(char) <= 0x0BFF
        for char in characters
    )

    replacement_count = text.count("\uFFFD")

    private_use_count = sum(
        unicodedata.category(char) == "Co"
        for char in characters
    )

    suspicious_count = sum(
        char in SUSPICIOUS_CHARACTERS
        for char in characters
    )

    problematic_count = (
        replacement_count
        + private_use_count
        + suspicious_count
    )

    return {
        "character_count": total,
        "sinhala_ratio": sinhala_count / denominator,
        "tamil_ratio": tamil_count / denominator,
        "replacement_count": replacement_count,
        "private_use_count": private_use_count,
        "suspicious_count": suspicious_count,
        "problematic_ratio": problematic_count / denominator
    }


def classify_quality(metrics):

    reasons = []

    config = get_config()

    min_characters = config.threshold(
        "extraction/quality_checker",
        "MIN_CHARACTERS"
    )

    ocr_threshold = config.threshold(
        "extraction/quality_checker",
        "OCR_THRESHOLD"
    )

    suspect_ratio = config.threshold(
        "extraction/quality_checker",
        "SUSPECT_RATIO"
    )

    if metrics["character_count"] == 0:

        reasons.append("No extractable text")

        return "OCR_REQUIRED", reasons

    if metrics["character_count"] < min_characters:

        reasons.append("Insufficient extracted text")

        return "SUSPECT", reasons

    if metrics["problematic_ratio"] >= ocr_threshold:

        reasons.append("High suspicious character ratio")

        return "OCR_REQUIRED", reasons

    if metrics["problematic_ratio"] >= suspect_ratio:

        reasons.append("Possible character encoding problems")

        return "SUSPECT", reasons

    if (
        metrics["replacement_count"] > 0
        or metrics["private_use_count"] > 0
    ):

        reasons.append("Potential Unicode mapping problem")

        return "SUSPECT", reasons

    return "GOOD", reasons


def evaluate_text_quality(text):

    metrics = analyse_text(text)

    status, reasons = classify_quality(metrics)

    return {
        "status": status,
        "reasons": reasons,
        "metrics": metrics
    }


def compare_text_quality(before, after):

    before_metrics = before["metrics"]
    after_metrics = after["metrics"]

    before_count = (
        before_metrics["replacement_count"]
        + before_metrics["private_use_count"]
        + before_metrics["suspicious_count"]
    )

    after_count = (
        after_metrics["replacement_count"]
        + after_metrics["private_use_count"]
        + after_metrics["suspicious_count"]
    )

    reduction = before_count - after_count

    reduction_rate = (
        reduction / before_count
        if before_count > 0
        else None
    )

    return {
        "before_status": before["status"],
        "after_status": after["status"],

        "problematic_characters_before": before_count,
        "problematic_characters_after": after_count,

        "problematic_character_reduction": reduction,
        "reduction_rate": reduction_rate,

        "problematic_ratio_before":
            before_metrics["problematic_ratio"],

        "problematic_ratio_after":
            after_metrics["problematic_ratio"]
    }


def evaluate_processing_quality(
    raw_text,
    enhanced_text,
    final_text
):

    raw = evaluate_text_quality(raw_text)

    enhanced = evaluate_text_quality(enhanced_text)

    final = evaluate_text_quality(final_text)

    return {
        "raw": raw,

        "enhanced": enhanced,

        "final": final,

        "enhancement_comparison":
            compare_text_quality(raw, enhanced),

        "layout_comparison":
            compare_text_quality(enhanced, final),

        "overall_comparison":
            compare_text_quality(raw, final),

        "assessment": {
            "encoding_quality": final["status"],

            "linguistic_accuracy": "NOT_VERIFIED",

            "visible_content_completeness": "NOT_VERIFIED",

            "structural_integrity": "NOT_VERIFIED",

            "ocr_decision": "NOT_EVALUATED"
        }
    }


def aggregate_structural_quality(
    processing_quality,
    page_validation
):
    """
    Aggregate existing structural validation results.

    This function does not execute additional validation
    algorithms or modify reconstructed document content.
    """

    assessment = processing_quality["assessment"]

    if not page_validation:

        assessment["structural_integrity"] = "NOT_VERIFIED"

        assessment["structural_evidence"] = None

        return processing_quality

    coverage = page_validation["line_coverage"]

    preservation = page_validation["text_preservation"]

    columns = page_validation["column_boundaries"]

    reading_order = page_validation["reading_order"]

    text_views = page_validation["text_views"]

    issues = page_validation["issues"]

    assessment["structural_integrity"] = (
        page_validation["status"]
    )

    assessment["structural_evidence"] = {

        "validation_passed":
            page_validation["structural_validation_passed"],

        "line_coverage_rate":
            coverage["coverage_rate"],

        "expected_lines":
            coverage["expected_lines"],

        "covered_lines":
            coverage["covered_lines"],

        "missing_line_count":
            len(coverage["missing_lines"]),

        "duplicated_line_count":
            len(coverage["duplicated_lines"]),

        "unexpected_line_count":
            len(coverage["unexpected_lines"]),

        "source_order_preserved":
            coverage["source_order_preserved"],

        "paragraph_text_preserved":
            preservation["valid"],

        "column_boundaries_valid":
            columns["valid"],

        "reading_order_status":
            reading_order["status"],

        "text_views_valid":
            text_views["valid"],

        "error_count":
            page_validation["error_count"],

        "warning_count":
            page_validation["warning_count"],

        "error_codes": [
            item["code"]
            for item in issues
            if item["severity"] == "ERROR"
        ],

        "warning_codes": [
            item["code"]
            for item in issues
            if item["severity"] == "WARNING"
        ],

        "review_required": (
            page_validation["status"] != "PASSED"
        )
    }

    return processing_quality