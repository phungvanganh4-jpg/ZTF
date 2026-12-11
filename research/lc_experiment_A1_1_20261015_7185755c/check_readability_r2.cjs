const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict'), path=require('node:path');
const root=__dirname;
const source=fs.readFileSync(path.join(root,'readability_controls_r2.js'),'utf8');
const assets=JSON.parse(fs.readFileSync(path.join(root,'readability_r2_testdata.json'),'utf8'));
const els={};
const $=id=>els[id]||(els[id]={value:'',textContent:'',checked:false});
const ctx=vm.createContext({$,Uint8ClampedArray,Math,Number,Object,assets,assert});
vm.runInContext(source,ctx);
vm.runInContext(`
for(const a of Object.values(assets)){
 const original=toneLut(a,{mode:'original',brightness:0,contrast:1,gamma:1});
 assert.equal(original.length,256);for(let i=0;i<256;i++)assert.equal(original[i],i);
 for(const mode of ['dark','faint','original']){
  for(const gamma of [.5,1,2.5]){
   const t=toneLut(a,{mode,brightness:0,contrast:1,gamma});
   for(let i=0;i<255;i++)assert.ok(t[i]<=t[i+1]);
  }
 }
}
let draws=0;rasterDrawers=[()=>draws++,()=>draws++,()=>draws++];setupDisplay();repaintAll();
const a=Object.values(assets)[0],original=toneLut(a,displayState);
$('brightness').value='30';const before=draws;$('brightness').oninput();
assert.equal(draws-before,3);assert.equal(displayState.brightness,30);
const bright=toneLut(a,displayState);assert.ok(bright.some((v,i)=>v>original[i]));
$('contrast').value='2';$('contrast').oninput();assert.equal(displayState.contrast,2);
$('gamma').value='1.5';$('gamma').oninput();assert.equal(displayState.gamma,1.5);
$('faintPreset').onclick();assert.equal(displayState.mode,'faint');
$('originalPreset').onclick();assert.equal(displayState.mode,'original');
const old=toneLut(a,displayState);for(let i=0;i<256;i++)assert.equal(old[i],i);
$('regionToggle').checked=false;$('regionToggle').onchange();assert.equal(displayState.region,false);
$('displayReset').onclick();assert.equal(displayState.mode,'dark');assert.equal(displayState.region,true);
assert.equal(displayState.brightness,0);assert.equal(displayState.contrast,1);assert.equal(displayState.gamma,1);
`,ctx);

// Changed note-save path must preserve an imported human judgment.
const app=fs.readFileSync(path.join(root,'readability_r2.syntax.js'),'utf8');
const save=app.split('\n').find(s=>s.startsWith('function saveObservation()'));
assert.ok(save.includes('human_observation:(records[id]||empty(id)).human_observation'));
const recordContext=vm.createContext({DATA:{objects:[{source_id:18}]},cursor:0,
 records:{18:{source_id:18,human_observation:'不确定',human_note:'old',user_modified_at:null}},
 $:()=>({value:'unit-test note, never delivered as a human observation'}),storageOK:false,
 empty:id=>({source_id:id,human_observation:'未查看',human_note:'',user_modified_at:null}),message:()=>{},progress:()=>{},Date});
vm.runInContext(save+'\nsaveObservation();',recordContext);
assert.equal(recordContext.records[18].human_observation,'不确定');
assert.equal(recordContext.records[18].human_note,'unit-test note, never delivered as a human observation');
console.log(JSON.stringify({assets:41,monotonic_all_modes_gamma:true,old_display_exact:true,control_handlers_and_three_panel_redraw:true,notes_preserve_human_judgment:true,browser_test:false}));
