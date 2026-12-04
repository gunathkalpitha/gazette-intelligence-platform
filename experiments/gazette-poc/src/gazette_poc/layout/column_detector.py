"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from collections import Counter


def classify(page):
    lines = page['lines']
    hint = page['column_hint']
    left, right = hint.get('left_boundary'), hint.get('right_boundary')
    blocks = page['text_blocks']
    strong = hint.get('strong_two_column_candidate', False)
    lb = [b['bbox'] for b in blocks if left is not None and b['bbox'][2] <= left + .5]
    rb = [b['bbox'] for b in blocks if right is not None and b['bbox'][0] >= right - .5]
    overlap = 0
    top = bottom = None
    if strong and lb and rb:
        a, b = min(x[1] for x in lb), max(x[3] for x in lb)
        c, d = min(x[1] for x in rb), max(x[3] for x in rb)
        overlap = max(0, min(b,d)-max(a,c))/max(1,min(b-a,d-c))
        top, bottom = min(a,c), max(b,d)
    two = bool(strong and overlap >= .5 and right > left)
    for line in lines:
        x0,y0,x1,y1 = line['bbox']
        y = line['baseline']
        if not two:
            region, column = 'GENERAL', 'NONE'
        elif y < top:
            region, column = 'HEADER', 'NONE'
        elif y > bottom + 1:
            region, column = 'FOOTER', 'NONE'
        elif x1 <= left + .5:
            region, column = 'BODY', 'LEFT'
        elif x0 >= right - .5:
            region, column = 'BODY', 'RIGHT'
        else:
            region, column = 'BODY', 'UNRESOLVED'
        line['layout_region'] = region
        line['layout_column'] = column
    page['layout'] = dict(type='TWO_COLUMN' if two else 'GENERAL_OR_MIXED', body_top=top if two else None, body_bottom=bottom if two else None, vertical_overlap=round(overlap,4), gutter=[left,right] if two else None, counts=dict(Counter(l['layout_region']+':'+l['layout_column'] for l in lines)), review_required=not two or any(l['layout_column']=='UNRESOLVED' for l in lines))
    return page
