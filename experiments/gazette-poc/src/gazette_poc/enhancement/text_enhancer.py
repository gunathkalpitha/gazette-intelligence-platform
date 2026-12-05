"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""

from gazette_poc.common.text_utils import normalize_font_name
from gazette_poc.common.logging_config import debug as _debug

import json

from copy import deepcopy
from collections import Counter


def count_unknown_characters(text):

    return text.count("\ufffd")


class UnifiedTextEnhancer:

    def __init__(self, legacy_converter):

        self.legacy_converter = legacy_converter

        self.legacy_fonts = (
            legacy_converter.supported_fonts
        )

    # =====================================================
    # Process individual text span
    # =====================================================

    def enhance_span(self, source_span):

        span = deepcopy(source_span)

        font_name = normalize_font_name(
            span["font"]
        )

        raw_text = span["raw_text"]

        previous_text = span["enhanced_text"]

        statistics = Counter()

        statistics["total_spans"] = 1

        statistics["input_characters"] = len(
            raw_text
        )

        statistics["unknown_before"] = (
            count_unknown_characters(raw_text)
        )

        span["previous_enhanced_text"] = (
            previous_text
        )

        span["legacy_conversion"] = None

        # -------------------------------------------------
        # Route legacy Sinhala fonts
        # -------------------------------------------------

        if font_name in self.legacy_fonts:

            result = self.legacy_converter.convert(
                raw_text
            )

            span["enhanced_text"] = (
                result["converted"]
            )

            span["enhancement_method"] = (
                "LEGACY_FM_CONVERSION"
            )

            span["legacy_conversion"] = result

            span["status"] = result["status"]

            statistics["legacy_spans"] += 1

            statistics["legacy_input_characters"] += (
                result["statistics"]["input_characters"]
            )

            statistics["legacy_mapped_characters"] += (
                result["statistics"]["mapped_characters"]
            )

            statistics["legacy_preserved_characters"] += (
                result["statistics"]["preserved_characters"]
            )

            statistics["legacy_unsupported_characters"] += (
                result["statistics"]["unsupported_characters"]
            )

            statistics["legacy_correction_events"] += (
                result["statistics"]["correction_events"]
            )

            statistics["legacy_vowel_compositions"] += (
                result["statistics"]["vowel_compositions"]
            )

            if result["status"] == "CONVERTED":

                statistics["legacy_converted_spans"] += 1

            else:

                statistics["legacy_partial_spans"] += 1

            # Preserve existing correction history.

            corrections = span.setdefault(
                "corrections",
                []
            )

            for correction in result["corrections"]:

                corrections.append({
                    **correction,
                    "engine": "LEGACY_FM",
                    "font": font_name,
                    "span_bbox": span["bbox"]
                })

        # -------------------------------------------------
        # Preserve Unicode reconstruction
        # -------------------------------------------------

        elif font_name in {
            "IskoolaPota",
            "IskoolaPota-Bold"
        }:

            span["enhancement_method"] = (
                "UNICODE_GLYPH_RECONSTRUCTION"
            )

            statistics["unicode_spans"] += 1

            statistics["unicode_correction_events"] += (
                len(span.get("corrections", []))
            )

        # -------------------------------------------------
        # Preserve other fonts
        # -------------------------------------------------

        else:

            span["enhancement_method"] = (
                "PRESERVED"
            )

            statistics["preserved_spans"] += 1

        # -------------------------------------------------
        # Final span statistics
        # -------------------------------------------------

        final_text = span["enhanced_text"]

        statistics["output_characters"] = len(
            final_text
        )

        statistics["unknown_after"] = (
            count_unknown_characters(final_text)
        )

        if raw_text != final_text:

            statistics["modified_spans"] += 1

        if previous_text != final_text:

            statistics["integration_modified_spans"] += 1

        return span, statistics

    # =====================================================
    # Process individual page
    # =====================================================

    def enhance_page(self, source_page):

        page_number = source_page["page_number"]

        page_statistics = Counter()

        enhanced_spans = []

        raw_text_parts = []

        enhanced_text_parts = []

        _debug('\n' + '-' * 60)

        _debug('PAGE:', page_number)

        for source_span in source_page["spans"]:

            span, statistics = self.enhance_span(
                source_span
            )

            enhanced_spans.append(span)

            page_statistics.update(statistics)

            raw_text_parts.append(
                span["raw_text"]
            )

            enhanced_text_parts.append(
                span["enhanced_text"]
            )

            if span["legacy_conversion"] is not None:

                _debug('\nLEGACY SPAN')

                _debug('Font:', span['font'])

                _debug('Original:', repr(span['raw_text']))

                _debug('Enhanced:', span['enhanced_text'])

                _debug('Status:', span['status'])

        raw_text = "\n".join(raw_text_parts)

        enhanced_text = "\n".join(
            enhanced_text_parts
        )

        page_result = deepcopy(source_page)

        # -------------------------------------------------
        # Preserve original Unicode enhancement statistics.
        #
        # unicode_enhancer.enhance_page() returns these
        # metrics under "statistics", not "summary".
        #
        # Direct access prevents silent loss of evidence.
        # -------------------------------------------------

        page_result["unicode_summary"] = deepcopy(
            source_page["statistics"]
        )

        page_result["spans"] = enhanced_spans

        page_result["raw_text"] = raw_text

        page_result["enhanced_text"] = enhanced_text

        page_result["summary"] = (
            self.build_summary(page_statistics)
        )

        _debug('\nPAGE SUMMARY')

        _debug(
            json.dumps(
                page_result['summary'],
                ensure_ascii=False,
                indent=4
            )
        )

        return page_result, page_statistics

    # =====================================================
    # Build enhancement summary
    # =====================================================

    def build_summary(self, statistics):

        summary = dict(statistics)

        required_keys = [
            "total_spans",
            "unicode_spans",
            "legacy_spans",
            "preserved_spans",
            "modified_spans",
            "integration_modified_spans",
            "input_characters",
            "output_characters",
            "unknown_before",
            "unknown_after",
            "unicode_correction_events",
            "legacy_input_characters",
            "legacy_mapped_characters",
            "legacy_preserved_characters",
            "legacy_unsupported_characters",
            "legacy_correction_events",
            "legacy_vowel_compositions",
            "legacy_converted_spans",
            "legacy_partial_spans"
        ]

        for key in required_keys:

            summary.setdefault(key, 0)

        unknown_before = statistics["unknown_before"]

        unknown_after = statistics["unknown_after"]

        recovered = unknown_before - unknown_after

        summary["unknown_recovered"] = recovered

        summary["unknown_recovery_rate"] = (
            recovered / unknown_before * 100
            if unknown_before else None
        )

        legacy_total = statistics[
            "legacy_input_characters"
        ]

        legacy_supported = (
            statistics["legacy_mapped_characters"]
            + statistics["legacy_preserved_characters"]
        )

        summary["legacy_coverage_rate"] = (
            legacy_supported / legacy_total * 100
            if legacy_total else None
        )

        summary["total_correction_events"] = (
            statistics["unicode_correction_events"]
            + statistics["legacy_correction_events"]
        )

        return summary