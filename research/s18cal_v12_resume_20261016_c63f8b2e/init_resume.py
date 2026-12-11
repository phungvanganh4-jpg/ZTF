import pathlib,json,shutil,time
P=pathlib.Path('REDACTED_LOCAL_PATH/ztf_s18cal_v12_resume_20261016_c63f8b2e')
OLD=pathlib.Path('REDACTED_LOCAL_PATH/ztf_s18cal_v12_20261016_9b27d4ac')
for sub in ['state','config','cache','tmp','inputs','catalogs','logs','products']: (P/sub).mkdir(exist_ok=True)
# Read-only reuse of cached pixels/catalogs. Existing output files are never opened for writing.
for sub in ['inputs','catalogs']:
    for f in (OLD/sub).iterdir():
        if sub=='catalogs' and 'v03_s2049_final' in f.name:continue
        (P/sub/f.name).symlink_to(f)
for f in (OLD/'config').iterdir():
    if f.is_file():shutil.copyfile(f,P/'config'/f.name)
for f in (OLD/'state').iterdir():
    ok=(f.name.startswith('initial_seeing_') or f.name in ['REFERENCE_PLAN.json','TIME_LOOKUP.json'] or f.name.endswith('_region.json') or f.name.endswith('_command.json') or f.name in ['window_%02d_s2049.json'%v for v in [0,1,2,4]])
    if ok:shutil.copyfile(f,P/'state'/f.name)
selection=json.load((OLD/'products/CONTROL_SELECTION.json').open())
assert len(selection['controls'])==120 and sum(x['role']=='ZEROPOINT' for x in selection['controls'])==100
shutil.copyfile(OLD/'products/CONTROL_SELECTION.json',P/'state/CONTROL_SELECTION.json')
prior=json.load((OLD/'state/pixel_reads.json').open())
budget={'limit_bytes':2147483648,'billable_baseline_bytes':prior['new_original_pixel_bytes']+139637800+23621559,'prior_source_pixel_bytes':prior['new_original_pixel_bytes']+139637800+23621559,'baseline_breakdown':{'previous_v12':prior['new_original_pixel_bytes'],'previous_current18':139637800,'earlier_conservative_upper':23621559},'authorization':'User continuation: cumulative local original pixel reads 2GiB; new CPU3600s, wall7200s; one worker; memory2GiB','H':'UNKNOWN','accounting':'Original image and weight rectangle reads, reserved before I/O. Previously cached pixels reused; cache I/O not new original-file pixel reads.'}
(P/'state/READ_BUDGET.json').write_text(json.dumps(budget,indent=2))
(P/'state/pixel_reads.json').write_text(json.dumps({'new_original_pixel_bytes':0,'reads':[]}))
(P/'state/SESSION_RESOURCE.json').write_text(json.dumps({'start_unix':time.time(),'cpu_completed_s':0,'stages':[]}))
print('FROZEN_SELECTION_REUSED',len(selection['controls']),'READ_BASELINE',budget['billable_baseline_bytes'],'NEW_AVAILABLE',2147483648-budget['billable_baseline_bytes'],flush=True)
