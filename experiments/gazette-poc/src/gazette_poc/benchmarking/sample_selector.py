"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.file_utils import save_json
from gazette_poc.common.config import get_config
from gazette_poc.common.logging_config import debug as _debug
import json
import time
import pymupdf
VERSION = "1.0"


def select_pages(report):
    selected = []
    for page in report["pages"][:get_config().sample_page_limit]:
        page_number = page["page_number"]
        if page_number == 1:
            category = "MIXED_LAYOUT"
        elif page.get(
            "reading_order", {}
        ).get("method") == "HEADER_LEFT_RIGHT_FOOTER":
            category = "TWO_COLUMN"
        else:
            category = "GENERAL_LAYOUT"
        selected.append({
            "page_number": page_number,
            "category": category,
            "review_required": page.get(
                "review_required", True
            ),
            "selection_reason":
                "Initial processed POC sample"
        })
    return selected


def create_sample(
    document,
    layout_page,
    selection,
    output_directory
):
    page_number = selection["page_number"]
    page = document[page_number - 1]
    sample_id = f"page_{page_number:03d}"
    sample_directory = (
        output_directory / sample_id
    )
    sample_directory.mkdir(
        parents=True,
        exist_ok=True
    )
    # -----------------------------------------------------
    # Original visible PDF image
    # -----------------------------------------------------
    image_path = (
        sample_directory / "reference.png"
    )
    page.get_pixmap(
        dpi=get_config().threshold("benchmarking/sample_selector", "RENDER_DPI"),
        alpha=False
    ).save(str(image_path))
    # -----------------------------------------------------
    # Direct extraction baseline
    # -----------------------------------------------------
    start = time.perf_counter()
    direct_text = page.get_text(
        "text",
        sort=True
    )
    direct_seconds = (
        time.perf_counter() - start
    )
    direct_path = (
        sample_directory / "direct.txt"
    )
    direct_path.write_text(
        direct_text,
        encoding="utf-8"
    )
    # -----------------------------------------------------
    # Enhanced extraction
    # -----------------------------------------------------
    enhanced_text = layout_page["full_text"]
    enhanced_path = (
        sample_directory / "enhanced.txt"
    )
    enhanced_path.write_text(
        enhanced_text,
        encoding="utf-8"
    )
    # -----------------------------------------------------
    # Optional body-only extraction
    # -----------------------------------------------------
    body_path = (
        sample_directory / "enhanced_body.txt"
    )
    body_path.write_text(
        layout_page.get("body_text", ""),
        encoding="utf-8"
    )
    return {
        "sample_id": sample_id,
        "page_number": page_number,
        "category": selection["category"],
        "selection_reason":
            selection["selection_reason"],
        "review_required":
            selection["review_required"],
        "image_file":
            f"{sample_id}/reference.png",
        "direct_text_file":
            f"{sample_id}/direct.txt",
        "enhanced_text_file":
            f"{sample_id}/enhanced.txt",
        "enhanced_body_file":
            f"{sample_id}/enhanced_body.txt",
        "direct_character_count":
            len(direct_text),
        "enhanced_character_count":
            len(enhanced_text),
        "direct_extraction_seconds":
            round(direct_seconds, 6),
        "render_dpi": get_config().threshold("benchmarking/sample_selector", "RENDER_DPI"),
        "ground_truth_status": "PENDING"
    }


def process_document(report):
    document_id = report["document_id"]
    pdf_path = (get_config().data_dir / "raw") / f"{document_id}.pdf"
    if not pdf_path.exists():
        raise FileNotFoundError(pdf_path)
    output_directory = (
        get_config().samples_dir / document_id
    )
    selections = select_pages(report)
    page_lookup = {
        page["page_number"]: page
        for page in report["pages"]
    }
    samples = []
    with pymupdf.open(pdf_path) as document:
        for selection in selections:
            page_number = selection["page_number"]
            sample = create_sample(
                document,
                page_lookup[page_number],
                selection,
                output_directory
            )
            samples.append(sample)
            _debug('\nSAMPLE:', sample['sample_id'])
            _debug(json.dumps(sample, ensure_ascii=False, indent=4))
    result = {
        "document_id": document_id,
        "selector_version": VERSION,
        "document_page_count":
            report["summary"]["document_page_count"],
        "sample_count": len(samples),
        "sampling_method":
            "INITIAL_PROCESSED_PAGES",
        "status": "SAMPLES_CREATED",
        "samples": samples,
        "limitations": [
            "Initial samples are not statistically "
            "representative of the complete document.",
            "Ground truth must be independently "
            "transcribed from the reference images."
        ]
    }
    output_file = (
        output_directory / "samples.json"
    )
    save_json(output_file, result)
    _debug('\nReport saved:', output_file)
