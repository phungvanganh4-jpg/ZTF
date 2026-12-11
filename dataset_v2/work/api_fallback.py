"""Compact official-API supplement for old missing identities outside dense HATS tiles."""
from pathlib import Path
from datetime import datetime,timezone
import concurrent.futures,gzip,io,json,os,sys,threading,time
import numpy as np
import pandas as pd
import requests
R=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'_deps'))
import pyarrow as pa
import pyarrow.parquet as pq
W=R/'work/api';W.mkdir(exist_ok=True)
C=R/'cache/api';C.mkdir(exist_ok=True)
RAW=C/'raw';RAW.mkdir(exist_ok=True)
LOCK=threading.Lock()
URL='https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves'
LOG=W/'requests.jsonl'
STOP=W/'STOP_API'
DEADLINE=time.time()+70*60

def records(p):
    if not p.exists():return []
    return [json.loads(x) for x in p.read_text(encoding='utf8').splitlines() if x.strip()]

def append(p,r):
    with LOCK:
        with p.open('a',encoding='utf8') as f:f.write(json.dumps(r,ensure_ascii=False)+'\n')

def fetch(obj):
    oid=str(obj['primary_ztf_oid']);data=bytearray();start=time.monotonic()
    rec={'object_id':obj['object_id'],'ztf_oid':oid,'label':obj['label'],'utc':datetime.now(timezone.utc).isoformat(),'download_bytes':0,'kind':'OFFICIAL_LC_API','status':'STARTED'}
    params={'ID':oid,'COLLECTION':'ztf_dr24','FORMAT':'CSV'}
    rec['url']=requests.Request('GET',URL,params=params).prepare().url
    try:
        with requests.get(URL,params=params,headers={'Accept-Encoding':'identity'},stream=True,timeout=(10,55)) as res:
            rec['http_status']=res.status_code
            for block in res.iter_content(65536):
                if block:data.extend(block)
                if len(data)>16*1024**2:raise ValueError('RESPONSE_EXCEEDS16MIB')
            if res.status_code!=200:raise ValueError('HTTP_'+str(res.status_code)+':'+data[:300].decode('utf8','replace'))
        df=pd.read_csv(io.BytesIO(data),dtype={'oid':str})
        if not {'oid','mag','magerr','mjd','catflags'}.issubset(df):raise ValueError('EXPECTED_API_COLUMNS_MISSING')
        df=df.loc[df.oid.eq(oid)].copy()
        if df.empty:rec['status']='NO_ROWS';return None
        df['object_id']=obj['object_id'];df['ztf_oid']=oid
        if 'filtercode' in df:df['band']=df.filtercode.astype(str).str.replace('^z','',regex=True)
        elif 'filterid' in df:df['band']=df.filterid.map({1:'g',2:'r',3:'i'})
        else:df['band']=obj.get('band','r')
        df['time_value']=pd.to_numeric(df.mjd,errors='coerce');df['time_kind']='MJD'
        df['source_segment']='ZTF_DR24_API:'+oid;df['source_file']=rec['url'];df['source_epoch_index']=np.arange(len(df))
        df['measurement_kind']='ZTF_NATIVE_PSF_MAG'
        for col in ['mag','magerr','catflags']:df[col]=pd.to_numeric(df[col],errors='coerce')
        flags=df.catflags.fillna(32768).astype('int64')
        df['basic_valid']=np.isfinite(df.mag)&df.mag.le(50)&np.isfinite(df.magerr)&df.magerr.gt(0)&np.isfinite(df.time_value)&df.catflags.notna()&((flags&32768)==0)
        df['catflags_zero']=df.catflags.eq(0)
        with gzip.open(RAW/(oid+'.csv.gz'),'wb') as f:f.write(data)
        rec.update(status='COMPLETE',rows=len(df),valid_rows=int(df.basic_valid.sum()),distinct_valid_epochs=int(df.loc[df.basic_valid,'time_value'].nunique()),raw_file=str((RAW/(oid+'.csv.gz')).relative_to(R)))
        return df
    except Exception as exc:
        rec.update(status='FAILED',error=repr(exc));return None
    finally:
        rec.update(download_bytes=len(data),elapsed_s=time.monotonic()-start);append(LOG,rec)

def save_batch(frames,index):
    if not frames:return
    df=pd.concat(frames,ignore_index=True)
    path=C/f'epochs_api_batch_{index:04d}.parquet';tmp=path.with_suffix('.tmp')
    pq.write_table(pa.Table.from_pandas(df,preserve_index=False),tmp,compression='zstd');os.replace(tmp,path)
    append(W/'batches.jsonl',{'file':str(path.relative_to(R)),'objects':int(df.object_id.nunique()),'rows':len(df),'valid_rows':int(df.basic_valid.sum()),'utc':datetime.now(timezone.utc).isoformat()})
    print('API_BATCH',index,'objects',df.object_id.nunique(),'rows',len(df),'valid',df.basic_valid.sum(),flush=True)

def main():
    d=pd.read_csv(R/'work/acquisition/old_missing_hats_plan.csv',dtype={'object_id':str,'primary_ztf_oid':str})
    priority=pd.read_csv(R/'work/acquisition/partition_priority.csv').head(150)
    reserved=set(zip(priority.norder,priority.npix));d=d[[tuple(x) not in reserved for x in d[['norder','npix']].to_numpy()]]
    prior={r['object_id'] for r in records(LOG)}
    d=d[~d.object_id.isin(prior)].sample(frac=1,random_state=20261017)
    groups=[g.to_dict('records') for _,g in d.groupby('label')]
    items=[g[i] for i in range(max(map(len,groups),default=0)) for g in groups if i<len(g)]
    (W/'QUEUE.json').write_text(json.dumps(items),encoding='utf8')
    active={};pos=0;frames=[];batch=len(records(W/'batches.jsonl'))
    print('API_START',len(items),'workers4',flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        while time.time()<DEADLINE and not STOP.exists():
            while len(active)<4 and pos<len(items):
                obj=items[pos];pos+=1;active[pool.submit(fetch,obj)]=obj['object_id']
            if not active:break
            done,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                active.pop(future);df=future.result()
                if df is not None:frames.append(df)
            if len(frames)>=12:save_batch(frames,batch);batch+=1;frames=[]
        for future in active:
            df=future.result()
            if df is not None:frames.append(df)
    save_batch(frames,batch)
    rr=records(LOG)
    print('API_STOP',len(rr),'success',sum(r['status']=='COMPLETE' for r in rr),'bytes',sum(r['download_bytes'] for r in rr),flush=True)

if __name__=='__main__':main()
