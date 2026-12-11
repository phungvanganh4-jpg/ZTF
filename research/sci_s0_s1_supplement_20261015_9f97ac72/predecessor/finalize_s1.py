"""Derive evidence statements from this run's cached metadata only; no source re-read."""
import csv,hashlib,io,json,os,resource,shutil,sys,time
from pathlib import Path

def main():
    start=time.monotonic();cpu=time.process_time()
    out=Path(sys.argv[1]).resolve()
    assert str(out).startswith('REDACTED_LOCAL_PATH/ztf_sci_s0s1_20261015_')
    assert shutil.disk_usage(str(out)).free>=10737418240
    assert not (out/'SERVER_FREEZE.json').exists()
    def write(name,x):
        data=json.dumps(x,ensure_ascii=False,indent=2).encode('utf-8')
        assert sum(p.stat().st_size for p in out.iterdir() if p.is_file())+len(data)<16777216
        assert shutil.disk_usage(str(out)).free>=10737418240
        with (out/name).open('xb') as f:f.write(data)
    data=(out/'S1_EVIDENCE.json').read_bytes();full=json.loads(data);e=full['evidence'];source_hash=hashlib.sha256(data).hexdigest()
    def ref(i):return {'source_id':i,'source_path':e[i]['path'],'source_sha256':e[i].get('sha256'),'cached_evidence_sha256':source_hash}
    old_manifest=json.loads(e[1]['text'])
    entry=next(r for r in old_manifest['files'] if r['path']=='DATA_CONTRACT.json')
    dry=json.loads(e[2]['text'])
    contract={'state':'REFERENCE_CONSISTENT_FULL_CONTRACT_NOT_READ','source_ref':[ref(0),ref(1),ref(2)],
              'bytes':e[0]['stat_before']['size'],'single_file_cap':131072,'manifest_record':entry,
              'dry_run_expected_sha256':dry['data_contract_sha256'],'historical_expected_sha256':full['expected_contract_sha256']}
    assert entry['sha256']==dry['data_contract_sha256']==full['expected_contract_sha256']
    write('CONTRACT_REFERENCE_CHECK.json',contract)
    states=[]
    for i in (9,10,11,12):
        s=json.loads(e[i]['text']);states.append(dict(ref=ref(i),**{k:s.get(k) for k in ('ccd','status','source_root','started_utc','finished_utc','calibration_gate')}))
    write('lineage_evidence.json',{'state':'PARTIAL','status':'SUPPORTED_NOT_LINKED','contract_reference':contract,
          'copy_script_ref':ref(8),'copy_base':'REDACTED_LOCAL_PATH/egs47/AGN-curve','copy_destination':'REDACTED_LOCAL_PATH/egs47',
          'states':states,'root_CCD_copy_mapping':'UNKNOWN','script_existence_proves_execution':False,
          'user_supplied_location':'egs47/CCD1..16 and AGN-curve; helpful location evidence, not authenticated per-file copy lineage'})
    keys=['CTYPE1','CTYPE2','CUNIT1','CUNIT2','RADESYS','RADECSYS','EQUINOX','MJD-OBS','DATE-OBS','FILTER','FILTERID','CRVAL1','CRVAL2']
    heads=[]
    for i in (15,16):
        h=json.loads(e[i]['text'])
        heads.append({'source_ref':ref(i),'science_path':h['path'],'cached_header_bytes':h['header_bytes'],
                      'metadata_by_hdu':[{k:hd['header'][k] for k in keys if k in hd['header']} for hd in h['hdus']]})
    write('astrometry_evidence.json',{'state':'PARTIAL','status':'UNKNOWN','cached_headers_checked':heads,
          'scope':'Two previously extracted headers re-read as JSON; zero new FITS reads',
          'axes_frame_epoch':'UNKNOWN','sky_footprint':'UNKNOWN','canonical_identity':'UNKNOWN','association_enabled':False,
          'unit_deg_alone_proves_RA_Dec':False,'EQUINOX_is_observing_epoch':False})
    windows=[]
    for i in (13,14):
        r=list(csv.DictReader(io.StringIO(e[i]['text'])))
        windows.append({'ref':ref(i),'columns':list(r[0]) if r else [],'interval_count':len(r),'intervals_as_original_strings':r,
                        'target_root_copy_link':'UNKNOWN','timescale':'UNKNOWN','exposure_members':'UNKNOWN','weights':'UNKNOWN'})
    write('window_membership.json',{'state':'PARTIAL','status':'INTERVALS_ONLY_MEMBERSHIP_UNKNOWN','workspace_tables':windows,
          'window_index_is_time':False,'exposure_disjointness':'UNKNOWN','valid_r_windows_per_object':None,
          'full_opportunity_denominator':None,'P_features_enabled':False})
    write('photometry_evidence.json',{'state':'PARTIAL','status':'UNKNOWN','prior_rules_ref':ref(4),
          'historical_gate_records':states,'relative_normalization_verified':False,'noise_covariance_verified':False,
          'target_runtime_aperture_and_zero_point_application':'UNKNOWN','raw_values_unchanged':True,
          'zero_mag_addition':False,'physical_feature_allowlist':[],
          'absolute_scale_note':'A missing constant absolute scale alone would not disable P if relative evidence passed; that relative evidence has not passed.',
          'historical_partial_gate_does_not_open_SCI_gate':True})
    write('label_source_evidence.json',{'state':'PARTIAL','status':'UNLABELED','guide_ref':ref(17),
          'guide_scope':'Candidate logs/image requests are not confirmation; Gaia identity and cross-CCD dedup incomplete in guide',
          'class_semantics':'SCI policy defines SF_SPEC and VSTAR; actual trusted object evidence remains absent',
          'credible_labels_added':0,'credible_labels_total':None,'catalog_queries':0,'public_document_evidence':'local catalog_document_evidence.json'})
    selected=list(csv.DictReader(io.StringIO(e[3]['text'])))
    with (out/'footprint_status.csv').open('x',encoding='utf-8',newline='') as f:
        fields=['file_id','source_file','measurement_rows','field','footprint','origin_family','class','evidence_grade','verified_band','verified_epoch']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in selected:
            line={k:'UNKNOWN' for k in fields};line.update(file_id=r['file_id'],source_file=r['source_file'],measurement_rows=r['rows']);w.writerow(line)
    final={'state':'PARTIAL','server_directory':str(out),'source_paths_attempted':20,'source_files_read':17,'source_bytes_read':306333,
           'oversized_files_not_read':[{k:r[k] for k in ('id','path','stat_before','status')} for r in e if r['status']!='COMPLETE_READ'],
           'all20_source_stats_unchanged':all(r['stat_unchanged'] for r in e),'contract_full_hash_reverified':False,
           'contract_reference_consistent':True,'measurement_rows_from_selected_manifest':sum(int(r['rows']) for r in selected),
           'confirmed_objects':None,'credible_labels_added':0,'actual_fit_calls':0,'science_rows_read':0,'fits_headers_read':0,
           'science_downloads':0,'download_history':'UNKNOWN','next_stages':'S2-S6_NOT_STARTED',
           'stopped_at':'20 fixed source paths; three files exceed128KiB; no automatic scope expansion',
           'directory_bytes_before_freeze':sum(p.stat().st_size for p in out.iterdir() if p.is_file()),
           'free_bytes':shutil.disk_usage(str(out)).free,'finalizer_cpu_seconds':time.process_time()-cpu,
           'finalizer_wall_seconds':time.monotonic()-start,'peak_RSS_KiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    write('SERVER_FREEZE.json',final)
    files=[{'path':p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(out.iterdir()) if p.is_file() and p.name!='finalize.log']
    write('SERVER_ARTIFACT_MANIFEST.json',{'files':files,'note':'Excludes this manifest itself and still-open finalize.log; terminal display traffic unmetered'})
    print(json.dumps(final,sort_keys=True))
    print('EVIDENCE_SHA256',source_hash)
    print('MANIFEST_SHA256',hashlib.sha256((out/'SERVER_ARTIFACT_MANIFEST.json').read_bytes()).hexdigest())
    print('DIRECTORY_BYTES',sum(p.stat().st_size for p in out.iterdir() if p.is_file()))
    print('S1_FROZEN_NO_TRAIN_NO_DOWNLOAD')

if __name__=='__main__':main()
