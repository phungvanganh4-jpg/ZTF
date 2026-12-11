from cal_core import *
import zipfile
files=[p for p in (P/'products').iterdir() if p.is_file() and not p.name.startswith('PRE_CANDIDATE_RETENTION_')]
assert len(list(csv.DictReader((P/'products/SOURCE18_CALIBRATED.csv').open())))==21
assert np.load(str(P/'products/C_z.npy')).shape==(21,21)
meta={'input_root_readonly':str(OLD),'image_product_metadata':META['products'],'target_seed':list(SEED),'source_id':18,'reference':2,'scientific_specification':'S18-CAL-v1.2 only','stat_checks':'size+mtime reuse validation; no hashes','native_photometry_configuration':(P/'config/local_auto.sex').read_text(),'original_exposure_downloads':0}
dump('products/MEASUREMENT_PROVENANCE.json',meta)
files.append(P/'products/MEASUREMENT_PROVENANCE.json')
ledger={'H':'UNKNOWN','historical_source_pixels_previous_current18':139637800,'earlier_history':{'reserved_cpu_s':650,'reserved_wall_s':1125,'source_read_upper_bytes':23621559},'previous_raw_attempt_caps':{'cpu_s':150,'wall_s':230},'new_run_read_budget':json.load((P/'state/READ_BUDGET.json').open()),'new_run_pixel_reads':json.load((P/'state/pixel_reads.json').open()),'memory_address_limit_bytes':2000000000,'native_threads':1,'active_scientific_workers':1,'one_hour_run_cap_seconds':3600,'training':False,'raw_exposure_downloads':0,'no_original_writes':True,'resource_records':{},'download_note':'Compact result-only transfer; exact bytes recorded locally after download. H remains UNKNOWN.'}
for p in (P/'state').iterdir():
    if p.name.endswith('.json') and 'resource' in p.name:ledger['resource_records'][p.name]=json.load(p.open())
dump('products/RESOURCE_LEDGER.json',ledger);files.append(P/'products/RESOURCE_LEDGER.json')
archive=P/'S18_CAL_v12_numeric_20261016.zip'
with zipfile.ZipFile(str(archive),'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for p in sorted(files):z.write(str(p),p.name)
    z.write(str(OLD/'products/TARGET18_VALUES.json'),'evidence/PREVIOUS_TARGET18_VALUES.json')
    for name in ['cal_core.py','cal_pipeline.py','cal_pipeline_initial.py','cal_time.py','cal_finish.py','package_numeric.py','salvage_partial.py','review_stamps.py','retain_candidate_values.py']:
        p=P/name
        if p.exists():z.write(str(p),'scripts/'+name)
    for p in (P/'state').iterdir():
        if p.name.endswith('_command.json') or p.name.endswith('_region.json') or p.name in ['REFERENCE_PLAN.json','window_failures.json']:
            z.write(str(p),'evidence/'+p.name)
print('NUMERIC_PACKAGE',archive.name,archive.stat().st_size,flush=True)
