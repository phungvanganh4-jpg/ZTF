"""Bounded continuation of A1.1 B; reads only new evidence and existing resample listings.
No pixels, catalogue rows, calibration stars, hashes of originals, or scientific transfers.
"""
import json,os,pathlib,time,resource
R=pathlib.Path(__file__).resolve().parent
assert str(R)=='REDACTED_LOCAL_PATH/ztf_lc_A1_1_20261015_7185755c'
B=pathlib.Path('REDACTED_LOCAL_PATH/egs47/AGN-curve/workspace_ccdid-1/r_resample')
t0,c0=time.monotonic(),time.process_time()
cache_bytes=0
def load(name):
 global cache_bytes
 p=R/name;size=p.stat().st_size
 assert size+cache_bytes<2*1024*1024
 cache_bytes+=size
 return json.loads(p.read_text())
def save(name,value):
 raw=json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False).encode()
 assert len(raw)+sum(p.stat().st_size for p in R.iterdir() if p.is_file())<8*1024*1024
 with (R/name).open('xb') as f:f.write(raw)
product=load('PARENT_PRODUCT_EVIDENCE_SERVER_ONLY.json')
receipt=load('STAGE_A_B_RECEIPT.json')
resamples=[]
for v in range(21):
 p=B/('resample_'+str(v));r={'var':v,'path':str(p),'entries':[],'status':'LISTED'}
 try:
  with os.scandir(str(p)) as iterator:
   for e in iterator:
    if e.name.startswith('.'):continue
    if len(r['entries'])>=80:r['status']='ENTRY_LIMIT_STOP';break
    st=e.stat(follow_symlinks=False)
    r['entries'].append({'name':e.name,'bytes':st.st_size,'is_file':e.is_file(follow_symlinks=False)})
 except OSError as exc:r.update(status='UNREADABLE',error=str(exc))
 resamples.append(r)
heads=[]
for p in product:
 cards=p['image_header'].get('cards',[])
 keys=[c[:8].strip() for c in cards if c[8:10]=='= ']
 # Report only provenance availability; do not export new flux, WCS or pixel values.
 binding_keys=[k for k in keys if any(s in k for s in ['INPUT','ORIG','MEMBER','CHECK','HASH'])]
 histories=[c for c in cards if c.startswith('HISTORY')]
 input_history=[c for c in histories if any(s in c.lower() for s in ['ztf_','input','member','exposure'])]
 small=[e['name'] for e in p['directory']['entries'] if e['name'].endswith(('.xml','.log','.txt','.json'))]
 heads.append({'var':p['var'],'coadd_header_status':p['image_header']['status'],'weight_header_status':p['weight_header']['status'],
  'provenance_key_names':binding_keys,'input_history_count':len(input_history),'small_runtime_record_names':small,
  'history_is_only_scamp':bool(histories) and all('SCAMP' in c or 'AstrOmatic' in c for c in histories)})
save('RESAMPLE_AND_SUPPORT_CHECK.json',{'resample_directories':resamples,'coadd_provenance_availability':heads,
 'interpretation':'Availability evidence only; same filename, software version, date or WEIGHTED do not prove actual input support or variance semantics.'})
summary={'status':'BOUNDED_B_EVIDENCE_REVIEW_REQUIRED','resample_directories':21,
 'empty_resample_directories':sum(x['status']=='LISTED' and not x['entries'] for x in resamples),
 'nonempty_resample_directories':sum(bool(x['entries']) for x in resamples),
 'directory_limit_stops':sum(x['status']=='ENTRY_LIMIT_STOP' for x in resamples),
 'unreadable_resample_directories':sum(x['status']=='UNREADABLE' for x in resamples),
 'coadd_headers_read':sum(x['coadd_header_status']=='HEADER_READ' for x in heads),
 'weight_headers_read':sum(x['weight_header_status']=='HEADER_READ' for x in heads),
 'coadd_with_binding_named_keywords':sum(bool(x['provenance_key_names']) for x in heads),
 'coadd_with_input_history':sum(x['input_history_count']>0 for x in heads),
 'coadd_with_small_runtime_records':sum(bool(x['small_runtime_record_names']) for x in heads),
 'reused_new_evidence_bytes':cache_bytes,'old_plus_new_read_upper_including_this_cache':receipt['old_plus_new_read_bytes']+cache_bytes,
 'cpu_seconds':time.process_time()-c0,'wall_seconds':time.monotonic()-t0,'maxrss_KiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
 'calibration':'NOT_RUN','science_transfer':False,'H':'UNKNOWN'}
save('B_SUPPORT_SUMMARY.json',summary)
print(json.dumps(summary),flush=True)
