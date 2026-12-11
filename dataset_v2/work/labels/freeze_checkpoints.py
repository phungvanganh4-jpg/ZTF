"""Freeze complete public-match checkpoints and conservative all-field holdout flags."""
from pathlib import Path
import json,time,sys
import pandas as pd
P=Path(__file__).resolve().parent

def freeze():
    progress=json.loads((P/'MATCH_PROGRESS.json').read_text(encoding='utf-8'))
    n=progress['batches_with_valid_responses'];out=P/f'checkpoint_{n:04d}'
    if (out/'CHECKPOINT.json').exists():return
    m=pd.read_csv(P/'new_ztf_matches.csv',dtype={'oid':str,'object_id':str})
    d=pd.read_csv(P/'new_objects_with_summary.csv',dtype={'oid':str,'object_id':str})
    old=set(pd.read_csv(P/'legacy_observed_fields.csv').field.astype(int))
    m['any_legacy_field_overlap']=m.groupby('object_id').field.transform(lambda s:s.astype(int).isin(old).any())
    overlap=m.groupby('object_id').any_legacy_field_overlap.any()
    d['any_legacy_field_overlap']=d.object_id.map(overlap).fillna(True).astype(bool)
    d['new_skytest_candidate']=d.new_sky_cell_candidate&~d.any_legacy_field_overlap
    m['new_skytest_candidate']=m.new_sky_cell_candidate&~m.any_legacy_field_overlap
    out.mkdir(exist_ok=True)
    d.to_csv(out/'objects.csv',index=False)
    m.to_csv(out/'associations.csv.gz',index=False)
    report={'checkpoint_batches':n,'new_objects_with_summary':len(d),'by_class':d.label.value_counts().to_dict(),'qualified_new_skytest_by_class':d[d.new_skytest_candidate].label.value_counts().to_dict(),'all_matched_bands_and_segments_checked':True,'new_skytest_rule':'untouched_5deg_cell AND nearest_any_legacy_position>=1deg AND all_matched_fields_absent_from_old_field_set','association_rows':len(m),'note':'These counts are published-summary coverage only; local epoch coverage is independently measured by acquisition pipeline.'}
    (out/'CHECKPOINT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    d.to_csv(P/'qualified_new_objects_with_summary.csv.tmp',index=False);(P/'qualified_new_objects_with_summary.csv.tmp').replace(P/'qualified_new_objects_with_summary.csv')
    (P/'LATEST_QUALIFIED_CHECKPOINT.json').write_text(json.dumps({'path':str(out.resolve()),**report},ensure_ascii=False,indent=2),encoding='utf-8')
    print('FROZEN',n,report['by_class'],report['qualified_new_skytest_by_class'],flush=True)

def main():
    watch='--watch' in sys.argv
    while True:
        try:freeze()
        except Exception as e:print('SNAPSHOT_RETRY',repr(e),flush=True)
        done='ALL_BATCHES_ATTEMPTED' in (P/'match_new_candidates.log').read_text(encoding='utf-8',errors='replace')
        if not watch or done:break
        time.sleep(12)

if __name__=='__main__':main()
