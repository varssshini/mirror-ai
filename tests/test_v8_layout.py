"""V8 Dutch layout regressions; no API key required."""
import pathlib,sys,unittest,tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'backend'))
import pymupdf
from app.engine.model import Paragraph,Page,DocModel
from app.engine.dutch_layout import plan,bounds
from app.engine.rich_editor import validate_edit,draw
from app.engine.typeset import render_pdf

class LayoutTests(unittest.TestCase):
    def test_original_baseline_and_pitch(self):
        p=Paragraph('a',0,(30,40,210,75),(30,40,240,100),'source',[{'baseline':48,'bbox':[30,40,210,51]},{'baseline':63,'bbox':[30,55,210,66]}],10,pitch=15,indent=8)
        pm=Page(0,300,400,'digital',[p]);r=plan(p,'Short text.',pm)
        self.assertEqual(r.top+r.b0,48);self.assertEqual(r.pitch,15);self.assertEqual(r.x_first,38);self.assertEqual(r.fs,10)
    def test_no_expansion_across_neighbour(self):
        p=Paragraph('a',0,(30,30,150,50),(30,30,250,180),'source',[{'baseline':38,'bbox':[30,30,150,42]}],10,pitch=12)
        q=Paragraph('b',0,(30,75,250,95),(30,75,250,120),'next',[],10)
        pm=Page(0,300,400,'digital',[p,q]);r=plan(p,'This is a longer translation with a second line.',pm)
        self.assertTrue(r.overflow);self.assertEqual(r.right,150);self.assertLessEqual(bounds(r)[3],74.1)
    def test_center_anchor(self):
        p=Paragraph('a',0,(80,40,220,65),(20,40,290,100),'source',[],12,align='center',pitch=14)
        pm=Page(0,300,400,'digital',[p]);r=plan(p,'Centred heading',pm);self.assertEqual((r.x_first+r.right)/2,150)
    def test_warning_acceptance_keeps_text_and_font(self):
        p=Paragraph('a',0,(10,10,170,24),(10,10,170,24),'x',[],12);pm=Page(0,200,300,'digital',[p]);text='Every word of this sentence must remain in the document. '*3
        e={'rich':{'html':text,'box':[10,10,170,24],'size':12,'spacing':1.37}}
        p.rich=validate_edit(e,p,pm)
        with pymupdf.open() as doc:
            pg=doc.new_page(width=200,height=300)
            with self.assertRaises(ValueError):draw(pg,p)
            self.assertEqual(pg.get_text().strip(),'')
            p.rich=validate_edit({**e,'accept_warnings':True},p,pm);fit=draw(pg,p)
            self.assertTrue(fit['overflow']);self.assertEqual(p.rich['box'],[10,10,170,24]);self.assertEqual(fit['size'],12)
            self.assertEqual(' '.join(pg.get_text().split()),' '.join(text.split()))
    def test_warning_does_not_allow_page_clipping(self):
        p=Paragraph('a',0,(10,10,90,20),(10,10,90,20),'x',[],12);pm=Page(0,100,100,'digital',[p])
        p.rich=validate_edit({'accept_warnings':True,'rich':{'html':'Too long. '*100,'box':[10,10,90,20],'size':12}},p,pm)
        with pymupdf.open() as doc:
            pg=doc.new_page(width=100,height=100)
            with self.assertRaisesRegex(ValueError,'cannot fit'):draw(pg,p)
            self.assertFalse(pg.get_text().strip())
    def test_non_dutch_uses_legacy_planner(self):
        from unittest.mock import patch
        p=Paragraph('a',0,(30,30,150,55),(30,30,250,80),'test',[],12,target='Example')
        pm=Page(0,300,400,'digital',[p])
        with tempfile.TemporaryDirectory() as t:
            a,b=pathlib.Path(t)/'a.pdf',pathlib.Path(t)/'b.pdf'
            with pymupdf.open() as doc:doc.new_page(width=300,height=400);doc.save(a)
            with patch('app.engine.dutch_layout.plan',side_effect=AssertionError('Dutch planner must not run for Italian')):
                render_pdf(DocModel([pm],source_lang='it',target_lang='en'),str(a),str(b))
            self.assertTrue(b.exists())
if __name__=='__main__':unittest.main()
