"""At most two explicitly authorized diagnostic requests; own files only."""
import csv,gzip,io,json,time
from datetime import datetime,timezone
from pathlib import Path
import pandas as pd
import requests

ROOT=Path(__file__).resolve().parent
ACQ=ROOT.parent/'acquisition'
OUT=ROOT/'public_access_diagnostics'
OUT.mkdir(exist_ok=True)

def request_one(name,url,params=None,cap=1048576):
    b=bytearray();start=time.monotonic()
    rec={'name':name,'requested_url':url,'params':params,'utc':datetime.now(timezone.utc).isoformat(),
         'cap_bytes':cap,'download_bytes':0,'requests_attempted':1,'no_retry':True}
    try:
        with requests.get(url,params=params,headers={'Accept-Encoding':'identity'},stream=True,
                          timeout=(10,55),allow_redirects=False) as r:
            rec.update(url=r.url,http_status=r.status_code,content_type=r.headers.get('Content-Type'))
            while len(b)<cap:
                block=r.raw.read(min(65536,cap-len(b)))
                if not block:break
                b.extend(block)
            rec['status']='CAP_REACHED' if len(b)>=cap else 'COMPLETE_BODY'
            path=OUT/(name+'.'+('csv.gz' if name=='moderate_oid' else 'html.gz'))
            with gzip.open(path,'wb') as f:f.write(b)
            rec['body_file']=str(path)
    except Exception as e:rec.update(status='ERROR',error=repr(e))
    rec.update(download_bytes=len(b),elapsed_s=time.monotonic()-start)
    if name=='moderate_oid' and rec.get('http_status')==200 and b:
        try:
            d=pd.read_csv(io.BytesIO(b),dtype={'oid':str})
            rec.update(csv_rows=len(d),oids=d.oid.unique().tolist(),finite_mjd=int(pd.to_numeric(d.mjd,errors='coerce').notna().sum()))
        except Exception as e:rec['csv_parse_error']=repr(e)
    with (OUT/(name+'_receipt.json')).open('w',encoding='utf-8') as f:json.dump(rec,f,indent=2)
    print(json.dumps(rec),flush=True)
    return rec

def main():
    if (OUT/'DIAGNOSTIC_SUMMARY.json').exists():
        print('Already completed two-request diagnostic; not repeated.');return
    meta=pd.read_csv(ACQ/'selected_ztf_metadata.csv',dtype={'oid':str,'object_rowid':str,'target_id':str})
    used=set()
    for name in ('requests.jsonl','bulk_objects.jsonl'):
        for line in (ACQ/name).read_text().splitlines():
            rec=json.loads(line)
            used.update(str(c['oid']) for c in rec.get('oid_candidates',[]))
    c=meta[(meta.ngoodobsrel>=80)&(meta.ngoodobsrel<=150)&(meta.field<1000)&~meta.oid.isin(used)]
    row=c.sort_values(['nobs','oid']).iloc[len(c)//2].to_dict()
    (OUT/'moderate_candidate_metadata.json').write_text(json.dumps(row,indent=2),encoding='utf-8')
    receipts=[request_one('moderate_oid','https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves',
                {'ID':row['oid'],'COLLECTION':'ztf_dr24','TIME':'58849 59945','FORMAT':'CSV'})]
    receipts.append(request_one('official_lightcurve_documentation',
                                'https://caltech-ipac.github.io/irsa-tutorials/ztf-lightcurves/',cap=262144))
    summary={'actual_diagnostic_requests':len(receipts),'download_bytes':sum(r['download_bytes'] for r in receipts),
             'H':'UNKNOWN','cumulative_50GB_compliance':'NOT_CERTIFIED','budget_authority':'Parent-authorized maximum two public compact-data diagnostic requests',
             'receipt_files':[r['name']+'_receipt.json' for r in receipts],'no_main_acquisition_files_modified':True,
             'no_training':True,'no_images':True}
    (OUT/'DIAGNOSTIC_SUMMARY.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary),flush=True)

if __name__=='__main__':main()
