import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'backend'))
import numpy as np,cv2
from app.engine.dutch_scan import form_ink,split_numbered_rows
from app.engine.layout_regions import completeness,_protected
from app.engine.model import Paragraph,Page,DocModel

def para(id,box,text,lines=None):
    return Paragraph(id,0,box,box,text,lines or [{'bbox':box,'baseline':box[3]}],10)

class Completeness(unittest.TestCase):
    def test_form_ink_only_in_signing_zone(self):
        im=np.full((400,400,3),255,np.uint8)
        cv2.line(im,(20,25),(120,40),(30,110,190),3)
        cv2.line(im,(20,160),(120,180),(30,110,190),3)
        cv2.line(im,(15,190),(150,190),(0,0,0),1)
        pm=Page(0,400,400,'scanned',[para('a',(10,100,200,110),'Aldus opgemaakt en getekend'),para('b',(10,200,90,210),'Bijlagen:')])
        mask=form_ink(im,pm)
        self.assertFalse(mask[:90].any());self.assertTrue(mask[145:185].any());self.assertFalse(mask[190].any())
    def test_numbered_rows(self):
        img=np.full((500,500,3),255,np.uint8)
        boxes=[(10,40,20,49),(10,53,20,62)]
        marker=para('m',(10,40,20,62),'[1] [2]',[{'bbox':b,'baseline':b[3]} for b in boxes])
        rows=[(40,40,100,49),(40,53,110,62)]
        peer=para('p',(40,40,110,62),'Eerste Tweede',[{'bbox':b,'baseline':b[3]} for b in rows])
        pm=Page(0,200,200,'scanned',[marker,peer])
        lines=[{'text':t,'box':b,'words':[(t,b,95)],'conf':95} for t,b in zip(['Eerste','Tweede'],rows)]
        split_numbered_rows(pm,lines,img)
        self.assertEqual([p.source for p in pm.paragraphs if '-row-' in p.id],['Eerste','Tweede'])
        self.assertEqual([p.source for p in pm.paragraphs if '-num-' in p.id],['[1]','[2]'])
    def test_untranslated_visible_and_company_sentence_not_excluded(self):
        p=para('x',(10,50,100,60),'Verhuurder is Stantec B.V.');p.target=p.source
        pm=Page(0,200,200,'scanned',[p]);m=DocModel([pm],'nl','en')
        self.assertFalse(_protected(p.source,p.bbox,pm,set()));self.assertTrue(completeness(m));self.assertTrue(p.flags)
if __name__=='__main__':unittest.main()
