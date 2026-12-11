"""Read-only future resume gate. No rewriting, cleanup, or automatic retry."""
import os,json,sys
from queue_core import *
run=os.environ['RUN']; assert os.getcwd()==run and run.startswith('REDACTED_LOCAL_PATH/ztf_queued_20261015_')
assert resource.getrlimit(resource.RLIMIT_AS)==(AS,AS)
c=readjson('DATA_CONTRACT.json'); d=readjson('DRY_RUN.json')
assert sha('DATA_CONTRACT.json')==d['data_contract_sha256']
assert sha('CLEANING_RULES.json')==d['rules_sha256'] and c['version']==VERSION
out=[]
for e in c['files']:
    i=e['file_id']; p='result_%02d.json'%i
    if not os.path.exists(p):
        out.append(dict(file_id=i,status='STOP_UNACCEPTED_OR_PARTIAL_NO_OVERWRITE')); continue
    r=readjson(p); assert sig(e['path'])==e['stat']==r['input_stat_after']
    assert r['output_rows']==e['rows'] and r['rules_sha256']==d['rules_sha256']
    pos=0
    with open('checkpoints_%02d.jsonl'%i) as f:
        for line in f:
            ck=json.loads(line); assert ck['version']==VERSION and ck['row_start']==pos
            assert ck['input_stat']==e['stat'] and ck['rules_sha256']==d['rules_sha256']
            pos=ck['row_end_exclusive']
    assert pos==e['rows']
    for a in r['outputs']:
        assert os.stat(a['path']).st_size==a['bytes'] and sha(a['path'])==a['sha256']
    out.append(dict(file_id=i,status='VERIFIED_COMPLETE_SKIP_REPROCESSING'))
print(json.dumps(out))
