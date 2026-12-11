"""Synthetic-only tests of the exact audit reader functions; no science files."""
import ast, os, pathlib, struct, math, re, json, csv, types
BASE=pathlib.Path(__file__).resolve().parent
tree=ast.parse((BASE/'audit.py').read_text(encoding='utf-8'))
scope={'os':os,'struct':struct,'math':math,'re':re,'csv':csv}
for node in tree.body:
    if isinstance(node,ast.FunctionDef) and node.name in ('val','merge_ranges','header','sample'):
        exec(compile(ast.Module(body=[node],type_ignores=[]),str(BASE/'audit.py'),'exec'),scope)
assert scope['merge_ranges']([[0,200],[100,300],[299,400]])==[[0,400]]
assert scope['val']("TFORM1  = '6E      ' / example".ljust(80))=='6E'
folder=BASE/'synthetic_test'; folder.mkdir(exist_ok=False)
os.chdir(folder)
def card(k,v):
    value=("'%s'"%v) if isinstance(v,str) else ('T' if v is True else 'F' if v is False else str(v))
    return (k.ljust(8)+'= '+value).ljust(80)
def hdr(items):
    b=(''.join(card(k,v) for k,v in items)+'END'.ljust(80)).encode('ascii')
    return b+b' '*((-len(b))%2880)
cols=[('FLUX_PSF','E'),('MAG_PSF','E'),('FLUX_AUTO','E'),('X_WORLD','D'),('Y_WORLD','D'),('VIGNET','4E'),('ERRTHETAWIN_IMAGE','E'),('FLAGS','I')]
width=50
primary=hdr([('SIMPLE',True),('BITPIX',8),('NAXIS',0),('EXTEND',True)])
items=[('XTENSION','BINTABLE'),('BITPIX',8),('NAXIS',2),('NAXIS1',width),('NAXIS2',1000),('PCOUNT',0),('GCOUNT',1),('TFIELDS',len(cols)),('EXTNAME','OBJECTS')]
for i,(n,f) in enumerate(cols,1): items.extend([('TTYPE'+str(i),n),('TFORM'+str(i),f)])
extension=hdr(items)
data=b''.join(struct.pack('>fffdd4ffh',0.,99.,-float(i),359.9,1.5,11.,12.,13.,14.,-15.,17) for i in range(1000))
p=folder/'fixture.fits'; p.write_bytes(primary+extension+data+b'\0'*((-len(data))%2880))
handles={}; requests=[]
def signature():
    s=p.stat(); return dict(size=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)
def ro(path):
    f=open(path,'rb'); handles[f.fileno()]=f; return f.fileno(),signature()
def pread(fd,n,off):
    requests.append((off,n)); f=handles[fd]; f.seek(off); return f.read(n)
def closecheck(path,fd,before):
    handles.pop(fd).close(); assert before==signature(); return dict(before=before,after=signature(),unchanged=True)
def close(fd): handles.pop(fd).close()
outputs={}
scope.update(os=types.SimpleNamespace(path=os.path,pread=pread,close=close),ro=ro,closecheck=closecheck,dump=lambda n,o:outputs.update({n:o}))
h=scope['header'](str(p)); assert h['hdus'][1]['header']['NAXIS1']==50
scope.update(load=lambda name:h,ST=dict(sample_files=0,sample_rows=0,range_bytes=0))
requests.clear(); scope['sample'](0); result=outputs['sample_00.json']
assert result['rows']==600 and result['windows']==[[0,200],[400,600],[800,1000]]
assert result['aggregate']['MAG_PSF']['eq99']==600
assert result['aggregate']['FLUX_AUTO']['negative']==599
assert result['aggregate']['ERRTHETAWIN_IMAGE']['negative']==600
assert result['aggregate']['FLAGS']['frequencies']=={'17':600}
base=h['hdus'][1]['data_offset']
for off,n in requests:
    within=(off-base)%width
    assert within+n<=28 or within>=44, (off,n,'VIGNET OVERLAP')
assert result['pread_requested_bytes']==600*(50-16)
with open('sample_raw_00.csv',newline='') as f:
    raw=list(csv.DictReader(f))
assert len(raw)==600 and raw[-1]['source_row']=='999' and raw[0]['ERRTHETAWIN_IMAGE']=='-15.0'
(folder/'TEST_RESULT.json').write_text(json.dumps(dict(status='PASS',synthetic_rows=1000,selected_rows=600,tests=['FITS header parsing','disjoint windows','exact numeric decoding','negative angles preserved','99 preserved','no VIGNET request','full-row/page budget','raw CSV provenance']),indent=2))
print('PASS: synthetic FITS header, 600 rows, exact values, VIGNET exclusion, budget ranges, raw provenance')
