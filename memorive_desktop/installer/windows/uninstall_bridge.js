(() => {
  'use strict';
  const $=id=>document.getElementById(id),app=$('uninstallerWindow'),stage=$('previewStage'),primary=$('primaryAction'),secondary=$('secondaryAction'),closeButton=$('closeWindow');
  const views=['welcomeView','progressView','blockedView','failedView','completeView'];
  const state={view:'welcome',data:'',checking:false,finalizing:false,progress:0,stopped:false,closed:false};
  let seq=0,busy=false;const pending=new Map();
  function call(action,args={}){return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});window.chrome.webview.postMessage({id,action,args});});}
  function announce(text){$('liveRegion').textContent=text;}
  function focusHeading(){$('pageTitle').focus({preventScroll:true});}
  /* REFERENCE_RENDER_FUNCTIONS */
  // Is Memorive closed, and is there an installation? What stands in the way is shown in its own words.
  async function check(){
    let found=null;state.checking=true;render(false);
    try{if(!state.data)state.data=(await call('init')).data;await call('removalCheck');}catch(e){found=e;}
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
  document.querySelectorAll('.kept-open').forEach(button=>button.addEventListener('click',()=>call('openData').catch(e=>{$('footerNote').textContent=e.message;})));
  window.chrome.webview.addEventListener('message',event=>{const m=event.data;if(m.event==='progress'){state.finalizing=m.finalizing;setProgress(m.percent);render(false);$('progressLabel').textContent=m.message;return;}if(m.event==='closeRequest'){close();return;}const p=pending.get(m.id);if(!p)return;pending.delete(m.id);m.ok?p.resolve(m.value):p.reject(new Error(m.error));});
  call('init').then(f=>{state.data=f.data||'';render(false);return call('uiState',{view:'welcome'});}).catch(e=>showError(e,true));
})();
