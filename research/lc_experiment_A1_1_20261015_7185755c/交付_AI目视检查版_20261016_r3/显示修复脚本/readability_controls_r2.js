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
