"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.text_utils import normalize_text
from gazette_poc.common.logging_config import debug as _debug
import json
from collections import Counter


def is_sinhala_consonant(character):
    return "\u0d9a" <= character <= "\u0dc6"


class LegacySinhalaConverter:
    def __init__(self, mapping_file):
        self.database = json.loads(
            mapping_file.read_text(
                encoding="utf-8"
            )
        )
        self.supported_fonts = set(
            self.database["supported_fonts"]
        )
        self.character_mappings = (
            self.database["character_mappings"]
        )
        self.compound_mappings = (
            self.database["compound_mappings"]
        )
        self.prebase_vowels = (
            self.database["prebase_vowels"]
        )
        self.punctuation_mappings = (
            self.database["punctuation_mappings"]
        )
        self.preserved_characters = set(
            self.database["preserved_characters"]
        )
        self.vowel_compositions = sorted(
            self.database["vowel_compositions"],
            key=lambda rule: len(rule["suffix"]),
            reverse=True
        )
        self.reference_examples = (
            self.database["reference_examples"]
        )
        self.token_mappings = {
            **self.character_mappings,
            **self.compound_mappings,
            **self.punctuation_mappings
        }
        self.tokens = sorted(
            self.token_mappings,
            key=len,
            reverse=True
        )
        self.prefixes = sorted(
            self.prebase_vowels,
            key=len,
            reverse=True
        )
    # =====================================================
    # Find longest matching token
    # =====================================================
    def match_token(self, text, index):
        for token in self.tokens:
            if text.startswith(token, index):
                return {
                    "source": token,
                    "target": self.token_mappings[token],
                    "length": len(token)
                }
        return None
    # =====================================================
    # Identify pre-base vowel prefix
    # =====================================================
    def match_prebase_prefix(self, text, index):
        for prefix in self.prefixes:
            if text.startswith(prefix, index):
                return prefix
        return None
    # =====================================================
    # Reconstruct pre-base vowel sequence
    # =====================================================
    def convert_prebase_sequence(self, text, index):
        prefix = self.match_prebase_prefix(
            text,
            index
        )
        if prefix is None:
            return None
        cursor = index + len(prefix)
        if cursor >= len(text):
            return None
        base = self.match_token(
            text,
            cursor
        )
        if base is None:
            return None
        base_text = base["target"]
        # Only attach vowels to supported consonants.
        if (
            len(base_text) != 1
            or not is_sinhala_consonant(base_text)
        ):
            return None
        cursor += base["length"]
        # Handle supported conjunct components.
        conjunct = ""
        while cursor < len(text):
            component = self.match_token(
                text,
                cursor
            )
            if component is None:
                break
            if component["target"] != "්‍ර":
                break
            conjunct += component["target"]
            cursor += component["length"]
        # Apply longest vowel composition rule.
        for rule in self.vowel_compositions:
            if rule["prefix"] != prefix:
                continue
            suffix = rule["suffix"]
            if not text.startswith(suffix, cursor):
                continue
            end = cursor + len(suffix)
            converted = (
                base_text
                + conjunct
                + rule["unicode"]
            )
            return {
                "source": text[index:end],
                "target": normalize_text(converted),
                "length": end - index,
                "method": "VOWEL_COMPOSITION"
            }
        return None
    # =====================================================
    # Convert one legacy text span
    # =====================================================
    def convert(self, text):
        output = []
        corrections = []
        unsupported = []
        statistics = Counter()
        index = 0
        while index < len(text):
            character = text[index]
            # Preserve numerals and whitespace.
            if character in self.preserved_characters:
                output.append(character)
                statistics["preserved_characters"] += 1
                index += 1
                continue
            # Attempt pre-base vowel reconstruction.
            sequence = self.convert_prebase_sequence(
                text,
                index
            )
            if sequence is not None:
                output.append(sequence["target"])
                corrections.append({
                    "index": index,
                    "original": sequence["source"],
                    "replacement": sequence["target"],
                    "method": sequence["method"]
                })
                statistics["vowel_compositions"] += 1
                statistics["mapped_characters"] += (
                    sequence["length"]
                )
                index += sequence["length"]
                continue
            # Preserve unresolved pre-base vowels.
            # Do not emit incorrectly ordered Unicode.
            prefix = self.match_prebase_prefix(
                text,
                index
            )
            if prefix is not None:
                output.append(prefix)
                unsupported.append({
                    "index": index,
                    "character": prefix,
                    "reason": "UNRESOLVED_PREBASE_VOWEL"
                })
                statistics["unsupported_characters"] += (
                    len(prefix)
                )
                index += len(prefix)
                continue
            # Attempt normal token conversion.
            token = self.match_token(
                text,
                index
            )
            if token is not None:
                output.append(token["target"])
                statistics["mapped_characters"] += (
                    token["length"]
                )
                if token["source"] != token["target"]:
                    corrections.append({
                        "index": index,
                        "original": token["source"],
                        "replacement": token["target"],
                        "method": "TOKEN_MAPPING"
                    })
                index += token["length"]
                continue
            # Preserve unsupported characters.
            output.append(character)
            unsupported.append({
                "index": index,
                "character": character,
                "codepoint": (
                    f"U+{ord(character):04X}"
                ),
                "reason": "MAPPING_NOT_FOUND"
            })
            statistics["unsupported_characters"] += 1
            index += 1
        converted_text = normalize_text(
            "".join(output)
        )
        total = len(text)
        mapped = statistics["mapped_characters"]
        preserved = statistics["preserved_characters"]
        unresolved = statistics["unsupported_characters"]
        return {
            "original": text,
            "converted": converted_text,
            "status": (
                "CONVERTED"
                if unresolved == 0
                else "PARTIALLY_CONVERTED"
            ),
            "statistics": {
                "input_characters": total,
                "output_characters": len(
                    converted_text
                ),
                "mapped_characters": mapped,
                "preserved_characters": preserved,
                "unsupported_characters": unresolved,
                "vowel_compositions": (
                    statistics["vowel_compositions"]
                ),
                "correction_events": len(
                    corrections
                ),
                "coverage_rate": (
                    (mapped + preserved) / total * 100
                    if total else None
                )
            },
            "corrections": corrections,
            "unsupported": unsupported
        }


def run_reference_tests(converter):
    _debug('\n' + '=' * 60)
    _debug('REFERENCE CONVERSION TESTS')
    results = []
    passed = 0
    failed = 0
    for example in converter.reference_examples:
        legacy = example["legacy"]
        expected = normalize_text(
            example["expected"]
        )
        result = converter.convert(legacy)
        actual = result["converted"]
        success = (
            actual == expected
            and result["statistics"][
                "unsupported_characters"
            ] == 0
        )
        if success:
            passed += 1
        else:
            failed += 1
        _debug('\nInput:', repr(legacy))
        _debug('Expected:', expected)
        _debug('Actual:', actual)
        _debug('Status:', 'PASS' if success else 'FAIL')
        results.append({
            "legacy": legacy,
            "expected": expected,
            "actual": actual,
            "passed": success
        })
    total = passed + failed
    summary = {
        "total_tests": total,
        "passed": passed,
        "failed": failed,
        "pass_rate": (
            passed / total * 100
            if total else None
        )
    }
    _debug('\n' + '-' * 60)
    _debug('REFERENCE TEST SUMMARY')
    _debug(json.dumps(summary, indent=4))
    return {
        "summary": summary,
        "results": results
    }
