"""Paths and per-run settings. Configuration never changes module globals."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_THRESHOLDS = json.loads(Path(__file__).with_name("thresholds.json").read_text(encoding="utf-8"))
UNICODE_FONT_STEMS = {"IskoolaPota": "iskpota", "IskoolaPota-Bold": "iskpotab"}


def resource_root():
    source = ROOT / "resources"
    return source if source.exists() else Path(sys.prefix) / "share" / "gazette-poc" / "resources"


def default_font_dir():
    if os.name == "nt":
        return Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    return Path("/usr/share/fonts/truetype")
@dataclass(frozen=True)


class Config:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("GAZETTE_DATA_DIR", str(ROOT / "data"))))
    resource_dir: Path = field(default_factory=lambda: Path(os.getenv("GAZETTE_RESOURCE_DIR", str(resource_root()))))
    font_dir: Path = field(default_factory=lambda: Path(os.getenv("GAZETTE_FONT_DIR", str(default_font_dir()))))
    pages: tuple[int, ...] | None = None
    debug: bool = False
    diagnostic_images: bool = False
    log_level: str = "WARNING"
    write_text_views: bool = True
    sample_page_limit: int = 2
    thresholds: dict = field(default_factory=lambda: json.loads(json.dumps(DEFAULT_THRESHOLDS)))
    @property
    def samples_dir(self):
        # Keep existing human transcriptions and reference images at their original
        # location; new installations use data/benchmarks/samples.
        existing = self.data_dir / "benchmark_samples"
        return existing if existing.exists() else self.data_dir / "benchmarks" / "samples"
    def threshold(self, stage, name):
        return self.thresholds[stage][name]
    def page_numbers(self, total):
        pages = self.pages if self.pages is not None else tuple(range(1, total + 1))
        if not pages or len(set(pages)) != len(pages) or any(p < 1 or p > total for p in pages):
            raise ValueError(f"Page selection must contain unique page numbers between 1 and {total}")
        return tuple(sorted(pages))
    def serializable(self):
        result = asdict(self)
        for key in ("data_dir", "resource_dir", "font_dir"):
            result[key] = str(result[key].resolve())
        return result
    @classmethod
    def from_file(cls, path=None, **overrides):
        data = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
        data.update({k: v for k, v in overrides.items() if v is not None})
        for key in ("data_dir", "resource_dir", "font_dir"):
            if key in data:
                data[key] = Path(data[key]).expanduser().resolve()
        if data.get("pages") is not None:
            data["pages"] = tuple(data["pages"])
        thresholds = json.loads(json.dumps(DEFAULT_THRESHOLDS))
        for stage, values in data.pop("thresholds", {}).items():
            if stage not in thresholds or set(values) - set(thresholds[stage]):
                raise ValueError(f"Unknown threshold setting for {stage}")
            thresholds[stage].update(values)
        return cls(**data, thresholds=thresholds)
_CURRENT = ContextVar("gazette_config", default=None)


def get_config():
    return _CURRENT.get() or Config()
@contextmanager


def using_config(config):
    token = _CURRENT.set(config)
    try:
        yield config
    finally:
        _CURRENT.reset(token)


def parse_pages(value):
    numbers = []
    for part in value.split(","):
        if "-" in part:
            start, end = map(int, part.split("-", 1))
            if start > end:
                raise ValueError("Page range must be ascending")
            numbers.extend(range(start, end + 1))
        else:
            numbers.append(int(part))
    if not numbers or min(numbers) < 1 or len(numbers) != len(set(numbers)):
        raise ValueError("Pages must be unique positive integers")
    return tuple(sorted(numbers))
