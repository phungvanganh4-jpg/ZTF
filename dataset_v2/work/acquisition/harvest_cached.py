"""Extract newly matched targets from existing HATS ranges, strictly offline."""
import json,pathlib,sys
import hats_acquire as h
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

def no_network(*args,**kwargs):raise RuntimeError('RANGE_NOT_CACHED_OFFLINE_ONLY')
h.get=no_network
old=pd.read_csv(h.ROOT.parent/'dataset_v1'/'objects.csv',dtype={'primary_ztf_oid':str})
targets=pd.concat([old,h.new_targets()],ignore_index=True)
known=set()
for path in h.CACHE.glob('epochs_batch_*.parquet'):
    if '.tmp.' in path.name:continue
    known.update(pq.read_table(path,columns=['ztf_oid'])['ztf_oid'].to_pylist())
targets=targets[~targets.primary_ztf_oid.isin(known)]
want=np.asarray(targets.primary_ztf_oid.astype('int64'))
total=0
for meta in (h.CACHE/'ranges').glob('*/metadata_*.json'):
    info=json.loads(meta.read_text());fi=int(meta.stem.split('_')[-1]);folder=meta.parent
    remote=h.RangeFile(info['url'],folder/f'file{fi}',info['size'])
    try:pf=pq.ParquetFile(remote,pre_buffer=False)
    except RuntimeError:continue
    for rg in range(pf.metadata.num_row_groups):
        try:
            ids=pf.read_row_group(rg,columns=['objectid'],use_threads=False)['objectid'].to_numpy()
            if not np.isin(ids,want).any():continue
            table=pf.read_row_group(rg,columns=h.COLS,use_threads=False)
            name=f'enrich_{folder.name}_f{fi}_rg{rg}'
            if (h.CACHE/f'epochs_batch_{name}.parquet').exists():
                name += '_'+str(len(known))
            out=h.emit(table,targets,name,info['url'],rg);total+=out['objects']
            print('OFFLINE_ENRICH',name,out['objects'],out['rows'],flush=True)
            if out['objects']:
                used={x['ztf_oid'] for x in out['object_details']};known.update(used)
                targets=targets[~targets.primary_ztf_oid.isin(known)];want=np.asarray(targets.primary_ztf_oid.astype('int64'))
        except RuntimeError:continue
print('OFFLINE_ENRICH_TOTAL',total,flush=True)
