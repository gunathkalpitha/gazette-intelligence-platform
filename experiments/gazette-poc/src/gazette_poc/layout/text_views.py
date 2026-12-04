"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""


def find_page(report, page_number):
    for page in report.get("pages", []):
        if page.get("page_number") == page_number:
            return page
    return None


def build_page(page, header_report):
    page_number = page["page_number"]
    paragraphs = page.get("paragraphs", [])
    lines = page.get("lines", [])
    paragraph_summary = page.get(
        "paragraph_summary", {}
    )
    reading_order = page.get(
        "reading_order", {}
    )
    header = find_page(
        header_report,
        page_number
    )
    review_reasons = []
    if reading_order.get("review_required"):
        review_reasons.append(
            "READING_ORDER_REVIEW_REQUIRED"
        )
    if paragraph_summary.get("review_required"):
        review_reasons.append(
            "PARAGRAPH_REVIEW_REQUIRED"
        )
    if header is None:
        review_reasons.append(
            "HEADER_DIAGNOSTICS_UNAVAILABLE"
        )
    else:
        # Header diagnostics are still provisional.
        # Do not automatically remove suspicious text.
        review_reasons.append(
            "HEADER_VISIBILITY_NOT_VERIFIED"
        )
        if header.get("invisible_hint_count", 0):
            review_reasons.append(
                "POSSIBLE_INVISIBLE_HEADER_TEXT"
            )
    full_text = "\n\n".join(
        paragraph["enhanced_text"]
        for paragraph in paragraphs
    )
    body_text = "\n\n".join(
        paragraph["enhanced_text"]
        for paragraph in paragraphs
        if paragraph.get("layout_region") == "BODY"
    )
    non_body_text = "\n\n".join(
        paragraph["enhanced_text"]
        for paragraph in paragraphs
        if paragraph.get("layout_region") != "BODY"
    )
    return {
        "page_number": page_number,
        "width": page.get("width"),
        "height": page.get("height"),
        "rotation": page.get("rotation", 0),
        "layout": page.get("layout", {}),
        "reading_order": reading_order,
        "line_count": len(lines),
        "paragraph_count": len(paragraphs),
        "paragraph_summary": paragraph_summary,
        "header_diagnostics": header,
        "full_text": full_text,
        "body_text": body_text,
        "non_body_text": non_body_text,
        "lines": lines,
        "paragraphs": paragraphs,
        "review_required": bool(
            review_reasons
        ),
        "review_reasons": review_reasons
    }
