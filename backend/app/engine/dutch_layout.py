"""Dutch-only layout planning. Keep original anchors and use safe whitespace first."""
from .typeset import Plan, BASE14, _font, parse_words, _wrap


def plan(p, text, pm):
    x0, top, x1, bottom = p.bbox
    ax0, _, ax1, ay1 = p.avail
    orig = max(4., p.size or 10.)
    first = p.lines[0]['baseline'] if p.lines else top + orig
    pitch0 = p.pitch if p.pitch > 0 else orig * 1.2
    # OCR repair may change the bounding rectangle while leaving the original baseline.
    first = max(top + .65 * orig, min(first, top + 1.3 * orig))
    xf = x0 + max(0,p.indent); xr = x0 + max(0,-p.indent)
    right = min(pm.width, x1); limit = min(pm.height, bottom)
    if p.align in ("center","right"):
        # Keep the original centre/right anchor rather than widening to the right.
        right = x1
    if p.cell:
        right=min(right,p.cell[2]-1); limit=min(limit,p.cell[3]-1)
    # Repaired OCR boxes can overlap old available areas. Never expand across neighbours.
    for q in pm.paragraphs:
        if q is p: continue
        l,t,r,b=q.bbox
        if t >= bottom-.5 and min(right,r)-max(min(xf,xr),l)>1:
            limit=min(limit,t-1.0)
        if l>=x1-.5 and min(bottom,b)-max(top,t)>1:
            right=min(right,l-1.0)
    right=max(min(pm.width,x1),right); limit=max(min(pm.height,bottom),limit)
    # V9: retain the cell's hard boundary during candidate selection.
    if p.cell:
        right=min(right,max(x1,p.cell[2]-.5));limit=min(limit,max(bottom,p.cell[3]-.5))
    words=parse_words(text,p.family,p.bold,p.italic)
    last=None
    # Prefer original font size and original box, then use safe free space.
    for sc in (1,):
        fs=orig*sc; space=_font(BASE14[(p.family,p.bold,p.italic)]).text_length(' ',fontsize=fs)
        pitch=max(fs*1.06,pitch0*sc)
        b0=first-top
        for edge, floor in [(right,limit)]:
            edge=min(edge,pm.width); floor=min(floor,pm.height)
            lines=_wrap(words,fs,edge-xf,edge-xr,space)
            need=top+b0+max(0,len(lines)-1)*pitch+.35*fs
            candidate=Plan(fs,lines,xf,xr,edge,top,b0,pitch,False,space)
            last=candidate
            if need<=floor+.1 and all(w<=edge-(xf if k==0 else xr)+.01 for k,(_,w) in enumerate(lines)):
                return candidate
    last.overflow=True
    if bounds(last)[3]>pm.height+.01 or any(w>pm.width-(last.x_first if k==0 else last.x_rest)+.01 for k,(_,w) in enumerate(last.lines)):
        raise ValueError(f"Page {pm.number+1}, block {p.id}: translation cannot fit inside the page at a readable size. Shorten the translation or use a larger source text area.")
    return last


def bounds(plan):
    return [min(plan.x_first,plan.x_rest),plan.top,plan.right,
            plan.top+plan.b0+max(0,len(plan.lines)-1)*plan.pitch+plan.fs*.35]
