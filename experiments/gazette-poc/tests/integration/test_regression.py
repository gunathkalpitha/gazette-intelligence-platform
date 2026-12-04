"""Compare against independently captured original outputs, not new outputs."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil

import pymupdf
import pytest
from pydantic import ValidationError

from gazette_poc.common.config import Config
from gazette_poc.common.models import DocumentResult
from gazette_poc.pipeline.document_processor import DocumentProcessor

ROOT = Path(__file__).resolve().parents[2]
BASELINE = json.loads((ROOT / "tests/fixtures/regression_baseline.json").read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


@pytest.mark.integration
def test_original_pipeline_regression(tmp_path):
    source_pdf = ROOT / "data" / "raw" / f"{BASELINE['document_id']}.pdf"
    if not source_pdf.exists():
        pytest.skip("Local PDF not available; portable unit tests still run")
    # Isolate generated reports from existing validation evidence and user data.
    (tmp_path / "raw").mkdir()
    shutil.copy2(source_pdf, tmp_path / "raw" / source_pdf.name)
    config = Config(data_dir=tmp_path, pages=(1, 2), debug=True)
    processor = DocumentProcessor(config)
    try:
        processor.resource_fingerprint()
    except FileNotFoundError as error:
        pytest.skip(str(error))
    report = processor.process(BASELINE["document_id"], force=True)
    assert report["processing_status"] == "PARTIAL"
    assert not report["complete_document"]
    assert report["processed_pages"] == 2
    assert report["document_page_count"] == 42
    for i, page in enumerate(report["pages"]):
        assert digest({k: page[k] for k in BASELINE["layout_page_fields"]}) == BASELINE["layout_page_hashes"][i]
        assert digest(page["enhancement"]) == BASELINE["unified_page_hashes"][i]
        unicode_path = config.data_dir / "diagnostics" / BASELINE["document_id"] / f"page_{i + 1}_unicode.json"
        assert digest(json.loads(unicode_path.read_text(encoding="utf-8"))) == BASELINE["unicode_page_hashes"][i]
    validation = {k: v for k, v in report["validation"].items() if k != "validation_seconds"}
    assert digest(validation) == BASELINE["validation_hash"]
    assert report["summary"]["source_coverage"] == BASELINE["alignment_summary"]
    assert not processor.last_cached
    processor.process(BASELINE["document_id"])
    assert processor.last_cached
    with pytest.raises(ValidationError, match="Partial processing"):
        DocumentResult.model_validate({**report, "complete_document": True})
    # A page beyond the former two-page limit keeps its original page identifier.
    third = DocumentProcessor(replace(config, pages=(3,), debug=False)).process(BASELINE["document_id"], force=True)
    assert [p["page_number"] for p in third["pages"]] == [3]
    assert third["processing_status"] == "PARTIAL"


@pytest.mark.integration
def test_complete_synthetic_document(tmp_path):
    config = Config(data_dir=tmp_path, pages=None)
    processor = DocumentProcessor(config)
    try:
        processor.resource_fingerprint()
    except FileNotFoundError as error:
        pytest.skip(str(error))
    with pymupdf.open() as document:
        for i in range(3):
            page = document.new_page()
            page.insert_text((72, 72), f"Test page {i + 1}")
        content = document.tobytes()
    document_id = hashlib.sha256(content).hexdigest()
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / f"{document_id}.pdf").write_bytes(content)
    result = processor.process(document_id)
    assert result["complete_document"]
    assert result["processing_status"] == "COMPLETE"
    assert result["processed_pages"] == 3
    assert result["text_accuracy_status"] == "NOT_INDEPENDENTLY_MEASURED"
