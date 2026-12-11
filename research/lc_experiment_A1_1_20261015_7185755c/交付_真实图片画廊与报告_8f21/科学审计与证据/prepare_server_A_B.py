"""PREPARED, NOT EXECUTED. A1.1 A assembly and bounded B evidence only.
Run through the authorized IAB terminal in the exact new server directory.
No old scripts are executed; no original file is written; no data transferred.
This does not perform calibration, certify identity, or create new measurements.
"""
import collections,json,os,pathlib,resource,time
ROOT=pathlib.Path(__file__).resolve().parent
assert str(ROOT)=='REDACTED_LOCAL_PATH/ztf_lc_A1_1_20261015_7185755c'
OLD=pathlib.Path('REDACTED_LOCAL_PATH/ztf_data_bridge_20261015_f676d761')
BASE=pathlib.Path('REDACTED_LOCAL_PATH/egs47/AGN-curve/workspace_ccdid-1')
START_CPU,START_WALL=time.process_time(),time.monotonic()
READ_LIMIT=8*1024*1024
OUTPUT_LIMIT=8*1024*1024
READ_BYTES=0
reads=[]
def stable(st):return st.st_size,st.st_mtime_ns,st.st_ino
def take(f,n):
 global READ_BYTES
 assert 0<=n and READ_BYTES+n<=READ_LIMIT,'READ_LIMIT_STOP'
 b=f.read(n);READ_BYTES+=len(b);return b
def small_json(p,cap):
 a=p.stat();assert a.st_size<=cap,'INPUT_SIZE_LIMIT_STOP'
 with p.open('rb') as f:raw=take(f,a.st_size)
 b=p.stat();assert stable(a)==stable(b),'SOURCE_CHANGED_STOP'
 reads.append({'path':str(p),'bytes':len(raw),'unchanged':True})
 return json.loads(raw.decode('utf-8'))
def save(name,value):
 raw=json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2).encode('utf-8')
 used=sum(p.stat().st_size for p in ROOT.iterdir() if p.is_file())
 assert used+len(raw)<=OUTPUT_LIMIT,'OUTPUT_LIMIT_STOP'
 with (ROOT/name).open('xb') as f:f.write(raw)
def header(p):
 result={'path':str(p),'status':'NOT_READ'}
 try:
  before=p.stat();result['stat']={'bytes':before.st_size,'mtime_ns':before.st_mtime_ns,'inode':before.st_ino}
  cards=[];n0=READ_BYTES
  with p.open('rb') as f:
   for _ in range(8):
    block=take(f,2880)
    assert len(block)==2880,'SHORT_HEADER_STOP'
    cc=[block[i:i+80].decode('ascii') for i in range(0,2880,80)];cards.extend(cc)
    if any(c[:8].strip()=='END' for c in cc):break
   else:raise RuntimeError('HEADER_8_BLOCK_LIMIT_STOP')
  assert stable(before)==stable(p.stat()),'SOURCE_CHANGED_STOP'
  result.update(status='HEADER_READ',cards=cards,bytes_read=READ_BYTES-n0,unchanged=True)
 except (OSError,ValueError,UnicodeError,RuntimeError) as exc:result.update(status='EVIDENCE_UNRESOLVED',error=str(exc))
 return result
def listing(p):
 result={'path':str(p),'entries':[],'status':'LISTED'}
 try:
  with os.scandir(str(p)) as it:
   for e in it:
    if e.name.startswith('.'):continue
    if len(result['entries'])>=80:
     result['status']='DIRECTORY_80_ENTRY_LIMIT_STOP';break
    st=e.stat(follow_symlinks=False)
    result['entries'].append({'name':e.name,'bytes':st.st_size,'is_file':e.is_file(follow_symlinks=False)})
 except OSError as exc:result.update(status='EVIDENCE_UNRESOLVED',error=str(exc))
 return result

# These are reused stage products, not another pass over 22 catalogues.
prior=small_json(OLD/'RUN_STATUS.json',32768)
assert prior['conservative_reserved_call_upper']['cpu_seconds']==455
assert prior['conservative_reserved_call_upper']['controlled_wall_seconds']==820
assert prior['source_read_bytes_upper']+READ_LIMIT<=prior['this_stage_limits']['read_bytes']
assert prior['output_bytes_before_this_receipt']+32768+OUTPUT_LIMIT<=prior['this_stage_limits']['output_bytes']
pilot=small_json(OLD/'PILOT_RAW_MASKED_SERVER_ONLY.json',1048576)
slots=pilot['measurements'];assert len(slots)==420
assert len({(r['legacy_source_id'],r['epoch_var']) for r in slots})==420
assert set(r['legacy_source_id'] for r in slots)==set(range(20))
assert set(r['epoch_var'] for r in slots)==set(range(21))
assert sum('raw' in r for r in slots)==233
counts={sid:sum('raw' in r for r in slots if r['legacy_source_id']==sid) for sid in range(20)}
order=[18,19,14]+[s for s in range(20) if s not in [18,19,14]]
objects=[];gallery=[]
for sid in order:
 ss=[r for r in slots if r['legacy_source_id']==sid];n=counts[sid]
 q={'source_id':sid,'canonical_id':None,'physical_identity':'NOT_EVALUATED','external_counterpart':'NOT_CHECKED','label':'UNKNOWN',
    'original_match_count':n,'opportunity_YES':0,'opportunity_NO':0,'opportunity_UNKNOWN':21,'denominator_upper':21,
    'G_AUTO':None,'G_PSF':None,'coverage_lower_AUTO':None,'coverage_lower_PSF':None,'mean_snr_AUTO':None,'mean_snr_PSF':None,
    'L1_AUTO':False if n<10 else None,'P12_AUTO':False if n<10 else None,'L1_PSF':False if n<10 else None,'P12_PSF':False if n<10 else None,
    'evaluation_state':'FAIL' if n<10 else 'NOT_EVALUATED','reasons':['MATCH_COUNT_UPPER_BOUND_LT10'] if n<10 else ['PARENT_PRODUCT_SUPPORT_PENDING','HUMAN_IDENTITY_PENDING','CALIBRATION_NOT_RUN'],
    'p1':None,'p2':None,'p3_status':'DISABLED','p3':None,'Fvar_status':'DISABLED','Fvar':None}
 for m in ['AUTO','PSF']:q['mag_pass_'+m]=sum(not r['method_masks'][m]['excluded'] for r in ss if 'raw' in r)
 objects.append(q)
 matched=sorted(r['epoch_var'] for r in ss if 'raw' in r)
 # These are index-order endpoints until real temporal support is bound.
 gallery.append({'source_id':sid,'reference_var':2,'matched_vars':matched,'earliest_actual_var':None,'latest_actual_var':None,
                 'index_order_first':matched[0],'index_order_last':matched[-1],'time_order_status':'NOT_VERIFIED','images':[]})
save('ASSEMBLY_ORIGINAL_233_SERVER_ONLY.json',pilot)
save('OBJECT_QUALIFICATION_STAGE_A.json',objects)
save('GALLERY_INDEX_SERVER_ONLY.json',gallery)

# Inspect only actual pilot windows. Coadd location is a candidate, not a binding.
products=[]
for var in range(21):
 parents=sorted(set(r['parent_original'] for r in slots if r['epoch_var']==var))
 d=BASE/'r_coadd'/('var_'+str(var))
 result={'var':var,'original_catalog_parents':parents,'candidate_coadd_directory':str(d),'binding':'NOT_ESTABLISHED','directory':listing(d)}
 result['image_header']=header(d/'ztf_coadd_WEIGHTED.fits')
 result['weight_header']=header(d/'ztf_coadd_WEIGHTED.weight.fits')
 products.append(result)
save('PARENT_PRODUCT_EVIDENCE_SERVER_ONLY.json',products)
priority_vars=sorted(set([2]+[v for sid in [18,19,14] for v in [min(r['epoch_var'] for r in slots if r['legacy_source_id']==sid and 'raw' in r),max(r['epoch_var'] for r in slots if r['legacy_source_id']==sid and 'raw' in r)]]))
resamples=[listing(BASE/'r_resample'/('var_'+str(v))) for v in priority_vars]
save('PRIORITY_RESAMPLE_INDEX_SERVER_ONLY.json',resamples)
save('STAGE_A_B_RECEIPT.json',{'status':'ASSEMBLED_AND_BOUNDED_EVIDENCE_COLLECTED_REQUIRES_REVIEW','counts':counts,
 'fixed_slots':420,'actual_measurements':233,'numerical_calibration':'NOT_RUN','new_cutouts':0,
 'new_source_bytes':READ_BYTES,'old_plus_new_read_bytes':prior['source_read_bytes_upper']+READ_BYTES,
 'inherited_reserved_cpu_seconds':455,'inherited_reserved_wall_seconds':820,
 'bootstrap_unconfirmed_reservation_cpu':5,'bootstrap_unconfirmed_reservation_wall':10,
 'this_command_reservation_cpu':45,'this_command_reservation_wall':60,
 'cpu_seconds':time.process_time()-START_CPU,'wall_seconds':time.monotonic()-START_WALL,
 'maxrss_KiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'H':'UNKNOWN',
 'science_transfer':False,'training':False,'final_test_access':False,'raw_files_written':False,'read_log':reads})
print('A1.1 STAGE A/B collected; 20 sources, 420 slots, 233 existing rows; science certification NOT_EVALUATED; no transfer; no training.')
