import hashlib
import pymupdf


def test_sha256():
    content = b"hello"

    result = hashlib.sha256(content).hexdigest()

    assert result == (
        "2cf24dba5fb0a30e26e83b2ac5b9e29e"
        "1b161e5c1fa7425e73043362938b9824"
    )


def test_pdf_creation():
    document = pymupdf.open()

    try:
        page = document.new_page()
        page.insert_text(
            (72, 72),
            "Gazette Intelligence Test"
        )

        assert document.page_count == 1
        assert "Gazette Intelligence Test" in page.get_text()

    finally:
        document.close()