"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.config import UNICODE_FONT_STEMS as FONT_CONFIG, get_config
from gazette_poc.common.logging_config import debug as _debug
from gazette_poc.common.text_utils import normalize_text
import json
import hashlib


def load_sequence_mappings():
    databases = {}
    for font_name, file_name in FONT_CONFIG.items():
        mapping_path = (get_config().resource_dir / "sequence_mappings") / (
            file_name + "_sequences.json"
        )
        reference_path = get_config().font_dir / (
            file_name + ".ttf"
        )
        data = json.loads(
            mapping_path.read_text(encoding="utf-8")
        )
        actual_hash = hashlib.sha256(
            reference_path.read_bytes()
        ).hexdigest()
        expected_hash = data["font_metadata"]["sha256"]
        if actual_hash != expected_hash:
            raise RuntimeError(
                f"Reference font has changed: {font_name}. "
                "Regenerate the sequence mappings."
            )
        mappings = {}
        for mapping in data["mappings"].values():
            sequence = tuple(mapping["glyph_ids"])
            candidates = sorted({
                normalize_text(candidate)
                for candidate in mapping["candidates"]
            })
            if candidates:
                mappings[sequence] = candidates
        max_length = max(
            (len(sequence) for sequence in mappings),
            default=0
        )
        databases[font_name] = {
            "mappings": mappings,
            "max_length": max_length,
            "mapped_glyph_ids": {gid for sequence in mappings for gid in sequence}
        }
        _debug('\nFont:', font_name)
        _debug('Loaded sequences:', len(mappings))
        _debug('Maximum sequence length:', max_length)
        _debug('Reference fingerprint: VERIFIED')
    return databases
