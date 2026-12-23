/* Dutch-English editor. Other language jobs continue using the legacy viewer. */
export function attachDutch(view, {$,$$,esc,api,toast,showPage,richText,fileReady,watchBuilding,paintNotices}) {
  if(view.richEditor)return;
  const proof=$('#proof'), viewer=$('.viewer',proof), strip=$('.segments',proof);
  proof.classList.add('dutch-proof');
  const live=document.createElement('div');live.id='rich-warnings';live.setAttribute('role','status');($('#notices')||proof).prepend(live);
  const toolbar=document.createElement('div'); toolbar.className='rich-toolbar'; toolbar.setAttribute('role','toolbar');
  toolbar.innerHTML=`<div class="rich-tools"><button data-cmd="bold" title="Bold"><b>B</b></button><button data-cmd="italic" title="Italic"><i>I</i></button><button data-cmd="underline" title="Underline"><u>U</u></button><button id="rich-sup" title="Superscript: select characters in a block, then click. Click again to undo it.">x<sup>2</sup></button><button id="rich-sub" title="Subscript: select characters in a block, then click. Click again to undo it.">x<sub>2</sub></button>
  <input id="rich-color" type="color" title="Text colour">
  </div>
  <div class="rich-tools"><button id="rich-add" title="Add a new text block: click here, then click on the page where it should go" aria-pressed="false">Add block</button><button id="rich-delete" title="Delete the selected block completely">Delete block</button><button id="rich-restore" title="Restore the selected deleted block" disabled>Restore block</button><button id="rich-deleted-toggle" aria-expanded="false">Deleted blocks (0)</button><button id="rich-move">Move</button><button id="rich-resize">Resize</button><button id="rich-reset">Reset document</button><button id="rich-exact">Exact layout</button><button id="rich-preview">PDF preview</button><button id="rich-search-toggle">Find &amp; replace</button></div>
  <div class="rich-tools rich-search" hidden><input id="rich-find" placeholder="Find" aria-label="Find"><input id="rich-replace" placeholder="Replace with" aria-label="Replace with"><button id="rich-prev">Previous</button><button id="rich-next">Next</button><button id="rich-one">Replace</button><button id="rich-all">Replace all</button><span id="rich-count" role="status">0 matches</span></div>`;
  viewer.prepend(toolbar); $('.seg-head',strip).hidden=true;
  const deletedPanel=document.createElement('div');deletedPanel.className='deleted-panel';deletedPanel.id='deleted-panel';deletedPanel.hidden=true;deletedPanel.setAttribute('role','region');deletedPanel.setAttribute('aria-label','Deleted blocks');toolbar.after(deletedPanel);
  const save=$('.seg-save',strip); toolbar.append(save); // controls never vanish when the comparison strip is hidden
  const label=document.createElement('strong');label.className='original-label';label.textContent='Original text:';strip.prepend(label);
  $('#seg-list').innerHTML='<li class="comparison-text">Click a translated block to compare its original wording.</li>';
  $('#hide-text').textContent='Hide comparison';
  const familyCSS={serif:'serif',sans:'sans-serif',mono:'monospace',calibri:'Calibri, Carlito, sans-serif'};
  const current=new Map(),saved=new Map(),applied=new Map(),baseline=new Map();const undo=[],redo=[];
  let peek=null;let adding=false;let saving=false;let draftPending=!!view.draft?.pending_export;let exact=!!view.job.files?.pdf;let selected=null,selectionState=null,typingBefore=null,matchIndex=-1,mode=null;
  let applying=null,applyNext=false,sent=null,saves=Promise.resolve();   // V45: an export or a save runs beside the editing, it never blocks it
  const clone=x=>JSON.parse(JSON.stringify(x));
  // V33 (Turkish), V34 (every editor language): the server stores an apostrophe as &#x27;, the browser writes &#39;.
  // Same character, so an untouched block restored from "Save My Progress" is not an edit and is not re-sent on Apply changes.
  const sameChars=x=>typeof x==='string'?x.replace(/&#x27;|&#39;/g,"'"):x;
  const canonical=x=>Array.isArray(x)?x.map(canonical):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])])):sameChars(x);
  const same=(a,b)=>JSON.stringify(canonical(a))===JSON.stringify(canonical(b)); const byId=id=>view.segments.find(s=>s.id===id);
  const clampBox=(box,s)=>{const [w,h]=s.page_size;const top=Math.max(0,...(s.protected||[]).map(r=>r[3]));const x=Math.max(0,Math.min(w-0.1,+box[0])),y=Math.max(top,Math.min(h-0.1,+box[1]));return [x,y,Math.max(x+0.1,Math.min(w,+box[2])),Math.max(y+0.1,Math.min(h,+box[3]))];};
  const initial=s=>({html:richText(s.target??s.source),box:s.fit?.box?[...s.fit.box]:[s.bbox[0],s.bbox[1],s.bbox[2],Math.max(s.bbox[3],s.bbox[1]+(s.pitch||1.15*(s.size||10)))],size:Math.max(4,Math.min(96,s.fit?.size||s.size||10)),spacing:Math.max(.75,Math.min(3,s.fit?.spacing||(s.pitch&&s.size?s.pitch/s.size:1.15))),indent:s.fit?.indent||0,family:s.family||'serif',align:s.align||'left',color:s.color||0,bold:!!s.bold,italic:!!s.italic,deleted:false});
  function sync(){for(const s of view.segments){if(!current.has(s.id)){const d=clone(s.rich||initial(s));delete d.allow_overflow;d.box=clampBox(d.box,s);current.set(s.id,clone(d));saved.set(s.id,clone(d));applied.set(s.id,clone(d));const base=initial(s.initial_segment||s);base.box=clampBox(base.box,s);if(s.added)base.deleted=true;baseline.set(s.id,clone(base));if(s.added&&!(s.fit&&('overflow' in s.fit)))applied.set(s.id,{...clone(d),html:d.html+'\u200b'});}}}
  function snapshot(){return clone([...current]);}
  function push(before){if(JSON.stringify(before)===JSON.stringify(snapshot()))return;undo.push(before);if(undo.length>30)undo.shift();redo.length=0;counts();}
  function act(fn){exact=false;finish();const before=snapshot();fn();push(before);paint();}
  function history(a,b){finish();if(!a.length)return;exact=false;b.push(snapshot());current.clear();for(const [k,v] of a.pop())current.set(k,v);for(const s of view.segments)if(!current.has(s.id))current.set(s.id,clone(baseline.get(s.id)));paint();}
  function dirty(){return [...current].filter(([id,d])=>!same(d,saved.get(id)));}
  function pendingExport(){return [...current].filter(([id,d])=>!same(d,applied.get(id)));}
  const saveProgress=document.createElement('button');saveProgress.id='save-progress';saveProgress.textContent='Save My Progress';saveProgress.type='button';toolbar.append(saveProgress);
  const saveStatus=document.createElement('span');saveStatus.id='draft-status';saveStatus.setAttribute('role','status');toolbar.append(saveStatus);
  function persist(){const p=saves.then(persistNow);saves=p;return p;}
  async function persistNow(){finish();const snap=snapshot(),pending=!!pendingExport().length;saving=true;saveProgress.disabled=true;try{await api(`/api/jobs/${view.job.id}/draft`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({current:snap,undo:undo.slice(-30).map(h=>({changes:h.filter(([id,d])=>!same(d,current.get(id)))})),redo:redo.slice(-30).map(h=>({changes:h.filter(([id,d])=>!same(d,current.get(id)))})),pending_export:pending})});draftPending=pending;for(const [id,d] of snap)saved.set(id,clone(d));saveStatus.textContent='Progress saved';counts();return true;}catch(e){toast(e.message,true);return false;}finally{saving=false;saveProgress.disabled=false;}}
  saveProgress.onclick=()=>persist();
  function counts(){renderDeleted();const n=dirty().length;$('#edit-count').textContent=n?`${n} unsaved block${n===1?'':'s'}`:'No changes';const btn=$('#save-edits'),more=sent&&[...current].some(([id,d])=>!same(d,sent.get(id)));btn.disabled=sent?!more||applyNext:!pendingExport().length&&!draftPending;btn.textContent=!sent?'Apply changes':applyNext?'Applying, more to follow…':more?'Apply these next':'Applying…'; if(n)saveStatus.textContent='Unsaved changes';else if(pendingExport().length)saveStatus.textContent='Saved draft — PDF not yet updated';$('#undo').disabled=!undo.length;$('#redo').disabled=!redo.length;}
  function active(){return selected? $(`.rich-block[data-id="${CSS.escape(selected)}"]`,proof):null;}
  function finish(){if(typingBefore){const old=typingBefore;typingBefore=null;push(old);}}
  function textNodes(root){const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),out=[];let n;while(n=w.nextNode())out.push(n);return out;}
  function offsets(root,r){const a=r.cloneRange();a.selectNodeContents(root);a.setEnd(r.startContainer,r.startOffset);const b=r.cloneRange();b.selectNodeContents(root);b.setEnd(r.endContainer,r.endOffset);return [a.toString().length,b.toString().length];}
  function makeRange(root,start,end){const nodes=textNodes(root);let pos=0,a=null,b=null;for(const n of nodes){const next=pos+n.length;if(a===null&&(start<next||start===next&&start===end))a=[n,Math.max(0,start-pos)];if(end<=next&&a){b=[n,Math.max(0,end-pos)];break;}pos=next;}if(!a||!b)return null;const r=document.createRange();r.setStart(...a);r.setEnd(...b);return r;}
  function capture(updateControls=true){const e=active(),s=window.getSelection();if(e&&s?.rangeCount&&e.contains(s.anchorNode)&&e.contains(s.focusNode)){const [start,end]=offsets(e,s.getRangeAt(0));selectionState={id:selected,start,end};}}
  function selectedRange(){const e=active(),r=selectionState;if(!e||!r||r.id!==selected||r.start===r.end)return null;return makeRange(e,r.start,r.end);}
  function restoreSelection(){const e=active();if(!e||current.get(selected).deleted)return null;e.focus({preventScroll:true});const r=selectedRange();if(r){const s=window.getSelection();s.removeAllRanges();s.addRange(r);}return r;}
  function select(s){if(selected!==s.id){finish();selected=s.id;selectionState=null;mode=null;}
    $$('.box',proof).forEach(e=>e.classList.toggle('selected',e.dataset.id===s.id));
    const el=document.createElement('li');el.className='comparison-text';const tmp=document.createElement('div');tmp.innerHTML=richText(s.source);el.textContent=tmp.textContent;el.title=tmp.textContent; if(s.flags?.length){el.textContent+=' — Review: '+s.flags.join('; ');el.title=el.textContent;}$('#seg-list').replaceChildren(el);
    const d=current.get(s.id);if(d){$('#rich-delete').disabled=!!d.deleted;$('#rich-restore').disabled=!d.deleted;$('#rich-color').value='#'+(d.color??s.color??0).toString(16).padStart(6,'0');}handles();}
  function scaleLayer(layer){const s=view.segments.find(x=>x.page===view.page);if(!s)return;const w=layer.parentElement.clientWidth;if(!w)return;layer.style.width=`${s.page_size[0]*4/3}px`;layer.style.height=`${s.page_size[1]*4/3}px`;layer.style.transform=`scale(${w/(s.page_size[0]*4/3)})`;layer.style.transformOrigin='top left';}
  function geometry(e,d,s){const [pw,ph]=s.page_size,[x,y,r,b]=d.box;Object.assign(e.style,{left:`${x/pw*100}%`,top:`${y/ph*100}%`,width:`${(r-x)/pw*100}%`,height:`${(b-y)/ph*100}%`});}
  function paint(){sync();const layer=$('[data-kind="translated"] .boxes',proof);if(!layer)return;scaleLayer(layer);layer.replaceChildren();layer.classList.toggle('exact-layout',exact);layer.oncontextmenu=ev=>openMenu(ev,null);layer.onclick=ev=>{if(!adding||ev.target!==layer)return;const r=layer.getBoundingClientRect();addBlock((ev.clientX-r.left)/r.width,(ev.clientY-r.top)/r.height);};const img=layer.parentElement.querySelector('img');if(img){const url=`/api/jobs/${view.job.id}/pages/${exact?'translated':'editor'}/${view.page}.jpg?w=2000&v=${view.version||''}`;if(img.getAttribute('src')!==url)img.src=url;}$('#rich-exact').textContent=exact?'Edit layout':'Exact layout';
    for(const s of view.segments.filter(x=>x.page===view.page)){const d=current.get(s.id),e=document.createElement('div');e.className='box rich-block'+(d.deleted?' deleted':'')+(s.flags?.length?' flag':'');e.dataset.id=s.id;e.contentEditable=d.deleted||exact?'false':'true';e.spellcheck=false;e.innerHTML=d.deleted?'':d.html;if(d.deleted)e.setAttribute('aria-hidden','true');if(d.deleted&&peek===s.id)e.classList.add('peek');geometry(e,d,s);
      Object.assign(e.style,{fontFamily:familyCSS[d.family],fontSize:`${d.size}pt`,lineHeight:d.spacing,textIndent:`${d.indent||0}pt`,paddingLeft:`${Math.max(0,-(d.indent||0))}pt`,textAlign:d.align,color:'#'+(d.color??s.color??0).toString(16).padStart(6,'0'),fontWeight:(d.bold??s.bold)?'bold':'normal',fontStyle:(d.italic??s.italic)?'italic':'normal'});
      e.onpointerdown=ev=>{ev.stopPropagation();if(mode==='move'&&selected===s.id)startDrag(ev,'move');};e.onclick=()=>{if(exact){exact=false;selected=s.id;paint();active()?.focus({preventScroll:true});}else select(s);};e.onfocus=()=>{if(!exact)select(s);};
      e.onbeforeinput=()=>{if(!typingBefore)typingBefore=snapshot();};e.oninput=()=>{d.html=e.innerHTML;grow(s,d,e);capture();check();counts();};e.onblur=()=>{capture();finish();check();};e.onkeyup=()=>capture();e.onmouseup=()=>capture();
      e.onpaste=ev=>{ev.preventDefault();document.execCommand('insertText',false,ev.clipboardData.getData('text/plain'));};e.oncontextmenu=ev=>{ev.stopPropagation();openMenu(ev,s);};layer.append(e);
    }
    if(selected&&byId(selected)?.page===view.page)select(byId(selected));else{selected=null;selectionState=null;$('#seg-list').innerHTML='<li class="comparison-text">Click a translated block to compare its original wording.</li>';}
    counts();check();refreshMatches();
  }
  // A block grows to fit the text being typed instead of being dragged larger by hand (first wider, into the free
  // space beside it, then taller, into the free space below it). Same for every language.
  function grow(s,d,e){
    if(exact||d.deleted||!e.clientWidth||!e.clientHeight)return;
    const [pw,ph]=s.page_size,k=(d.box[2]-d.box[0])/e.clientWidth,others=view.segments.filter(t=>t.id!==s.id&&t.page===s.page).map(t=>current.get(t.id)).filter(q=>q&&!q.deleted).map(q=>q.box);
    const rows=a=>Math.min(d.box[3],a[3])-Math.max(d.box[1],a[1])>1; const cols=a=>Math.min(d.box[2],a[2])-Math.max(d.box[0],a[0])>1;
    const wide=e.scrollWidth>e.clientWidth+1,tall=e.scrollHeight>e.clientHeight+1;if(!wide&&!tall)return;
    if(d.align!=='center'&&d.align!=='right'){
      let limit=pw-2;for(const q of others)if(q[0]>=d.box[2]-.5&&rows(q))limit=Math.min(limit,q[0]-1);
      if(s.cell)limit=Math.min(limit,s.cell[2]-1.5);
      const ws=e.style.whiteSpace;e.style.whiteSpace='nowrap';const nat=e.scrollWidth*k;e.style.whiteSpace=ws;
      d.box[2]=Math.max(d.box[2],Math.min(limit,d.box[0]+nat+2));
    }
    geometry(e,d,s);
    if(e.scrollHeight>e.clientHeight+1){let limit=ph-2;for(const q of others)if(q[1]>=d.box[3]-.5&&cols(q))limit=Math.min(limit,q[1]-1);if(s.cell)limit=Math.min(limit,s.cell[3]-1.5);d.box[3]=Math.max(d.box[3],Math.min(limit,d.box[1]+e.scrollHeight*(d.box[3]-d.box[1])/e.clientHeight+1));geometry(e,d,s);}
  }
  function check(){if(exact){const count=view.segments.filter(s=>s.page===view.page&&s.fit?.overflow).length;const review=view.segments.filter(s=>s.page===view.page&&s.flags?.length).length;$('#rich-warnings').textContent=[count&&`${count} overflowing in PDF`,review&&`${review} need review`].filter(Boolean).join(' · ');return;}let over=0,overlaps=0;const page=view.segments.filter(s=>s.page===view.page);for(const s of page){const d=current.get(s.id),e=$(`.rich-block[data-id="${CSS.escape(s.id)}"]`,proof);if(!e||d.deleted)continue;const overlap=page.some(t=>{if(t.id===s.id)return false;const q=current.get(t.id);return !q.deleted&&Math.min(d.box[2],q.box[2])-Math.max(d.box[0],q.box[0])>2&&Math.min(d.box[3],q.box[3])-Math.max(d.box[1],q.box[1])>2;});e.classList.toggle('overflow',e.scrollHeight>e.clientHeight+2||e.scrollWidth>e.clientWidth+2);over+=+e.classList.contains('overflow');overlaps+=+overlap;e.classList.toggle('overlap',overlap);e.title=(e.classList.contains('overflow')?'Text overflow. Resize block. ':'')+(overlap?'Possible block overlap.':'');}$('#rich-warnings').textContent=[over&&`${over} overflowing`,overlaps&&`${overlaps} possibly overlapping`].filter(Boolean).join(' · ');}
  toolbar.addEventListener('pointerdown',()=>capture(false));toolbar.querySelectorAll('button').forEach(b=>b.addEventListener('mousedown',e=>e.preventDefault()));
  function styleRange(css){if(!selected||current.get(selected).deleted)return;finish();const r=restoreSelection(),e=active();if(!r){toast('Select text first',true);return;}const before=snapshot(),mark={...selectionState};const nodes=textNodes(e);let pos=0;for(const n of nodes){const from=Math.max(0,mark.start-pos),to=Math.min(n.length,mark.end-pos);pos+=n.length;if(from>=to)continue;let part=n;if(to<n.length)n.splitText(to);if(from>0)part=n.splitText(from);const span=document.createElement('span');Object.assign(span.style,css);part.replaceWith(span);span.append(part);}current.get(selected).html=e.innerHTML;push(before);selectionState=mark;restoreSelection();check();refreshMatches();}
  function sampledStyle(){const e=active();if(!e)return null;const r=selectedRange();let n=r?.startContainer;if(n?.nodeType===Node.TEXT_NODE)n=n.parentElement;const cs=getComputedStyle(n||e),d=current.get(selected);return {family:cs.fontFamily.toLowerCase().includes('calibri')?'calibri':cs.fontFamily.includes('mono')||cs.fontFamily.toLowerCase().includes('courier')?'mono':cs.fontFamily.includes('sans')||cs.fontFamily.toLowerCase().includes('helvetica')?'sans':'serif',size:Math.round(parseFloat(cs.fontSize)*.75*100)/100,color:cs.color,fontWeight:cs.fontWeight==='bold'||+cs.fontWeight>=600?'bold':'normal',fontStyle:cs.fontStyle==='italic'?'italic':'normal',textDecoration:(()=>{for(let x=n||e;x&&e.contains(x);x=x.parentElement)if(getComputedStyle(x).textDecorationLine.includes('underline'))return 'underline';return 'none';})(),align:d.align,spacing:d.spacing};}
  function toggleStyle(cmd){if(!selected||current.get(selected).deleted)return;const cs=sampledStyle();const values={bold:['fontWeight',cs.fontWeight==='bold'?'normal':'bold'],italic:['fontStyle',cs.fontStyle==='italic'?'normal':'italic'],underline:['textDecoration',cs.textDecoration==='underline'?'none':'underline']};if(selectedRange()){
      // Native underline toggle removes inherited underlines correctly; CSS spans handle other properties.
      if(cmd==='underline'){finish();restoreSelection();const before=snapshot();document.execCommand('underline');current.get(selected).html=active().innerHTML;typingBefore=null;push(before);capture();check();}else styleRange({[values[cmd][0]]:values[cmd][1]});
    }else{act(()=>{const d=current.get(selected);if(cmd==='bold')d.bold=!d.bold;else if(cmd==='italic')d.italic=!d.italic;else {const tmp=document.createElement('div');tmp.innerHTML=d.html;if(tmp.firstElementChild?.tagName==='U'&&tmp.childNodes.length===1)d.html=tmp.firstElementChild.innerHTML;else d.html=`<u>${d.html}</u>`;}});}}
  toolbar.querySelectorAll('[data-cmd]').forEach(b=>b.onclick=()=>toggleStyle(b.dataset.cmd));
  const script=cmd=>{if(!selected||current.get(selected).deleted||!selectedRange()){toast('Select the characters in a block first',true);return;}finish();restoreSelection();const before=snapshot();document.execCommand(cmd);current.get(selected).html=active().innerHTML;typingBefore=null;push(before);capture();check();refreshMatches();};
  $('#rich-sup').onclick=()=>script('superscript');$('#rich-sub').onclick=()=>script('subscript');
  $('#rich-color').onchange=e=>{const color=e.target.value;if(selectedRange())styleRange({color});else if(selected)act(()=>{current.get(selected).color=parseInt(color.slice(1),16);});};
  // ---- right-click menu: Add block here, Edit / Delete block, Move, Resize, Deleted blocks list
  let menu=null,menuAt=0;
  function closeMenu(){if(menu){menu.remove();menu=null;}}
  function openMenu(ev,s){
    if(ev.shiftKey)return;                                   // Shift + right-click keeps the browser's own menu (spelling, paste)
    ev.preventDefault();closeMenu();finish();
    const layer=$('[data-kind="translated"] .boxes',proof);if(!layer)return;
    const r=layer.getBoundingClientRect();const fx=(ev.clientX-r.left)/r.width,fy=(ev.clientY-r.top)/r.height;
    const d=s?current.get(s.id):null;const items=[];
    const useBlock=fn=>()=>{exact=false;if(selected!==s.id){selected=s.id;}paint();select(s);fn();};
    if(s&&d&&!d.deleted){
      items.push(['Edit block',useBlock(()=>{const e=active();if(!e)return;e.focus();const g=document.createRange();g.selectNodeContents(e);g.collapse(false);const sel=window.getSelection();sel.removeAllRanges();sel.addRange(g);capture();})]);
      items.push(['Delete block',useBlock(()=>$('#rich-delete').click())]);
      items.push(['Move block',useBlock(()=>$('#rich-move').click())]);
      items.push(['Resize block',useBlock(()=>$('#rich-resize').click())]);
      items.push(null);
    }
    items.push(['Add block here',()=>addBlock(fx,fy)]);
    const nDeleted=view.segments.filter(x=>current.get(x.id)?.deleted).length;
    items.push([`Deleted blocks (${nDeleted})`,()=>$('#rich-deleted-toggle').click()]);
    menu=document.createElement('div');menu.className='rich-context-menu';menu.setAttribute('role','menu');
    for(const it of items){
      if(!it){const hr=document.createElement('hr');menu.append(hr);continue;}
      const b=document.createElement('button');b.type='button';b.setAttribute('role','menuitem');b.textContent=it[0];b.disabled=!!it[2];
      b.onclick=()=>{closeMenu();it[1]();};menu.append(b);
    }
    document.body.append(menu);menuAt=performance.now();
    const w=menu.offsetWidth,h=menu.offsetHeight;
    menu.style.left=`${Math.max(4,Math.min(ev.clientX,window.innerWidth-w-4))}px`;menu.style.top=`${Math.max(4,Math.min(ev.clientY,window.innerHeight-h-4))}px`;
    menu.querySelector('button:not(:disabled)')?.focus({preventScroll:true});
  }
  document.addEventListener('pointerdown',ev=>{if(menu&&!menu.contains(ev.target))closeMenu();},true);
  document.addEventListener('keydown',ev=>{if(!menu)return;if(ev.key==='Escape'){closeMenu();return;}if(ev.key==='ArrowDown'||ev.key==='ArrowUp'){ev.preventDefault();const bs=[...menu.querySelectorAll('button:not(:disabled)')];const i=bs.indexOf(document.activeElement);bs[(i+(ev.key==='ArrowDown'?1:-1)+bs.length)%bs.length]?.focus();}});
  window.addEventListener('blur',closeMenu);window.addEventListener('resize',closeMenu);proof.addEventListener('scroll',()=>{if(performance.now()-menuAt>400)closeMenu();},true);   // a scroll that was already under way must not close a menu that has just opened
  const addBtn=$('#rich-add');
  function stopAdding(){adding=false;proof.classList.remove('adding');addBtn.classList.remove('active');addBtn.setAttribute('aria-pressed','false');}
  addBtn.onclick=()=>{finish();if(adding){stopAdding();return;}exact=false;adding=true;proof.classList.add('adding');addBtn.classList.add('active');addBtn.setAttribute('aria-pressed','true');paint();toast('Click on the page where the new block should go.');};
  async function addBlock(fx,fy){stopAdding();const at=view.page;try{if(applying){toast('The new block is added as soon as your changes are in the PDF.');await applying.catch(()=>{});if(!proof.isConnected)return;if(view.page!==at)showPage(view,at);exact=false;}const before=snapshot();const seg=await api(`/api/jobs/${view.job.id}/segments`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page:view.page,x:Math.max(0,Math.min(1,fx)),y:Math.max(0,Math.min(1,fy))})});view.segments.push(seg);sync();selected=seg.id;push(before);paint();const e=active();if(e){e.focus();const r=document.createRange();r.selectNodeContents(e);const sel=window.getSelection();sel.removeAllRanges();sel.addRange(r);capture();}toast('Block added. Type your text, then apply your edits.');}catch(err){toast(err.message,true);}}
  document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&adding)stopAdding();});
  $('#rich-delete').onclick=()=>{if(!selected){toast('Select a translated block first');return;}if(current.get(selected).deleted)return;peek=null;act(()=>{current.get(selected).deleted=true;});toast('Block deleted. Use Restore block or the Deleted blocks list to bring it back.');};
  const restoreBlock=id=>{const d=current.get(id);if(!d||!d.deleted)return;selected=id;peek=null;act(()=>{current.get(id).deleted=false;});const s=byId(id);if(s&&s.page!==view.page)showPage(view,s.page);select(byId(id));};
  $('#rich-restore').onclick=()=>{if(!selected||!current.get(selected)?.deleted){toast('Select a deleted block from the Deleted blocks list first');return;}restoreBlock(selected);};
  $('#rich-deleted-toggle').onclick=()=>{deletedPanel.hidden=!deletedPanel.hidden;$('#rich-deleted-toggle').setAttribute('aria-expanded',String(!deletedPanel.hidden));renderDeleted();};
  function renderDeleted(){const items=view.segments.filter(s=>current.get(s.id)?.deleted);const t=$('#rich-deleted-toggle');if(t)t.textContent=`Deleted blocks (${items.length})`;if(deletedPanel.hidden)return;deletedPanel.replaceChildren();if(!items.length){const p=document.createElement('p');p.className='deleted-empty';p.textContent='No deleted blocks.';deletedPanel.append(p);return;}
    const ul=document.createElement('ul');for(const s of items){const d=current.get(s.id),li=document.createElement('li');li.dataset.id=s.id;const tmp=document.createElement('div');tmp.innerHTML=d.html||richText(s.target??s.source);const text=(tmp.textContent||'').trim()||'(empty block)';
      const label=document.createElement('button');label.type='button';label.className='deleted-show';label.textContent=`Page ${s.page+1}: ${text.length>70?text.slice(0,70)+'…':text}`;label.title='Show where this block was';label.onclick=()=>{if(s.page!==view.page)showPage(view,s.page);selected=s.id;peek=s.id;select(s);paint();};
      const btn=document.createElement('button');btn.type='button';btn.className='deleted-restore';btn.textContent='Restore';btn.setAttribute('aria-label','Restore block: '+text);btn.onclick=()=>restoreBlock(s.id);li.append(label,btn);ul.append(li);}
    deletedPanel.append(ul);}
  function handles(){const layer=$('[data-kind="translated"] .boxes',proof);if(!layer)return;layer.querySelectorAll('.rich-handle').forEach(e=>e.remove());const s=byId(selected),d=current.get(selected);if(!s||s.page!==view.page||!d||d.deleted||exact)return;const [pw,ph]=s.page_size,[x,y,r,b]=d.box;for(const [dir,hx,hy] of [['move',(x+r)/2,y],['nw',x,y],['ne',r,y],['sw',x,b],['se',r,b]]){const h=document.createElement('button');h.type='button';h.className='rich-handle handle-'+dir;h.title=dir==='move'?'Drag to move':'Drag to resize';h.setAttribute('aria-label',h.title+' '+dir);h.style.left=`${hx/pw*100}%`;h.style.top=`${hy/ph*100}%`;h.onpointerdown=ev=>startDrag(ev,dir);layer.append(h);}}
  function startDrag(ev,dir){ev.preventDefault();ev.stopPropagation();finish();const e=active(),s=byId(selected),d=current.get(selected);if(!e||!s||d.deleted)return;const before=snapshot(),b=[...d.box],scale=e.parentElement.getBoundingClientRect().width/s.page_size[0],x=ev.clientX,y=ev.clientY,[pw,ph]=s.page_size;const move=m=>{const dx=(m.clientX-x)/scale,dy=(m.clientY-y)/scale;let [l,t,r,bt]=b;if(dir==='move'){l=Math.max(0,Math.min(pw-(r-l),l+dx));t=Math.max(0,Math.min(ph-(bt-b[1]),t+dy));r=l+b[2]-b[0];bt=t+b[3]-b[1];}else{if(dir.includes('w'))l=Math.max(0,Math.min(r-5,l+dx));if(dir.includes('e'))r=Math.max(l+5,Math.min(pw,r+dx));if(dir.includes('n'))t=Math.max(0,Math.min(bt-5,t+dy));if(dir.includes('s'))bt=Math.max(t+5,Math.min(ph,bt+dy));}d.box=clampBox([l,t,r,bt],s);geometry(e,d,s);handles();check();};const end=()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',end);window.removeEventListener('pointercancel',end);mode=null;push(before);paint();};window.addEventListener('pointermove',move);window.addEventListener('pointerup',end);window.addEventListener('pointercancel',end);}
  $('#rich-move').onclick=()=>{if(selected){mode='move';toast('Drag the block or its top handle to move');}};$('#rich-resize').onclick=()=>{if(selected)toast('Drag any of the four corner handles to resize');};
  // Search spans adjacent styled runs; replacements inherit the first matched run's style.
  function matches(){const q=$('#rich-find').value;if(!q)return [];const out=[];const pattern=new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'giu');for(const [id,d] of current){if(d.deleted)continue;const tmp=document.createElement('div');tmp.innerHTML=d.html;const text=textNodes(tmp).map(n=>n.data).join('');for(const m of text.matchAll(pattern))out.push({id,start:m.index,end:m.index+m[0].length});}return out;}
  function refreshMatches(){const ms=matches();$('#rich-count').textContent=ms.length?(matchIndex>=0&&matchIndex<ms.length?`${matchIndex+1} of ${ms.length}`:`${ms.length} matches`):'0 matches';}
  function navigate(delta){exact=false;paint();finish();const ms=matches();if(!ms.length)return;matchIndex=matchIndex<0?(delta>0?0:ms.length-1):(matchIndex+delta+ms.length)%ms.length;const m=ms[matchIndex],s=byId(m.id);if(view.page!==s.page)showPage(view,s.page);select(s);selectionState={id:s.id,start:m.start,end:m.end};restoreSelection();active()?.scrollIntoView({block:'nearest',inline:'nearest'});refreshMatches();}
  function replace(m){const d=current.get(m.id),tmp=document.createElement('div');tmp.innerHTML=d.html;let pos=0,first=true;for(const n of textNodes(tmp)){const from=Math.max(0,m.start-pos),to=Math.min(n.length,m.end-pos);pos+=n.length;if(from>=to)continue;n.replaceData(from,to-from,first?$('#rich-replace').value:'');first=false;}d.html=tmp.innerHTML;}
  $('#rich-search-toggle').onclick=()=>{const p=$('.rich-search',toolbar);p.hidden=!p.hidden;if(!p.hidden)$('#rich-find').focus();};$('#rich-find').oninput=()=>{matchIndex=-1;refreshMatches();};$('#rich-next').onclick=()=>navigate(1);$('#rich-prev').onclick=()=>navigate(-1);$('#rich-one').onclick=()=>{const m=matches()[matchIndex<0?0:matchIndex];if(m){act(()=>replace(m));matchIndex=-1;refreshMatches();}};$('#rich-all').onclick=()=>{act(()=>matches().reverse().forEach(replace));matchIndex=-1;refreshMatches();};
  $('#rich-reset').onclick=()=>{if(confirm('Restore the initial translation throughout the document?'))act(()=>{for(const [id,d] of baseline)current.set(id,clone(d));});};
  // Positions the server chose for blocks nobody touched (text below a longer block moves down). Undo steps follow too,
  // so going back does not count those blocks as moved by hand.
  function rebase(id,was,now){for(const h of [...undo,...redo])for(const entry of h)if(entry[0]===id&&same(entry[1],was))entry[1]=clone(now);}
  function takeServer(s,was){const d=clone(s.rich||initial(s));delete d.allow_overflow;d.box=clampBox(d.box,s);const now=current.get(s.id);
    if(now&&same(now,was)&&!s.rich&&!same(d,was)){rebase(s.id,was,d);Object.assign(now,clone(d));saved.set(s.id,clone(d));was=d;}
    applied.set(s.id,clone(was));}
  function submit(accepted=false){if(applying)return applying.catch(()=>{}).then(()=>proof.isConnected?submit(accepted):false);
    applying=run(accepted).finally(()=>{applying=null;sent=null;if(proof.isConnected)counts();});return applying;}
  async function run(accepted){finish();
    if(!pendingExport().length)return draftPending?await persist():true;
    if(!accepted&&$('#rich-warnings').textContent){if(!confirm($('#rich-warnings').textContent+'\nAccept layout warnings and apply changes?'))return false;accepted=true;}
    const edits=pendingExport().map(([id,rich])=>({id,target:'',...(same(rich,baseline.get(id))?{reset:true}:{rich:clone(rich),accept_warnings:accepted})}));
    sent=new Map(snapshot());applyNext=false;counts();
    if(!await persist())return false;
    let j;
    try{j=await api(`/api/jobs/${view.job.id}/segments`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({edits})});}
    catch(e){if(!accepted&&/overflows/i.test(e.message)&&confirm(e.message+'\nAccept layout warning and continue?'))return run(true);throw e;}
    toast('Applying your changes. You can keep working.');
    while(j.status==='running'){if(!proof.isConnected)return false;view.job=j;watchBuilding?.(view);await new Promise(r=>setTimeout(r,400));j=await api(`/api/jobs/${view.job.id}`);}
    if(!proof.isConnected)return false;                       // left the page: the server finished the export by itself
    view.job=j;watchBuilding?.(view);
    if(j.status==='error'||j.error)throw Error(j.error||'Export failed');
    const segments=await api(`/api/jobs/${view.job.id}/segments`);if(!proof.isConnected)return false;
    view.segments=segments;view.version=view.job.updated;
    for(const s of segments)if(sent.has(s.id))takeServer(s,sent.get(s.id));
    paintNotices?.(view);
    const layer=$('[data-kind="translated"] .boxes',proof),typing=layer?.contains(document.activeElement);
    if(!pendingExport().length&&!typing&&!adding&&!mode){exact=true;showPage(view,view.page);}
    else{for(const e of $$('.rich-block',layer)){const s=byId(e.dataset.id);if(s)geometry(e,current.get(s.id),s);}handles();check();}   // never take the cursor away
    if(!await persist())throw Error('PDF updated, but progress confirmation could not be saved. Retry Save My Progress.');
    saveStatus.textContent=pendingExport().length?'PDF updated · newer changes not yet applied':'Progress saved · PDF updated';toast('PDF updated');return true;}
  $('#rich-exact').onclick=async()=>{try{if(!exact&&pendingExport().length){if(!await submit())return;exact=true;}else exact=!exact;paint();}catch(e){toast(e.message,true);}};
  $('#rich-preview').onclick=async()=>{const w=window.open('','_blank');try{if(w)w.document.body.textContent='The PDF opens here as soon as your changes are in it…';if(!await upToDate('pdf')){w?.close();return;}const url=`/api/jobs/${view.job.id}/download/pdf?inline=true`;if(w)w.location.href=url;else location.href=url;}catch(e){w?.close();toast(e.message,true);}};
  // Every change made so far is in the file: waits for a running export, applies what is newer, then waits for the file.
  async function upToDate(kind){finish();if(applying)await applying.catch(()=>{});finish();if((pendingExport().length||draftPending)&&!await submit())return false;return fileReady?await fileReady(view,kind):true;}
  $('#save-edits').addEventListener('click',e=>{e.stopImmediatePropagation();if(sent){applyNext=true;counts();}submit().catch(e=>toast(e.message,true));},true);$('#undo').addEventListener('click',e=>{e.stopImmediatePropagation();history(undo,redo);},true);$('#redo').addEventListener('click',e=>{e.stopImmediatePropagation();history(redo,undo);},true);
  document.addEventListener('keydown',e=>{if(!proof.isConnected)return;const input=e.target.closest('input,textarea,select');if(input)return;if((e.ctrlKey||e.metaKey)&&['z','y'].includes(e.key.toLowerCase())){e.stopImmediatePropagation();e.preventDefault();e.key.toLowerCase()==='y'||e.shiftKey?history(redo,undo):history(undo,redo);}else if(e.target.closest('.rich-block'))e.stopImmediatePropagation();},true);
  const observer=new ResizeObserver(()=>{if(!proof.isConnected){observer.disconnect();return;}const layer=$('[data-kind="translated"] .boxes',proof);if(layer)scaleLayer(layer);});observer.observe($('[data-kind="translated"] .sheet-frame',proof));
  const waiting=new Set();const downloads=$('#downloads');if(downloads)downloads.addEventListener('click',async e=>{const link=e.target.closest('a[href*="/download/pdf"],a[href*="/download/docx"],a[href*="/download/review"]');if(!link)return;e.preventDefault();const href=link.href,kind=new URL(href).pathname.split('/').pop();if(waiting.has(kind))return;waiting.add(kind);if(applying||view.job.building?.includes(kind))toast('The download starts by itself as soon as the file has your changes.');try{if(!await upToDate(kind))return;const count=view.job.stats?.overflow||0;const review=view.segments.filter(s=>s.flags?.length).length;const warnings=[$('#rich-warnings').textContent,review&&`${review} document blocks need review`].filter(Boolean).join(' · ');if((count||warnings)&&!confirm(`${count?count+' exported block(s) overflow. ':''}${warnings}\nAccept warnings and download?`))return;location.href=href;}catch(err){toast(err.message,true);}finally{waiting.delete(kind);}});
  view.richEditor={paint,finish,counts,select,persist,isDirty:()=>{finish();return !!dirty().length;},isBusy:()=>saving};sync();
  if(view.draft?.current){undo.push(...(view.draft.undo||[]));redo.push(...(view.draft.redo||[]));
    // nothing pending: the PDF already holds this draft, and the server may have moved untouched blocks since
    for(const [id,d] of view.draft.current)if(current.has(id)){if(view.draft.pending_export===false){if(!same(d,current.get(id)))rebase(id,d,current.get(id));}else{current.set(id,clone(d));saved.set(id,clone(d));}}exact=!pendingExport().length&&!!view.job.files?.pdf;saveStatus.textContent='Saved progress restored';}

}
