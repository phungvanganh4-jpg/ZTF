import ast,csv,io,json,os,pathlib,resource,struct,time,zipfile
ROOT=pathlib.Path(__file__).resolve().parent
assert str(ROOT)=='REDACTED_LOCAL_PATH/ztf_data_bridge_20261015_f676d761'
CAP=33554432
t0,c0=time.monotonic(),time.process_time()
total=json.loads((ROOT/"PILOT_SUMMARY.json").read_text())["source_bytes_cumulative"]
records=[]
class Counted(io.RawIOBase):
    def __init__(self,p): self.f=open(str(p),'rb',buffering=0);self.n=0
    def read(self,n=-1):
        global total
        if n<0:n=os.fstat(self.f.fileno()).st_size-self.f.tell()
        assert n>=0 and total+n<=CAP,'SOURCE_READ_CAP'
        b=self.f.read(n);total+=len(b);self.n+=len(b);return b
    def seek(self,*a):return self.f.seek(*a)
    def tell(self):return self.f.tell()
    def seekable(self):return True
    def readable(self):return True
    def close(self):self.f.close();super().close()
for task in json.loads((ROOT/'header_link_paths.json').read_text()):
    p=pathlib.Path(task['path']);r=dict(task);records.append(r)
    assert str(p).startswith('REDACTED_LOCAL_PATH/egs47') or str(p)=='REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY/text_evidence_07.json'
    try:
        s=p.stat();r['stat']=dict(size=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino)
        mode=task['mode']
        if mode=='stat_pair':
            other=pathlib.Path(task['other_path']);ss=other.stat()
            r['other_stat']=dict(size=ss.st_size,mtime_ns=ss.st_mtime_ns,inode=ss.st_ino,device=ss.st_dev)
            r['samefile']=os.path.samefile(str(p),str(other));r['source_bytes_read']=0;continue
        if mode=='directory':
            # This one known project directory only; no recursion or home scan.
            entries=[]
            with os.scandir(str(p)) as it:
                for e in it:
                    if e.name.startswith('.'):continue
                    assert len(entries)<80,'DIRECTORY_LIMIT'
                    z=e.stat(follow_symlinks=False)
                    entries.append(dict(name=e.name,path=e.path,bytes=z.st_size,is_file=e.is_file(follow_symlinks=False)))
            r['entries']=entries;continue
        f=Counted(p)
        if mode=='ldac_header':
            hdus=[]
            for hdu in range(3):
                cards=[];hdr={}
                for block in range(32):
                    raw=f.read(2880);assert len(raw)==2880
                    cc=[raw[i:i+80].decode('ascii') for i in range(0,2880,80)]
                    cards.extend(cc)
                    if any(x[:8].strip()=='END' for x in cc):break
                else:raise RuntimeError('HEADER_BLOCK_LIMIT')
                for c in cards:
                    if c[8:10]=='= ':hdr[c[:8].strip()]=c[10:30].split('/')[0].strip().strip(chr(39)).strip()
                entry=dict(hdu=hdu,cards=cards,header=hdr);hdus.append(entry)
                if hdu==0:
                    assert int(hdr['NAXIS'])==0
                elif hdr.get('EXTNAME')=='LDAC_IMHEAD':
                    length=int(hdr['NAXIS1'])*int(hdr['NAXIS2']);assert length<=131072
                    raw=f.read(length);entry['embedded_image_header_cards']=[raw[i:i+80].decode('ascii') for i in range(0,len(raw),80)]
                    f.seek(((f.tell()+2879)//2880)*2880)
                else:break
            r['headers']=hdus
        elif mode=='fits_header':
            hdus=[]
            for hdu in range(2):
                cards=[]
                for block in range(32):
                    raw=f.read(2880);assert len(raw)==2880
                    cc=[raw[i:i+80].decode('ascii') for i in range(0,2880,80)]
                    cards.extend(cc)
                    if any(x[:8].strip()=='END' for x in cc):break
                else:raise RuntimeError('HEADER_BLOCK_LIMIT')
                hdus.append(dict(hdu=hdu,cards=cards,data_offset=f.tell()))
                # Primary must be empty before reaching catalogue extension.
                if hdu==0:
                    naxis=[x for x in cards if x.startswith('NAXIS   =')]
                    assert naxis and int(naxis[0][10:30])==0
            r['headers']=hdus
        elif mode=='npz_schema':
            # ZIP directory and NPY headers only; no array data is requested.
            with zipfile.ZipFile(f) as z:
                info=[]
                for member in z.infolist():
                    assert len(info)<100
                    a=dict(name=member.filename,compressed_bytes=member.compress_size,uncompressed_bytes=member.file_size,compression=member.compress_type)
                    if member.filename.endswith('.npy'):
                        with z.open(member) as q:
                            magic=q.read(8);assert magic[:6]==b'\x93NUMPY'
                            width=2 if magic[6]==1 else 4
                            n=int.from_bytes(q.read(width),'little');assert n<=16384
                            h=q.read(n).decode('latin1');a['npy_header']=ast.literal_eval(h)
                    info.append(a)
                r['members']=info
        else:
            if mode=='source_schema20':
                chunks=[]
                # Unbuffered exact lines; never read example row 21.
                for _ in range(21):
                    line=bytearray()
                    while len(line)<32768:
                        b=f.read(1)
                        if not b:break
                        line.extend(b)
                        if b==b'\n':break
                    assert len(line)<32768
                    if not line:break
                    chunks.append(bytes(line))
                raw=b''.join(chunks)
            else: raw=f.read(s.st_size)
            text=raw.decode('utf-8-sig')
            if mode=='csv_metadata':
                rows=list(csv.DictReader(io.StringIO(text)))
                r.update(headers=list(rows[0]) if rows else [],row_count=len(rows),example_rows=rows[:3])
                cache='metadata_'+str(len(records))+'.txt';(ROOT/cache).write_bytes(raw);r['server_cache']=cache
                if p.name=='auto_group.csv':r['rows']=rows
            else:r['text']=text
        r['source_bytes_read']=f.n;f.close()
        after=p.stat();r['unchanged_during_read']=(s.st_size,s.st_mtime_ns,s.st_ino)==(after.st_size,after.st_mtime_ns,after.st_ino)
        assert r['unchanged_during_read']
    except Exception as e:r['error']=type(e).__name__+': '+str(e)
out=dict(records=records,source_bytes_cumulative=total,cpu_seconds=time.process_time()-c0,wall_seconds=time.monotonic()-t0,maxrss_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
payload=json.dumps(out,ensure_ascii=False,indent=2).encode()
assert len(payload)+sum(x.stat().st_size for x in ROOT.iterdir() if x.is_file())<CAP
(ROOT/'HEADER_LINK_EVIDENCE.json').write_bytes(payload)
print(json.dumps({k:v for k,v in out.items() if k!='records'}),flush=True)
