"""Reuse generated cache only; never reread the original contract or science files."""
import hashlib
import json
import os
import resource
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OLD = Path('REDACTED_LOCAL_PATH/ztf_sci_s0s1_20261015_5uk6a319')
START, CPU = time.monotonic(), time.process_time()


def sha(raw): return hashlib.sha256(raw).hexdigest()


def total(path): return sum(p.stat().st_size for p in path.iterdir() if p.is_file())


def dump(name, value):
    raw = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode()
    v = os.statvfs(ROOT)
    assert v.f_bavail*v.f_frsize >= 10737418240
    assert total(OLD)+total(ROOT)+len(raw) <= 16777216
    with (ROOT/name).open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())


def walk(value, pointer=''):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, pointer+'/'+str(key).replace('~','~0').replace('/','~1'))
    elif isinstance(value, list):
        for i, child in enumerate(value): yield from walk(child, pointer+'/'+str(i))
    else:
        yield pointer, value


assert ROOT.parent == Path('REDACTED_LOCAL_PATH/') and ROOT.name == 'ztf_s0s1_repair_20261015_9f97ac72'
assert 0 < resource.getrlimit(resource.RLIMIT_AS)[0] <= 1073741824
assert 0 < resource.getrlimit(resource.RLIMIT_CPU)[0] <= 5
raw = (OLD/'S1_EVIDENCE.json').read_bytes()
assert sha(raw) == 'bb7e6dd69162bf0b29633b23915b5886a6d27a28ab9d34038cf641181b330632'
cache = json.loads(raw)
details = []
for record in cache['evidence']:
    if record['id'] not in (5, 9, 10, 11, 12, 13, 14): continue
    item = {'record_id': record['id'], 'source_path': record['path'], 'source_sha256': record.get('sha256'),
            'status': 'CACHED_REFERENCE_ONLY_NO_NEW_SOURCE_READ'}
    if record['id'] in (13,14):
        item['csv_text'] = record['text']
    else:
        data = json.loads(record['text'])
        item['top_level_keys'] = list(data)
        item['exact_pointer_values'] = []
        for pointer, value in walk(data):
            # All calibration/ingest/slim references and current_products paths,
            # plus version/runtime/semantic facts. Never follow a referenced path.
            if record['id'] == 5 or any(key in pointer.lower() for key in
                    ('calibration','ingest','slim','current_products','run_signature','source_root','runtime','preflight')):
                item['exact_pointer_values'].append({'json_pointer': pointer, 'raw_value': value})
    details.append(item)
dump('CACHE_STRUCTURED_DETAILS.json', {'scope': 'CACHED_SOURCE_REFERENCE_VIEW_NOT_NEW_SCIENTIFIC_VERIFICATION',
    'cache_path': str(OLD/'S1_EVIDENCE.json'), 'cache_sha256': sha(raw), 'cache_bytes_reused_this_call': len(raw),
    'new_original_source_bytes': 0, 'details': details})
dump('SUPPLEMENT_RESOURCE_PLAN.json', {'previous_CPU_charge': 220, 'previous_wall_charge': 220,
    'calls': [{'id':1,'purpose':'bootstrap','cpu_cap':5,'wall_cap':10},
              {'id':2,'purpose':'verify_script_and_read_contract_once','cpu_cap':30,'wall_cap':60},
              {'id':3,'purpose':'cached_pointer_details_and_manifest','cpu_cap':5,'wall_cap':10},
              {'id':4,'purpose':'final_manifest_verification','cpu_cap':5,'wall_cap':10,'status_at_write':'RESERVED_NOT_YET_EXECUTED'}],
    'additional_supervision_CPU_reserve':10, 'cumulative_CPU_charge_including_reserved_verification':275,
    'cumulative_controlled_wall_upper_including_reserved_verification':310,
    'source_text_cumulative':995294,'science_rows':0,'fits':0,'science_downloads':0,'history_upper_H':'UNKNOWN',
    'directory_old_bytes':total(OLD), 'per_process_AS_cap':1073741824,
    'portal_UI_backend_overhead':'NOT_SEPARATELY_METERED; controlled limits apply to submitted audit processes',
    'finalizer_CPU_seconds_to_this_checkpoint':time.process_time()-CPU,
    'finalizer_wall_seconds_to_this_checkpoint':time.monotonic()-START,
    'finalizer_maxrss_KiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
files = []
for p in sorted(ROOT.iterdir()):
    assert p.is_file() and not p.is_symlink()
    payload = p.read_bytes()
    files.append({'path':p.name,'bytes':len(payload),'sha256':sha(payload)})
dump('FINAL_SERVER_MANIFEST.json', {'files':files,'excludes':['FINAL_SERVER_MANIFEST.json','FINAL_VERIFICATION.json'],
    'reason':'self-reference and subsequent verification receipt', 'old_files_modified':False})
print(json.dumps({'status':'FINALIZER_COMPLETE','files':len(files),'manifest_sha256':sha((ROOT/'FINAL_SERVER_MANIFEST.json').read_bytes()),
    'old_plus_new_bytes':total(OLD)+total(ROOT),'cpu_seconds':time.process_time()-CPU,'wall_seconds':time.monotonic()-START}))
