import pathlib,sys
sys.path.insert(0,str(pathlib.Path('dataset_v2/_deps').resolve()))
import pyarrow.parquet as pq
p=pathlib.Path('dataset_v2/cache/hats');frames=[]
for f in p.glob('epochs_batch_*.parquet'):
 if '.tmp.' in f.name:continue
 d=pq.read_table(f).to_pandas();frames.append(d)
 if not f.with_suffix('.csv.gz').exists():d.to_csv(f.with_suffix('.csv.gz'),index=False,compression='gzip')
import pandas as pd
d=pd.concat(frames);print('actual_unique_objects',d.object_id.nunique(),'actual_unique_segments',d.ztf_oid.nunique(),'rows',len(d),'bands',d.groupby('band').object_id.nunique().to_dict())
