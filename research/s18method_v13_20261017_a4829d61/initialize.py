import os,json,time,resource,sys,shutil
from pathlib import Path
P=Path(__file__).resolve().parent
B=Path('REDACTED_LOCAL_PATH/ztf_s18cal_v12_resume_20261016_c63f8b2e')
for d in ['state','logs','products','models','config','cache','tmp','baseline']:(P/d).mkdir(exist_ok=True)
for key,d in [('TMPDIR','tmp'),('MPLCONFIGDIR','config'),('XDG_CONFIG_HOME','config'),('XDG_CACHE_HOME','cache')]:os.environ[key]=str(P/d)
for k in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:os.environ[k]='1'
os.environ['PYTHONDONTWRITEBYTECODE']='1'
files=['CONTROL_SELECTION.json','CONTROL_MEASUREMENTS.csv','SOURCE18_CALIBRATED.csv','WINDOW_CALIBRATION.csv','WINDOW_CALIBRATION.json','SEEING_TIME.csv','ASTROMETRY.csv','TIME_EVIDENCE.json']
for f in files:
 if not (P/'baseline'/f).exists():shutil.copyfile(B/'products'/f,P/'baseline'/f)
manifest=[]
for v in range(21):
 s=json.load((B/'state'/('window_%02d_s2049.json'%v)).open());key='v%02d_s2049'%v;name=s['name']
 paths={k:str(B/d/(nm+ext)) for k,d,nm,ext in [('image','inputs',key,'.fits'),('weight','inputs',key,'.weight.fits'),('background','catalogs',name,'.back.fits'),('segmentation','catalogs',name,'.seg.fits')]}
 manifest.append({'window':v,'state':str(B/'state'/('window_%02d_s2049.json'%v)),'paths':paths,'readable':{k:os.access(p,os.R_OK) for k,p in paths.items()},'name':name,'seeing_status':s['seeing']['status']})
(P/'state/INPUT_MANIFEST.json').write_text(json.dumps(manifest,indent=2))
ledger={'task':'S18-METHOD-v1.3','start_unix':time.time(),'historical_original_pixel_bytes':1210786783,'new_original_pixel_bytes':0,'cumulative_original_limit':2147483648,'new_original_limit':268435456,'new_cpu_limit_s':7200,'wall_limit_s':10800,'rss_limit_bytes':2147483648,'new_cpu_used_s':0,'new_peak_rss_bytes':0,'H':'UNKNOWN','result_download_bytes':0,'prior_compact_confirmed_subset_bytes':3491464,'prior_subset_is_not_total':True,'server_rlimit_cpu':resource.getrlimit(resource.RLIMIT_CPU),'server_rlimit_as':resource.getrlimit(resource.RLIMIT_AS),'single_science_process':True}
lp=P/'state/RESOURCE_LEDGER.json'
if not lp.exists():lp.write_text(json.dumps(ledger,indent=2))
import numpy,scipy,astropy,matplotlib
print('INPUTS',len(manifest),'CACHED',sum(all(x['readable'].values()) for x in manifest),'SELECTION',len(json.load((P/'baseline/CONTROL_SELECTION.json').open())['controls']))
print('VERSIONS',sys.version.split()[0],numpy.__version__,scipy.__version__,astropy.__version__,matplotlib.__version__)
print('LIMITS',ledger['server_rlimit_cpu'],ledger['server_rlimit_as'],'NEW_DIR',str(P))
