"""Acquire fresh public OIDs only; retain all receipts and stop before delivery."""
import concurrent.futures
import json
import time
from urllib.parse import urlparse, parse_qs
import pandas as pd
import bulk_ztf as b

b.DEADLINE = min(b.DEADLINE, 1792209000.0)  # 2026-10-17 03:50:00 UTC

def main():
    d = pd.read_csv(b.R/'selected_ztf_metadata.csv', dtype={'oid':str,'target_id':str,'object_rowid':str})
    ex = set(pd.read_csv(b.R.parent/'labels/association_exclusions.csv', dtype=str).object_rowid)
    done = {str(r['object_rowid']) for p in (b.R/'requests.jsonl', b.OBJECTLOG) for r in b.logs(p) if r.get('status')=='MATCHED'}
    tried = set()
    for r in b.logs(b.TRANSPORT):
        if r.get('kind') == 'LC':
            tried.update(parse_qs(urlparse(r.get('url','')).query).get('ID', []))
    # Failed pre-header requests do not record a URL; use the already frozen plans.
    old = json.loads((b.R/'SINGLE_OID_PLAN.json').read_text())
    for r in b.logs(b.TRANSPORT):
        j=r.get('index')
        if r.get('kind')=='LC' and isinstance(j,int) and 2000<=j<2000+len(old):
            tried.add(str(old[j-2000]['oid']))
    d=d[~d.object_rowid.isin(done|ex) & ~d.oid.isin(tried)].drop_duplicates('oid')
    # A fixed, bounded sampling order for throughput, not a scientific quality cut.
    d['priority_moderate_nobs']=d.ngoodobsrel.between(200,1500)
    d=d.sample(frac=1,random_state=20261017).sort_values('priority_moderate_nobs',ascending=False,kind='stable')
    groups=[g.to_dict('records') for _,g in d.groupby('label')]
    items=[g[i] for i in range(max(map(len,groups),default=0)) for g in groups if i<len(g)]
    plan=b.R/'BALANCED_SINGLE_PLAN.json'
    if plan.exists(): items=json.loads(plan.read_text())
    else: plan.write_text(json.dumps(items))
    completed={r['index'] for r in b.logs(b.TRANSPORT) if r.get('kind')=='LC' and isinstance(r.get('index'),int) and r['index']>=30000}
    active={}; i=0
    print('BALANCED_START',len(items),b.counts(),'deadline',b.DEADLINE,flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        while time.time()<b.DEADLINE and not (b.R/'STOP_BALANCED').exists():
            current=b.counts()
            while len(active)<4 and i<len(items):
                j=i;i+=1;idx=30000+j
                if idx in completed or current.get(items[j]['label'],0)>=300:continue
                active[pool.submit(b.fetch_batch,idx,[items[j]])]=idx
            if not active:break
            finished,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
            for f in finished:
                idx=active.pop(f); f.result()
                if idx%10==0:print('BALANCED_PROGRESS',idx,b.counts(),'bytes',b.SPENT,flush=True)
            if all(v>=300 for v in b.counts().values()):break
        for f in active:f.result()
    print('BALANCED_FINISHED',b.counts(),'bytes',b.SPENT,flush=True)

if __name__=='__main__':main()
