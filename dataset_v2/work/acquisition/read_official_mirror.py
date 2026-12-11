import pathlib,sys
sys.path.insert(0,str(pathlib.Path('dataset_v2/work/acquisition').resolve()))
import hats_acquire as h
u='https://ipac-irsa-ztf.s3.amazonaws.com/ztf/enhanced/dr24/lc/hats/download-irsa-wget.sh'
p=h.R/'official_download_irsa_wget.sh';h.get(u,p,limit=1024**2);print(p.read_text()[:5000])
