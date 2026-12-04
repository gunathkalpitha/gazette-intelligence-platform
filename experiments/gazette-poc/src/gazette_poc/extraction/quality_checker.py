"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.config import get_config
import unicodedata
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
    if metrics["character_count"] == 0:
        reasons.append("No extractable text")
        return "OCR_REQUIRED", reasons
    if metrics["character_count"] < get_config().threshold("extraction/quality_checker", "MIN_CHARACTERS"):
        reasons.append("Insufficient extracted text")
        return "SUSPECT", reasons
    if metrics["problematic_ratio"] >= get_config().threshold("extraction/quality_checker", "OCR_THRESHOLD"):
        reasons.append("High suspicious character ratio")
        return "OCR_REQUIRED", reasons
    if metrics["problematic_ratio"] >= get_config().threshold("extraction/quality_checker", "SUSPECT_RATIO"):
        reasons.append("Possible character encoding problems")
        return "SUSPECT", reasons
    if (
        metrics["replacement_count"] > 0
        or metrics["private_use_count"] > 0
    ):
        reasons.append("Potential Unicode mapping problem")
        return "SUSPECT", reasons
    return "GOOD", reasons
