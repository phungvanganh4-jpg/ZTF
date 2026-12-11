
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
function progress(){const n=DATA.source_ids.filter(id=>((records[id]||empty(id)).human_observation!=='未查看'||(records[id]||empty(id)).human_note.trim()!=='')).length;$('progress').max=DATA.source_ids.length;$('progress').value=n;$('progressText').textContent='有备注或旧记录 '+n+' / '+DATA.source_ids.length;}
function saveObservation(){const id=DATA.objects[cursor].source_id;records[id]={source_id:id,human_observation:(records[id]||empty(id)).human_observation,human_note:$('note').value,user_modified_at:new Date().toISOString()};if(storageOK)persist();else message('记录仅在当前页面，请导出 JSON；未覆盖旧存储。');progress();}
// Display-only tone mapping of the exact downloaded 8-bit previews.
// No smoothing, source detection, photometry, or change to scientific status.
let displayState={mode:'dark',brightness:0,contrast:1,gamma:1,region:true};
let rasterDrawers=[];
function toneLut(asset,state){
 const lut=new Uint8ClampedArray(256);
 for(let i=0;i<256;i++){
  let u;
  if(state.mode==='original')u=i/255;
  else{
   const q=Math.sinh(i/255*Math.asinh(10))/10;
   const high=state.mode==='faint'?2.5:4;
   u=(q-(asset.displayMedian-.5*asset.displayMad))/(asset.displayMad*(high+.5));
  }
  u=.08+state.contrast*(u-.08)+state.brightness/255;
  u=Math.pow(Math.max(0,Math.min(1,u)),1/state.gamma);
  lut[i]=Math.round(255*u);
 }
 return lut;
}
function repaintAll(){
 for(const draw of rasterDrawers)draw();
 $('brightnessValue').textContent=displayState.brightness;
 $('contrastValue').textContent=displayState.contrast.toFixed(2)+'×';
 $('gammaValue').textContent=displayState.gamma.toFixed(2);
 $('displayMode').textContent=({dark:'暗背景',faint:'弱源显示',original:'旧显示对照'})[displayState.mode];
 for(const id of ['brightness','contrast','gamma'])$(id).value=displayState[id];
 $('regionToggle').checked=displayState.region;
}
function setupDisplay(){
 for(const id of ['brightness','contrast','gamma'])$(id).oninput=()=>{displayState[id]=Number($(id).value);repaintAll()};
 for(const [id,mode] of [['darkPreset','dark'],['faintPreset','faint'],['originalPreset','original']]){
  $(id).onclick=()=>{displayState={mode,brightness:0,contrast:1,gamma:1,region:displayState.region};repaintAll()};
 }
 $('displayReset').onclick=()=>{displayState={mode:'dark',brightness:0,contrast:1,gamma:1,region:true};repaintAll()};
 $('regionToggle').onchange=()=>{displayState.region=$('regionToggle').checked;repaintAll()};
}
function renderCard(c){
 const el=document.createElement('article');el.className='card';
 const h=document.createElement('h3');h.textContent=c.role+' · var '+c.var;el.append(h);
 const hint=document.createElement('div');hint.className='regionCaption';hint.textContent='虚线框 = 中央观察区，不是已确认目标';el.append(hint);
 const view=document.createElement('div');view.className='viewport';
 const stage=document.createElement('div');stage.className='rasterStage';view.append(stage);
 let scale=1,x=0,y=0,start=null;
 function transform(){stage.style.transform=`translate(${x}px,${y}px) scale(${scale})`}
 const a=DATA.preview_planes[c.image];
 if(a){
  const gray=Uint8Array.from(atob(a.gray),x=>x.charCodeAt(0));
  const alpha=Uint8Array.from(atob(a.alpha),x=>x.charCodeAt(0));
  const canvas=document.createElement('canvas');canvas.width=a.width;canvas.height=a.height;
  canvas.setAttribute('role','img');canvas.setAttribute('aria-label','Source '+c.source_id+' var '+c.var+' 真实像素预览；中央区域不代表已确认目标');
  stage.append(canvas);
  const region=document.createElement('div');region.className='centralRegion';region.setAttribute('aria-hidden','true');stage.append(region);
  const ctx=canvas.getContext('2d'),im=ctx.createImageData(a.width,a.height);
  function draw(){
   const lut=toneLut(a,displayState);
   for(let j=0;j<gray.length;j++){
    const v=lut[gray[j]];im.data[4*j]=v;im.data[4*j+1]=v;im.data[4*j+2]=v;im.data[4*j+3]=alpha[j];
   }
   ctx.putImageData(im,0,0);region.hidden=!displayState.region;
  }
  rasterDrawers.push(draw);draw();
  view.addEventListener('wheel',e=>{e.preventDefault();scale=Math.max(1,Math.min(12,scale*(e.deltaY<0?1.15:1/1.15)));transform()},{passive:false});
  view.onpointerdown=e=>{start=[e.clientX-x,e.clientY-y];view.setPointerCapture(e.pointerId)};
  view.onpointermove=e=>{if(start){x=e.clientX-start[0];y=e.clientY-start[1];transform()}};
  view.onpointerup=()=>start=null;view.onpointercancel=()=>start=null;
 }else{stage.textContent='该图的像素数据缺失，无法查看。'}
 const controls=document.createElement('div');controls.className='bar';
 for(const [label,fn] of [['放大',()=>{scale=Math.min(12,scale*1.4);transform()}],['缩小',()=>{scale=Math.max(1,scale/1.4);transform()}],['恢复位置',()=>{scale=1;x=0;y=0;transform()}]]){
  const b=document.createElement('button');b.textContent=label;b.onclick=fn;b.disabled=!a;controls.append(b);
 }
 el.append(view,controls);
 const text=document.createElement('div');text.className='muted';text.textContent='65×65 原有像素 · 未对齐 · 没有目标身份或检测结论';el.append(text);
 const details=document.createElement('details'),sum=document.createElement('summary'),pre=document.createElement('pre');
 sum.textContent='来源与显示限制';
 pre.textContent='来源：'+c.image_parent+'\nHDU: '+c.image_hdu+'；原星表行: '+c.original_row_zero_based+'\n裁切范围：'+JSON.stringify(c.bounds_zero_based_exclusive)+'\n位置关系未认证；虚线框只表示图框中央17×17像素，没有误差范围或天体位置含义。\n显示只重映射已下载的8位PNG灰度；旧版截断/量化细节无法恢复。不平滑、不去噪、不添加星点，不可用于测光。';
 details.append(sum,pre);el.append(details);return el;
}


function renderAiReview(o){
 const box=$('aiReview');box.replaceChildren();
 const r=DATA.ai_review.by_source[String(o.source_id)];if(!r)return;
 const labels={usable_for_limited_visual_description:'可做有限外观描述',poor:'可读性差',uncertain:'不确定'};
 const feature={visible_compact_patch:'可见紧致亮斑',weak_patch:'弱亮斑候选',not_discernible:'未辨认出中央亮斑',uncertain:'中央外观不确定'};
 const h=document.createElement('h3');h.textContent='AI已看过 · '+labels[r.overall_readability];box.append(h);
 const scope=document.createElement('div');scope.className='muted';scope.textContent='AI图像描述，不是人工确认或科学资格。你无需逐项填写。';box.append(scope);
 const p=document.createElement('p');p.textContent=r.cross_frame_description;box.append(p);
 const follow=document.createElement('p');follow.textContent='后续工程建议：'+r.engineering_followup;box.append(follow);
 const d=document.createElement('details'),s=document.createElement('summary');s.textContent='展开逐图AI记录';d.append(s);
 for(const f of r.frames){const item=document.createElement('div');item.className='frameReview';
  const title=document.createElement('b');title.textContent='var '+f.var+' · '+feature[f.central_feature];item.append(title);
  for(const text of [f.description,'背景：'+f.background,'邻近结构：'+f.nearby_structure]){const p=document.createElement('p');p.textContent=text;item.append(p)}
  const conf=document.createElement('div');conf.className='muted';conf.textContent='外观判断把握：'+({high:'较高',medium:'中等',low:'较低'}[f.visual_confidence]||f.visual_confidence)+'；不是身份概率。';item.append(conf);d.append(item);
 }box.append(d);
}

function render(){rasterDrawers=[];const o=DATA.objects[cursor];renderAiReview(o);$('objectTitle').textContent='Source '+o.source_id;$('position').textContent=(cursor+1)+' / '+DATA.objects.length;$('science').textContent='历史匹配 '+o.matched_epochs+' / 21 · '+o.science_state;$('jump').value=String(o.source_id);$('prev').disabled=cursor===0;$('next').disabled=cursor===DATA.objects.length-1;$('cards').replaceChildren(...o.cards.map(renderCard));const r=records[o.source_id]||empty(o.source_id);for(const el of document.querySelectorAll('input[name="observation"]'))el.checked=el.value===r.human_observation;$('note').value=r.human_note;message(!storageOK?'浏览器存储不可读或原记录校验失败，未覆盖；请导出备份。':r.user_modified_at?'最近修改：'+r.user_modified_at:'未填写观察；切换源不会创建记录。');progress();}
function move(step){const next=cursor+step;if(next>=0&&next<DATA.objects.length){cursor=next;render()}}
for(const o of DATA.objects){const option=document.createElement('option');option.value=o.source_id;option.textContent='Source '+o.source_id+' · '+o.matched_epochs+' 次匹配';$('jump').append(option)}
for(const s of STATUS){const label=document.createElement('label'),radio=document.createElement('input');radio.type='radio';radio.name='observation';radio.value=s;radio.disabled=true;radio.onchange=saveObservation;label.append(radio,document.createTextNode(' '+s));$('choices').append(label)}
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
$('availability').textContent=DATA.notice;$('version').textContent=DATA.dataset_version+' · '+DATA.source_description;if(DATA.qa_only)$('qaBanner').classList.remove('hidden');setupDisplay();render();repaintAll();
