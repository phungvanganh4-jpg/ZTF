"""Compact receipt-level progress; final epoch counts use the canonical snapshot."""
from pathlib import Path
import json
import pandas as pd
R=Path(__file__).resolve().parents[1]
def rr(p):
    if not p.exists():return []
    a=[]
    for l in p.read_text(encoding='utf8').splitlines():
        try:a.append(json.loads(l))
        except json.JSONDecodeError:pass
    return a
base=pd.read_csv(R/'baseline_v1/measurement_coverage.csv')
old=pd.read_csv(R/'baseline_v1/objects.csv')
good=set(base.loc[base.valid_mag_rows>0,'object_id'])
channels={}
for name,path in [('single','work/api/requests.jsonl'),('sky','work/api_sky/requests.jsonl'),('bulk','work/api_bulk/objects.jsonl'),('sky_retry','work/api_sky_bulk_retry/objects.jsonl')]:
    records=rr(R/path)
    ids={v['object_id'] for v in records if v.get('status')=='COMPLETE' and v.get('valid_rows',0)>0}
    channels[name]=len(ids);good|=ids
h={v['object_id'] for rec in rr(R/'work/acquisition/hats_batches.jsonl') if rec.get('status')=='COMPLETE' for v in rec.get('object_details',[]) if v.get('n_valid',0)>0}
channels['hats']=len(h);good|=h
old['real_epochs_received']=old.object_id.isin(good)
out={'unique_ids_with_actual_valid_epochs_receipted':len(good),'old4980_with_valid_epochs':int(old.real_epochs_received.sum()),'old4980_remaining':int((~old.real_epochs_received).sum()),'old_by_class':old.groupby('label').real_epochs_received.sum().astype(int).to_dict(),'channels_before_union':channels,'warning':'Receipt-level progress, not final epoch/split certification; overlap removed by object ID. Final release collector resolves segment representations.'}
print(json.dumps(out,ensure_ascii=False))
(R/'RUN_PROGRESS.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
state={'status':'ACTIVE','baseline_objects':4980,'baseline_local_epoch_objects':185,'baseline_measurement_rows':63807,'receipted_actual_epoch_objects':len(good),'old_objects_with_valid_epochs':int(old.real_epochs_received.sum()),'training_performed':False,'current_stage':'Complete official multi-ID old-object acquisition, bounded network retry, then canonical final release','published_release':json.loads((R/'CURRENT_RELEASE.json').read_text(encoding='utf8')),'hats_soft_boundary_bytes':5368709120,'historical_download_H':'UNKNOWN'}
(R/'RUN_STATE.json').write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf8')
