import os, sys, csv, zipfile
from queue_core import *

run=os.environ['RUN']; assert os.getcwd()==run and run.startswith('REDACTED_LOCAL_PATH/ztf_queued_20261015_')
assert resource.getrlimit(resource.RLIMIT_AS)==(AS,AS) and resource.getrlimit(resource.RLIMIT_CPU)==(120,120)
start=snapshot(); contract=readjson('DATA_CONTRACT.json'); dry=readjson('DRY_RUN.json')
assert sha('DATA_CONTRACT.json')==dry['data_contract_sha256'] and sha('CLEANING_RULES.json')==dry['rules_sha256']
results=[]; failed=[]; skipped=[]; quality=[]; total_columns={}; source_check=[]
for entry in contract['files']:
    i=entry['file_id']; p='result_%02d.json'%i
    source_check.append(dict(path=entry['path'],unchanged=sig(entry['path'])==entry['stat']))
    assert source_check[-1]['unchanged']
    if not os.path.exists(p):
        (failed if os.path.exists('start_%02d.json'%i) else skipped).append(i); continue
    r=readjson(p); assert r['status']=='PASS' and r['output_rows']==entry['rows'] and r['dropped_rows']==0
    assert open('exit_%d.txt'%i).read().strip()=='0'
    for out in r['outputs']:
        assert os.stat(out['path']).st_size==out['bytes'] and sha(out['path'])==out['sha256']
    # Ensure checkpoint ranges partition the original row interval exactly once.
    pos=0; nchunks=0
    with open('checkpoints_%02d.jsonl'%i) as f:
        for line in f:
            ck=json.loads(line); assert ck['row_start']==pos and ck['roundtrip']=='PASS'
            assert ck['input_stat']==entry['stat'] and ck['rules_sha256']==dry['rules_sha256']
            pos=ck['row_end_exclusive']; nchunks+=1
    assert pos==entry['rows'] and nchunks==r['chunks']
    q=readjson('quality_%02d.json'%i); quality.append(q)
    for k,s in q['column_counts'].items():
        assert s['n']==entry['rows']
        dst=total_columns.setdefault(k,{name:0 for name in ('n','nonfinite','eq99','zero','negative','extreme')})
        for name in dst: dst[name]+=s[name]
    results.append(r)
rows=sum(r['output_rows'] for r in results)
assert rows+sum(contract['files'][i]['rows'] for i in failed+skipped)==dry['rows']
assert len(results)+len(failed)+len(skipped)==dry['input_files']
stage_cpu=sum(r['resources']['cpu_seconds'] for r in results)
stage_wall=int(open('stage_finished.txt').read())-int(open('stage_started.txt').read())
assert stage_cpu+len(results)+120*len(failed)+20+120+174<=1800 and stage_wall+300<=7200
dump('SOURCE_STAT_FINAL.json',source_check)
with open('ASSOCIATION_MAP.csv','x',newline='') as f:
    w=csv.writer(f); w.writerow(['file_id','source_path','hdu','row_start','row_end_exclusive','canonical_id','association_status','label','duplicate_measurement_keys'])
    for r in results:
        e=contract['files'][r['file_id']]; w.writerow([e['file_id'],e['path'],1,0,e['rows'],'UNKNOWN','UNRESOLVED_MEASUREMENT_ONLY','UNLABELED',0])
dump('QUALITY_ACCEPTANCE.json',dict(status='PASS_MEASUREMENT_ONLY' if not failed and not skipped else 'PARTIAL',
        input_files=dry['input_files'],passed_files=len(results),failed_file_ids=failed,skipped_file_ids=skipped,
        input_rows=dry['rows'],output_rows=rows,dropped_rows=0,failed_input_rows=sum(contract['files'][i]['rows'] for i in failed),
        skipped_input_rows=sum(contract['files'][i]['rows'] for i in skipped),column_totals=total_columns,
        by_file=[dict(file_id=q['file_id'],rows=q['rows'],group=q['group'],label=q['label']) for q in quality],
        known_measurement_key_duplicates=0,key_verification='Unique input paths and checkpoint partitions; no cross-file source identity inferred',
        trusted_labels='UNKNOWN',canonical_objects='UNKNOWN',independent_sky_domains='UNKNOWN',spatial_overlap='UNKNOWN',
        identity_conflicts='UNKNOWN',label_conflicts='UNKNOWN',science_row_deduplication='NOT_PERFORMED: measurement identity preserved',
        final_test_access=False,source_roundtrip_checks=3*len(results),raw_chunk_write_roundtrip='ALL_CHUNKS_PASS',
        data_contract_sha256=dry['data_contract_sha256'],rules_sha256=dry['rules_sha256']))
dump('RESOURCE_LEDGER.json',dict(batch_worker_measured_cpu_seconds=stage_cpu,
        batch_cpu_conservative_charge=stage_cpu+len(results)+120*len(failed)+20,
        batch_wall_seconds=stage_wall,worker_wall_sum=sum(r['resources']['wall_seconds'] for r in results),
        peak_worker_rss_kib=max([r['resources']['peak_rss_kib'] for r in results] or [0]),
        max_worker_cpu=max([r['resources']['cpu_seconds'] for r in results] or [0]),
        max_worker_wall=max([r['resources']['wall_seconds'] for r in results] or [0]),
        source_pread_calls=sum(r['source_pread_calls'] for r in results),
        requested_source_bytes=sum(r['requested_source_bytes'] for r in results),vignet_requested_bytes=0,
        process_read_bytes=sum(r['resources']['process_io_delta']['read_bytes'] for r in results),
        io_caveat='Process read_bytes may include output verification; cache zero is not zero source I/O. 8GiB is declared input size only.',
        initial_bootstrap_failure='inherited parent CPU20 prevented child from setting CPU120; no science read; one retry with authorized CPU120 succeeded',
        bootstrap_failure_cpu_upper_bound=20,bootstrap_retry_cpu_upper_bound=120,
        bootstrap_children_cpu_upper_bound=4,auxiliary_shell_hash_checks_cpu_upper_bound=30,
        finalizer_cpu_hard_limit=120,finalizer_wall_hard_limit=300,
        execution='one active Python worker/thread, sequential shell supervisor; no training or parallel science processes',quota='UNKNOWN'))
payload=[n for n in sorted(os.listdir('.')) if os.path.isfile(n) and n not in ('finalize_batch.log','finalize_batch.exit') and not n.endswith('.partial')]
manifest=[]
for n in payload:
    purpose='numeric measurement payload' if n.startswith('thin_') else 'provenance, rules, scripts, checkpoints or audit log'
    manifest.append(dict(path=n,bytes=os.stat(n).st_size,sha256=sha(n),purpose=purpose))
dump('PACKAGE_MANIFEST.json',dict(version=VERSION,files=manifest,bytes=sum(x['bytes'] for x in manifest),
                                  missing_or_isolated_files=failed+skipped,science='UNLABELED_MEASUREMENTS_ONLY',
                                  download_gate='BLOCKED_HISTORICAL_TOTAL_UNKNOWN',final_test_included=False))
payload.append('PACKAGE_MANIFEST.json'); anticipated=sum(os.stat(n).st_size for n in payload)+len(payload)*300
diskcheck(run,anticipated)
assert anticipated<=2147483648,'DOWNLOAD_TARGET_2GIB'
with zipfile.ZipFile('UNLABELED_THIN_PACKAGE.zip.partial','x',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
    for n in payload: z.write(n,n)
with zipfile.ZipFile('UNLABELED_THIN_PACKAGE.zip.partial') as z:
    assert z.testzip() is None and sorted(z.namelist())==sorted(payload)
assert not os.path.exists('UNLABELED_THIN_PACKAGE.zip')
os.rename('UNLABELED_THIN_PACKAGE.zip.partial','UNLABELED_THIN_PACKAGE.zip')
archive=dict(path='UNLABELED_THIN_PACKAGE.zip',bytes=os.stat('UNLABELED_THIN_PACKAGE.zip').st_size,
             sha256=sha('UNLABELED_THIN_PACKAGE.zip'),purpose='Unlabeled measurement thin package; retained server-side; not transferred')
dump('PACKAGE_ARCHIVE.json',archive)
dump('FINALIZE_RESOURCES.json',delta(start))
summary=dict(status='B_MEASUREMENT_BATCH_COMPLETE_DOWNLOAD_ID_LABEL_BLOCKED',files_passed=len(results),files_failed=len(failed),files_skipped=len(skipped),
             selected_input_bytes=dry['input_declared_bytes'],rows=rows,raw_numeric_output_bytes=dry['expected_numeric_output_bytes'],
             source_stats_unchanged=len(source_check),manifest_sha256=sha('PACKAGE_MANIFEST.json'),archive=archive,
             rules_sha256=dry['rules_sha256'],data_contract_sha256=dry['data_contract_sha256'],
             resource_ledger=readjson('RESOURCE_LEDGER.json'),finalize_resources=readjson('FINALIZE_RESOURCES.json'),
             output_directory_bytes_before_summary=diskcheck(run),trusted_labels='UNKNOWN',canonical_objects='UNKNOWN',training_fits=0,downloads=0)
dump('SERVER_FINAL_SUMMARY.json',summary)
with open('SHA256SUMS.txt','x') as f:
    for n in sorted(os.listdir('.')):
        if os.path.isfile(n) and n not in ('SHA256SUMS.txt','finalize_batch.log','finalize_batch.exit'): f.write(sha(n)+'  '+n+'\n')
print('FINAL',json.dumps(summary,sort_keys=True),flush=True)
total=delta(start)
dump('FINALIZER_TOTAL.json',total)
print('FINALIZER_TOTAL',json.dumps(total,sort_keys=True),flush=True)
