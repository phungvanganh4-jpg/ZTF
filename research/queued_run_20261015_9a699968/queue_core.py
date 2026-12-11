"""Bounded fixed-width FITS numeric extraction; Python 3.6 / NumPy 1.19.
No network, image reads, package installs, scientific labels, or model fitting.
"""
import os, json, hashlib, re, stat, time
try:
    import resource
except ImportError:
    resource = None  # Windows synthetic tests do not call POSIX resource helpers.
import numpy as np

VERSION = 'queued-thin-1.0'
AS = 1073741824
OUTPUT_CAP = 4294967296
RESERVE = 10737418240
OLD = 'REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY'
FIELDS = [('X_IMAGE','E'),('Y_IMAGE','E'),('XWIN_IMAGE','D'),('YWIN_IMAGE','D'),
          ('X_WORLD','D'),('Y_WORLD','D'),('XWIN_WORLD','D'),('YWIN_WORLD','D'),
          ('FLUX_AUTO','E'),('FLUXERR_AUTO','E'),('FLUX_PSF','E'),('FLUXERR_PSF','E'),
          ('MAG_APER','6E'),('MAGERR_APER','6E'),('MAG_AUTO','E'),('MAGERR_AUTO','E'),
          ('MAG_PSF','E'),('MAGERR_PSF','E'),('MAG_BEST','E'),('BACKGROUND','E'),
          ('FWHM_IMAGE','E'),('FLAGS','I'),('ELONGATION','E'),('FLUX_RADIUS','E'),
          ('ERRAWIN_IMAGE','E'),('ERRBWIN_IMAGE','E'),('ERRTHETAWIN_IMAGE','E'),
          ('FLAGS_WEIGHT','I'),('SNR_WIN','E'),('VIGNET','1225E')]
FIELDS += [('CLASS_STAR','E')] + [('zero_mag_'+str(i),'D') for i in range(6)]
FIELDS += [('zero_mag_auto',None),('zero_mag_psf',None)]

def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1048576),b''): h.update(b)
    return h.hexdigest()

def dump(path,obj):
    with open(path,'x',encoding='utf-8') as f:
        json.dump(obj,f,indent=2,sort_keys=True,allow_nan=False); f.write('\n')

def readjson(path):
    with open(path,encoding='utf-8') as f: return json.load(f)

def sig(path):
    p=os.path.abspath(path); cur='/'
    for part in p.strip('/').split('/'):
        cur=os.path.join(cur,part)
        assert not os.path.islink(cur),'SYMLINK_REJECTED'
    s=os.stat(p); assert stat.S_ISREG(s.st_mode)
    return dict(size=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)

def diskcheck(run,additional=0):
    size=sum(os.stat(os.path.join(p,n)).st_size for p,ds,fs in os.walk(run) for n in fs)
    assert size+additional <= OUTPUT_CAP, 'OUTPUT_4GIB_CAP'
    v=os.statvfs(run)
    assert v.f_bavail*v.f_frsize-additional >= RESERVE,'FREE_SPACE_RESERVE'
    return size

def schema(h):
    assert h['XTENSION']=='BINTABLE' and h['TFIELDS']==39 and h.get('PCOUNT',0)==0
    assert not h.get('ZTABLE',False)
    off=0; names=[]; formats=[]; fields=[]; vign=None
    for i,(name,expected) in enumerate(FIELDS,1):
        assert h['TTYPE'+str(i)]==name,'UNEXPECTED_COLUMN'
        form=h['TFORM'+str(i)].strip(); m=re.fullmatch(r'(\d*)([EDI])',form)
        assert m,'VARIABLE_OR_UNSUPPORTED_TYPE'
        count=int(m.group(1) or 1); code=m.group(2)
        if expected: assert form in (expected,'1'+expected) if len(expected)==1 else form==expected
        else: assert form in ('D','E','1D','1E')
        assert not any(k+str(i) in h for k in ('TSCAL','TZERO','TNULL'))
        size={'E':4,'D':8,'I':2}[code]*count
        if name=='VIGNET': vign=(off,off+size)
        else:
            for j in range(count):
                key=name if count==1 else name+'_'+str(j)
                names.append(key); formats.append({'E':'>f4','D':'>f8','I':'>i2'}[code])
                fields.append(dict(name=key,source_column=name,array_index=j if count>1 else None,
                                   tform=form,unit=h.get('TUNIT'+str(i),'UNKNOWN'),source_column_index=i))
        off+=size
    assert off==h['NAXIS1'] and len(names)==48 and vign
    dtype=np.dtype(list(zip(names,formats)))
    assert dtype.itemsize==off-4900
    return dtype,fields,[(0,vign[0]),(vign[1],off)]

def extract(fd,base,width,segments,start,count):
    data=bytearray()
    for row in range(start,start+count):
        for a,b in segments:
            x=os.pread(fd,b-a,base+row*width+a)
            assert len(x)==b-a,'SHORT_SOURCE_READ'
            data.extend(x)
    return bytes(data)

def annotate(raw):
    names=raw.dtype.names
    derived=np.column_stack([raw[k] for k in names]).astype('<f8')
    valid=np.isfinite(derived).astype('u1')
    reason=np.zeros(derived.shape,dtype='<u2')
    reason[valid==0] |= 1
    # Unconfirmed sentinels are retained in derived values, with explicit flags.
    for j,k in enumerate(names):
        x=derived[:,j]
        if k.startswith('MAG'): reason[x==99,j] |= 2
        if k=='FLUX_PSF': reason[x==0,j] |= 4
        if k.startswith(('MAGERR','FLUXERR')): reason[x<0,j] |= 8
        reason[np.isfinite(x)&(np.abs(x)>=1e20),j] |= 16
        if k=='CLASS_STAR': reason[(x<0)|(x>1),j] |= 32
    derived[valid==0]=np.nan
    return derived,valid,reason

def proc_io():
    try:
        with open('/proc/self/io') as f: return {k:int(v) for k,v in (x.split(':') for x in f)}
    except OSError: return None

def snapshot():
    r=resource.getrusage(resource.RUSAGE_SELF)
    return dict(cpu=r.ru_utime+r.ru_stime,wall=time.monotonic(),rss_kib=r.ru_maxrss,io=proc_io())

def delta(a):
    b=snapshot()
    return dict(cpu_seconds=b['cpu']-a['cpu'],wall_seconds=b['wall']-a['wall'],peak_rss_kib=b['rss_kib'],
                process_io_delta={k:b['io'][k]-a['io'][k] for k in b['io']} if a['io'] and b['io'] else None)
