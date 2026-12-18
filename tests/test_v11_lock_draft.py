import copy, pathlib,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'backend'))
import pymupdf,numpy as np
from app.engine.model import DocModel,Page,Paragraph
from app.engine.layout_lock import header_regions,exclude_header
from app.engine.dutch_layout import plan
from app.engine.editor_draft import read,write
from app.engine.rich_editor import validate_edit,draw
from app.engine.clean import make_clean

def p(id,box,text):return Paragraph(id,0,box,box,text,[{'bbox':box,'baseline':box[3]-2}],10,pitch=12)
class V11(unittest.TestCase):
    def test_header_excluded_and_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=pathlib.Path(tmp)/'a.pdf'; b=pathlib.Path(tmp)/'b.pdf'
            with pymupdf.open() as doc:
                pg=doc.new_page(width=300,height=400);pg.draw_rect((0,0,300,50),fill=(.2,.6,.8));pg.insert_text((20,25),'www.example.test');pg.insert_text((20,82),'Printed body');doc.save(a)
            with pymupdf.open(a) as doc:
                pm=Page(0,300,400,'scanned',[p('head',(20,12,130,28),'www.example.test'),p('name',(150,12,230,28),'Company'),p('body',(20,69,170,86),'Printed body')]);m=DocModel([pm],'nl','en');r,_=header_regions(doc,m);pm.protected=[r[0]];exclude_header(pm);self.assertEqual([q.id for q in pm.paragraphs],['body']);pm.paragraphs[0].target='Translated body';make_clean(str(a),m,str(b));
                with pymupdf.open(b) as out:
                    x=doc[0].get_pixmap(dpi=300,alpha=False);y=out[0].get_pixmap(dpi=300,alpha=False);rows=int(r[0][3]*300/72)-2;self.assertEqual(x.width,y.width);self.assertEqual(x.samples[:rows*x.stride],y.samples[:rows*y.stride])
    def test_draft_deleted_and_history_survive_reload(self):
        q=p('a',(10,60,150,80),'Tekst');pm=Page(0,200,300,'scanned',[q]);m=DocModel([pm],'nl','en');base={'html':'Original','box':[10,60,150,80],'size':10};edit={**base,'html':'Edited','deleted':True};
        with tempfile.TemporaryDirectory() as t:
            path=pathlib.Path(t);write(path,m,{'current':[['a',edit]],'undo':[[['a',base]]],'redo':[]});d=read(path,m);self.assertTrue(d['current'][0][1]['deleted']);self.assertEqual(d['undo'][0][0][1]['html'],'Original');self.assertIsNone(q.rich)
            m.source_lang='it';
            with self.assertRaises(ValueError):write(path,m,{'current':[['a',edit]]})
    def test_compact_history_and_legacy_migration(self):
        q=p('a',(10,60,150,80),'Tekst');pm=Page(0,200,300,'digital',[q]);m=DocModel([pm],'nl','en')
        base={'html':'Original','box':[10,60,150,80],'size':10};edit={**base,'html':'Changed'}
        with tempfile.TemporaryDirectory() as t:
            path=pathlib.Path(t);write(path,m,{'current':[['a',edit]],'undo':[{'changes':[['a',base]]}],'redo':[],'pending_export':True})
            self.assertTrue((path/'editor_draft.json.gz').exists());d=read(path,m);self.assertEqual(d['undo'][0][0][1]['html'],'Original');self.assertTrue(d['pending_export'])
    def test_no_automatic_shrink(self):
        q=p('a',(10,60,100,75),'Tekst');pm=Page(0,200,300,'digital',[q]);r=plan(q,'A long translation with enough words to overflow the original rectangle.',pm);self.assertTrue(r.overflow);self.assertEqual(r.fs,10)
    def test_header_blocks_manual_move(self):
        q=p('a',(10,60,150,80),'Tekst');pm=Page(0,200,300,'digital',[q],protected=[(0,0,200,50)])
        with self.assertRaisesRegex(ValueError,'letterhead'):validate_edit({'rich':{'html':'x','box':[10,20,150,40]}},q,pm)
if __name__=='__main__':unittest.main()
