"""Dutch-only visual layout refinement. Coordinates are PDF points, never screen pixels.
The detector is deliberately conservative: uncertain regions remain reviewable rather
than being erased as if they were known printed text. No page-specific templates.
"""
from __future__ import annotations
import re
import statistics
from collections import defaultdict
import cv2
import numpy as np
import pymupdf
from . import analyze as a
from . import dutch_scan as scan
from .model import Line, Word

TAG = re.compile(r'</?[bi]>')
COMPANY = re.compile(r'\b(?:B\.?\s*V\.?|N\.?\s*V\.?|Ltd\.?|Limited|GmbH|LLC|Inc\.?|PLC)\s*$', re.I)
CONTACT = re.compile(r'^(?:https?://|www\.|[\w.+-]+@|(?:T|Tel|Fax)\s*[:.]\s*\+?\d)', re.I)

def area(box):
    return max(0,box[2]-box[0])*max(0,box[3]-box[1])

def contains(outer,inner,tol=0):
    return all((outer[0]-tol<=inner[0],outer[1]-tol<=inner[1],outer[2]+tol>=inner[2],outer[3]+tol>=inner[3]))

def colored_cells(img, width, height):
    """Detect solid rectangular coloured regions, including borderless cell fills.
    Avoid interpreting photos, coloured ink or long thin decorative lines as cells.
    """
    h,w=img.shape[:2]; s=w/width
    small=cv2.resize(img,(max(1,round(width*2)),max(1,round(height*2))),interpolation=cv2.INTER_AREA)
    hsv=cv2.cvtColor(small,cv2.COLOR_RGB2HSV)
    result=[]
    for hue in range(0,180,15):
        # Hue bins plus a minimum saturation; close small text holes.
        mask=cv2.inRange(hsv,np.array([hue,25,45],np.uint8),np.array([min(hue+14,179),255,255],np.uint8))
        mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((7,7),np.uint8))
        mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
        n,_,stats,_=cv2.connectedComponentsWithStats(mask)
        for x,y,ww,hh,ar in stats[1:]:
            if ww<36 or hh<12 or ar/(ww*hh)<.76: continue
            r=(x*width/small.shape[1],y*height/small.shape[0],(x+ww)*width/small.shape[1],(y+hh)*height/small.shape[0])
            if area(r)>width*height*.45:continue
            # Decorative rules and very tall narrow shapes are not text containers.
            if ww/hh<.18 or hh/ww<.035:continue
            if any(contains(q,r,2) and area(q)<area(r)*1.3 for q in result):continue
            result.append(r)
    return sorted(result,key=area)

def merge_cells(native, colored):
    out=list(native)
    for c in colored:
        # A real ruled cell takes precedence over a colour fill.
        if not any(area(pymupdf.Rect(c)&pymupdf.Rect(q))>.65*min(area(c),area(q)) for q in out):out.append(c)
    return out

def split_words(words,cells):
    """Split OCR lines at cell boundaries and strong whitespace gutters."""
    if not words:return []
    words=sorted(words,key=lambda w:w[1][0]); groups=[]; current=[]; prev=None
    height=statistics.median(w[1][3]-w[1][1] for w in words)
    for item in words:
        cell=a._cell_of(item[1],cells)
        if prev is not None and (cell!=prev[1] or item[1][0]-prev[0][1][2]>max(7,2.1*height)):
            groups.append(current);current=[]
        current.append(item);prev=(item,cell)
    if current:groups.append(current)
    return groups

def _ink_colour(img,box,width):
    s=img.shape[1]/width; x,y,X,Y=[round(v*s) for v in box]; crop=img[max(0,y):max(0,Y),max(0,x):max(0,X)]
    if not crop.size:return 0
    pixels=crop.reshape(-1,3).astype(np.float32)
    bg=np.median(pixels,axis=0); dist=np.linalg.norm(pixels-bg,axis=1)
    ink=pixels[dist>=max(25,np.percentile(dist,82))]
    if not len(ink):return 0
    rgb=np.median(ink,axis=0).astype(int)
    return int(rgb[0])*65536+int(rgb[1])*256+int(rgb[2])

def key_for_brand(text,box):
    return (re.sub(r"\s+"," ",text).casefold(),round(box[0]/12),round(box[1]/12))

def _protected(text,box,pm,repeated):
    text=TAG.sub('',text).strip()
    # Never hard-code a company name or page number. Only protect unambiguous standalone identifiers.
    if (CONTACT.search(text) and (box[1]<pm.height*.17 or len(text.split())<=2)) or re.fullmatch(r'\d+\s*/\s*\d+',text):return True
    if COMPANY.search(text) and box[1]<pm.height*.17 and key_for_brand(text,box) in repeated:return True
    # Repeated short branding at the top of multiple pages, not repeated body headings.
    key=(re.sub(r'\s+',' ',text).casefold(),round(box[0]/12),round(box[1]/12))
    return box[1]<pm.height*.17 and key in repeated and (len(text.split())<=3 or CONTACT.search(text))

def repeated_branding(model):
    seen=defaultdict(set)
    for pm in model.pages:
        for p in pm.paragraphs:
            t=TAG.sub('',p.source).strip()
            if p.bbox[1]<pm.height*.17 and 0<len(t.split())<=3:
                seen[(re.sub(r'\s+',' ',t).casefold(),round(p.bbox[0]/12),round(p.bbox[1]/12))].add(pm.number)
    return {k for k,v in seen.items() if len(v)>=3}

def _new_lines(ocr,cells,img,pm,repeated):
    lines=[]; rejected=0; protected=[]
    for l in ocr:
        for group in split_words(l['words'],cells):
            box=scan._union([w[1] for w in group]); text=' '.join(w[0] for w in group)
            if not contains((0,0,pm.width,pm.height),box,.5):continue
            if _protected(text,box,pm,repeated):protected.append(box);continue
            # Keep modest-confidence printed text for review, but not isolated OCR speckles.
            conf=statistics.mean(w[2] for w in group)
            if conf<65 or not any(c.isalnum() for c in text):rejected+=1;continue
            cell=a._cell_of(box,cells); size=max(4,statistics.median(w[1][3]-w[1][1] for w in group)*1.25)
            words=[Word(t,b,size,color=_ink_colour(img,b,pm.width),cell=cell) for t,b,_ in group]
            lines.append(Line(words,box,box[3]-.12*size,size,cell))
    return lines,rejected,protected

def _restrict(pm):
    """Infer recurring whitespace gutters and bound each region to its own column.
    Use several independent rows as evidence; do not infer a table from one gap.
    """
    ps=pm.paragraphs; votes=defaultdict(set)
    for p in ps:
        for q in ps:
            if p is q or q.bbox[0]-p.bbox[2]<6:continue
            y=max(p.bbox[1],q.bbox[1]); end=min(p.bbox[3],q.bbox[3])
            if end-y<min(p.size,q.size)*.35:continue
            # Vote for all plausible gutter positions, not only their midpoint.
            for x in range(int(p.bbox[2]+3)//5+1,int(q.bbox[0]-3)//5+1):votes[x].add(round(y/5))
    gutters=[x*5 for x,v in votes.items() if len(v)>=3]
    for p in ps:
        x,y,r,b=p.bbox; l,t,R,B=p.avail
        if p.cell:
            R=min(R,p.cell[2]-.5);B=min(B,p.cell[3]-.5);l=max(l,p.cell[0]+.5)
        else:
            right=[g for g in gutters if r<=g<=R];left=[g for g in gutters if l<=g<=x]
            if right:R=min(right)-1
            if left:l=max(left)+1
        # Existing ink is not cropped, even if a cell detector is slightly inaccurate.
        p.avail=(max(0,min(l,x)),max(0,min(t,y)),min(pm.width,max(r,R)),min(pm.height,max(b,B)))

def refine(doc,model,source,progress=None):
    """Keep V8 paragraph repair on ordinary scans; use region-first OCR on complex pages.
    Return notes and the set of pages requiring the V9 colour-safe cleaning path.
    """
    notes=[];repeated=repeated_branding(model); complex_pages=[];ordinary=[]
    for pm in model.pages:
        if pm.kind not in ('scanned','image_only'):
            _restrict(pm)
            if pm.skipped_lines:notes.append(f'Page {pm.number+1}: rotated native text requires review.')
            continue
        img=a.page_image(doc[pm.number],144); fills=colored_cells(img,pm.width,pm.height)
        # Large filled areas in the middle of a page indicate reports/diagrams/certificates.
        body_fills=[r for r in fills if r[1]>pm.height*.16 and r[3]<pm.height*.90]
        chars=sum(len(p.source) for p in pm.paragraphs)
        if len(pm.cells)>=3 or body_fills or chars<350 or pm.kind=='image_only':complex_pages.append((pm,fills))
        else:ordinary.append(pm)
    # Preserve V8 repair for ordinary prose. Never change the translation API or its prompts.
    if ordinary:
        from .model import DocModel
        notes.extend(scan.repair(doc,DocModel(ordinary,model.source_lang,model.target_lang),source))
    for i,(pm,fills) in enumerate(complex_pages):
        if progress:progress(pm.number+1,len(model.pages))
        try:
            ocr,img=scan._ocr(doc[pm.number],source)
            mask=scan.form_ink(img,pm,ocr)
            if mask.any():
                cleaned=cv2.inpaint(img,mask,4,cv2.INPAINT_TELEA)
                ocr,_=scan._ocr(doc[pm.number],source,cleaned)
                ocr=scan.recover_form_labels(ocr,cleaned,pm,source)
        except RuntimeError as exc:notes.append(f'Page {pm.number+1}: {exc}');continue
        cells=merge_cells(pm.cells,fills)
        lines,rejected,protected=_new_lines(ocr,cells,img,pm,repeated)
        if not lines:
            notes.append(f'Page {pm.number+1}: no confident printed text recovered; original retained for review.');continue
        old=list(pm.paragraphs)
        # Use fresh OCR for complex regions, but retain non-overlapping old text as reviewable fallback.
        # Do not import hidden OCR noise overlapping known protected artwork.
        new=a.build_paragraphs(pm.number,lines,cells,pm.rules,pm.width,pm.height,'scanned')
        for p in new:
            # Reuse the closest overlapping source style when supported by native OCR
            # evidence; sampled local colour remains authoritative for coloured cells.
            peers=[q for q in old if area(pymupdf.Rect(p.bbox)&pymupdf.Rect(q.bbox))>.5*area(p.bbox)]
            if peers:
                peer=max(peers,key=lambda q:area(pymupdf.Rect(p.bbox)&pymupdf.Rect(q.bbox)))
                p.family=peer.family;p.bold=peer.bold;p.italic=peer.italic
                # Do not automatically resolve a numeric OCR disagreement. Show the
                # affected region to the reviewer alongside the original image.
                if area(pymupdf.Rect(p.bbox)&pymupdf.Rect(peer.bbox))>.7*area(peer.bbox):
                    before=re.findall(r'\d+',peer.source);after=re.findall(r'\d+',p.source)
                    if before!=after and (before or after):
                        p.flags.append('Fresh and original OCR disagree on numerical data; verify against original page')
            p.id=f'p{pm.number}-region-{p.id.split("-")[-1]}'
            local=[l for l in lines if contains(p.bbox,l.bbox,1)]
            for ln in p.lines:
                match=[l for l in local if scan._same_line(ln['bbox'],l.bbox)]
                if match:ln['words']=[list(w.bbox) for l in match for w in l.words]
            if p.cell and not peers:p.family='sans'
            if p.cell and re.fullmatch(r'[\d\s.,€£$%+−–/()-]+',TAG.sub('',p.source)):p.align='right'
        for p in old:
            if not contains((0,0,pm.width,pm.height),p.bbox,.5) or _protected(p.source,p.bbox,pm,repeated):continue
            if any(area(pymupdf.Rect(p.bbox)&pymupdf.Rect(r))>.15*area(p.bbox) for r in protected):continue
            if any(area(pymupdf.Rect(p.bbox)&pymupdf.Rect(q.bbox))>.12*min(area(p.bbox),area(q.bbox)) for q in new):continue
            if len(TAG.sub('',p.source).strip())>=2:
                p.flags.append('Unverified original OCR text: review against source image');new.append(p)
        pm.paragraphs=new;pm.cells=cells;pm.kind='scanned'
        scan.split_numbered_rows(pm,ocr,img)
        notes.append(f'Page {pm.number+1}: region-first OCR, {len(new)} blocks, {len(cells)} cell/colour regions, {rejected} low-confidence groups omitted, {len(protected)} protected labels. Review dense/rotated image labels and handwriting.')
    for pm in model.pages:
        if pm.kind=='scanned':
            pm.paragraphs=[p for p in pm.paragraphs if not _protected(p.source,p.bbox,pm,repeated)]
            _restrict(pm)
            marks=getattr(pm,'_hw_marks',None)
            if marks is not None:
                from . import handwriting as hw
                ids=hw.garbage_ocr_blocks(pm,marks,pm._hw_scale)
                removed=hw.mark_handwriting_blocks(pm,ids)
                found=sum(m.verdict=='handwriting' for m in marks); review=len(hw.review_marks(marks))
                if found or review:
                    notes.append(f'Page {pm.number+1}: {found} handwritten mark(s) removed ({removed} misread as text); {review} uncertain pen-like mark(s) kept for review.')
    return notes

def preflight(model):
    """Avoid corrupting a table/certificate or losing text if initial fitting fails.
    Keep the original pixels/text and the proposed translation in the model. The
    editor can show and correct that translation; exporting requires the existing
    overflow warning acceptance. Never silently drop the source or translation.
    """
    from .dutch_layout import plan, bounds
    from .model import retyped
    notes=[]
    for pm in model.pages:
        for p in pm.paragraphs:
            if not retyped(p,pm.kind,model.retype_all) or not p.target or p.edited:continue
            reason=None
            try:
                fit=plan(p,p.target,pm)
                if p.cell and (fit.overflow or not contains(p.cell,bounds(fit),.5)):
                    reason='Translation cannot fit within the detected cell at a readable size'
                elif any(w>fit.right-(fit.x_first if i==0 else fit.x_rest)+.01 for i,(_,w) in enumerate(fit.lines)):
                    reason='A translated word exceeds the locked source width'
                elif fit.overflow:
                    actual=pymupdf.Rect(bounds(fit))
                    if any(q is not p and actual.intersects(pymupdf.Rect(q.bbox)) and area(actual & pymupdf.Rect(q.bbox))>2 for q in pm.paragraphs) or any(actual.intersects(pymupdf.Rect(r)) for r in pm.protected):
                        reason='Translation would overlap another original block or protected region'
            except ValueError as exc:reason=str(exc)
            if reason:
                message=f'Page {pm.number+1}, {p.id}: {reason}. Original text retained in PDF; translated text available in editor for correction.'
                p.fit={'layout_deferred':True,'overflow':True,'size':p.size,'scale':1,'box':list(p.bbox),'lines':len(p.lines),'kept':True}
                p.flags.append(message);notes.append(message)
    return notes


def completeness(model):
    """Expose untranslated/failed regions; unchanged names are not automatically errors."""
    notes=[]
    for pm in model.pages:
        for p in pm.paragraphs:
            if p.rich and p.rich.get('deleted'):continue
            src=TAG.sub('',p.source).strip(); dst=TAG.sub('',p.target or '').strip()
            if not re.search(r'[^\W\d_]{2,}',src):continue
            if not p.target or (src.casefold()==dst.casefold() and not _protected(src,p.bbox,pm,set())):
                message='Translation unchanged or missing; verify whether this is protected text or untranslated content'
                if message not in p.flags:p.flags.append(message)
            if p.flags:
                notes.append(f'Page {pm.number+1}, {p.id}: '+ '; '.join(p.flags))
    return notes
