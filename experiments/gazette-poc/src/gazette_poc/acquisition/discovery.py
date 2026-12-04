"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from gazette_poc.common.config import get_config
import httpx
import json
import re
from bs4 import BeautifulSoup
from urllib.parse import urlencode
BASE_URL = "https://documents.gov.lk"
GAZETTE_URL = f"{BASE_URL}/web/Gazette"


def discover(publication_date):
    from datetime import date
    from gazette_poc.common.file_utils import save_json
    date.fromisoformat(publication_date)
    data = extract_gazette_data(fetch_page(publication_date))
    if data["selectedDate"] != publication_date:
        raise ValueError("Publication date mismatch")
    documents = find_documents(data)
    save_json(get_config().data_dir / "metadata" / "discovery_results.json", documents)
    save_json(get_config().data_dir / "metadata" / f"discovery_{publication_date}.json", documents)
    return documents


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
