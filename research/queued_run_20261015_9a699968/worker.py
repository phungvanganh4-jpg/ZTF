import sys, os, time, traceback
from queue_core import *

run=os.environ['RUN']; idx=int(sys.argv[1]); start=snapshot()
assert os.getcwd()==run and run.startswith('REDACTED_LOCAL_PATH/ztf_queued_20261015_') and sys.dont_write_bytecode
assert resource.getrlimit(resource.RLIMIT_AS)==(AS,AS)
assert resource.getrlimit(resource.RLIMIT_CPU)==(120,120)
assert all(os.environ.get(x)=='1' for x in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'))
contract=readjson('DATA_CONTRACT.json'); dry=readjson('DRY_RUN.json')
assert dry['status']=='PASS_NO_SCIENCE_OUTPUT'
assert sha('DATA_CONTRACT.json')==dry['data_contract_sha256']
assert sha('CLEANING_RULES.json')==contract['rules_sha256']==dry['rules_sha256']
cpu_charged=20.0
for i in range(idx):
    p='result_%02d.json'%i
    # A failed/interrupted attempt without final measurement is charged its full hard CPU budget.
    cpu_charged+=readjson(p)['resources']['cpu_seconds']+1 if os.path.exists(p) else 120
stage_epoch=float(open('stage_started.txt').read())
if cpu_charged+120>1800 or time.time()-stage_epoch+300>7200:
    dump('STOP_%02d.json'%idx,dict(reason='CUMULATIVE_BUDGET_ADMISSION',cpu_charged=cpu_charged))
    sys.exit(77)
entry=contract['files'][idx]; assert entry['file_id']==idx
stem='thin_%02d'%idx
assert not any(os.path.exists(stem+'.'+k) or os.path.exists(stem+'.'+k+'.partial') for k in ('raw','derived','valid','reason'))
assert not os.path.exists('start_%02d.json'%idx)
dump('start_%02d.json'%idx,dict(time=time.time(),entry=entry,rules_sha256=contract['rules_sha256'],
                                contract_sha256=dry['data_contract_sha256'],version=VERSION,cpu_charged_before=cpu_charged))
try:
    before=sig(entry['path']); assert before==entry['stat'],'SOURCE_STAT_CHANGED'
    dtype,fields,segments=schema(entry['header'])
    fd=os.open(entry['path'],os.O_RDONLY|os.O_NOFOLLOW)
    assert os.fstat(fd).st_ino==before['inode'] and os.fstat(fd).st_size==before['size']
    head=os.pread(fd,entry['data_offset'],0); assert len(head)==entry['data_offset']<=262144
    # Only header bytes are read; verify current structural cards against frozen evidence.
    parsed={}
    for pos in range(0,len(head),80):
        c=head[pos:pos+80].decode('ascii')
        if c[8:10]!='= ': continue
        key=c[:8].strip(); raw=c[10:].strip()
        if raw.startswith("'"): value=raw[1:].split("'")[0].rstrip()
        else:
            raw=raw.split('/')[0].strip()
            if raw in ('T','F'): value=raw=='T'
            else:
                try: value=int(raw)
                except ValueError:
                    try: value=float(raw.replace('D','E'))
                    except ValueError: value=raw
        parsed[key]=value
    schema(parsed)
    for k,v in entry['header'].items():
        if k.startswith(('TTYPE','TFORM','TUNIT','TDIM','NAXIS','PCOUNT','GCOUNT','XTENSION','TSCAL','TZERO','TNULL')):
            assert parsed.get(k)==v,'HEADER_CHANGED:'+k
    diskcheck(run,entry['rows']*(dtype.itemsize+528)+1000000)
    outs={k:open(stem+'.'+k+'.partial','x+b') for k in ('raw','derived','valid','reason')}
    check=open('checkpoints_%02d.jsonl'%idx,'x')
    counts={k:dict(n=0,nonfinite=0,eq99=0,zero=0,negative=0,extreme=0,min=None,max=None) for k in dtype.names}
    bitcounts={str(b):0 for b in (1,2,4,8,16,32)}
    ranges={}; processed=0; calls=1; requested=len(head); chunks=0
    while processed<entry['rows']:
        count=min(64 if processed==0 else 4096,entry['rows']-processed)
        blob=extract(fd,entry['data_offset'],entry['row_width'],segments,processed,count)
        calls+=count*2; requested+=len(blob)
        raw=np.frombuffer(blob,dtype=dtype); derived,valid,reason=annotate(raw)
        parts=dict(raw=blob,derived=derived.tobytes(),valid=valid.tobytes(),reason=reason.tobytes())
        diskcheck(run,sum(len(v) for v in parts.values())+8192)
        chunk_hash={}
        for k,b in parts.items():
            f=outs[k]; off=f.tell(); assert f.write(b)==len(b); f.flush(); os.fsync(f.fileno())
            f.seek(off); assert f.read(len(b))==b,'WRITE_ROUNDTRIP_FAILED'
            chunk_hash[k]=hashlib.sha256(b).hexdigest()
        for j,k in enumerate(dtype.names):
            x=derived[:,j]; finite=np.isfinite(x); s=counts[k]; s['n']+=count
            s['nonfinite']+=int((~finite).sum()); s['eq99']+=int((x==99).sum())
            s['zero']+=int((x==0).sum()); s['negative']+=int((x<0).sum()); s['extreme']+=int((finite&(np.abs(x)>=1e20)).sum())
            if finite.any():
                mn=float(x[finite].min()); mx=float(x[finite].max())
                s['min']=mn if s['min'] is None else min(s['min'],mn)
                s['max']=mx if s['max'] is None else max(s['max'],mx)
        for b in (1,2,4,8,16,32): bitcounts[str(b)]+=int(((reason&b)!=0).sum())
        record=dict(row_start=processed,row_end_exclusive=processed+count,sha256=chunk_hash,
                    input_stat=before,rules_sha256=contract['rules_sha256'],version=VERSION,roundtrip='PASS')
        check.write(json.dumps(record,sort_keys=True)+'\n'); check.flush(); os.fsync(check.fileno())
        processed+=count; chunks+=1
        if chunks==1:
            dump('trial_%02d.json'%idx,dict(status='PASS',rows=count,raw_bit_roundtrip=True,derived_roundtrip=True,
                                            candidates_retained=True,continued_from_row=processed))
    for f in outs.values(): f.close()
    check.close()
    # Independent source-to-output spot checks at head/middle/tail, rather than only write-buffer equality.
    spotrows=sorted(set([0,entry['rows']//2,entry['rows']-1]))
    with open(stem+'.raw.partial','rb') as f:
        for row in spotrows:
            expected=extract(fd,entry['data_offset'],entry['row_width'],segments,row,1)
            calls+=2; requested+=len(expected)
            f.seek(row*dtype.itemsize); assert f.read(dtype.itemsize)==expected,'SOURCE_ROUNDTRIP_FAILED'
    os.close(fd); after=sig(entry['path']); assert before==after,'SOURCE_STAT_CHANGED_AFTER'
    output=[]
    for k,width in [('raw',dtype.itemsize),('derived',384),('valid',48),('reason',96)]:
        partial=stem+'.'+k+'.partial'; final=stem+'.'+k
        assert os.stat(partial).st_size==processed*width
        digest=sha(partial); assert not os.path.exists(final)
        os.rename(partial,final)
        output.append(dict(path=final,bytes=os.stat(final).st_size,sha256=digest,purpose=k))
    dump('quality_%02d.json'%idx,dict(file_id=idx,rows=processed,column_counts=counts,reason_cell_counts=bitcounts,
                                     label='UNLABELED',label_count=processed,canonical_objects='UNKNOWN',
                                     duplicate_measurement_keys=0,duplicate_key_basis='source identity plus unique row range',
                                     duplicate_science_rows='NOT_ASSESSED; distinct measurements retained',
                                     identity_conflicts='UNKNOWN',label_conflicts='UNKNOWN',spatial_overlap='UNKNOWN',
                                     group=dict(ccd=entry['ccd'],band_hint=entry['band_hint'],window_hint=entry['window_hint'],
                                                evidence='FILENAME_ONLY',independent_domain='UNKNOWN')))
    result=dict(status='PASS',file_id=idx,input_rows=entry['rows'],output_rows=processed,dropped_rows=0,quarantined_rows=0,
                input_stat_before=before,input_stat_after=after,outputs=output,chunks=chunks,roundtrip_rows=spotrows,
                requested_source_bytes=requested,source_pread_calls=calls,vignet_requested_bytes=0,
                source_hash='NOT_COMPUTED',physical_io_caveat='Process read_bytes may be zero due to cache; not a physical I/O bound',
                resources=delta(start),rules_sha256=contract['rules_sha256'])
    dump('result_%02d.json'%idx,result)
    print('FILE_PASS',idx,processed,'CPU',result['resources']['cpu_seconds'],'WALL',result['resources']['wall_seconds'],flush=True)
except Exception as exc:
    dump('failure_%02d.json'%idx,dict(error=repr(exc),traceback=traceback.format_exc(),resources=delta(start),retry_count=0))
    print('FILE_FAILED',idx,repr(exc),flush=True)
    raise
