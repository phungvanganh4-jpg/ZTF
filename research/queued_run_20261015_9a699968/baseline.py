"""Guarded local-only development baseline. Defaults to preflight; never opens final-test data."""
import os
for _k in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:
    os.environ[_k]='4'
import sys,json,argparse,hashlib,time,threading,importlib.util,ctypes
from pathlib import Path

ROOT=Path(__file__).resolve().parent
def load(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def digest(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''): h.update(b)
    return h.hexdigest()
def write_new(p,x):
    with Path(p).open('x',encoding='utf-8') as f: json.dump(x,f,indent=2,allow_nan=False)

def memory_limit():
    if os.name!='nt': raise RuntimeError('This entry is approved for the local Windows host only')
    class Memory(ctypes.Structure):
        _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(n,ctypes.c_ulonglong) for n in ['total','available','page','available_page','virtual','available_virtual','extended']]
    m=Memory(); m.length=ctypes.sizeof(m)
    assert ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    cap=min(8589934592,m.available//2)
    class Basic(ctypes.Structure):
        _fields_=[('process_time',ctypes.c_longlong),('job_time',ctypes.c_longlong),('flags',ctypes.c_ulong),
                  ('min_working_set',ctypes.c_size_t),('max_working_set',ctypes.c_size_t),('active',ctypes.c_ulong),
                  ('affinity',ctypes.c_size_t),('priority',ctypes.c_ulong),('scheduling',ctypes.c_ulong)]
    class IO(ctypes.Structure): _fields_=[('i'+str(i),ctypes.c_ulonglong) for i in range(6)]
    class Extended(ctypes.Structure):
        _fields_=[('basic',Basic),('io',IO),('process_memory',ctypes.c_size_t),('job_memory',ctypes.c_size_t),
                  ('peak_process_memory',ctypes.c_size_t),('peak_job_memory',ctypes.c_size_t)]
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.CreateJobObjectW.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p]; api.CreateJobObjectW.restype=ctypes.c_void_p
    api.SetInformationJobObject.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p,ctypes.c_ulong]
    api.AssignProcessToJobObject.argtypes=[ctypes.c_void_p,ctypes.c_void_p]
    api.GetCurrentProcess.restype=ctypes.c_void_p
    handle=api.CreateJobObjectW(None,None); assert handle
    limits=Extended(); limits.basic.flags=0x100; limits.process_memory=cap
    assert api.SetInformationJobObject(handle,9,ctypes.byref(limits),ctypes.sizeof(limits)),ctypes.get_last_error()
    assert api.AssignProcessToJobObject(handle,api.GetCurrentProcess()),ctypes.get_last_error()
    return handle,cap  # Keep handle alive until process exit. No machine-wide setting is changed.

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--run',action='store_true'); ap.add_argument('--readiness',default=str(ROOT/'TRAINING_READINESS.json'))
    args=ap.parse_args(); ready=load(args.readiness)
    gates=['features_accepted_local','trusted_labels_verified','canonical_identity_verified','class_definitions_verified','split_frozen','final_holdout_sealed','scientific_features_approved']
    blocks=[k for k in gates if ready.get(k) is not True]
    blocks += ['package_missing:'+k for k in ['numpy','sklearn','scipy','joblib'] if importlib.util.find_spec(k) is None]
    if blocks or not args.run:
        print(json.dumps({'status':'BLOCKED' if blocks else 'READY_NOT_RUN','blocks':blocks,'actual_fit_count':0,'final_test_opened':False})); return
    # Readiness must reference an accepted development-only payload and a sealed split contract.
    split=load(ready['split_contract']); assert digest(ready['split_contract'])==ready['split_sha256']
    assert split['role']=='DEVELOPMENT_ONLY' and split['final_test_sealed'] is True
    assert split['historical_538_is_fresh_test'] is False and split['identity_conflicts_resolved'] is True
    assert split['seed']==20261015 and 2<=split['folds']<=3
    spec=load(ready['feature_manifest']); assert spec['role']=='DEVELOPMENT_ONLY'
    assert spec['features']==split['features'] and spec['features']
    banned=('ccd','coord','ra','dec','world','id','label','source','path','file','field','zero_mag','class_star','tau','drw')
    for name in spec['features']:
        assert name.lower() not in ('x','y') and not any(token in name.lower().split('_') for token in banned)
        assert not name.lower().startswith(('x_','y_','xwin_','ywin_','zero_mag','class_star'))
        assert spec['semantic_approval'][name]=='VERIFIED'
    payload=Path(spec['path']); assert digest(payload)==spec['sha256']
    assert spec['trusted_label_provenance_sha256']==ready['trusted_label_provenance_sha256']
    guard,cap=memory_limit()
    # Wall watchdog stops only this local process; no external process or server is touched.
    watchdog=threading.Timer(3600,lambda:os._exit(124)); watchdog.daemon=True; watchdog.start()
    import numpy as np, sklearn, joblib
    from sklearn.pipeline import Pipeline
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import LogisticRegression
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.model_selection import StratifiedGroupKFold
    from sklearn.metrics import classification_report,confusion_matrix,f1_score
    with np.load(payload,allow_pickle=False) as z:
        X=z['X']; y=z['y']; groups=z['canonical_id']; feature_names=z['feature_names'].tolist()
    assert X.ndim==2 and X.shape==(len(y),len(feature_names)) and feature_names==spec['features']
    assert len(groups)==len(y) and all(str(v) not in ('','UNKNOWN','UNLABELED') for v in y)
    assert all(str(v) not in ('','UNKNOWN') for v in groups)
    # Only hashes of final-holdout group IDs are read; no final features or labels are loaded.
    sealed=set(split['final_holdout_group_sha256'])
    assert not any(hashlib.sha256(str(g).encode()).hexdigest() in sealed for g in groups)
    assert set(map(str,np.unique(y)))==set(ready['class_definitions'])
    for g in np.unique(groups): assert len(np.unique(y[groups==g]))==1,'LABEL_CONFLICT_WITHIN_OBJECT'
    cv=list(StratifiedGroupKFold(n_splits=split['folds'],shuffle=True,random_state=20261015).split(X,y,groups))
    for tr,va in cv:
        assert not set(groups[tr])&set(groups[va])
        assert set(y[tr])==set(y) and set(y[va])==set(y),'TOO_FEW_CLASS_GROUPS'
    out=ROOT/('baseline_actual_'+time.strftime('%Y%m%d_%H%M%S')); out.mkdir(exist_ok=False)
    log=(out/'FIT_LOG.jsonl').open('x',encoding='utf-8'); fits=0
    def fit_once(model,tr,tag):
        nonlocal fits
        assert fits<24; fits+=1
        log.write(json.dumps({'fit':fits,'tag':tag,'state':'STARTED','rows':len(tr)})+'\n'); log.flush(); os.fsync(log.fileno())
        model.fit(X[tr],y[tr])
        log.write(json.dumps({'fit':fits,'state':'FINISHED'})+'\n'); log.flush()
        return model
    def build(name):
        steps=[('impute',SimpleImputer(strategy='median',add_indicator=True))]
        if name=='LogisticRegression': steps += [('scale',StandardScaler()),('model',LogisticRegression(C=1.0,max_iter=500,random_state=20261015))]
        else: steps += [('model',HistGradientBoostingClassifier(max_iter=100,max_leaf_nodes=15,learning_rate=0.1,early_stopping=False,random_state=20261015))]
        return Pipeline(steps)
    metrics={}
    for name in ['LogisticRegression','HistGradientBoosting']:
        pred=np.empty_like(y)
        for fold,(tr,va) in enumerate(cv): pred[va]=fit_once(build(name),tr,name+':fold'+str(fold)).predict(X[va])
        classes=sorted(np.unique(y).tolist())
        metrics[name]={'classification_report':classification_report(y,pred,output_dict=True,zero_division=0),
                       'class_order':classes,'confusion_matrix':confusion_matrix(y,pred,labels=classes).tolist(),
                       'macro_f1':float(f1_score(y,pred,average='macro')),
                       'AGN_false_negative_count':int(((y=='AGN')&(pred!='AGN')).sum()),
                       'AGN_false_positive_count':int(((y!='AGN')&(pred=='AGN')).sum()),
                       'uncertainty':'No risk guarantee; development OOF only; correlated repeated measurements remain grouped'}
        model=fit_once(build(name),np.arange(len(y)),name+':development_refit'); joblib.dump(model,out/(name+'.joblib'))
    log.close(); watchdog.cancel()
    write_new(out/'EVALUATION.json',{'metrics':metrics,'actual_fit_count':fits,'rows':len(y),'objects':len(np.unique(groups)),
                                   'memory_limit_bytes':cap,'features':feature_names,'split_sha256':ready['split_sha256'],
                                   'numpy':np.__version__,'sklearn':sklearn.__version__,'final_test_opened':False})
    print(str(out))

if __name__=='__main__': main()
