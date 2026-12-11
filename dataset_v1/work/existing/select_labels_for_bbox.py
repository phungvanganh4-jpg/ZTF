"""Local crop of real label-index coordinates to existing-cache degree bboxes.
No server access or downloads. Output rows are CANDIDATES, not matched objects.
"""
import argparse
import csv
import json
import sqlite3
from pathlib import Path
import numpy as np

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--bbox',required=True)
    p.add_argument('--index',required=True)
    p.add_argument('--sqlite',required=True)
    p.add_argument('--output',required=True)
    a=p.parse_args()
    b=json.loads(Path(a.bbox).read_text(encoding='utf-8'))
    x=np.load(a.index,allow_pickle=False)
    ra=x['ra_deg'];dec=x['dec_deg'];good=~x['label_conflict'].astype(bool)
    chosen=np.zeros(len(ra),dtype=bool)
    counts=[]
    for f in b['files']:
        # Small crop-only padding admits edge matches and neighboring aliases;
        # scientific matching remains fixed at one arcsecond on the server.
        dd=3.0/3600
        dr=dd/max(0.01,np.cos(np.deg2rad(max(abs(f['dec_min']),abs(f['dec_max'])))))
        in_dec=(dec>=f['dec_min']-dd)&(dec<=f['dec_max']+dd)
        if f['ra_max']-f['ra_min']>180:
            in_ra=np.ones(len(ra),dtype=bool)
        else:
            in_ra=(ra>=f['ra_min']-dr)&(ra<=f['ra_max']+dr)
        here=good&in_ra&in_dec
        chosen|=here
        counts.append({'file_id':f['file_id'],'candidate_catalog_rows':int(here.sum())})
    # Bring all conflict-free aliases for an admitted identity group, avoiding
    # arbitrary catalog-first identity changes at crop boundaries.
    gids=np.unique(x['spatial_group_id'][chosen])
    chosen=good&np.isin(x['spatial_group_id'],gids)
    rowids=x['object_rowid'][chosen]
    columns=['object_rowid','object_key','label','ra_deg','dec_deg','spatial_group_id',
             'catalog','source_file','source_data_row','source_id','label_rule',
             'id_label_conflict','spatial_label_conflict']
    out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(Path(a.sqlite).resolve().as_uri()+'?mode=ro',uri=True)
    emitted=0
    with out.open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(columns)
        for start in range(0,len(rowids),800):
            ids=[int(v) for v in rowids[start:start+800]]
            query='SELECT '+','.join(columns)+' FROM objects WHERE object_rowid IN ('+','.join('?' for _ in ids)+') ORDER BY object_rowid'
            rows=con.execute(query,ids).fetchall()
            w.writerows(rows);emitted+=len(rows)
    con.close()
    summary={'status':'CANDIDATES_ONLY_NOT_MATCHED_TRAINING_OBJECTS',
             'candidate_catalog_rows':emitted,'candidate_identity_groups':int(len(gids)),
             'files':counts,'output':str(out),'output_bytes':out.stat().st_size,
             'output_is_scientific_training_sample_count':False}
    with out.with_suffix(out.suffix+'.summary.json').open('x',encoding='utf-8') as f:
        json.dump(summary,f,ensure_ascii=False,indent=2)
    print(json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=='__main__':
    main()
