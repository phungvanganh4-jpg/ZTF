from pathlib import Path
import shutil, ast
HERE=Path(__file__).resolve().parent
SRC=HERE.parent/'s18cal_v12_20261016_9b27d4ac'
ROOT='REDACTED_LOCAL_PATH/ztf_s18cal_v12_resume_20261016_c63f8b2e'
PREV='REDACTED_LOCAL_PATH/ztf_s18cal_v12_20261016_9b27d4ac'
core=(SRC/'cal_core.py').read_text(encoding='utf-8').replace("P=Path('"+PREV+"')", "P=Path('"+ROOT+"')\nPREV=Path('"+PREV+"')")
core=core.replace('fields=fields or list(rows[0])','fields=fields or list(dict.fromkeys(k for r in rows for k in r))')
(HERE/'cal_core.py').write_text(core,encoding='utf-8')
pipe=(SRC/'cal_pipeline.py').read_text(encoding='utf-8')
pipe=pipe.replace('from scipy.ndimage import label','from scipy.ndimage import label\nfrom run_budget import checkpoint, guarded_run')
start=pipe.index('def readrect(');end=pipe.index('\ndef refbounds',start)
pipe=pipe[:start]+'''def readrect(meta,bounds):
    checkpoint()
    d=used();b=budget();y0,y1,x0,x1=bounds;n=(y1-y0)*(x1-x0)*4
    if b['billable_baseline_bytes']+d['new_original_pixel_bytes']+n>b['limit_bytes']:
        raise RuntimeError('PIXEL_BUDGET_STOP')
    p=Path(meta['path']);st=p.stat();assert st.st_size==meta['bytes'] and st.st_mtime_ns==meta['mtime_ns'],'INPUT_CHANGED'
    assert meta['bitpix']==-32
    # Reserve the complete rectangle before I/O: an interrupted read is never lost.
    d['new_original_pixel_bytes']+=n
    d['reads'].append({'path':str(p),'bounds_y0_y1_x0_x1':bounds,'bytes':n,'accounting':'FULL_RECTANGLE_RESERVED_BEFORE_READ'})
    with READ_LEDGER.open('w') as f:json.dump(d,f,indent=2)
    a=np.empty((y1-y0,x1-x0),np.float32);rowbytes=(x1-x0)*4
    with p.open('rb',buffering=0) as f:
        for j,y in enumerate(range(y0,y1)):
            f.seek(meta['data_offset']+4*(y*meta['shape'][1]+x0));raw=f.read(rowbytes)
            assert len(raw)==rowbytes;a[j]=np.frombuffer(raw,dtype='>f4')
    h=fits.Header.fromstring(meta['header_cards'],sep='');a*=float(h.get('BSCALE',1));a+=float(h.get('BZERO',0))
    return a,h
''' +pipe[end:]
pipe=pipe.replace("if record.exists() and catp.exists():return name,catread(catp),inf", "if record.exists() and catp.exists():\n        rec=json.load(record.open())\n        assert rec['returncode']==0 and rec.get('measured_seeing')==seeing_value,'REUSE_CONFIG_MISMATCH'\n        return name,catread(catp),inf")
old="with (P/('logs/'+name+'.log')).open('x') as f:r=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,cwd=str(P),timeout=70)\n    dump('state/'+name+'_command.json',{'command':cmd,'returncode':r.returncode,'classifier_in_pilot':False,'measured_seeing':seeing_value})\n    assert r.returncode==0,'SEX_FAILED_'+name"
new="""dump('state/'+name+'_attempt.json',{'command':cmd,'measured_seeing':seeing_value,'timeout_s':300,'start_unix':time.time()})
    result=guarded_run(cmd,P/('logs/'+name+'.log'),300)
    dump('state/'+name+'_command.json',{'command':cmd,**result,'classifier_in_pilot':False,'measured_seeing':seeing_value})
    assert result['returncode']==0,'SEX_FAILED_'+name+'_'+str(result)
"""
assert old in pipe;pipe=pipe.replace(old,new)
pipe=pipe.replace("if state.exists():return json.load(state.open())", "if state.exists():\n        existing=json.load(state.open())\n        if existing['status']=='MEASURED' and existing['seeing']['status']=='SEEING_MEASURED':return existing\n        raise RuntimeError('INCOMPLETE_STATE_MUST_NOT_BE_REUSED')")
pipe=pipe.replace("if see['status']=='SEEING_MEASURED':\n        name,cat,inf=sexrun(v,level,see['seeing_arcsec'],False,'final')", "dump('state/'+key+'_seeing_before_final.json',see)\n    if see['status']=='SEEING_MEASURED':\n        name,cat,inf=sexrun(v,level,see['seeing_arcsec'],False,'final_retry1' if v==3 else 'final')")
# Scope fixes are operational; numerical geometry, seeing and photometry are unchanged.
start=pipe.index('def windows():')
pipe=pipe[:start]+'''def windows():
    level=2049;fails=[]
    for v in [3]+list(range(5,21)):
        checkpoint()
        try:process(v,level)
        except Exception as exc:
            fails.append({'var':v,'error':repr(exc)})
            print('WINDOW_FAILED',v,repr(exc),flush=True)
            if any(x in repr(exc) for x in ['PIXEL_BUDGET_STOP','RESOURCE_BUDGET_STOP']):break
        with (P/'state/window_failures.json').open('w') as f:json.dump(fails,f,indent=2)
        checkpoint()
    # Preserve real pilot values when a final extraction is unresolved; not a final completion.
    for fail in fails:
        v=fail['var'];dst=P/('state/window_%02d_s2049.json'%v)
        if dst.exists():continue
        key='v%02d_s2049'%v;pc=P/('catalogs/'+key+'_pilot.fits')
        if not pc.exists():continue
        rec=json.load((P/('state/'+key+'_pilot_command.json')).open())
        if rec['returncode']!=0:continue
        inf=json.load((P/('state/'+key+'_region.json')).open());cat=catread(pc)
        cat=enrich(v,level,key+'_pilot',cat,inf)
        for r in cat:r['zero_quality']=False;r['check_quality']=False
        sf=P/('state/'+key+'_seeing_before_final.json');see=json.load(sf.open()) if sf.exists() else {'status':'SEEING_UNRESOLVED'}
        dump(str(dst),{'var':v,'scale':level,'name':key+'_pilot','region':inf,'seeing':see,'catalog':cat,'n_zero_candidates':0,'n_dim_candidates':0,'status':'PILOT_ONLY_FINAL_FAILED','failure':fail['error']})
    print('MEASUREMENT_STAGE_COMPLETE',flush=True)
if __name__=='__main__':
    try:windows()
    finally:checkpoint(save=True)
'''
(HERE/'cal_pipeline.py').write_text(pipe,encoding='utf-8')
for name in ['01_Codex最小执行方案.md']:
    shutil.copyfile(SRC/name,HERE/name)
for p in HERE.glob('*.py'):ast.parse(p.read_text(encoding='utf-8'))
print('RESUME_SCRIPTS_BUILT',HERE)
