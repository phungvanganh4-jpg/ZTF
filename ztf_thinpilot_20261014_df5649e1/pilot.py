"""Read-only FITS pilot. Python 3.6 / Astropy 4.1 / NumPy 1.19 compatible.
Exactly one whitelisted source per invocation; at most first 1000 rows.
Never access VIGNET data, copy structured records, filter, calibrate or train.
"""
import os, sys, json, csv, math, time, resource, signal, hashlib, traceback
from pathlib import Path
from collections import Counter

ROOT = Path('REDACTED_LOCAL_PATH/')
OUT = Path(os.environ['RUN']).resolve()
assert OUT.parent == ROOT and OUT.name.startswith('ztf_thinpilot_20261014_')
CCD = int(sys.argv[1]); assert CCD in (2, 6)
SOURCE = ROOT / ('CCD%d' % CCD) / ('ccd%d_g_coadd_var_0_ztf_coadd_WEIGHTED.cat.fits' % CCD)
EXPECTED_SIZE, EXPECTED_ROWS = {2: (288936000, 56166), 6: (277568640, 53956)}[CCD]
PREFIX = 'ccd%d' % CCD
LIMIT = 1000
CHUNK = 64
STATUS = 'SEMANTICS_PENDING'
LABEL = 'UNLABELED'
START = time.monotonic()
signal.alarm(60)

def save(name, obj):
    p = OUT / name
    assert p.parent == OUT
    with p.open('x', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)

def stat_input():
    s = SOURCE.stat()
    return {'bytes': s.st_size, 'mtime_ns': s.st_mtime_ns,
            'inode': s.st_ino, 'device': s.st_dev}

def io_stats():
    try:
        with open('/proc/self/io') as f:
            return dict((k, int(v)) for k, v in (line.split(':') for line in f))
    except Exception as e:
        return {'unavailable': str(e)}

def digest_row(h, row):
    # JSON text of native Python numerical values is stable for this process.
    # NaN/Inf are represented as explicit strings before hashing, not dropped.
    canonical = [v.hex() if isinstance(v, float) else str(v) for v in row]
    h.update(json.dumps(canonical, separators=(',', ':')).encode('utf-8'))
    h.update(b'\n')

def new_stats():
    return dict(read_count=0, nan=0, posinf=0, neginf=0, nonfinite=0,
                zero=0, negative=0, finite_min=None, finite_max=None,
                suspicious_sentinel_counts={}, abs_ge_1e20=0,
                declared_null_count=0, semantic_missing_rule='UNKNOWN')

SUSPECTS = (-9999, -999, -99, 99, 999, 9999)

def update_stats(s, value):
    s['read_count'] += 1
    if math.isnan(value): s['nan'] += 1
    elif math.isinf(value): s['posinf' if value > 0 else 'neginf'] += 1
    else:
        s['zero'] += int(value == 0)
        s['negative'] += int(value < 0)
        s['abs_ge_1e20'] += int(abs(value) >= 1e20)
        s['finite_min'] = value if s['finite_min'] is None else min(value, s['finite_min'])
        s['finite_max'] = value if s['finite_max'] is None else max(value, s['finite_max'])
        if value in SUSPECTS:
            key = str(int(value))
            s['suspicious_sentinel_counts'][key] = s['suspicious_sentinel_counts'].get(key, 0) + 1
    s['nonfinite'] = s['nan'] + s['posinf'] + s['neginf']

NAMES = ('X_IMAGE Y_IMAGE XWIN_IMAGE YWIN_IMAGE X_WORLD Y_WORLD XWIN_WORLD YWIN_WORLD '
         'FLUX_AUTO FLUXERR_AUTO FLUX_PSF FLUXERR_PSF MAG_APER MAGERR_APER MAG_AUTO '
         'MAGERR_AUTO MAG_PSF MAGERR_PSF MAG_BEST BACKGROUND FWHM_IMAGE FLAGS '
         'ELONGATION FLUX_RADIUS ERRAWIN_IMAGE ERRBWIN_IMAGE ERRTHETAWIN_IMAGE '
         'FLAGS_WEIGHT SNR_WIN VIGNET CLASS_STAR zero_mag_0 zero_mag_1 zero_mag_2 '
         'zero_mag_3 zero_mag_4 zero_mag_5 zero_mag_auto zero_mag_psf').split()
FORMS = ['E','E','D','D','D','D','D','D','E','E','E','E','6E','6E','E','E','E','E',
         'E','E','E','I','E','E','E','E','E','I','E','1225E','E'] + ['D']*8
UNITS = ['pix','pix','pix','pix','deg','deg','deg','deg','count','count','count','count',
         'mag','mag','mag','mag','mag','mag','mag','count','pix',None,None,'pix','pix',
         'pix','deg',None,None,'count',None] + [None]*8
DIMS = [None]*39
DIMS[12] = DIMS[13] = '(6)'; DIMS[29] = '(35,35)'
EXPECTED = [dict(name=n, format=f, unit=u, dim=d, bscale=None, bzero=None, null=None)
            for n,f,u,d in zip(NAMES,FORMS,UNITS,DIMS)]

report = {'source_file': str(SOURCE), 'max_rows': LIMIT, 'chunk_rows': CHUNK,
          'status': 'STARTED', 'rows_read': 0, 'rows_written': 0,
          'semantic_status': STATUS, 'label_status': LABEL, 'failure': None}
before = stat_input()
save(PREFIX+'_start.json', dict(report, input_before=before))
assert resource.getrlimit(resource.RLIMIT_AS) == (1073741824,1073741824)
assert resource.getrlimit(resource.RLIMIT_CPU) == (60,60)
IO_START = io_stats()
try:
    assert before['bytes'] == EXPECTED_SIZE, 'Input size mismatch'
    assert (OUT/'SEMANTICS.json').is_file(), 'Stage A record is required before conversion'
    for tail in ('_thin.csv','_header.json','_dictionary.json','_quality.json','_run.json'):
        assert not (OUT/(PREFIX+tail)).exists(), 'Output already exists: '+tail
    import numpy as np
    import astropy
    from astropy.config import set_temp_config, set_temp_cache
    with set_temp_config(str(OUT/'config'), delete=False), set_temp_cache(str(OUT/'cache'), delete=False):
        from astropy.io import fits
        report['environment'] = {'python': sys.version, 'numpy': np.__version__,
            'astropy': astropy.__version__, 'thread_count': len(os.listdir('/proc/self/task')),
            'as_limit': list(resource.getrlimit(resource.RLIMIT_AS)),
            'cpu_limit': list(resource.getrlimit(resource.RLIMIT_CPU)),
            'wall_limit_seconds': 60, 'bytecode_disabled': sys.dont_write_bytecode,
            'tmpdir': os.environ.get('TMPDIR'), 'config_dir': str(OUT/'config'),
            'cache_dir': str(OUT/'cache')}
        assert report['environment']['thread_count'] == 1
        assert sys.dont_write_bytecode
        with fits.open(str(SOURCE), mode='readonly', memmap=True, lazy_load_hdus=False,
                       checksum=False) as hdul:
            assert len(hdul) == 2 and isinstance(hdul[1], fits.BinTableHDU), 'HDU mismatch'
            assert hdul[0].header.get('NAXIS') == 0, 'Primary HDU mismatch'
            hdu = hdul[1]
            h = hdu.header
            assert (h.get('EXTNAME'), h.get('NAXIS2'), h.get('TFIELDS'), h.get('NAXIS1')) == (
                'OBJECTS', EXPECTED_ROWS, 39, 5144), 'Table structure mismatch'
            actual = [dict(name=c.name, format=str(c.format), unit=c.unit or None,
                          dim=c.dim or None, bscale=c.bscale, bzero=c.bzero, null=c.null)
                      for c in hdu.columns]
            save(PREFIX+'_header.json', {'actual':actual, 'expected':EXPECTED,
                 'headers':[x.header.tostring(sep='\n') for x in hdul]})
            assert actual == EXPECTED, 'Column definitions mismatch; STOP'
            assert not any(('%s%d' % (key,i)) in h for i in range(1,40)
                           for key in ('TSCAL','TZERO','TNULL')), 'Unexpected scaling/null cards'
            report['schema_matches_historical_report'] = True
            report['table_rows_header'] = EXPECTED_ROWS
            report['input_logical_row_bytes'] = 5144
            report['retained_logical_row_bytes'] = 244
            metadata = ['source_file','source_row0','record_id','semantic_status','label_status']
            fields = []
            for c in actual:
                if c['name'] == 'VIGNET': continue
                count = 6 if c['name'] in ('MAG_APER','MAGERR_APER') else 1
                for index in range(count):
                    fields.append(dict(c, output_name=c['name']+('_%d'%index if count>1 else ''),
                        array_index0=index if count>1 else None,
                        numeric_type={'E':'float32','D':'float64','I':'int16'}[c['format'][-1]],
                        conversion='none; native numerical value serialized in CSV',
                        semantic_unit_status='header-defined' if c['unit'] else 'UNKNOWN'))
            assert len(fields) == 48
            save(PREFIX+'_dictionary.json', {'source_file':str(SOURCE),'source_hdu':'OBJECTS',
                'array_index_base':0, 'array_definition':'MAG_APER, MAGERR_APER: 6E TDIM=(6)',
                'aperture_physical_mapping':'UNCONFIRMED; do not infer radius',
                'raw_fields':fields, 'excluded':'VIGNET; never indexed or copied',
                'metadata':{'source_file':'absolute input path','source_row0':'original zero-based row',
                    'record_id':'absolute source path + #OBJECTS:row0= + row; measurement-only ID',
                    'semantic_status':STATUS,'label_status':LABEL},
                'not_applied':['zero point','row filtering','sentinel replacement','coordinate transforms',
                               'crossmatching','object labels','time or colour features']})
            stats = dict((f['output_name'],new_stats()) for f in fields)
            flags = dict((name,Counter()) for name in ('FLAGS','FLAGS_WEIGHT'))
            csv_header = metadata + [f['output_name'] for f in fields]
            source_digest = hashlib.sha256()
            csvpath = OUT/(PREFIX+'_thin.csv')
            with csvpath.open('x',newline='',encoding='utf-8') as stream:
                writer = csv.writer(stream,lineterminator='\n'); writer.writerow(csv_header)
                for lo in range(0,min(LIMIT,EXPECTED_ROWS),CHUNK):
                    hi = min(lo+CHUNK,LIMIT,EXPECTED_ROWS)
                    # Field first, small row slice second; no structured-record copy.
                    blocks = dict((c['name'],hdu.data.field(c['name'])[lo:hi])
                                  for c in actual if c['name'] != 'VIGNET')
                    for j in range(hi-lo):
                        row0 = lo+j
                        record_id = str(SOURCE)+'#OBJECTS:row0='+str(row0)
                        row = [str(SOURCE),row0,record_id,STATUS,LABEL]
                        for field in fields:
                            value = blocks[field['name']][j]
                            if field['array_index0'] is not None: value = value[field['array_index0']]
                            value = int(value) if field['numeric_type']=='int16' else float(value)
                            row.append(value); update_stats(stats[field['output_name']],value)
                            if field['name'] in flags: flags[field['name']][value] += 1
                        report['rows_read'] += 1
                        writer.writerow(row); digest_row(source_digest,row)
                        report['rows_written'] += 1
                    stream.flush()
                    print(json.dumps({'event':'chunk','ccd':CCD,'rows':report['rows_written']}),flush=True)
                    del blocks
            # Verify every exported value using a streaming CSV readback. No source reread.
            check_digest = hashlib.sha256(); verified = 0
            with csvpath.open(newline='',encoding='utf-8') as f:
                reader=csv.reader(f); assert next(reader)==csv_header
                for r in reader:
                    assert len(r)==len(csv_header)
                    row=r[:5]; row[1]=int(row[1]); assert row[1]==verified
                    assert row[0]==str(SOURCE) and row[2]==str(SOURCE)+'#OBJECTS:row0='+str(verified)
                    assert row[3:]==[STATUS,LABEL]
                    row += [int(v) if field['numeric_type']=='int16' else float(v)
                            for v,field in zip(r[5:],fields)]
                    digest_row(check_digest,row); verified+=1
            assert verified==report['rows_written']==min(LIMIT,EXPECTED_ROWS)
            assert source_digest.hexdigest()==check_digest.hexdigest(), 'CSV numerical roundtrip failed'
            report['csv_roundtrip']={'rows_verified':verified,'all_values_equal':True,
                'canonical_values_sha256':source_digest.hexdigest()}
            flag_qc={}
            for name,counter in flags.items():
                flag_qc[name]={'raw_frequencies':dict((str(k),v) for k,v in sorted(counter.items())),
                    'set_bit_counts_uint16':dict((str(bit),sum(n for val,n in counter.items()
                        if (val & 65535) & (1<<bit))) for bit in range(16)),
                    'definition':'UNKNOWN; no filtering based on flags'}
            errors={name:{'negative':s['negative'],'zero':s['zero'],'nonfinite':s['nonfinite']}
                    for name,s in stats.items() if 'ERR' in name}
            save(PREFIX+'_quality.json', {'scope':'first 1000 rows only; not representative',
                'fields':stats,'flags':flag_qc,'error_field_diagnostics':errors,
                'sentinel_policy':'exact candidate values only, not confirmed invalid; retained',
                'coordinate_policy':'numeric range and nonfinite checks only; units deg from header',
                'negative_flux_policy':'counted separately; retained',
                'class_star_policy':'original measurement, not a class label',
                'missing_policy':'NaN and nonfinite counted; no TNULL; semantic missing rules unknown'})
            report['status']='SUCCESS'
except Exception as ex:
    report['status']='FAILED'; report['failure']=repr(ex)
    traceback.print_exc()
finally:
    report['input_before']=before; report['input_after']=stat_input()
    report['input_size_mtime_unchanged']=report['input_after']==before
    if not report['input_size_mtime_unchanged']:
        report['status']='FAILED'; report['failure']='input stat changed'
    end_io=io_stats()
    report['resource']={'elapsed_s':time.monotonic()-START,
        'max_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'user_cpu_s':resource.getrusage(resource.RUSAGE_SELF).ru_utime,
        'system_cpu_s':resource.getrusage(resource.RUSAGE_SELF).ru_stime,
        'io_start':IO_START,'io_end':end_io,
        'io_delta':dict((k,end_io[k]-v) for k,v in IO_START.items()
                        if isinstance(v,int) and isinstance(end_io.get(k),int)),
        'io_caveat':'process counters; page cache/filesystem may affect read_bytes; no speedup claim'}
    report['rows_skipped']=0
    report['output_csv_bytes']=(OUT/(PREFIX+'_thin.csv')).stat().st_size if (OUT/(PREFIX+'_thin.csv')).exists() else 0
    save(PREFIX+'_run.json',report)
    print(json.dumps(report,ensure_ascii=False),flush=True)
sys.exit(0 if report['status']=='SUCCESS' else 1)
