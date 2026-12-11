"""New bounded evidence pass. Original files read-only; no scientific fitting."""
import csv, io, json, os, pathlib, resource, time
ROOT = pathlib.Path(__file__).resolve().parent
assert ROOT == pathlib.Path('REDACTED_LOCAL_PATH/ztf_data_bridge_20261015_f676d761')
CAP = 32 * 1024 * 1024
t0, c0 = time.monotonic(), time.process_time()
paths = json.loads((ROOT/'priority_paths.json').read_text(encoding='utf-8-sig'))
assert len(paths) == 44
assert not (ROOT/'EVIDENCE_44.json').exists()
records, total = [], 0
for item in paths:
    p = pathlib.Path(item['path'])
    assert str(p).startswith('REDACTED_LOCAL_PATH/egs47_all_results/')
    s0 = p.stat()
    assert s0.st_size + total <= CAP
    with p.open('rb') as f:
        b = f.read(s0.st_size + 1)
    total += len(b)
    assert len(b) == s0.st_size
    s1 = p.stat()
    assert (s0.st_size,s0.st_mtime_ns,s0.st_ino) == (s1.st_size,s1.st_mtime_ns,s1.st_ino)
    records.append(dict(path=str(p), historical_bytes=item['historical_bytes'], bytes=len(b),
        stat=dict(mtime_ns=s0.st_mtime_ns,inode=s0.st_ino,device=s0.st_dev), unchanged_during_read=True,
        text=b.decode('utf-8-sig')))
report=dict(stage='SCI_DATA_AVAILABILITY', previous_stage=dict(cpu_upper_seconds=275,wall_upper_seconds=310),
    current_limits=dict(cpu_seconds=900,wall_seconds=1200,read_bytes=CAP,output_bytes=CAP,memory_bytes=1073741824,threads=1),
    source_bytes_read=total,records=records)
payload=json.dumps(report,ensure_ascii=False,indent=2).encode()
assert len(payload)+sum(p.stat().st_size for p in ROOT.iterdir() if p.is_file()) < CAP
(ROOT/'EVIDENCE_44.json').write_bytes(payload)
stats=dict(status='READ_44_COMPLETE',files=len(records),source_bytes_read=total,cpu_seconds=time.process_time()-c0,
    wall_seconds=time.monotonic()-t0,maxrss_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    output_bytes=sum(p.stat().st_size for p in ROOT.iterdir() if p.is_file()),scientific_downloads=0,H='UNKNOWN',fits=0)
(ROOT/'READ_44_STATS.json').write_text(json.dumps(stats,indent=2))
print(json.dumps(stats),flush=True)
