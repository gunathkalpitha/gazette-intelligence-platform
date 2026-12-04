"""Single terminal interface; benchmarking is explicitly outside processing."""
import argparse
import sys
from .common.config import Config, parse_pages, using_config
from .common.file_utils import load_json, save_json
from .common.logging_config import configure
from .common.models import DocumentResult


def parser():
    result = argparse.ArgumentParser(prog="gazette-poc")
    commands = result.add_subparsers(dest="command", required=True)
    for name in ("discover", "download", "process", "validate", "benchmark"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--config", help="JSON configuration file")
        cmd.add_argument("--data-dir")
        cmd.add_argument("--resource-dir")
        cmd.add_argument("--font-dir")
        cmd.add_argument("--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
        if name in {"process", "validate", "benchmark"}:
            cmd.add_argument("--document", required=True, help="PDF SHA-256 ID")
        if name == "discover":
            cmd.add_argument("--date", required=True)
        elif name == "download":
            cmd.add_argument("--all-sections", action="store_true", help="Default: Part I, section 2, all discovered languages")
        elif name == "process":
            cmd.add_argument("--pages", type=parse_pages, help="1-based ranges, e.g. 1-2,5. Default: all pages")
            cmd.add_argument("--debug", action="store_true", default=None)
            cmd.add_argument("--diagnostic-images", action="store_true", default=None)
            cmd.add_argument("--force", action="store_true", help="Bypass unchanged-document cache")
        elif name == "benchmark":
            cmd.add_argument("--action", choices=["run", "select", "init", "status", "verify"], default="run")
            cmd.add_argument("--sample")
            cmd.add_argument("--reviewer")
    return result


def run_benchmark(args, config):
    from .benchmarking import accuracy_benchmark, ground_truth, sample_selector
    directory = config.samples_dir / args.document
    manifest_path = directory / "samples.json"
    if args.action == "select":
        if manifest_path.exists():
            print("Existing benchmark evidence preserved:", manifest_path)
            return 0
        report = load_json(config.data_dir / "processed" / f"{args.document}.json")
        DocumentResult.model_validate(report)
        sample_selector.process_document(report)
        return 0
    if not manifest_path.is_file():
        raise FileNotFoundError("No benchmark samples. Run benchmark --action select first.")
    if args.action == "run":
        accuracy_benchmark.process_document(manifest_path)
        report = load_json(config.data_dir / "benchmarks" / "accuracy" / f"{args.document}.json")
        print(report["status"], "evaluated:", report["summary"]["evaluated_samples"], "skipped:", report["summary"]["skipped_samples"])
        return 0
    if args.action == "verify" and not (args.sample and args.reviewer):
        raise ValueError("Verification requires --sample and --reviewer after independent manual review")
    manifest = load_json(manifest_path)
    samples = [s for s in manifest["samples"] if not args.sample or s["sample_id"] == args.sample]
    if not samples:
        raise ValueError("No matching samples")
    for sample in samples:
        sample_id = sample["sample_id"]
        if sample_id != f"page_{sample['page_number']:03d}":
            raise ValueError("Invalid benchmark sample ID")
        target = directory / sample_id
        if args.action == "init":
            ground_truth.initialize_sample(target, sample)
        elif args.action == "verify":
            ground_truth.verify_sample(target, args.reviewer)
        print(sample_id, ground_truth.inspect_status(target))
    return 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        config = Config.from_file(args.config, **{key: getattr(args, key, None) for key in ("data_dir", "resource_dir", "font_dir", "pages", "debug", "diagnostic_images", "log_level")})
        configure(config.log_level)
        with using_config(config):
            if args.command == "discover":
                from .acquisition.discovery import discover
                print("Discovered PDFs:", len(discover(args.date)))
            elif args.command == "download":
                from .acquisition.downloader import download
                reports = download(args.all_sections)
                print("Downloaded:", sum(not r["duplicate"] for r in reports), "duplicates:", sum(r["duplicate"] for r in reports))
            elif args.command == "process":
                from .pipeline.document_processor import DocumentProcessor
                processor = DocumentProcessor(config)
                report = processor.process(args.document, force=args.force)
                print(report["processing_status"], f"{report['processed_pages']}/{report['document_page_count']} pages", report["validation_status"], "cached" if processor.last_cached else f"{report['processing_seconds']:.3f}s")
                print("Output:", config.data_dir / "processed" / f"{args.document}.json")
                return 1 if report["validation_status"] == "FAILED" else 0
            elif args.command == "validate":
                from .validation.layout_validator import validate_document
                path = config.data_dir / "processed" / f"{args.document}.json"
                report = load_json(path)
                DocumentResult.model_validate(report)
                result = validate_document(report)
                save_json(config.data_dir / "processed" / f"{args.document}.validation.json", result)
                print(result["status"], "errors:", result["summary"]["error_count"], "warnings:", result["summary"]["warning_count"])
                return 1 if result["status"] == "FAILED" else 0
            else:
                return run_benchmark(args, config)
        return 0
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
if __name__ == "__main__":
    raise SystemExit(main())
