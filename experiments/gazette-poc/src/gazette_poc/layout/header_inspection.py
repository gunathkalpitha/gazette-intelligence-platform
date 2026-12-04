"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
import re
import pymupdf
DATE = re.compile(r"\b\d{4}[.\-/]\d{2}[.\-/]\d{2}\b")


def inspect(page, header_bottom):
    clip = pymupdf.Rect(
        0,
        0,
        page.rect.width,
        header_bottom
    )
    spans = []
    for s in page.get_texttrace():
        box = pymupdf.Rect(s["bbox"])
        if not box.intersects(clip):
            continue
        chars = [
            c for c in s["chars"]
            if pymupdf.Rect(c[3]).intersects(clip)
        ]
        text = "".join(
            chr(c[0]) for c in chars
        )
        spans.append({
            "text": text,
            "font": s["font"],
            "bbox": list(box),
            "seqno": s.get("seqno"),
            "render_type": s.get("type"),
            "opacity": s.get("opacity"),
            "dates": DATE.findall(text),
            "invisible_hint": (
                s.get("type") == 3
                or s.get("opacity") == 0
            ),
            "glyphs": [
                {
                    "unicode": c[0],
                    "gid": c[1],
                    "origin": list(c[2]),
                    "bbox": list(c[3])
                }
                for c in chars
            ]
        })
    # Inspect objects painted after each text span.
    drawings = page.get_bboxlog()
    for s in spans:
        box = pymupdf.Rect(s["bbox"]) & clip
        s["later_overlapping_objects"] = [
            {
                "seqno": i,
                "type": t,
                "bbox": list(b)
            }
            for i, (t, b) in enumerate(drawings)
            if (
                s["seqno"] is not None
                and i > s["seqno"]
                and pymupdf.Rect(b).intersects(box)
            )
        ]
    raw = page.get_text(
        "text",
        clip=clip
    )
    return {
        "page_number": page.number + 1,
        "header_bottom": header_bottom,
        "raw_text": raw,
        "dates": DATE.findall(raw),
        "spans": spans,
        "invisible_hint_count": sum(
            s["invisible_hint"]
            for s in spans
        )
    }
