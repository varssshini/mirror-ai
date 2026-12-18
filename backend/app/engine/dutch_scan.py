"""Dutch-English scan repair, isolated from the legacy language pipelines.

Use a second OCR pass for printed text, not as authority for handwritten marks.
Preserve the source image, original boxes and graphical regions wherever possible.
"""
from __future__ import annotations
import csv, io, os, re, shutil, statistics, subprocess
from collections import defaultdict
from functools import lru_cache
import cv2
import numpy as np
import pymupdf
from .model import Paragraph

DPI=300
LABEL=re.compile(r"^(?:paraaf\s+(?:huurder|verhuurder|partijen)|handtekening(?:\s+\w+)?|(?:landlord|tenant)(?:['’]s)?\s+(?:initials|signature)|initials|signature)\s*:?$",re.I)
MARKER=re.compile(r"^\d{1,3}[.)]?$",re.I)
TAGS=re.compile(r'</?[bi]>')

def _plain(t): return TAGS.sub('',t)
def _rect(t): return pymupdf.Rect(t)
def _union(boxes):
    r=_rect(boxes[0])
    for b in boxes[1:]: r|=_rect(b)
    return tuple(r)

def _ocr(page,source, cleaned=None):
    exe=os.getenv('TESSERACT_CMD') or shutil.which('tesseract') or r'C:\Program Files\Tesseract-OCR\tesseract.exe'
    lang='nld' if source=='nl' else 'eng'
    try:
        langs=subprocess.run([exe,'--list-langs'],capture_output=True,text=True,timeout=15,check=True).stdout.split()
        if lang not in langs: raise RuntimeError('Missing OCR language '+lang)
        if source=='nl' and 'eng' in langs: lang+='+eng'
        pix=page.get_pixmap(dpi=DPI,alpha=False,annots=False)
        result=subprocess.run([exe,'stdin','stdout','-l',lang,'--psm','11','tsv'],input=(cv2.imencode('.png',cv2.cvtColor(cleaned,cv2.COLOR_RGB2BGR))[1].tobytes() if cleaned is not None else pix.tobytes('png')),capture_output=True,timeout=120,check=True)
    except (OSError,RuntimeError,subprocess.SubprocessError) as e:
        raise RuntimeError('Dutch scan verification unavailable: install Tesseract with Dutch (nld) and English (eng) data, or set TESSERACT_CMD. '+str(e)) from e
    scale=72/DPI; groups=defaultdict(list)
    for row in csv.DictReader(io.StringIO(result.stdout.decode('utf-8',errors='replace')),delimiter='\t',quoting=csv.QUOTE_NONE):
        text=(row.get('text') or '').strip()
        if row['level']!='5' or not text: continue
        x,y,w,h=(int(row[k]) for k in ('left','top','width','height'))
        if w<=0 or h<=0: continue
        groups[tuple(row[k] for k in ('block_num','par_num','line_num'))].append((text,(x*scale,y*scale,(x+w)*scale,(y+h)*scale),float(row['conf'])))
    lines=[]
    for words in groups.values():
        words=sorted(words,key=lambda w:w[1][0]); text=' '.join(w[0] for w in words); box=_union([w[1] for w in words]); conf=statistics.mean(w[2] for w in words)
        if conf>=65 and any(c.isalnum() for c in text): lines.append(dict(text=text,box=box,words=words,conf=conf))
    img=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,pix.n)[:,:,:3].copy()
    return lines,img

@lru_cache(maxsize=2048)
def _template(word,font):
    with pymupdf.open() as doc:
        f=pymupdf.Font(font); p=doc.new_page(width=max(40,f.text_length(word,fontsize=24)+12),height=44)
        p.insert_text((4,30),word,fontname=font,fontsize=24)
        pix=p.get_pixmap(dpi=144,colorspace=pymupdf.csGRAY,alpha=False)
        a=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width)<180
    yy,xx=np.where(a)
    return a[yy.min():yy.max()+1,xx.min():xx.max()+1].astype(np.uint8) if len(yy) else np.zeros((1,1),np.uint8)

def _crop_mask(img,box):
    x,y,X,Y=[round(v*DPI/72) for v in box]; a=cv2.cvtColor(img[max(y,0):Y,max(x,0):X],cv2.COLOR_RGB2GRAY)
    if not a.size: return None
    mask=(a<175).astype(np.uint8); yy,xx=np.where(mask)
    if len(yy)<8:return None
    return mask[yy.min():yy.max()+1,xx.min():xx.max()+1]

def _score(a,b):
    # Compare shape, including width/height ratio; tolerate scan resolution and kerning.
    h,w=a.shape; bh,bw=b.shape
    if not h or not w:return 0
    a=cv2.resize(a.astype(np.float32),(96,32)); b=cv2.resize(b.astype(np.float32),(96,32))
    a=cv2.GaussianBlur(a,(3,3),.6); b=cv2.GaussianBlur(b,(3,3),.6)
    return float(2*(a*b).sum()/max((a*a).sum()+(b*b).sum(),1))-.08*abs(np.log((w/h)/(bw/bh)))

FAMILIES={'serif':('tiro','tibo'),'sans':('helv','hebo'),'mono':('cour','cobo')}
def _family(lines,img):
    words=[w for l in lines for w in l['words'] if w[2]>=85 and re.fullmatch(r'[A-Za-zÀ-ÿ]{5,14}',w[0])]
    if not words:return None
    # Evenly sample the page body, rather than allowing a letterhead to set the body font.
    words=words[::max(1,len(words)//25)][:28]; scores=defaultdict(list)
    for text,box,_ in words:
        a=_crop_mask(img,box)
        if a is None:continue
        for family,fonts in FAMILIES.items():scores[family].append(max(_score(a,_template(text,f)) for f in fonts))
    if not scores:return None
    ranks=sorted(((statistics.mean(v),k) for k,v in scores.items()),reverse=True)
    return ranks[0][1] if ranks[0][0]-ranks[1][0]>.008 else None

def _styled(line,img,family):
    # Infer individual bold runs only when the glyph shape supports it. This is an estimate, not font metadata.
    parts=[]; fonts=FAMILIES[family]
    for t,b,c in line['words']:
        a=_crop_mask(img,b); bold=False
        if a is not None and len(t)>=3 and c>=80 and any(ch.isalpha() for ch in t):
            normal,heavy=(_score(a,_template(t,f)) for f in fonts)
            bold=heavy>normal+.065 and heavy>.58
        parts.append('<b>'+t+'</b>' if bold else t)
    return ' '.join(parts).replace('</b> <b>',' ')

def _same_line(a,b):
    a,b=_rect(a),_rect(b); inter=a&b
    return inter.height>0 and inter.height>=.45*min(a.height,b.height) and inter.width>=.40*min(a.width,b.width)

def _new_para(pm,box,text,size,family,baseline,ident):
    return Paragraph(id=ident,page=pm.number,bbox=box,avail=box,source=text,lines=[{'bbox':box,'baseline':baseline}],size=size,family=family,pitch=size*1.2,align='left')

def form_ink(img, pm, lines=None):
    """Blue pen in detected signing regions; never globally erase blue artwork."""
    h,w=img.shape[:2]; scale=w/pm.width
    entries=[(p.source,p.bbox) for p in pm.paragraphs]
    entries += [(l['text'],l['box']) for l in (lines or [])]
    zones=[]
    for text,box in entries:
        t=_plain(text).casefold()
        if re.search(r'(?:opgemaakt.*getekend|drawn up.*signed|aldus.*getekend|duly represented by|vertegenwoordigd door)',t):
            # Stop at the next annex heading, or after a limited signing area.
            end=min([b[1] for x,b in entries if b[1]>box[3] and re.match(r'\s*(?:<b>)?(?:bijlagen|annexes|attachments)\s*:',x,re.I)]+[box[3]+pm.height*.28,pm.height])
            zones.append((box[3],end))
        if re.search(r'\b(?:paraaf|initials|signature)\b',t) and box[1]>pm.height*.65:
            zones.append((box[1]-2,pm.height))
    rgb=img.astype(np.int16);r,g,b=rgb[:,:,0],rgb[:,:,1],rgb[:,:,2]
    blue=((b-r>12)&(g-r>3)&(r<240)).astype(np.uint8)*255
    allowed=np.zeros((h,w),np.uint8)
    for y,Y in zones:allowed[max(0,int(y*scale)):min(h,int(Y*scale))]=255
    blue=cv2.bitwise_and(blue,allowed)
    # Protect colour-filled cells, which may contain printed blue text/graphics.
    for x,y,X,Y in pm.cells:blue[max(0,int(y*scale)):min(h,int(Y*scale)),max(0,int(x*scale)):min(w,int(X*scale))]=0
    grown=cv2.dilate(blue,np.ones((5,5),np.uint8));n,lab,stats,_=cv2.connectedComponentsWithStats(grown)
    mask=np.zeros_like(blue)
    for k,(x,y,ww,hh,ar) in enumerate(stats[1:],1):
        if ar>=15 and ww>=5 and hh>=3 and ar/(ww*hh)<.90:mask[lab==k]=255
    # Preserve neutral printed lines/text at crossings.
    neutral=(np.max(rgb,axis=2)-np.min(rgb,axis=2)<9)&(np.mean(rgb,axis=2)<145)
    mask[neutral]=0
    # Any ink colour, anywhere on the page: signatures, initials, dates, places and notes.
    try:
        from .handwriting import pen_mask
        pen,marks=pen_mask(img,pm,lines,return_marks=True)
        pm._hw_marks=marks; pm._hw_scale=w/pm.width
        mask=cv2.bitwise_or(mask,pen)
    except Exception:  # noqa: BLE001 - never let the detector break a translation
        import logging; logging.getLogger(__name__).exception('handwriting detection failed on page %s',getattr(pm,'number','?'))
    return mask


def recover_form_labels(lines, cleaned, pm, source):
    """OCR small isolated labels in signing areas using single-line recognition."""
    exe=os.getenv('TESSERACT_CMD') or shutil.which('tesseract') or r'C:\Program Files\Tesseract-OCR\tesseract.exe'
    lang='nld' if source=='nl' else 'eng'; scale=DPI/72
    def read(box, psm=7):
        x,y,X,Y=[round(v*scale) for v in box]
        crop=cleaned[max(0,y):min(cleaned.shape[0],Y),max(0,x):min(cleaned.shape[1],X)]
        if not crop.size:return ''
        gray=cv2.cvtColor(crop,cv2.COLOR_RGB2GRAY)
        gray=cv2.copyMakeBorder(gray,15,15,15,15,cv2.BORDER_CONSTANT,value=255)
        try:
            return subprocess.run([exe,'stdin','stdout','-l',lang,'--psm',str(psm)],input=cv2.imencode('.png',gray)[1].tobytes(),capture_output=True,timeout=15,check=True).stdout.decode(errors='replace').strip()
        except (OSError,subprocess.SubprocessError):return ''
    for l in list(lines):
        if l['conf']<90 and len(l['text'])<=3:
            b=l['box']; t=read((b[0]-3,b[1]-4,b[2]+1,b[3]+3),8)
            if t.casefold() in ('op','te','on','at','in'):
                l.update(text=t,words=[(t,b,90)],conf=90)
    # Search the matching baseline on the opposite side of a detected initials label.
    for l in list(lines):
        if not LABEL.fullmatch(l['text']):continue
        b=l['box']; left=b[0]<pm.width/2
        x=pm.width/2 if left else 0; X=pm.width if left else pm.width/2
        if any(LABEL.fullmatch(k['text']) and x<=k['box'][0]<X and abs(k['box'][1]-b[1])<5 for k in lines):continue
        region=(x,max(0,b[1]-3),X,min(pm.height,b[3]+3)); t=read(region)
        inferred=False
        if not LABEL.fullmatch(t):
            # A truncated counterpart can be inferred only from its visible prefix,
            # and must be flagged rather than silently treating OCR as exact.
            if source=='nl' and re.match(r'^paraaf\s+huurd[e]?[^a-z]*$',t.casefold()) and 'verhuurder' in l['text'].casefold():
                t='Paraaf huurder:';inferred=True
            else:continue
        # Locate actual printed glyphs on this baseline; avoid assigning the whole half-page.
        xx,yy,XX,YY=[round(v*scale) for v in region]
        gray=cv2.cvtColor(cleaned[yy:YY,xx:XX],cv2.COLOR_RGB2GRAY)
        dark=(gray<145).astype('uint8'); counts=dark.sum(axis=0); cols=np.where(counts>=2)[0]
        if not len(cols):continue
        # Ignore isolated page border by grouping nearby ink columns.
        groups=np.split(cols,np.where(np.diff(cols)>max(8,int(scale*5)))[0]+1)
        group=max(groups,key=len); sub=dark[:,group[0]:group[-1]+1]; ys,xs=np.where(sub)
        if not len(ys):continue
        bb=((xx+group[0])/scale,(yy+ys.min())/scale,(xx+group[-1]+1)/scale,(yy+ys.max()+1)/scale)
        lines.append(dict(text=t,box=bb,words=[(t,bb,90)],conf=90,inferred=inferred))
    return lines


def split_numbered_rows(pm, lines, img):
    """Use existing marker line positions to preserve one-to-one list rows."""
    for marker in list(pm.paragraphs):
        nums=re.findall(r'\[\d+\]',_plain(marker.source))
        if len(nums)<2 or len(nums)!=len(marker.lines):continue
        rows=[]
        for ln,num in zip(marker.lines,nums):
            mb=ln['bbox']; y=(mb[1]+mb[3])/2
            candidates=[l for l in lines if l['box'][0]>mb[2]+3 and abs((l['box'][1]+l['box'][3])/2-y)<max(4,marker.size*.65) and not re.fullmatch(r'\[\d+\]',l['text'])]
            if not candidates:break
            rows.append(min(candidates,key=lambda l:l['box'][0]))
        if len(rows)!=len(nums) or len({id(l) for l in rows})!=len(nums):continue
        peers=[p for p in pm.paragraphs if p is not marker and any(_same_line(ln['bbox'],l['box']) for ln in p.lines for l in rows)]
        # Never drop extra lines, such as a wrapped list item, from the original model.
        if not peers or any(not any(_same_line(ln['bbox'],l['box']) for l in rows) for p in peers for ln in p.lines):continue
        for p in peers:pm.paragraphs.remove(p)
        pm.paragraphs.remove(marker)
        for i,(ln,num,l) in enumerate(zip(marker.lines,nums,rows)):
            mb=ln['bbox']; b=l['box']; size=max(4,(b[3]-b[1])*1.12); family=peers[0].family
            m=_new_para(pm,mb,num,marker.size,marker.family,ln['baseline'],marker.id+f'-num-{i}');m.translate=False;m.target=num
            t=_new_para(pm,b,_styled(l,img,family),size,family,b[3]-.12*size,marker.id+f'-row-{i}')
            t.lines[0]['words']=[list(w[1]) for w in l['words']]
            next_y=rows[i+1]['box'][1] if i+1<len(rows) else b[3]+size*.55
            t.avail=(b[0],b[1],max(b[2],min(pm.width*.94,max(p.avail[2] for p in peers))),max(b[3],next_y-.5))
            pm.paragraphs.extend([m,t])
    pm.paragraphs.sort(key=lambda p:(round(p.bbox[1]/4),p.bbox[0]))


def repair(doc,model,source):
    """Returns review notes; leaves input PDF untouched. On failed OCR retain old model and warn."""
    notes=[]
    for pm in model.pages:
        if pm.kind!='scanned':continue
        try:
            lines,img=_ocr(doc[pm.number],source)
            mask=form_ink(img,pm,lines)
            if mask.any():
                cleaned=cv2.inpaint(img,mask,4,cv2.INPAINT_TELEA)
                lines,_=_ocr(doc[pm.number],source,cleaned)
                lines=recover_form_labels(lines,cleaned,pm,source)
        except RuntimeError as e:notes.append(str(e));continue
        old=list(pm.paragraphs); used=set(); new=[]
        # OCR noise crossing the page boundary (often a logo misread as a character) is not text.
        old=[p for p in old if p.bbox[1]>=0 and p.bbox[3]<=pm.height+1 and p.bbox[0]>=0 and p.bbox[2]<=pm.width+1]
        body=[p for p in old if len(_plain(p.source).split())>=8]
        family=_family([l for l in lines if any(_same_line(l['box'],p.bbox) for p in body)],img)
        if family is None:notes.append(f'Page {pm.number+1}: scanned font family could not be identified confidently; verify typography.')
        marker_count=0; recovered=0; repaired=0
        for p in old:
            # Match fresh OCR lines to the existing paragraph's original line positions.
            selected=[]
            for ln in p.lines:
                candidates=[(i,l) for i,l in enumerate(lines) if i not in used and _same_line(ln['bbox'],l['box']) and not MARKER.fullmatch(l['text'])]
                if not candidates: continue
                i,l=max(candidates,key=lambda il:abs(_rect(ln['bbox'])&_rect(il[1]['box'])))
                selected.append((i,l,ln))
            # Only replace when each old line has a reliable counterpart. Avoid dropping source text.
            if len(selected)!=len(p.lines) or not selected:
                new.append(p);continue
            texts=[]; boxes=[]
            for i,l,ln in selected:
                used.add(i); b=l['box']; boxes.append({'bbox':b,'baseline':ln['baseline']})
                text=_styled(l,img,family or p.family)
                # A separate high-confidence margin number replaces a misread Roman-looking prefix.
                # Keep it as its own positioned block, so neither number nor paragraph indentation drifts.
                marker=None
                if ln is p.lines[0] and re.match(r'^\s*(?:I|l|1|II|\d{1,3})[.)]\s+',_plain(p.source)):
                    for j,m in enumerate(lines):
                        if j not in used and MARKER.fullmatch(m['text']) and m['conf']>=85 and 0<b[0]-m['box'][2]<25 and abs(m['box'][1]-b[1])<4:
                            marker=(j,m);break
                if marker:
                    j,m=marker;used.add(j); mb=list(m['box']);mb[2]=min(b[0]-1,mb[2]+3);mb=tuple(mb)
                    value=m['text'] if m['text'].endswith(('.',')')) else m['text']+'.'
                    number=_new_para(pm,mb,value,p.size,family or p.family,ln['baseline'],p.id+'-marker');number.translate=False;number.target=value
                    new.append(number);marker_count+=1
                texts.append(text)
            fresh=' '.join(texts)
            # Avoid OCR changing document identifiers or dates unless correcting an independently
            # located list marker. Other conflicting numerical data require human review.
            oldnums=re.findall(r'\d+',_plain(p.source));newnums=re.findall(r'\d+',_plain(fresh))
            if oldnums!=newnums:
                # Do not duplicate a separately recovered marker on numeric fallback.
                new[:]=[q for q in new if q.id!=p.id+'-marker'] if re.match(r"^\s*\d+[.)]",_plain(p.source)) else new
                if oldnums and newnums and oldnums[1:]==newnums and re.match(r'^\s*\d+[.)]',_plain(p.source)) and marker_count:pass
                else:
                    notes.append(f'Page {pm.number+1}, {p.id}: OCR numerical disagreement; existing text retained for review.');new.append(p);continue
            if _plain(fresh)!=_plain(p.source):repaired+=1
            p.source=fresh;p.lines=boxes;p.bbox=_union([l['bbox'] for l in boxes]);p.indent=0
            # Fresh printed glyph boxes cover the actual ink, including OCR misses.
            # Retain the original baseline and existing available area for translation.
            p.avail=_union([p.avail,p.bbox]);p.family=family or p.family
            new.append(p)
        # Reconnect a split first line after moving a margin clause number to its own block.
        for a in list(new):
            if a.id.endswith('-marker'):continue
            marker=next((m for m in new if m.id==a.id+'-marker'),None)
            if not marker or len(a.lines)!=1:continue
            following=next((p for p in new if p.id!=a.id and not p.id.endswith('-marker') and 0<=p.bbox[1]-a.bbox[3]<a.size*1.5 and abs(p.bbox[0]-a.bbox[0])<5),None)
            if following:
                a.source+=' '+following.source;a.lines+=following.lines;a.bbox=_union([a.bbox,following.bbox]);a.avail=_union([a.avail,following.avail]);a.pitch=following.pitch;a.align=following.align;new.remove(following)
        # Recover omitted printed labels and confident body lines, but do not retype a raster logo,
        # address, web domain, page number or decorative letterhead.
        first=min((p.bbox[1] for p in body),default=pm.height*.12);last=max((p.bbox[3] for p in body),default=pm.height*.8)
        for i,l in enumerate(lines):
            if i in used:continue
            t,b=l['text'],l['box']; r=_rect(b)
            if any(abs(r&_rect(p.bbox))>.25*abs(r) for p in new):continue
            label=LABEL.fullmatch(t)
            if not label and not(first<=b[1]<=last and l['conf']>=90 and any(c.isalpha() for c in t)):continue
            size=statistics.median([p.size for p in body]) if body else 10
            size=max(size,(b[3]-b[1])*1.08) if len(t.split())<4 else size
            if label:size=min(size,max(6,(b[3]-b[1])*1.25))
            # Room to the right is restricted to the local footer column / next block.
            p=_new_para(pm,b,re.sub(r'\s+:',':',t),size,family or 'serif',b[3]-.12*size,f'p{pm.number}-recovered-{i}')
            right=min([q.bbox[0]-3 for q in new if q.bbox[0]>b[2] and abs(q.bbox[1]-b[1])<size]+[pm.width*.94]);p.avail=(b[0],b[1],max(b[2],right),min(pm.height,b[3]+size*.7));new.append(p);recovered+=1
            if l.get('inferred'):p.flags.append('Partial form label recovered using paired label; verify against source')
        pm.paragraphs=sorted(new,key=lambda p:(round(p.bbox[1]/4),p.bbox[0]))
        split_numbered_rows(pm,lines,img)
        notes.append(f'Page {pm.number+1}: fresh printed OCR checked; {repaired} text block(s) repaired, {marker_count} clause number(s) recovered, {recovered} missing printed block(s) recovered. Font estimate: {family or "unconfirmed"}.')
        # Keep footer labels in their respective columns, not across the signature area.
        for p in pm.paragraphs:
            if LABEL.fullmatch(_plain(p.source).strip()):
                peers=[q.bbox[0]-4 for q in pm.paragraphs if q.id!=p.id and q.bbox[0]>p.bbox[2] and abs(q.bbox[1]-p.bbox[1])<p.size*1.5]
                right=min([p.avail[2],pm.width-1]+peers)
                p.avail=(p.bbox[0],max(0,p.avail[1]),max(p.bbox[2],right),min(pm.height,p.bbox[3]+p.size*.8))
    return notes


def remove_footer_ink(img,pm):
    """Conservative signature cleanup: blue pen below printed initials/signature labels.
    Do not use colour alone to erase logos, stamps, tables, or graphics elsewhere.
    Returns a mask; black/overlapping handwriting requires manual review.
    """
    mask=np.zeros(img.shape[:2],np.uint8);h,w=mask.shape;s=w/pm.width
    labels=[p for p in pm.paragraphs if LABEL.fullmatch(_plain(p.source).strip())]
    if not labels:return mask
    top=int(max(p.bbox[3] for p in labels)*s)+1
    if top>=h:return mask
    rgb=img.astype(np.int16);r,g,b=rgb[:,:,0],rgb[:,:,1],rgb[:,:,2]
    blue=((b-r>7)&(g-r>2)&(r<248)).astype(np.uint8)*255
    blue[:top]=0
    # Exclude all known printed text and rules, including page boundaries.
    for p in pm.paragraphs:
        x,y,X,Y=[int(v*s) for v in p.bbox];blue[max(0,y-3):min(h,Y+3),max(0,x-3):min(w,X+3)]=0
    for x,y,X,Y in pm.rules:
        # Short coloured horizontal strokes beneath an initials label may themselves
        # be handwriting misclassified as a rule. Preserve long page borders and
        # neutral printed rules; do not shield blue signature strokes from removal.
        x0,y0,x1,y1=max(0,int(x*s)-3),max(0,int(y*s)-3),min(w,int(X*s)+4),min(h,int(Y*s)+4)
        patch=blue[y0:y1,x0:x1]
        if max(X-x,Y-y)>.60*max(pm.width,pm.height) or not patch.any():
            patch[:]=0
    grown=cv2.dilate(blue,np.ones((9,9),np.uint8));n,lab,stats,_=cv2.connectedComponentsWithStats(grown)
    for k in range(1,n):
        x,y,ww,hh,area=stats[k];
        if area>=24 and ww>=8 and hh>=3:mask[lab==k]=255
    return mask
