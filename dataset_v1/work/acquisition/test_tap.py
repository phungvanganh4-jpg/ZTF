import sys,pathlib,requests,pandas as pd,json,time
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'labels'))
from irsa_batch_query_helpers import tap_request
c=pd.read_csv(R.parent/'labels/query_candidates_priority.csv',dtype={'object_rowid':str}).groupby('label').head(2)
url,data,files=tap_request(c.to_dict('records'))
data['QUERY']+=" AND z.filtercode='zr' AND z.ngoodobsrel>=20"
start=time.time()
with requests.post(url,data=data,files=files,headers={'Accept-Encoding':'identity'},timeout=(10,180),stream=True) as r:
 b=r.raw.read(2*1024*1024)
 (R/'tap_test_response.csv').write_bytes(b)
 result={'status':r.status_code,'bytes':len(b),'elapsed_s':time.time()-start,'query':data['QUERY'],'limit_bytes':2*1024*1024}
 (R/'tap_test_receipt.json').write_text(json.dumps(result,indent=2))
 print(result,flush=True);print(b[:2000].decode('utf8','replace'),flush=True)
