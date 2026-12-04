"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.file_utils import load_json, save_json, sha256_file
from gazette_poc.common.config import get_config
from gazette_poc.common.logging_config import debug as _debug
import json
import re
import time
import unicodedata
from collections import Counter
VERSION = "1.0"
NUMBER_PATTERN = re.compile(
    r"\d+(?:[.,/:\-]\d+)*%?"
)


def read_text(path):
    return path.read_text(
        encoding="utf-8-sig"
    )


def normalize_text(text):
    text = unicodedata.normalize(
        "NFC",
        text
    )
    # Ignore formatting differences caused
    # by repeated spaces and line breaks.
    text = re.sub(
        r"\s+",
        " ",
        text
    ).strip()
    return text


def edit_distance(reference, hypothesis):
    # Memory-efficient dynamic programming.
    # Uses O(min(m, n)) memory.
    if len(reference) < len(hypothesis):
        reference, hypothesis = (
            hypothesis,
            reference
        )
    if not hypothesis:
        return len(reference)
    previous = list(
        range(len(hypothesis) + 1)
    )
    for i, reference_item in enumerate(
        reference,
        start=1
    ):
        current = [i]
        for j, hypothesis_item in enumerate(
            hypothesis,
            start=1
        ):
            insertion = current[j - 1] + 1
            deletion = previous[j] + 1
            substitution = (
                previous[j - 1]
                + (
                    reference_item
                    != hypothesis_item
                )
            )
            current.append(
                min(
                    insertion,
                    deletion,
                    substitution
                )
            )
        previous = current
    return previous[-1]


def character_metrics(reference, hypothesis):
    distance = edit_distance(
        reference,
        hypothesis
    )
    reference_length = len(reference)
    if not reference_length:
        raise ValueError(
            "Reference text cannot be empty."
        )
    cer = distance / reference_length
    return {
        "reference_characters":
            reference_length,
        "hypothesis_characters":
            len(hypothesis),
        "edit_distance": distance,
        "cer": round(cer, 8),
        "cer_percentage":
            round(cer * 100, 4),
        "character_accuracy_percentage":
            round(
                max(0, 1 - cer) * 100,
                4
            ),
        "target_met":
            cer <= get_config().threshold("benchmarking/accuracy_benchmark", "TARGET_CER")
    }


def word_metrics(reference, hypothesis):
    reference_words = reference.split()
    hypothesis_words = hypothesis.split()
    if not reference_words:
        raise ValueError(
            "Reference word list is empty."
        )
    distance = edit_distance(
        reference_words,
        hypothesis_words
    )
    wer = (
        distance / len(reference_words)
    )
    return {
        "reference_words":
            len(reference_words),
        "hypothesis_words":
            len(hypothesis_words),
        "edit_distance": distance,
        "wer": round(wer, 8),
        "wer_percentage":
            round(wer * 100, 4)
    }


def inspect_numeric_tokens(
    reference,
    hypothesis
):
    reference_tokens = NUMBER_PATTERN.findall(
        reference
    )
    hypothesis_tokens = NUMBER_PATTERN.findall(
        hypothesis
    )
    reference_counts = Counter(
        reference_tokens
    )
    hypothesis_counts = Counter(
        hypothesis_tokens
    )
    missing = (
        reference_counts
        - hypothesis_counts
    )
    unexpected = (
        hypothesis_counts
        - reference_counts
    )
    matched = sum(
        (
            reference_counts
            & hypothesis_counts
        ).values()
    )
    recall = (
        matched / len(reference_tokens) * 100
        if reference_tokens
        else None
    )
    return {
        "reference_numeric_tokens":
            len(reference_tokens),
        "hypothesis_numeric_tokens":
            len(hypothesis_tokens),
        "matched_numeric_tokens": matched,
        "missing_numeric_tokens":
            dict(missing),
        "unexpected_numeric_tokens":
            dict(unexpected),
        "numeric_token_recall_percentage": (
            round(recall, 4)
            if recall is not None
            else None
        ),
        "numeric_multiset_matches": (
            reference_counts
            == hypothesis_counts
        ),
        "numeric_sequence_matches": (
            reference_tokens
            == hypothesis_tokens
        ),
        "review_required": (
            reference_tokens
            != hypothesis_tokens
        )
    }


def validate_ground_truth(sample_directory):
    metadata_path = (
        sample_directory / "ground_truth.json"
    )
    truth_path = (
        sample_directory / "ground_truth.txt"
    )
    image_path = (
        sample_directory / "reference.png"
    )
    if not all(
        path.exists()
        for path in (
            metadata_path,
            truth_path,
            image_path
        )
    ):
        return False, "GROUND_TRUTH_MISSING"
    metadata = load_json(metadata_path)
    if metadata.get("status") != "VERIFIED":
        return False, "GROUND_TRUTH_NOT_VERIFIED"
    if metadata.get("scope") != (
        "FULL_VISIBLE_PAGE"
    ):
        return False, "REFERENCE_SCOPE_MISMATCH"
    if metadata.get(
        "ground_truth_sha256"
    ) != sha256_file(truth_path):
        return False, "GROUND_TRUTH_CHANGED"
    if metadata.get(
        "reference_image_sha256"
    ) != sha256_file(image_path):
        return False, "REFERENCE_IMAGE_CHANGED"
    if not normalize_text(
        read_text(truth_path)
    ):
        return False, "EMPTY_GROUND_TRUTH"
    return True, "VERIFIED"


def evaluate_method(
    reference,
    hypothesis,
    method
):
    start = time.perf_counter()
    normalized_reference = normalize_text(
        reference
    )
    normalized_hypothesis = normalize_text(
        hypothesis
    )
    raw_metrics = character_metrics(
        reference,
        hypothesis
    )
    normalized_metrics = character_metrics(
        normalized_reference,
        normalized_hypothesis
    )
    words = word_metrics(
        normalized_reference,
        normalized_hypothesis
    )
    numeric = inspect_numeric_tokens(
        normalized_reference,
        normalized_hypothesis
    )
    return {
        "method": method,
        "raw_character_metrics":
            raw_metrics,
        "normalized_character_metrics":
            normalized_metrics,
        "word_metrics": words,
        "numeric_metrics": numeric,
        "replacement_character_count":
            hypothesis.count("\ufffd"),
        "evaluation_seconds":
            round(
                time.perf_counter() - start,
                6
            )
    }


def compare_methods(direct, enhanced):
    direct_chars = direct[
        "normalized_character_metrics"
    ]
    enhanced_chars = enhanced[
        "normalized_character_metrics"
    ]
    reference_length = direct_chars[
        "reference_characters"
    ]
    direct_cer = (
        direct_chars["edit_distance"]
        / reference_length
    )
    enhanced_cer = (
        enhanced_chars["edit_distance"]
        / reference_length
    )
    direct_wer = (
        direct["word_metrics"]["edit_distance"]
        / direct["word_metrics"]["reference_words"]
    )
    enhanced_wer = (
        enhanced["word_metrics"]["edit_distance"]
        / enhanced["word_metrics"]["reference_words"]
    )
    relative_reduction = (
        (direct_cer - enhanced_cer)
        / direct_cer
        * 100
        if direct_cer > 0
        else None
    )
    return {
        "cer_improvement_percentage_points":
            round(
                (direct_cer - enhanced_cer)
                * 100,
                4
            ),
        "relative_character_error_reduction": (
            round(relative_reduction, 4)
            if relative_reduction is not None
            else None
        ),
        "wer_improvement_percentage_points":
            round(
                (direct_wer - enhanced_wer)
                * 100,
                4
            ),
        "enhanced_cer_target_met":
            enhanced_cer <= get_config().threshold("benchmarking/accuracy_benchmark", "TARGET_CER"),
        "enhanced_better_than_direct":
            enhanced_cer < direct_cer,
        "numeric_review_required":
            enhanced["numeric_metrics"][
                "review_required"
            ],
        "ocr_avoidance_status":
            "NOT_YET_EVALUATED"
    }


def evaluate_sample(
    sample_directory,
    sample
):
    valid, reason = validate_ground_truth(
        sample_directory
    )
    if not valid:
        return {
            "sample_id": sample["sample_id"],
            "page_number": sample["page_number"],
            "status": "SKIPPED",
            "reason": reason
        }
    reference = read_text(
        sample_directory / "ground_truth.txt"
    )
    direct_text = read_text(
        sample_directory / "direct.txt"
    )
    enhanced_text = read_text(
        sample_directory / "enhanced.txt"
    )
    direct = evaluate_method(
        reference,
        direct_text,
        "DIRECT_EXTRACTION"
    )
    enhanced = evaluate_method(
        reference,
        enhanced_text,
        "ENHANCED_EXTRACTION"
    )
    methods = {
        "direct": direct,
        "enhanced": enhanced
    }
    # OCR is optional until Step 27.
    ocr_path = (
        sample_directory / "ocr.txt"
    )
    if ocr_path.exists():
        methods["ocr"] = evaluate_method(
            reference,
            read_text(ocr_path),
            "OCR_EXTRACTION"
        )
    comparison = compare_methods(
        direct,
        enhanced
    )
    return {
        "sample_id": sample["sample_id"],
        "page_number": sample["page_number"],
        "category": sample["category"],
        "status": "EVALUATED",
        "methods": methods,
        "comparison": comparison
    }


def aggregate_method(results, method):
    available = [
        result["methods"][method]
        for result in results
        if (
            result["status"] == "EVALUATED"
            and method in result["methods"]
        )
    ]
    if not available:
        return None
    character_errors = sum(
        result[
            "normalized_character_metrics"
        ]["edit_distance"]
        for result in available
    )
    reference_characters = sum(
        result[
            "normalized_character_metrics"
        ]["reference_characters"]
        for result in available
    )
    word_errors = sum(
        result["word_metrics"]["edit_distance"]
        for result in available
    )
    reference_words = sum(
        result["word_metrics"]["reference_words"]
        for result in available
    )
    cer = (
        character_errors
        / reference_characters
    )
    wer = (
        word_errors
        / reference_words
    )
    return {
        "evaluated_samples":
            len(available),
        "reference_characters":
            reference_characters,
        "character_errors":
            character_errors,
        "weighted_cer_percentage":
            round(cer * 100, 4),
        "character_accuracy_percentage":
            round(
                max(0, 1 - cer) * 100,
                4
            ),
        "reference_words":
            reference_words,
        "word_errors":
            word_errors,
        "weighted_wer_percentage":
            round(wer * 100, 4),
        "samples_meeting_cer_target": sum(
            result[
                "normalized_character_metrics"
            ]["target_met"]
            for result in available
        ),
        "samples_requiring_numeric_review": sum(
            result["numeric_metrics"][
                "review_required"
            ]
            for result in available
        )
    }


def process_document(manifest_path):
    manifest = load_json(manifest_path)
    document_id = manifest["document_id"]
    _debug('\nDOCUMENT:', document_id)
    results = []
    for sample in manifest["samples"]:
        sample_directory = (
            manifest_path.parent
            / sample["sample_id"]
        )
        result = evaluate_sample(
            sample_directory,
            sample
        )
        results.append(result)
        _debug('\nSAMPLE:', sample['sample_id'])
        if result["status"] == "SKIPPED":
            _debug('Skipped:', result['reason'])
            continue
        for method, metrics in result[
            "methods"
        ].items():
            _debug('\nMETHOD:', method.upper())
            _debug(json.dumps({'cer_percentage': metrics['normalized_character_metrics']['cer_percentage'], 'character_accuracy_percentage': metrics['normalized_character_metrics']['character_accuracy_percentage'], 'wer_percentage': metrics['word_metrics']['wer_percentage'], 'numeric_review_required': metrics['numeric_metrics']['review_required']}, indent=4))
        _debug('\nCOMPARISON')
        _debug(json.dumps(result['comparison'], indent=4))
    evaluated = sum(
        result["status"] == "EVALUATED"
        for result in results
    )
    skipped = len(results) - evaluated
    summary = {
        "total_samples": len(results),
        "evaluated_samples": evaluated,
        "skipped_samples": skipped,
        "direct": aggregate_method(
            results,
            "direct"
        ),
        "enhanced": aggregate_method(
            results,
            "enhanced"
        ),
        "ocr": aggregate_method(
            results,
            "ocr"
        )
    }
    if evaluated == 0:
        status = "WAITING_FOR_GROUND_TRUTH"
    elif skipped:
        status = "PARTIALLY_EVALUATED"
    else:
        status = "BENCHMARK_COMPLETED"
    report = {
        "document_id": document_id,
        "benchmark_version": VERSION,
        "status": status,
        "target_cer_percentage":
            get_config().threshold("benchmarking/accuracy_benchmark", "TARGET_CER") * 100,
        "summary": summary,
        "samples": results,
        "limitations": [
            "CER uses Unicode code points, "
            "not Sinhala grapheme clusters.",
            "WER uses whitespace-delimited words.",
            "Normalized metrics collapse whitespace "
            "and apply NFC normalization.",
            "Numeric token matching does not "
            "verify semantic correctness.",
            "Character accuracy is defined as "
            "max(0, 1 - CER).",
            "Initial samples do not represent "
            "all Gazette document layouts.",
            "OCR avoidance has not been measured."
        ]
    }
    output_file = (
        (get_config().data_dir / "benchmarks" / "accuracy") / f"{document_id}.json"
    )
    save_json(
        output_file,
        report
    )
    _debug('\nDOCUMENT SUMMARY')
    _debug(json.dumps(summary, indent=4))
    _debug('\nStatus:', status)
    _debug('Report saved:', output_file)
