import httpx
import pymupdf
import hashlib

from pathlib import Path


BASE_URL = "https://documents.gov.lk"

FILE_PATH = (
    "/gazette-content/"
    "I-I (E) 13.11.2026 press_1794986644.pdf"
)

OUTPUT_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "raw"
)


def main():

    response = httpx.get(
        f"{BASE_URL}/api/content-file-proxy",
        params={"file": FILE_PATH},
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
    ) as document:

        print("Page Count:", document.page_count)

    file_hash = hashlib.sha256(content).hexdigest()

    print("SHA-256:", file_hash)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    output_file = OUTPUT_DIR / f"{file_hash}.pdf"

    if output_file.exists():
        print("Duplicate document detected")
    else:
        output_file.write_bytes(content)
        print("PDF saved:", output_file)


if __name__ == "__main__":
    main()