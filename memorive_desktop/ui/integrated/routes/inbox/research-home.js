/* AI updates made before 3.00, which no longer starts new ones: an update's result with its sources, and the
   actions on its task. Publishes Memorive.researchHome (named after the home page that once shared this file), used
   by shared/research.js. */
(()=>{
 'use strict';
 if(Memorive.researchHome)return;
 const api=(method,params={})=>Memorive.service.call(method,params);
 const copy={"AI 近况":["AI updates","AI の最新動向"],"论文之间有哪些值得追问的地方？":["Anything worth asking across your papers?","論文の間に掘り下げたい点はありますか？"],"看看研究机会":["See research opportunities","研究の機会を見る"],"找找看":["Take a look","探してみる"],"上次寻找之后新增的论文":["Papers added since the last search","前回の検索以降に追加された論文"],"新的研究机会":["New research opportunities","新しい研究の機会"],"查看结果":["View results","結果を見る"],"研究方向":["Research direction","研究テーマ"],"确定":["Continue","決定"],"返回":["Back","戻る"],"来源与模型":["Sources and model","情報源とモデル"],"尚未配置":["Not configured","未設定"],"尚未取得":["Not retrieved yet","未取得"],"生成":["Generate","生成"],"更新":["Update","更新"],"查看任务":["View task","タスクを見る"],"取消":["Cancel","キャンセル"],"取消生成":["Cancel generation","生成を中止"],"正在取消":["Cancelling…","中止しています…"],"重试未完成步骤":["Retry unfinished steps","未完了の処理を再試行"],"在资料库查看":["View in library","ライブラリで見る"],"打开 AI 近况":["Open AI updates","AI の最新動向を開く"],"尚未生成 AI 近况。":["No AI update has been generated yet.","AI の最新動向はまだ生成されていません。"],"正在读取…":["Loading…","読み込み中…"],"AI 近况模型":["AI updates model","AI の最新動向用モデル"],"调整 AI 近况模型":["Change the AI updates model","AI の最新動向用モデルを変更"],"调整":["Change","変更"],"继承问答模型":["Use the chat model","対話モデルを使用"],"AI 近况范围":["AI updates scope","AI の最新動向の対象範囲"],"日期范围":["Date range","対象期間"],"过去 7 天":["Past 7 days","過去 7 日間"],"过去 30 天":["Past 30 days","過去 30 日間"],"自定义日期":["Custom dates","期間を指定"],"开始日期":["Start date","開始日"],"结束日期":["End date","終了日"],"关注点（可选）":["Focus (optional)","注目する点（任意）"],"官方工具发布记录":["Official tool release notes","公式ツールのリリース情報"],"官方公告与研究进展":["Official announcements and research","公式発表と研究の進展"],"OpenAI 公告":["OpenAI announcements","OpenAI の公式発表"],"Google DeepMind 公告":["Google DeepMind announcements","Google DeepMind の公式発表"],"Claude Code 发布记录":["Claude Code releases","Claude Code のリリース情報"],"来源摘要":["Source summary","情報源の要約"],"发布记录":["Release notes","リリース情報"],"发布记录节选":["Release notes excerpt","リリース情報の抜粋"],"页面正文":["Article text","記事本文"],"正文节选":["Article excerpt","本文の抜粋"],"正文范围有限":["Limited source text","取得できた本文は一部のみ"],"部分来源读取失败，本次仅依据已取得的材料。":["Some sources could not be retrieved. This update uses only the available material.","取得できなかった情報源があります。今回は取得済みの資料のみを使用しています。"],"等待中":["Queued","待機中"],"进行中":["In progress","処理中"],"已完成":["Completed","完了"],"部分完成":["Partially completed","一部完了"],"未完成":["Failed","未完了"],"已取消":["Cancelled","中止済み"],"已中断":["Interrupted","中断"],"请查看任务记录":["See the task record","タスク記録を確認してください"],"请在研究问答与连接的模型设置中选择可用模型":["Choose an available model in Research & connections → Models & chat.","研究・接続設定の「モデルと対話」で利用可能なモデルを選択してください"],"请在外部数据来源中选择 AI 近况来源":["Choose AI update sources in External data sources.","「外部データソース」で AI の最新動向の情報源を選択してください"],"请先选择可用的问答或 AI 近况模型":["Choose an available chat or AI updates model first.","利用可能な対話モデルまたは AI の最新動向用モデルを選択してください"],"所选模型当前不可用":["The selected model is unavailable.","選択したモデルは現在利用できません"],"请先在外部数据来源中选择资讯来源":["Choose news sources in External data sources first.","「外部データソース」で情報源を選択してください"],"请选择有效的起止日期，结束日期不能晚于今天":["Choose a valid date range ending no later than today.","終了日が今日以前となる有効な期間を選択してください"],"资讯来源读取失败，请检查网络后重试":["Sources could not be retrieved. Check your connection and try again.","情報源を取得できませんでした。接続を確認して再試行してください"],"所选范围没有足够的带日期材料；未调用模型":["No usable dated material was found in this range. The model was not called.","対象期間の有効な日付付き資料がありません。モデルは呼び出していません"],"引用未通过核对，本次内容未发布":["Citation checks failed. This update was not published.","出典の確認に失敗したため、内容は保存されていません"],"来源链接未通过核对，本次内容未发布":["Source link checks failed. This update was not published.","出典リンクの確認に失敗したため、内容は保存されていません"],"模型执行未完成，原有报告仍可阅读":["Generation failed. Your previous report is still available.","生成を完了できませんでした。前のレポートは引き続き読めます"],"已有研究任务正在运行":["A research task is already running.","研究タスクがすでに実行中です"],"设置已变化，请重新载入":["Settings have changed. Reload them to continue.","設定が変更されました。再読み込みしてください"],"研究方向已变化，请重新选择":["The research direction has changed. Select it again.","研究テーマが変更されました。選び直してください"],"请先设置文献来源":["Set up literature sources first.","先に文献の情報源を設定してください"],"操作未完成，请查看任务记录后重试":["The action could not be completed. Check the task record and retry.","操作を完了できませんでした。タスク記録を確認して再試行してください"]};
 const t=text=>Memorive.i18n.note(worded(text),text);
 const worded=text=>{
   const lang=document.documentElement.lang||'zh-CN',i=lang.startsWith('en')?0:lang.startsWith('ja')?1:-1;
   if(i<0)return text;
   if(copy[text])return copy[text][i];
   let m;
  if((m=text.match(/^模型：(.*)$/)))return (i===0?'Model: ':'モデル：')+t(m[1]);
  if((m=text.match(/^发布 (.*)$/)))return (i===0?'Published ':'公開 ')+t(m[1]);
  if((m=text.match(/^取得 (.*)$/)))return (i===0?'Retrieved ':'取得 ')+m[1];
  if(text.includes(' · '))return text.split(' · ').map(t).join(' · ');
  return Memorive.app?.translate?.(text)||text;
 };
 const localized=new Map(),localizedAttrs=new Map();
 const paint=(n,source)=>{
   n.setAttribute('data-desktop-no-translate','');
   localized.set(n,source);
   let text=[...n.childNodes].find(c=>c.nodeType===Node.TEXT_NODE);
   if(!text){
     text=document.createTextNode('');
     n.prepend(text);
   }
   text.nodeValue=t(source);
 };
 const attr=(n,key,source)=>{
   let values=localizedAttrs.get(n);
   if(!values){
     values={};
     localizedAttrs.set(n,values);
   }
   values[key]=source;
   n.setAttribute(key,t(source));
 };
 const el=(tag,text,cls)=>{
   const n=document.createElement(tag);
   if(text!=null)paint(n,text);
   if(cls)n.className=cls;
   return n;
 };
 const actionIcons={'AI 近况':'ai-updates','查看结果':'archive','生成':'auto','更新':'refresh','查看任务':'current-task','取消':'cancel','取消生成':'cancel','重试未完成步骤':'refresh','在资料库查看':'archive','打开 AI 近况':'ai-updates'};
 const setIcon=(n,label,icon)=>{
   paint(n,label);
   attr(n,'aria-label',label);
   attr(n,'title',label);
   for(const c of [...n.classList])if(c.startsWith('desktop-action-'))n.classList.remove(c);
   n.classList.add('desktop-toolbar-icon','desktop-action-'+icon);
 };
 const btn=(text,fn,cls='soft-button')=>{
   const n=el('button',text,cls);
   n.type='button';
   n.onclick=fn;
   if(actionIcons[text])setIcon(n,text,actionIcons[text]);
   return n;
 };
 // A source that could not be opened: said beside its link.
 function notOpened(link){
  if(link.nextElementSibling?.matches('[data-not-opened]'))return;
  const said=el('small','来源链接未能打开','desktop-research-muted');
  said.dataset.notOpened='';
  link.after(' ',said);
 }
 function showSources(body,result,run){
  function statement(value){
    if(!value)return;
    const p=el('p',value.text,'memo-research-mainline');
    for(const id of value.source_ids){
      const source=result.sources.find(s=>s.source_id===id);
      if(!source)continue;
      const a=el('a',' '+t(source.source_name));
      a.href=source.url;
      a.onclick=async e=>{
        e.preventDefault();
        try{await api('ai.open_source',{run_id:run,source_id:id,url:source.url});}catch(_){notOpened(a);}
      };
      p.append(a);
    }
    body.append(p);
  }
  statement(result.mainline);
  for(const [index,item] of (result.items||[]).entries()){
    const row=el('article',null,'desktop-research-paper');
    row.append(el('h4',(index+1)+'. '+item.title),el('p',item.what),el('p',item.why));
   for(const id of item.source_ids){
     const source=result.sources.find(s=>s.source_id===id);
     if(!source)continue;
    const a=el('a',t(source.source_name)+' · '+source.title);
     a.href=source.url;
     a.rel='noopener noreferrer';
     a.onclick=async e=>{
       e.preventDefault();
       try{await api('ai.open_source',{run_id:run,source_id:id,url:source.url});}catch(_){notOpened(a);}
     };
    row.append(a,el('small','发布 '+source.published_at.slice(0,10)+' · 取得 '+source.retrieved_at.slice(0,10)+' · '+({feed_summary:'来源摘要',release_notes:'发布记录',release_notes_excerpt:'发布记录节选',article_main_text:'页面正文',article_excerpt:'正文节选'}[source.body_extent]||'正文范围有限'),'memo-research-source-time'));
   }
    body.append(row);
  }
  statement(result.trend);
  if(result.source_failures?.length)body.append(el('p','部分来源读取失败，本次仅依据已取得的材料。','desktop-research-muted'));
 }
 function taskActions(run,binding,container){
  if(binding.result_locator)container.append(btn('查看结果',()=>Memorive.research.openResult(run)));
  if(['QUEUED','RUNNING'].includes(binding.source_status))container.append(btn('取消生成',async e=>{
    e.currentTarget.disabled=true;
    await api('ai.cancel',{run_id:run});
  }));
 }
 Memorive.researchHome=Object.freeze({taskActions,renderAIResult:showSources});
 new MutationObserver(()=>{
   for(const [n,s] of localized){if(n.isConnected)paint(n,s);else localized.delete(n);}
   for(const [n,values] of localizedAttrs){
     if(n.isConnected){for(const [key,s] of Object.entries(values))n.setAttribute(key,t(s));}else localizedAttrs.delete(n);
   }
 }).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
})();

