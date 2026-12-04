"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
import hashlib
from fontTools.pens.recordingPen import DecomposingRecordingPen


def get_glyph_signature(font, glyph_id):
    glyph_order = font.getGlyphOrder()
    if not 0 <= glyph_id < len(glyph_order):
        return None
    glyph_name = glyph_order[glyph_id]
    glyph_set = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyph_set)
    glyph_set[glyph_name].draw(pen)
    if not pen.value:
        return None
    outline = repr(pen.value).encode("utf-8")
    return hashlib.sha256(outline).hexdigest()
