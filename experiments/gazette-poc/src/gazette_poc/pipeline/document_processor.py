"""Preserve validated algorithms while keeping normal stage handoffs in memory."""

from collections import Counter
from importlib.metadata import version
import hashlib
import json
from pathlib import Path
import time

import pymupdf

from gazette_poc.common.config import Config, using_config

from gazette_poc.common.file_utils import (
    document_path,
    load_json,
    save_json,
    sha256_file,
)

from gazette_poc.common.models import (
    DocumentResult,
    LIMITATIONS,
    SCHEMA_VERSION,
)

from gazette_poc.enhancement import unicode_enhancer

from gazette_poc.enhancement.font_verifier import FontVerifier

from gazette_poc.enhancement.sequence_mapper import (
    load_sequence_mappings,
)

from gazette_poc.enhancement.legacy_converter import (
    LegacySinhalaConverter,
    run_reference_tests,
)

from gazette_poc.enhancement.text_enhancer import (
    UnifiedTextEnhancer,
)

from gazette_poc.extraction.pdf_inspector import inspect_page

from gazette_poc.extraction.text_extractor import extract_page

from gazette_poc.extraction.quality_checker import (
    evaluate_processing_quality,
    aggregate_structural_quality,
)

from gazette_poc.layout import (
    inspection,
    spatial_aligner,
    line_fragmenter,
    line_reconstructor,
)

from gazette_poc.layout.column_detector import classify

from gazette_poc.layout.reading_order import resolve

from gazette_poc.layout.paragraph_reconstructor import reconstruct

from gazette_poc.layout.header_inspection import (
    inspect as inspect_header,
)

from gazette_poc.layout.text_views import build_page

from gazette_poc.validation.layout_validator import (
    validate_document,
)


class DocumentProcessor:

    def __init__(self, config=None):

        self.config = config or Config()

        self.databases = None

        self.legacy_converter = None

        self.prepared_fingerprint = None

        self.last_cached = False

    def resource_fingerprint(self):

        config = self.config

        resources = [
            config.resource_dir
            / "sequence_mappings"
            / f"{stem}_sequences.json"
            for stem in ("iskpota", "iskpotab")
        ]

        resources.append(
            config.resource_dir
            / "legacy_mappings"
            / "fm_sinhala_mapping.json"
        )

        fonts = [
            config.font_dir / f"{stem}.ttf"
            for stem in ("iskpota", "iskpotab")
        ]

        missing = [
            str(path)
            for path in resources + fonts
            if not path.is_file()
        ]

        if missing:

            raise FileNotFoundError(
                "Required mappings/fonts unavailable. "
                "Configure GAZETTE_RESOURCE_DIR and "
                "GAZETTE_FONT_DIR. Missing: "
                + ", ".join(missing)
            )

        hashes = {
            str(path): sha256_file(path)
            for path in resources + fonts
        }

        # Verify reference font fingerprints.

        for mapping, font in zip(resources[:2], fonts):

            expected = load_json(mapping)[
                "font_metadata"
            ]["sha256"]

            if hashes[str(font)] != expected:

                raise RuntimeError(
                    f"Reference font has changed: {font.name}. "
                    "Regenerate sequence mappings."
                )

        return hashes

    def prepare(self, fingerprint):

        if self.prepared_fingerprint == fingerprint:

            return

        self.databases = load_sequence_mappings()

        self.legacy_converter = LegacySinhalaConverter(
            self.config.resource_dir
            / "legacy_mappings"
            / "fm_sinhala_mapping.json"
        )

        reference_results = run_reference_tests(
            self.legacy_converter
        )

        if reference_results["summary"]["failed"]:

            raise RuntimeError(
                "Legacy reference conversion tests failed"
            )

        self.prepared_fingerprint = fingerprint

    def input_fingerprint(
        self,
        document_id,
        resources,
        metadata
    ):

        package = Path(__file__).resolve().parents[1]

        sources = {
            str(path.relative_to(package)): sha256_file(path)
            for path in package.rglob("*.py")
        }

        payload = {
            "document": document_id,

            "resources": resources,

            "config": self.config.serializable(),

            "sources": sources,

            "metadata": metadata,

            "engines": {
                name: version(name)
                for name in (
                    "pymupdf",
                    "fonttools",
                    "pydantic",
                )
            },
        }

        return hashlib.sha256(
            json.dumps(
                payload,
                sort_keys=True
            ).encode("utf-8")
        ).hexdigest()

    def publication_metadata(self, document_id):

        path = (
            self.config.data_dir
            / "metadata"
            / f"{document_id}.json"
        )

        # Do not invent publication metadata for existing PDFs.

        return (
            load_json(path).get("sources", [])
            if path.exists()
            else []
        )

    def process(self, document_id, force=False):

        with using_config(self.config):

            return self._process(document_id, force)

    def _process(self, document_id, force):

        started = time.perf_counter()

        config = self.config

        pdf_path = document_path(
            config,
            document_id
        )

        resources = self.resource_fingerprint()

        metadata = self.publication_metadata(
            document_id
        )

        fingerprint = self.input_fingerprint(
            document_id,
            resources,
            metadata
        )

        output = (
            config.data_dir
            / "processed"
            / f"{document_id}.json"
        )

        self.last_cached = False

        # Return cached results when inputs are unchanged.

        if output.exists() and not force:

            cached = load_json(output)

            if cached.get("input_fingerprint") == fingerprint:

                DocumentResult.model_validate(cached)

                self.last_cached = True

                return cached

        # Prepare enhancement resources.

        self.prepare(resources)

        enhancer = UnifiedTextEnhancer(
            self.legacy_converter
        )

        unicode_enhancer.DEBUG_STATS.clear()

        pages = []

        metrics = {
            name: Counter()
            for name in (
                "inspection",
                "alignment",
                "fragmentation",
                "lines",
                "enhancement",
            )
        }

        with pymupdf.open(pdf_path) as document:

            total_pages = document.page_count

            selected = config.page_numbers(
                total_pages
            )

            verifier = FontVerifier(document)

            try:

                for number in selected:

                    source_page = document[number - 1]

                    # -----------------------------------------
                    # Stage 1: Direct PDF text extraction
                    # -----------------------------------------

                    direct = extract_page(source_page)

                    # -----------------------------------------
                    # Stage 2: Unicode glyph reconstruction
                    # -----------------------------------------

                    unicode_page = unicode_enhancer.enhance_page(
                        source_page,
                        self.databases,
                        verifier
                    )

                    # -----------------------------------------
                    # Stage 3: Unified and legacy enhancement
                    # -----------------------------------------

                    unified, enhancement_metrics = (
                        enhancer.enhance_page(unicode_page)
                    )

                    # -----------------------------------------
                    # Stage 4: Layout inspection
                    # -----------------------------------------

                    inspected = inspection.inspect_page(
                        source_page,
                        unified
                    )

                    # -----------------------------------------
                    # Stage 5: Spatial text alignment
                    # -----------------------------------------

                    aligned, alignment_metrics = (
                        spatial_aligner.align_page(inspected)
                    )

                    if aligned["summary"]["failed_spans"]:

                        raise RuntimeError(
                            f"Page {number}: spatial alignment "
                            "failed; original source is preserved"
                        )

                    # -----------------------------------------
                    # Stage 6: Line fragmentation
                    # -----------------------------------------

                    fragments, fragmentation_metrics = (
                        line_fragmenter.fragment_page(aligned)
                    )

                    if fragments["summary"]["failed_spans"]:

                        raise RuntimeError(
                            f"Page {number}: fragmentation failed"
                        )

                    # -----------------------------------------
                    # Stage 7: Line reconstruction
                    # -----------------------------------------

                    reconstructed, line_metrics = (
                        line_reconstructor.reconstruct_page(
                            fragments
                        )
                    )

                    if not reconstructed["validation"]["valid"]:

                        raise RuntimeError(
                            f"Page {number}: line reconstruction "
                            "validation failed"
                        )

                    # -----------------------------------------
                    # Stage 8: Column and reading order
                    # -----------------------------------------

                    ordered = resolve(
                        classify(reconstructed)
                    )

                    # -----------------------------------------
                    # Stage 9: Header inspection
                    # -----------------------------------------

                    bottom = (
                        ordered.get("layout", {}).get("body_top")
                        or source_page.rect.height * 0.35
                    )

                    header = inspect_header(
                        source_page,
                        bottom
                    )

                    header["enhanced_header_lines"] = [
                        {
                            "line_id": line["line_id"],
                            "text": line["enhanced_text"],
                            "bbox": line["bbox"],
                            "fonts": line["fonts"],
                        }
                        for line in ordered["lines"]
                        if line["bbox"][1] < bottom
                    ]

                    # -----------------------------------------
                    # Stage 10: Paragraph reconstruction
                    # -----------------------------------------

                    paragraph_page = reconstruct(ordered)

                    result = build_page(
                        paragraph_page,
                        {"pages": [header]}
                    )

                    # -----------------------------------------
                    # Stage 11: Processing quality evaluation
                    # -----------------------------------------

                    processing_quality = (
                        evaluate_processing_quality(
                            raw_text=direct["text"],
                            enhanced_text=unified["enhanced_text"],
                            final_text=result["full_text"]
                        )
                    )

                    raw_quality = processing_quality["raw"]

                    # -----------------------------------------
                    # Stage 12: Font compatibility evidence
                    # -----------------------------------------

                    compatibility = Counter(
                        correction["compatibility"]
                        for span in unified["spans"]
                        for correction in span["corrections"]
                        if "compatibility" in correction
                    )

                    processing_quality["assessment"][
                        "font_mapping_evidence"
                    ] = {
                        "correction_counts": dict(compatibility),

                        "partial_compatibility_is_provisional": True,
                    }

                    # -----------------------------------------
                    # Stage 13: Build final page result
                    # -----------------------------------------

                    result.update(

                        page_id=f"{document_id}:page:{number}",

                        original_extracted_text=direct["text"],

                        enhanced_text=unified["enhanced_text"],

                        direct_extraction=direct,

                        inspection=inspect_page(source_page),

                        quality_metrics={

                            # Preserve original raw quality fields.

                            "metrics": raw_quality["metrics"],

                            "status": raw_quality["status"],

                            "reasons": raw_quality["reasons"],

                            "ocr_performed": False,

                            # Combined quality evaluation.

                            "processing_quality": processing_quality,
                        },

                        enhancement=unified,

                        source_spans=inspected["spans"],

                        font_compatibility={

                            "correction_counts": dict(compatibility),

                            "partial_compatibility_is_provisional": True,
                        },

                        stage_validation={

                            "alignment": aligned["summary"],

                            "fragmentation": fragments["summary"],

                            "lines": reconstructed["validation"],
                        },
                    )

                    pages.append(result)

                    # -----------------------------------------
                    # Collect document-level stage metrics
                    # -----------------------------------------

                    for stage, values in (
                        ("inspection", inspected["summary"]),
                        ("alignment", alignment_metrics),
                        ("fragmentation", fragmentation_metrics),
                        ("lines", line_metrics),
                        ("enhancement", enhancement_metrics),
                    ):

                        metrics[stage].update(
                            {
                                key: value
                                for key, value in values.items()
                                if isinstance(value, int)
                                and not isinstance(value, bool)
                            }
                        )

                    # -----------------------------------------
                    # Optional debugging outputs
                    # -----------------------------------------

                    if config.debug:

                        debug_dir = (
                            config.data_dir
                            / "diagnostics"
                            / document_id
                        )

                        for stage, payload in (
                            ("unicode", unicode_page),
                            ("unified", unified),
                            ("inspection", inspected),
                            ("alignment", aligned),
                            ("fragments", fragments),
                            ("paragraphs", paragraph_page),
                        ):

                            save_json(
                                debug_dir
                                / f"page_{number}_{stage}.json",
                                payload
                            )

                    if config.diagnostic_images:

                        image = (
                            config.data_dir
                            / "diagnostics"
                            / document_id
                            / f"page_{number}_layout.png"
                        )

                        image.parent.mkdir(
                            parents=True,
                            exist_ok=True
                        )

                        inspection.render_layout_debug(
                            document,
                            number - 1,
                            inspected,
                            image
                        )

            finally:

                verifier.close()

        # ---------------------------------------------
        # Build document-level report
        # ---------------------------------------------

        complete = len(pages) == total_pages

        report = {

            "schema_version": SCHEMA_VERSION,

            "document_id": document_id,

            "publication_metadata": metadata,

            "original_pdf": str(pdf_path.resolve()),

            "document_page_count": total_pages,

            "processed_pages": len(pages),

            "processing_status": (
                "COMPLETE" if complete else "PARTIAL"
            ),

            "complete_document": complete,

            "status": "LAYOUT_RECONSTRUCTED",

            "text_accuracy_status": (
                "NOT_INDEPENDENTLY_MEASURED"
            ),

            "processing_configuration": config.serializable(),

            "input_fingerprint": fingerprint,

            "summary": {

                "document_page_count": total_pages,

                "processed_pages": len(pages),

                "total_lines": sum(
                    len(page["lines"])
                    for page in pages
                ),

                "total_paragraphs": sum(
                    len(page["paragraphs"])
                    for page in pages
                ),

                "stages": {
                    key: dict(value)
                    for key, value in metrics.items()
                },

                "source_coverage": spatial_aligner.build_summary(
                    metrics["alignment"]
                ),
            },

            "pages": pages,

            "candidate_selection_diagnostics": dict(
                unicode_enhancer.DEBUG_STATS
            ),

            "review_required": True,

            "unresolved_issues": list(LIMITATIONS),
        }

        if not metadata:

            report["unresolved_issues"].append(
                "Publication metadata unavailable: original "
                "downloader did not save a hash-to-source association."
            )

        # ---------------------------------------------
        # Stage 14: Document layout validation
        # ---------------------------------------------

        validation = validate_document(report)

        report["validation"] = validation

        report["validation_status"] = validation["status"]

        # Match validation results using page numbers.

        validation_by_page = {
            item["page_number"]: item
            for item in validation["pages"]
        }

        # ---------------------------------------------
        # Stage 15: Structural quality aggregation
        # ---------------------------------------------

        for page in pages:

            page_validation = validation_by_page[
                page["page_number"]
            ]

            # Preserve original validation results.

            page["validation"] = page_validation

            processing_quality = page[
                "quality_metrics"
            ]["processing_quality"]

            # Reuse existing structural validation evidence.

            aggregate_structural_quality(
                processing_quality,
                page_validation
            )

        # ---------------------------------------------
        # Processing time
        # ---------------------------------------------

        report["processing_seconds"] = round(
            time.perf_counter() - started,
            6
        )

        # ---------------------------------------------
        # Validate and save document report
        # ---------------------------------------------

        DocumentResult.model_validate(report)

        save_json(output, report)

        # ---------------------------------------------
        # Optional text outputs
        # ---------------------------------------------

        if config.write_text_views:

            for page in pages:

                for label, field in (
                    ("full", "full_text"),
                    ("body", "body_text"),
                    ("non_body", "non_body_text"),
                ):

                    text_path = (
                        output.parent
                        / (
                            f"{document_id}_"
                            f"page_{page['page_number']}_"
                            f"{label}.txt"
                        )
                    )

                    text_path.write_text(
                        page[field],
                        encoding="utf-8"
                    )

        return report