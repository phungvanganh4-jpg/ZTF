"""Attach original label provenance to zero-download HATS-cache identities."""
from pathlib import Path
import argparse,json,sqlite3
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from expand_candidates import xyz,skycell

P=Path(__file__).resolve().parent;ROOT=P.parents[2];V1=ROOT/'dataset_v1'

def main():
    a=argparse.ArgumentParser();a.add_argument('--matches',required=True);a.add_argument('--prefix',default='cached_extra');args=a.parse_args()
    d=pd.read_csv(args.matches,dtype={'oid':str,'ztf_oid':str})
    if 'object_rowid' not in d:raise RuntimeError('actual matched catalogue object_rowid is required')
    if 'oid' not in d and 'ztf_oid' in d:d['oid']=d.ztf_oid
    ids=sorted(set(pd.to_numeric(d.object_rowid,errors='raise').astype(int)))
    db=sqlite3.connect((V1/'work/labels/label_catalog.sqlite').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    cols=['object_rowid','spatial_group_id','object_key','label','subclass','ra_deg','dec_deg','coord_epoch','catalog','source_file','source_data_row','source_id','label_rule','raw_label','priority','raw_json','id_label_conflict','spatial_label_conflict']
    rows=[]
    for i in range(0,len(ids),600):
        q=ids[i:i+600];rows.extend(db.execute('select '+','.join(cols)+' from objects where object_rowid in ('+','.join('?' for _ in q)+')',q).fetchall())
    labels=pd.DataFrame(rows,columns=cols)
    if len(labels)!=len(ids):raise RuntimeError('some actual cache-matched object_rowids have no catalogue record')
    if labels[['id_label_conflict','spatial_label_conflict']].any().any():raise RuntimeError('conflicted label appeared in cache match; must not be promoted')
    old=pd.read_csv(V1/'objects.csv',dtype={'object_id':str})
    co=pd.read_csv(V1/'supplemental_existing_coadds/objects_labels.csv.gz',dtype={'object_id':str})
    oldmap=dict(zip(co.catalog_spatial_group_id.astype(int),co.object_id));oldmap.update(dict(zip(old.spatial_group_id.astype(int),old.object_id)))
    registry=pd.read_csv(V1/'all_view_splits.csv').drop_duplicates('object_id').set_index('object_id')
    labels['object_id']=labels.spatial_group_id.map(oldmap)
    labels['legacy_identity']=labels.object_id.notna()
    labels['object_id']=labels.object_id.fillna(labels.spatial_group_id.map(lambda v:f'v2_obj_{int(v):010d}'))
    labels['inherited_split']=labels.object_id.map(registry.split)
    labels['inherited_identity_group_id']=labels.object_id.map(registry.identity_group_id)
    pos=pd.read_csv(P/'legacy_identity_positions.csv');tree=cKDTree(xyz(pos.ra_deg,pos.dec_deg));chord,_=tree.query(xyz(labels.ra_deg,labels.dec_deg),workers=1)
    labels['nearest_legacy_object_deg']=np.rad2deg(2*np.arcsin(np.minimum(chord/2,1)))
    labels['sky_cell_5deg']=skycell(labels.ra_deg,labels.dec_deg)
    labels['new_sky_cell_candidate']=(labels.nearest_legacy_object_deg>=1)&~labels.sky_cell_5deg.isin(set(pos.sky_cell_5deg))
    labeldest=P/f'{args.prefix}_label_records.csv'
    labels.to_csv(str(labeldest)+'.tmp',index=False);Path(str(labeldest)+'.tmp').replace(labeldest)
    # Preserve real matched rows and fields; never create photometric values.
    base=d.drop(columns=[c for c in labels if c in d and c!='object_rowid'])
    out=base.merge(labels,on='object_rowid',validate='many_to_one')
    oldfields=set(pd.read_csv(P/'legacy_observed_fields.csv').field.astype(int))
    # Combine every seen HATS field with every seen TAP band/segment field.
    fields=out[['object_id','field']].dropna() if 'field' in out else pd.DataFrame(columns=['object_id','field'])
    tap_complete_ids=set()
    tpath=P/'new_ztf_matches.csv'
    if tpath.exists():
        t=pd.read_csv(tpath,usecols=['object_id','field'])
        tap_complete_ids=set(t.object_id)
        fields=pd.concat([fields,t[t.object_id.isin(set(out.object_id))]],ignore_index=True)
    fieldmap=fields.groupby('object_id').field.agg(lambda x:';'.join(str(z) for z in sorted(set(pd.to_numeric(x,errors='coerce').dropna().astype(int)))))
    out['all_seen_fields']=out.object_id.map(fieldmap).fillna('')
    out['any_legacy_field_overlap']=out.all_seen_fields.map(lambda s:any(int(z) in oldfields for z in s.split(';') if z))
    out['cached_field_isolation_candidate']=out.new_sky_cell_candidate&~out.any_legacy_field_overlap
    out['has_complete_TAP_band_association']=out.object_id.isin(tap_complete_ids)
    out['field_scope']=np.where(out.has_complete_TAP_band_association,'HATS_PLUS_ALL_MATCHED_TAP_BANDS_SEGMENTS','ONLY_DOWNLOADED_HATS_MATCHES')
    out['new_skytest_candidate']=out.cached_field_isolation_candidate&out.has_complete_TAP_band_association
    dest=P/f'{args.prefix}_identities_enriched.csv'
    out.to_csv(str(dest)+'.tmp',index=False);Path(str(dest)+'.tmp').replace(dest)
    unique=out.drop_duplicates('object_id')
    report={'actual_matched_catalogue_records':len(labels),'actual_independent_identities':len(unique),'by_class':unique.label.value_counts().to_dict(),'legacy_identities':int(unique.legacy_identity.sum()),'new_identities':int((~unique.legacy_identity).sum()),'new_by_subclass':unique[~unique.legacy_identity].subclass.value_counts().to_dict(),'new_skytest_with_all_band_TAP_evidence':unique[unique.new_skytest_candidate].label.value_counts().to_dict(),'new_download_bytes':0,'source_match_file':str(Path(args.matches).resolve()),'note':'Actual cache match only. Object/epoch quality and identity union are finalized by root. Cached fields alone do not prove no other band/segment belongs to old fields; extra objects without full TAP evidence cannot newly qualify skytest, and root whole-cell quarantine still applies.'}
    (P/f'{args.prefix}_ENRICHMENT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    latest={'enriched_identities_file':str(dest.resolve()),'label_records_file':str(labeldest.resolve()),**report}
    temp=P/'LATEST_CACHED_EXTRA.json.tmp';temp.write_text(json.dumps(latest,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(P/'LATEST_CACHED_EXTRA.json')
    print(json.dumps(report,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
