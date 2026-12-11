"""Bounded public ZTF photometry retrieval; no image or credential access."""
import argparse, concurrent.futures, csv, gzip, io, json, os, pathlib, threading, time
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import requests

ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/'responses'; DATA.mkdir(exist_ok=True)
LOG=ROOT/'requests.jsonl'
LEDGER=ROOT/'download_ledger.json'
ENDPOINT='https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves'
CAP=248*1024*1024  # under authorized256MiB, reserve8MiB for existing-server products
PER_REQUEST=1024*1024
DEADLINE=datetime(2026,10,17,4,10,53,tzinfo=timezone.utc).timestamp()
LOCK=threading.Lock()
records=[json.loads(x) for x in LOG.read_text(encoding='utf-8').splitlines()] if LOG.exists() else []
spent=sum(int(x.get('download_bytes',0)) for x in records)
reserved=0

def dump_ledger():
    LEDGER.write_text(json.dumps({'H':'UNKNOWN','authorization':'User specifically approved this batch additional compact photometry/results <=268435456 bytes while H remains UNKNOWN','batch_authorized_bytes':268435456,'public_acquisition_cap_bytes':CAP,'server_result_reserve_bytes':268435456-CAP,'public_response_bytes':spent,'reserved_inflight_bytes':reserved,'cumulative_50GB_verified':False,'no_raw_images':True,'acquisition_stop_utc':'2026-10-17T04:10:53Z'},indent=2),encoding='utf-8')

def append(rec):
    global spent,reserved
    with LOCK:
        spent+=rec['download_bytes'];reserved-=PER_REQUEST
        with LOG.open('a',encoding='utf-8') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
        records.append(rec);dump_ledger()

def sep(ra,dec,ra0,dec0):
    dra=np.radians(np.asarray(ra,float)-float(ra0));ddec=np.radians(np.asarray(dec,float)-float(dec0))
    a=np.sin(ddec/2)**2+np.cos(np.radians(dec))*np.cos(np.radians(float(dec0)))*np.sin(dra/2)**2
    return np.degrees(2*np.arcsin(np.sqrt(np.clip(a,0,1))))*3600

def evaluate(body, obj):
    df=pd.read_csv(io.BytesIO(body),dtype={'oid':str})
    if df.empty:return {'status':'NO_ROWS','rows':0,'good_epochs':0}
    required={'oid','mjd','mag','magerr','catflags','ra','dec'}
    if not required.issubset(df):return {'status':'UNEXPECTED_COLUMNS','columns':list(df),'rows':len(df),'good_epochs':0}
    flags=pd.to_numeric(df.catflags,errors='coerce')
    good=np.isfinite(pd.to_numeric(df.mag,errors='coerce')) & (pd.to_numeric(df.mag,errors='coerce')<=50) & (pd.to_numeric(df.magerr,errors='coerce')>0) & np.isfinite(pd.to_numeric(df.magerr,errors='coerce')) & np.isfinite(pd.to_numeric(df.mjd,errors='coerce')) & flags.notna() & ((flags.fillna(32768).astype('int64')&32768)==0)
    stats=[]
    for oid,g in df.loc[good].groupby('oid'):
        distance=float(sep(g.ra.median(),g.dec.median(),obj['ra_deg'],obj['dec_deg']))
        if distance<=1.0:
            stats.append({'oid':str(oid),'n':int(g.mjd.nunique()),'sep_arcsec':distance,'ra':float(g.ra.median()),'dec':float(g.dec.median())})
    stats.sort(key=lambda x:(-x['n'],x['sep_arcsec'],x['oid']))
    return {'status':'MATCHED' if stats else 'NO_VALID_1ARCSEC_MATCH','rows':len(df),'good_rows':int(good.sum()),'good_epochs':stats[0]['n'] if stats else 0,'oid_candidates':stats}

def fetch(obj):
    global reserved
    with LOCK:
        if time.time()>=DEADLINE or spent+reserved+PER_REQUEST>CAP:return None
        reserved+=PER_REQUEST;dump_ledger()
    key=str(obj['object_rowid'])
    params={'POS':f"CIRCLE {float(obj['ra_deg']):.10f} {float(obj['dec_deg']):.10f} {1.0/3600:.12f}",'BANDNAME':'r','NOBS_MIN':'20','TIME':'58849 59945','FORMAT':'CSV'}
    rec={'object_rowid':key,'object_key':obj['object_key'],'label':obj['label'],'ra_deg':float(obj['ra_deg']),'dec_deg':float(obj['dec_deg']),'utc':datetime.now(timezone.utc).isoformat(),'params':params,'download_bytes':0,'status':'STARTED'}
    body=bytearray();t0=time.monotonic()
    try:
        with requests.get(ENDPOINT,params=params,headers={'Accept-Encoding':'identity','User-Agent':'ZTF-labelled-dataset-research/1.0'},stream=True,timeout=(12,45)) as r:
            rec['url']=r.url;rec['http_status']=r.status_code;rec['content_type']=r.headers.get('Content-Type');rec['content_encoding']=r.headers.get('Content-Encoding')
            while len(body)<PER_REQUEST:
                block=r.raw.read(min(65536,PER_REQUEST-len(body)))
                if not block:break
                body.extend(block)
            rec['download_bytes']=len(body)
            if len(body)>=PER_REQUEST:rec.update(status='RESPONSE_LIMIT_REACHED',good_epochs=0)
            elif r.status_code!=200:rec.update(status='HTTP_'+str(r.status_code),error=body[:1000].decode('utf-8','replace'),good_epochs=0)
            else:rec.update(evaluate(body,obj))
        path=DATA/(key+'.csv.gz')
        with gzip.open(path,'wb') as f:f.write(body)
        rec['response_file']=str(path.relative_to(ROOT))
    except Exception as e:
        rec['download_bytes']=len(body);rec.update(status='ERROR',error=repr(e),good_epochs=0)
        if body:
            with gzip.open(DATA/(key+'.partial.gz'),'wb') as f:f.write(body)
    rec['elapsed_s']=time.monotonic()-t0
    append(rec)
    return rec

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--candidates',required=True);ap.add_argument('--workers',type=int,default=3);ap.add_argument('--target',type=int,default=1050);ap.add_argument('--max-requests',type=int,default=10000);args=ap.parse_args()
    cand=pd.read_csv(args.candidates,dtype={'object_rowid':str,'source_id':str})
    done={x['object_rowid'] for x in records if 'NUM_OBS' not in x['params']};counts={lab:sum(x.get('good_epochs',0)>=20 for x in records if x['label']==lab) for lab in cand.label.unique()}
    queues={lab:iter(g.to_dict('records')) for lab,g in cand.groupby('label',sort=True)}
    active={};sent=0;attempts={lab:0 for lab in queues}
    def nextone():
        for lab in sorted(queues,key=lambda l:(counts[l],attempts[l],l)):
            if counts[lab]>=args.target:continue
            for obj in queues[lab]:
                if str(obj['object_rowid']) not in done:
                    done.add(str(obj['object_rowid']));attempts[lab]+=1;return obj
        return None
    print('START',datetime.now(timezone.utc).isoformat(),counts,flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        while time.time()<DEADLINE:
            while len(active)<args.workers and sent<args.max_requests:
                obj=nextone()
                if obj is None:break
                active[pool.submit(fetch,obj)]=obj;sent+=1
            if not active:break
            finished,_=concurrent.futures.wait(active,return_when=concurrent.futures.FIRST_COMPLETED)
            for fut in finished:
                obj=active.pop(fut);rec=fut.result()
                if rec is None:print('BUDGET_OR_TIME_STOP',flush=True);return
                if rec.get('good_epochs',0)>=20:counts[obj['label']]+=1
                if len(records)%10==0 or args.max_requests<=6:print('PROGRESS',len(records),counts,'bytes',spent,'last',rec['status'],round(rec['elapsed_s'],2),flush=True)
            if all(v>=args.target for v in counts.values()):break
        for fut,obj in list(active.items()):
            rec=fut.result()
            if rec and rec.get('good_epochs',0)>=20:counts[obj['label']]+=1
    print('FINISHED',counts,'bytes',spent,flush=True)

if __name__=='__main__':main()
