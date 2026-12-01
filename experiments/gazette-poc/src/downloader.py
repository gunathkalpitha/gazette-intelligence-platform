
import httpx
import pymupdf
import hashlib
import json

from pathlib import Path


BASE_URL = "https://documents.gov.lk"

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

DISCOVERY_FILE = DATA_DIR / "metadata" / "discovery_results.json"

OUTPUT_DIR = DATA_DIR / "raw"


def load_documents():

    with DISCOVERY_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def filter_documents(documents):

    return [
        document
        for document in documents
        if document["part"] == 1
        and document["section_id"] == 2
    ]


def download_document(document):

    print("\nDownloading Gazette...")
    print("Date:", document["publication_date"])
    print("Section:", document["section"])
    print("Language:", document["language"])

    response = httpx.get(
        f"{BASE_URL}/api/content-file-proxy",
        params={"file": document["file_path"]},
        timeout=60.0,
        follow_redirects=True
    )

    response.raise_for_status()

    content = response.content

    print("Status:", response.status_code)
    print("URL:", response.url)
    print("Content Type:", response.headers.get("content-type"))
    print("File Size:", len(content), "bytes")

    if not content.startswith(b"%PDF-"):
        raise ValueError("Response is not a valid PDF header")

    with pymupdf.open(
        stream=content,
        filetype="pdf"
    ) as pdf:

        print("Page Count:", pdf.page_count)

    file_hash = hashlib.sha256(content).hexdigest()

    print("SHA-256:", file_hash)

    output_file = OUTPUT_DIR / f"{file_hash}.pdf"

    if output_file.exists():
        print("Duplicate document detected")
    else:
        output_file.write_bytes(content)
        print("PDF saved:", output_file)


def main():

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    documents = load_documents()

    selected_documents = filter_documents(documents)

    print("Total discovered documents:", len(documents))
    print("Selected documents:", len(selected_documents))

    for document in selected_documents:

        try:
            download_document(document)

        except Exception as error:
            print("Download failed:", error)


if __name__ == "__main__":
    main()
