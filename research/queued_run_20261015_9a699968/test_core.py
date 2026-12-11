"""Synthetic engineering verification only: never used as science or training."""
import os, tempfile, json
from pathlib import Path
from queue_core import *

root=Path(__file__).parent/'synthetic_verification'; root.mkdir(exist_ok=False)
for last in ['D','E']:
    h=dict(XTENSION='BINTABLE',TFIELDS=39,PCOUNT=0)
    width=0
    for i,(name,form) in enumerate(FIELDS,1):
        form=form or last; h['TTYPE'+str(i)]=name; h['TFORM'+str(i)]=form
        m=re.fullmatch(r'(\d*)([EDI])',form); width+=int(m.group(1) or 1)*{'E':4,'D':8,'I':2}[m.group(2)]
    h['NAXIS1']=width
    dt,fs,segments=schema(h); raw=np.zeros(3,dtype=dt)
    for k in dt.names: raw[k]=1
    raw['MAG_PSF']=[99,np.nan,-2]; raw['FLUX_AUTO']=[-1,0,3]; raw['FLUX_PSF']=[0,2,3]
    raw['ERRTHETAWIN_IMAGE']=[-20,1,2]; raw['FLAGS']=[0,8,255]; raw['CLASS_STAR']=[0.9,-1,1]
    blob=raw.tobytes(); packed=dt.itemsize
    fixture=root/('fixture_'+last+'.bin')
    with fixture.open('xb') as f:
        for row in range(3):
            b=blob[row*packed:(row+1)*packed]
            f.write(b[:segments[0][1]]+b'X'*4900+b[segments[0][1]:])
    # Windows lacks pread: instrument the POSIX read interface for this test only.
    requests=[]
    def test_pread(fd,n,offset):
        requests.append((offset,n)); os.lseek(fd,offset,0); return os.read(fd,n)
    real=getattr(os,'pread',None); os.pread=test_pread
    fd=os.open(str(fixture),os.O_RDONLY)
    actual=extract(fd,0,width,segments,0,3); os.close(fd)
    if real: os.pread=real
    else: del os.pread
    assert actual==blob
    for off,n in requests:
        rowoff=off%width; assert rowoff+n<=segments[0][1] or rowoff>=segments[1][0]
    derived,valid,reason=annotate(np.frombuffer(actual,dtype=dt)); ix=list(dt.names).index('MAG_PSF')
    assert derived[0,ix]==99 and reason[0,ix]&2 and valid[0,ix]==1
    assert np.isnan(derived[1,ix]) and valid[1,ix]==0
    assert derived[0,list(dt.names).index('ERRTHETAWIN_IMAGE')]==-20
    assert derived[0,list(dt.names).index('FLUX_AUTO')]==-1
    bad=dict(h); bad['TFORM30']='1PE'; rejected=False
    try: schema(bad)
    except AssertionError: rejected=True
    assert rejected
print(json.dumps(dict(status='PASS',synthetic=True,schemas=2,rows=6,tests=['bit_exact_numeric','no_VIGNET_requests','99_preserved_and_flagged','nonfinite_only_null','negative_values_preserved','varlen_rejected'])))
