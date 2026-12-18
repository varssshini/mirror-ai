"""Optional Chromium test (pip install playwright; set CHROME_PATH if required)."""
import os, pathlib, re, unittest
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright=None
ROOT=pathlib.Path(__file__).resolve().parents[1]
@unittest.skipUnless(sync_playwright and os.path.exists(os.environ.get("CHROME_PATH","/usr/bin/chromium")), "Optional Playwright/Chromium unavailable")
class Browser(unittest.TestCase):
    def delete_restore(self, page):
        # s1 is selected. Remember how it looks, delete it, prove nothing of it stays visible.
        before=page.evaluate("()=>{const e=document.querySelector('.rich-block[data-id=s1]');const r=e.getBoundingClientRect();return {html:e.innerHTML,box:[e.style.left,e.style.top,e.style.width,e.style.height],font:getComputedStyle(e).fontFamily+'|'+getComputedStyle(e).fontSize+'|'+getComputedStyle(e).lineHeight}}")
        self.assertTrue(page.locator('#rich-restore').is_disabled())
        page.locator('#rich-delete').click()
        blk=page.locator('.rich-block[data-id=s1]')
        self.assertTrue(blk.evaluate("e=>e.classList.contains('deleted')"))
        self.assertFalse(blk.is_visible(), 'deleted block must leave nothing visible in the preview')
        self.assertEqual(blk.evaluate('e=>e.textContent'),'', 'deleted block text must be gone')
        # neighbours untouched
        self.assertTrue(page.locator('.rich-block[data-id=s0]').is_visible())
        self.assertEqual(page.locator('#rich-deleted-toggle').inner_text(),'Deleted blocks (1)')
        self.assertTrue(page.locator('#rich-delete').is_disabled())
        # undo brings it back, redo deletes again
        page.locator('#undo').click();self.assertTrue(blk.is_visible());page.locator('#redo').click();self.assertFalse(blk.is_visible())
        # dedicated list + Restore
        page.locator('#rich-deleted-toggle').click()
        self.assertIn('The Landlord pays rent.',page.locator('#deleted-panel li').first.inner_text())
        page.locator('#deleted-panel .deleted-restore').first.click()
        self.assertTrue(blk.is_visible())
        after=page.evaluate("()=>{const e=document.querySelector('.rich-block[data-id=s1]');const r=e.getBoundingClientRect();return {html:e.innerHTML,box:[e.style.left,e.style.top,e.style.width,e.style.height],font:getComputedStyle(e).fontFamily+'|'+getComputedStyle(e).fontSize+'|'+getComputedStyle(e).lineHeight}}")
        self.assertEqual(before['html'],after['html']);self.assertEqual(before['font'],after['font'])
        self.assertEqual(before['box'],after['box'],'restored block must keep its position and dimensions')
        self.assertEqual(page.locator('#rich-deleted-toggle').inner_text(),'Deleted blocks (0)')
        # restore via the toolbar button on a block selected from the list
        page.locator('#rich-delete').click();self.assertFalse(blk.is_visible())
        page.locator('#deleted-panel .deleted-show').first.click()
        self.assertTrue(page.locator('#rich-restore').is_enabled())
        page.locator('#rich-restore').click();self.assertTrue(blk.is_visible())
        page.locator('#rich-deleted-toggle').click()
    def test_editor(self):
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':1000}); errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            html=(ROOT/'frontend/index.html').read_text();proof=html.split('<div class="proof" id="proof" hidden>')[1].split('</section>')[0]
            page.set_content('<style>'+(ROOT/'frontend/styles.css').read_text()+'</style><div class="proof" id="proof">'+proof)
            js=(ROOT/'frontend/dutch-editor.js').read_text().replace('export function','function',1)
            page.evaluate('''() => {'''+js+'''
            const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
            const richText=s=>s.replaceAll('<b>','<strong>').replaceAll('</b>','</strong>');
            const segments=[0,1,2].map((i)=>({id:'s'+i,page:i===2?1:0,bbox:[40,40+(i%2)*160,300,130+(i%2)*160],page_size:[400,500],source:'Originele tekst '+i,target:i===0?'The Landlord leases the property.':i===1?'The Landlord pays rent.':'Landlord third',size:12,family:'serif',color:0,align:'left',flags:[]}));
            const view={segments,page:0,pages:2,job:{id:'test'}}; window.testView=view;
            const showPage=(v,n)=>{v.richEditor.finish();v.page=n; for(const f of $$('.sheet-frame')){f.style.height='500px';f.style.width='400px';}const l=$('[data-kind=original] .boxes');l.innerHTML=segments.filter(s=>s.page===n).map(s=>`<div class="box" data-id="${s.id}" style="left:10%;top:8%;width:65%;height:18%"></div>`).join('');v.richEditor.paint();};
            attachDutch(view,{$,$$,esc:s=>s,api:async(path,opts)=>{if(opts?.method==='PUT')window.lastDraft=JSON.parse(opts.body);return {};},toast:()=>{},showPage,richText});showPage(view,0);
            window.selectWord=(id,start,end)=>{const e=$('.rich-block[data-id='+id+']');e.focus();const w=document.createTreeWalker(e,NodeFilter.SHOW_TEXT);let n=w.nextNode();const r=document.createRange();r.setStart(n,start);r.setEnd(n,end);const sel=window.getSelection();sel.removeAllRanges();sel.addRange(r);e.dispatchEvent(new MouseEvent('mouseup'));};
            }''')
            page.locator('.rich-block[data-id=s0]').click();self.assertIn('Originele tekst 0',page.locator('#seg-list').inner_text());self.assertTrue(page.locator('[data-kind=original] .box[data-id=s0]').evaluate("e=>e.classList.contains('selected')"))
            self.assertGreater(page.locator('.segments').bounding_box()['y'],page.locator('.table-light').bounding_box()['y']);
            page.evaluate("selectWord('s0',4,12)");page.locator('[data-cmd=bold]').click();self.assertEqual(page.locator('.rich-block[data-id=s0] span').inner_text(),'Landlord');self.assertEqual(page.locator('.rich-block[data-id=s0] span').evaluate('e=>getComputedStyle(e).fontWeight'),'700')
            page.locator('#rich-family').select_option('sans');page.locator('.rich-scope-dialog [value=document]').check();page.locator('.rich-scope-dialog button[value=apply]').click();page.wait_for_timeout(150);self.assertIn('sans-serif',page.locator('.rich-block[data-id=s1]').evaluate('e=>getComputedStyle(e).fontFamily'))
            page.locator('#undo').click();self.assertEqual(page.locator('.rich-block[data-id=s1]').evaluate('e=>getComputedStyle(e).fontFamily'),'serif');page.locator('#redo').click()
            # Revert by selecting the previous family, not by undoing.
            page.locator('#rich-family').select_option('serif');page.locator('.rich-scope-dialog [value=document]').check();page.locator('.rich-scope-dialog button[value=apply]').click();page.wait_for_timeout(100);self.assertEqual(page.locator('.rich-block[data-id=s1]').evaluate('e=>getComputedStyle(e).fontFamily'),'serif')
            page.evaluate("selectWord('s0',0,3)");page.locator('#rich-family').select_option('mono');page.locator('.rich-scope-dialog [value=selection]').check();page.locator('.rich-scope-dialog button[value=apply]').click();page.wait_for_timeout(100);self.assertEqual(page.locator('#rich-family').input_value(),'mono')
            page.locator('#rich-family').select_option('serif');page.locator('.rich-scope-dialog [value=selection]').check();page.locator('.rich-scope-dialog button[value=apply]').click();page.wait_for_timeout(100);self.assertEqual(page.locator('#rich-family').input_value(),'serif')

            page.locator('#rich-spacing').select_option('1.5');self.assertAlmostEqual(page.locator('.rich-block[data-id=s0]').evaluate('e=>parseFloat(getComputedStyle(e).lineHeight)/parseFloat(getComputedStyle(e).fontSize)'),1.5,places=2)
            page.locator('#rich-painter').click();page.locator('.rich-block[data-id=s1]').click();page.locator('#rich-paste').click();self.assertAlmostEqual(page.locator('.rich-block[data-id=s1]').evaluate('e=>parseFloat(getComputedStyle(e).lineHeight)/parseFloat(getComputedStyle(e).fontSize)'),1.5,places=2)
            self.delete_restore(page)
            handle=page.locator('.handle-se').bounding_box();before=page.locator('.rich-block[data-id=s1]').bounding_box();page.mouse.move(handle['x']+handle['width']/2,handle['y']+handle['height']/2);page.mouse.down();page.mouse.move(handle['x']+handle['width']/2+30,handle['y']+handle['height']/2+20,steps=4);page.mouse.up();self.assertGreater(page.locator('.rich-block[data-id=s1]').bounding_box()['width'],before['width'])
            page.locator('#rich-search-toggle').click();page.locator('#rich-find').fill('Landlord');self.assertEqual(page.locator('#rich-count').inner_text(),'3 matches');page.locator('#rich-replace').fill('Lessor');page.locator('#rich-all').click();self.assertIn('Lessor',page.locator('.rich-block[data-id=s0]').inner_text());page.locator('#undo').click();self.assertIn('Landlord',page.locator('.rich-block[data-id=s0]').inner_text());page.locator('.rich-block[data-id=s0]').click();page.evaluate("selectWord('s0',0,3)");page.locator('[data-cmd=italic]').click();self.assertEqual(page.locator('.rich-block[data-id=s0] span[style*="font-style"]').last.evaluate('e=>getComputedStyle(e).fontStyle'),'italic');page.locator('#rich-size').fill('18');page.locator('#rich-size').press('Tab');page.locator('.rich-scope-dialog [value=selection]').check();page.locator('.rich-scope-dialog button[value=apply]').click();page.wait_for_timeout(150);self.assertTrue(page.locator('.rich-block[data-id=s0]').evaluate("e=>[...e.querySelectorAll('span')].some(s=>s.style.fontSize==='18pt'&&s.textContent==='The')"));page.on('dialog',lambda d:d.accept());page.locator('#rich-reset').click();self.assertEqual(page.locator('.rich-block[data-id=s0]').inner_text(),'The Landlord leases the property.');self.assertFalse(page.locator('.rich-block[data-id=s0] span').count());page.locator('#undo').click();self.assertTrue(page.locator('.rich-block[data-id=s0] span').count());self.assertFalse(errors,errors);
            page.locator('.rich-block[data-id=s0]').click();page.locator('#rich-delete').click();page.locator('#save-progress').click();page.wait_for_function("window.lastDraft?.current.some(([id,d])=>id==='s0'&&d.deleted)");self.assertFalse(page.evaluate('window.testView.richEditor.isDirty()'));self.assertTrue(page.evaluate('window.lastDraft.undo.length>0'));browser.close()
    def test_saved_deleted_block_survives_reopen_and_restores(self):
        """Reopen from a saved draft: the deleted block is hidden, listed, and restores with its old content and box."""
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':1000}); errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            html=(ROOT/'frontend/index.html').read_text();proof=html.split('<div class="proof" id="proof" hidden>')[1].split('</section>')[0]
            page.set_content('<style>'+(ROOT/'frontend/styles.css').read_text()+'</style><div class="proof" id="proof">'+proof)
            js=(ROOT/'frontend/dutch-editor.js').read_text().replace('export function','function',1)
            page.evaluate('''() => {'''+js+'''
            const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
            const richText=s=>s;
            const segments=[0,1].map(i=>({id:'s'+i,page:0,bbox:[40,40+i*160,300,130+i*160],page_size:[400,500],source:'Origineel '+i,target:'Target '+i,size:12,family:'serif',color:0,align:'left',flags:[]}));
            const rich=(i,deleted)=>({html:'Saved text '+i,box:[41,41+i*160,299,131+i*160],size:13,spacing:1.5,indent:0,family:'sans',align:'right',color:255,bold:true,italic:false,deleted});
            const view={segments,page:0,pages:1,job:{id:'test',files:{pdf:'x'}},draft:{current:[['s0',rich(0,false)],['s1',rich(1,true)]],undo:[],redo:[],pending_export:true}};window.testView=view;
            const showPage=(v,n)=>{v.page=n;for(const f of $$('.sheet-frame')){f.style.height='500px';f.style.width='400px';}v.richEditor.paint();};
            attachDutch(view,{$,$$,esc:s=>s,api:async(path,opts)=>{if(opts?.method==='PUT')window.lastDraft=JSON.parse(opts.body);return {};},toast:()=>{},showPage,richText});showPage(view,0);
            }''')
            self.assertEqual(page.locator('#rich-deleted-toggle').inner_text(),'Deleted blocks (1)')
            self.assertFalse(page.locator('.rich-block[data-id=s1]').is_visible())
            self.assertEqual(page.locator('.rich-block[data-id=s1]').evaluate('e=>e.textContent'),'')
            self.assertTrue(page.locator('.rich-block[data-id=s0]').is_visible())
            page.locator('#rich-deleted-toggle').click();page.locator('#deleted-panel .deleted-restore').click()
            blk=page.locator('.rich-block[data-id=s1]');self.assertTrue(blk.is_visible())
            self.assertEqual(blk.inner_text(),'Saved text 1')
            self.assertEqual(blk.evaluate('e=>[e.style.left,e.style.top,e.style.fontWeight,e.style.textAlign,e.style.lineHeight]'),[f'{41/400*100}%',f'{201/500*100}%','bold','right','1.5'])
            page.locator('#save-progress').click();page.wait_for_function("window.lastDraft?.current.some(([id,d])=>id==='s1'&&d.deleted===false)")
            self.assertFalse(errors,errors);browser.close()

if __name__=='__main__':unittest.main(verbosity=2)
