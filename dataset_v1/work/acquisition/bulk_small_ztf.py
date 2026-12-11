"""Resume only remaining lightcurve tables using smaller batches after proxy timeout."""
import concurrent.futures,json,time,pathlib
import pandas as pd
import bulk_ztf as b

def main():
 candidates=pd.read_csv(b.R/'BULK_CANDIDATE_ORDER.csv',dtype={'object_rowid':str})
 planfile=b.R/'BULK_SMALL_PLAN.json'
 if planfile.exists():plan=json.loads(planfile.read_text())
 else:
  original=json.loads((b.R/'BULK_PLAN.json').read_text())
  done={str(r['object_rowid']) for p in (b.R/'requests.jsonl',b.OBJECTLOG) for r in b.logs(p) if r.get('status')=='MATCHED'}
  exclusion=b.R.parent/'labels/association_exclusions.csv'
  exclude=set(pd.read_csv(exclusion,dtype=str).object_rowid) if exclusion.exists() else set()
  items=[];oids=set()
  for group in original:
   for o in group:
    if str(o['object_rowid']) in done or str(o['object_rowid']) in exclude or str(o['oid']) in oids:continue
    items.append(o);oids.add(str(o['oid']))
  # Keep neighbouring fields together for cheaper archive file access.
  items.sort(key=lambda o:(o['field'],o['ccdid'],o['qid'],o['oid']))
  plan=[items[i:i+10] for i in range(0,len(items),10)]
  planfile.write_text(json.dumps(plan))
 completed={r['bulk_index'] for r in b.logs(b.OBJECTLOG) if 'bulk_index' in r}
 print('SMALL_START',len(plan),'batches',b.counts(),flush=True)
 active={};i=0;target=1120
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  while time.time()<b.DEADLINE and not (b.R/'STOP_ACQUISITION').exists():
   counts=b.counts()
   while len(active)<4 and i<len(plan):
    j=i;i+=1;bid=1000+j
    if bid in completed:continue
    items=[o for o in plan[j] if counts.get(o['label'],0)<target]
    if not items:continue
    active[pool.submit(b.fetch_batch,bid,items)]=bid
   if not active:break
   done,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
   for f in done:
    j=active.pop(f);rows=f.result()
    print('SMALL_BATCH',j,'objects',len(rows),'counts',b.counts(),'bulk_bytes',b.SPENT,flush=True)
   if all(n>=target for n in b.counts().values()):break
  for f in active:f.result()
 print('SMALL_FINISHED',b.counts(),'bulk_bytes',b.SPENT,flush=True)

if __name__=='__main__':main()
