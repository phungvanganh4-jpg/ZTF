"""Produce compact actual-match coverage and candidate-region evidence, no fitting."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
P=Path(__file__).resolve().parent

def main():
    source=P/'final_new_objects_with_summary.csv'
    if not source.exists():source=P/'qualified_new_objects_with_summary.csv'
    if not source.exists():raise RuntimeError('Require all-band/all-segment legacy-field qualification first')
    d=pd.read_csv(source,dtype={'oid':str,'object_id':str})
    if 'independent_new_identity_certified' in d:d=d[d.independent_new_identity_certified].copy()
    rows=[]
    for (label,band),g in d.groupby(['label','summary_band']):
        rows.append({'label':label,'band':band,'independent_objects_with_published_stats':len(g),'unique_ztf_field_ids':g.field.nunique(),'unique_5deg_cells':g.sky_cell_5deg.nunique(),'subclasses':';'.join(sorted(g.subclass.unique())),'mag_min':g.medianmag.min(),'mag_q05':g.medianmag.quantile(.05),'mag_q25':g.medianmag.quantile(.25),'mag_median':g.medianmag.median(),'mag_q75':g.medianmag.quantile(.75),'mag_q95':g.medianmag.quantile(.95),'mag_max':g.medianmag.max(),'published_good_epochs_q10':g.ngoodobsrel.quantile(.1),'published_good_epochs_q50':g.ngoodobsrel.median(),'published_good_epochs_q90':g.ngoodobsrel.quantile(.9),'local_epoch_count_claimed':0})
    pd.DataFrame(rows).to_csv(P/'new_summary_coverage.csv',index=False)
    old=pd.read_csv(P.parents[2]/'dataset_v1/objects.csv')
    a=old.groupby(['label','subclass']).size().rename('v1_primary_summary_objects')
    b=d.groupby(['label','subclass']).size().rename('new_independent_summary_objects')
    pd.concat([a,b],axis=1).fillna(0).astype(int).reset_index().to_csv(P/'subclass_comparison.csv',index=False)
    candidates=pd.read_csv(P/'candidate_queue.csv',usecols=['object_rowid','catalog','source_file'])
    provenance=d[['object_rowid','label']].merge(candidates,on='object_rowid',validate='one_to_one')
    provenance.groupby(['label','catalog','source_file']).size().rename('new_independent_summary_objects').reset_index().to_csv(P/'label_source_comparison.csv',index=False)
    m=pd.read_csv(P/'new_ztf_matches.csv',dtype={'oid':str})
    m=m[m.object_id.isin(set(d.object_id))&m.association_usable]
    fields=[]
    oldfields=set(pd.read_csv(P/'legacy_observed_fields.csv').field.astype(int))
    for (field,fid,band),x in m.groupby(['field','fid','filtercode']):
        fields.append({'field':int(field),'fid':int(fid),'filtercode':band,'not_seen_in_legacy_field_list':int(field) not in oldfields,'matched_independent_objects':x.object_id.nunique(),'matched_segments':len(x),'class_object_counts_json':json.dumps(x.drop_duplicates('object_id').label.value_counts().to_dict()),'source_ra_min_deg':x.ra_deg.min(),'source_ra_max_deg':x.ra_deg.max(),'source_dec_min_deg':x.dec_deg.min(),'source_dec_max_deg':x.dec_deg.max(),'geometry_status':'SOURCE_POSITION_SUPPORT_NOT_EXPOSURE_FOOTPRINT'})
    pd.DataFrame(fields).to_csv(P/'actual_field_increment.csv',index=False)
    g=d[d.new_skytest_candidate].groupby(['sky_cell_5deg','label']).size().unstack(fill_value=0)
    for label in ['AGN','STAR_FORMING_GALAXY','VARIABLE']:
        if label not in g:g[label]=0
    g=g.reset_index();g['ra_min_deg']=(g.sky_cell_5deg%72)*5;g['ra_max_deg']=g.ra_min_deg+5;g['dec_min_deg']=(g.sky_cell_5deg//72)*5-90;g['dec_max_deg']=g.dec_min_deg+5
    g['nearest_old_buffer_rule_deg']=1.0
    g.to_csv(P/'skytest_region_candidates.csv',index=False)
    receipts=[]
    for p in (P/'tap').glob('receipt_*.json'):receipts.append(json.loads(p.read_text(encoding='utf-8')))
    out={'candidate_regions':len(g),'qualified_skytest_objects_by_class':d[d.new_skytest_candidate].label.value_counts().to_dict(),'independent_new_summary_objects_by_class':d.label.value_counts().to_dict(),'new_unique_ztf_field_ids':len(set(m.field.astype(int))-oldfields),'all_matched_field_ids':m.field.nunique(),'successful_batches':sum(x['status']=='OK' for x in receipts),'failed_batches':sum(x['status']!='OK' for x in receipts),'known_new_response_bytes':sum(x['bytes_received'] for x in receipts),'historical_download_H':'UNKNOWN','counts_are_summary_only':True,'holdout_requirement':'Root has frozen FROZEN_NEW_SKY_TEST_CELLS.csv before new-target modeling. Exclude ALL new objects in those cells from train/validation; qualified objects outside frozen cells are not automatically a new test. No footprint polygons available.'}
    (P/'LABEL_INCREMENT_REPORT.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(out,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
