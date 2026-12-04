"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
import unicodedata


def normalize_font_name(font_name):
    return font_name.split("+")[-1]


def normalize_text(text):
    return unicodedata.normalize("NFC", text)
