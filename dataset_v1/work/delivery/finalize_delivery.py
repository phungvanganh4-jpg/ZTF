"""One final metadata/identity validation and ZIP; no training or file hashing.

Run only after acquisition and reconciliation have stopped:
  python -B dataset_v1/work/delivery/finalize_delivery.py \
    --dataset dataset_v1 --archive dataset_v1_results.zip --acquisition-stopped

Reads final tables and known receipts. Writes only delivery JSON metadata,
portable copies of receipts, and a new archive. Existing archive is never replaced.
"""
import argparse
import csv
import gzip
import json
import math
import shutil
import time
import zipfile
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path

CLASSES={'AGN','STAR_FORMING_GALAXY','VARIABLE'}
SPLITS={'train','validation','test'}
TRUE={'true','1','yes'}
SERVER_DOWNLOADS=[('server_bbox_json',27971),('server_matched_raw_csv_gz',4041445),
                  ('server_matched_measurements_csv_gz',3453251),('server_match_summary_json',6514)]

def now():return datetime.now(timezone.utc).isoformat()

def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def write_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.partial')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    tmp.replace(path)

def csv_rows(path):
    path=Path(path)
    opener=gzip.open if path.name.endswith('.gz') else open
    with opener(path,'rt',encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)

def json_lines(path):
    rows=[]
    with Path(path).open(encoding='utf-8-sig') as f:
        for i,line in enumerate(f,1):
            if line.strip():
                try:rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError('Incomplete final receipt at %s line %s; stop acquisition before finalization'%(path,i)) from exc
    return rows

def finite(x):
    try:return math.isfinite(float(x))
    except (ValueError,TypeError):return False

def integer(x):
    try:
        s=str(x).strip()
        return int(s,0) if s.lower().startswith('0x') else int(s)
    except (ValueError,TypeError):return None

def require(ok,message):
    if not ok:raise ValueError(message)

def row_map(path):
    rows=list(csv_rows(path));ids=[r['object_id'] for r in rows]
    require(len(ids)==len(set(ids)),'Duplicate object_id in '+str(path))
    return {r['object_id']:r for r in rows}

def split_check(objects,splits,name):
    require(set(objects)==set(splits),name+': object/split IDs differ')
    groups=defaultdict(set);counts=Counter()
    for oid,s in splits.items():
        require(s.get('split') in SPLITS,name+': invalid split '+str(s.get('split')))
        require(objects[oid]['label'] in CLASSES,name+': invalid class')
        require(s.get('label',objects[oid]['label'])==objects[oid]['label'],name+': split label conflict')
        groups[s.get('identity_group_id',oid)].add(s['split'])
        if s['split']=='test':require(str(s.get('test_sealed','')).lower() in TRUE,name+': test not marked sealed')
        counts[(objects[oid]['label'],s['split'])]+=1
    require(all(len(x)==1 for x in groups.values()),name+': identity group crosses splits')
    return [{'label':k[0],'split':k[1],'objects':n} for k,n in sorted(counts.items())]

def aliases(row):
    result=[('object_id',row['object_id'])]
    for key in ('member_object_rowids','catalog_object_rowids'):
        for v in str(row.get(key,'')).split('|'):
            if v:result.append(('catalog_rowid',v))
    for key in ('ztf_oid','primary_ztf_oid','all_summary_oids','ztf_oids'):
        for v in str(row.get(key,'')).replace(';','|').split('|'):
            if v:result.append(('ztf_oid',v))
    return result

def validate(dataset):
    required=['objects.csv','labels.csv','features.csv','splits.csv','features_schema.json','TRAINING_HANDOFF.md',
              'lightcurve_subset/objects.csv','lightcurve_subset/measurements.csv.gz','lightcurve_subset/features.csv',
              'lightcurve_subset/splits.csv','all_view_splits.csv','view_assignments.csv','load_dataset.py']
    for name in required:require((dataset/name).is_file(),'Required final deliverable missing: '+name)
    objects=row_map(dataset/'objects.csv');features=row_map(dataset/'features.csv');splits=row_map(dataset/'splits.csv')
    require(objects,'Default object table is empty')
    require(set(objects)==set(features),'Root object/feature IDs differ')
    split_counts=split_check(objects,splits,'published_summary')
    whitelist=read_json(dataset/'features_schema.json').get('default_whitelist',[])
    require(len(whitelist)==11,'Expected exactly 11 declared default published features')
    feature_finite={c:0 for c in whitelist};finite_rows=0
    for oid,r in features.items():
        good=True
        for c in whitelist:
            ok=finite(r.get(c));feature_finite[c]+=int(ok);good=good and ok
        finite_rows+=int(good)
    require(finite_rows==len(objects),'At least one default 11-feature vector contains missing/nonfinite values')
    label_rows=0;label_ids=set()
    for r in csv_rows(dataset/'labels.csv'):
        require(r['object_id'] in objects,'Label provenance references missing root object')
        require(r.get('adopted_label',r.get('label'))==objects[r['object_id']]['label'],'Adopted label conflicts with objects')
        require(bool(r.get('source_file')) and bool(r.get('catalog')),'Missing label source provenance')
        label_rows+=1;label_ids.add(r['object_id'])
    require(label_ids==set(objects),'At least one object lacks label provenance')
    lcroot=dataset/'lightcurve_subset';lcobjects=row_map(lcroot/'objects.csv');lcsplits=row_map(lcroot/'splits.csv')
    lcfeatures=row_map(lcroot/'features.csv')
    require(set(lcobjects)==set(lcfeatures),'Lightcurve object/feature IDs differ')
    lc_split_counts=split_check(lcobjects,lcsplits,'local_epochs')
    identity_split={};identity_label={}
    for view,obs,ss in [('published_summary',objects,splits),('local_epochs',lcobjects,lcsplits)]:
        for oid,r in obs.items():
            for key in aliases(r):
                previous=identity_split.setdefault(key,ss[oid]['split'])
                require(previous==ss[oid]['split'],'Cross-view identity split mismatch: '+repr(key))
                old_label=identity_label.setdefault(key,r['label'])
                require(old_label==r['label'],'Cross-view identity class conflict: '+repr(key))
    epoch_rows=0;valid_epochs=0;epoch_objects=set();epoch_oids=set();invalid_reasons=Counter();oid_times=defaultdict(set)
    for r in csv_rows(lcroot/'measurements.csv.gz'):
        oid=r['object_id'];require(oid in lcobjects,'Epoch references object absent from lightcurve_subset/objects.csv')
        zoid=str(r.get('ztf_oid',''))
        require(zoid and zoid.isdigit(),'Actual ZTF OID missing or not preserved as decimal ID')
        key=('ztf_oid',zoid)
        require(identity_split.setdefault(key,lcsplits[oid]['split'])==lcsplits[oid]['split'],'Shared ZTF OID crosses views/splits')
        require(identity_label.setdefault(key,lcobjects[oid]['label'])==lcobjects[oid]['label'],'Shared ZTF OID has conflicting classes')
        epoch_rows+=1;epoch_objects.add(oid);epoch_oids.add(zoid)
        mjd=r.get('time_mjd',r.get('mjd'));mag=r.get('mag');err=r.get('mag_err',r.get('magerr'))
        f=integer(r.get('catflags'));q=str(r.get('quality_valid','')).lower() in TRUE
        usable=q and finite(mjd) and finite(mag) and float(mag)<=50 and finite(err) and float(err)>0 and f is not None and not(f&32768)
        if 'use_mag' in r:usable=usable and str(r['use_mag']).lower() in TRUE
        valid_epochs+=int(usable)
        if usable:oid_times[(oid,r.get('band','unknown'),zoid)].add(float(mjd))
        else:invalid_reasons[r.get('invalid_reason') or r.get('feature_exclusion_or_limit') or 'BASIC_INVALID_OR_DUPLICATE']+=1
    require(epoch_rows>0,'No actual local epoch rows delivered')
    require(epoch_objects==set(lcobjects),'At least one local epoch object has no actual measurement row')
    minimum=Counter();recommended=Counter();epochs_by_object=defaultdict(list)
    for (oid,band,z),tt in oid_times.items():epochs_by_object[oid].append((band,len(tt),max(tt)-min(tt)))
    for oid,r in lcobjects.items():
        values=epochs_by_object[oid]
        minimum[r['label']]+=int(any(b!='unknown' and n>=5 and span>0 for b,n,span in values))
        recommended[r['label']]+=int(any(b!='unknown' and n>=20 and span>0 for b,n,span in values))
    registry=list(csv_rows(dataset/'all_view_splits.csv'));registry_groups=defaultdict(set)
    for r in registry:
        registry_groups[r['identity_group_id']].add(r['split'])
    require(all(len(v)==1 for v in registry_groups.values()),'Global registry identity group crosses splits')
    registry_lookup={r['object_id']:r for r in registry}
    for view,obs,ss in [('root',objects,splits),('local_epochs',lcobjects,lcsplits)]:
        for oid in obs:
            require(oid in registry_lookup,view+' object absent from global split registry')
            require(registry_lookup[oid]['split']==ss[oid]['split'],view+' split differs from global registry')
    coadd=list(csv_rows(dataset/'supplemental_existing_coadds/objects_labels.csv.gz'))
    coadd_groups=[r['catalog_spatial_group_id'] for r in coadd]
    require(len(coadd_groups)==len(set(coadd_groups)),'Supplemental coadd identities duplicated')
    require(all(str(r['lightcurve_training_ready']).lower() not in TRUE for r in coadd),'Uncalibrated coadd incorrectly marked lightcurve-ready')
    result={'status':'PASS','utc':now(),'validation_scope':'One lightweight final ID/split/11-default-feature check; no fitting, hashing, prediction or test performance inspection',
            'root_view':'PUBLISHED_ZTF_DR24_LIGHTCURVE_SUMMARIES_NOT_LOCAL_EPOCHS',
            'root_objects':len(objects),'root_class_counts':dict(Counter(r['label'] for r in objects.values())),
            'root_feature_rows':len(features),'root_default_features':whitelist,'root_all_11_finite_rows':finite_rows,
            'root_finite_counts':feature_finite,'label_provenance_rows':label_rows,'root_split_counts':split_counts,
            'actual_local_epoch_objects':len(lcobjects),'actual_local_epoch_class_counts':dict(Counter(r['label'] for r in lcobjects.values())),
            'actual_local_epoch_rows':epoch_rows,'actual_local_valid_epoch_rows':valid_epochs,'actual_local_unique_ztf_oids':len(epoch_oids),
            'local_lightcurve_5epoch_objects_by_class':dict(minimum),'local_lightcurve_20epoch_objects_by_class':dict(recommended),
            'local_epoch_split_counts':lc_split_counts,'invalid_epoch_reason_counts':dict(invalid_reasons),
            'global_identity_groups':len(registry_groups),'cross_view_known_identity_split_conflicts':0,
            'supplemental_coadd_objects':len(coadd),'supplemental_coadd_class_counts':dict(Counter(r['label'] for r in coadd)),
            'coadd_used_as_local_lightcurve':False,'training_performed':False,'test_sealed':True,'new_hashes_computed':False}
    return result

def build_download_ledger(dataset):
    acq=dataset/'work/acquisition';diag=dataset/'work/existing/public_access_diagnostics'
    receipt_dir=dataset/'provenance/delivery_receipts';receipt_dir.mkdir(parents=True,exist_ok=True)
    components=[]
    def preserve(src,name=None):
        dst=receipt_dir/(name or src.name)
        shutil.copyfile(src,dst)
        return str(dst.relative_to(dataset)).replace('\\','/')
    for name in ('requests.jsonl','bulk_transport.jsonl'):
        path=acq/name;rr=json_lines(path)
        bykind=Counter();bystatus=Counter()
        for r in rr:
            n=int(r.get('download_bytes',0));require(n>=0,'Negative receipt byte count')
            bykind[r.get('kind','INITIAL_LC')]+=n;bystatus[r.get('status','UNKNOWN')]+=1
        components.append({'component':name,'logged_response_body_bytes':sum(bykind.values()),'request_records':len(rr),
                           'bytes_by_kind':dict(bykind),'statuses':dict(bystatus),'receipt':preserve(path)})
    for name in ('tap_test_failure_receipt.json','tap_test_receipt.json','direct_probe_receipt.json'):
        path=acq/name;r=read_json(path);n=int(r.get('download_bytes',r.get('bytes',0)))
        components.append({'component':name,'logged_response_body_bytes':n,'receipt':preserve(path)})
    d=read_json(diag/'DIAGNOSTIC_SUMMARY.json')
    require(int(d['actual_diagnostic_requests'])==2,'Unexpected independent diagnostic request count')
    diagnostic_bytes=int(d['download_bytes'])
    components.append({'component':'independent_public_access_diagnostics','logged_response_body_bytes':diagnostic_bytes,
                       'receipt':preserve(diag/'DIAGNOSTIC_SUMMARY.json','independent_diagnostic_summary.json')})
    for name in d['receipt_files']:preserve(diag/name)
    for name,n in SERVER_DOWNLOADS:
        components.append({'component':name,'logged_response_body_bytes':n,'evidence':'Main-agent confirmed portal transfer size; copied server match and bbox manifests'})
    preserve(dataset/'work/existing/bbox.json','server_bbox.json')
    preserve(dataset/'supplemental_existing_coadds/MATCH_SUMMARY.json','server_match_summary.json')
    interrupted=read_json(acq/'INTERRUPTION_RECEIPT.json')
    upper=int(interrupted['unlogged_inflight_response_bytes_upper'])
    require(upper==33554432,'Unexpected interrupted-transfer upper bound; review the actual receipt')
    preserve(acq/'INTERRUPTION_RECEIPT.json')
    policy=read_json(dataset/'provenance/RUN_POLICY.json')
    known=sum(x['logged_response_body_bytes'] for x in components)
    result={'historical_H':'UNKNOWN','historical_H_reset_to_zero':False,
            'current_policy':'User delegated resource decisions and withdrew the prior approximate cumulative 50GB cap; the old cap is not a current blocker.',
            'policy_evidence':'provenance/RUN_POLICY.json','authorization_history':policy.get('download_authorization_history',[]),
            'old_cumulative_cap_bytes_retained_as_history_only':50000000000,'current_cumulative_cap_bytes':None,
            'known_logged_response_body_bytes':known,'components':components,
            'unlogged_interrupted_request_count_upper':interrupted.get('interrupted_inflight_request_count_upper'),
            'unlogged_interrupted_response_bytes_exact':'UNKNOWN','unlogged_interrupted_response_bytes_upper':upper,
            'known_logged_plus_interrupted_upper_bound_bytes':known+upper,
            'this_batch_total_exact_bytes':'UNKNOWN_DUE_TO_INTERRUPTED_UNLOGGED_REQUESTS',
            'historical_plus_current_cumulative_bytes':'UNKNOWN',
            'byte_scope':'Known received response-body bytes plus confirmed portal file transfer bytes; HTTP/TLS overhead and browser page rendering are not metered.',
            'excluded_from_double_count':['bulk_objects.jsonl per-object records','local copies of responses/receipts','compressed disk size versus original response size','pre-existing VizieR catalogue packages'],
            'raw_image_downloads':0,'training_performed':False,'utc':now()}
    return result

def resource_ledger(dataset,started):
    bbox=read_json(dataset/'work/existing/bbox.json');match=read_json(dataset/'supplemental_existing_coadds/MATCH_SUMMARY.json')
    policy=read_json(dataset/'provenance/RUN_POLICY.json')
    stages=[{'stage':'server_bbox','observed':bbox.get('resources',{})},{'stage':'server_label_matching','observed':match.get('resources',{})}]
    observed=[x['observed'] for x in stages]
    return {'utc':now(),'task_started_utc':policy.get('started_utc'),'delivery_deadline_utc':policy.get('delivery_deadline_utc'),
            'server_observed_stages':stages,
            'server_known_cpu_seconds':sum(float(x.get('cpu_seconds',0)) for x in observed),
            'server_known_stage_wall_seconds':sum(float(x.get('wall_seconds',0)) for x in observed),
            'server_peak_rss_bytes':max(int(x.get('peak_rss_bytes',0)) for x in observed),
            'server_original_FITS_bytes_read_this_batch':sum(int(x.get('original_FITS_bytes_read',0)) for x in observed),
            'prior_user_stated_original_pixel_read_baseline_bytes':1210786783,
            'baseline_scope':'Prior user-stated baseline before S18-METHOD-v1.3; not asserted to be that run final total.',
            'later_original_pixel_read_usage':'UNKNOWN_NOT_REAUDITED',
            'all_history_original_pixel_read_total':'UNKNOWN; current dataset batch original-FITS reads are separately recorded above.',
            'server_cache_bytes_mapped_not_physical_IO':sum(int(r.get('packed_raw_bytes',0)) for r in bbox.get('files',[]))+int(match.get('cached_raw_bytes_mapped',0)),
            'server_science_processes':1,'server_blas_openmp_threads':1,
            'server_process_cap_bytes':policy.get('server_process_address_space_cap_bytes'),
            'server_helper_cpu_cap_seconds':policy.get('server_helper_cpu_cap_seconds'),
            'server_helper_wall_cap_seconds':policy.get('server_helper_wall_cap_seconds'),
            'local_total_CPU_RSS':'NOT_INSTRUMENTED_ACROSS_ALL_SUBAGENTS; not estimated',
            'finalizer_wall_before_archive_seconds':time.monotonic()-started,
            'training_performed':False,'original_images_downloaded':False,'global_environment_modified':False,'hashing_performed':False}

def package_files(dataset):
    selected=[]
    for path in dataset.iterdir():
        if path.is_file() and (path.suffix.lower() in ('.csv','.json','.md','.txt','.py') or path.name.endswith('.csv.gz')):
            if path.name not in ('DELIVERY_MANIFEST.json','DELIVERY_RECEIPT.json') and not path.name.endswith('.partial'):
                selected.append(path)
    banned_suffixes={'.sqlite','.sqlite3','.db','.npz','.npy','.pkl','.pickle','.fits','.fit','.zip','.pyc'}
    for folder in ('lightcurve_subset','supplemental_existing_coadds','provenance','scripts'):
        for path in (dataset/folder).rglob('*'):
            if not path.is_file():continue
            rel=path.relative_to(dataset)
            if any(part in ('work','cache','__pycache__','test_fixture_NOT_SCIENCE') for part in rel.parts):continue
            if path.suffix.lower() in banned_suffixes or path.name.endswith(('.partial','.tmp')):continue
            selected.append(path)
    selected=sorted(set(selected),key=lambda p:str(p.relative_to(dataset)))
    require(not any('work' in p.relative_to(dataset).parts for p in selected),'Work directory accidentally selected')
    require(not any(p.is_symlink() for p in selected),'Symbolic links are not packaged')
    return selected

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--dataset',default='dataset_v1')
    p.add_argument('--archive',required=True)
    p.add_argument('--acquisition-stopped',action='store_true')
    args=p.parse_args();started=time.monotonic()
    require(args.acquisition_stopped,'Finalization requires the main agent to finish/stop collection first')
    dataset=Path(args.dataset).resolve();archive=Path(args.archive).resolve()
    require(dataset.is_dir(),'Dataset directory missing')
    require(not archive.exists(),'Archive already exists; this finalizer does not overwrite or repeat packaging')
    validation=validate(dataset)
    ledger=build_download_ledger(dataset)
    write_json(dataset/'DELIVERY_VALIDATION.json',validation)
    write_json(dataset/'DOWNLOAD_LEDGER.json',ledger)
    write_json(dataset/'RESOURCE_LEDGER.json',resource_ledger(dataset,started))
    files=package_files(dataset)
    sizes={str(path.relative_to(dataset)).replace('\\','/'):{'bytes':path.stat().st_size,'mtime_ns':path.stat().st_mtime_ns} for path in files}
    manifest={'format':'dataset_v1_delivery','created_utc':now(),'file_count_excluding_this_manifest':len(files),
              'files':[{'path':k,'bytes':v['bytes']} for k,v in sizes.items()],
              'exclusions':['work','SQLite/cache/numpy/pickle/FITS files','existing ZIPs','temporary files'],
              'hashes':'NOT_COMPUTED_BY_REQUEST','summary':'Default root is published-summary training view; real local epochs and uncalibrated existing coadds remain separately labeled.'}
    write_json(dataset/'DELIVERY_MANIFEST.json',manifest);files.append(dataset/'DELIVERY_MANIFEST.json')
    archive.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
        for path in files:
            rel=str(path.relative_to(dataset)).replace('\\','/')
            if rel in sizes:
                s=path.stat();require(s.st_size==sizes[rel]['bytes'] and s.st_mtime_ns==sizes[rel]['mtime_ns'],'Deliverable changed during final package: '+rel)
            z.write(path,'dataset_v1/'+rel)
    # Inspect only the central directory, not a second full-payload CRC/hash pass.
    with zipfile.ZipFile(archive) as z:
        require(len(z.infolist())==len(files),'ZIP file count mismatch')
        require(sum(x.file_size for x in z.infolist())==sum(path.stat().st_size for path in files),'ZIP uncompressed-size mismatch')
    receipt={'status':'DELIVERED','archive':str(archive),'archive_bytes':archive.stat().st_size,'file_count':len(files),
             'root_objects':validation['root_objects'],'root_class_counts':validation['root_class_counts'],
             'actual_local_epoch_objects':validation['actual_local_epoch_objects'],'actual_local_epoch_rows':validation['actual_local_epoch_rows'],
             'local_lightcurve_20epoch_objects_by_class':validation['local_lightcurve_20epoch_objects_by_class'],
             'known_logged_response_body_bytes':ledger['known_logged_response_body_bytes'],
             'unlogged_interrupted_response_bytes_upper':ledger['unlogged_interrupted_response_bytes_upper'],
             'training_performed':False,'new_hashes_computed':False,'finalizer_wall_seconds':time.monotonic()-started,'utc':now()}
    write_json(dataset/'DELIVERY_RECEIPT.json',receipt)
    print(json.dumps(receipt,ensure_ascii=False,indent=2),flush=True)

if __name__=='__main__':main()
