from gazette_poc.common.config import get_config

import json
import unicodedata

from collections import defaultdict


# =========================================================
# Configuration
# =========================================================

DATA_DIR = get_config().data_dir

INPUT_DIR = DATA_DIR / "legacy_fonts"

OUTPUT_DIR = get_config().resource_dir / "legacy_mappings"

OUTPUT_FILE = OUTPUT_DIR / "fm_sinhala_mapping.json"

SUPPORTED_FONTS = {
    "FMAbhayax",
    "FMAbabldBold"
}

MAPPING_VERSION = "1.0"


# =========================================================
# Initial FM Sinhala character mappings
# =========================================================

CHARACTER_MAPPINGS = {

    # Independent vowels

    "w": "අ",
    "b": "ඉ",
    "W": "උ",
    "t": "එ",
    "T": "ඔ",

    # Consonants

    "l": "ක",
    "L": "ඛ",
    ".": "ග",
    ">": "ඝ",
    "p": "ච",
    "P": "ඡ",
    "c": "ජ",
    "C": "ඣ",
    "g": "ට",
    "G": "ඨ",
    "v": "ඩ",
    "V": "ඪ",
    "K": "ණ",
    ";": "ත",
    ":": "ථ",
    "o": "ද",
    "O": "ධ",
    "k": "න",
    "m": "ප",
    "M": "ඵ",
    "n": "බ",
    "N": "භ",
    "u": "ම",
    "h": "ය",
    "r": "ර",
    ",": "ල",
    "j": "ව",
    "Y": "ශ",
    "I": "ෂ",
    "i": "ස",
    "y": "හ",
    "<": "ළ",
    "*": "ෆ",

    # Dependent vowel signs

    "d": "ා",
    "e": "ැ",
    "E": "ෑ",
    "s": "ි",
    "S": "ී",
    "q": "ු",
    "Q": "ූ",
    "D": "ෘ",

    # Other signs

    "a": "්",
    "x": "ං",
    "#": "ඃ"
}


# =========================================================
# Compound glyph mappings
# =========================================================

COMPOUND_MAPPINGS = {

    "È": "දි",
    "ù": "වී",
    "Ü": "ට්",

    # Conjunct components

    "%": "්‍ර"
}


# =========================================================
# Pre-base vowel mappings
# =========================================================

PREBASE_VOWELS = {

    "f": "ෙ",

    "ff": "ෛ"
}


# =========================================================
# Vowel composition rules
# =========================================================

VOWEL_COMPOSITIONS = [

    {
        "prefix": "f",
        "suffix": "d",
        "unicode": "ො"
    },

    {
        "prefix": "f",
        "suffix": "a",
        "unicode": "ේ"
    },

    {
        "prefix": "f",
        "suffix": "da",
        "unicode": "ෝ"
    },

    {
        "prefix": "ff",
        "suffix": "",
        "unicode": "ෛ"
    },

    {
        "prefix": "f",
        "suffix": "",
        "unicode": "ෙ"
    }
]


# =========================================================
# Punctuation mappings
# =========================================================

PUNCTUATION_MAPPINGS = {

    "'": ".",

    "^": "(",

    "&": ")",

    "-": "-"
}


# =========================================================
# Characters that must remain unchanged
# =========================================================

PRESERVED_CHARACTERS = set(
    "0123456789 \t\n\r"
)


# =========================================================
# Initial reference examples
# =========================================================

REFERENCE_EXAMPLES = [

    {
        "legacy": "ie'",
        "expected": "සැ."
    },

    {
        "legacy": "hq'",
        "expected": "යු."
    },

    {
        "legacy": "jeks",
        "expected": "වැනි"
    },

    {
        "legacy": "Èk",
        "expected": "දින"
    },

    {
        "legacy": "m<",
        "expected": "පළ"
    },

    {
        "legacy": "jQ",
        "expected": "වූ"
    },

    {
        "legacy": ".eiÜ",
        "expected": "ගැසට්"
    },

    {
        "legacy": "m;%fha",
        "expected": "පත්‍රයේ"
    },

    {
        "legacy": "yd",
        "expected": "හා"
    },

    {
        "legacy": "^w&",
        "expected": "(අ)"
    },

    {
        "legacy": "fldgia",
        "expected": "කොටස්"
    },

    {
        "legacy": "fkdùh'",
        "expected": "නොවීය."
    },

    {
        "legacy": "2026'11'13",
        "expected": "2026.11.13"
    }
]


# =========================================================
# Utility functions
# =========================================================

def normalize_text(text):

    return unicodedata.normalize("NFC", text)


def normalize_mapping(mapping):

    return {
        source: normalize_text(target)
        for source, target in mapping.items()
    }


# =========================================================
# Load legacy font inspection reports
# =========================================================

def load_inspection_reports():

    reports = []

    for file_path in sorted(INPUT_DIR.glob("*.json")):

        try:

            report = json.loads(
                file_path.read_text(
                    encoding="utf-8"
                )
            )

            reports.append(report)

            print("Loaded report:", file_path.name)

        except Exception as error:

            print(
                "Failed to load report:",
                file_path.name,
                str(error)
            )

    return reports


# =========================================================
# Extract Unicode cmap from embedded font report
# =========================================================

def extract_unicode_cmap(font):

    mapping = defaultdict(set)

    for table in font.get("cmap_tables", []):

        if not table.get("is_unicode", False):

            continue

        for entry in table.get("mappings", []):

            character = entry["character"]

            glyph_id = entry["glyph_id"]

            mapping[character].add(glyph_id)

    return {
        character: sorted(glyph_ids)
        for character, glyph_ids in mapping.items()
    }


# =========================================================
# Compare embedded font encoding maps
# =========================================================

def compare_font_encodings(font_a, font_b):

    cmap_a = extract_unicode_cmap(font_a)

    cmap_b = extract_unicode_cmap(font_b)

    common_characters = (
        set(cmap_a) & set(cmap_b)
    )

    matching = []

    mismatching = []

    for character in sorted(common_characters):

        if cmap_a[character] == cmap_b[character]:

            matching.append(character)

        else:

            mismatching.append({
                "character": character,

                "codepoint": (
                    f"U+{ord(character):04X}"
                ),

                "font_a_glyph_ids":
                    cmap_a[character],

                "font_b_glyph_ids":
                    cmap_b[character]
            })

    total = len(common_characters)

    return {

        "font_a": font_a["font_name"],

        "font_b": font_b["font_name"],

        "font_a_xref": font_a["xref"],

        "font_b_xref": font_b["xref"],

        "common_characters": total,

        "matching_characters": len(matching),

        "mismatching_characters": len(mismatching),

        "matching_ratio": (
            len(matching) / total * 100
            if total else None
        ),

        "only_in_font_a": sorted(
            set(cmap_a) - set(cmap_b)
        ),

        "only_in_font_b": sorted(
            set(cmap_b) - set(cmap_a)
        ),

        "mismatches": mismatching
    }


# =========================================================
# Collect observed legacy characters
# =========================================================

def collect_observed_characters(reports):

    observed = defaultdict(set)

    for report in reports:

        for page in report.get("pages", []):

            for span in page.get("legacy_spans", []):

                font_name = span["font"]

                if font_name not in SUPPORTED_FONTS:

                    continue

                for entry in span.get("characters", []):

                    character = entry["character"]

                    observed[font_name].add(
                        character
                    )

    return observed


# =========================================================
# Determine mapping coverage
# =========================================================

def analyse_coverage(observed):

    supported_characters = (

        set(CHARACTER_MAPPINGS)

        | set(COMPOUND_MAPPINGS)

        | set(PREBASE_VOWELS)

        | set(PUNCTUATION_MAPPINGS)

        | PRESERVED_CHARACTERS
    )

    results = {}

    for font_name, characters in observed.items():

        covered = (
            characters & supported_characters
        )

        unsupported = (
            characters - supported_characters
        )

        results[font_name] = {

            "observed_characters": len(characters),

            "covered_characters": len(covered),

            "unsupported_characters": len(
                unsupported
            ),

            "coverage_rate": (
                len(covered) / len(characters) * 100
                if characters else None
            ),

            "covered": sorted(covered),

            "unsupported": sorted(unsupported)
        }

    return results


# =========================================================
# Generate mapping database
# =========================================================

def generate_mapping_database(reports):

    comparisons = []

    font_resources = []

    for report in reports:

        fonts = [

            font

            for font in report.get("fonts", [])

            if font.get("normalized_name")
            in SUPPORTED_FONTS
        ]

        for font in fonts:

            font_resources.append({

                "document_id": report["document_id"],

                "font_name": font["font_name"],

                "normalized_name":
                    font["normalized_name"],

                "xref": font["xref"],

                "sha256": font.get("sha256"),

                "glyph_count":
                    font.get("glyph_count")
            })

        for index, font_a in enumerate(fonts):

            for font_b in fonts[index + 1:]:

                comparison = compare_font_encodings(
                    font_a,
                    font_b
                )

                comparison["document_id"] = (
                    report["document_id"]
                )

                comparisons.append(comparison)

    observed = collect_observed_characters(
        reports
    )

    coverage = analyse_coverage(observed)

    database = {

        "encoding_family": "FM_SINHALA",

        "mapping_version": MAPPING_VERSION,

        "validation_status": "PROVISIONAL",

        "supported_fonts": sorted(
            SUPPORTED_FONTS
        ),

        "character_mappings": normalize_mapping(
            CHARACTER_MAPPINGS
        ),

        "compound_mappings": normalize_mapping(
            COMPOUND_MAPPINGS
        ),

        "prebase_vowels": PREBASE_VOWELS,

        "vowel_compositions": VOWEL_COMPOSITIONS,

        "punctuation_mappings":
            PUNCTUATION_MAPPINGS,

        "preserved_characters": sorted(
            PRESERVED_CHARACTERS
        ),

        "reference_examples": REFERENCE_EXAMPLES,

        "font_resources": font_resources,

        "font_encoding_comparisons": comparisons,

        "observed_character_coverage": coverage,

        "summary": {

            "inspection_reports": len(reports),

            "font_resources": len(font_resources),

            "character_mappings": len(
                CHARACTER_MAPPINGS
            ),

            "compound_mappings": len(
                COMPOUND_MAPPINGS
            ),

            "prebase_vowels": len(
                PREBASE_VOWELS
            ),

            "vowel_composition_rules": len(
                VOWEL_COMPOSITIONS
            ),

            "punctuation_mappings": len(
                PUNCTUATION_MAPPINGS
            ),

            "reference_examples": len(
                REFERENCE_EXAMPLES
            )
        }
    }

    return database


# =========================================================
# Print results
# =========================================================

def print_results(database):

    print("\n" + "=" * 60)

    print("FONT ENCODING COMPARISONS")

    for comparison in database[
        "font_encoding_comparisons"
    ]:

        print(
            json.dumps(
                comparison,
                ensure_ascii=False,
                indent=4
            )
        )

    print("\n" + "=" * 60)

    print("OBSERVED CHARACTER COVERAGE")

    for font_name, coverage in database[
        "observed_character_coverage"
    ].items():

        print("\nFont:", font_name)

        print(
            json.dumps(
                coverage,
                ensure_ascii=False,
                indent=4
            )
        )

    print("\n" + "=" * 60)

    print("REFERENCE EXAMPLES")

    for example in database["reference_examples"]:

        print(
            repr(example["legacy"]),
            "->",
            example["expected"]
        )

    print("\n" + "=" * 60)

    print("MAPPING DATABASE SUMMARY")

    print(
        json.dumps(
            database["summary"],
            ensure_ascii=False,
            indent=4
        )
    )

    print(
        "\nValidation status:",
        database["validation_status"]
    )


# =========================================================
# Main entry point
# =========================================================

def main():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    print("=" * 60)

    print("FM SINHALA LEGACY MAPPING GENERATOR")

    print("=" * 60)

    reports = load_inspection_reports()

    if not reports:

        print("No legacy font inspection reports found.")

        print("Input directory:", INPUT_DIR)

        return

    database = generate_mapping_database(
        reports
    )

    OUTPUT_FILE.write_text(

        json.dumps(
            database,
            ensure_ascii=False,
            indent=2
        ),

        encoding="utf-8"
    )

    print_results(database)

    print("\nMapping database saved:")

    print(OUTPUT_FILE)


if __name__ == "__main__":

    main()
