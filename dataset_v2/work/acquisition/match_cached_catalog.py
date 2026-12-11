"""Incrementally match existing reliable labels to cached HATS rows, offline only."""
import argparse,json,pickle,time,pathlib
import hats_acquire as h
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.spatial import cKDTree

def xyz(ra,dec):
    a=np.deg2rad(ra);d=np.deg2rad(dec);return np.column_stack((np.cos(d)*np.cos(a),np.cos(d)*np.sin(a),np.sin(d)))

def no_network(*a,**k):raise RuntimeError('OFFLINE_RANGE_NOT_CACHED')
h.get=no_network
R=h.R; cache=R/'catalog_tree.pkl';v1=h.ROOT.parent/'dataset_v1'
if cache.exists():
    with cache.open('rb') as f:tree,labels=pickle.load(f)
else:
    z=np.load(v1/'work/labels/candidate_index.npz',allow_pickle=False)
    labels=pd.DataFrame({k:z[k] for k in z.files})
    labels=labels[~labels.label_conflict].drop_duplicates('spatial_group_id').reset_index(drop=True)
    tree=cKDTree(xyz(labels.ra_deg.to_numpy(),labels.dec_deg.to_numpy()))
    with cache.open('wb') as f:pickle.dump((tree,labels),f,protocol=5)
print('CATALOG_TREE_READY',len(labels),flush=True)
old=pd.read_csv(v1/'objects.csv');ids=dict(zip(old.spatial_group_id.astype(int),old.object_id))
coadd=pd.read_csv(v1/'supplemental_existing_coadds/objects_labels.csv.gz')
cg='catalog_spatial_group_id' if 'catalog_spatial_group_id' in coadd else 'spatial_group_id'
for x in coadd.itertuples():ids.setdefault(int(getattr(x,cg)),x.object_id)
labels['object_id']=[ids.get(int(g),f'v2_obj_{int(g):010d}') for g in labels.spatial_group_id]
labels['label']=labels.label_code.map({0:'AGN',1:'STAR_FORMING_GALAXY',2:'VARIABLE'})
dest=R/'matched_extra_identities.csv';excl=R/'cached_identity_exclusions.csv';status=R/'cached_match_status.jsonl'
known=set()
for f in h.CACHE.glob('epochs_batch_*.parquet'):
    if '.tmp.' not in f.name:known.update(pq.read_table(f,columns=['ztf_oid'])['ztf_oid'].to_pylist())
history=pd.read_csv(dest,dtype={'oid':str}) if dest.exists() else pd.DataFrame()
done=set()
if status.exists():
    done={x['batch'] for x in map(json.loads,status.read_text(encoding='utf8').splitlines()) if x['status']=='COMPLETE'}
radius=2*np.sin(np.deg2rad(1/3600)/2)

def scan():
    global history
    if h.MANIFEST.exists():
        for line in h.MANIFEST.read_text(encoding='utf8').splitlines():
            try:known.update(str(x['ztf_oid']) for x in json.loads(line).get('object_details',[]))
            except json.JSONDecodeError:pass
    count=0
    for meta in (h.CACHE/'ranges').glob('*/metadata_*.json'):
        info=json.loads(meta.read_text());fi=int(meta.stem.split('_')[-1]);folder=meta.parent
        remote=h.RangeFile(info['url'],folder/f'file{fi}',info['size'])
        try:pf=pq.ParquetFile(remote,pre_buffer=False)
        except RuntimeError:continue
        for rg in range(pf.metadata.num_row_groups):
            batch=f'catalog_{folder.name}_f{fi}_rg{rg}'
            if batch in done:continue
            try:
                meta_table=pf.read_row_group(rg,columns=['objectid','objra','objdec','fieldid','rcid','filterid'],use_threads=False)
                md=meta_table.to_pandas();dist,idx=tree.query(xyz(md.objra.to_numpy(),md.objdec.to_numpy()),k=2,distance_upper_bound=radius,workers=1)
                found=np.isfinite(dist[:,0]);unique=found&~np.isfinite(dist[:,1]);positions=np.where(unique)[0]
                if not len(positions):done.add(batch);h.append(status,{'batch':batch,'status':'COMPLETE','matches':0});continue
                m=md.iloc[positions].reset_index(drop=True);lab=labels.iloc[idx[positions,0]].reset_index(drop=True)
                out=lab[['object_id','object_rowid','spatial_group_id','label','label_code','ra_deg','dec_deg']].copy()
                out['oid']=m.objectid.astype(str);out['ztf_ra']=m.objra;out['ztf_dec']=m.objdec
                out['field']=m.fieldid;out['fid']=m.filterid;out['rcid']=m.rcid;out['ccdid']=m.rcid//4+1;out['qid']=m.rcid%4+1
                out['match_sep_arcsec']=np.rad2deg(2*np.arcsin(dist[positions,0]/2))*3600
                out['source_url']=info['url'];out['source_row_group']=rg;out['source_match']='existing_reliable_label_index_to_cached_HATS_1arcsec'
                combined=pd.concat([history,out],ignore_index=True).drop_duplicates(['object_id','oid'])
                combined=combined.drop(columns=['identity_ambiguity'],errors='ignore')
                key=['object_id','field','fid','rcid'];bad=combined.groupby(key).oid.nunique();bad=bad[bad>1].reset_index()[key]
                if len(bad):
                    combined=combined.merge(bad.assign(identity_ambiguity=True),on=key,how='left');combined['identity_ambiguity']=combined.identity_ambiguity.fillna(False)
                else:combined['identity_ambiguity']=False
                eligible=combined[~combined.identity_ambiguity & ~combined.oid.isin(known)]
                eligible=eligible[eligible.oid.isin(out.oid)].copy();eligible['primary_ztf_oid']=eligible.oid
                # Read entire already cached group only after confirming useful targets.
                if len(eligible):
                    table=pf.read_row_group(rg,columns=h.COLS,use_threads=False)
                    result=h.emit(table,eligible,batch,info['url'],rg);count+=result['objects'];known.update(eligible.oid)
                    print('CACHED_CATALOG_BATCH',batch,result['objects'],result['segments'],result['rows'],flush=True)
                # Source metadata can be cached when photometry is still in flight; wait
                # until the complete group is available before registering completion.
                else:pf.read_row_group(rg,columns=['lightcurve.catflags'],use_threads=False)
                history=combined
                temp=dest.with_suffix('.tmp.csv');history.to_csv(temp,index=False);temp.replace(dest)
                ex=history[history.identity_ambiguity];temp=excl.with_suffix('.tmp.csv');ex.to_csv(temp,index=False);temp.replace(excl)
                done.add(batch);h.append(status,{'batch':batch,'status':'COMPLETE','matches':len(out),'unique_targets':len(eligible),'ambiguous_hats_rows':int((found&~unique).sum()),'global_ambiguous_segments':len(ex)})
            except RuntimeError:continue
            except Exception as e:
                h.append(status,{'batch':batch,'status':'FAILED','error':repr(e)});print('CACHED_MATCH_FAILURE',batch,repr(e),flush=True)
    return count

ap=argparse.ArgumentParser();ap.add_argument('--watch',action='store_true');ap.add_argument('--minutes',type=float,default=120);args=ap.parse_args()
end=time.time()+args.minutes*60
while True:
    print('CACHED_SCAN_NEW_OBJECTS',scan(),flush=True)
    if not args.watch or time.time()>end or (R/'STOP_CACHED_MATCH').exists():break
    time.sleep(20)
