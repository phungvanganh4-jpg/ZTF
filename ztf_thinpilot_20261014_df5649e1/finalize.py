import os,json,hashlib,datetime,stat
from pathlib import Path
OUT=Path(os.environ['RUN']).resolve()
assert str(OUT)=='REDACTED_LOCAL_PATH/ztf_thinpilot_20261014_7kXFFpYm'
os.chdir(str(OUT))
def save(name,obj):
    with (OUT/name).open('x',encoding='utf-8') as f: json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)
def textfile(name,s):
    with (OUT/name).open('x',encoding='utf-8') as f: f.write(s)
def load(name):
    with (OUT/name).open() as f: return json.load(f)
summary={'status':'COMPLETE_STOPPED_AT_PILOT','utc':datetime.datetime.utcnow().isoformat()+'Z','semantic_status':'SEMANTICS_PENDING','label_status':'UNLABELED','files':[]}
for ccd in (2,6):
    p='ccd%d'%ccd
    r=load(p+'_run.json'); q=load(p+'_quality.json')
    assert (OUT/(p+'_exit.txt')).read_text().strip()=='0'
    assert r['status']=='SUCCESS' and r['rows_read']==r['rows_written']==1000
    assert r['csv_roundtrip']['all_values_equal']
    s=Path(r['source_file']).stat()
    after={'bytes':s.st_size,'mtime_ns':s.st_mtime_ns,'inode':s.st_ino,'device':s.st_dev}
    assert after==r['input_before']==r['input_after']
    fs=q['fields']
    a={k:{key:v[key] for key in ('nan','posinf','neginf','zero','negative','suspicious_sentinel_counts','abs_ge_1e20')} for k,v in fs.items() if v['nonfinite'] or v['suspicious_sentinel_counts'] or v['abs_ge_1e20']}
    flux={k:{key:fs[k][key] for key in ('negative','zero','nonfinite','finite_min','finite_max')} for k in ('FLUX_AUTO','FLUX_PSF')}
    errors={k:v for k,v in q['error_field_diagnostics'].items() if any(v.values())}
    item={'ccd':ccd,'rows_read':1000,'rows_written':1000,'rows_skipped':0,'csv_bytes':r['output_csv_bytes'],'elapsed_s':r['resource']['elapsed_s'],'max_rss_kib':r['resource']['max_rss_kib'],'io_delta':r['resource']['io_delta'],'all_values_equal':True,'input_unchanged':True,'input_final_stat':after,'anomaly_fields':a,'negative_flux':flux,'error_diagnostics_nonzero':errors,'flags':q['flags']}
    summary['files'].append(item)
summary['limits']={'single_worker':True,'as_bytes':1073741824,'cpu_s':60,'wall_s':60,'chunk_rows':64,'independent_rows_per_input':1000}
summary['notes']=['48 raw numeric output columns plus 5 provenance/status columns.','No calibration, filtering, replacement, crossmatch or training.','Candidate sentinel values are retained and not confirmed missing.','First 1000 rows are an engineering slice, not a representative sample.','No raw FITS hash or file download. Input invariance is stat evidence, not a byte-for-byte content hash.','read_bytes may be zero under cache/filesystem accounting; do not infer zero physical I/O or speedup.']
summary['stage_A']='SEMANTICS.json and inventory/evidence numbered files; bounded search retains truncation flags.'
summary['remaining_unknowns']=['Root CCD copies provenance and actual generation version/command','Time scale, exact exposure membership and physical window convention','Actual filter response and effective combination settings','Zero-point application, magnitude system, reference realization and colour terms','Effective aperture settings','Target coordinates reference frame linkage, epoch and proper motion','Canonical source associations and reliable class labels','Semantic missing/sentinel rules and flags bit definitions','Global previous server download total']
summary['scaling_decision']='STOP. Engineering pilot succeeded; scientific semantics remain pending. No expansion or training is authorized by this run.'
save('SUMMARY.json',summary)
save('ROW_ANOMALY_LEDGER.json',{'scope':'1000 rows per file only; all anomaly counts are per field, not distinct affected rows','files':summary['files']})
save('DOWNLOAD_LEDGER.json',{'hard_cap_bytes':50000000000,'global_previous_bytes':None,'global_total_bytes':None,'task_server_data_file_download_bytes':0,'downloads':[],'note':'Prior local early zero ledger does not reconcile later unknown global total. No server file downloads this run. Browser/terminal display traffic unmetered. Authored script uploads are inbound to server.'})
textfile('COMMANDS.txt','Stage A: bounded_inventory.py / bounded_read.py with explicit paths and bounded output; see per-command JSON evidence for file paths and truncation. Existing project code only read.\nEach stage A invocation: timeout 20s prlimit --as=1073741824:1073741824 --cpu=20:20 -- python3 -B <new script> <explicit arguments>\nStage B actual invocations, serial: sh run_one.sh 2 ; then sh run_one.sh 6\nExact worker command/environment: run_one.sh. Verified uploaded script SHA256 and Python 3.6 syntax before execution.\nFinalization: timeout 20s prlimit --as=1073741824:1073741824 --cpu=20:20 -- python3 -B finalize.py\nNo pre-existing file writes, installs, permission changes, raw FITS hashing, downloads or training.\n')
lines=['ZTF bounded pilot completed; STOPPED.','Outputs: '+str(OUT),'Both files: first rows 0..999; 1000 written, 0 skipped; exact numeric CSV roundtrip passed.','Semantics: SEMANTICS_PENDING; labels: UNLABELED.','Original FITS sizes, nanosecond mtimes, inode and device unchanged before/after/final.']
for f in summary['files']: lines.append('CCD%d: CSV %d bytes, %.6f s, RSS %d KiB'%(f['ccd'],f['csv_bytes'],f['elapsed_s'],f['max_rss_kib']))
lines+=summary['notes']+['Remaining unknowns:']+summary['remaining_unknowns']+[summary['scaling_decision'],'Manifest excludes itself and its hash sidecar to avoid self-reference. No writes after manifest except its hash sidecar.']
textfile('SUMMARY.txt','\n'.join(lines)+'\n')
entries=[]; total=0
for base,dirs,files in os.walk(str(OUT),followlinks=False):
    rel=Path(base).relative_to(OUT); assert len(rel.parts)<=4
    assert len(dirs)+len(files)<=200
    for d in dirs: assert not Path(base,d).is_symlink()
    for n in sorted(files):
        p=Path(base,n); assert not p.is_symlink()
        s=p.stat(); assert stat.S_ISREG(s.st_mode) and s.st_size<=5*1024*1024
        if n in ('manifest.json','manifest.sha256'): raise RuntimeError('manifest target already exists')
        b=p.read_bytes(); assert len(b)==s.st_size
        entries.append({'path':str(p.relative_to(OUT)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()});total+=len(b)
        assert len(entries)<=200 and total<=20*1024*1024
save('manifest.json',{'files':sorted(entries,key=lambda x:x['path']),'total_listed_bytes':total,'excludes':['manifest.json','manifest.sha256'],'scope':'new isolated directory only; no raw input hashes'})
m=OUT/'manifest.json'; textfile('manifest.sha256',hashlib.sha256(m.read_bytes()).hexdigest()+'  manifest.json\n')
print('FINALIZED',len(entries),total,'manifest_bytes',m.stat().st_size)
print((OUT/'SUMMARY.txt').read_text())
