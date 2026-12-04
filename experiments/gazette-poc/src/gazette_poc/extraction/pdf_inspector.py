"""Inspect PDF objects; embedded image references do not establish visibility."""


def inspect_page(page):
    text = page.get_text().strip()
    image_count = len(page.get_images())
    kind = "MIXED" if text and image_count else "TEXT" if text else "IMAGE" if image_count else "EMPTY_OR_UNKNOWN"
    return {"page_number": page.number + 1, "type": kind, "character_count": len(text), "image_count": image_count}
