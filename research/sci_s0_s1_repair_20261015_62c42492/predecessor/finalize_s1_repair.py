"""One documented repair: consume actual server CSV path field from cached evidence.
Preserve failed finalizer, log, exit and header-only footprint_status.csv.
"""
import csv,hashlib,io,json,resource,shutil,sys,time
from pathlib import Path

def main():
    start=time.monotonic();cpu=time.process_time();out=Path(sys.argv[1]).resolve()
    assert str(out).startswith('REDACTED_LOCAL_PATH/ztf_sci_s0s1_20261015_')
    assert shutil.disk_usage(str(out)).free>=10737418240
    assert not (out/'SERVER_FREEZE.json').exists()
    def write(name,value):
        data=json.dumps(value,ensure_ascii=False,indent=2).encode('utf-8')
        assert sum(p.stat().st_size for p in out.iterdir() if p.is_file())+len(data)<16777216
        with (out/name).open('xb') as f:f.write(data)
    data=(out/'S1_EVIDENCE.json').read_bytes();full=json.loads(data);e=full['evidence'];h=hashlib.sha256(data).hexdigest()
    selected=list(csv.DictReader(io.StringIO(e[3]['text'])))
    assert len(selected)==22 and sum(int(r['rows']) for r in selected)==1639079
    assert all('path' in r and r['path'].startswith('REDACTED_LOCAL_PATH/CCD') for r in selected)
    for name in ('CONTRACT_REFERENCE_CHECK.json','lineage_evidence.json','astrometry_evidence.json','window_membership.json','photometry_evidence.json','label_source_evidence.json'):
        json.loads((out/name).read_bytes())
    with (out/'footprint_status_v2.csv').open('x',encoding='utf-8',newline='') as f:
        fields=['file_id','source_file','measurement_rows','nominal_ccd','nominal_band','nominal_window','field','footprint','origin_family','class','evidence_grade','verified_band','verified_epoch']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in selected:
            d={k:'UNKNOWN' for k in fields};d.update(file_id=r['file_id'],source_file=r['path'],measurement_rows=r['rows'],nominal_ccd=r['ccd'],nominal_band=r['band_hint'],nominal_window=r['window_hint']);w.writerow(d)
    write('FINALIZER_REPAIR.json',{'first_exit':1,'reason':'server SELECTED_INPUTS uses path; local reference uses source_file',
          'repair':'Use observed path schema; create footprint_status_v2.csv','obsolete':'footprint_status.csv has header only; not accepted',
          'new_source_reads':0,'rewashed_science_rows':0,'preserved_failure_files':['finalize_s1.py','finalize.log','finalize.exit','footprint_status.csv']})
    final={'state':'PARTIAL','server_directory':str(out),'source_paths_attempted':full['source_paths_attempted'],'source_files_read':full['files_read'],'source_bytes_read':full['bytes_read'],
           'all20_source_stats_unchanged':all(r['stat_unchanged'] for r in e),'contract_full_hash_reverified':False,
           'contract_reference_consistent':True,'measurement_rows_from_selected_manifest':sum(int(r['rows']) for r in selected),
           'confirmed_objects':None,'credible_labels_added':0,'actual_fit_calls':0,'science_rows_read':0,'fits_headers_read':0,
           'science_downloads':0,'download_history':'UNKNOWN','next_stages':'S2-S6_NOT_STARTED',
           'stopped_at':'20 fixed source paths; three files exceed128KiB; no source scope expansion',
           'accepted_footprint_file':'footprint_status_v2.csv','failed_initial_finalizer':True,'repaired_once':True,
           'directory_bytes_before_freeze':sum(p.stat().st_size for p in out.iterdir() if p.is_file()),
           'free_bytes':shutil.disk_usage(str(out)).free,'finalizer_repair_cpu_seconds':time.process_time()-cpu,
           'finalizer_repair_wall_seconds':time.monotonic()-start,'peak_RSS_KiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    write('SERVER_FREEZE.json',final)
    files=[{'path':p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(out.iterdir()) if p.is_file() and p.name!='finalize_repair.log']
    write('SERVER_ARTIFACT_MANIFEST.json',{'files':files,'note':'Excludes manifest itself, still-open finalize_repair.log and later exit file; obsolete first footprint retained as failure evidence'})
    print(json.dumps(final,sort_keys=True));print('EVIDENCE_SHA256',h)
    print('MANIFEST_SHA256',hashlib.sha256((out/'SERVER_ARTIFACT_MANIFEST.json').read_bytes()).hexdigest())
    print('DIRECTORY_BYTES_BEFORE_LOG_FLUSH',sum(p.stat().st_size for p in out.iterdir() if p.is_file()))
    print('S1_FROZEN_NO_TRAIN_NO_DOWNLOAD')

if __name__=='__main__':main()
