#!/usr/bin/env python3
# Python 3.6 compatible; created for this audit, never runs existing project code.
import os, sys, json, time, resource, stat, csv, re, struct, math, hashlib, socket
ROOT = 'REDACTED_LOCAL_PATH/'
RUN = os.environ.get('RUN', '')
assert RUN.startswith(ROOT+'/ztf_audit2_20261015_') and os.path.isdir(RUN) and not os.path.islink(RUN)
assert os.getcwd() == RUN and sys.dont_write_bytecode
AS = 1073741824
assert resource.getrlimit(resource.RLIMIT_AS) == (AS, AS)
assert resource.getrlimit(resource.RLIMIT_CPU) == (60, 60)
assert all(os.environ.get(x)=='1' for x in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'])
START = time.monotonic()
RSTART = resource.getrusage(resource.RUSAGE_SELF)
def dump(name, obj):
    with open(os.path.join(RUN,name),'x') as f: json.dump(obj,f,indent=2,sort_keys=True,allow_nan=False)
def load(name, default=None):
    p=os.path.join(RUN,name)
    if not os.path.exists(p): return default
    with open(p) as f: return json.load(f)
def signature(s): return dict(size=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)
def safe(path, directory=False):
    p=os.path.abspath(path)
    assert p==ROOT or p.startswith(ROOT+'/'), 'OUTSIDE_ROOT'
    cur=ROOT
    assert not os.path.islink(cur)
    for part in os.path.relpath(p,ROOT).split('/'):
        if part=='.': continue
        cur=os.path.join(cur,part)
        assert not stat.S_ISLNK(os.lstat(cur).st_mode), 'SYMLINK_REJECTED:'+cur
    s=os.lstat(p)
    assert stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)
    return signature(s)
def ro(path):
    before=safe(path)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    assert signature(os.fstat(fd))==before
    return fd,before
def closecheck(path,fd,before):
    after=signature(os.fstat(fd)); os.close(fd)
    assert before==after==safe(path), 'ORIGINAL_CHANGED:'+path
    return dict(before=before,after=after,unchanged=True)
def csvout(name,rows,fields):
    with open(os.path.join(RUN,name),'x',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(rows)
def io():
    try:
        with open('/proc/self/io') as f: return {k:int(v) for k,v in (x.split(':') for x in f)}
    except Exception: return None
IOSTART=io()
SEQ=int(sys.argv[2])
ST=load('state_%02d.json'%(SEQ-1)) if SEQ>1 else dict(directories=[],entries=0,text_files=0,text_bytes=0,headers=0,sample_files=0,sample_rows=0,range_bytes=0,compute_cpu=0,compute_wall=0,session_started=float(os.environ['AUDIT_START']))
assert ST is not None, 'PREVIOUS_PHASE_INCOMPLETE_STOP'
# Each invocation reserves the whole hard limit against remaining cumulative time.
assert ST['compute_cpu']+60<=300 and ST['compute_wall']+60<=600
assert time.time()-ST['session_started']<45*60
MODE=sys.argv[1]
assert not os.path.exists('phase_%02d_start.json'%SEQ)
dump('phase_%02d_start.json'%SEQ,dict(mode=MODE,time=time.time(),limits={'AS':AS,'CPU':60,'wall_wrapper':60},state_before=ST))
def inventory(paths):
    old=load('inventory_state.json',[]); rows=[]; summaries=[]
    for rel in paths:
        path=ROOT if rel=='.' else ROOT+'/'+rel
        if path in ST['directories']: continue
        assert len(ST['directories'])<32 and ST['entries']<4096
        depth=0 if rel=='.' else len(rel.split('/'))
        assert depth<=3
        safe(path,True)
        items=[]
        cap=min(256,4096-ST['entries'])
        with os.scandir(path) as it:
            for ent in it:
                items.append(ent)
                if len(items)>=cap: break
        truncated=len(items)==cap
        ST['directories'].append(path); ST['entries']+=len(items)
        for ent in sorted(items,key=lambda e:e.name):
            s=ent.stat(follow_symlinks=False)
            typ='symlink' if stat.S_ISLNK(s.st_mode) else 'directory' if stat.S_ISDIR(s.st_mode) else 'file' if stat.S_ISREG(s.st_mode) else 'other'
            m=re.search(r'ccd(\d+)_([gr])_coadd_var_(\d+)',ent.name,re.I)
            rows.append(dict(path=ent.path,type=typ,size=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev,readable='NOT_FOLLOWED' if typ=='symlink' else os.access(ent.path,os.R_OK),directory_source=path,relative_depth=depth,ccd=m.group(1) if m else 'UNKNOWN',field='UNKNOWN',filter=m.group(2) if m else 'UNKNOWN',window=m.group(3) if m else 'UNKNOWN',attribute_evidence='filename_only',truncated=truncated))
        summaries.append(dict(path=path,count=len(items),truncated=truncated,names=[e.name for e in sorted(items,key=lambda e:e.name)]))
    dump('inventory_%02d.json'%SEQ,rows); dump('directory_summary_%02d.json'%SEQ,summaries)
    print(json.dumps([dict(path=x['path'],count=x['count'],truncated=x['truncated'],names=x['names'] if x['count']<35 else x['names'][:3]) for x in summaries]))
def texts(paths):
    result=[]
    for path in paths:
        assert ST['text_files']<40 and ST['text_bytes']<4194304
        p=path if path.startswith(ROOT+'/') else ROOT+'/'+path
        try: fd,before=ro(p)
        except (FileNotFoundError,PermissionError) as e:
            result.append(dict(path=p,status=type(e).__name__)); continue
        n=min(131072,4194304-ST['text_bytes'],before['size'])
        b=os.pread(fd,n,0); ST['text_files']+=1; ST['text_bytes']+=len(b)
        evidence=dict(path=p,bytes_read=len(b),truncated=before['size']>len(b),stat=closecheck(p,fd,before),lines=[dict(line=i+1,text=t) for i,t in enumerate(b.decode('utf-8','replace').splitlines())])
        result.append(evidence)
        print('TEXT',p,'bytes',len(b),'truncated',evidence['truncated'])
    dump('text_evidence_%02d.json'%SEQ,result)
def val(card):
    raw=card[10:].strip()
    if raw.startswith("'"):
        return raw[1:].split("'")[0].rstrip()
    raw=raw.split('/')[0].strip()
    if raw in ('T','F'): return raw=='T'
    try: return int(raw)
    except ValueError:
        try: return float(raw.replace('D','E'))
        except ValueError: return raw
def header(path):
    fd,before=ro(path); off=0; nread=0; hdus=[]
    try:
        while off<before['size']:
            h={}; cards=[]; hstart=off; end=False
            while not end:
                assert nread+2880<=262144, 'HEADER_CAP'
                b=os.pread(fd,2880,off); assert len(b)==2880
                nread+=len(b); off+=len(b)
                for i in range(0,2880,80):
                    card=b[i:i+80].decode('ascii'); cards.append(card)
                    if card[:8].strip()=='END': end=True; break
                    if card[8:10]=='= ': h[card[:8].strip()]=val(card)
            na=int(h.get('NAXIS',0)); data=0
            if na:
                data=abs(int(h['BITPIX']))//8
                for i in range(1,na+1): data*=int(h['NAXIS'+str(i)])
                data=(data+int(h.get('PCOUNT',0)))*int(h.get('GCOUNT',1))
            hdus.append(dict(index=len(hdus),header_offset=hstart,data_offset=off,header=h,cards=cards))
            off+=((data+2879)//2880)*2880
            assert off<=before['size'] and len(hdus)<=16
        check=closecheck(path,fd,before); fd=None
        return dict(path=path,hdus=hdus,header_bytes=nread,stat=check,status='VERIFIED_STRUCTURE')
    finally:
        if fd is not None: os.close(fd)
def headers():
    rows=[]
    for n in range(1,SEQ): rows+=load('inventory_%02d.json'%n,[])
    cats=[r for r in rows if r['type']=='file' and r['path'].endswith('.cat.fits') and re.match(r'^REDACTED_LOCAL_PATH/CCD\d+/',r['path'])]
    chosen=[]
    # Precommitted deterministic coverage across all candidate CCDs, g/r and early/middle/late windows.
    for c in range(1,17):
        band='g' if c%2 else 'r'; window=[0,7,15][(c-1)%3]
        options=sorted([r['path'] for r in cats if r['ccd']==str(c) and r['filter']==band and r['window']==str(window)])
        if options: chosen.append(options[0])
    for c,band,win in [(2,'g',7),(6,'g',15),(1,'r',15),(3,'r',7),(4,'g',0),(5,'r',15),(7,'r',0),(8,'g',7)]:
        options=sorted([r['path'] for r in cats if r['ccd']==str(c) and r['filter']==band and r['window']==str(win)])
        if options and options[0] not in chosen: chosen.append(options[0])
    dump('header_selection.json',dict(rule='CCD1..16 alternate g/r with windows [0,7,15] cycling; eight predetermined complements; lexical tie-break; no quality or labels',paths=chosen))
    for i,p in enumerate(chosen):
        assert ST['headers']<24; ST['headers']+=1
        try: result=header(p)
        except Exception as e: result=dict(path=p,status='BLOCKED',error=str(e))
        dump('header_%02d.json'%i,result)
        if result['status']=='VERIFIED_STRUCTURE':
            h=result['hdus'][1]['header']; print('HEADER',i,os.path.basename(p),h.get('NAXIS2'),h.get('NAXIS1'),h.get('TFIELDS'),result['header_bytes'])
        else: print('HEADER_BLOCKED',i,p,result)
def merge_ranges(ranges):
    out=[]
    for a,b in sorted(ranges):
        if out and a<=out[-1][1]: out[-1][1]=max(out[-1][1],b)
        else: out.append([a,b])
    return out
def sample(idx):
    hfile=load('header_%02d.json'%idx); p=hfile['path']; assert hfile['status']=='VERIFIED_STRUCTURE'
    assert ST['sample_files']<8
    assert len(hfile['hdus'])==2
    hd=hfile['hdus'][1]; h=hd['header']; n=h['NAXIS2']; width=h['NAXIS1']; base=hd['data_offset']
    assert h['XTENSION']=='BINTABLE' and h.get('PCOUNT',0)==0 and not h.get('ZTABLE',False)
    formats={'E':('f',4),'D':('d',8),'I':('h',2),'J':('i',4),'K':('q',8),'B':('B',1)}
    columns=[]; offset=0
    for i in range(1,h['TFIELDS']+1):
        m=re.fullmatch(r'(\d*)([EDIJKB])',h['TFORM'+str(i)]); assert m,'UNSUPPORTED_TFORM'
        count=int(m.group(1) or 1); code,size=formats[m.group(2)]; name=h['TTYPE'+str(i)]
        assert not any(k+str(i) in h for k in ['TSCAL','TZERO','TNULL']), 'SCALING_OR_NULL_REQUIRES_REVIEW'
        if name!='VIGNET': columns.append(dict(name=name,count=count,code=code,size=size*count,offset=offset,unit=h.get('TUNIT'+str(i),'UNKNOWN')))
        offset+=size*count
    assert offset==width
    wins=merge_ranges([[0,min(200,n)],[max(0,n//2-100),min(n,n//2+100)],[max(0,n-200),n]])
    rows=sum(b-a for a,b in wins); assert rows<=600 and ST['sample_rows']+rows<=4800
    # Charge full rows + page expansion + previously read header ranges, not just selected fields.
    ranges=[[0,((hd['data_offset']+4095)//4096)*4096]]
    ranges += [[(base+a*width)//4096*4096,min(hfile['stat']['before']['size'],((base+b*width+4095)//4096)*4096)] for a,b in wins]
    ranges=merge_ranges(ranges); charged=sum(b-a for a,b in ranges)
    assert charged<=33554432 and ST['range_bytes']+charged<=268435456
    ST['sample_files']+=1; ST['sample_rows']+=rows; ST['range_bytes']+=charged
    fd,before=ro(p); assert before==hfile['stat']['after']
    requested=0; calls=0; aggregate={}; groups=[]
    keys=[c['name'] if c['count']==1 else c['name']+'_'+str(j) for c in columns for j in range(c['count'])]
    rawfile=open('sample_raw_%02d.csv'%idx,'x',newline='')
    rawwriter=csv.DictWriter(rawfile,fieldnames=['measurement_id','source_file','hdu','source_row']+keys)
    rawwriter.writeheader()
    def read(off,length):
        nonlocal requested,calls
        assert any(a<=off and off+length<=b for a,b in ranges), 'READ_OUTSIDE_APPROVED_RANGE'
        b=os.pread(fd,length,off); assert len(b)==length; requested+=length; calls+=1; return b
    def update(d,key,v):
        s=d.setdefault(key,dict(n=0,nonfinite=0,zero=0,negative=0,eq99=0,abs_ge_1e20=0,min=None,max=None))
        s['n']+=1
        if not math.isfinite(v): s['nonfinite']+=1; return
        s['zero']+=int(v==0); s['negative']+=int(v<0); s['eq99']+=int(v==99); s['abs_ge_1e20']+=int(abs(v)>=1e20)
        s['min']=v if s['min'] is None else min(s['min'],v); s['max']=v if s['max'] is None else max(s['max'],v)
        if key in ('FLAGS','FLAGS_WEIGHT'):
            s.setdefault('frequencies',{}); s['frequencies'][str(v)]=s['frequencies'].get(str(v),0)+1
    # Column then <=64-row chunks; never asks the OS for VIGNET or full records. No mmap.
    for wi,(a,b) in enumerate(wins):
        q={}; rawrows={row:dict(measurement_id=p+'|HDU1|row'+str(row),source_file=p,hdu=1,source_row=row) for row in range(a,b)}
        for col in columns:
            for lo in range(a,b,64):
                for row in range(lo,min(b,lo+64)):
                    values=struct.unpack('>'+str(col['count'])+col['code'],read(base+row*width+col['offset'],col['size']))
                    for j,v in enumerate(values):
                        key=col['name'] if col['count']==1 else col['name']+'_'+str(j)
                        update(q,key,v); update(aggregate,key,v); rawrows[row][key]=v
        rawwriter.writerows(rawrows[row] for row in range(a,b))
        groups.append(dict(start_row_inclusive=a,end_row_exclusive=b,quality=q))
    rawfile.close(); check=closecheck(p,fd,before)
    result=dict(path=p,hdu=1,rows=rows,windows=wins,selection='head/middle/tail up to 200 each; positional diagnostic, not population estimate',stat=check,columns=columns,aggregate=aggregate,by_window=groups,range_bytes=charged,approved_read_ranges=ranges,pread_requested_bytes=requested,pread_calls=calls,mmap_bytes=0,full_record_copies=0,vignet_reads=0,raw_values_modified=False,raw_measurements_exported='server_only_sample_raw_%02d.csv'%idx)
    dump('sample_%02d.json'%idx,result)
    print('SAMPLE',idx,os.path.basename(p),'rows',rows,'ranges',charged,'requested',requested,'PSF_zero',aggregate['FLUX_PSF']['zero'],'MAG99',aggregate['MAG_PSF']['eq99'],'AUTO_negative',aggregate['FLUX_AUTO']['negative'],'RA',aggregate['X_WORLD']['min'],aggregate['X_WORLD']['max'],'DEC',aggregate['Y_WORLD']['min'],aggregate['Y_WORLD']['max'])
try:
    if MODE=='inventory': inventory(sys.argv[3:])
    elif MODE=='text': texts(sys.argv[3:])
    elif MODE=='headers': headers()
    elif MODE=='sample':
        for idx in map(int,sys.argv[3:]): sample(idx)
    else: raise ValueError('unknown mode')
    status='OK'
except BaseException as exc:
    status='FAILED'; dump('phase_%02d_error.json'%SEQ,dict(type=type(exc).__name__,error=str(exc))); raise
finally:
    r=resource.getrusage(resource.RUSAGE_SELF); elapsed=time.monotonic()-START
    cpu=r.ru_utime+r.ru_stime; ST['compute_cpu']+=cpu; ST['compute_wall']+=elapsed
    # State snapshots are append-only; the launcher chooses the latest snapshot on the next invocation.
    dump('state_%02d.json'%SEQ,ST)
    dump('phase_%02d_resource.json'%SEQ,dict(status=locals().get('status','UNKNOWN'),cpu_seconds=cpu,wall_seconds=elapsed,peak_rss_kib=r.ru_maxrss,io_before=IOSTART,io_after=io(),limits={'AS':resource.getrlimit(resource.RLIMIT_AS),'CPU':resource.getrlimit(resource.RLIMIT_CPU)},mmap_bytes=0))
    print('PHASE',SEQ,locals().get('status','UNKNOWN'),'CPU',cpu,'wall',elapsed,'RSS_KiB',r.ru_maxrss,'state',json.dumps(ST,sort_keys=True))
