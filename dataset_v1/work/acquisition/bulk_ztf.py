"""Resume bounded TAP spatial joins and batched public ZTF lightcurve tables."""
import argparse,concurrent.futures,gzip,io,json,pathlib,sys,time,threading
from datetime import datetime,timezone
import numpy as np,pandas as pd,requests
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'labels'))
from irsa_batch_query_helpers import tap_request,lc_params,LC_URL
DEADLINE=datetime(2026,10,17,4,10,53,tzinfo=timezone.utc).timestamp()
CAP=1024**3
LOCK=threading.Lock(); RESERVED=0
TRANSPORT=R/'bulk_transport.jsonl';OBJECTLOG=R/'bulk_objects.jsonl'
META=R/'tap';META.mkdir(exist_ok=True)
(R/'responses').mkdir(exist_ok=True)

def logs(p):
 if not p.exists():return []
 out=[]
 for line in p.read_text(encoding='utf8').splitlines():
  try:out.append(json.loads(line))
  except json.JSONDecodeError:pass
 return out

SPENT=sum(x.get('download_bytes',0) for x in logs(TRANSPORT))

def getbytes(kind,idx,url,params=None,data=None,files=None,limit=16*1024**2):
 global SPENT,RESERVED
 with LOCK:
  if time.time()>=DEADLINE or SPENT+RESERVED+limit>CAP:raise RuntimeError('BUDGET_OR_ACQUISITION_DEADLINE')
  RESERVED+=limit
 body=bytearray();start=time.monotonic();record={'kind':kind,'index':idx,'utc':datetime.now(timezone.utc).isoformat(),'download_bytes':0}
 try:
  method='POST' if data is not None else 'GET'
  with requests.request(method,url,params=params,data=data,files=files,headers={'Accept-Encoding':'identity'},stream=True,timeout=(15,180)) as res:
   record.update(http_status=res.status_code,url=res.url)
   while len(body)<limit:
    if time.time()>=DEADLINE:raise RuntimeError('ACQUISITION_DEADLINE_DURING_STREAM')
    part=res.raw.read(min(65536,limit-len(body)))
    if not part:break
    body.extend(part)
   if len(body)==limit:raise RuntimeError('RESPONSE_SIZE_LIMIT')
   if res.status_code!=200:raise RuntimeError('HTTP_'+str(res.status_code)+':'+body[:300].decode('utf8','replace'))
   if body.lstrip().startswith(b'<'):raise RuntimeError(body[:1200].decode('utf8','replace'))
  record['status']='COMPLETE'
  return bytes(body),record
 except Exception as e:
  record.update(status='FAILED',error=repr(e))
  (META/(kind+'_'+str(idx)+'_failure.txt')).write_bytes(body)
  raise
 finally:
  record.update(download_bytes=len(body),elapsed_s=time.monotonic()-start)
  with LOCK:
   SPENT+=len(body);RESERVED-=limit
   with TRANSPORT.open('a',encoding='utf8') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')

def separation(ra,dec,ra0,dec0):
 a=np.sin(np.radians(np.asarray(dec)-dec0)/2)**2+np.cos(np.radians(dec))*np.cos(np.radians(dec0))*np.sin(np.radians(np.asarray(ra)-ra0)/2)**2
 return np.degrees(2*np.arcsin(np.sqrt(np.clip(a,0,1))))*3600

def metadata(candidates):
 frames=[]
 for i,start in enumerate(range(0,len(candidates),600)):
  dest=META/f'matches_{i:03d}.csv'
  if dest.exists():
   frames.append(pd.read_csv(dest,dtype={'target_id':str,'oid':str}));continue
  if time.time()>=DEADLINE:break
  rows=candidates.iloc[start:start+600].to_dict('records')
  url,data,files=tap_request(rows)
  data['QUERY']+=" AND z.filtercode='zr' AND z.ngoodobsrel>=20"
  (META/f'query_{i:03d}.json').write_text(json.dumps({'target_ids':[r['object_rowid'] for r in rows],'query':data['QUERY']},indent=2))
  try:
   body,rec=getbytes('TAP',i,url,data=data,files=files,limit=8*1024**2)
   df=pd.read_csv(io.BytesIO(body),dtype={'target_id':str,'oid':str})
   if not {'target_id','oid','ra','dec'}.issubset(df):raise ValueError('BAD_TAP_SCHEMA')
   dest.write_bytes(body);frames.append(df)
   print('TAP',i,len(rows),len(df),round(rec['elapsed_s'],1),'seconds',flush=True)
  except Exception as e:print('TAP_FAILURE',i,repr(e),flush=True)
 return pd.concat(frames,ignore_index=True) if frames else pd.DataFrame()

def choose(meta,candidates):
 d=meta.merge(candidates[['object_rowid','object_key','label','ra_deg','dec_deg']],left_on='target_id',right_on='object_rowid',how='inner',validate='many_to_one')
 d['sep_arcsec']=separation(d.ra.to_numpy(float),d.dec.to_numpy(float),d.ra_deg.to_numpy(float),d.dec_deg.to_numpy(float))
 d=d[d.sep_arcsec<=1.0]
 d=d.sort_values(['target_id','ngoodobsrel','sep_arcsec','oid'],ascending=[True,False,True,True]).drop_duplicates('target_id')
 conflicts=d.groupby('oid').label.nunique();bad=set(conflicts[conflicts>1].index)
 d=d[~d.oid.isin(bad)]
 d.to_csv(R/'selected_ztf_metadata.csv',index=False)
 done={str(x['object_rowid']) for p in (R/'requests.jsonl',OBJECTLOG) for x in logs(p) if x.get('status')=='MATCHED' and x.get('good_epochs',0)>=20}
 d=d[~d.object_rowid.isin(done)]
 groups=[g.to_dict('records') for _,g in d.groupby('label')]
 seq=[]
 for i in range(max(map(len,groups),default=0)):
  for g in groups:
   if i<len(g):seq.append(g[i])
 print('SELECTED',d.groupby('label').size().to_dict(),'crossclass_oid_conflicts',len(bad),flush=True)
 return seq

def fetch_batch(idx,items):
 path=R/'responses'/f'bulk_{idx:04d}.csv.gz'
 params=lc_params([x['oid'] for x in items],time_range='58849 59945')
 params=[p for p in params if p[0]!='BAD_CATFLAGS_MASK'] # retain raw invalid rows; filter downstream
 try:
  if path.exists():
   with gzip.open(path,'rb') as f:body=f.read()
   url=requests.Request('GET',LC_URL,params=params).prepare().url
  else:
   body,receipt=getbytes('LC',idx,LC_URL,params=params)
   with gzip.open(path,'wb') as f:f.write(body)
   url=receipt['url']
  df=pd.read_csv(io.BytesIO(body),dtype={'oid':str})
  groups={oid:g for oid,g in df.groupby('oid')} if 'oid' in df else {}
  out=[]
  for obj in items:
   rec={'object_rowid':str(obj['object_rowid']),'object_key':obj['object_key'],'label':obj['label'],'ra_deg':obj['ra_deg'],'dec_deg':obj['dec_deg'],'status':'NO_ROWS','good_epochs':0,'response_file':str(path.relative_to(R)),'url':url,'collection':'ztf_dr24','tap_table':'ztf_objects_dr24','matched_reference_sep_arcsec':obj['sep_arcsec'],'transport_receipt':str(TRANSPORT.name),'bulk_index':idx}
   g=groups.get(str(obj['oid']))
   if g is not None:
    flags=pd.to_numeric(g.catflags,errors='coerce');m=pd.to_numeric(g.mag,errors='coerce');e=pd.to_numeric(g.magerr,errors='coerce');t=pd.to_numeric(g.mjd,errors='coerce')
    valid=np.isfinite(m)&(m<=50)&np.isfinite(e)&(e>0)&np.isfinite(t)&flags.notna()&((flags.fillna(32768).astype('int64')&32768)==0)
    n=int(t[valid].nunique());sep=float(obj['sep_arcsec'])
    rec.update(status='MATCHED',rows=len(g),good_rows=int(valid.sum()),good_epochs=n,oid_candidates=[{'oid':str(obj['oid']),'n':n,'sep_arcsec':sep,'ra':float(obj['ra']),'dec':float(obj['dec'])}])
   out.append(rec)
  with LOCK:
   with OBJECTLOG.open('a',encoding='utf8') as f:
    for rec in out:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
  return out
 except Exception as e:
  print('LC_FAILURE',idx,repr(e),flush=True);return []

def counts():
 groups={}
 for p in (R/'requests.jsonl',OBJECTLOG):
  for x in logs(p):
   if x.get('good_epochs',0)>=20:groups[str(x['object_rowid'])]=x['label']
 return {k:sum(v==k for v in groups.values()) for k in ('AGN','STAR_FORMING_GALAXY','VARIABLE')}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--per-class',type=int,default=1800);ap.add_argument('--batch-size',type=int,default=40);ap.add_argument('--workers',type=int,default=2);ap.add_argument('--target',type=int,default=1100);args=ap.parse_args()
 cand=pd.read_csv(R.parent/'labels/query_candidates_priority.csv',dtype={'object_rowid':str}).groupby('label',group_keys=False).head(args.per_class)
 frozen=R/'BULK_CANDIDATE_ORDER.csv'
 if frozen.exists():cand=pd.read_csv(frozen,dtype={'object_rowid':str})
 else:cand.to_csv(frozen,index=False)
 print('BULK_START',len(cand),datetime.now(timezone.utc).isoformat(),flush=True)
 meta=metadata(cand)
 if meta.empty:raise RuntimeError('No TAP metadata; preserve positional-query results')
 sequence=choose(meta,cand)
 # Freeze batch layout once so resume never reassigns an existing response.
 plan=R/'BULK_PLAN.json'
 if plan.exists():batches=json.loads(plan.read_text())
 else:
  batches=[sequence[i:i+args.batch_size] for i in range(0,len(sequence),args.batch_size)]
  plan.write_text(json.dumps(batches))
 completed={x['bulk_index'] for x in logs(OBJECTLOG) if 'bulk_index' in x}
 active={};idx=0
 with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
  while time.time()<DEADLINE:
   current=counts()
   while len(active)<args.workers and idx<len(batches):
    j=idx;idx+=1
    if j in completed:continue
    items=[o for o in batches[j] if current.get(o['label'],0)<args.target]
    if not items:continue
    active[pool.submit(fetch_batch,j,items)]=j
   if not active:break
   done,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
   for f in done:
    j=active.pop(f);rows=f.result()
    print('LC_BATCH',j,'objects',len(rows),'counts',counts(),'bulk_bytes',SPENT,flush=True)
   if all(n>=args.target for n in counts().values()):break
  for f in active:f.result()
 print('BULK_FINISHED',counts(),'bulk_bytes',SPENT,flush=True)

if __name__=='__main__':main()
