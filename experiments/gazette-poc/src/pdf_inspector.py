
import pymupdf

from pathlib import Path


RAW_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "raw"
)


def inspect_pdf(file_path):

    print("\nInspecting PDF:", file_path.name)

    with pymupdf.open(file_path) as document:

        print("Total pages:", document.page_count)

        text_pages = 0
        mixed_pages = 0
        image_pages = 0
        empty_pages = 0

        for page_number, page in enumerate(document, start=1):

            text = page.get_text().strip()
            images = page.get_images()

            character_count = len(text)
            image_count = len(images)

            if character_count > 0 and image_count > 0:
                page_type = "MIXED"
                mixed_pages += 1

            elif character_count > 0:
                page_type = "TEXT"
                text_pages += 1

            elif image_count > 0:
                page_type = "IMAGE"
                image_pages += 1

            else:
                page_type = "EMPTY_OR_UNKNOWN"
                empty_pages += 1

            print(
                f"Page {page_number}: "
                f"Type={page_type}, "
                f"Characters={character_count}, "
                f"Images={image_count}"
            )

        print("\nInspection Summary")
        print("Text pages:", text_pages)
        print("Mixed pages:", mixed_pages)
        print("Image pages:", image_pages)
        print("Empty or unknown pages:", empty_pages)


def main():

    pdf_files = sorted(RAW_DIR.glob("*.pdf"))

    print("Total PDF files:", len(pdf_files))

    for file_path in pdf_files:

        try:
            inspect_pdf(file_path)

        except Exception as error:
            print("Inspection failed:", error)


if __name__ == "__main__":
    main()
