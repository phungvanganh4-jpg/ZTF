"""Integrate immutable label checkpoints and measured epochs; never train."""
from pathlib import Path
import argparse,hashlib,json,shutil,sys
from datetime import datetime,timezone
import numpy as np
import pandas as pd

R=Path(__file__).resolve().parents[1]
L=R/'work/labels'
PUB=['meanmag','medianmag','magrms','medianabsdev','medmagerr','chisq','minmag','maxmag','skewness','vonneumannratio','mag_range']
IDT={x:str for x in ['object_id','primary_ztf_oid','ztf_oid','oid','source_id','object_key','identity_group_id','inherited_identity_group_id']}

def read(p,**kwargs):return pd.read_csv(p,dtype=IDT,low_memory=False,**kwargs)
def truth(s):return s.fillna(False).astype(str).str.lower().isin(['true','1'])
def dump(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def stable_split(group):
    n=int.from_bytes(hashlib.blake2b(('dataset_v2_split_20261017:'+str(group)).encode(),digest_size=8).digest(),'big')
    return 'validation' if n%10==0 else 'train'

def prepare(out):
    out.mkdir(parents=True,exist_ok=False)
    old=read(R/'baseline_v1/objects.csv');old['is_legacy_primary']=True;old['origin']='REUSED_V1_PRIMARY'
    old['label_status']='ACCEPTED';old['primary_summary_band']=old.band
    old['summary_available']=True
    oldspl=read(R/'baseline_v1/splits.csv').set_index('object_id')
    old['split']=old.object_id.map(oldspl.split)
    old['identity_group_id']=old.object_id.map(oldspl.identity_group_id)
    old['sky_cell_5deg']=(np.floor((old.dec_deg+90)/5)*72+np.floor(old.ra_deg/5)).astype(int)
    legacy=read(R/'baseline_v1/all_view_splits.csv').set_index('object_id')
    chk=json.loads((L/'LATEST_QUALIFIED_CHECKPOINT.json').read_text(encoding='utf8'))
    new=read(Path(chk['path'])/'objects.csv')
    cand=read(L/'candidate_queue.csv')
    new=new.merge(cand[['object_rowid','coord_epoch','catalog','source_file','source_data_row','source_id','label_rule','raw_label']],on='object_rowid',how='left',validate='one_to_one')
    new['is_legacy_primary']=False;new['origin']='NEW_LABEL_TAP_ASSOCIATION'
    new['label_status']='ACCEPTED';new['summary_available']=True
    new['primary_summary_band']=new.summary_band;new['primary_ztf_oid']=new.oid
    new['label_source']=new.catalog
    extra_manifest=json.loads((L/'LATEST_CACHED_EXTRA.json').read_text(encoding='utf8'))
    extra=read(extra_manifest['enriched_identities_file'])
    extra_labels=read(extra_manifest['label_records_file'])
    extra['is_legacy_primary']=extra.object_id.isin(old.object_id)
    extra['origin']='CACHED_HATS_LABEL_ASSOCIATION';extra['summary_available']=False
    extra['label_source']=extra.catalog;extra['primary_ztf_oid']=extra.oid
    extra['label_status']=np.where(truth(extra.get('identity_ambiguity',pd.Series(False,index=extra.index)))|extra.id_label_conflict.eq(1)|extra.spatial_label_conflict.eq(1),'PENDING_CONFLICT','ACCEPTED')
    pending_path=Path(chk['path'])/'identity_pending.csv'
    pending_ids=set()
    if pending_path.exists():
        pending=read(pending_path);pending_ids=set(pending.object_id)
        pending.to_csv(out/'identity_pending.csv',index=False)
        extra.loc[extra.object_id.isin(pending_ids),'label_status']='PENDING_CONFLICT'
    # TAP metadata takes precedence; cached evidence is additive and can revoke a sky claim.
    oldids=set(old.object_id);newids=set(new.object_id)
    additions=extra[~extra.object_id.isin(oldids|newids)].drop_duplicates('object_id')
    obj=pd.concat([old,new,additions],ignore_index=True,sort=False).drop_duplicates('object_id')
    assert obj.object_id.is_unique
    conflict_groups=obj.groupby('spatial_group_id').label.nunique()
    conflicts=set(conflict_groups[conflict_groups>1].index)
    obj.loc[obj.spatial_group_id.isin(conflicts),'label_status']='PENDING_CONFLICT'
    # Old primary is canonical for any duplicate group; maintain an explicit alias ledger.
    obj['_rank']=np.where(obj.is_legacy_primary,0,np.where(obj.object_id.isin(legacy.index),1,2))
    obj=obj.sort_values(['_rank','object_id'])
    canonical=obj.groupby('spatial_group_id',dropna=False).object_id.first().to_dict()
    alias=obj[['object_id','spatial_group_id']].copy()
    alias['canonical_object_id']=alias.spatial_group_id.map(canonical)
    alias.to_csv(out/'identity_aliases.csv',index=False)
    obj=obj[obj.object_id.eq(obj.spatial_group_id.map(canonical))].copy()
    obj['identity_group_id']=obj.identity_group_id.fillna(obj.spatial_group_id.map(lambda x:'v2_group_'+str(int(x))))
    cells=set(read(L/'FROZEN_NEW_SKY_TEST_CELLS.csv').sky_cell_5deg.astype(int))
    obj['in_frozen_new_sky_region']=obj.sky_cell_5deg.fillna(-1).astype(int).isin(cells)
    obj['strict_new_sky_eligible']=truth(obj.get('new_skytest_candidate',pd.Series(False,index=obj.index)))
    extra_revoked=set(extra.loc[truth(extra.any_legacy_field_overlap),'object_id'])
    obj.loc[obj.object_id.isin(extra_revoked),'strict_new_sky_eligible']=False
    for idx,row in obj.iterrows():
        oid=row.object_id
        if oid in legacy.index:
            obj.loc[idx,'split']=legacy.loc[oid,'split']
            obj.loc[idx,'identity_group_id']=legacy.loc[oid,'identity_group_id']
            obj.loc[idx,'evaluation_role']='LEGACY_EVALUATED_TEST' if legacy.loc[oid,'split']=='test' else 'LEGACY_SPLIT_RETAINED'
        elif row.in_frozen_new_sky_region:
            obj.loc[idx,'split']='test_new_sky' if row.strict_new_sky_eligible else 'heldout_quarantine'
            obj.loc[idx,'evaluation_role']='NEW_SKY_SEALED' if row.strict_new_sky_eligible else 'REGION_SEALED_QUALIFICATION_PENDING'
        else:
            obj.loc[idx,'split']=stable_split(row.spatial_group_id)
            obj.loc[idx,'evaluation_role']='NEW_DEVELOPMENT'
    obj.loc[obj.label_status.ne('ACCEPTED'),'split']='pending_label_conflict'
    obj['test_sealed']=obj.split.isin(['test','test_new_sky','heldout_quarantine'])
    obj['local_epoch_count_claimed']=0 # Set only from actual epoch snapshot below.
    obj.drop(columns=['_rank'],inplace=True)
    obj.sort_values('object_id').to_csv(out/'objects.csv',index=False)
    obj[['object_id','identity_group_id','spatial_group_id','label','split','evaluation_role','label_status','test_sealed']].to_csv(out/'splits.csv',index=False)
    oldlabels=read(R/'baseline_v1/labels.csv')
    queuedlabels=cand.merge(new[['object_id','object_rowid']],on='object_rowid',how='inner')
    queuedlabels['adopted_label']=queuedlabels.label
    extra_labels['adopted_label']=extra_labels.label
    labels=pd.concat([oldlabels,queuedlabels,extra_labels],ignore_index=True,sort=False)
    amap=dict(zip(alias.object_id,alias.canonical_object_id))
    labels['object_id']=labels.object_id.map(lambda x:amap.get(x,x))
    labels=labels[labels.object_id.isin(obj.object_id)].drop_duplicates(['object_id','catalog','source_file','source_data_row','label_rule'])
    labels.to_csv(out/'labels.csv',index=False)
    exclusions=[]
    for path,reason in [(L/'GLOBAL_IDENTITY_EXCLUSIONS.csv','GLOBAL_SHARED_OID_IDENTITY_PENDING'),(R/'work/acquisition/cached_identity_exclusions.csv','AMBIGUOUS_CACHED_ASSOCIATION')]:
        if path.exists():
            e=read(path)
            if len(e):
                e=e.rename(columns={'oid':'ztf_oid'})
                e['reason']=e.get('reason',pd.Series(reason,index=e.index)).fillna(reason)
                e['object_id']=e.object_id.map(lambda x:amap.get(x,x))
                exclusions.append(e[['object_id','ztf_oid','reason']])
    ex=pd.concat(exclusions,ignore_index=True).drop_duplicates() if exclusions else pd.DataFrame(columns=['object_id','ztf_oid','reason'])
    ex.to_csv(out/'measurement_identity_exclusions.csv',index=False)
    bpub=read(R/'baseline_v1/features.csv')
    bpub=bpub[['object_id']+['pub_r_'+x for x in PUB]].rename(columns={'pub_r_'+x:'pub_'+x for x in PUB})
    bpub['band']='r';bpub['ztf_oid']=bpub.object_id.map(old.set_index('object_id').primary_ztf_oid)
    npub=new[['object_id','summary_band','oid']+[x for x in PUB if x!='mag_range']].rename(columns={'summary_band':'band','oid':'ztf_oid',**{x:'pub_'+x for x in PUB}})
    npub['pub_mag_range']=npub.pub_maxmag-npub.pub_minmag
    pub=pd.concat([bpub,npub],ignore_index=True)
    pub['object_id']=pub.object_id.map(lambda x:amap.get(x,x))
    pub=pub[pub.object_id.isin(obj.object_id)].drop_duplicates(['object_id','band'])
    pub['measurement_kind']='PUBLISHED_SUMMARY';pub.to_csv(out/'published_features.csv',index=False)
    shutil.copy2(L/'FROZEN_NEW_SKY_TEST_CELLS.csv',out/'FROZEN_NEW_SKY_TEST_CELLS.csv')
    shutil.copy2(L/'FROZEN_NEW_SKY_TEST_POLICY.json',out/'FROZEN_NEW_SKY_TEST_POLICY.json')
    dump(out/'identity_inputs.json',{'utc':datetime.now(timezone.utc).isoformat(),'label_checkpoint':chk,'extra_checkpoint':extra_manifest,'objects_pre_epoch_join':len(obj),'label_conflict_groups':len(conflicts),'training_performed':False})
    print('PREPARED',out,len(obj),obj.groupby('label').size().to_dict(),flush=True)

def finalize(out,features):
    obj=read(out/'objects.csv')
    cov=read(features/'measurement_coverage.csv')
    cov=cov[cov.object_id.isin(obj.object_id)]
    obj=obj.drop(columns=[x for x in cov.columns if x!='object_id' and x in obj],errors='ignore')
    # Coverage absent from the frozen epoch snapshot is really zero, not a TAP nobs claim.
    joined=obj.merge(cov,on='object_id',how='left',validate='one_to_one')
    for c in cov.columns:
        if c=='object_id':continue
        if c.startswith(('actual_','n_')):joined[c]=pd.to_numeric(joined[c],errors='coerce').fillna(0).astype('int64')
        if c in ['has_actual_valid_time_series','r_primary_ge5','r_primary_ge20','g_only']:joined[c]=truth(joined[c])
    joined['local_epoch_count_claimed']=joined.actual_valid_measurements
    joined['summary_only']=truth(joined.summary_available)&~joined.has_actual_valid_time_series
    joined['data_status']=np.where(joined.has_actual_valid_time_series,'ACTUAL_VALID_EPOCHS',np.where(joined.summary_only,'PUBLISHED_STATISTICS_ONLY',np.where(joined.actual_rows.gt(0),'INVALID_EPOCHS_ONLY','LABEL_ONLY_AWAITING_SNAPSHOT')))
    joined.to_csv(out/'objects.csv',index=False)
    joined[['object_id']+[x for x in cov.columns if x!='object_id']].to_csv(out/'measurement_coverage.csv',index=False)
    count=[]
    for label,g in joined.groupby('label'):
        accepted=g[g.label_status.eq('ACCEPTED')]
        n=accepted.n_valid_epochs_primary_r
        count.append({'label':label,'independent_objects':len(accepted),'objects_with_features_or_epochs':int((accepted.summary_only|accepted.has_actual_valid_time_series).sum()),'label_only_awaiting_snapshot':int(accepted.data_status.eq('LABEL_ONLY_AWAITING_SNAPSHOT').sum()),'only_published_statistics':int(accepted.summary_only.sum()),'objects_with_valid_epochs_any_band':int(accepted.has_actual_valid_time_series.sum()),'objects_with_r_primary_ge5':int(accepted.r_primary_ge5.sum()),'objects_with_r_primary_ge20':int(accepted.r_primary_ge20.sum()),'r_valid_1_4':int(((n>=1)&(n<5)).sum()),'r_valid_5_19':int(((n>=5)&(n<20)).sum()),'g_only':int(accepted.g_only.sum()),'valid_measurements':int(accepted.actual_valid_measurements.sum()),'legacy_primary_objects':int(accepted.is_legacy_primary.sum()),'legacy_primary_with_valid_epochs':int(accepted.loc[accepted.is_legacy_primary,'has_actual_valid_time_series'].sum())})
    counts=pd.DataFrame(count);counts.to_csv(out/'class_counts.csv',index=False)
    dist=joined[joined.n_valid_epochs_primary_r>0].groupby('label').n_valid_epochs_primary_r.describe(percentiles=[.25,.5,.75,.95])
    dist.to_csv(out/'valid_points_distribution.csv')
    joined.groupby(['label','subclass']).agg(objects=('object_id','size'),actual_timeseries=('has_actual_valid_time_series','sum'),r_ge20=('r_primary_ge20','sum')).to_csv(out/'subclass_counts.csv')
    joined.groupby(['split','label']).agg(objects=('object_id','size'),actual_timeseries=('has_actual_valid_time_series','sum'),r_ge20=('r_primary_ge20','sum')).to_csv(out/'split_counts.csv')
    featurepath=str(features.relative_to(R)).replace('\\','/')
    dump(out/'feature_snapshot.json',{'path':featurepath,'table_objects':len(joined),'only_manifested_completed_parts':True})
    checks={'old_primary_ids_retained':set(read(R/'baseline_v1/objects.csv').object_id)<=set(joined.object_id),'old_splits_unchanged':False,'unique_canonical_objects':bool(joined.object_id.is_unique),'one_identity_one_split':bool(joined.groupby('identity_group_id').split.nunique().max()==1),'frozen_new_sky_cells_no_new_train_or_validation':bool(not ((~joined.is_legacy_primary)&joined.in_frozen_new_sky_region&joined.split.isin(['train','validation'])&~joined.object_id.str.startswith('coadd_group_')).any()),'accepted_labels_have_provenance':set(joined.loc[joined.label_status.eq('ACCEPTED'),'object_id'])<=set(read(out/'labels.csv').object_id),'training_performed':False}
    old=read(R/'baseline_v1/splits.csv').set_index('object_id').split
    now=joined.set_index('object_id').split
    checks['old_splits_unchanged']=bool(old.eq(now.reindex(old.index)).all())
    registry=read(R/'baseline_v1/all_view_splits.csv').set_index('object_id')
    retained=registry.index.intersection(now.index)
    checks['retained_legacy_coadd_and_primary_splits_unchanged']=bool(registry.loc[retained,'split'].eq(now.loc[retained]).all())
    baseline_labels=read(R/'baseline_v1/objects.csv').set_index('object_id').label
    checks['old_primary_labels_unchanged']=bool(baseline_labels.eq(joined.set_index('object_id').label.reindex(baseline_labels.index)).all())
    dump(out/'RELEASE_CHECKS.json',checks)
    assert all(v for k,v in checks.items() if k!='training_performed'),checks
    dump(out/'DATASET_CARD.json',{'version':out.name,'utc':datetime.now(timezone.utc).isoformat(),'counts':count,'objects':len(joined),'valid_timeseries_objects':int(joined.has_actual_valid_time_series.sum()),'actual_rows':int(joined.actual_rows.sum()),'actual_valid_measurements':int(joined.actual_valid_measurements.sum()),'r_ge20_objects':int(joined.r_primary_ge20.sum()),'time_semantics':'MJD/HMJD retained separately, never renamed or concatenated blindly','formal_P_status':'P1/P2 observed descriptive values available; formal P1/P2/P3 need unverified relative-system/noise covariance qualification','old_test_is_new_test':False,'training_performed':False})
    dump(R/'CURRENT_RELEASE.json',{'release_path':str(out.relative_to(R)).replace('\\','/'),'feature_snapshot':featurepath,'utc':datetime.now(timezone.utc).isoformat()})
    # Top-level convenience CSVs point at this complete release; prior releases remain intact.
    for name in ['objects.csv','labels.csv','splits.csv','published_features.csv','measurement_coverage.csv','class_counts.csv','DATASET_CARD.json']:
        shutil.copy2(out/name,R/name)
    for source,target in [('primary_r_features.csv','features_observed_r.csv'),('features_by_segment.csv','features_by_segment.csv'),('primary_features_by_band.csv','features_by_band.csv'),('flux_feature_schema.json','flux_feature_schema.json')]:
        shutil.copy2(features/source,R/target)
    manifest=read(features/'measurement_parts.csv')
    manifest['part_path']=manifest.part_path.map(lambda x:featurepath+'/'+str(x).replace('\\','/'))
    manifest.to_csv(R/'measurements_manifest.csv',index=False)
    print(json.dumps({'release':str(out),'counts':count,'checks':checks},ensure_ascii=False),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['prepare','finalize']);ap.add_argument('--release',required=True);ap.add_argument('--features')
    a=ap.parse_args();out=R/'releases'/a.release
    if a.action=='prepare':prepare(out)
    else:finalize(out,Path(a.features).resolve())
