"""Cross-source OID identity evidence. No measurements altered or new download."""
from pathlib import Path
import json
import pandas as pd
P=Path(__file__).resolve().parent;R=P.parents[2];V1=R/'dataset_v1'

def main():
    parts=[]
    new=pd.read_csv(P/'new_ztf_matches.csv',usecols=['object_id','spatial_group_id','label','oid','field'],dtype={'oid':str});new['origin']='new_TAP';parts.append(new)
    objects=pd.read_csv(V1/'objects.csv',dtype={'primary_ztf_oid':str,'member_object_rowids':str})
    maps=[]
    for row in objects.itertuples():
        for idtext in str(row.member_object_rowids).split(';'):
            try:maps.append({'target_id':int(idtext),'object_id':row.object_id,'spatial_group_id':int(row.spatial_group_id),'label':row.label})
            except ValueError:continue
    old=pd.read_csv(V1/'provenance/ZTF_ASSOCIATIONS.csv',usecols=['target_id','oid','field'],dtype={'oid':str})
    old=old.merge(pd.DataFrame(maps),on='target_id',how='inner').drop(columns='target_id');old['origin']='legacy_TAP';parts.append(old)
    source=P.parent/'acquisition/matched_extra_identities.csv'
    if source.exists():
        extra=pd.read_csv(source,usecols=['object_id','spatial_group_id','label','oid','field'],dtype={'oid':str});extra['origin']='HATS_extra';parts.append(extra)
    allrows=pd.concat(parts,ignore_index=True).drop_duplicates(['oid','spatial_group_id','label'])
    counts=allrows.groupby('oid').spatial_group_id.nunique();bad=set(counts[counts>1].index)
    collisions=[];exclusions=[]
    for oid,g in allrows[allrows.oid.isin(bad)].groupby('oid'):
        conflict=g.label.nunique()>1
        reason='CROSS_CLASS_SHARED_ZTF_OID' if conflict else 'SAME_CLASS_SHARED_OID_DIFFERENT_CATALOG_GROUP_REQUIRES_IDENTITY_UNION'
        collisions.append({'oid':oid,'reason':reason,'labels':';'.join(sorted(g.label.unique())),'object_ids':';'.join(sorted(g.object_id.unique())),'spatial_group_ids':';'.join(str(x) for x in sorted(g.spatial_group_id.unique())),'sources':';'.join(sorted(g.origin.unique()))})
        for o in g.object_id.unique():exclusions.append({'object_id':o,'oid':oid,'reason':reason,'label_conflict':conflict})
    pd.DataFrame(collisions,columns=['oid','reason','labels','object_ids','spatial_group_ids','sources']).to_csv(P/'GLOBAL_OID_COLLISIONS.csv',index=False)
    ex=pd.DataFrame(exclusions,columns=['object_id','oid','reason','label_conflict']);ex.to_csv(P/'GLOBAL_IDENTITY_EXCLUSIONS.csv',index=False)
    d=pd.read_csv(P/'qualified_new_objects_with_summary.csv',dtype={'oid':str})
    reviewids=set(ex.object_id);crossids=set(ex.loc[ex.label_conflict,'object_id']) if not ex.empty else set()
    d['global_shared_oid_identity_review']=d.object_id.isin(reviewids)
    d['global_cross_class_oid_conflict']=d.object_id.isin(crossids)
    fmap=allrows.groupby('object_id').field.agg(lambda x:';'.join(str(v) for v in sorted(set(x.dropna().astype(int)))))
    oldfields=set(pd.read_csv(P/'legacy_observed_fields.csv').field.astype(int))
    d['all_seen_fields']=d.object_id.map(fmap).fillna('')
    d['any_legacy_field_overlap']=d.all_seen_fields.map(lambda s:any(int(v) in oldfields for v in s.split(';') if v))
    # Final root can union same-class aliases. Here no candidate counted twice.
    d['independent_new_identity_certified']=~d.global_shared_oid_identity_review
    d['new_skytest_candidate']=d.new_skytest_candidate&d.independent_new_identity_certified&~d.any_legacy_field_overlap
    d.to_csv(P/'final_new_objects_with_summary.csv.tmp',index=False);(P/'final_new_objects_with_summary.csv.tmp').replace(P/'final_new_objects_with_summary.csv')
    report={'matched_identity_oid_pairs':len(allrows),'collision_oids':len(collisions),'cross_class_conflict_oids':sum(x['reason']=='CROSS_CLASS_SHARED_ZTF_OID' for x in collisions),'candidate_objects_pending_identity_union_or_conflict':int(d.global_shared_oid_identity_review.sum()),'independent_certified_new_summary_by_class':d[d.independent_new_identity_certified].label.value_counts().to_dict(),'rule':'Legacy identity and split take precedence. Cross-class connected identity groups cannot be training labels. Same-class aliases require root union; marked pending here rather than double-counted.','scope':'All available cumulative TAP and HATS identity snapshots at this run; root may refresh after last HATS increment.'}
    (P/'GLOBAL_OID_REVIEW.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
