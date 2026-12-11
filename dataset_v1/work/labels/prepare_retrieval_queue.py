from pathlib import Path
import sqlite3,csv,json
import numpy as np

OUT=Path(__file__).resolve().parent
db=sqlite3.connect('file:'+str(OUT/'label_catalog.sqlite')+'?mode=ro',uri=True)
arr=np.load(OUT/'candidate_index.npz')
ids=arr['object_rowid']; groups=arr['spatial_group_id']
valid=(~arr['label_conflict'])&(arr['dec_deg']>-25)
rng=np.random.default_rng(20261017)
specs=[
 ('AGN',"label='AGN' AND catalog='VII/289/dr16q' AND cast(json_extract(raw_json,'$.z') as real)>0 AND cast(json_extract(raw_json,'$.z') as real)<1",'DR16Q QSO=1; 0<z<1 priority; Dec>-25; RA/Dec cell-stratified fixed-seed sample'),
 ('STAR_FORMING_GALAXY',"label='STAR_FORMING_GALAXY' AND priority=0",'MPAJHU reliable=1,bptclass=1,sciencePrimary=1; Dec>-25; RA/Dec cell-stratified fixed-seed sample'),
 ('VARIABLE',"label='VARIABLE' AND catalog='I/358/vrrlyr'",'Gaia DR3 RR Lyrae priority; Dec>-25; RA/Dec cell-stratified fixed-seed sample')]
cols=['object_rowid','object_key','label','subclass','ra_deg','dec_deg','coord_epoch','catalog','source_file','source_data_row','source_id','label_rule','raw_label','raw_json','spatial_group_id']
allrows=[];meta={}
for label,where,rule in specs:
    poolids=np.fromiter((r[0] for r in db.execute('select object_rowid from objects where '+where)),dtype=np.int64)
    ix=np.searchsorted(ids,poolids);ix=ix[valid[ix]]
    _,unique=np.unique(groups[ix],return_index=True);ix=ix[unique]
    # Equalized sky cells increase field diversity without selecting on ZTF flux.
    cell=(arr['ra_deg'][ix]//30).astype(int)*12+np.floor((arr['dec_deg'][ix]+30)/10).astype(int)
    cells=[]
    for c in np.unique(cell):
        z=ix[cell==c].copy();rng.shuffle(z);cells.append(z.tolist())
    rng.shuffle(cells);selected=[]
    while len(selected)<6000 and any(cells):
        for bucket in cells:
            if bucket and len(selected)<6000:selected.append(bucket.pop())
    rows=[]
    for k in selected:
        row=list(db.execute('select '+','.join(cols)+' from objects where object_rowid=?',(int(ids[k]),)).fetchone());row.append(rule);rows.append(row)
    path=OUT/('query_candidates_'+label.lower()+'.csv')
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(cols+['candidate_sampling_rule']);w.writerows(rows)
    allrows+=rows;meta[label]={'available_priority_unique_groups':len(ix),'query_candidates':len(rows),'sky_cells':len(cells),'rule':rule}
with (OUT/'query_candidates_priority.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(cols+['candidate_sampling_rule']);w.writerows(allrows)
(OUT/'QUERY_SAMPLING.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(meta,ensure_ascii=False,indent=2))
