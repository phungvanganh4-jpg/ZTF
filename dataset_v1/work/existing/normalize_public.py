"""Normalize actually downloaded public ZTF CSV responses; no downloads or fit.

Input MATCHED request records identify accepted OID candidates within one arcsec.
Multiple objects may share one response file. Labels are resolved from the real
local SQLite catalogue, never inferred from photometric behavior or nonmatches.
"""
import argparse
import csv
import gzip
import json
import math
import sqlite3
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

class UnionFind:
    def __init__(self, ids): self.parent={i:i for i in ids}
    def find(self,x):
        while self.parent[x]!=x:
            self.parent[x]=self.parent[self.parent[x]];x=self.parent[x]
        return x
    def union(self,a,b):
        a=self.find(a);b=self.find(b)
        if a!=b:self.parent[max(a,b)]=min(a,b)

def number(value):
    try:
        x=float(value)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError):return None

def flags_integer(value):
    try:
        s=str(value).strip()
        return int(s,0) if s.lower().startswith('0x') else int(s)
    except (TypeError,ValueError):return None

def xyz(ra,dec):
    a=np.deg2rad(np.asarray(ra,float));d=np.deg2rad(np.asarray(dec,float))
    return np.column_stack([np.cos(d)*np.cos(a),np.cos(d)*np.sin(a),np.sin(d)])

def records(path):
    result=[];incomplete=0
    if not Path(path).is_file():return result,incomplete
    with Path(path).open(encoding='utf-8') as f:
        for line in f:
            if not line.strip():continue
            try:rec=json.loads(line)
            except json.JSONDecodeError:
                incomplete+=1;continue
            if rec.get('status')=='MATCHED' and rec.get('response_file'):
                result.append(rec)
    return result,incomplete

def read_rows(path):
    with gzip.open(path,'rt',encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)

def measurement_key(r):
    return (str(r.get('oid','')),str(r.get('expid','')),str(r.get('filtercode','')),str(r.get('mjd','')))

def photometry_signature(r):
    return tuple(str(r.get(k,'')) for k in ('mag','magerr','catflags','hjd','ra','dec'))

def normalize(args):
    root=Path(args.acquisition);out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    recs=[];incomplete=0;log_counts={}
    for name in ('requests.jsonl','bulk_objects.jsonl'):
        rr,nn=records(root/name);recs.extend(rr);incomplete+=nn;log_counts[name]=len(rr)
    association_dir=Path(args.labels).parent
    exclusion_file=association_dir/'association_exclusions.csv'
    association_exclusions={}
    if exclusion_file.is_file():
        with exclusion_file.open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                association_exclusions.setdefault(int(row['object_rowid']),[]).append(row)
    ids=sorted({int(x['object_rowid']) for x in recs if str(x.get('object_rowid','')).isdigit()})
    con=sqlite3.connect(Path(args.labels).resolve().as_uri()+'?mode=ro',uri=True)
    con.row_factory=sqlite3.Row;labels={};rejections=[]
    for start in range(0,len(ids),800):
        chunk=ids[start:start+800]
        q='SELECT * FROM objects WHERE object_rowid IN ('+','.join('?' for _ in chunk)+')'
        for row in con.execute(q,chunk):
            row=dict(row);i=int(row['object_rowid'])
            if i in association_exclusions:
                rejections.append({'object_rowid':i,'reason':'ASSOCIATION_AMBIGUITY_EXCLUDED',
                                   'evidence':association_exclusions[i]})
            elif row['label'] not in ('AGN','STAR_FORMING_GALAXY','VARIABLE') or row['id_label_conflict'] or row['spatial_label_conflict']:
                rejections.append({'object_rowid':i,'reason':'UNKNOWN_OR_CONFLICTING_CATALOG_LABEL'})
            else:labels[i]=row
    con.close()
    uf=UnionFind(labels);bygroup={};byoid=defaultdict(set);oidpos=defaultdict(list)
    fileowners=defaultdict(lambda:defaultdict(set));request_urls=defaultdict(set)
    for i,l in labels.items():
        group=l['spatial_group_id']
        if group in bygroup:uf.union(i,bygroup[group])
        else:bygroup[group]=i
    edge_file=association_dir/'association_identity_edges.csv'
    association_edges_used=0
    if edge_file.is_file():
        with edge_file.open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                a=int(row['target_id_a']);b=int(row['target_id_b'])
                if a in labels and b in labels:
                    uf.union(a,b);association_edges_used+=1
    for rec in recs:
        i=int(rec.get('object_rowid',-1))
        if i not in labels:continue
        relative=str(rec['response_file']).replace('\\','/')
        path=(root/relative).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            rejections.append({'object_rowid':i,'reason':'MISSING_OR_OUTSIDE_RESPONSE_FILE','response_file':relative});continue
        for candidate in rec.get('oid_candidates',[]):
            oid=str(candidate.get('oid',''))
            sep=number(candidate.get('sep_arcsec'))
            if not oid or sep is None or sep>1.0:
                continue
            byoid[oid].add(i);fileowners[path][oid].add(i)
            request_urls[(path,oid)].add(rec.get('url',''))
            ra=number(candidate.get('ra'));dec=number(candidate.get('dec'))
            if ra is not None and dec is not None:oidpos[oid].append((ra,dec))
    for owners in byoid.values():
        owners=sorted(owners)
        for i in owners[1:]:uf.union(owners[0],i)
    active_ids=sorted({i for owners in byoid.values() for i in owners})
    # Conservatively merge close identities, so no coordinate alias leaks splits.
    if active_ids:
        unit=xyz([labels[i]['ra_deg'] for i in active_ids],[labels[i]['dec_deg'] for i in active_ids])
        for a,b in cKDTree(unit).query_pairs(2*math.sin(math.radians(1/3600)/2)):
            uf.union(active_ids[a],active_ids[b])
    oid_list=sorted(oidpos)
    if oid_list:
        pos=np.array([np.median(np.array(oidpos[o]),axis=0) for o in oid_list])
        unit=xyz(pos[:,0],pos[:,1])
        for a,b in cKDTree(unit).query_pairs(2*math.sin(math.radians(1/3600)/2)):
            uf.union(min(byoid[oid_list[a]]),min(byoid[oid_list[b]]))
    members=defaultdict(list)
    for i in active_ids:members[uf.find(i)].append(i)
    conflicting=set();canonical={};object_members={};object_oids=defaultdict(set)
    for leader,ii in members.items():
        labs={labels[i]['label'] for i in ii}
        if len(labs)!=1:
            conflicting.update(ii)
            rejections.append({'object_rowids':ii,'reason':'IDENTITY_GROUP_CLASS_CONFLICT','labels':sorted(labs)})
            continue
        object_id='obj_'+str(min(ii)).zfill(10)
        object_members[object_id]=sorted(ii)
        for i in ii:canonical[i]=object_id
    accepted_files={}
    for path,owners in fileowners.items():
        accepted={}
        for oid,ii in owners.items():
            cc={canonical[i] for i in ii if i in canonical}
            if len(cc)==1 and not any(i in conflicting for i in ii):
                accepted[oid]=next(iter(cc));object_oids[next(iter(cc))].add(oid)
        if accepted:accepted_files[path]=accepted
    # Actual OID/epoch duplicate conflicts are detected before any row is kept.
    seen_signatures={};conflict_keys=set();file_status=[];stats=Counter();readable_files={}
    for path,owners in sorted(accepted_files.items(),key=lambda x:str(x[0])):
        count=0;accepted_count=0
        try:
            for r in read_rows(path):
                count+=1
                if str(r.get('oid','')) not in owners:continue
                accepted_count+=1;k=measurement_key(r);sig=photometry_signature(r)
                if k in seen_signatures and seen_signatures[k]!=sig:conflict_keys.add(k)
                else:seen_signatures[k]=sig
            readable_files[path]=owners
            file_status.append({'path':str(path),'rows':count,'accepted_oid_rows':accepted_count,'status':'READ'})
        except Exception as exc:
            file_status.append({'path':str(path),'status':'READ_FAILED','error':repr(exc)})
    del seen_signatures
    raw_columns=['oid','expid','hjd','mjd','mag','magerr','catflags','filtercode','ra','dec','chi','sharp','filefracday',
                 'field','ccdid','qid','limitmag','magzp','magzprms','clrcoeff','clrcounc','exptime','airmass','programid']
    columns=['object_id','measurement_id','measurement_source','measurement_origin','ztf_oid','segment_id','band',
             'time_mjd','time_status','time_scale','mag','mag_err','flux','flux_err','quality_valid','invalid_reason',
             'magnitude_calibration','zero_point_added','source_response_file','source_response_row',
             'source_url','source_request_manifest','catflags_bit32768']+['raw_'+c for c in raw_columns]+[c for c in raw_columns if c not in ('oid','mag','magerr')]
    object_stats=defaultdict(Counter);oid_times=defaultdict(set);emitted=set()
    temp=out/'measurements.csv.gz.partial'
    with gzip.open(temp,'wt',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore');w.writeheader()
        for path,owners in sorted(readable_files.items(),key=lambda x:str(x[0])):
            for rn,r in enumerate(read_rows(path),start=1):
                oid=str(r.get('oid',''))
                if oid not in owners:continue
                k=measurement_key(r)
                if k in emitted:
                    stats['duplicate_rows_removed']+=1;continue
                emitted.add(k);object_id=owners[oid];reason=[]
                mjd=number(r.get('mjd'));mag=number(r.get('mag'));err=number(r.get('magerr'));flags=flags_integer(r.get('catflags'))
                if mjd is None:reason.append('MJD_NONFINITE_OR_MISSING')
                if mag is None:reason.append('MAG_NONFINITE_OR_MISSING')
                elif mag>50:reason.append('MAG_GT50_INCLUDING99')
                if err is None or err<=0:reason.append('MAGERR_NONPOSITIVE_OR_NONFINITE')
                if flags is None:reason.append('CATFLAGS_MISSING_OR_INVALID')
                elif flags&32768:reason.append('CATFLAGS_BIT32768')
                if k in conflict_keys:reason.append('CONFLICTING_DUPLICATE_MEASUREMENT')
                band={'zg':'g','zr':'r','zi':'i'}.get(str(r.get('filtercode','')),'unknown')
                if band=='unknown':reason.append('UNKNOWN_FILTER')
                valid=not reason
                row={c:r.get(c,'') for c in raw_columns if c not in ('oid','mag','magerr')}
                row.update({'object_id':object_id,'measurement_id':'ZTF:'+'|'.join(k),
                            'measurement_source':'IRSA_ZTF_PUBLIC_LIGHTCURVE','measurement_origin':'public_ztf_psf',
                            'ztf_oid':oid,'segment_id':oid,'band':band,'time_mjd':mjd,
                            'time_status':'OBSERVED_MJD' if mjd is not None else 'TIME_UNKNOWN','time_scale':'AS_PUBLISHED_MJD',
                            'mag':mag if mag is not None and mag<=50 else '', 'mag_err':err if err is not None and err>0 else '',
                            'flux':'','flux_err':'','quality_valid':valid,'invalid_reason':'|'.join(reason),
                            'magnitude_calibration':'AS_PUBLISHED_ZTF_PSF_MAG','zero_point_added':False,
                            'source_response_file':str(path.relative_to(root.resolve())),'source_response_row':rn,
                            'source_url':'https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves',
                            'source_request_manifest':'PUBLIC_RESPONSE_MANIFEST.json',
                            'catflags_bit32768':'' if flags is None else int(bool(flags&32768))})
                row.update({'raw_'+c:r.get(c,'') for c in raw_columns});w.writerow(row)
                stats['measurement_rows']+=1;stats['valid_measurements']+=int(valid)
                object_stats[object_id]['measurement_rows']+=1;object_stats[object_id]['valid_measurements']+=int(valid)
                if valid:oid_times[(object_id,band,oid)].add(mjd)
    temp.replace(out/'measurements.csv.gz')
    object_columns=['object_id','label','ra_deg','dec_deg','identity_group_id','spatial_group_id','label_source',
                    'source_catalog','catalog_object_rowids','catalog_object_keys','label_alias_count','ztf_oids','ztf_oid_count',
                    'label_source_records_json','label_conflict','measurement_rows','valid_measurements','max_primary_valid_epochs',
                    'lightcurve_5epoch_candidate','lightcurve_20epoch_candidate','coordinate_merge_policy']
    byclass=defaultdict(Counter)
    with (out/'objects.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=object_columns);w.writeheader()
        for object_id,ii in sorted(object_members.items()):
            if object_stats[object_id]['measurement_rows']==0:continue
            ll=[labels[i] for i in ii];first=ll[0];label=first['label']
            epochs=max([len(tt) for (o,b,oid),tt in oid_times.items() if o==object_id] or [0])
            provenance=[{k:l.get(k) for k in ('object_rowid','object_key','catalog','source_file','source_data_row','source_id','label_rule','raw_label','coord_epoch')} for l in ll]
            row={'object_id':object_id,'label':label,'ra_deg':first['ra_deg'],'dec_deg':first['dec_deg'],
                 'identity_group_id':object_id,'spatial_group_id':'|'.join(sorted({str(l['spatial_group_id']) for l in ll})),
                 'label_source':'|'.join(sorted({l['catalog'] for l in ll})),
                 'source_catalog':'|'.join(sorted({l['catalog'] for l in ll})),
                 'catalog_object_rowids':'|'.join(str(i) for i in ii),'catalog_object_keys':'|'.join(l['object_key'] for l in ll),
                 'label_alias_count':len(ii),'ztf_oids':'|'.join(sorted(object_oids[object_id])),
                 'ztf_oid_count':len(object_oids[object_id]),'label_source_records_json':json.dumps(provenance,ensure_ascii=False),
                 'label_conflict':False,'measurement_rows':object_stats[object_id]['measurement_rows'],
                 'valid_measurements':object_stats[object_id]['valid_measurements'],'max_primary_valid_epochs':epochs,
                 'lightcurve_5epoch_candidate':epochs>=5,'lightcurve_20epoch_candidate':epochs>=20,
                 'coordinate_merge_policy':'catalog spatial group + same actual ZTF OID + 1arcsec connected identity grouping'}
            w.writerow(row);byclass[label]['objects']+=1;byclass[label]['objects_20epoch_candidate']+=int(epochs>=20)
            byclass[label]['objects_5epoch_candidate']+=int(epochs>=5)
            byclass[label]['measurement_rows']+=row['measurement_rows'];byclass[label]['valid_measurements']+=row['valid_measurements']
    response_manifest=[]
    for path,owners in sorted(readable_files.items(),key=lambda x:str(x[0])):
        urls=sorted({u for oid in owners for u in request_urls[(path,oid)]})
        response_manifest.append({'source_response_file':str(path.relative_to(root.resolve())),
                                  'exact_request_urls':urls,'accepted_oid_object_ids':owners,
                                  'compressed_file_bytes':path.stat().st_size})
    (out/'PUBLIC_RESPONSE_MANIFEST.json').write_text(json.dumps(response_manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={'status':'NORMALIZED_REAL_PUBLIC_ZTF_ONLY','matched_request_records':len(recs),
             'matched_records_by_log':log_counts,'association_exclusion_file':str(exclusion_file),
             'association_exclusion_targets':len(association_exclusions),'association_identity_edges_used':association_edges_used,
             'incomplete_jsonl_records_ignored':incomplete,'source_response_files':file_status,
             'counts':dict(stats),'class_counts':{k:dict(v) for k,v in byclass.items()},
             'conflicting_measurement_keys':len(conflict_keys),'excluded_label_or_identity_records':rejections,
             'quality_policy':'finite published mag<=50, positive finite magerr, finite actual MJD, CATFLAGS bit32768 unset; raw invalid rows retained',
             'zero_point_added':False,'training_performed':False,
             'output_objects':str(out/'objects.csv'),'output_measurements':str(out/'measurements.csv.gz')}
    (out/'NORMALIZATION_SUMMARY.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('source_response_files','excluded_label_or_identity_records')},ensure_ascii=False),flush=True)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--acquisition',default='dataset_v1/work/acquisition')
    p.add_argument('--labels',default='dataset_v1/work/labels/label_catalog.sqlite')
    p.add_argument('--output',default='dataset_v1/work/existing/public_preview')
    normalize(p.parse_args())
