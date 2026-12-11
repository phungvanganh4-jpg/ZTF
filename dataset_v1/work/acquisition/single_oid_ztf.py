"""Small independent OID requests: preserve successful files, stop at collection deadline."""
import concurrent.futures,json,time,pathlib,shutil
import pandas as pd
import bulk_ztf as b

def main():
 planfile=b.R/'SINGLE_OID_PLAN.json'
 if planfile.exists():items=json.loads(planfile.read_text())
 else:
  d=pd.read_csv(b.R/'selected_ztf_metadata.csv',dtype={'oid':str,'object_rowid':str,'target_id':str})
  ex=set(pd.read_csv(b.R.parent/'labels/association_exclusions.csv',dtype=str).object_rowid)
  done={str(x['object_rowid']) for p in (b.R/'requests.jsonl',b.OBJECTLOG) for x in b.logs(p) if x.get('status')=='MATCHED'}
  d=d[~d.object_rowid.isin(done|ex)].drop_duplicates('oid')
  groups=[g.sort_values(['ngoodobsrel','oid'],ascending=[False,True]).to_dict('records') for _,g in d.groupby('label')]
  items=[]
  for i in range(max(map(len,groups),default=0)):
   for g in groups:
    if i<len(g):items.append(g[i])
  # Reuse the successful direct probe exactly, with the actual matching metadata.
  probe='527205300000263';ix=next((i for i,x in enumerate(items) if x['oid']==probe),None)
  if ix is not None and (b.R/'responses/direct_probe.csv.gz').exists():
   shutil.copyfile(b.R/'responses/direct_probe.csv.gz',b.R/'responses'/f'bulk_{2000+ix:04d}.csv.gz')
  planfile.write_text(json.dumps(items))
 completed={r['bulk_index'] for r in b.logs(b.OBJECTLOG) if 'bulk_index' in r}
 active={};i=0;target=1120
 print('SINGLE_START',len(items),b.counts(),flush=True)
 with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
  while time.time()<b.DEADLINE and not (b.R/'STOP_SINGLE').exists():
   current=b.counts()
   while len(active)<8 and i<len(items):
    j=i;i+=1;bid=2000+j;obj=items[j]
    if bid in completed or current.get(obj['label'],0)>=target:continue
    active[pool.submit(b.fetch_batch,bid,[obj])]=bid
   if not active:break
   done,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
   for f in done:
    j=active.pop(f);f.result()
    if j%20==0:print('SINGLE_PROGRESS',j,b.counts(),'bulk_bytes',b.SPENT,flush=True)
   if all(n>=target for n in b.counts().values()):break
  for f in active:f.result()
 print('SINGLE_FINISHED',b.counts(),'bulk_bytes',b.SPENT,flush=True)

if __name__=='__main__':main()
