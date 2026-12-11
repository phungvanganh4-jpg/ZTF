"""Reuse immutable v1 catalogue identities; prepare diverse v2 measurement queries."""
from pathlib import Path
import json,sqlite3,time
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).resolve().parent
V1=ROOT/'dataset_v1'

def skycell(ra,dec):
    return np.floor(np.asarray(ra)/5).astype(int)+72*np.floor((np.asarray(dec)+90)/5).astype(int)

def xyz(ra,dec):
    ra=np.deg2rad(ra);dec=np.deg2rad(dec)
    return np.column_stack([np.cos(dec)*np.cos(ra),np.cos(dec)*np.sin(ra),np.sin(dec)])

def main():
    start=time.time();rng=np.random.default_rng(2026101713)
    old=pd.read_csv(V1/'objects.csv',dtype={'member_object_rowids':str})
    co=pd.read_csv(V1/'supplemental_existing_coadds/objects_labels.csv.gz',dtype={'catalog_object_rowids':str})
    registry=pd.read_csv(V1/'all_view_splits.csv')
    splitmap=registry.drop_duplicates('object_id').set_index('object_id')
    oldgroups=set(old.spatial_group_id.astype(int))|set(co.catalog_spatial_group_id.astype(int))
    oldpositions=pd.concat([old[['object_id','ra_deg','dec_deg']],co[['object_id','ra_deg','dec_deg']]],ignore_index=True).drop_duplicates('object_id')
    oldpositions=oldpositions.merge(registry[['object_id','identity_group_id','split']].drop_duplicates(),on='object_id',how='left')
    oldpositions['sky_cell_5deg']=skycell(oldpositions.ra_deg,oldpositions.dec_deg)
    # Conservatively exclude ALL old views and splits, not just fitting rows.
    occupied=set(oldpositions.sky_cell_5deg)
    oldtree=cKDTree(xyz(oldpositions.ra_deg,oldpositions.dec_deg))
    oldpositions.to_csv(OUT/'legacy_identity_positions.csv',index=False)
    assoc=pd.read_csv(V1/'provenance/ZTF_ASSOCIATIONS.csv',dtype={'oid':str})
    usedfields=set(pd.to_numeric(assoc.field,errors='coerce').dropna().astype(int))
    pd.DataFrame({'field':sorted(usedfields)}).to_csv(OUT/'legacy_observed_fields.csv',index=False)
    db=sqlite3.connect((V1/'work/labels/label_catalog.sqlite').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    selections=[];notes=[]
    quotas={'QSO':14000,'BPT_AGN':6000,'BPT_STAR_FORMING':20000,'ECLIPSING_BINARY':10000,'RRab':5500,'RRc':3500,'RRd':1000}
    for sub,n in quotas.items():
        # Projection only; do not reparse/reclean source catalogues.
        d=pd.read_sql_query('''select object_rowid,spatial_group_id,ra_deg,dec_deg,
          cast(json_extract(raw_json,'$.z') as real) as label_redshift
          from objects where subclass=? and dec_deg>-28 and id_label_conflict=0 and spatial_label_conflict=0''',db,params=(sub,))
        d=d[~d.spatial_group_id.isin(oldgroups)].drop_duplicates('spatial_group_id')
        d['sky_cell_5deg']=skycell(d.ra_deg,d.dec_deg)
        chord,_=oldtree.query(xyz(d.ra_deg,d.dec_deg),workers=1)
        d['nearest_legacy_object_deg']=np.rad2deg(2*np.arcsin(np.minimum(chord/2,1)))
        d['new_sky_cell_candidate']=(~d.sky_cell_5deg.isin(occupied))&(d.nearest_legacy_object_deg>=1.0)
        d['sampling_ra_bin']=np.floor(d.ra_deg/15).astype(int)
        d['sampling_dec_bin']=np.floor((d.dec_deg+90)/10).astype(int)
        edges=[-np.inf,.5,1,2,3,np.inf] if sub=='QSO' else [-np.inf,.05,.1,.2,.4,np.inf]
        d['label_redshift']=pd.to_numeric(d.label_redshift,errors='coerce')
        d['redshift_bin']=pd.cut(d.label_redshift,edges,labels=False).fillna(-1).astype(int)
        d['_random']=rng.random(len(d))
        # Round robin over sky cells / redshift keeps support, not catalogue frequency.
        d=d.sort_values('_random')
        d['_stratum_rank']=d.groupby(['sampling_ra_bin','sampling_dec_bin','redshift_bin']).cumcount()
        # Allocate up to one fifth to untouched cells BEFORE seeing measurements.
        a=d[d.new_sky_cell_candidate].sort_values(['_stratum_rank','_random']).head(n//5)
        b=d[~d.object_rowid.isin(a.object_rowid)].sort_values(['_stratum_rank','_random']).head(n-len(a))
        take=pd.concat([a,b]).drop(columns=['_random','_stratum_rank'])
        take['subclass']=sub;selections.append(take)
        notes.append({'subclass':sub,'available_new_unique_groups':len(d),'query_candidates':len(take),'new_sky_cell_candidates':int(take.new_sky_cell_candidate.sum())})
        print(sub,len(d),len(take),flush=True)
    d=pd.concat(selections,ignore_index=True).drop_duplicates('spatial_group_id')
    cols=['object_rowid','object_key','label','subclass','coord_epoch','catalog','source_file','source_data_row','source_id','label_rule','raw_label','priority','raw_json']
    rows=[]
    ids=d.object_rowid.astype(int).tolist()
    for i in range(0,len(ids),500):
        q=ids[i:i+500]
        rows.extend(db.execute('select '+','.join(cols)+' from objects where object_rowid in ('+','.join('?' for _ in q)+')',q).fetchall())
    prov=pd.DataFrame(rows,columns=cols)
    d=d.drop(columns='subclass').merge(prov,on='object_rowid',validate='one_to_one')
    # Interleave classes and strata so partial batch deliveries remain diverse.
    d['_rank']=d.groupby('label').cumcount()
    d=d.sort_values(['_rank','label']).drop(columns='_rank').reset_index(drop=True)
    d['candidate_sequence']=np.arange(len(d));d['measurement_status']='NOT_YET_QUERIED'
    d['provisional_skytest_rule']='untouched_5deg_cell_AND_1deg_legacy_position_buffer_AND_actual_field_not_in_legacy_observed_fields; final identity inheritance overrides'
    d.to_csv(OUT/'candidate_queue.csv',index=False)
    manifest={'created_unix':time.time(),'elapsed_seconds':time.time()-start,'candidate_counts':d.label.value_counts().to_dict(),'subclass_plan':notes,'old_identity_groups_excluded':len(oldgroups),'old_objects_all_views':len(oldpositions),'occupied_5deg_cells':len(occupied),'legacy_observed_fields':len(usedfields),'new_sky_cell_candidates_by_class':d[d.new_sky_cell_candidate].label.value_counts().to_dict(),'scientific_status':'Catalogue candidates only. No training sample or epoch coverage claim.','scope':'Reuse v1 labels and identity grouping; no model outputs/errors accessed. Redshift is for sampling only, not classifier feature.','brightness':'No reliable magnitude in local label catalogues; actual ZTF medianmag is retained after matching for reported support and balanced acquisition ordering.','new_skytest':'All old-view positions excluded at 5deg cell level; actual matched field must also be absent from old metadata. These are candidate holdout regions, final split sealed after identity merging.'}
    (OUT/'CANDIDATE_MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(manifest,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
