import pathlib,sys,pandas as pd,numpy as np
sys.path.insert(0,str(pathlib.Path('dataset_v2/_deps').resolve()))
from astropy_healpix import HEALPix
import astropy.units as u
p=pathlib.Path('dataset_v2/work/acquisition');d=pd.read_csv('dataset_v1/objects.csv',dtype={'primary_ztf_oid':str}); have=set(pd.read_csv('dataset_v1/lightcurve_subset/objects.csv').object_id);d=d[~d.object_id.isin(have)].copy();parts=pd.read_csv(p/'ztf_dr24_lc-hats__partition_info.csv');d['norder']=-1;d['npix']=-1
for order,g in parts.groupby('Norder'):
 pix=HEALPix(nside=2**int(order),order='nested').lonlat_to_healpix(d.ra_deg.to_numpy()*u.deg,d.dec_deg.to_numpy()*u.deg);m=np.isin(pix,g.Npix);d.loc[m,'norder']=order;d.loc[m,'npix']=pix[m]
d.to_csv(p/'old_missing_hats_plan.csv',index=False);g=d.groupby(['norder','npix']).size().sort_values(ascending=False);print('old missing',len(d),'partitions',len(g),'top',g.head(20).to_dict())
