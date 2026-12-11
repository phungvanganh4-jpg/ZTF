#!/usr/bin/env python3
"""Read only pre-existing packed catalog caches, never original FITS.

API (server, main agent only):
  python -B server_cache_match.py bbox --cache-root OLD --output NEW/bbox.json
  python -B server_cache_match.py match --cache-root OLD --labels NEW/labels.csv --output-dir NEW/matched

All new outputs must be under a user-authorized new project directory.
No downloads, hashes, environment changes, fitting, image reads or training.
"""
import os
for _key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[_key] = '1'
import argparse
import csv
import gzip
import json
import math
import sys
import time
from pathlib import Path
import numpy as np

CACHE_COLUMNS = ['X_WORLD', 'Y_WORLD']
START = time.monotonic()

def impose_limits(cpu_seconds=600, wall_seconds=1200):
    import resource
    for name, cap in [('RLIMIT_AS', 2 * 1024**3), ('RLIMIT_CPU', int(cpu_seconds))]:
        which = getattr(resource, name)
        soft, hard = resource.getrlimit(which)
        candidates = [cap] + [v for v in (soft, hard) if v != resource.RLIM_INFINITY]
        applied = min(candidates)
        resource.setrlimit(which, (applied, applied))
    import signal
    signal.alarm(int(wall_seconds))

def resources():
    import resource
    r = resource.getrusage(resource.RUSAGE_SELF)
    return {'cpu_seconds': r.ru_utime + r.ru_stime, 'wall_seconds': time.monotonic()-START,
            'peak_rss_bytes': int(r.ru_maxrss)*1024,
            'original_FITS_bytes_read': 0, 'parallel_science_processes': 1,
            'blas_openmp_threads': 1}

def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')

def contract_entries(root):
    with (root/'DATA_CONTRACT.json').open(encoding='utf-8') as f:
        contract = json.load(f)
    if 'files' not in contract:
        raise ValueError('Actual server DATA_CONTRACT.json/files required, not local reference view')
    if len(contract['files']) > 22:
        raise ValueError('Known 22-file cache bound exceeded')
    return contract, contract['files']

def raw_array(root, entry):
    dt = np.dtype([tuple(x) for x in entry['dtype']])
    for name in CACHE_COLUMNS:
        if name not in dt.names:
            raise ValueError('Missing coordinate column '+name)
    path = root/('thin_%02d.raw' % entry['file_id'])
    expected = int(entry['rows'])*dt.itemsize
    if path.stat().st_size != expected:
        raise ValueError('Size mismatch for '+str(path))
    return np.memmap(str(path), dtype=dt, mode='r', shape=(int(entry['rows']),))

def coordinate_unit(entry, name):
    h = entry.get('header', {})
    for i in range(1, int(h.get('TFIELDS', 0))+1):
        if h.get('TTYPE'+str(i)) == name:
            return h.get('TUNIT'+str(i), 'UNKNOWN')
    return 'UNKNOWN'

def valid_coords(a):
    ra = np.asarray(a['X_WORLD'], dtype=float)
    dec = np.asarray(a['Y_WORLD'], dtype=float)
    finite = np.isfinite(ra) & np.isfinite(dec) & (ra >= 0) & (ra < 360) & (dec >= -90) & (dec <= 90)
    return ra, dec, finite

def bbox(args):
    root = Path(args.cache_root)
    contract, entries = contract_entries(root)
    output = {'cache_root': str(root), 'input_original_FITS_read': False,
              'coordinate_axis_assumption': 'X_WORLD=RA,Y_WORLD=DEC; header units and unique external matches must be checked',
              'ccd_is_independent_field': False, 'files': [], 'failures': []}
    for entry in entries:
        item = {k: entry.get(k) for k in ('file_id','path','rows','ccd','band_hint','window_hint')}
        try:
            a = raw_array(root, entry)
            ra, dec, good = valid_coords(a)
            indices = np.flatnonzero(good)
            if not len(indices):
                raise ValueError('No finite plausible degree coordinates')
            take = indices[np.linspace(0,len(indices)-1,min(5,len(indices)),dtype=int)]
            item.update({'packed_raw_bytes': int(a.nbytes), 'coordinate_rows': int(len(indices)),
                         'X_WORLD_unit': coordinate_unit(entry, 'X_WORLD'),
                         'Y_WORLD_unit': coordinate_unit(entry, 'Y_WORLD'),
                         'ra_min': float(ra[good].min()), 'ra_max': float(ra[good].max()),
                         'dec_min': float(dec[good].min()), 'dec_max': float(dec[good].max()),
                         'ra_median': float(np.median(ra[good])), 'dec_median': float(np.median(dec[good])),
                         'samples': [{'original_row': int(i), 'x_world':float(ra[i]),'y_world':float(dec[i])} for i in take]})
            output['files'].append(item)
            del a, ra, dec, good, indices
        except Exception as exc:
            item['error'] = type(exc).__name__+': '+str(exc)
            output['failures'].append(item)
    output['resources'] = resources()
    write_json(args.output, output)
    print(json.dumps(output, ensure_ascii=False, allow_nan=False), flush=True)

def xyz(ra, dec):
    a=np.deg2rad(np.asarray(ra, dtype=float)); d=np.deg2rad(np.asarray(dec, dtype=float))
    return np.column_stack([np.cos(d)*np.cos(a),np.cos(d)*np.sin(a),np.sin(d)])

def arcsec(chord):
    return np.rad2deg(2*np.arcsin(np.minimum(np.asarray(chord)/2,1)))*3600

def finite_number(value):
    try:
        value=float(value)
        return value if math.isfinite(value) else None
    except (ValueError,TypeError):
        return None

def load_label_groups(path):
    from collections import defaultdict
    groups=defaultdict(list)
    rejected=[]
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        required=['object_rowid','object_key','label','ra_deg','dec_deg','spatial_group_id']
        if any(x not in (reader.fieldnames or []) for x in required):
            raise ValueError('Labels require columns: '+','.join(required))
        for row in reader:
            ra=finite_number(row['ra_deg']); dec=finite_number(row['dec_deg'])
            conflict=any(str(row.get(x,'')).lower() in ('1','true','yes') for x in
                         ('label_conflict','id_label_conflict','spatial_label_conflict'))
            if conflict or ra is None or dec is None or not(0<=ra<360 and -90<=dec<=90):
                rejected.append({'object_rowid':row['object_rowid'],'reason':'INPUT_CONFLICT_OR_INVALID_COORDINATE'})
                continue
            row['ra_deg']=ra;row['dec_deg']=dec
            groups[str(row['spatial_group_id'])].append(row)
    results=[]
    for group,members in sorted(groups.items()):
        labels=set(x['label'] for x in members)
        if len(labels)!=1 or '' in labels or 'UNKNOWN' in labels:
            rejected.append({'spatial_group_id':group,'reason':'GROUP_LABEL_CONFLICT_OR_UNKNOWN'})
            continue
        members.sort(key=lambda x:int(x['object_rowid']))
        rep=dict(members[0])
        # Catalog aliases within the precomputed group share one training identity.
        unit=xyz([x['ra_deg'] for x in members],[x['dec_deg'] for x in members]).mean(axis=0)
        unit/=np.linalg.norm(unit)
        rep['match_ra_deg']=float(np.rad2deg(np.arctan2(unit[1],unit[0]))%360)
        rep['match_dec_deg']=float(np.rad2deg(np.arcsin(unit[2])))
        rep['label_object_rowids']='|'.join(x['object_rowid'] for x in members)
        rep['label_alias_count']=len(members)
        results.append(rep)
    return results,rejected

def method_measurement(raw, method):
    flux=finite_number(raw.get('FLUX_'+method))
    ferr=finite_number(raw.get('FLUXERR_'+method))
    mag=finite_number(raw.get('MAG_'+method))
    merr=finite_number(raw.get('MAGERR_'+method))
    mag_reason=[];flux_reason=[]
    if mag is None: mag_reason.append('NONFINITE_OR_MISSING_MAG')
    elif mag>50: mag_reason.append('MAG_GT50_INCLUDING_99')
    if merr is None or merr<=0 or merr>50: mag_reason.append('INVALID_MAG_ERROR')
    if flux is None: flux_reason.append('NONFINITE_OR_UNAVAILABLE_FLUX')
    if ferr is None or ferr<=0: flux_reason.append('INVALID_FLUX_ERROR')
    return {'method':method,'raw_mag':mag,'raw_magerr':merr,'raw_flux':flux,'raw_fluxerr':ferr,
            'mag':mag if not mag_reason else None,'magerr':merr if not mag_reason else None,
            'flux':flux if not flux_reason else None,'fluxerr':ferr if not flux_reason else None,
            'valid_magnitude':int(not mag_reason),'valid_flux':int(not flux_reason),
            'invalid_magnitude_reason':'|'.join(mag_reason),'invalid_flux_reason':'|'.join(flux_reason)}

def match(args):
    from scipy.spatial import cKDTree
    from collections import Counter
    root=Path(args.cache_root); out=Path(args.output_dir)
    out.mkdir(parents=True,exist_ok=False)
    _,entries=contract_entries(root)
    groups,rejected=load_label_groups(args.labels)
    if not groups:
        raise ValueError('No conflict-free label identity groups available')
    label_xyz=xyz([x['match_ra_deg'] for x in groups],[x['match_dec_deg'] for x in groups])
    label_tree=cKDTree(label_xyz)
    raw_names=list(np.dtype([tuple(x) for x in entries[0]['dtype']]).names)
    base_names=['object_rowid','object_key','label','spatial_group_id','label_object_rowids','label_alias_count',
                'catalog','source_file','source_data_row','source_id','label_rule',
                'label_ra_deg','label_dec_deg','match_ra_deg','match_dec_deg','file_id','source_path',
                'original_row','band_hint','window_hint','ccd_identifier','match_sep_arcsec',
                'next_detection_sep_arcsec','next_label_sep_arcsec','coordinate_frame_status',
                'association_status','measurement_origin','time_status','mjd','zero_point_applied']
    methods=['AUTO','PSF']+['APER_'+str(i) for i in range(6)]
    mask_names=[m+'_'+x for m in methods for x in ('valid_mag','valid_flux','mag_invalid_reason','flux_invalid_reason')]
    flag_names=['FLAGS_BIT_'+str(b) for b in (1,2,4,8,16,32,64,128)]
    wide_names=base_names+raw_names+mask_names+flag_names
    long_names=base_names+['method','raw_mag','raw_magerr','raw_flux','raw_fluxerr','mag','magerr','flux','fluxerr',
                          'valid_magnitude','valid_flux','invalid_magnitude_reason','invalid_flux_reason',
                          'absolute_calibration_status','FLAGS','FLAGS_WEIGHT']
    raw_path=out/'MATCHED_RAW.csv.gz.partial'; long_path=out/'MATCHED_MEASUREMENTS.csv.gz.partial'
    all_groups=set(); perclass={}; summaries=[]; failures=[]; counts=Counter()
    raw_bytes=0
    with gzip.open(str(raw_path),'xt',encoding='utf-8',newline='') as fw, gzip.open(str(long_path),'xt',encoding='utf-8',newline='') as fl:
        wide=csv.DictWriter(fw,fieldnames=wide_names,extrasaction='ignore');wide.writeheader()
        long=csv.DictWriter(fl,fieldnames=long_names,extrasaction='ignore');long.writeheader()
        for entry in entries:
            fs={'file_id':entry['file_id'],'source_path':entry['path'],'matched_groups':0}
            try:
                units=[coordinate_unit(entry,name).strip().lower() for name in CACHE_COLUMNS]
                if any(u not in ('deg','degree','degrees') for u in units):
                    raise ValueError('Coordinate degree units not confirmed: '+repr(units))
                arr=raw_array(root,entry);raw_bytes+=int(arr.nbytes)
                ra,dec,good=valid_coords(arr);indices=np.flatnonzero(good)
                if len(indices)<2:
                    raise ValueError('Insufficient finite coordinate rows')
                tree=cKDTree(xyz(ra[good],dec[good]))
                distances,nearest=tree.query(label_xyz,k=2)
                d=arcsec(distances)
                allowed=(d[:,0]<=1.0)&(d[:,1]>1.0)
                fs['nearest_within_1arcsec']=int((d[:,0]<=1.0).sum())
                fs['ambiguous_multiple_detections']=int(((d[:,0]<=1)&(d[:,1]<=1)).sum())
                candidate=np.flatnonzero(allowed)
                chosen_rows=indices[nearest[candidate,0]]
                row_counts=Counter(int(i) for i in chosen_rows)
                for j,row_index in zip(candidate,chosen_rows):
                    row_index=int(row_index)
                    if row_counts[row_index]>1:
                        counts['multiple_groups_one_detection_rejected']+=1
                        continue
                    qxyz=xyz([ra[row_index]],[dec[row_index]])
                    ld,li=label_tree.query(qxyz,k=min(2,len(groups)))
                    ld=arcsec(np.asarray(ld).reshape(-1));li=np.asarray(li).reshape(-1)
                    # Bidirectional uniqueness: no other label group within the radius.
                    if li[0]!=j or (len(ld)>1 and ld[1]<=1.0):
                        counts['ambiguous_neighbor_label_rejected']+=1
                        continue
                    group=groups[int(j)]
                    base={k:group.get(k,'') for k in base_names}
                    base.update({'label_ra_deg':group['ra_deg'],'label_dec_deg':group['dec_deg'],
                                 'file_id':entry['file_id'],'source_path':entry['path'],'original_row':row_index,
                                 'band_hint':entry.get('band_hint',''),'window_hint':entry.get('window_hint',''),
                                 'ccd_identifier':entry.get('ccd',''),'match_sep_arcsec':float(d[j,0]),
                                 'next_detection_sep_arcsec':float(d[j,1]),
                                 'next_label_sep_arcsec':float(ld[1]) if len(ld)>1 else '',
                                 'coordinate_frame_status':'DEGREE_AXES_PLUS_UNIQUE_EXTERNAL_POSITIONAL_MATCH;EPOCH_UNKNOWN',
                                 'association_status':'BIDIRECTIONAL_UNIQUE_1ARCSEC','measurement_origin':'existing_coadd',
                                 'time_status':'TIME_UNKNOWN','mjd':'','zero_point_applied':False})
                    raw={k:finite_number(arr[k][row_index]) for k in raw_names}
                    record=dict(base);record.update(raw)
                    for method in methods:
                        m=method_measurement(raw,method)
                        record[method+'_valid_mag']=m['valid_magnitude'];record[method+'_valid_flux']=m['valid_flux']
                        record[method+'_mag_invalid_reason']=m['invalid_magnitude_reason']
                        record[method+'_flux_invalid_reason']=m['invalid_flux_reason']
                        long_row=dict(base);long_row.update(m)
                        long_row.update({'absolute_calibration_status':'UNKNOWN_NOT_ASSUMED',
                                         'FLAGS':raw.get('FLAGS'),'FLAGS_WEIGHT':raw.get('FLAGS_WEIGHT')})
                        long.writerow(long_row)
                        counts['long_rows']+=1
                        counts['usable_raw_numeric_method_rows']+=int(bool(m['valid_magnitude'] or m['valid_flux']))
                    flags=raw.get('FLAGS')
                    for bit in (1,2,4,8,16,32,64,128):
                        record['FLAGS_BIT_'+str(bit)]='' if flags is None else int((int(flags)&bit)!=0)
                    wide.writerow(record);counts['wide_rows']+=1;fs['matched_groups']+=1
                    all_groups.add(group['spatial_group_id'])
                    perclass.setdefault(group['label'],set()).add(group['spatial_group_id'])
                summaries.append(fs)
                fw.flush();fl.flush()
                print('FILE_MATCH',json.dumps(fs,allow_nan=False),flush=True)
                del arr,tree,ra,dec,good,indices
            except Exception as exc:
                fs['error']=type(exc).__name__+': '+str(exc);failures.append(fs)
                print('FILE_FAILURE',json.dumps(fs,allow_nan=False),flush=True)
    raw_path.rename(out/'MATCHED_RAW.csv.gz');long_path.rename(out/'MATCHED_MEASUREMENTS.csv.gz')
    summary={'status':'COMPLETE' if not failures else 'PARTIAL','cache_root':str(root),
             'label_csv':str(args.labels),'label_identity_groups_input':len(groups),
             'label_rows_or_groups_rejected':len(rejected),'label_rejections':rejected,
             'unique_matched_spatial_groups':len(all_groups),
             'independent_matched_objects_by_class':{k:len(v) for k,v in perclass.items()},
             'counts':dict(counts),'files':summaries,'failures':failures,
             'cached_raw_bytes_mapped':raw_bytes,'resources':resources(),
             'time_status':'TIME_UNKNOWN','zero_point_applied':False,'CLASS_STAR_used_as_label':False,
             'field_identity_policy':'spatial groups and sky coordinates; CCD is only an instrument identifier',
             'training_scope':'Only catalog-position-linked raw measurements; no calibrated or timed light-curve certification',
             'outputs':[{'path':x.name,'bytes':x.stat().st_size} for x in (out/'MATCHED_RAW.csv.gz',out/'MATCHED_MEASUREMENTS.csv.gz')]}
    write_json(out/'MATCH_SUMMARY.json',summary)
    print('MATCH_FINAL',json.dumps({k:v for k,v in summary.items() if k not in ('files','label_rejections')},allow_nan=False),flush=True)

def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest='command')
    q=sub.add_parser('bbox')
    q.add_argument('--cache-root', required=True)
    q.add_argument('--output', required=True)
    q=sub.add_parser('match')
    q.add_argument('--cache-root', required=True)
    q.add_argument('--labels', required=True)
    q.add_argument('--output-dir', required=True)
    args=p.parse_args()
    impose_limits()
    if args.command=='bbox':
        bbox(args)
    elif args.command=='match':
        match(args)
    else:
        p.error('command required')

if __name__=='__main__':
    main()
