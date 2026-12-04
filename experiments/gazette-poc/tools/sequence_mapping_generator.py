from gazette_poc.common.config import get_config

import json
import time
import hashlib
import unicodedata
import uharfbuzz as hb

from collections import defaultdict, Counter


# =========================================================
# Configuration
# =========================================================

OUTPUT_DIR = get_config().resource_dir / "sequence_mappings"

FONT_DIR = get_config().font_dir

FONT_CONFIG = {
    "IskoolaPota": "iskpota.ttf",
    "IskoolaPota-Bold": "iskpotab.ttf"
}

ZWJ = "\u200d"
HALANT = "\u0dca"


# =========================================================
# Sinhala Unicode character groups
# =========================================================

INDEPENDENT_VOWELS = [
    "අ", "ආ", "ඇ", "ඈ",
    "ඉ", "ඊ", "උ", "ඌ",
    "ඍ", "ඎ", "ඏ", "ඐ",
    "එ", "ඒ", "ඓ",
    "ඔ", "ඕ", "ඖ"
]

CONSONANTS = [
    "ක", "ඛ", "ග", "ඝ", "ඞ", "ඟ",
    "ච", "ඡ", "ජ", "ඣ", "ඤ", "ඥ", "ඦ",
    "ට", "ඨ", "ඩ", "ඪ", "ණ", "ඬ",
    "ත", "ථ", "ද", "ධ", "න", "ඳ",
    "ප", "ඵ", "බ", "භ", "ම", "ඹ",
    "ය", "ර", "ල", "ව",
    "ශ", "ෂ", "ස", "හ", "ළ", "ෆ"
]

VOWEL_SIGNS = [
    "",
    "\u0dcf",  # ා
    "\u0dd0",  # ැ
    "\u0dd1",  # ෑ
    "\u0dd2",  # ි
    "\u0dd3",  # ී
    "\u0dd4",  # ු
    "\u0dd6",  # ූ
    "\u0dd8",  # ෘ
    "\u0dd9",  # ෙ
    "\u0dda",  # ේ
    "\u0ddb",  # ෛ
    "\u0ddc",  # ො
    "\u0ddd",  # ෝ
    "\u0dde",  # ෞ
    "\u0ddf",  # ෟ
    "\u0df2",  # ෲ
    "\u0df3"   # ෳ
]

FINAL_SIGNS = [
    "\u0d82",  # ං
    "\u0d83"   # ඃ
]

COMMON_CONJUNCTS = [
    ("ක", "ෂ"),
    ("ජ", "ඤ"),
    ("ත", "ත"),
    ("ද", "ධ"),
    ("න", "ද"),
    ("න", "ධ"),
    ("න", "ත"),
    ("ස", "ත"),
    ("ස", "ථ"),
    ("ස", "ක"),
    ("ද", "ව"),
    ("ත", "ව")
]


# =========================================================
# Generate Sinhala Unicode candidates
# =========================================================

def generate_candidates():

    candidates = defaultdict(set)

    def add(text, category):

        normalized = unicodedata.normalize(
            "NFC", text
        )

        if normalized:
            candidates[normalized].add(category)

    # Independent vowels

    for vowel in INDEPENDENT_VOWELS:

        add(vowel, "INDEPENDENT_VOWEL")

        for final_sign in FINAL_SIGNS:

            add(
                vowel + final_sign,
                "VOWEL_WITH_FINAL_SIGN"
            )

    # Standalone consonants and vowel combinations

    for consonant in CONSONANTS:

        for vowel_sign in VOWEL_SIGNS:

            text = consonant + vowel_sign

            add(
                text,
                "CONSONANT_WITH_VOWEL"
                if vowel_sign
                else "CONSONANT"
            )

            for final_sign in FINAL_SIGNS:

                add(
                    text + final_sign,
                    "CONSONANT_WITH_FINAL_SIGN"
                )

        # Halant combinations

        add(
            consonant + HALANT,
            "HALANT"
        )

    # Rakaransaya, Yansaya and Repaya

    for consonant in CONSONANTS:

        rakaransaya = (
            consonant + HALANT + ZWJ + "ර"
        )

        yansaya = (
            consonant + HALANT + ZWJ + "ය"
        )

        repaya = (
            "ර" + HALANT + ZWJ + consonant
        )

        for vowel_sign in VOWEL_SIGNS:

            add(
                rakaransaya + vowel_sign,
                "RAKARANSAYA"
            )

            add(
                yansaya + vowel_sign,
                "YANSAYA"
            )

            add(
                repaya + vowel_sign,
                "REPAYA"
            )

    # Common conjunct consonants

    for first, second in COMMON_CONJUNCTS:

        joined = (
            first + HALANT + ZWJ + second
        )

        unjoined = (
            first + HALANT + second
        )

        for vowel_sign in VOWEL_SIGNS:

            add(
                joined + vowel_sign,
                "JOINED_CONJUNCT"
            )

            add(
                unjoined + vowel_sign,
                "UNJOINED_CONJUNCT"
            )

    # Standalone signs are useful for diagnostics.
    # They will not be used as automatic sequence rules.

    for sign in FINAL_SIGNS:

        add(sign, "STANDALONE_SIGN")

    return candidates


# =========================================================
# Load HarfBuzz font
# =========================================================

def load_font(font_path):

    font_data = font_path.read_bytes()

    face = hb.Face(font_data)

    font = hb.Font(face)

    font.scale = (
        face.upem,
        face.upem
    )

    hb.ot_font_set_funcs(font)

    metadata = {
        "file_name": font_path.name,
        "sha256": hashlib.sha256(
            font_data
        ).hexdigest(),
        "units_per_em": face.upem,
        "glyph_count": face.glyph_count
    }

    return font, metadata


# =========================================================
# Shape Unicode text into physical glyphs
# =========================================================

def shape_text(font, text):

    buffer = hb.Buffer()

    buffer.add_str(text)

    buffer.guess_segment_properties()

    buffer.direction = "ltr"
    buffer.script = "Sinh"
    buffer.language = "si"

    hb.shape(font, buffer)

    glyphs = []

    for info, position in zip(
        buffer.glyph_infos,
        buffer.glyph_positions
    ):

        glyphs.append({
            "glyph_id": info.codepoint,
            "cluster": info.cluster,
            "x_advance": position.x_advance,
            "y_advance": position.y_advance,
            "x_offset": position.x_offset,
            "y_offset": position.y_offset
        })

    return glyphs


# =========================================================
# Validate generated glyph sequences
# =========================================================

def validate_glyphs(glyphs, dotted_circle_ids):

    if not glyphs:
        return False, "EMPTY_SEQUENCE"

    glyph_ids = [
        glyph["glyph_id"]
        for glyph in glyphs
    ]

    # GID 0 normally represents .notdef.

    if 0 in glyph_ids:
        return False, "MISSING_GLYPH"

    # HarfBuzz may insert a dotted circle when
    # a combining sign has no valid base.

    if any(
        glyph_id in dotted_circle_ids
        for glyph_id in glyph_ids
    ):

        return False, "DOTTED_CIRCLE"

    return True, None


# =========================================================
# Unicode codepoint information
# =========================================================

def get_codepoints(text):

    return [
        f"U+{ord(character):04X}"
        for character in text
    ]


# =========================================================
# Generate reverse glyph sequence database
# =========================================================

def generate_sequence_mapping(font, candidates):

    reverse_mapping = defaultdict(dict)

    statistics = Counter()

    rejected_candidates = []

    dotted_circle_ids = {
        glyph["glyph_id"]
        for glyph in shape_text(font, "\u25cc")
        if glyph["glyph_id"] != 0
    }

    for text, categories in sorted(
        candidates.items()
    ):

        statistics["processed_candidates"] += 1

        glyphs = shape_text(font, text)

        valid, reason = validate_glyphs(
            glyphs,
            dotted_circle_ids
        )

        if not valid:

            statistics["rejected_candidates"] += 1

            statistics[reason] += 1

            rejected_candidates.append({
                "text": text,
                "codepoints": get_codepoints(text),
                "categories": sorted(categories),
                "reason": reason
            })

            continue

        sequence = tuple(
            glyph["glyph_id"]
            for glyph in glyphs
        )

        reverse_mapping[sequence][text] = {
            "text": text,
            "codepoints": get_codepoints(text),
            "categories": sorted(categories),
            "glyphs": glyphs
        }

        statistics["accepted_candidates"] += 1

    return (
        reverse_mapping,
        statistics,
        rejected_candidates
    )


# =========================================================
# Build final sequence mappings
# =========================================================

def build_mapping_database(reverse_mapping):

    mappings = {}

    statistics = Counter()

    sequence_lengths = Counter()

    for sequence, candidates in sorted(
        reverse_mapping.items(),
        key=lambda item: (
            len(item[0]),
            item[0]
        )
    ):

        candidate_details = [
            candidates[text]
            for text in sorted(candidates)
        ]

        candidate_texts = [
            candidate["text"]
            for candidate in candidate_details
        ]

        if len(candidate_texts) == 1:

            status = "UNIQUE_CANDIDATE"

            statistics["unique_sequences"] += 1

        else:

            status = "AMBIGUOUS"

            statistics["ambiguous_sequences"] += 1

        sequence_key = ",".join(
            str(glyph_id)
            for glyph_id in sequence
        )

        sequence_lengths[len(sequence)] += 1

        statistics["total_sequences"] += 1

        if len(sequence) == 1:

            statistics["single_glyph_sequences"] += 1

        else:

            statistics["multi_glyph_sequences"] += 1

        mappings[sequence_key] = {
            "glyph_ids": list(sequence),
            "sequence_length": len(sequence),
            "status": status,
            "candidates": candidate_texts,
            "candidate_details": candidate_details,
            "method": "HARFBUZZ"
        }

    return mappings, statistics, sequence_lengths


# =========================================================
# Validate known sequences from previous experiments
# =========================================================

def validate_known_sequences(mappings):

    known_sequences = {
        "755,591": "යේ",
        "755,553": "බේ",
        "755,280": "ගේ",
        "591": "ය්",
        "553": "බ්",
        "280": "ග්",
        "633": "ශ්\u200dර",
        "755,739": "වෙ",
        "755,742,746": "සේ",
        "755,633,746": "ශ්\u200dරේ"
    }

    results = []

    print("\nKNOWN SEQUENCE VALIDATION")

    for sequence_key, expected in known_sequences.items():

        mapping = mappings.get(sequence_key)

        if mapping is None:

            status = "NOT_FOUND"

            candidates = []

        else:

            candidates = mapping["candidates"]

            if expected not in candidates:

                status = "EXPECTED_CANDIDATE_MISSING"

            elif len(candidates) == 1:

                status = "UNIQUE_MATCH"

            else:

                status = "AMBIGUOUS_MATCH"

        result = {
            "glyph_ids": [
                int(value)
                for value in sequence_key.split(",")
            ],
            "expected": expected,
            "candidates": candidates,
            "status": status
        }

        results.append(result)

        print(
            sequence_key,
            "->",
            repr(expected),
            "|",
            status
        )

    return results


# =========================================================
# Print ambiguous mappings
# =========================================================

def print_ambiguous_examples(mappings, limit=15):

    print("\nAMBIGUOUS SEQUENCE EXAMPLES")

    count = 0

    for mapping in mappings.values():

        if mapping["status"] != "AMBIGUOUS":
            continue

        print(
            mapping["glyph_ids"],
            "->",
            mapping["candidates"]
        )

        count += 1

        if count >= limit:
            break

    if count == 0:

        print("No ambiguous sequences found.")


# =========================================================
# Analyze one reference font
# =========================================================

def analyze_font(font_name, font_path, candidates):

    start_time = time.perf_counter()

    print("\n" + "=" * 60)

    print("FONT:", font_name)

    print("File:", font_path)

    font, font_metadata = load_font(font_path)

    (
        reverse_mapping,
        generation_statistics,
        rejected_candidates
    ) = generate_sequence_mapping(
        font,
        candidates
    )

    (
        mappings,
        mapping_statistics,
        sequence_lengths
    ) = build_mapping_database(
        reverse_mapping
    )

    validation_results = validate_known_sequences(
        mappings
    )

    print_ambiguous_examples(mappings)

    validation_statistics = Counter(
        result["status"]
        for result in validation_results
    )

    summary = {
        "generated_candidates": len(candidates),

        "processed_candidates":
            generation_statistics["processed_candidates"],

        "accepted_candidates":
            generation_statistics["accepted_candidates"],

        "rejected_candidates":
            generation_statistics["rejected_candidates"],

        "total_sequences":
            mapping_statistics["total_sequences"],

        "unique_sequences":
            mapping_statistics["unique_sequences"],

        "ambiguous_sequences":
            mapping_statistics["ambiguous_sequences"],

        "single_glyph_sequences":
            mapping_statistics["single_glyph_sequences"],

        "multi_glyph_sequences":
            mapping_statistics["multi_glyph_sequences"],

        "maximum_sequence_length":
            max(sequence_lengths, default=0),

        "sequence_length_distribution":
            dict(sorted(sequence_lengths.items())),

        "rejection_reasons": {
            "empty_sequence":
                generation_statistics["EMPTY_SEQUENCE"],

            "missing_glyph":
                generation_statistics["MISSING_GLYPH"],

            "dotted_circle":
                generation_statistics["DOTTED_CIRCLE"]
        },

        "validation": dict(validation_statistics)
    }

    total_sequences = summary["total_sequences"]

    summary["unique_sequence_rate"] = (
        round(
            summary["unique_sequences"]
            / total_sequences * 100,
            4
        )
        if total_sequences
        else None
    )

    report = {
        "generator_version": "1.0",
        "font": font_name,
        "font_metadata": font_metadata,

        "shaping_configuration": {
            "engine": "HarfBuzz",
            "direction": "ltr",
            "script": "Sinh",
            "language": "si",
            "unicode_normalization": "NFC"
        },

        "summary": summary,

        "known_sequence_validation":
            validation_results,

        "mappings": mappings,

        "rejected_candidates":
            rejected_candidates
    }

    report["processing_seconds"] = round(
        time.perf_counter() - start_time,
        4
    )

    output_file = OUTPUT_DIR / (
        font_path.stem + "_sequences.json"
    )

    output_file.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("\n" + "=" * 55)

    print("SUMMARY")

    print(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=4
        )
    )

    print(
        "\nProcessing time:",
        report["processing_seconds"],
        "seconds"
    )

    print("Report saved:", output_file)


# =========================================================
# Main entry point
# =========================================================

def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    candidates = generate_candidates()

    category_statistics = Counter()

    for categories in candidates.values():

        for category in categories:

            category_statistics[category] += 1

    print("=" * 60)

    print("SINHALA SEQUENCE MAPPING GENERATOR")

    print("=" * 60)

    print(
        "\nTotal generated Unicode candidates:",
        len(candidates)
    )

    print("\nCandidate categories:")

    for category, count in sorted(
        category_statistics.items()
    ):

        print(category, ":", count)

    for font_name, file_name in FONT_CONFIG.items():

        font_path = FONT_DIR / file_name

        if not font_path.exists():

            print("\nFont not found:", font_path)

            continue

        analyze_font(
            font_name,
            font_path,
            candidates
        )


if __name__ == "__main__":
    main()
