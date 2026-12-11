import requests,pathlib
base='https://ipac-irsa-ztf.s3.amazonaws.com/'
prefix='ztf/enhanced/dr24/lc/hats/ztf_dr24_lc-hats/dataset/Norder=5/Dir=0/'
r=requests.get(base,params={'list-type':'2','prefix':prefix,'max-keys':'10'},timeout=60);pathlib.Path('dataset_v2/work/acquisition/list.xml').write_bytes(r.content);print(r.status_code,r.text[:12000])
