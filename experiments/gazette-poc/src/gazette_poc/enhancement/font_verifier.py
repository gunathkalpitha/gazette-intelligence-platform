"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.config import UNICODE_FONT_STEMS as FONT_CONFIG, get_config
from gazette_poc.common.text_utils import normalize_font_name
from io import BytesIO
from fontTools.ttLib import TTFont
from gazette_poc.enhancement.glyph_signatures import get_glyph_signature


class FontVerifier:
    def __init__(self, document):
        self.document = document
        self.reference_fonts = {}
        self.embedded_fonts = {}
        self.signature_cache = {}
        self.page_font_cache = {}
    def get_reference_font(self, font_name):
        if font_name not in self.reference_fonts:
            file_name = FONT_CONFIG[font_name]
            font_path = get_config().font_dir / (
                file_name + ".ttf"
            )
            self.reference_fonts[font_name] = TTFont(
                font_path
            )
        return self.reference_fonts[font_name]
    def get_embedded_font(self, xref):
        if xref not in self.embedded_fonts:
            try:
                font_bytes = self.document.extract_font(
                    xref
                )[3]
                self.embedded_fonts[xref] = (
                    TTFont(BytesIO(font_bytes))
                    if font_bytes
                    else None
                )
            except Exception:
                self.embedded_fonts[xref] = None
        return self.embedded_fonts[xref]
    def get_matching_fonts(self, page, font_name):
        key = (page.number, font_name)
        if key not in self.page_font_cache:
            self.page_font_cache[key] = sorted({
                font[0]
                for font in page.get_fonts(full=True)
                if normalize_font_name(font[3]) == font_name
            })
        return self.page_font_cache[key]
    def compare_glyph(self, xref, font_name, glyph_id):
        key = (xref, font_name, glyph_id)
        if key in self.signature_cache:
            return self.signature_cache[key]
        status = "UNAVAILABLE"
        try:
            embedded = self.get_embedded_font(xref)
            reference = self.get_reference_font(
                font_name
            )
            if embedded is not None:
                embedded_signature = get_glyph_signature(
                    embedded,
                    glyph_id
                )
                reference_signature = get_glyph_signature(
                    reference,
                    glyph_id
                )
                if (
                    embedded_signature is not None
                    and reference_signature is not None
                ):
                    status = (
                        "MATCH"
                        if embedded_signature
                        == reference_signature
                        else "MISMATCH"
                    )
        except Exception:
            status = "UNAVAILABLE"
        self.signature_cache[key] = status
        return status
    def verify_sequence(
        self,
        page,
        font_name,
        glyph_ids
    ):
        xrefs = self.get_matching_fonts(
            page,
            font_name
        )
        if not xrefs:
            return "UNAVAILABLE"
        results = []
        for xref in xrefs:
            statuses = [
                self.compare_glyph(
                    xref,
                    font_name,
                    glyph_id
                )
                for glyph_id in glyph_ids
            ]
            if "MISMATCH" in statuses:
                results.append("MISMATCH")
            elif all(
                status == "MATCH"
                for status in statuses
            ):
                results.append("MATCH")
            else:
                results.append("UNAVAILABLE")
        if all(
            status == "MATCH"
            for status in results
        ):
            return "VERIFIED"
        if "MISMATCH" in results:
            return "MISMATCH"
        if "MATCH" in results:
            return "PARTIALLY_VERIFIED"
        return "UNAVAILABLE"
    def close(self):
        for font in self.reference_fonts.values():
            font.close()
        for font in self.embedded_fonts.values():
            if font is not None:
                font.close()
