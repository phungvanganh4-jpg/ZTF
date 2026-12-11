"""Bounded official DR24 catalogue match. Actual summary rows are not epoch data."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import csv,io,json,time,threading,sys
import numpy as np
import pandas as pd
import requests
from astropy.table import Table

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
TAP=OUT/'tap';TAP.mkdir(exist_ok=True)
LOCK=threading.Lock()
STATS=['meanmag','medianmag','magrms','medianabsdev','medmagerr','chisq','minmag','maxmag','skewness','vonneumannratio']
COLS=['oid','ra','dec','filtercode','fid','field','ccdid','qid','nobs','nobsrel','ngoodobsrel']+STATS
URL='https://irsa.ipac.caltech.edu/TAP/sync'

def getbatch(i,d):
    dest=TAP/f'matches_{i:04d}.csv';receipt=TAP/f'receipt_{i:04d}.json'
    if dest.exists():
        try:
            f=pd.read_csv(dest,dtype={'oid':str});assert 'target_id' in f
            return i,f
        except Exception:pass
    table=Table({'target_id':np.asarray(d.object_rowid,dtype=np.int64),'ra':np.asarray(d.ra_deg,dtype=float),'dec':np.asarray(d.dec_deg,dtype=float)})
    buf=io.BytesIO();table.write(buf,format='votable')
    query='SELECT t.target_id,'+','.join('z.'+c for c in COLS)+''' FROM TAP_UPLOAD.targets t, ztf_objects_dr24 z
      WHERE CONTAINS(POINT(z.ra,z.dec),CIRCLE(t.ra,t.dec,0.0002777777777777778))=1'''
    data={'REQUEST':'doQuery','LANG':'ADQL','FORMAT':'csv','MAXREC':'50000','UPLOAD':'targets,param:table','QUERY':query}
    rec={'batch':i,'endpoint':URL,'created_utc':datetime.now(timezone.utc).isoformat(),'targets':len(d),'bytes_received':0,'status':'FAILED'};start=time.time();chunks=[]
    try:
        r=requests.post(URL,data=data,files={'table':('targets.vot',buf.getvalue(),'application/x-votable+xml')},timeout=(20,110),stream=True,headers={'Accept-Encoding':'identity'})
        rec['http_status']=r.status_code
        for b in r.iter_content(65536):
            rec['bytes_received']+=len(b)
            if rec['bytes_received']>24*1024**2:raise RuntimeError('one_response_24MiB_local_guard')
            chunks.append(b)
        raw=b''.join(chunks);r.raise_for_status()
        f=pd.read_csv(io.BytesIO(raw),dtype={'oid':str});assert 'target_id' in f,raw[:300]
        if len(f)>=50000:raise RuntimeError('MAXREC reached, incomplete result rejected')
        dest.write_bytes(raw);rec.update(status='OK',match_rows=len(f));print('TAP_OK',i,len(f),rec['bytes_received'],flush=True)
    except Exception as e:
        rec['error']=repr(e);f=pd.DataFrame();print('TAP_FAILED',i,repr(e),flush=True)
        if chunks:(TAP/f'failure_{i:04d}.txt').write_bytes(b''.join(chunks))
    rec['elapsed_seconds']=time.time()-start;receipt.write_text(json.dumps(rec,ensure_ascii=False,indent=2),encoding='utf-8')
    with LOCK:
        with (OUT/'download_receipts.jsonl').open('a',encoding='utf-8') as h:h.write(json.dumps(rec,ensure_ascii=False)+'\n')
    return i,f

def integrate(parts,candidates):
    if not parts:return
    f=pd.concat(parts.values(),ignore_index=True).drop_duplicates(['target_id','oid'])
    m=f.merge(candidates.rename(columns={'object_rowid':'target_id'}),on='target_id',how='inner',validate='many_to_one')
    ra1=np.deg2rad(m.ra);ra2=np.deg2rad(m.ra_deg);d1=np.deg2rad(m.dec);d2=np.deg2rad(m.dec_deg)
    m['match_sep_arcsec']=np.rad2deg(2*np.arcsin(np.sqrt(np.clip(np.sin((d1-d2)/2)**2+np.cos(d1)*np.cos(d2)*np.sin((ra1-ra2)/2)**2,0,1))))*3600
    m['object_rowid']=m.target_id;m['object_id']='v2_obj_'+m.spatial_group_id.astype(int).astype(str).str.zfill(10)
    seg=['target_id','field','ccdid','qid','fid']
    m['segment_match_ambiguous']=m.groupby(seg).oid.transform('nunique')>1
    m['oid_multiple_candidate_groups']=m.groupby('oid').spatial_group_id.transform('nunique')>1
    m['association_usable']=(m.match_sep_arcsec<=1)&~m.segment_match_ambiguous&~m.oid_multiple_candidate_groups
    oldfields=set(pd.read_csv(OUT/'legacy_observed_fields.csv').field.astype(int))
    m['field_not_previously_observed']=~m.field.astype(int).isin(oldfields)
    m['new_skytest_candidate']=m.new_sky_cell_candidate&m.field_not_previously_observed
    m['measurement_kind']='PUBLISHED_LIGHTCURVE_SUMMARY_ONLY'
    m['local_epoch_count_claimed']=0
    # Preserve all bands / segments, including rejected associations with reasons.
    cols=['object_id','object_rowid','label','subclass','ra_deg','dec_deg','spatial_group_id','object_key','oid','ra','dec','filtercode','fid','field','ccdid','qid','match_sep_arcsec','nobs','nobsrel','ngoodobsrel']+STATS+['association_usable','segment_match_ambiguous','oid_multiple_candidate_groups','sky_cell_5deg','nearest_legacy_object_deg','new_sky_cell_candidate','field_not_previously_observed','new_skytest_candidate','label_redshift','measurement_kind','local_epoch_count_claimed']
    m[cols].to_csv(OUT/'new_ztf_matches.csv.tmp',index=False);(OUT/'new_ztf_matches.csv.tmp').replace(OUT/'new_ztf_matches.csv')
    good=m[m.association_usable&(pd.to_numeric(m.ngoodobsrel,errors='coerce')>=20)&pd.to_numeric(m.medianmag,errors='coerce').between(-10,50)].copy()
    # Primary r segment, followed by g; no band or segment merging.
    good['_band_rank']=good.fid.map({2:0,1:1,3:2}).fillna(3)
    selected=good.sort_values(['_band_rank','ngoodobsrel','match_sep_arcsec'],ascending=[True,False,True]).drop_duplicates('object_rowid')
    selected['all_matched_oids']=selected.target_id.map(good.groupby('target_id').oid.agg(';'.join))
    selected['summary_band']=selected.filtercode.map({'zg':'g','zr':'r','zi':'i'})
    selected[cols+['all_matched_oids','summary_band']].to_csv(OUT/'new_objects_with_summary.csv.tmp',index=False);(OUT/'new_objects_with_summary.csv.tmp').replace(OUT/'new_objects_with_summary.csv')
    selected[cols+['all_matched_oids','summary_band']].to_csv(OUT/'new_acquisition_queue.csv.tmp',index=False);(OUT/'new_acquisition_queue.csv.tmp').replace(OUT/'new_acquisition_queue.csv')
    report={'batches_with_valid_responses':len(parts),'matched_rows_all_bands':len(m),'new_independent_objects_with_published_summary':selected.label.value_counts().to_dict(),'new_objects_by_subclass':selected.subclass.value_counts().to_dict(),'new_skytest_candidates_by_class':selected[selected.new_skytest_candidate].label.value_counts().to_dict(),'summary_only_not_epochs':True,'ambiguous_segment_rows':int(m.segment_match_ambiguous.sum()),'oid_multigroup_rows':int(m.oid_multiple_candidate_groups.sum()),'distinct_fields_all_new_matches':int(m.field.nunique()),'distinct_new_fields':int(m[m.field_not_previously_observed].field.nunique()),'medianmag_support_by_class':selected.groupby('label').medianmag.agg(['min','median','max']).to_dict('index')}
    (OUT/'MATCH_PROGRESS.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print('CHECKPOINT',len(parts),report['new_independent_objects_with_published_summary'],flush=True)

def main():
    d=pd.read_csv(OUT/'candidate_queue.csv');parts={};batchsize=600
    tasks=[(i,d.iloc[j:j+batchsize]) for i,j in enumerate(range(0,len(d),batchsize))]
    with ThreadPoolExecutor(max_workers=2) as pool:
        future={pool.submit(getbatch,i,b):i for i,b in tasks}
        for t in as_completed(future):
            i,f=t.result()
            if not f.empty:parts[i]=f
            if len(parts)%4==0:integrate(parts,d)
    integrate(parts,d)
    print('ALL_BATCHES_ATTEMPTED',len(tasks),'OK',len(parts),flush=True)

if __name__=='__main__':main()
