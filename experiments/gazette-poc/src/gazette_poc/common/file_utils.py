import hashlib
import json
import os
from pathlib import Path
import tempfile


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save_json(path, data):
    """Atomic replacement prevents interrupted runs leaving a valid-looking cache."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def document_path(config, document_id):
    if len(document_id) != 64 or any(c not in "0123456789abcdef" for c in document_id):
        raise ValueError("Document ID must be a lowercase SHA-256 hexadecimal digest")
    path = config.data_dir / "raw" / f"{document_id}.pdf"
    if not path.is_file():
        raise FileNotFoundError(path)
    if sha256_file(path) != document_id:
        raise ValueError(f"PDF SHA-256 does not match document ID: {document_id}")
    return path
