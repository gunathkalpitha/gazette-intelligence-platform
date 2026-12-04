"""Versioned external schema; stage payloads preserve their validated POC fields."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
SCHEMA_VERSION = "1.0"
LIMITATIONS = [
    "Mixed-layout pages may have unverified reading order.",
    "Paragraph reconstruction may produce unnecessary boundaries.",
    "Extracted PDF text may include content not visible in the rendered document.",
    "Decorative or graphical text may be missing from direct extraction.",
    "Some font compatibility checks are only partially verified.",
    "Legacy Sinhala mappings are provisional, not universal font support.",
    "Sinhala linguistic accuracy has not been independently measured.",
    "OCR avoidance has not been measured; this pipeline performs no OCR.",
    "Initial validation covered only two pages of a 42-page document.",
    "Ground-truth transcription and verification are incomplete.",
    "Section numbering is heuristic and may confuse dates or numeric values.",
]


class PageResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    page_number: int = Field(ge=1)
    page_id: str
    width: float
    height: float
    original_extracted_text: str
    enhanced_text: str
    full_text: str
    body_text: str
    non_body_text: str
    lines: list[dict]
    paragraphs: list[dict]
    source_spans: list[dict]
    enhancement: dict
    inspection: dict
    direct_extraction: dict
    quality_metrics: dict
    font_compatibility: dict
    layout: dict
    reading_order: dict
    stage_validation: dict
    validation: dict
    review_required: bool
    review_reasons: list[str]


class DocumentResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    schema_version: Literal["1.0"]
    document_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    publication_metadata: list[dict]
    original_pdf: str
    document_page_count: int = Field(ge=1)
    processed_pages: int = Field(ge=1)
    processing_status: Literal["COMPLETE", "PARTIAL"]
    complete_document: bool
    processing_seconds: float = Field(ge=0)
    processing_configuration: dict
    input_fingerprint: str
    summary: dict
    pages: list[PageResult]
    validation: dict
    validation_status: str
    text_accuracy_status: Literal["NOT_INDEPENDENTLY_MEASURED"]
    review_required: bool
    unresolved_issues: list[str]
    @model_validator(mode="after")
    def check_completeness(self):
        numbers = [page.page_number for page in self.pages]
        if len(numbers) != self.processed_pages or len(numbers) != len(set(numbers)):
            raise ValueError("Processed page count or uniqueness mismatch")
        if any(n > self.document_page_count for n in numbers):
            raise ValueError("Page number outside source document")
        complete = set(numbers) == set(range(1, self.document_page_count + 1))
        if self.complete_document != complete or self.processing_status != ("COMPLETE" if complete else "PARTIAL"):
            raise ValueError("Partial processing must not be reported as complete")
        return self
