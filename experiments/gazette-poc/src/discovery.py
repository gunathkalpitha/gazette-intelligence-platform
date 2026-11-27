
import httpx
import json
import re

from bs4 import BeautifulSoup
from pathlib import Path
from urllib.parse import urlencode


BASE_URL = "https://documents.gov.lk"
GAZETTE_URL = f"{BASE_URL}/web/Gazette"

PUBLICATION_DATE = "2026-11-20"

OUTPUT_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "metadata"
)


def fetch_page(publication_date: str) -> str:

    response = httpx.get(
        GAZETTE_URL,
        params={"date": publication_date},
        timeout=60.0,
        follow_redirects=True
    )

    response.raise_for_status()

    return response.text


def extract_gazette_data(html: str) -> dict:

    soup = BeautifulSoup(html, "html.parser")

    for script in soup.find_all("script"):

        content = script.get_text()

        match = re.search(
            r"self\.__next_f\.push\((\[1,.*\])\)\s*$",
            content,
            re.DOTALL
        )

        if not match:
            continue

        payload = json.loads(match.group(1))

        for line in payload[1].splitlines():

            if '"partContentArray"' not in line:
                continue

            record = json.loads(line.split(":", 1)[1])

            if isinstance(record, list) and len(record) > 3:

                properties = record[3]

                if isinstance(properties, dict):
                    if "partContentArray" in properties:
                        return properties

    raise ValueError("Gazette data structure not found")


def find_documents(data: dict) -> list:

    documents = []

    def walk(node):

        if isinstance(node, dict):

            if "uploadedFile" in node:

                if node.get("uploadedFileFormat") == "PDF":

                    file_path = (
                        "/" + node["uploadedFile"].lstrip("/")
                    )

                    query = urlencode({"file": file_path})

                    documents.append({
                        "publication_date": data["selectedDate"],
                        "part": node["partNo"],
                        "section_id": node["sectionId"],
                        "section": node["section"],
                        "language": node["language"],
                        "file_path": file_path,
                        "file_format": "PDF",
                        "pdf_url": (
                            f"{BASE_URL}/api/content-file-proxy"
                            f"?{query}"
                        )
                    })

            else:
                for value in node.values():
                    walk(value)

        elif isinstance(node, list):

            for item in node:
                walk(item)

    walk(data["partContentArray"])

    return documents


def main():

    html = fetch_page(PUBLICATION_DATE)

    gazette_data = extract_gazette_data(html)

    if gazette_data["selectedDate"] != PUBLICATION_DATE:
        raise ValueError("Publication date mismatch")

    documents = find_documents(gazette_data)

    print(f"Publication date: {PUBLICATION_DATE}")
    print(f"Total PDF documents: {len(documents)}")

    for index, document in enumerate(documents, start=1):

        print(f"\nDocument {index}")
        print("Part:", document["part"])
        print("Section:", document["section"])
        print("Language:", document["language"])
        print("PDF URL:", document["pdf_url"])

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    output_file = OUTPUT_DIR / "discovery_results.json"

    output_file.write_text(
        json.dumps(documents, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print("\nResults saved:", output_file)


if __name__ == "__main__":
    main()
