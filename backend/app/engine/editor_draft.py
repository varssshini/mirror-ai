"""Persist Dutch editor drafts independently of rendering (atomic replacement)."""
import json, time, os, tempfile, gzip
from .rich_editor import validate_edit
from ..languages.features import advanced as direction

def read(job_dir, model):
    if not direction(model.source_lang,model.target_lang):raise ValueError('Drafts are only available for Dutch-English jobs')
    path=job_dir/'editor_draft.json'
    compressed=job_dir/'editor_draft.json.gz'
    if compressed.exists():
        with gzip.open(compressed,'rt',encoding='utf-8') as f: return json.load(f)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None

def write(job_dir, model, data):
    if not direction(model.source_lang,model.target_lang):raise ValueError('Drafts are only available for Dutch-English jobs')
    ids={p.id:(p,pm) for pm in model.pages for p in pm.paragraphs}
    def snapshot(entries):
        if not isinstance(entries,list) or len(entries)!=len(ids):raise ValueError('Draft does not match this document')
        result=[];seen=set()
        for item in entries:
            if not isinstance(item,list) or len(item)!=2 or not isinstance(item[0],str) or item[0] not in ids or item[0] in seen:raise ValueError('Invalid draft block')
            ident,rich=item;p,pm=ids[ident]; seen.add(ident)
            d=validate_edit({'rich':rich},p,pm)
            if d is None:raise ValueError('Invalid draft formatting')
            d.pop('allow_overflow',None);result.append([ident,d])
        return result
    if not isinstance(data,dict):raise ValueError('Invalid draft')
    current=snapshot(data.get('current'))
    def expand(entry):
        if not isinstance(entry,dict): return snapshot(entry)
        base=dict(current)
        for ident,value in entry.get('changes',[]):
            if ident not in base: raise ValueError('Unknown history block')
            base[ident]=value
        return snapshot([[k,v] for k,v in base.items()])
    out={'current':current,'undo':[expand(s) for s in data.get('undo',[])[-30:]],'redo':[expand(s) for s in data.get('redo',[])[-30:]],'saved_at':time.time(),'pending_export':bool(data.get('pending_export',True))}
    fd,name=tempfile.mkstemp(prefix='draft-',suffix='.tmp',dir=job_dir)
    try:
        with os.fdopen(fd,'wb') as raw:
            with gzip.GzipFile(fileobj=raw,mode='wb') as f: f.write(json.dumps(out,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
            raw.flush();os.fsync(raw.fileno())
        os.replace(name,job_dir/'editor_draft.json.gz')
    finally:
        if os.path.exists(name):os.unlink(name)
    return out
