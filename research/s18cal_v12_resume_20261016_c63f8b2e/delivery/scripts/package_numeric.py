"""One compact result-only archive; no raw science images or cached FITS."""
from cal_core import *
from run_budget import checkpoint
import zipfile
checkpoint()
rows=json.load((P/'products/SOURCE18_CALIBRATED.json').open())
controls=list(csv.DictReader((P/'products/CONTROL_MEASUREMENTS.csv').open()))
assert len(rows)==21 and [r['window_var'] for r in rows]==list(range(21))
assert len(controls)==120*21
assert json.load((P/'products/CONTROL_SELECTION.json').open())==json.load((PREV/'products/CONTROL_SELECTION.json').open())
cz=np.load(str(P/'products/C_z.npy'));assert cz.shape==(21,21)
metrics=json.load((P/'products/WINDOW_CALIBRATION.json').open())
for v,m in enumerate(metrics):
    if m['CAL_STATUS'] not in ['PASS_NUMERICAL_CALIBRATION','REFERENCE_SCALE_ONLY']:assert np.all(np.isnan(cz[v]))
    if m['CAL_STATUS']=='PASS_NUMERICAL_CALIBRATION':
        assert m['n_controls']>=30 and m['SE_z']<=.005 and m['scatter_mag']<=.03 and m['oof_bias_95_upper']<=.01 and max(abs(x) for x in m['group_medians'])<=.01
    t=rows[v]
    if t['f_cal'] is not None:assert np.isclose(t['f_cal'],t['F_raw']*10**(.4*t['z']),rtol=1e-12)
    assert t['TIME_STATUS']=='TIME_UNKNOWN' and t['sigma_total'] is None
dump('products/DELIVERY_CHECKS.json',{'target_rows':21,'control_rows':len(controls),'frozen_selection_equal':True,'covariance_failed_rows_NaN':True,'reported_passes_meet_thresholds':True,'flux_formula_checked':True,'time_and_total_error_unfabricated':True,'check_scope':'New continuation outputs only; old audits and hashes not rerun'})
ledger={'H':'UNKNOWN','read_budget':json.load((P/'state/READ_BUDGET.json').open()),'new_pixel_reads':json.load((P/'state/pixel_reads.json').open()),'resources':json.load((P/'state/SESSION_RESOURCE.json').open()),'previous_v12_ledger':json.load((PREV/'products/RESOURCE_LEDGER.json').open()),'limits':{'new_cpu_s':3600,'wall_s':7200,'combined_rss_bytes':2147483648,'address_space_per_process_bytes':2000000000,'active_scientific_workers':1,'sex_timeout_s':300},'original_file_writes':0,'raw_FITS_downloads':0,'training':False,'transfer_scope':'Compact derived deliverables only. Exact incoming archive bytes recorded locally. Historical H remains UNKNOWN.'}
dump('products/RESOURCE_LEDGER.json',ledger)
dump('products/MEASUREMENT_PROVENANCE.json',{'input_products':META['products'],'seed_icrs':SEED,'reference':2,'scientific_spec':'S18-CAL-v1.2 only','frozen_selection_source':str(PREV/'products/CONTROL_SELECTION.json'),'reused_final_windows':[0,1,2,4],'var3_final_retry_limit':1,'new_results_root':str(P),'previous_results_readonly':str(PREV),'pixel_access':'Original files read-only; bounded row reads; reused caches; no hashes','classifier_config':(P/'config/local_auto.sex').read_text()})
checkpoint(save=True)
archive=P/'S18_CAL_v12_21windows_results.zip'
with zipfile.ZipFile(str(archive),'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for f in sorted((P/'products').iterdir()):
        if f.is_file():z.write(str(f),f.name)
    for f in sorted(P.glob('*.py')):z.write(str(f),'scripts/'+f.name)
    for f in sorted((P/'state').iterdir()):
        if f.name.endswith('_command.json') or f.name.endswith('_attempt.json') or f.name.endswith('_region.json') or f.name in ['REFERENCE_PLAN.json','window_failures.json','VISUAL_REVIEW.json','SESSION_RESOURCE.json']:
            z.write(str(f),'evidence/'+f.name)
    z.write(str(P/'logs/measurement_batch.log'),'evidence/measurement_batch.log')
    z.write(str(P/'logs/calibration.log'),'evidence/calibration.log')
print('RESULT_ARCHIVE',str(archive),'BYTES',archive.stat().st_size,flush=True)
