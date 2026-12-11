import pathlib,sys,json,time
sys.path.insert(0,str(pathlib.Path('dataset_v2/work/acquisition').resolve()))
import hats_acquire as h
f=h.CACHE/'ranges/o5_p5590/metadata_0.json';meta=json.loads(f.read_text());size=meta['size']
u=meta['url'].replace('https://ipac-irsa-ztf.s3.amazonaws.com/ztf/enhanced/dr24/lc/hats/','https://irsa.ipac.caltech.edu/data/download/parquet/ztf/dr24/lc/hats/')
p=h.R/'mirror_footer.bin';t=time.time();h.get(u,p,size-65536,size);original=f.parent/'file0'/f'range_{size-65536}_{size}.bin';print('footer',time.time()-t,'same',p.read_bytes()==original.read_bytes())
a=size-8388608-65536;b=size-65536;d=f.parent/'file0'/f'range_{a}_{b}.bin';t=time.time();h.get(u,d,a,b);print('new8MB',time.time()-t,'size',d.stat().st_size)
