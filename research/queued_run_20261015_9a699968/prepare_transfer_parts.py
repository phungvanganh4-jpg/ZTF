"""Prepare resumable transfer artifacts only; no network or download."""
import os,json,hashlib,resource,time
RUN=os.environ['RUN']; assert os.getcwd()==RUN and RUN.startswith('REDACTED_LOCAL_PATH/ztf_queued_20261015_')
assert resource.getrlimit(resource.RLIMIT_AS)==(1073741824,1073741824)
assert resource.getrlimit(resource.RLIMIT_CPU)==(30,30)
start=time.monotonic(); r0=resource.getrusage(resource.RUSAGE_SELF)
a=json.load(open('PACKAGE_ARCHIVE.json')); cap=4294967296
size=sum(os.stat(os.path.join(p,n)).st_size for p,ds,fs in os.walk('.') for n in fs)
assert size+a['bytes']+1048576<cap
v=os.statvfs('.'); assert v.f_bavail*v.f_frsize-a['bytes']>=10737418240
assert not os.path.exists('TRANSFER_PARTS'); os.mkdir('TRANSFER_PARTS')
whole=hashlib.sha256(); parts=[]
with open(a['path'],'rb') as src:
    offset=0
    while offset<a['bytes']:
        count=min(134217728,a['bytes']-offset); name='TRANSFER_PARTS/part_%03d.bin'%len(parts)
        h=hashlib.sha256(); remaining=count
        with open(name+'.partial','xb') as dst:
            while remaining:
                b=src.read(min(1048576,remaining)); assert b
                dst.write(b); h.update(b); whole.update(b); remaining-=len(b)
            dst.flush(); os.fsync(dst.fileno())
        check=hashlib.sha256()
        with open(name+'.partial','rb') as dst:
            for b in iter(lambda:dst.read(1048576),b''): check.update(b)
        assert check.digest()==h.digest() and os.stat(name+'.partial').st_size==count
        assert not os.path.exists(name); os.rename(name+'.partial',name)
        parts.append(dict(path=name,offset=offset,bytes=count,sha256=h.hexdigest(),purpose='ordered byte segment of the verified ZIP archive'))
        offset+=count
    assert src.read(1)==b''
assert whole.hexdigest()==a['sha256']
manifest=dict(status='READY_SERVER_ONLY_DOWNLOAD_BLOCKED',archive=a,parts=parts,total_planned_bytes=sum(p['bytes'] for p in parts),
              download_cap_bytes=50000000000,historical_actual_or_upper_bound='UNKNOWN',
              proposed_full_archive_retry_reserve_bytes=a['bytes'],required_history_upper_bound_at_most=50000000000-2*a['bytes'],
              transfer_attempts=0,science_download_bytes=0,
              protocol='Verify ledger gate before each UI transfer; record every attempt. Verify size/SHA of each part locally before next. An unmeasurable failed attempt charges the full requested part as upper bound. Concatenate verified parts in offset order, then verify whole archive SHA; never reset historical total.',
              original_science_files_touched=False)
with open('TRANSFER_MANIFEST.json','x') as f: json.dump(manifest,f,indent=2,sort_keys=True)
r=resource.getrusage(resource.RUSAGE_SELF)
out=dict(parts=len(parts),bytes=offset,archive_sha256=a['sha256'],directory_bytes=sum(os.stat(os.path.join(p,n)).st_size for p,ds,fs in os.walk('.') for n in fs),
         cpu_seconds=(r.ru_utime+r.ru_stime)-(r0.ru_utime+r0.ru_stime),wall_seconds=time.monotonic()-start,peak_rss_kib=r.ru_maxrss,
         transfer_manifest_sha256=hashlib.sha256(open('TRANSFER_MANIFEST.json','rb').read()).hexdigest())
assert out['directory_bytes']+100000<cap
with open('TRANSFER_PREPARATION.json','x') as f: json.dump(out,f,indent=2,sort_keys=True)
print(json.dumps(out,sort_keys=True))
