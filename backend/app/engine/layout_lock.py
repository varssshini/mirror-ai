"""Dutch-only source geometry and letterhead protection. No translation API changes."""
import re, statistics
import pymupdf
import numpy as np
from .dutch_scan import _plain

CONTACT=re.compile(r'www\.|https?://|[\w.+-]+@[\w.-]+|\b(?:tel|fax|phone|t)\s*[:.]\s*\+?\d',re.I)
MARK=re.compile(r'^\s*(?:[•▪●·]|\d{1,3}[.)]|\[\d+\]|[ivxl]+[.)])\s+',re.I)

def header_regions(doc, model):
    """Detect contact-bearing top clusters separated from body by whitespace.
    Protect the entire full-width band, not only the OCR words. Uncertain headers
    are not guessed from a fixed page percentage or a company name."""
    result={}; notes=[]
    for pm in model.pages:
        ps=sorted((p for p in pm.paragraphs if p.bbox[1]>=0),key=lambda p:p.bbox[1])
        top=[p for p in ps if p.bbox[1]<pm.height*.22]
        seeds=[p for p in top if CONTACT.search(_plain(p.source))]
        if not seeds:continue
        bottom=max(p.bbox[3] for p in seeds); pitch=statistics.median([max(5,p.size) for p in top]) if top else 10
        for p in top:
            if p.bbox[1]<=bottom+max(8,min(20,pitch*2.2)) and len(_plain(p.source).split())<=8:bottom=max(bottom,p.bbox[3])
        nexts=[p.bbox[1] for p in ps if p.bbox[1]>bottom]
        end=min(nexts,default=pm.height*.25)
        if end-bottom<4 or bottom>pm.height*.23: 
            notes.append(f'Page {pm.number+1}: possible letterhead boundary uncertain; review original.');continue
        cutoff=bottom+min(8,(end-bottom)/2)
        result[pm.number]=(0,0,pm.width,cutoff)
    # Reuse geometrically consistent boundaries on pages with matching top text,
    # not on unrelated pages or on a first-page-only letterhead.
    for pm in model.pages:
        if pm.number in result:continue
        top=[p for p in pm.paragraphs if 0<=p.bbox[1]<pm.height*.18]
        for other in model.pages:
            if other.number not in result:continue
            r=result[other.number]; old={_plain(p.source).strip().casefold() for p in other.paragraphs if 0<=p.bbox[1]<r[3]}
            common=[p for p in top if _plain(p.source).strip().casefold() in old and len(_plain(p.source).strip())>=3]
            if len(common)>=2:
                cutoff=r[3]*pm.height/other.height
                if all(p.bbox[3]<=cutoff for p in common):result[pm.number]=(0,0,pm.width,cutoff);break
    # A coloured, graphically distinct top band may be a letterhead even when
    # no contact strings are recognised. Require a separating whitespace gap
    # and avoid protecting a long body paragraph or ordinary title.
    for pm in model.pages:
        if pm.number in result:continue
        from .analyze import page_image
        img=page_image(doc[pm.number],72); h,w=img.shape[:2]
        top=img[:int(h*.22),int(w*.04):int(w*.96)].astype(np.int16)
        chroma=(top.max(axis=2)-top.min(axis=2)>28)&(top.min(axis=2)<215)
        rows=np.flatnonzero(chroma.mean(axis=1)>.025)
        if len(rows)<5:continue
        lo,hi=int(rows[0]),int(rows[-1]); cutoff=(hi+5)*pm.height/h
        if lo>h*.10 or hi-lo<5:continue
        ps=[p for p in pm.paragraphs if 0<=p.bbox[1]<pm.height*.27]
        crossing=[p for p in ps if p.bbox[1]<cutoff and p.bbox[3]>cutoff]
        if crossing:cutoff=max(cutoff,max(p.bbox[3] for p in crossing)+2)
        body=[p for p in ps if p.bbox[1]>=cutoff]
        prior=[p for p in ps if p.bbox[1]<cutoff]
        if cutoff<pm.height*.23 and body and min(p.bbox[1] for p in body)-cutoff>=8 and all(len(_plain(p.source).split())<=8 for p in prior):
            result[pm.number]=(0,0,pm.width,cutoff)
            notes.append(f'Page {pm.number+1}: graphical letterhead protected; verify boundary.')
        else:notes.append(f'Page {pm.number+1}: possible graphical letterhead not confidently separated; review header.')
    return result,notes

def exclude_header(pm):
    if not pm.protected:return
    pm.paragraphs=[p for p in pm.paragraphs if not any(pymupdf.Rect(p.bbox).intersects(pymupdf.Rect(r)) for r in pm.protected)]

def _span_size(blocks,p):
    vals=[]
    for b in blocks:
        for l in b.get('lines',[]):
            for s in l['spans']:
                t=s['text'].strip(); r=pymupdf.Rect(s['bbox'])
                if len(t)>1 and r.intersects(pymupdf.Rect(p.bbox)) and 4<=s['size']<=60:vals.extend([s['size']]*len(t))
    return statistics.median(vals) if vals else p.size

def lock(doc,model,original):
    """Rejoin OCR fragments only when continuous baselines and matching prose
    columns provide evidence. Keep cells, separate numbered rows and headings."""
    for pm in model.pages:
        exclude_header(pm)
        if pm.kind!='scanned':continue
        page=doc[pm.number]; old=original[pm.number]; blocks=page.get_text("dict")["blocks"]; words=page.get_text("words")
        for p in pm.paragraphs:
            peer=next((q for q in old if q.id==p.id),None)
            if peer:
                p.size=round(_span_size(blocks,peer),2)
                p.font=peer.font
                # Preserve original punctuation when OCR dropped a trailing sign.
                a=_plain(peer.source).rstrip(); b=_plain(p.source).rstrip()
                if a.endswith((';',':','.')) and not b.endswith((';',':','.','?','!')):p.source+=a[-1]
                # A marker omitted by fresh OCR is still printed on the background.
                # Leave it in place; if included in the source keep its original x.
                if MARK.match(a) and not MARK.match(b):
                    p.align='left'
                if peer.bold and not p.bold:
                    p.source='<b>'+p.source+'</b>'
                # Retain the full native line bounds for erasure, including punctuation
                # which sparse OCR often omits. Source baselines remain unchanged.
                for ln in p.lines:
                    matches=[v for v in peer.lines if abs(v['baseline']-ln['baseline'])<3]
                    if matches:
                        ln['bbox']=tuple(pymupdf.Rect(ln['bbox']) | pymupdf.Rect(matches[0]['bbox']))
                p.bbox=(min(l['bbox'][0] for l in p.lines),min(l['bbox'][1] for l in p.lines),max(l['bbox'][2] for l in p.lines),max(l['bbox'][3] for l in p.lines))
                # Keep a printed bullet/number at its exact original position as
                # background ink, independent from translated paragraph text.
                m=MARK.match(a)
                if m and p.lines and peer.lines:
                    token=m.group().strip(); ln=peer.lines[0]['bbox']
                    candidates=sorted([w for w in words if abs(w[1]-ln[1])<4 and w[0]>=ln[0]-2 and w[2]<=ln[2]+2],key=lambda w:w[0])
                    if len(candidates)>1 and candidates[0][4]==token and candidates[1][0]-candidates[0][2]>3:
                        if MARK.match(b):
                            p.source=re.sub(r'^\s*(?:[•▪●·]|\d{1,3}[.)]|\[\d+\]|[ivxl]+[.)])\s+','',p.source,count=1,flags=re.I)
                        x=candidates[1][0]; oldbox=p.lines[0]['bbox'];p.lines[0]['bbox']=(max(x,oldbox[0]),*oldbox[1:])
                        p.bbox=(min(l['bbox'][0] for l in p.lines),p.bbox[1],p.bbox[2],p.bbox[3]);p.align='left';p.indent=0

        # A visibly truncated footer label paired with a complete opposite label
        # remains a review item, never a silent translation assumption.
        labels=[p for p in pm.paragraphs if re.fullmatch(r'paraaf verhuurder\s*:? ',_plain(p.source)+' ',re.I)]
        if labels:
            for p in pm.paragraphs:
                if re.fullmatch(r'paraaf huur(?:j|d|de|der)?\s*:? ',_plain(p.source)+' ',re.I) and p.bbox[1]>pm.height*.65 and any(abs(p.bbox[1]-q.bbox[1])<8 and p.bbox[0]>q.bbox[2] for q in labels):
                    p.source='Paraaf huurder:'; p.lines[0]['bbox']=(p.bbox[0],p.bbox[1],min(pm.width-12,p.bbox[2]+24),p.bbox[3]);p.flags.append('Truncated tenant initials label inferred from paired printed label; verify visually')
                    p.avail=(p.bbox[0],p.bbox[1],min(pm.width-12,max(p.avail[2],p.bbox[2]+25)),max(p.avail[3],p.bbox[3]))
        if pm.cells or any('-region-' in p.id for p in pm.paragraphs):continue
        # Use source line spacing, not per-fragment alignment, to restore prose.
        ps=sorted(pm.paragraphs,key=lambda p:(p.bbox[1],p.bbox[0])); groups=[]
        for p in ps:
            q=groups[-1][-1] if groups else None
            oldp=next((o for o in old if o.id==p.id),None)
            marker=MARK.match(_plain(oldp.source if oldp else p.source))
            if q and not marker and not p.cell and not q.cell and '-row-' not in p.id and '-num-' not in p.id:
                gap=p.lines[0]['baseline']-q.lines[-1]['baseline'] if p.lines and q.lines else 999
                # A preceding list marker may extend left of its text column.
                left=q.lines[-1]['bbox'][0] if q.lines else q.bbox[0]
                width=q.bbox[2]-q.bbox[0]
                isheading=lambda z: _plain(z.source).strip().isupper() or _plain(z.source).strip().endswith(':')
                if (0<gap<=max(q.size,p.size)*1.55 and abs(p.bbox[0]-left)<=max(4,q.size*1.9) and width>pm.width*.28 and p.bbox[2]-p.bbox[0]>pm.width*.12 and not isheading(q) and not isheading(p) and abs(p.size-q.size)<2 and p.bbox[0]<q.bbox[2]-20):
                    groups[-1].append(p);continue
            groups.append([p])
        merged=[]
        for g in groups:
            p=g[0]
            if len(g)>1:
                # Keep word-level bold on fragments that originally were bold.
                p.source=' '.join(('<b>'+q.source+'</b>') if q.bold and '<b>' not in q.source else q.source for q in g)
                p.bold=all(q.bold for q in g)
                p.lines=[l for q in g for l in q.lines]
                p.bbox=(min(q.bbox[0] for q in g),min(q.bbox[1] for q in g),max(q.bbox[2] for q in g),max(q.bbox[3] for q in g))
                p.avail=(p.bbox[0],p.bbox[1],max(q.avail[2] for q in g),max(q.avail[3] for q in g))
                p.flags=[f for q in g for f in q.flags]
            if len(p.lines)>1:
                xs=[l['bbox'][0] for l in p.lines]; bs=[l['baseline'] for l in p.lines]
                body=statistics.median(xs[1:]); tol=max(4,p.size*.65)
                if max(xs[1:])-min(xs[1:])<=tol:
                    p.align='left';p.indent=xs[0]-body
                    p.bbox=(min(xs[0],body),p.bbox[1],p.bbox[2],p.bbox[3])
                p.pitch=statistics.median([b-a for a,b in zip(bs,bs[1:]) if b>a] or [p.pitch])
                # Bound prose to the measured right edge of the original block.
                p.avail=(p.avail[0],p.avail[1],p.bbox[2],p.avail[3])
            merged.append(p)
        pm.paragraphs=merged
        # Keep original visual columns; do not expand across unrelated blocks.
        from .layout_regions import _restrict
        _restrict(pm)
