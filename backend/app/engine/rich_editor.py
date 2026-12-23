"""Restricted rich text format for the Dutch editor. No arbitrary HTML is accepted."""
import html
import math
import os
import re
from html.parser import HTMLParser
import pymupdf

FONTS = {'serif':'Times','sans':'Helvetica','mono':'Courier','calibri':'Calibri'}
class Sanitizer(HTMLParser):
    tags = {'b','i','u','strong','em','span','div','p','br','ul','li','font','sup','sub'}
    def __init__(self):
        super().__init__(convert_charrefs=True); self.out=[]; self.stack=[]
    def handle_starttag(self,tag,attrs):
        if tag not in self.tags: return
        if tag=='br': self.out.append('<br>'); return
        attrs=dict(attrs); styles=[]
        for k,v in [x.split(':',1) for x in attrs.get('style','').split(';') if ':' in x]:
            k=k.strip().lower(); v=v.strip().lower().strip('"\'')
            if k=='font-family' and v in ('serif','sans-serif','monospace','times','helvetica','courier','calibri'): styles.append(f'{k}:{v}')
            elif k=='font-size' and re.fullmatch(r'\d+(?:\.\d+)?pt',v) and 4<=float(v[:-2])<=96: styles.append(f'{k}:{v}')
            elif k=='color' and re.fullmatch(r'#[0-9a-f]{6}|rgb\(\s*\d{1,3},\s*\d{1,3},\s*\d{1,3}\)',v): styles.append(f'{k}:{v}')
            elif k=='font-weight' and v in ('bold','normal','700','400'): styles.append(f'{k}:{v}')
            elif k=='font-style' and v in ('italic','normal'): styles.append(f'{k}:{v}')
            elif k=='text-decoration' and v in ('underline','none'): styles.append(f'{k}:{v}')
        if tag=='font':
            if re.fullmatch(r'#[0-9a-fA-F]{6}',attrs.get('color','')): styles.append('color:'+attrs['color'])
            if attrs.get('face') in ('serif','sans-serif','monospace','calibri'): styles.append('font-family:'+attrs['face'])
            tag='span'
        self.out.append('<'+tag+(' style="'+html.escape(';'.join(styles),quote=True)+'"' if styles else '')+'>'); self.stack.append(tag)
    def handle_endtag(self,tag):
        if tag=='font': tag='span'
        if tag in self.stack:
            while self.stack:
                t=self.stack.pop(); self.out.append('</'+t+'>')
                if t==tag: break
    def handle_data(self,data): self.out.append(html.escape(data))
    def result(self): return ''.join(self.out+['</'+t+'>' for t in reversed(self.stack)])
def sanitize(value):
    p=Sanitizer(); p.feed(value); p.close(); return p.result()

def plain(value):
    class P(HTMLParser):
        def __init__(self): super().__init__(); self.s=[]
        def handle_data(self,d): self.s.append(d)
        def handle_starttag(self,t,a):
            if t=='br': self.s.append('\n')
            if t=='li': self.s.append('• ')
        def handle_endtag(self,t):
            if t in ('p','div','li'): self.s.append('\n')
    p=P();p.feed(value);return ''.join(p.s).rstrip('\n')

def validate_edit(e,p,pm):
    d=e.get('rich')
    if d is None: return None
    if not isinstance(d,dict): raise ValueError('Invalid rich edit')
    box=d.get('box',p.bbox)
    if not isinstance(box,list) or len(box)!=4: raise ValueError('Invalid block rectangle')
    box=[float(x) for x in box]
    # PDF points may round a fraction beyond the page in the browser.
    if not all(math.isfinite(v) for v in box):
        raise ValueError(f"Block {p.id}: non-finite coordinates")
    w,h=float(pm.width),float(pm.height)
    tol=0.75
    if box[0]<-tol or box[1]<-tol or box[2]>w+tol or box[3]>h+tol:
        raise ValueError(f"Block {p.id} outside page {pm.number+1}: {box}; page {w:.2f} × {h:.2f} pt. Move or resize the block within the page.")
    box=[max(0,min(w,box[0])),max(0,min(h,box[1])),max(0,min(w,box[2])),max(0,min(h,box[3]))]
    if not (box[0]<box[2] and box[1]<box[3]):
        raise ValueError(f"Block {p.id}: invalid or empty rectangle on page {pm.number+1}")
    if any(pymupdf.Rect(box).intersects(pymupdf.Rect(r)) for r in pm.protected):
        raise ValueError(f'Block {p.id}: cannot move into protected letterhead')
    size=float(d.get('size',p.size)); spacing=float(d.get('spacing',1.15)); family=d.get('family',p.family); align=d.get('align',p.align)
    if not 4<=size<=96 or not math.isfinite(spacing) or not .75<=spacing<=3 or family not in FONTS or align not in ('left','center','right','justify'): raise ValueError('Invalid formatting')
    text=d.get('html','')
    if not isinstance(text,str) or len(text)>200000: raise ValueError('Invalid text')
    color=d.get('color',p.color)
    if not isinstance(color,int) or not 0<=color<=0xffffff: raise ValueError('Invalid colour')
    indent=float(d.get('indent',0))
    if not math.isfinite(indent) or abs(indent)>=box[2]-box[0]: raise ValueError('Invalid indentation')
    return dict(html=sanitize(text),box=box,size=size,spacing=spacing,indent=indent,allow_overflow=bool(e.get("accept_warnings")),family=family,align=align,deleted=bool(d.get('deleted')),color=color,bold=bool(d.get('bold',p.bold)),italic=bool(d.get('italic',p.italic)))

def _calibri(d,css):
    """-> (css with the Calibri files declared, insert_htmlbox arguments), or None when the block does not use Calibri."""
    if d['family']!='calibri' and 'calibri' not in d['html'].lower(): return None
    from .typeset import BASE14
    files={k[1:]:v for k,v in BASE14.items() if k[0]=='calibri'}
    if len(files)<4: return None
    faces=''.join(f"@font-face{{font-family:Calibri;src:url({os.path.basename(v)});font-weight:{'bold' if b else 'normal'};"
                  f"font-style:{'italic' if i else 'normal'}}} " for (b,i),v in files.items())
    from .calibri_pdf import without_ligatures
    archive=pymupdf.Archive()
    for path in files.values(): archive.add(without_ligatures(path),os.path.basename(path))
    return faces+css, {'archive':archive}

def draw(page,p):
    d=p.rich; box=pymupdf.Rect(d['box'])
    if d['deleted']: return {'deleted':True,'overflow':False,'size':d['size'],'scale':1}
    css=f"body {{font-family:{FONTS[d['family']]};font-size:{d['size']}pt;color:#{d['color']:06x};font-weight:{'bold' if d['bold'] else 'normal'};font-style:{'italic' if d['italic'] else 'normal'};text-align:{d['align']};line-height:{d['spacing']};text-indent:{d.get('indent',0)}pt;margin:0;padding:0;padding-left:{max(0,-d.get('indent',0))}pt}} p,div {{margin:0;padding:0}} ul {{margin:0;padding-left:1.4em}}"
    css+=' sup{font-size:62%;vertical-align:super} sub{font-size:62%;vertical-align:sub}'   # as typeset.py draws them
    fonts=_calibri(d,css)
    if fonts: css,extra=fonts
    else: extra={}
    # Fit strictly, never silently shrink. On overflow fail the save before replacing PDF.
    spare,scale=page.insert_htmlbox(box,d['html'],css=css,scale_low=1,**extra)
    if spare<0:
        if not d.get('allow_overflow'):
            raise ValueError(f'Block {p.id} overflows. Resize it or accept the layout warning.')
        # User-approved overflow may extend downwards but never outside the page.
        # Keep the edited geometry and font size intact; report the rendered extent.
        expanded=pymupdf.Rect(box.x0,box.y0,box.x1,page.rect.height-0.1)
        spare,scale=page.insert_htmlbox(expanded,d['html'],css=css,scale_low=1,**extra)
        if spare<0:
            raise ValueError(f'Block {p.id} cannot fit on this page without losing text. Resize it or reduce its font size.')
        return {'overflow':True,'size':d['size'],'scale':scale,'box':[box.x0,box.y0,box.x1,expanded.y1-spare]}
    return {'overflow':False,'size':d['size'],'scale':scale,'box':list(box)}
