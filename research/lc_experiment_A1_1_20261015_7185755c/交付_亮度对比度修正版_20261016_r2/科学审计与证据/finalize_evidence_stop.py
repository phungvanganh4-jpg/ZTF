"""Finalize A1.1 evidence-based stopping condition; no statistical calibration.
All raw measurements remain in the new server directory. No image/science export.
"""
import json,pathlib,time,resource
R=pathlib.Path(__file__).resolve().parent
assert str(R)=='REDACTED_LOCAL_PATH/ztf_lc_A1_1_20261015_7185755c'
t0,c0=time.monotonic(),time.process_time();cache=0
def load(name):
 global cache
 p=R/name;cache+=p.stat().st_size;assert cache<2*1024*1024
 return json.loads(p.read_text())
def save(name,value):
 raw=json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False).encode()
 assert len(raw)+sum(p.stat().st_size for p in R.iterdir() if p.is_file())<8*1024*1024
 with (R/name).open('xb') as f:f.write(raw)
b=load('B_SUPPORT_SUMMARY.json');support=load('RESAMPLE_AND_SUPPORT_CHECK.json')
assert b['empty_resample_directories']==21 and b['unreadable_resample_directories']==0
assert b['directory_limit_stops']==0 and b['coadd_with_input_history']==0 and b['coadd_with_small_runtime_records']==0
assert all(r['provenance_key_names']==['ORIGIN'] for r in support['coadd_provenance_availability'])
pilot=load('ASSEMBLY_ORIGINAL_233_SERVER_ONLY.json');qual=load('OBJECT_QUALIFICATION_STAGE_A.json')
slots=pilot['measurements'];assert len(slots)==420 and sum('raw' in r for r in slots)==233
reason='OLD_PRODUCT_INPUT_TIME_SUPPORT_NOT_RECOVERED_IN_BOUNDED_SCOPE'
decisions=[]
for r in slots:
 d={'source_id':r['legacy_source_id'],'var':r['epoch_var'],'original_record':r,
    'opportunity':'UNKNOWN','physical_identity':'NOT_EVALUATED','parent_product_binding':'UNCERTIFIED',
    'actual_input_support':'UNCERTIFIED','calibration':'NOT_RUN','error_bounds':'NOT_EVALUATED','method_decisions':{}}
 for method in ['AUTO','PSF']:
  masked='raw' in r and r['method_masks'][method]['excluded']
  d['method_decisions'][method]={'science_eligible':False,'evaluation_state':'FAIL' if masked else 'UNCERTIFIED',
   'raw_mag_mask':r.get('method_masks',{}).get(method),'reasons':([r['status']] if 'raw' not in r else r['method_masks'][method]['reasons'])+[reason]}
 decisions.append(d)
for q in qual:
 countfail=q['original_match_count']<10
 q.update(L1_AUTO=False,P12_AUTO=False,L1_PSF=False,P12_PSF=False,
          G_AUTO=0,G_PSF=0,coverage_lower_AUTO=0,coverage_lower_PSF=0,window_support_count=0,
          evaluation_state='FAIL' if countfail else 'UNCERTIFIED',
          evaluation_scope='Decisive count prerequisite or shared product-support evidence gate; not a numerical calibration experiment.',
          reasons=(['MATCH_COUNT_UPPER_BOUND_LT10'] if countfail else [])+[reason,'HUMAN_IDENTITY_NOT_EVALUATED','CALIBRATION_NOT_RUN'],
          source_version_disposition='OLD233_APPLICATION_STOPPED_BY_A1_1_SECTION7',
          error_qualification='NOT_EVALUATED',calibration_cell=None)
save('OBJECT_QUALIFICATION.json',qual)
save('WINDOW_MEASUREMENT_DECISIONS_SERVER_ONLY.json',{'scope':'fixed20x21, original233 values retained, scientific eligibility stopped on evidence prerequisite','slots':decisions})
save('CELL_CALIBRATION.json',{'status':'NOT_RUN_EVIDENCE_STOP','cells':[],'candidate_extraction_records':0,'reason':reason})
save('CALIBRATION_DEPENDENCE.json',{'status':'NOT_RUN','C_z':None,'C_f':None,'VERIFIED_FULL_COVARIANCE':False,'target_random_error_bounds':None,'systematic_bias_bounds':None,'reason':reason})
(R/'LIGHTCURVES').mkdir()
(R/'LIGHTCURVES'/'NOT_GENERATED.txt').write_text('No numerical calibration was performed. No verified temporal axis is available. No approved or fabricated lightcurve figure has been generated. Raw233 rows remain in the server-only assembly.\n')
summary={'status':'EVIDENCE_STOP_OLD233_NOT_CERTIFIABLE_WITHIN_BOUNDED_SCOPE','access_status':'IAB_FILE_AND_TERMINAL_LIVE',
 'fixed_sources':20,'slots':420,'original_measurements':233,'count_FAIL_sources':[8,9],
 'evidence_UNCERTIFIED_sources':[q['source_id'] for q in qual if q['evaluation_state']=='UNCERTIFIED'],
 'decisive_prerequisite_evaluated_denominator':20,'full_numerical_experiment_evaluated_denominator':0,
 'N_L1_AUTO':None,'N_P12_AUTO':None,'N_L1_PSF':None,'N_P12_PSF':None,
 'currently_certified_AUTO_from_completed_evidence_gate':0,'currently_certified_PSF_from_completed_evidence_gate':0,
 'numerical_calibration':'NOT_RUN','calibrator_extraction_records':0,'p3_status':'DISABLED','p3':None,'Fvar_status':'DISABLED','Fvar':None,
 'new_real_cutouts':0,'new_image_pixels_read':0,'H':'UNKNOWN','science_transfer':False,
 'training':False,'final_test_access':False,'old_checks_rerun':False,'original_files_written':False,
 'per_source_mag_counts':[{'source_id':q['source_id'],'matches':q['original_match_count'],'AUTO':q['mag_pass_AUTO'],'PSF':q['mag_pass_PSF']} for q in qual],
 'body_clause':'LC-PILOT-A1.1 sections 6B and 7; finite old-version evidence denial, not numerical failure or zero physically usable population',
 'possible_next_request':'Separately authorized reproducible local 21-window instance for source18, fallback19/14 only if identity requires; do not automatically rebuild.',
 'read_bytes_upper_including_reserved_ad_hoc_cache':b['old_plus_new_read_upper_including_this_cache']+8388608+cache,
 'ad_hoc_cache_reserved_bytes':8388608,'this_finalizer_cache_bytes':cache,
 'reserved_cpu_upper_seconds':580,'reserved_controlled_wall_upper_seconds':1025,
 'CPU_limit_seconds':900,'controlled_wall_limit_seconds':1200,
 'cpu_seconds':time.process_time()-c0,'wall_seconds':time.monotonic()-t0,'maxrss_KiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
assert summary['read_bytes_upper_including_reserved_ad_hoc_cache']<33554432
summary['new_directory_output_bytes_before_receipt']=sum(p.stat().st_size for p in R.rglob('*') if p.is_file())
assert 3538772+summary['new_directory_output_bytes_before_receipt']+65536<33554432
save('RESULT_SERVER_SUMMARY.json',summary)
print('A1.1 EVIDENCE STOP: 20 prerequisites reviewed; 2 count FAIL, 18 UNCERTIFIED. Numerical experiment counts null, calibration NOT_RUN. No training or scientific transfer.')
print('READ_UPPER',summary['read_bytes_upper_including_reserved_ad_hoc_cache'],'NEW_OUTPUT_BEFORE_RECEIPT',summary['new_directory_output_bytes_before_receipt'])
