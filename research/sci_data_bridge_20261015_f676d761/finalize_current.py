"""Finalize only new artifacts. No original science input is opened."""
import collections,hashlib,json,pathlib,resource,time
ROOT=pathlib.Path(__file__).resolve().parent
assert str(ROOT)=='REDACTED_LOCAL_PATH/ztf_data_bridge_20261015_f676d761'
t0,c0=time.monotonic(),time.process_time()
def read(n):return json.loads((ROOT/n).read_text())
summary=read('PILOT_SUMMARY.json');pilot=read('PILOT_RAW_MASKED_SERVER_ONLY.json')
rows=pilot['measurements'];assert len(rows)==420
assert sum('raw' in x for x in rows)==233
for method,reported in summary['counts_by_method'].items():
    passed=excluded=nonfinite=0
    for r in rows:
        if 'raw' not in r:continue
        raw=r['raw'];value=(raw['MAG_APER'][int(method.split('_')[1])] if method.startswith('APER_') else raw['MAG_'+method])
        mask=r['method_masks'][method]
        expected=(value is None or value>50)
        assert expected==mask['excluded']
        if value is None:nonfinite+=1
        elif value>50:excluded+=1
        else:passed+=1
    assert passed==reported['magnitude_rule_pass']
    assert excluded==reported.get('excluded_mag_gt50',0)
    assert nonfinite==reported.get('excluded_nonfinite_missing',0)
stages=['READ_44_STATS.json','FOLLOW_EVIDENCE.json','LINEAGE_EVIDENCE.json','METHOD_EVIDENCE.json','IMAGE_LINK_EVIDENCE.json','PILOT_SUMMARY.json','HEADER_LINK_EVIDENCE.json','RUNTIME_EVIDENCE.json','PSF_HEADER_EVIDENCE.json']
metrics=[]
for n in stages:
    d=read(n);metrics.append(dict(artifact=n,cpu_seconds=d['cpu_seconds'],wall_seconds=d['wall_seconds'],maxrss_KiB=d['maxrss_KiB']))
new_files=[]
for n in ['PILOT_RAW_MASKED_SERVER_ONLY.json','PILOT_SUMMARY.json','USER_MAG_RULE.json','HANDOFF_REPORT.txt','NEXT_ACTIONS.txt']:
    b=(ROOT/n).read_bytes();new_files.append(dict(path=str(ROOT/n),bytes=len(b),sha256=hashlib.sha256(b).hexdigest()))
total=sum(p.stat().st_size for p in ROOT.iterdir() if p.is_file())
status=dict(status='BOUNDED_PASS_COMPLETE_SCIENCE_READY_BLOCKED',new_mask_output_consistency='PASS',
    pilot_sources=20,matched_measurements=233,certified_usable_sources=0,population_remaining='UNKNOWN',
    sample_location='SERVER_ONLY_NOT_DOWNLOADED',artifacts=new_files,
    scientific_policy='SCI-20261015-v1 + user MAG>50 method mask only',fits=0,final_test_access=False,
    science_downloads_this_stage=0,cumulative_download_history_H='UNKNOWN',
    previous_stage_history=dict(cpu_upper_seconds=275,cpu_limit_seconds=300,wall_upper_seconds=310,wall_limit_seconds=600),
    this_stage_limits=dict(cpu_seconds=900,controlled_wall_seconds=1200,read_bytes=33554432,output_bytes=33554432,memory_bytes=1073741824,processes=1,threads=1),
    conservative_reserved_call_upper=dict(cpu_seconds=455,controlled_wall_seconds=820,note='Includes bootstrap, failed Python3 compatibility call and shell-syntax rejection reservation, all evidence calls, sample extraction and this finalizer. UI/network overhead not claimed measured.'),
    source_read_bytes_upper=read('PSF_HEADER_EVIDENCE.json')['source_bytes_cumulative'],reused_old_generated_cache_bytes_included=148429,
    measured_successful_script_cpu_seconds=sum(x['cpu_seconds'] for x in metrics),measured_successful_script_wall_seconds=sum(x['wall_seconds'] for x in metrics),
    max_successful_script_rss_KiB=max(x['maxrss_KiB'] for x in metrics),metrics=metrics,
    output_bytes_before_this_receipt=total,errors_handled=['First collector failed before source reads on old Python lacking Path.is_relative_to; compatible prefix check used.','One repair command rejected by shell syntax before execution.'],
    original_files_modified=False,old_tests_rerun=False,old_contract_reread=False,
    finalizer_cpu_seconds=time.process_time()-c0,finalizer_wall_seconds=time.monotonic()-t0)
payload=json.dumps(status,ensure_ascii=False,indent=2).encode()
assert status['source_read_bytes_upper']<=33554432 and total+len(payload)<=33554432
with (ROOT/'RUN_STATUS.json').open('xb') as f:f.write(payload)
print('FINALIZED - NO FIT - SCIENCE DOWNLOAD BLOCKED (H UNKNOWN)')
print('20 pilot sources; 233 raw matched measurements; certified usable=0; population=UNKNOWN')
print('Mask remaining: AUTO 233; PSF 226; APER 233 233 233 233 232 230')
print('New mask output consistency PASS; source bytes',status['source_read_bytes_upper'],'output bytes',total+len(payload))
print('Server sample bytes',new_files[0]['bytes'],'path',new_files[0]['path'])
print('STOPPED FOR SCIENTIFIC EVIDENCE REVIEW')
