import requests,json,pathlib,time
p=pathlib.Path('dataset_v2/work/acquisition')
base='https://ipac-irsa-ztf.s3.amazonaws.com/ztf/enhanced/dr24/lc/hats/'
for rel in ['collection.properties','ztf_dr24_lc-hats/properties','ztf_dr24_lc-hats/partition_info.csv','ztf_dr24_lc-hats_index_objectid/properties','ztf_dr24_lc-hats_index_objectid/partition_info.csv']:
 t=time.time();r=requests.get(base+rel,timeout=60);(p/rel.replace('/','__')).write_bytes(r.content)
 print(rel,r.status_code,len(r.content),round(time.time()-t,2),r.text[:1000],flush=True)
 with (p/'http_receipts.jsonl').open('a') as f:f.write(json.dumps({'url':base+rel,'status':r.status_code,'bytes':len(r.content),'elapsed':time.time()-t})+'\n')

