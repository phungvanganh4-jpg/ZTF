import requests,pathlib,time,json,pandas as pd,gzip
R=pathlib.Path(__file__).resolve().parent
meta=pd.read_csv(R/'selected_ztf_metadata.csv',dtype={'oid':str,'target_id':str,'object_rowid':str})
row=meta[meta.oid=='527205300000263'].iloc[0]
params={'ID':row.oid,'COLLECTION':'ztf_dr24','TIME':'58849 59945','FORMAT':'CSV'}
t=time.monotonic();b=bytearray();record={'params':params,'object_rowid':row.object_rowid,'download_bytes':0}
try:
 with requests.get('https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves',params=params,headers={'Accept-Encoding':'identity'},timeout=(10,65),stream=True) as res:
  record.update(url=res.url,status_code=res.status_code)
  while len(b)<1048576:
   q=res.raw.read(min(65536,1048576-len(b)))
   if not q:break
   b.extend(q)
  with gzip.open(R/'responses/direct_probe.csv.gz','wb') as f:f.write(b)
  print(b[:500].decode('utf8','replace'),flush=True)
except Exception as e:record['error']=repr(e)
finally:
 record.update(download_bytes=len(b),elapsed_s=time.monotonic()-t)
 (R/'direct_probe_receipt.json').write_text(json.dumps(record,indent=2));print(record,flush=True)
