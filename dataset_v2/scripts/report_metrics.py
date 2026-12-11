"""Report current actual coverage, distinct fields and transfer receipts; no training."""
from pathlib import Path
import json,sys,shutil
import pandas as pd
R=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'_deps'))
import pyarrow.parquet as pq

def entries(path):
    if not path.exists():return []
    out=[]
    for s in path.read_text(encoding='utf8').splitlines():
        try:out.append(json.loads(s))
        except json.JSONDecodeError:pass # In-progress last record is not a complete receipt.
    return out

def main():
    current=json.loads((R/'CURRENT_RELEASE.json').read_text(encoding='utf8'))
    release=R/current['release_path'];snap=R/current['feature_snapshot']
    obj=pd.read_csv(release/'objects.csv',low_memory=False)
    primary=pd.read_csv(snap/'primary_features_by_band.csv',low_memory=False)
    primary=primary.merge(obj[['object_id','label','subclass','is_legacy_primary','split']],on='object_id',how='inner')
    primary.groupby(['label','band','acquisition_kind']).agg(objects=('object_id','nunique'),baseline_days_median=('baseline_days','median'),actual_valid_times_median=('n_valid_times','median')).to_csv(release/'time_series_source_coverage.csv')
    primary.groupby(['label','band']).agg(objects=('object_id','nunique'),median_mag_min=('median_magnitude','min'),median_mag_q05=('median_magnitude',lambda x:x.quantile(.05)),median_mag_median=('median_magnitude','median'),median_mag_q95=('median_magnitude',lambda x:x.quantile(.95)),median_mag_max=('median_magnitude','max'),valid_epochs_median=('n_valid_times','median'),baseline_days_median=('baseline_days','median')).to_csv(release/'actual_timeseries_brightness_coverage.csv')
    # Field IDs are survey exposures' identifiers, not independent sky-area counts.
    manifests=pd.read_csv(snap/'measurement_parts.csv')
    pairs=[]
    for part in manifests.part_path:
        f=pq.ParquetFile(snap/part)
        for batch in f.iter_batches(columns=['object_id','band','fieldid','use_flux_native'],batch_size=65536):
            d=batch.to_pandas();d=d[d.use_flux_native]
            pairs.append(d[['object_id','band','fieldid']].drop_duplicates())
    fields=pd.concat(pairs,ignore_index=True).drop_duplicates().merge(obj[['object_id','label','is_legacy_primary']],on='object_id',how='inner')
    oldfields=pd.read_csv(R/'work/labels/legacy_observed_fields.csv')
    fc='field' if 'field' in oldfields else 'fieldid'
    fields['not_in_old_published_fields']=~fields.fieldid.isin(oldfields[fc])
    fields.to_csv(release/'actual_time_series_object_fields.csv',index=False)
    fields.groupby(['label','band']).agg(independent_objects=('object_id','nunique'),actual_field_ids=('fieldid','nunique'),actual_new_field_ids=('fieldid',lambda x:x[~x.isin(oldfields[fc])].nunique())).to_csv(release/'actual_field_coverage.csv')
    requests=[]
    for path in ['work/api/requests.jsonl','work/api_sky/requests.jsonl','work/api_bulk/objects.jsonl','work/api_sky_bulk_retry/objects.jsonl']:
        requests.extend(entries(R/path))
    latest={r['object_id']:r for r in requests if 'object_id' in r}
    gaps=obj[~obj.has_actual_valid_time_series].copy()
    gaps=gaps[['object_id','label','split','is_legacy_primary','primary_ztf_oid','summary_available','data_status']]
    gaps['last_request_status']=gaps.object_id.map(lambda x:latest.get(x,{}).get('status','NOT_ACQUIRED_IN_THIS_BATCH'))
    gaps['last_request_error']=gaps.object_id.map(lambda x:str(latest.get(x,{}).get('error',''))[:600])
    gaps.to_csv(release/'acquisition_gaps.csv',index=False)
    gaps[gaps.is_legacy_primary].to_csv(release/'old4980_missing_sequences.csv',index=False)
    for name in ['new_summary_coverage.csv','subclass_comparison.csv','label_source_comparison.csv','actual_field_increment.csv','GLOBAL_OID_REVIEW.json']:
        p=R/'work/labels'/name
        if p.exists():shutil.copy2(p,release/name)
    sources=[('hats_range_and_metadata','work/acquisition/hats_http.jsonl','download_bytes'),('published_catalogue_match','work/labels/download_receipts.jsonl','bytes_received'),('single_object_api','work/api/requests.jsonl','download_bytes'),('new_sky_api','work/api_sky/requests.jsonl','download_bytes'),('multi_id_bulk_api','work/api_bulk/requests.jsonl','download_bytes'),('new_sky_bounded_retry','work/api_sky_bulk_retry/requests.jsonl','download_bytes')]
    ledger=[]
    for name,p,key in sources:
        rr=entries(R/p)
        ledger.append({'channel':name,'http_response_body_bytes':sum(int(r.get(key,0) or 0) for r in rr),'complete_receipts':len(rr),'receipt_file':p})
    correction_path=R/'work/acquisition/TRANSFER_CORRECTIONS.json'
    if correction_path.exists():
        corrections=json.loads(correction_path.read_text(encoding='utf8'))
        ledger.append({'channel':'hats_received_but_not_yielded_partial_body_correction','http_response_body_bytes':int(corrections['additional_received_body_bytes']),'receipt_file':'work/acquisition/TRANSFER_CORRECTIONS.json'})
    bulk_summary_path=R/'work/api_bulk/FINAL_SUMMARY.json'
    if bulk_summary_path.exists():
        bulk_summary=json.loads(bulk_summary_path.read_text(encoding='utf8'))
        partials=bulk_summary.get('incomplete_read_additional_partial_byte_hints',[])
        ledger.append({'channel':'bulk_received_but_not_retained_partial_body_correction','http_response_body_bytes':sum(int(x['exception_partial_bytes']) for x in partials),'receipt_file':'work/api_bulk/FINAL_SUMMARY.json','note':'Additional exception-reported partial bytes, not included in requests.jsonl retained payload; counted once.'})
    probes=json.loads((R/'work/acquisition/probe_transfer_notes.json').read_text(encoding='utf8'))
    ledger.append({'channel':'initial_hats_probes','http_response_body_bytes':probes['total_initial_public_hats_probe_body_bytes'],'receipt_file':'work/acquisition/probe_transfer_notes.json'})
    result={'historical_H':'UNKNOWN','previous_50GB_user_cap':'REVOKED_BY_USER_2026_10_17','current_run_recorded_science_and_catalog_response_body_bytes':sum(r['http_response_body_bytes'] for r in ledger),'channels':ledger,'scope':'Actual recorded HTTP response bodies including failed responses; no assumption about prior downloads, no raw FITS images. TLS/HTTP framing excluded. Project-local software install about28.6MB not exactly metered, separate from scientific data.'}
    (release/'DOWNLOAD_LEDGER.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    shutil.copy2(release/'DOWNLOAD_LEDGER.json',R/'provenance/DOWNLOAD_LEDGER.json')
    print(json.dumps({'recorded_bytes':result['current_run_recorded_science_and_catalog_response_body_bytes'],'actual_fields':int(fields.fieldid.nunique()),'actual_new_fields':int(fields.loc[fields.not_in_old_published_fields,'fieldid'].nunique())}),flush=True)

if __name__=='__main__':main()
