"""Fetch actual epochs for previously frozen new-sky evaluation identities."""
from pathlib import Path
import concurrent.futures,json,time,os
import api_fallback as base
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

base.W=base.R/'work/api_sky';base.W.mkdir(exist_ok=True)
base.RAW=base.C/'raw_sky';base.RAW.mkdir(exist_ok=True)
base.LOG=base.W/'requests.jsonl'
base.STOP=base.W/'STOP_API'

def save(frames,index):
    if not frames:return
    df=pd.concat(frames,ignore_index=True)
    p=base.C/f'epochs_api_batch_sky_{index:04d}.parquet'
    tmp=p.with_suffix('.tmp')
    pq.write_table(pa.Table.from_pandas(df,preserve_index=False),tmp,compression='zstd');os.replace(tmp,p)
    base.append(base.W/'batches.jsonl',{'file':str(p.relative_to(base.R)),'objects':int(df.object_id.nunique()),'rows':len(df),'valid_rows':int(df.basic_valid.sum())})
    print('SKY_BATCH',index,'objects',df.object_id.nunique(),'rows',len(df),flush=True)

def main():
    d=pd.read_csv(base.R/'work/labels/new_sky_priority_queue_initial.csv',dtype={'oid':str})
    d=d.rename(columns={'oid':'primary_ztf_oid'});d['band']=d.summary_band
    prior={r['object_id'] for r in base.records(base.LOG)}
    d=d[~d.object_id.isin(prior)]
    groups=[g.to_dict('records') for _,g in d.groupby('label')]
    items=[g[i] for i in range(max(map(len,groups),default=0)) for g in groups if i<len(g)]
    (base.W/'QUEUE.json').write_text(json.dumps(items),encoding='utf8')
    frames=[];active={};pos=0;batch=len(base.records(base.W/'batches.jsonl'))
    deadline=time.time()+45*60
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        while time.time()<deadline and not base.STOP.exists():
            while len(active)<2 and pos<len(items):
                obj=items[pos];pos+=1;active[pool.submit(base.fetch,obj)]=obj['object_id']
            if not active:break
            done,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                active.pop(future);df=future.result()
                if df is not None:frames.append(df)
            if len(frames)>=12:save(frames,batch);batch+=1;frames=[]
        for future in active:
            df=future.result()
            if df is not None:frames.append(df)
    save(frames,batch)
    rr=base.records(base.LOG)
    print('SKY_STOP',len(rr),'success',sum(r['status']=='COMPLETE' for r in rr),'bytes',sum(r['download_bytes'] for r in rr),flush=True)

if __name__=='__main__':main()
