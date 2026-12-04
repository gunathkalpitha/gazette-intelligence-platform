"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.file_utils import load_json, save_json, sha256_file
from gazette_poc.common.logging_config import debug as _debug
import unicodedata
from datetime import datetime, timezone
VERSION = "1.0"


def utc_now():
    return datetime.now(
        timezone.utc
    ).isoformat()
INSTRUCTIONS = """
GAZETTE GROUND TRUTH TRANSCRIPTION

1. Open reference.png.

2. Manually transcribe all visible text into
   ground_truth.txt.

3. Do not copy text from direct.txt or enhanced.txt.

4. Preserve:
   - Sinhala characters
   - Tamil and English characters
   - Dates
   - Numbers
   - Section numbering
   - Punctuation
   - Percentages
   - Legal references
   - Visible headings and page numbers

5. Use the correct human reading order.

6. For two-column pages:
   - Read the full-width header first.
   - Read the left column.
   - Read the right column.
   - Read the footer.

7. Do not include hidden or covered PDF text
   that is not visible in reference.png.

8. Do not silently correct spelling mistakes
   in the original document.

9. Include visible text inside tables,
   decorative headings and notices.

10. If any visible text cannot be read reliably,
    leave the sample unverified until resolved.

11. After completing the transcription,
    independently compare it with reference.png.

12. Run the verification command only after
    completing the manual comparison.

The benchmark will normalize Unicode to NFC
and collapse whitespace for its normalized metrics.

It will not automatically correct Sinhala spelling.
""".strip()


def initialize_sample(sample_directory, sample):
    truth_path = (
        sample_directory / "ground_truth.txt"
    )
    metadata_path = (
        sample_directory / "ground_truth.json"
    )
    instructions_path = (
        sample_directory / "instructions.txt"
    )
    reference_path = (
        sample_directory / "reference.png"
    )
    if not reference_path.exists():
        raise FileNotFoundError(reference_path)
    # Never overwrite an existing transcription.
    if not truth_path.exists():
        truth_path.write_text(
            "",
            encoding="utf-8"
        )
    instructions_path.write_text(
        INSTRUCTIONS,
        encoding="utf-8"
    )
    if not metadata_path.exists():
        metadata = {
            "version": VERSION,
            "sample_id": sample["sample_id"],
            "page_number": sample["page_number"],
            "status": "PENDING",
            "source": "MANUAL_TRANSCRIPTION",
            "scope": "FULL_VISIBLE_PAGE",
            "reference_image_sha256":
                sha256_file(reference_path),
            "ground_truth_sha256": None,
            "verified_by": None,
            "verified_at": None,
            "created_at": utc_now()
        }
        save_json(
            metadata_path,
            metadata
        )
    metadata = load_json(metadata_path)
    _debug('\nSAMPLE:', sample['sample_id'])
    _debug('Ground truth:', truth_path)
    _debug('Status:', metadata['status'])


def verify_sample(sample_directory, reviewer):
    truth_path = (
        sample_directory / "ground_truth.txt"
    )
    metadata_path = (
        sample_directory / "ground_truth.json"
    )
    reference_path = (
        sample_directory / "reference.png"
    )
    if not metadata_path.exists():
        raise RuntimeError(
            "Ground truth has not been initialized."
        )
    if not reviewer.strip():
        raise ValueError(
            "Reviewer name cannot be empty."
        )
    text = truth_path.read_text(
        encoding="utf-8-sig"
    )
    if not text.strip():
        raise ValueError(
            "Ground truth is empty: "
            + str(truth_path)
        )
    if "\ufffd" in text:
        raise ValueError(
            "Replacement characters found "
            "in ground truth."
        )
    metadata = load_json(metadata_path)
    current_image_hash = sha256_file(
        reference_path
    )
    if metadata.get(
        "reference_image_sha256"
    ) != current_image_hash:
        raise RuntimeError(
            "Reference image changed. "
            "Manual review must be restarted."
        )
    normalized = unicodedata.normalize(
        "NFC",
        text
    )
    metadata.update({
        "status": "VERIFIED",
        "verified_by": reviewer,
        "verified_at": utc_now(),
        "ground_truth_sha256":
            sha256_file(truth_path),
        "character_count": len(text),
        "normalized_character_count":
            len(normalized),
        "word_count":
            len(normalized.split()),
        "verification_method":
            "REVIEWER_ATTESTATION",
        "verification_note":
            "Reviewer confirms independent "
            "comparison against reference.png."
    })
    save_json(
        metadata_path,
        metadata
    )
    _debug('\nSAMPLE:', metadata['sample_id'])
    _debug('Status: VERIFIED')
    _debug('Characters:', len(text))
    _debug('Words:', len(normalized.split()))


def inspect_status(sample_directory):
    metadata_path = (
        sample_directory / "ground_truth.json"
    )
    truth_path = (
        sample_directory / "ground_truth.txt"
    )
    reference_path = (
        sample_directory / "reference.png"
    )
    if not metadata_path.exists():
        return "NOT_INITIALIZED"
    metadata = load_json(metadata_path)
    if metadata.get("status") != "VERIFIED":
        return "PENDING"
    if not truth_path.exists():
        return "GROUND_TRUTH_MISSING"
    if not reference_path.exists():
        return "REFERENCE_MISSING"
    if metadata.get(
        "ground_truth_sha256"
    ) != sha256_file(truth_path):
        return "TRANSCRIPTION_CHANGED"
    if metadata.get(
        "reference_image_sha256"
    ) != sha256_file(reference_path):
        return "REFERENCE_CHANGED"
    return "VERIFIED"
