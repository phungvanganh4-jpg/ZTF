import sys,pathlib,requests,pandas as pd,io,json,struct,time
sys.path.insert(0,str(pathlib.Path('dataset_v2/_deps').resolve()))
import pyarrow.parquet as pq
from astropy_healpix import HEALPix
import astropy.units as u
p=pathlib.Path('dataset_v2/work/acquisition');d=pd.read_csv('dataset_v1/objects.csv'); x=d.iloc[0]; part=pd.read_csv(p/'ztf_dr24_lc-hats__partition_info.csv')
for order,g in part.groupby('Norder'):
 pix=int(HEALPix(nside=2**int(order),order='nested').lonlat_to_healpix(x.ra_deg*u.deg,x.dec_deg*u.deg))
 hit=g[g.Npix==pix]
 if len(hit):break
r=hit.iloc[0];url=f'https://ipac-irsa-ztf.s3.amazonaws.com/ztf/enhanced/dr24/lc/hats/ztf_dr24_lc-hats/dataset/Norder={int(r.Norder)}/Dir={int(r.Dir)}/Npix={int(r.Npix)}/part0.snappy.parquet'
res=requests.get(url,headers={'Range':'bytes=-65536'},timeout=60)
(p/'footer.bin').write_bytes(res.content);print(res.status_code,len(res.content),dict(res.headers));print(url)
print(res.content[-8:]);size=int(res.headers.get('Content-Range','/0').split('/')[-1]); footer=struct.unpack('<I',res.content[-8:-4])[0]; print('size',size,'footer',footer)
class RR(io.RawIOBase):
 def __init__(self):self.pos=0
 def seekable(self):return True
 def readable(self):return True
 def tell(self):return self.pos
 def seek(self,offset,whence=0):self.pos=(offset if whence==0 else self.pos+offset if whence==1 else size+offset);return self.pos
 def read(self,n=-1):
  if n<0:n=size-self.pos
  start=self.pos;end=min(size,start+n);self.pos=end
  if start>=size-len(res.content):return res.content[start-(size-len(res.content)):end-(size-len(res.content))]
  t=time.time();q=requests.get(url,headers={'Range':f'bytes={start}-{end-1}'},timeout=120);print('RANGE',start,end,len(q.content),time.time()-t,flush=True);q.raise_for_status();return q.content
f=pq.ParquetFile(RR());print(f.schema_arrow);print('RG',f.metadata.num_row_groups)
for i in range(min(5,f.metadata.num_row_groups)):
 g=f.metadata.row_group(i); print('ROWGROUP',i,g.num_rows,g.total_byte_size)
 for j in range(g.num_columns):
  c=g.column(j);print(c.path_in_schema,c.total_compressed_size,str(c.statistics)[:250])
(p/'hats_probe.json').write_text(json.dumps({'url':url,'size':size,'footer':footer,'nrowgroups':f.metadata.num_row_groups,'schema':str(f.schema_arrow)}))

