"""Python3.6-compatible bounded metadata audit. Never reads FITS/science rows.
All source opens rb/O_NOFOLLOW. Only fixed files, no recursive source listing.
"""
import os,sys,json,time,resource,hashlib,subprocess,shutil,stat
from pathlib import Path

BASE='REDACTED_LOCAL_PATH/'
Q=BASE+'ztf_queued_20261015_nJDvJzDF/'
A=BASE+'ztf_audit2_20261015_8LbZF3XY/'
PATHS=[Q+'DATA_CONTRACT.json',Q+'PACKAGE_MANIFEST.json',Q+'DRY_RUN.json',Q+'SELECTED_INPUTS.csv',Q+'CLEANING_RULES.json',
       A+'SEMANTICS.json',A+'text_evidence_04.json',A+'text_evidence_07.json',BASE+'egs47/copy_coadd_data.sh',
       BASE+'egs47_all_results/CCD01/state.json',BASE+'egs47_all_results/CCD02/state.json',BASE+'egs47_all_results/CCD06/state.json',
       BASE+'egs47_all_results/CCD16/state.json',BASE+'egs47/AGN-curve/workspace_ccdid-1/auto_group.csv',
       BASE+'egs47/AGN-curve/workspace_ccdid-3/auto_group.csv',A+'header_00.json',A+'header_01.json',
       BASE+'egs47_all_ccd/README_服务器运行说明.md',Q+'SERVER_FINAL_SUMMARY.json',Q+'SOURCE_STAT_FINAL.json']
EXPECTED='293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7'

def stamp(s): return dict(size=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)

def main():
    start=time.monotonic(); ru0=resource.getrusage(resource.RUSAGE_SELF); ch0=resource.getrusage(resource.RUSAGE_CHILDREN)
    out=Path(sys.argv[1]).resolve()
    assert str(out).startswith(BASE+'ztf_sci_s0s1_20261015_') and out.parent==Path(BASE).resolve()
    assert not (out/'S1_EVIDENCE.json').exists()
    caps={str(k):resource.getrlimit(k) for k in (resource.RLIMIT_AS,resource.RLIMIT_CPU)}
    assert 0<caps[str(resource.RLIMIT_AS)][1]<=1073741824 and 0<caps[str(resource.RLIMIT_CPU)][1]<=30
    assert shutil.disk_usage(str(out)).free>=10737418240
    assert sum(p.stat().st_size for p in out.iterdir() if p.is_file())<1024*1024
    os.environ.update(TMPDIR=str(out),PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
    # Sequential, one compute child at a time. Parent waits. Child CPU is included below.
    wall_probe=subprocess.call(['timeout','0.2s',sys.executable,'-B','-c','import time; time.sleep(2)'])
    t=time.monotonic()
    cpu_probe=subprocess.call(['timeout','5s','prlimit','--cpu=1:1','--as=1073741824','--',sys.executable,'-B','-c','while True: pass'])
    cpu_probe_wall=time.monotonic()-t
    assert wall_probe==124 and cpu_probe in (-9,137) and cpu_probe_wall<5
    evidence=[];total=0;attempts=0;contract_state='NOT_READ'
    for path in PATHS:
        assert attempts<20 and total<=2097152 and time.monotonic()-start<50
        attempts+=1
        rec={'id':attempts-1,'path':path,'requested_byte_range':None,'bytes_read':0,'status':'NOT_READ'}
        try:
            s=os.stat(path,follow_symlinks=False);rec['stat_before']=stamp(s)
            assert stat.S_ISREG(s.st_mode),'NOT_REGULAR_NO_SYMLINKS'
            assert os.path.realpath(path).startswith(BASE),'OUTSIDE_ALLOWED_ROOT'
            if s.st_size>131072:
                rec['status']='OVER_SINGLE_FILE_LIMIT_NOT_READ'
                rec['sha256']=None
                if path==Q+'DATA_CONTRACT.json':contract_state='BLOCKED_SIZE_LIMIT'
            elif total+s.st_size>2097152:
                rec['status']='AGGREGATE_LIMIT_NOT_READ';evidence.append(rec);break
            else:
                fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
                with os.fdopen(fd,'rb') as f:
                    assert stamp(os.fstat(f.fileno()))==stamp(s),'STAT_CHANGED_BEFORE_READ'
                    # Exactly stat bytes, bounded; post-stat detects growth/shrink.
                    data=f.read(s.st_size)
                    rec['stat_after']=stamp(os.fstat(f.fileno()))
                total+=len(data);rec['bytes_read']=len(data);rec['requested_byte_range']=[0,s.st_size]
                assert len(data)==s.st_size and rec['stat_after']==rec['stat_before'],'SOURCE_CHANGED'
                rec['sha256']=hashlib.sha256(data).hexdigest();rec['status']='COMPLETE_READ'
                rec['text']=data.decode('utf-8','replace')
                if path==Q+'DATA_CONTRACT.json':
                    contract_state='HASH_VERIFIED' if rec['sha256']==EXPECTED else 'HASH_MISMATCH_STOP'
                    if contract_state=='HASH_MISMATCH_STOP': evidence.append(rec);break
        except Exception as e:
            rec['status']='ERROR';rec['error']=str(e)
        evidence.append(rec)
    for rec in evidence:
        if 'stat_before' in rec:
            rec['stat_final']=stamp(os.stat(rec['path'],follow_symlinks=False))
            rec['stat_unchanged']=rec['stat_before']==rec['stat_final']
    ru=resource.getrusage(resource.RUSAGE_SELF); ch=resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu=ru.ru_utime+ru.ru_stime-ru0.ru_utime-ru0.ru_stime+ch.ru_utime+ch.ru_stime-ch0.ru_utime-ch0.ru_stime
    result={'scope':'BOUNDED_TEXT_METADATA_ONLY','contract_state':contract_state,'expected_contract_sha256':EXPECTED,
            'source_paths_attempted':attempts,'files_read':sum(r['status']=='COMPLETE_READ' for r in evidence),'bytes_read':total,
            'science_rows_read':0,'fits_headers_read':0,'vignet_bytes_requested':0,'recursive_source_listing':False,
            'resources':{'cpu_self_and_children_seconds':cpu,'wall_seconds':time.monotonic()-start,'max_rss_parent_KiB':ru.ru_maxrss,
                         'max_rss_children_KiB':ch.ru_maxrss,'limits':caps,'timeout_probe_exit':wall_probe,'cpu_probe_exit':cpu_probe,
                         'cpu_probe_wall_seconds':cpu_probe_wall,'controlled_call_cpu_upper_seconds':30,'controlled_call_wall_upper_seconds':60},
            'evidence':evidence,'stop_reason':'PLANNED_20_PATHS_EXHAUSTED_NO_EXPANSION' if attempts==20 else contract_state}
    data=json.dumps(result,ensure_ascii=False,indent=2).encode('utf-8')
    assert len(data)<8*1024*1024 and shutil.disk_usage(str(out)).free>=10737418240
    assert sum(p.stat().st_size for p in out.iterdir() if p.is_file())+len(data)<16*1024*1024
    with (out/'S1_EVIDENCE.json').open('xb') as f:f.write(data)
    summary={k:v for k,v in result.items() if k!='evidence'}
    summary['evidence_bytes']=len(data);summary['evidence_sha256']=hashlib.sha256(data).hexdigest()
    summary['files']=[{k:r[k] for k in ('id','path','status','bytes_read','sha256','stat_before','error','stat_unchanged') if k in r} for r in evidence]
    with (out/'S1_SUMMARY.json').open('x',encoding='utf-8') as f:json.dump(summary,f,indent=2,ensure_ascii=False)
    print(json.dumps({k:v for k,v in summary.items() if k!='files'},sort_keys=True))
    for r in summary['files']:print(r['id'],r['status'],r.get('stat_before',{}).get('size'),r['bytes_read'],r.get('sha256',''),r.get('error',''))
    print('S1_FINISHED_NO_TRAIN_NO_DATA_DOWNLOAD')

if __name__=='__main__':main()
