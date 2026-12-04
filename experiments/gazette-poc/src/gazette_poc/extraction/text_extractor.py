"""Direct extraction, retaining original POC flags, sorting and bounding boxes."""


def extract_page(page):
    text = page.get_text("text", sort=True).strip()
    blocks = [{"block_number": b[5], "bbox": list(b[:4]), "text": b[4].strip()} for b in page.get_text("blocks", sort=True) if b[6] == 0]
    return {"page_index": page.number, "page_number": page.number + 1, "width": page.rect.width, "height": page.rect.height, "character_count": len(text), "text": text, "blocks": blocks}
