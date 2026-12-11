import os, sys, csv, platform, subprocess, time, resource
from queue_core import *

run=os.environ['RUN']; assert os.getcwd()==run and run.startswith('REDACTED_LOCAL_PATH/ztf_queued_20261015_')
assert sys.dont_write_bytecode
assert resource.getrlimit(resource.RLIMIT_AS)==(AS,AS)
assert all(os.environ.get(x)=='1' for x in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'))
t=snapshot()
assert sha(OLD+'/manifest.json')=='f4a01d4b143d5bc01b9343eb7f4dbd10e92eb20dbe8eaf24dbb7c22546cb9c67'
import astropy
versions=dict(python=platform.python_version(),numpy=np.__version__,astropy=astropy.__version__)
probe=[]
for name,args in [
    ('timeout',['timeout','--signal=KILL','1s','python3','-B','-c','import time; time.sleep(10)']),
    ('cpu',['timeout','--signal=KILL','5s','prlimit','--as=1073741824:1073741824','--cpu=1:1','--','python3','-B','-c','while True: pass']),
    ('limits',['timeout','--signal=KILL','5s','prlimit','--as=1073741824:1073741824','--cpu=120:120','--','python3','-B','-c','import resource; assert resource.getrlimit(resource.RLIMIT_AS)==(1073741824,1073741824); assert resource.getrlimit(resource.RLIMIT_CPU)==(120,120); print("PASS")'])]:
    st=time.monotonic(); p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=8)
    probe.append(dict(name=name,returncode=p.returncode,wall=time.monotonic()-st,output=p.stdout.decode()))
assert probe[0]['returncode'] in (-9,137,124) and probe[0]['wall']<4
assert probe[1]['returncode'] in (-9,137) and probe[1]['wall']<4
assert probe[2]['returncode']==0
files=[]; fieldsets=[]; bytes_total=0; rows_total=0
for i in range(22):
    evidence=readjson(OLD+'/header_%02d.json'%i)
    path=evidence['path']; current=sig(path)
    assert path.startswith('REDACTED_LOCAL_PATH/CCD') and current==evidence['stat']['after']
    assert len(evidence['hdus'])==2 and evidence['hdus'][0]['header']['NAXIS']==0
    hd=evidence['hdus'][1]; h=hd['header']; dt,fields,segments=schema(h)
    assert bytes_total+current['size']<=8589934592 and rows_total+h['NAXIS2']<=2000000
    bytes_total+=current['size']; rows_total+=h['NAXIS2']
    m=re.search(r'/CCD(\d+)/ccd\d+_([gr])_coadd_var_(\d+)_',path)
    entry=dict(file_id=i,path=path,stat=current,rows=h['NAXIS2'],row_width=h['NAXIS1'],data_offset=hd['data_offset'],
               raw_row_bytes=dt.itemsize,dtype=dt.descr,segments=segments,
               ccd=int(m.group(1)),band_hint=m.group(2),window_hint=m.group(3),hint_evidence='FILENAME_ONLY',
               independent_sky_domain='UNKNOWN',band_verified='UNKNOWN',time_verified='UNKNOWN',
               original_header_evidence=OLD+'/header_%02d.json'%i,header=h)
    files.append(entry)
    for field in fields:
        field.update(file_id=i,evidence=entry['original_header_evidence'],missing='NONFINITE_NUMERIC; PHYSICAL_MISSING_UNKNOWN',
                     transformation='raw identity; derived float64; nonfinite -> NaN only',physical_semantics='UNKNOWN_OR_SUPPORTED_NOT_LINKED')
    fieldsets.extend(fields)
assert len(files)<=24
rules=dict(version=VERSION,raw='bit-exact packed numeric bytes; VIGNET excluded',row_policy='retain every measurement',
           confirmed_sentinels=[],candidate_policy='flag only; preserve candidate 99 and zero in derived; do not interpret as normal physical magnitude',
           reason_bits={'1':'nonfinite','2':'magnitude_or_error_99_candidate','4':'PSF_flux_zero_candidate','8':'negative_uncertainty',
                        '16':'extreme_abs_ge_1e20','32':'CLASS_STAR_outside_0_1'},
           numeric_validity='finite only; not physical validity',physical_validity='UNKNOWN',
           flags='preserve signed integer, no magnitude/bit cut; no confirmed runtime bit semantics',
           negative_flux='retain',negative_angle='retain',zero_mag='retain separately, never add',
           CLASS_STAR='morphology score only, never truth label',training_enabled=False,
           disabled_features=['absolute_calibrated_magnitude','color','DRW','physical_tau','sky_crossmatch','object_features'])
dump('CLEANING_RULES.json',rules)
contract=dict(version=VERSION,files=files,columns_by_file=fieldsets,rules_sha256=sha('CLEANING_RULES.json'),
              formats={'raw':'packed big-endian structured records, dtype per file','derived':'row-major 48 little-endian float64',
                       'valid':'row-major 48 uint8 finite flags','reason':'row-major 48 little-endian uint16 bitmask'},
              row_numbering='zero-based original HDU1 row; implicit contiguous ordering, no drops',
              measurement_identity='exact source path | HDU1 | zero-based original row',canonical_source_id='UNKNOWN',
              labels={'state':'UNLABELED','AGN':'UNKNOWN authoritative definition/source/version','SF':'UNKNOWN definition; absence is not SF',
                      'Var':'UNKNOWN definition; potentially overlaps AGN','trusted_label_count':'UNKNOWN','conflicts':'UNKNOWN'},
              coordinates={'unit':'deg as header','axes_frame':'UNKNOWN','epoch':'UNKNOWN','EQUINOX_not_epoch':True},
              photometry={'aperture_assignment':'UNKNOWN','zero_point_application':'UNKNOWN','AB_Vega':'UNKNOWN'},
              time={'timescale':'UNKNOWN','membership':'UNKNOWN','filename_window_is_not_epoch':True},
              split_eligibility=False,final_test_access=False)
dump('DATA_CONTRACT.json',contract)
with open('SELECTED_INPUTS.csv','x',newline='') as f:
    keys=['file_id','path','rows','row_width','raw_row_bytes','ccd','band_hint','window_hint','hint_evidence','independent_sky_domain']
    w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore'); w.writeheader(); w.writerows(files)
expected=sum(x['rows']*(x['raw_row_bytes']+48*11) for x in files)
diskcheck(run,expected*2+100000000)
dump('ENVIRONMENT.json',dict(versions=versions,limit_probes=probe,quota='UNKNOWN',free_bytes=os.statvfs(run).f_bavail*os.statvfs(run).f_frsize,
                            limits=dict(AS=AS,file_cpu=120,file_wall=300,stage_cpu=1800,stage_wall=7200,output=OUTPUT_CAP),
                            bootstrap_resources=delta(t)))
dump('DRY_RUN.json',dict(status='PASS_NO_SCIENCE_OUTPUT',input_files=len(files),input_declared_bytes=bytes_total,rows=rows_total,
                         expected_numeric_output_bytes=expected,expected_payload_plus_stored_zip_bytes=expected*2,
                         output_root=run,output_names=['thin_%02d.%s'%(x['file_id'],k) for x in files for k in ['raw','derived','valid','reason']],
                         data_contract_sha256=sha('DATA_CONTRACT.json'),rules_sha256=sha('CLEANING_RULES.json')))
print('DRY_RUN',json.dumps(readjson('DRY_RUN.json')))
print('ENV',json.dumps(readjson('ENVIRONMENT.json')))
