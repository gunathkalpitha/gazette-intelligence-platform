"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.config import get_config
import httpx
import pymupdf
import hashlib
BASE_URL = "https://documents.gov.lk"


def download_document(document, client=None):
    """Validate bytes, save by hash, and retain every discovered source record."""
    from gazette_poc.common.file_utils import load_json, save_json, sha256_file
    response = (client or httpx).get(
        f"{BASE_URL}/api/content-file-proxy", params={"file": document["file_path"]},
        timeout=60.0, follow_redirects=True,
    )
    response.raise_for_status()
    content = response.content
    if not content.startswith(b"%PDF-"):
        raise ValueError("Response is not a valid PDF header")
    with pymupdf.open(stream=content, filetype="pdf") as pdf:
        page_count = pdf.page_count
        if not page_count:
            raise ValueError("PDF has no pages")
    document_id = hashlib.sha256(content).hexdigest()
    config = get_config()
    output = config.data_dir / "raw" / f"{document_id}.pdf"
    output.parent.mkdir(parents=True, exist_ok=True)
    duplicate = output.exists()
    if duplicate and sha256_file(output) != document_id:
        raise ValueError("Existing PDF does not match its document ID")
    if not duplicate:
        output.write_bytes(content)
    metadata_file = config.data_dir / "metadata" / f"{document_id}.json"
    metadata = load_json(metadata_file) if metadata_file.exists() else {"document_id": document_id, "sources": []}
    source = {**document, "response_url": str(response.url), "content_type": response.headers.get("content-type")}
    if source not in metadata["sources"]:
        metadata["sources"].append(source)
    metadata.update(page_count=page_count, size_bytes=len(content), original_pdf=str(output))
    save_json(metadata_file, metadata)
    return {**metadata, "duplicate": duplicate}


def download(all_sections=False):
    from gazette_poc.common.file_utils import load_json
    documents = load_json(get_config().data_dir / "metadata" / "discovery_results.json")
    selected = documents if all_sections else filter_documents(documents)
    with httpx.Client() as client:
        return [download_document(document, client) for document in selected]


def filter_documents(documents):
    return [
        document
        for document in documents
        if document["part"] == 1
        and document["section_id"] == 2
    ]
