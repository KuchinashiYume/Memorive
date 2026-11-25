(() => {
  'use strict';
  const $=id=>document.getElementById(id),app=$('uninstallerWindow'),stage=$('previewStage'),primary=$('primaryAction'),secondary=$('secondaryAction'),closeButton=$('closeWindow');
  const views=['welcomeView','progressView','blockedView','failedView','completeView'];
  const state={view:'welcome',place:0,checking:false,finalizing:false,progress:0,stopped:false,closed:false};
  let seq=0,busy=false;const pending=new Map();
  function call(action,args={}){return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});window.chrome.webview.postMessage({id,action,args});});}
  function announce(text){$('liveRegion').textContent=text;}
  function focusHeading(){$('pageTitle').focus({preventScroll:true});}
  /* REFERENCE_RENDER_FUNCTIONS */
  // The data and the other storage locations: all of them stay when the program is gone. places is null if it could not be
  // read which locations there are; then they are asked for again at the next check.
  const keptMenu=$('keptMenu');
  let kept=[],placesKnown=false,opened=null;
  function takePlaces(facts){
    kept=[{name:'Memorive 自带（{drive}）'.replace('{drive}',facts.data.slice(0,2)),path:facts.data,there:facts.data_there},...(facts.places||[])];
    placesKnown=facts.places!==null;
    if(state.place>=kept.length)state.place=0;
  }
  function drawPlaces(){
    const place=kept[state.place],several=kept.length>1;
    document.querySelectorAll('.kept-place').forEach(box=>{
      box.hidden=!place;
      if(!place)return;
      box.querySelector('.kept-one').hidden=several;
      box.querySelector('.kept-choose').hidden=!several;
      box.querySelectorAll('small').forEach(label=>{label.textContent=several?'个人数据的位置（{count} 处）'.replace('{count}',kept.length):'个人数据的位置';});
      box.querySelectorAll('.kept-path').forEach(path=>{path.textContent=place.path;});
      box.querySelector('.kept-away').hidden=place.there;
      box.querySelector('.kept-open').hidden=!place.there;
    });
  }
  function closeMenu(focus=false){
    if(!opened)return;
    const button=opened;
    opened=null;keptMenu.hidden=true;button.setAttribute('aria-expanded','false');
    if(focus)button.focus();
  }
  function menuRow(place,index){
    const row=document.createElement('button'),words=document.createElement('span'),path=document.createElement(place.name?'small':'span');
    row.type='button';
    row.setAttribute('role','menuitemradio');
    row.setAttribute('aria-checked',String(index===state.place));
    path.className='kept-path';
    path.textContent=place.path;
    words.append(place.name,path);
    row.append(words);
    if(!place.there){
      const away=document.querySelector('.kept-away').cloneNode(true);
      away.hidden=false;
      row.append(away);
    }
    row.addEventListener('click',()=>{state.place=index;$('footerNote').textContent='';drawPlaces();closeMenu(true);});
    return row;
  }
  function openMenu(button){
    opened=button;
    button.setAttribute('aria-expanded','true');
    keptMenu.replaceChildren(...kept.map(menuRow));
    keptMenu.hidden=false;
    const at=button.parentElement.getBoundingClientRect(),below=innerHeight-at.bottom-16;
    const above=at.top-document.querySelector('.window-titlebar').getBoundingClientRect().bottom-8;
    Object.assign(keptMenu.style,{left:`${at.left}px`,width:`${at.width}px`,maxHeight:'none'});
    const up=keptMenu.offsetHeight>below&&above>below;
    keptMenu.style.maxHeight=`${up?above:below}px`;
    keptMenu.style.top=`${up?at.top-keptMenu.offsetHeight-4:at.bottom+4}px`;
    keptMenu.children[state.place].focus();
  }
  // Is Memorive closed, and is there an installation? What stands in the way is shown in its own words.
  async function check(){
    let found=null;state.checking=true;render(false);
    try{if(!placesKnown)takePlaces(await call('init'));await call('removalCheck');}catch(e){found=e;}
    state.checking=false;
    if(found)showError(found,true);
    return !found;
  }
  async function recheck(){if(await check()){state.stopped=false;show('welcome');}}
  function showError(e,blocked=false){state.finalizing=false;show(blocked?'blocked':'failed');const v=$(blocked?'blockedView':'failedView');v.querySelector('.message-primary').textContent=blocked?'无法开始卸载':'Memorive 未能完全卸载。';let p=v.querySelector('.message-secondary');if(!p){p=document.createElement('p');p.className='message-secondary';v.append(p);}p.textContent=e.message;}
  async function start(){if(busy||!await check())return;try{const plan=await call('removalPlan');busy=true;state.finalizing=false;setProgress(0);show('working');await call('remove',{hash:plan.hash});setProgress(100);state.finalizing=false;show('complete');}catch(e){if(e.message==='卸载已取消，程序和个人数据均未更改。'){state.stopped=true;show('welcome');}else showError(e);}finally{busy=false;call('uiState',{view:state.view}).catch(()=>{});}}
  async function close(){if(busy){if(!state.finalizing)await call('cancel');return;}await call('close');}
  primary.addEventListener('click',()=>{if(primary.disabled)return;if(state.view==='welcome')start();else if(state.view==='blocked'||state.view==='failed')recheck();else if(state.view==='complete')close();});
  secondary.addEventListener('click',()=>{if(secondary.disabled)return;close();});
  closeButton.addEventListener('click',close);app.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();close();}});
  document.querySelectorAll('.kept-open').forEach(button=>button.addEventListener('click',()=>call('openPlace',{index:state.place}).then(()=>'',e=>e.message).then(note=>{$('footerNote').textContent=note;})));
  document.querySelectorAll('.kept-choose').forEach(button=>button.addEventListener('click',()=>{if(opened)closeMenu();else openMenu(button);}));
  document.addEventListener('keydown',event=>{
    if(!opened)return;
    if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();closeMenu(true);}
    else if(event.key==='Tab')closeMenu(true);
    else if(event.key==='ArrowDown'||event.key==='ArrowUp'){
      event.preventDefault();
      const rows=[...keptMenu.children],at=rows.indexOf(document.activeElement)+(event.key==='ArrowDown'?1:-1);
      rows[(at+rows.length)%rows.length].focus();
    }
  },true);
  document.addEventListener('pointerdown',event=>{if(opened&&!keptMenu.contains(event.target)&&!opened.contains(event.target))closeMenu();},true);
  document.addEventListener('scroll',event=>{if(!keptMenu.contains(event.target))closeMenu();},true);
  window.addEventListener('resize',()=>closeMenu());
  window.chrome.webview.addEventListener('message',event=>{const m=event.data;if(m.event==='progress'){state.finalizing=m.finalizing;setProgress(m.percent);render(false);$('progressLabel').textContent=m.message;return;}if(m.event==='closeRequest'){close();return;}const p=pending.get(m.id);if(!p)return;pending.delete(m.id);m.ok?p.resolve(m.value):p.reject(new Error(m.error));});
  state.checking=true;render(false);
  call('init').then(f=>{state.checking=false;takePlaces(f);render(false);return call('uiState',{view:'welcome'});}).catch(e=>{state.checking=false;showError(e,true);});
})();
