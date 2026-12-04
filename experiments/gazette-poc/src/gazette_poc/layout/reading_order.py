"""Finalized POC processing; provenance is recorded in docs/cleanup_report.md."""
from collections import Counter


def resolve(page):
    lines = page['lines']
    before = Counter(l['line_id'] for l in lines)
    def geo(l): return (l['baseline'],l['bbox'][0],l['line_id'])
    unresolved = [l for l in lines if l['layout_column']=='UNRESOLVED']
    two = page['layout']['type']=='TWO_COLUMN'
    if two and not unresolved:
        rank = {('HEADER','NONE'):0,('BODY','LEFT'):1,('BODY','RIGHT'):2,('FOOTER','NONE'):3}
        ordered = sorted(lines,key=lambda l:(rank[(l['layout_region'],l['layout_column'])],*geo(l)))
        method = 'HEADER_LEFT_RIGHT_FOOTER'
    else:
        ordered = sorted(lines,key=geo)
        method = 'GEOMETRIC_FALLBACK'
    assert before == Counter(l['line_id'] for l in ordered) and all(n==1 for n in before.values())
    for i,l in enumerate(ordered): l['reading_index']=i
    page['lines']=ordered
    page['reading_order']=dict(method=method,line_count=len(lines),coverage_rate=100.0 if lines else None,unresolved_lines=len(unresolved),review_required=method=='GEOMETRIC_FALLBACK')
    return page
