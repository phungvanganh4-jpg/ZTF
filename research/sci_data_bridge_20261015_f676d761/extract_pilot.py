"""Twenty existing CCD1 r-reference rows only; no new association or fit.
Raw values stay on the server. MAG>50 is masked independently per method.
This extraction does not certify scientific readiness.
"""
import ast,collections,csv,io,json,math,os,pathlib,re,resource,struct,time,zipfile
from magnitude_mask import method_mask
ROOT=pathlib.Path(__file__).resolve().parent
assert str(ROOT)=='REDACTED_LOCAL_PATH/ztf_data_bridge_20261015_f676d761'
CAP=33554432
t0,c0=time.monotonic(),time.process_time()
prior=json.loads((ROOT/'IMAGE_LINK_EVIDENCE.json').read_text())
total=prior['source_bytes_cumulative']; read_start=total
evidence=json.loads((ROOT/'EVIDENCE_44.json').read_text())['records']
follow=json.loads((ROOT/'FOLLOW_EVIDENCE.json').read_text())['records']
npz_record=next(r for r in follow if r['mode']=='npz_schema')
source_record=next(r for r in follow if '/CCD01/' in r['path'] and r['path'].endswith('sources_r.csv'))
source_rows=list(csv.DictReader(io.StringIO(source_record['text'])))
assert len(source_rows)==20
class Counted(io.RawIOBase):
    def __init__(self,p):self.f=open(str(p),'rb',buffering=0);self.n=0
    def read(self,n=-1):
        global total
        if n<0:n=os.fstat(self.f.fileno()).st_size-self.f.tell()
        assert n>=0 and n+total<=CAP,'READ_CAP'
        b=self.f.read(n);self.n+=len(b);total+=len(b);return b
    def seek(self,*a):return self.f.seek(*a)
    def tell(self):return self.f.tell()
    def readable(self):return True
    def seekable(self):return True
    def close(self):self.f.close();super().close()
def finite_json(v):
    if isinstance(v,float) and not math.isfinite(v):return None
    if isinstance(v,dict):return {k:finite_json(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)):return [finite_json(x) for x in v]
    return v
def save(name,value):
    raw=json.dumps(finite_json(value),ensure_ascii=False,indent=2,allow_nan=False).encode()
    assert len(raw)+sum(p.stat().st_size for p in ROOT.iterdir() if p.is_file())<CAP,'OUTPUT_CAP'
    with (ROOT/name).open('xb') as f:f.write(raw)
def prefix_array(z,name):
    # NPY C-order first twenty source rows; never decompress the whole member.
    member=next(m for m in npz_record['members'] if m['name']==name+'.npy')
    with z.open(name+'.npy') as f:
        magic=f.read(8);w=2 if magic[6]==1 else 4
        n=int.from_bytes(f.read(w),'little');h=ast.literal_eval(f.read(n).decode('latin1'))
        assert h==member['npy_header'] or (list(h['shape'])==member['npy_header']['shape'] and h['descr']==member['npy_header']['descr'])
        assert not h['fortran_order']
        shape=h['shape'];count=1
        for n in shape[1:]:count*=n
        first=min(20,shape[0]) if shape else 1
        if name=='vars':first=shape[0]
        form={'<i4':'i','<i2':'h','|i1':'b','|b1':'?','<f4':'f','<f8':'d'}[h['descr']]
        length=first*count;raw=f.read(struct.calcsize(form)*length)
        vals=list(struct.unpack('<'+str(length)+form,raw))
        return [vals[i*count:(i+1)*count] for i in range(first)] if len(shape)>1 else vals
arrays={}
np=pathlib.Path(npz_record['path']);before=np.stat()
assert before.st_size==npz_record['stat']['size'] and before.st_mtime_ns==npz_record['stat']['mtime_ns']
f=Counted(np)
with zipfile.ZipFile(f) as z:
    for n in ['vars','source_id','ref_catalog_index','matched_index','qid','jd','match_ambiguous','time_axis_ambiguous','separation_arcsec','zeropoint_auto_ok','zeropoint_psf_ok']:
        arrays[n]=prefix_array(z,n)
npz_read=f.n;f.close();after=np.stat();assert before.st_mtime_ns==after.st_mtime_ns
assert arrays['source_id']==[int(x['source_id']) for x in source_rows]
assert arrays['ref_catalog_index']==[int(x['ref_catalog_index']) for x in source_rows]
manifest=next(r for r in evidence if '/CCD01/' in r['path'] and r['path'].endswith('manifest.csv'))
files={int(x['epoch']):x for x in csv.DictReader(io.StringIO(manifest['text'])) if x['band']=='r'}
base=pathlib.Path(manifest['path']).parent
def header(f):
    d={};cards=[]
    for _ in range(32):
        raw=f.read(2880);assert len(raw)==2880
        for i in range(0,2880,80):
            c=raw[i:i+80].decode('ascii');cards.append(c);key=c[:8].strip()
            if key=='END':return d,cards
            if c[8:10]=='= ':
                v=c[10:].split('/')[0].strip()
                if v.startswith("'"):v=v.strip("' ")
                elif v in ['T','F']:v=(v=='T')
                else:
                    try:v=int(v)
                    except ValueError:
                        try:v=float(v.replace('D','E'))
                        except ValueError:pass
                d[key]=v
    raise RuntimeError('HEADER_CAP')
measurement=[];catalog_reads=[]
for column,var in enumerate(arrays['vars']):
    cat=base/files[var]['output'];s0=cat.stat()
    assert s0.st_size==int(files[var]['output_bytes'])
    f=Counted(cat);h0,_=header(f);assert h0['NAXIS']==0
    h,cards=header(f);start=f.tell();width=h['NAXIS1'];assert width<1024 and h['XTENSION']=='BINTABLE'
    fields=[];offset=0
    for i in range(1,h['TFIELDS']+1):
        name=h['TTYPE'+str(i)];assert not name.upper().startswith('VIGNET')
        m=re.fullmatch(r'(\d*)([EDJIKB])',h['TFORM'+str(i)]);assert m
        repeat=int(m[1] or 1);form={'E':'f','D':'d','J':'i','I':'h','K':'q','B':'B'}[m[2]]
        size=struct.calcsize(form)*repeat
        fields.append((name,offset,repeat,form,h.get('TSCAL'+str(i),1),h.get('TZERO'+str(i),0),h.get('TNULL'+str(i))))
        offset+=size
    assert offset==width
    for sid in range(20):
        row=arrays['matched_index'][sid][column]
        rec=dict(legacy_source_id=sid,canonical_object_id=None,reference_catalog_index=arrays['ref_catalog_index'][sid],
            epoch_var=var,source_catalog=str(cat),parent_original=files[var]['source'],hdu=1,original_row_zero_based=row,
            historical_qid=arrays['qid'][sid][column],historical_jd_summary=arrays['jd'][sid][column],
            historical_match_ambiguous=arrays['match_ambiguous'][sid][column],historical_time_ambiguous=arrays['time_axis_ambiguous'][sid][column],
            historical_separation_arcsec=arrays['separation_arcsec'][sid][column],scientifically_qualified=False)
        if row<0:rec['status']='NO_HISTORICAL_MATCH';measurement.append(rec);continue
        assert row<h['NAXIS2'];f.seek(start+row*width);raw=f.read(width);assert len(raw)==width
        values={};null_fields=[]
        for name,off,count,fmt,scale,zero,null in fields:
            vv=list(struct.unpack_from('>'+str(count)+fmt,raw,off))
            if any(x==null or (isinstance(x,float) and not math.isfinite(x)) for x in vv):null_fields.append(name)
            vv=[None if x==null else x*scale+zero for x in vv]
            values[name]=vv[0] if count==1 else vv
        masks={}
        for method in ['AUTO','PSF']:
            masks[method]=method_mask(values['MAG_'+method])
        for a,v in enumerate(values['MAG_APER']):masks['APER_'+str(a)]=method_mask(v)
        rec.update(status='RAW_CANDIDATE_ONLY',raw=values,source_nonfinite_or_null_fields=null_fields,method_masks=masks,
            historical_ingest_calibration_ok={m:arrays['zeropoint_'+m.lower()+'_ok'][sid][column] for m in ['AUTO','PSF']})
        measurement.append(rec)
    s1=cat.stat();assert (s0.st_size,s0.st_mtime_ns,s0.st_ino)==(s1.st_size,s1.st_mtime_ns,s1.st_ino)
    catalog_reads.append(dict(path=str(cat),header_bytes=start,source_bytes_read=f.n,rows_read=sum(x>=0 for x in [arrays['matched_index'][i][column] for i in range(20)]),unchanged_during_read=True))
    f.close()
save('PILOT_RAW_MASKED_SERVER_ONLY.json',dict(scope='20 historical source IDs from CCD1 r, all 21 indexed windows; candidate-only; no science qualification',source_npz=str(np),sources=source_rows,measurements=measurement))
# Existing exposure metadata: reconstruct candidates, not claim actual coadd inputs.
exposures=list(csv.DictReader(io.StringIO((ROOT/'metadata_10.txt').read_text(encoding='utf-8-sig'))))
groups=list(csv.DictReader(io.StringIO((ROOT/'metadata_9.txt').read_text(encoding='utf-8-sig'))))
window_stats=[];seen={};overlap=[]
for var,g in enumerate(groups):
    selected=[x for x in exposures if float(g['start_jd'])<=float(x['obsjd'])<float(g['end_jd'])]
    for x in selected:
        if x['filename'] in seen and seen[x['filename']]!=var:overlap.append(x['filename'])
        seen[x['filename']]=var
    window_stats.append(dict(var=var,start_jd=g['start_jd'],end_jd=g['end_jd'],candidate_rows=len(selected),
        declared_closed_rows=int(g['num_r']),per_qid=dict(collections.Counter(x['qid'] for x in selected)),
        unique_visit_count=len(set(x['filefracday'] for x in selected))))
counts={}
for method in ['AUTO','PSF']+['APER_'+str(i) for i in range(6)]:
    cc=collections.Counter();per=collections.Counter();historical_cal=collections.Counter()
    for r in measurement:
        if 'raw' not in r:continue
        mask=r['method_masks'][method];cc['matched_measurements']+=1
        if 'USER_MAG_GT_50' in mask['reasons']:cc['excluded_mag_gt50']+=1
        if 'MAG_NONFINITE_OR_MISSING' in mask['reasons']:cc['excluded_nonfinite_missing']+=1
        if not mask['excluded']:
            cc['magnitude_rule_pass']+=1;per[r['legacy_source_id']]+=1
            if method in ['AUTO','PSF'] and r['historical_ingest_calibration_ok'][method]:historical_cal[r['legacy_source_id']]+=1
    counts[method]=dict(cc,sources_ge10_mag_pass=sum(n>=10 for n in per.values()),sources_with_any_mag_pass=len(per),
        max_epochs_also_historical_ingest_cal_ok=max(historical_cal.values(),default=0),scientifically_qualified_sources=0)
summary=dict(status='PILOT_EXTRACTED_BUT_SCIENCE_GATES_UNRESOLVED',pilot_sources=20,indexed_windows=21,
    matched_source_window_rows=sum('raw' in r for r in measurement),unmatched_source_window_rows=sum('raw' not in r for r in measurement),
    counts_by_method=counts,population_remaining_after_new_mask='UNKNOWN; bounded pilot only, no population rescan',
    certified_usable_sources=0,true_usable_population='UNKNOWN',raw_values_retained=True,zero_mag_arithmetic_applied=False,
    blockers=['canonical identity with SCI validated association absent','actual coadd exposure members and per-object opportunity/weights unverified','relative calibration and shared-reference covariance not SCI-qualified','reliable labels absent'],
    exposure_metadata=dict(rows=len(exposures),filtercode_counts=dict(collections.Counter(x['filtercode'] for x in exposures)),
        fid_counts=dict(collections.Counter(x['fid'] for x in exposures)),field_counts=dict(collections.Counter(x['field'] for x in exposures)),
        candidate_cross_window_duplicate_filenames=len(overlap),weighted_members_actual=False,windows=window_stats),
    read_detail=dict(npz_prefix_compressed_bytes=npz_read,catalogs=catalog_reads),
    source_bytes_this_call=total-read_start,source_bytes_cumulative=total,cpu_seconds=time.process_time()-c0,
    wall_seconds=time.monotonic()-t0,maxrss_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    scientific_downloads=0,H='UNKNOWN',fits=0)
save('PILOT_SUMMARY.json',summary)
print(json.dumps({k:summary[k] for k in ['status','pilot_sources','matched_source_window_rows','source_bytes_cumulative','cpu_seconds','wall_seconds','maxrss_KiB']}),flush=True)
