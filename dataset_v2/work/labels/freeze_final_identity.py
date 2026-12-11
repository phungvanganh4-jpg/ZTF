"""Freeze mutually consistent final label inputs after acquisition has stopped."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,json,subprocess,sys,shutil
import pandas as pd

P=Path(__file__).resolve().parent;A=P.parent/'acquisition'

def main():
    cli=argparse.ArgumentParser();cli.add_argument('--checkpoint-name');args=cli.parse_args()
    if not (P/'STOP_EXTRA_ENRICHMENT').exists():raise RuntimeError('Stop and wait for the extra watcher before final freezing')
    name=args.checkpoint_name or ('checkpoint_delivery_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    out=P/name;out.mkdir(exist_ok=False)
    prefix=name+'_extra'
    subprocess.run([sys.executable,str(P/'enrich_cached_matches.py'),'--matches',str(A/'matched_extra_identities.csv'),'--prefix',prefix],check=True)
    subprocess.run([sys.executable,str(P/'global_oid_review.py')],check=True)
    d=pd.read_csv(P/'final_new_objects_with_summary.csv',dtype={'oid':str})
    accepted=d[d.independent_new_identity_certified].copy()
    exclusions=pd.read_csv(P/'GLOBAL_IDENTITY_EXCLUSIONS.csv',dtype={'oid':str,'object_id':str})
    pending_ids=set(exclusions.object_id)
    pending=exclusions.groupby('object_id',as_index=False).agg(reason=('reason',lambda s:';'.join(sorted(set(s)))),oid=('oid',lambda s:';'.join(sorted(set(s)))))
    accepted.to_csv(out/'objects.csv',index=False);pending.to_csv(out/'identity_pending.csv',index=False)
    associations=pd.read_csv(P/'checkpoint_0100/associations.csv.gz',dtype={'oid':str,'object_id':str})
    associations['global_shared_oid_identity_review']=associations.object_id.isin(pending_ids)
    associations['association_usable']=associations.association_usable&~associations.global_shared_oid_identity_review
    fieldmap=d.set_index('object_id').all_seen_fields
    overlap=d.set_index('object_id').any_legacy_field_overlap
    associations['all_seen_fields']=associations.object_id.map(fieldmap).fillna('')
    associations['any_legacy_field_overlap']=associations.object_id.map(overlap).fillna(associations.any_legacy_field_overlap).astype(bool)
    associations['new_skytest_candidate']=associations.new_skytest_candidate&~associations.global_shared_oid_identity_review&~associations.any_legacy_field_overlap
    associations.to_csv(out/'associations.csv.gz',index=False)
    current=json.loads((P/'LATEST_CACHED_EXTRA.json').read_text(encoding='utf-8'))
    extra=pd.read_csv(current['enriched_identities_file'],dtype={'oid':str,'object_id':str,'source_id':str})
    extra['global_shared_oid_identity_review']=extra.object_id.isin(pending_ids)
    extra['new_skytest_candidate']=extra.new_skytest_candidate&~extra.global_shared_oid_identity_review
    extra.to_csv(out/'cached_extra_identities_enriched.csv',index=False)
    shutil.copy2(current['label_records_file'],out/'cached_extra_label_records.csv')
    for filename in ['GLOBAL_OID_COLLISIONS.csv','GLOBAL_IDENTITY_EXCLUSIONS.csv','GLOBAL_OID_REVIEW.json','FROZEN_NEW_SKY_TEST_CELLS.csv','FROZEN_NEW_SKY_TEST_POLICY.json']:
        shutil.copy2(P/filename,out/filename)
    if (A/'cached_identity_exclusions.csv').exists():shutil.copy2(A/'cached_identity_exclusions.csv',out/'cached_identity_exclusions.csv')
    extra_manifest={**current,'enriched_identities_file':str((out/'cached_extra_identities_enriched.csv').resolve()),'label_records_file':str((out/'cached_extra_label_records.csv').resolve()),'frozen':True,'identity_pending_objects':int(extra.loc[extra.global_shared_oid_identity_review,'object_id'].nunique()),'new_skytest_with_all_band_TAP_evidence':extra.drop_duplicates('object_id').loc[lambda x:x.new_skytest_candidate,'label'].value_counts().to_dict()}
    (out/'EXTRA_CHECKPOINT.json').write_text(json.dumps(extra_manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'path':str(out.resolve()),'frozen_utc':datetime.now(timezone.utc).isoformat(),'checkpoint_batches':100,'new_objects_with_summary':len(accepted),'by_class':accepted.label.value_counts().to_dict(),'qualified_new_skytest_by_class':accepted[accepted.new_skytest_candidate].label.value_counts().to_dict(),'all_matched_bands_and_segments_checked':True,'association_rows':len(associations),'identity_pending_objects':len(pending),'extra_checkpoint':str((out/'EXTRA_CHECKPOINT.json').resolve()),'new_skytest_rule':'Frozen whole cells, >=1deg from legacy positions, all known matched fields absent from legacy fields, no unresolved identity conflict; no claim of exposure-footprint disjointness','note':'Final actual identity snapshot after acquisition stop. Published-summary and cached-epoch counts remain separate; root computes valid epoch coverage.'}
    (out/'CHECKPOINT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    # All immutable files are complete before publishing the two pointers.
    for filename,value in [('LATEST_CACHED_EXTRA.json',extra_manifest),('LATEST_QUALIFIED_CHECKPOINT.json',report)]:
        temp=P/(filename+'.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(P/filename)
    subprocess.run([sys.executable,str(P/'summarize_increment.py')],check=True)
    print(json.dumps(report,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
