import sys,pathlib,json,io,time
import pandas as pd
import bulk_ztf as b
sys.path.insert(0,str(b.R.parent/'labels'))
from irsa_summary_query_helpers import summary_tap_request

def main():
 d=pd.read_csv(b.R/'selected_ztf_metadata.csv',dtype={'oid':str,'object_rowid':str,'target_id':str})
 ex=pd.read_csv(b.R.parent/'labels/association_exclusions.csv',dtype=str)
 d=d[~d.object_rowid.isin(set(ex.object_rowid))].drop_duplicates('oid')
 oids=d.oid.tolist();results=[]
 for i,start in enumerate(range(0,len(oids),450)):
  dest=b.META/f'published_summary_{i:03d}.csv'
  if dest.exists():raw=dest.read_bytes()
  else:
   if time.time()>=b.DEADLINE:break
   url,data=summary_tap_request(oids[start:start+450])
   try:
    raw,rec=b.getbytes('SUMMARY',i,url,data=data,limit=4*1024**2)
   except Exception as e:
    print('SUMMARY_FAILED',i,repr(e),flush=True);continue
   dest.write_bytes(raw)
  frame=pd.read_csv(io.BytesIO(raw),dtype={'oid':str})
  if 'oid' not in frame:raise RuntimeError('SUMMARY_BAD_SCHEMA')
  results.append(frame)
  pd.concat(results,ignore_index=True).drop_duplicates('oid').to_csv(b.R/'published_summary.csv',index=False)
  print('SUMMARY_BATCH',i,'actual_objects',len(frame),'accumulated',sum(map(len,results)),flush=True)
 print('SUMMARY_DONE',sum(map(len,results)),flush=True)

if __name__=='__main__':main()
