
'use strict';
const DATA=JSON.parse(document.getElementById('dataset').textContent);
const $=id=>document.getElementById(id), STATUS=['未查看','看起来是同一个点','疑似混叠','疑似错配','不确定'];
const KEY='ztf-human-observation:'+DATA.dataset_version, SCHEMA='ztf-human-observation-v1';
let cursor=0,records={},pending=null,storageOK=true;
function empty(id){return{source_id:id,human_observation:'未查看',human_note:'',user_modified_at:null}}
function validate(doc){
 if(!doc||doc.schema!==SCHEMA||doc.dataset_version!==DATA.dataset_version)throw Error('版本不匹配，未导入。');
 const ids=DATA.source_ids.slice().sort((a,b)=>String(a).localeCompare(String(b)));
 if(!Array.isArray(doc.source_ids)||JSON.stringify(doc.source_ids.slice().sort((a,b)=>String(a).localeCompare(String(b))))!==JSON.stringify(ids))throw Error('固定源集合不匹配，未导入。');
 if(!Array.isArray(doc.records)||doc.records.length!==ids.length)throw Error('记录数量不匹配，未导入。');
 const seen=new Set(),out={};
 for(const r of doc.records){
  if(!ids.includes(r.source_id)||seen.has(r.source_id)||!STATUS.includes(r.human_observation)||typeof r.human_note!=='string'||r.human_note.length>10000||!(r.user_modified_at===null||typeof r.user_modified_at==='string'&&Number.isFinite(Date.parse(r.user_modified_at))))throw Error('记录字段、源ID或修改时间无效，未导入。');
  seen.add(r.source_id);out[r.source_id]={source_id:r.source_id,human_observation:r.human_observation,human_note:r.human_note,user_modified_at:r.user_modified_at};
 }return out;
}
function documentValue(){return{schema:SCHEMA,dataset_version:DATA.dataset_version,source_description:DATA.source_description,source_ids:DATA.source_ids,exported_at:new Date().toISOString(),records:DATA.source_ids.map(id=>records[id]||empty(id)),notice:'人工观察，不是科学认证、身份接受或标签。'}}
function message(t){$('msg').textContent=t}
function persist(){try{localStorage.setItem(KEY,JSON.stringify(documentValue()));message('已保存在当前浏览器。')}catch(e){storageOK=false;message('浏览器本地保存不可用，请立即导出 JSON 备份。')}}
try{const raw=localStorage.getItem(KEY);if(raw)records=validate(JSON.parse(raw));}catch(e){storageOK=false;message('原有本地记录未能读取，未覆盖；请先保留备份。')}
function progress(){const n=DATA.source_ids.filter(id=>(records[id]||empty(id)).human_observation!=='未查看').length;$('progress').max=DATA.source_ids.length;$('progress').value=n;$('progressText').textContent='已记录 '+n+' / '+DATA.source_ids.length;}
function saveObservation(){const id=DATA.objects[cursor].source_id;records[id]={source_id:id,human_observation:document.querySelector('input[name="observation"]:checked').value,human_note:$('note').value,user_modified_at:new Date().toISOString()};if(storageOK)persist();else message('记录仅在当前页面，请导出 JSON；未覆盖旧存储。');progress();}
function renderCard(c){
 const el=document.createElement('article');el.className='card';const h=document.createElement('h3');h.textContent=c.role+' · '+(c.var===null?'窗口未确认':'var '+c.var);el.append(h);
 const view=document.createElement('div');view.className='viewport';let image=null,scale=1,x=0,y=0,start=null;
 function transform(){if(image)image.style.transform=`translate(${x}px,${y}px) scale(${scale})`}
 const controls=document.createElement('div');controls.className='bar';
 for(const [label,action] of [['放大',()=>{scale=Math.min(12,scale*1.3);transform()}],['缩小',()=>{scale=Math.max(1,scale/1.3);transform()}],['恢复视图',()=>{scale=1;x=0;y=0;transform()}]]){const b=document.createElement('button');b.textContent=label;b.disabled=!c.image;b.onclick=action;controls.append(b);}
 if(c.image && /^assets\/[A-Za-z0-9_./-]+$/.test(c.image)&&!c.image.includes('..')){
  image=document.createElement('img');image.src=c.image;image.alt=c.role+' source '+c.source_id;image.draggable=false;view.append(image);
  view.addEventListener('wheel',e=>{e.preventDefault();scale=Math.min(12,Math.max(1,scale*(e.deltaY<0?1.15:1/1.15)));transform()},{passive:false});
  view.onpointerdown=e=>{start=[e.clientX-x,e.clientY-y];view.setPointerCapture(e.pointerId)};view.onpointermove=e=>{if(start){x=e.clientX-start[0];y=e.clientY-start[1];transform()}};view.onpointerup=()=>start=null;view.onpointercancel=()=>start=null;
  image.onerror=()=>{view.textContent='图像文件无法读取；不能据此进行观察。';for(const b of controls.children)b.disabled=true};
 }else{const box=document.createElement('div');box.className='missing';const title=document.createElement('b');title.textContent='真实图像未取得';const reason=document.createElement('span');reason.textContent=c.reason;box.append(title,reason);view.append(box)}
 el.append(view,controls);const a=document.createElement('div');a.className='muted';a.textContent=c.alignment+' · 无未经核验的目标标记、标尺或方向';el.append(a);
 const details=document.createElement('details'),sum=document.createElement('summary'),pre=document.createElement('pre');sum.textContent='展开来源与定位依据';const show={...c};delete show.image;delete show.reason;pre.textContent=Object.entries(show).map(([k,v])=>k+': '+(v===null?'未确认':typeof v==='object'?JSON.stringify(v):v)).join('\n');details.append(sum,pre);el.append(details);return el;
}
function render(){const o=DATA.objects[cursor];$('objectTitle').textContent='Source '+o.source_id;$('position').textContent=(cursor+1)+' / '+DATA.objects.length;$('science').textContent='历史匹配 '+o.matched_epochs+' / 21 · '+o.science_state;$('jump').value=String(o.source_id);$('prev').disabled=cursor===0;$('next').disabled=cursor===DATA.objects.length-1;$('cards').replaceChildren(...o.cards.map(renderCard));const r=records[o.source_id]||empty(o.source_id);for(const el of document.querySelectorAll('input[name="observation"]'))el.checked=el.value===r.human_observation;$('note').value=r.human_note;message(!storageOK?'浏览器存储不可读或原记录校验失败，未覆盖；请导出备份。':r.user_modified_at?'最近修改：'+r.user_modified_at:'未填写观察；切换源不会创建记录。');progress();}
function move(step){const next=cursor+step;if(next>=0&&next<DATA.objects.length){cursor=next;render()}}
for(const o of DATA.objects){const option=document.createElement('option');option.value=o.source_id;option.textContent='Source '+o.source_id+' · '+o.matched_epochs+' 次匹配';$('jump').append(option)}
for(const s of STATUS){const label=document.createElement('label'),radio=document.createElement('input');radio.type='radio';radio.name='observation';radio.value=s;radio.onchange=saveObservation;label.append(radio,document.createTextNode(' '+s));$('choices').append(label)}
$('note').addEventListener('input',saveObservation);$('prev').onclick=()=>move(-1);$('next').onclick=()=>move(1);$('jump').onchange=()=>{cursor=DATA.objects.findIndex(o=>String(o.source_id)===$('jump').value);render()};
document.addEventListener('keydown',e=>{if(e.target.matches('input,textarea,select')||e.target.isContentEditable||$('conflict').open)return;if(e.key==='ArrowLeft'){e.preventDefault();move(-1)}if(e.key==='ArrowRight'){e.preventDefault();move(1)}});
function download(name,text,type){const u=URL.createObjectURL(new Blob([text],{type})),a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),2000)}
$('jsonExport').onclick=()=>download('ZTF_人工观察_'+DATA.dataset_version+'.json',JSON.stringify(documentValue(),null,2),'application/json');
function csv(v){let s=String(v??'');if(/^[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}
$('csvExport').onclick=()=>{const cols=['dataset_version','source_description','source_id','human_observation','human_note','user_modified_at'];const lines=[cols.map(csv).join(',')];for(const r of documentValue().records)lines.push([DATA.dataset_version,DATA.source_description,r.source_id,r.human_observation,r.human_note,r.user_modified_at].map(csv).join(','));download('ZTF_人工观察.csv','\ufeff'+lines.join('\r\n'),'text/csv;charset=utf-8')};
$('importBtn').onclick=()=>$('importFile').click();
function substantive(r){return r&&(r.user_modified_at!==null||r.human_observation!=='未查看'||r.human_note!=='')}
function merge(useIncoming){for(const id of DATA.source_ids){const incoming=pending[id],local=records[id];if(!substantive(incoming))continue;if(!substantive(local)||useIncoming)records[id]=incoming;}pending=null;if(storageOK)persist();render();message('导入已完成；科学状态与原始来源未更改。');}
$('importFile').onchange=async e=>{try{const f=e.target.files[0];if(!f)return;if(f.size>1000000)throw Error('文件超过1MB，未读取。');pending=validate(JSON.parse(await f.text()));const conflicts=DATA.source_ids.filter(id=>substantive(records[id])&&substantive(pending[id])&&JSON.stringify(records[id])!==JSON.stringify(pending[id]));if(conflicts.length){$('conflictText').textContent='冲突源：'+conflicts.join('、');$('conflict').showModal()}else merge(true);}catch(err){pending=null;message(err.message)}finally{e.target.value=''}};
$('keepLocal').onclick=()=>{$('conflict').close();merge(false)};$('useImport').onclick=()=>{$('conflict').close();merge(true)};$('cancelImport').onclick=()=>{$('conflict').close();pending=null;message('已取消导入，原记录未更改。')};$('conflict').addEventListener('cancel',()=>{pending=null});
$('availability').textContent='部分交付：界面已备，真实图像 '+DATA.real_image_count+' 张。历史累计下载 H 未知，图像转移受阻；当前不能完成图像确认。';$('version').textContent=DATA.dataset_version+' · '+DATA.source_description;if(DATA.qa_only)$('qaBanner').classList.remove('hidden');render();
