# Gazette POC

The existing Sinhala Gazette PDF processor: direct extraction, glyph-based Unicode recovery, provisional FM legacy conversion, spatial reconstruction, and structural validation. No OCR or external AI service is used.

## Install

From the repository root in PowerShell:

```powershell
cd experiments/gazette-poc
& .\.venv\Scripts\python.exe -m pip install -e ".[test]"
```

Python 3.12 or later is required; this checkout was tested with Python 3.13.7. Use the project's `.venv` interpreter in VS Code. If creating a new environment, run `py -3.13 -m venv .venv` first.

Runtime dependencies are `pymupdf`, `fonttools`, `pydantic>=2`, `httpx`, and `beautifulsoup4`. `pytest` is a test extra. `uharfbuzz` is a mapping-generation extra; it is not required for ordinary processing of existing mappings. `python-dotenv` is unused and was removed from the declared dependencies.

## Required resources and fonts

Only these mapping databases are loaded by processing:

```text
resources/
├── sequence_mappings/
│   ├── iskpota_sequences.json
│   └── iskpotab_sequences.json
└── legacy_mappings/
    └── fm_sinhala_mapping.json
```

Provide the matching `iskpota.ttf` and `iskpotab.ttf` reference fonts. Windows defaults to `%WINDIR%/Fonts`; other systems must configure a suitable directory. Font hashes must match the sequence mappings. Proprietary fonts are not bundled.

Configuration accepts environment variables or `--config path/to/settings.json`. `.env.example` documents the variables; `.env` files are not loaded automatically.

```powershell
$env:GAZETTE_FONT_DIR = "C:/Windows/Fonts"
# Optional overrides:
# $env:GAZETTE_DATA_DIR = "E:/gazette-data"
# $env:GAZETTE_RESOURCE_DIR = "E:/gazette-resources"
```

The JSON configuration accepts `data_dir`, `resource_dir`, `font_dir`, `pages`, `debug`, `diagnostic_images`, `log_level`, `write_text_views`, `sample_page_limit`, and stage-specific `thresholds`. Existing numerical thresholds are retained in `src/gazette_poc/common/thresholds.json`. Cleanup did not change their values or the inline algorithm thresholds.

## Run

Run these commands from `experiments/gazette-poc`, using the installed virtual environment:

```powershell
$doc = "b887a161b13c9f46bd13a4e36c4ba8af8ba0fd07491e3b8b5c5939c9c472d6b8"
& .\.venv\Scripts\python.exe -m gazette_poc process --document $doc --pages 1-2
& .\.venv\Scripts\python.exe -m gazette_poc validate --document $doc
```

The PDF must be at `data/raw/<document_id>.pdf`, with its SHA-256 matching the ID. Omit `--pages` to process all pages; this is not equivalent to the validated two-page sample. Ranges such as `--pages 1-2,5` are supported. `--force` bypasses the unchanged-input cache. `--debug` saves intermediate reports, and `--diagnostic-images` enables the existing layout overlay renderer.

Acquisition remains available:

```powershell
& .\.venv\Scripts\python.exe -m gazette_poc discover --date 2026-11-20
& .\.venv\Scripts\python.exe -m gazette_poc download
```

Download defaults to Part I, section 2, across discovered languages. `--all-sections` selects every discovered PDF. Acquisition requires network access; cleanup validation did not download new documents.

Old commands such as `python src/text_enhancer_v3.py` are removed. The package CLI is the maintained execution path.

## Processing and output

The existing flow is direct extraction and initial quality evaluation → Unicode sequence reconstruction and font verification → legacy conversion → glyph spatial alignment → line fragmentation and reconstruction → column classification → reading order → paragraph reconstruction → structural validation.

One PDF is opened for processing. Stage results pass directly between functions. No subprocess orchestration or intermediate JSON reload is required. Benchmarks run separately.

Final schema-version `1.0` results are written to `data/processed/<document_id>.json`. Page text views use `_full.txt`, `_body.txt`, and `_non_body.txt` suffixes. The report retains original and enhanced text, bounding boxes, correction metadata, compatibility confidence, source glyph/line references, quality metrics, reading order, and validation results. GENERAL and other non-body content is retained in full and non-body views.

`processing_status` distinguishes `PARTIAL` from `COMPLETE`; `validation_status` describes structural checks. Neither establishes independently measured linguistic accuracy. One representative raw PDF, the current processed report, essential validation evidence, benchmark inputs and ground truth are retained. Obsolete historical reports, duplicate mapping outputs and diagnostic workspaces were removed.

## Benchmark and mapping maintenance

Existing manually prepared evidence remains under `data/benchmark_samples/`. New data directories use `data/benchmarks/samples/`.

```powershell
& .\.venv\Scripts\python.exe -m gazette_poc benchmark --document $doc --action status
& .\.venv\Scripts\python.exe -m gazette_poc benchmark --document $doc
```

The other retained actions are `select`, `init`, and `verify`. Only verify after independently transcribing and reviewing the reference image:

```powershell
& .\.venv\Scripts\python.exe -m gazette_poc benchmark --document $doc --action verify --sample page_001 --reviewer "Reviewer name"
```

Hash changes invalidate verified evidence. The two existing samples remain unverified; CER, WER, and linguistic accuracy are therefore not yet measured. Benchmarking does not run during processing.

Only two maintenance tools remain:

```powershell
& .\.venv\Scripts\python.exe -m pip install -e ".[mapping]"
# These regenerate resources; run deliberately, not during normal processing:
& .\.venv\Scripts\python.exe tools/sequence_mapping_generator.py
& .\.venv\Scripts\python.exe tools/legacy_mapping_generator.py
```

The first reproduces the HarfBuzz sequence databases from matching reference fonts. The second reproduces provisional FM mappings using its original conversion rules and preserved `data/legacy_fonts/*.json` evidence. Neither expands support beyond the existing algorithms. Generator reproduction was verified without overwriting the checked-in mapping resources.

## Tests and limitations

```powershell
& .\.venv\Scripts\python.exe -m pytest -q
```

Integration tests require the local sample PDF and matching fonts; unavailable fixtures are explicitly skipped. Test outputs use temporary directories and do not replace existing reports. On machines with restricted temporary-directory permissions, pass `--basetemp` with a new writable directory.

Before and after cleanup, the tested pages retained 106 spans, 1,291 aligned corrections, 12,593 source trace entries, 8,682 spatial units, 250 fragments, 185 lines, 130 paragraphs, 100% extracted source coverage, and zero missing or duplicated source entries. Structural validation remains `PASSED_WITH_WARNINGS` for two of 42 pages.

Reading order on mixed layouts, paragraph boundaries, hidden or covered PDF content, missing decorative text, partially verified font compatibility, provisional legacy mappings, and heuristic section numbering remain limitations. No visibility filtering, linguistic correction, or OCR was added. Full source coverage is not full linguistic accuracy or visible-content completeness.

The data directory now contains only `raw/`, `metadata/`, `benchmark_samples/`, `legacy_fonts/`, `layout_validation/`, and the current `processed/` result. `legacy_fonts/` is an input to the retained legacy mapping generator. Benchmark texts and reference images remain inputs to the benchmark alongside ground truth; they are not disposable diagnostics. Additional output directories are recreated only when their commands are run.

Both the before-cleanup and after-cleanup suites passed all 23 tests. Compact evidence is retained in `data/layout_validation/cleanup_regression.json`; temporary test results and caches were removed afterward.

Removed and uncommitted source is recoverable through the local Git ref `refs/cleanup-recovery/gazette-poc-20261204`. No commit or branch change was made. See [the cleanup report](docs/cleanup_report.md) for the retained-file inventory, exact removals, binary-safe recovery command and regression evidence. This POC remains separate from other microservices and has not been migrated into `gazette-service`.
