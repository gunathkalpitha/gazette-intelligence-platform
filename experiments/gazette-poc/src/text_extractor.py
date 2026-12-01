
import pymupdf
import json

from pathlib import Path


DATA_DIR = Path(__file__).resolve().parent.parent / "data"

RAW_DIR = DATA_DIR / "raw"

OUTPUT_DIR = DATA_DIR / "extracted"


def extract_pdf(file_path):

    print("\nExtracting PDF:", file_path.name)

    result = {
        "document_id": file_path.stem,
        "file_name": file_path.name,
        "page_count": 0,
        "pages": []
    }

    with pymupdf.open(file_path) as document:

        result["page_count"] = document.page_count

        for page_index, page in enumerate(document):

            text = page.get_text("text", sort=True).strip()

            raw_blocks = page.get_text("blocks", sort=True)

            blocks = []

            for block in raw_blocks:

                # Block type 0 represents text
                if block[6] != 0:
                    continue

                blocks.append({
                    "block_number": block[5],
                    "bbox": [
                        block[0],
                        block[1],
                        block[2],
                        block[3]
                    ],
                    "text": block[4].strip()
                })

            page_data = {
                "page_index": page_index,
                "page_number": page_index + 1,
                "width": page.rect.width,
                "height": page.rect.height,
                "character_count": len(text),
                "text": text,
                "blocks": blocks
            }

            result["pages"].append(page_data)

            print(
                f"Page {page_index + 1}: "
                f"Characters={len(text)}, "
                f"Blocks={len(blocks)}"
            )

    output_file = OUTPUT_DIR / f"{file_path.stem}.json"

    output_file.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("Extracted data saved:", output_file)


def main():

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    pdf_files = sorted(RAW_DIR.glob("*.pdf"))

    print("Total PDF files:", len(pdf_files))

    for file_path in pdf_files:

        try:
            extract_pdf(file_path)

        except Exception as error:
            print("Extraction failed:", error)


if __name__ == "__main__":
    main()
