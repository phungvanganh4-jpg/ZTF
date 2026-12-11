"""Read existing local catalogue files only. No network or model fitting."""
from pathlib import Path
import csv, json, sqlite3, time
from collections import Counter
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

ROOT=Path(__file__).resolve().parents[3]
SRC=ROOT/'vizier'
OUT=Path(__file__).resolve().parent
DB=OUT/'label_catalog.sqlite'
LABELS={'AGN':0,'STAR_FORMING_GALAXY':1,'VARIABLE':2}

def xyz(ra,dec):
    r=np.deg2rad(ra); d=np.deg2rad(dec)
    return np.column_stack((np.cos(d)*np.cos(r),np.cos(d)*np.sin(r),np.sin(d)))

def main():
    started=time.time()
    if DB.exists(): raise RuntimeError('Refusing to replace existing label database')
    db=sqlite3.connect(DB)
    db.execute('pragma journal_mode=WAL')
    db.execute('pragma synchronous=NORMAL')
    db.executescript('''
    create table label_records(record_id integer primary key, object_key text, label text,
      subclass text, ra_deg real,dec_deg real,coord_epoch text,catalog text,source_file text,
      source_data_row integer,source_id text,label_rule text,raw_label text,priority integer,raw_json text);
    create index record_object on label_records(object_key);
    create table objects(object_rowid integer primary key,object_key text unique,label text,
      subclass text,ra_deg real,dec_deg real,coord_epoch text,catalog text,source_file text,
      source_data_row integer,source_id text,label_rule text,raw_label text,priority integer,
      raw_json text,n_label_records integer default 1,id_label_conflict integer default 0,
      spatial_label_conflict integer default 0,spatial_group_id integer);
    ''')
    inventory=[]; excluded=Counter()
    paths=[SRC/'dr16q_qso1_catalog/dr16q_qso1.tsv']
    paths+=sorted(SRC.glob('mpajhu*/*.csv'))
    paths+=[SRC/'gaia_dr3_rrlyrae/gaia_dr3_rrlyrae.csv']
    paths+=sorted(SRC.glob('gaia_dr3_eclipsing*/*.csv'))
    recsql='insert into label_records(object_key,label,subclass,ra_deg,dec_deg,coord_epoch,catalog,source_file,source_data_row,source_id,label_rule,raw_label,priority,raw_json) values ('+','.join(['?']*14)+')'
    objsql='''insert into objects(object_key,label,subclass,ra_deg,dec_deg,coord_epoch,catalog,source_file,source_data_row,source_id,label_rule,raw_label,priority,raw_json)
      values (?,?,?,?,?,?,?,?,?,?,?,?,?,?) on conflict(object_key) do update set
      n_label_records=n_label_records+1,
      id_label_conflict=max(id_label_conflict,objects.label!=excluded.label),
      label=case when excluded.priority<objects.priority then excluded.label else objects.label end,
      subclass=case when excluded.priority<objects.priority then excluded.subclass else objects.subclass end,
      ra_deg=case when excluded.priority<objects.priority then excluded.ra_deg else objects.ra_deg end,
      dec_deg=case when excluded.priority<objects.priority then excluded.dec_deg else objects.dec_deg end,
      catalog=case when excluded.priority<objects.priority then excluded.catalog else objects.catalog end,
      source_file=case when excluded.priority<objects.priority then excluded.source_file else objects.source_file end,
      source_data_row=case when excluded.priority<objects.priority then excluded.source_data_row else objects.source_data_row end,
      source_id=case when excluded.priority<objects.priority then excluded.source_id else objects.source_id end,
      label_rule=case when excluded.priority<objects.priority then excluded.label_rule else objects.label_rule end,
      raw_label=case when excluded.priority<objects.priority then excluded.raw_label else objects.raw_label end,
      raw_json=case when excluded.priority<objects.priority then excluded.raw_json else objects.raw_json end,
      priority=min(priority,excluded.priority)'''
    for p in paths:
        name=p.name; relative=p.relative_to(ROOT).as_posix(); rows=kept=0; counts=Counter()
        family='DR16Q' if 'dr16q' in name else 'MPAJHU' if 'mpajhu' in name else 'RR' if 'rrlyrae' in name else 'EB'
        for chunk in pd.read_csv(p,sep='\t' if family=='DR16Q' else ',',dtype=str,keep_default_na=False,chunksize=50000):
            batch=[]
            for j,d in enumerate(chunk.to_dict('records'),start=rows+1):
                if family=='DR16Q':
                    raw=d['QSO']; counts[raw]+=1
                    if raw!='1': excluded['DR16Q_not_QSO1']+=1;continue
                    key='SDSS_DR16Q:'+d['SDSS']; label='AGN'; sub='QSO'; ra=d['RAJ2000'];dec=d['DEJ2000']; epoch='J2000';cat='VII/289/dr16q';sid=d['SDSS'];rule='published_IS_QSO_FINAL_eq_1';priority=0
                elif family=='MPAJHU':
                    raw=d['bptclass']; counts[raw]+=1
                    if d['reliable']!='1' or raw not in ('1','4'):
                        excluded['MPAJHU_unreliable_or_not_strict_BPT1_BPT4']+=1;continue
                    key='SDSS_BESTOBJ:'+d['bestObjID'] if d['bestObjID'] not in ('','0','-1') else 'SDSS_SPEC:'+d['specObjID']
                    label='STAR_FORMING_GALAXY' if raw=='1' else 'AGN';sub='BPT_STAR_FORMING' if raw=='1' else 'BPT_AGN';ra=d['ra'];dec=d['dec'];epoch='J2000';cat='SDSS_DR8_MPAJHU';sid=d['specObjID'];rule='reliable_eq_1_and_bptclass_eq_'+raw;priority=0 if d['sciencePrimary']=='1' else 1
                elif family=='RR':
                    raw=d['Class'];counts[raw]+=1
                    if raw not in ('RRab','RRc','RRd'):excluded['RR_unknown_class']+=1;continue
                    key='GAIA_DR3:'+d['Source'];label='VARIABLE';sub=raw;ra=d['RA_ICRS'];dec=d['DE_ICRS'];epoch='2016.0';cat='I/358/vrrlyr';sid=d['Source'];rule='published_RR_Lyrae_class';priority=0
                else:
                    raw='ECLIPSING_BINARY';counts[raw]+=1
                    key='GAIA_DR3:'+d['Source'];label='VARIABLE';sub=raw;ra=d['RA_ICRS'];dec=d['DE_ICRS'];epoch='2016.0';cat='I/358/veb';sid=d['Source'];rule='published_eclipsing_binary_membership_Rank_retained_not_probability';priority=1
                try: ra=float(ra);dec=float(dec)
                except ValueError:excluded['invalid_coordinate']+=1;continue
                if not np.isfinite(ra+dec) or not(0<=ra<360 and -90<=dec<=90):excluded['invalid_coordinate']+=1;continue
                batch.append((key,label,sub,ra,dec,epoch,cat,relative,j,sid,rule,raw,priority,json.dumps(d,separators=(',',':'),ensure_ascii=False)))
            db.executemany(recsql,batch);db.executemany(objsql,batch);db.commit()
            rows+=len(chunk);kept+=len(batch)
        inventory.append(dict(source_file=relative,bytes=p.stat().st_size,input_rows=rows,selected_label_records=kept,raw_label_counts=dict(counts)))
        print(name,rows,kept,flush=True)
    print('loading compact coordinates',flush=True)
    arr=np.array(db.execute('select object_rowid,ra_deg,dec_deg,case label when \'AGN\' then 0 when \'STAR_FORMING_GALAXY\' then 1 else 2 end,id_label_conflict from objects order by object_rowid').fetchall(),dtype=float)
    ids=arr[:,0].astype(np.int64); ra=arr[:,1];dec=arr[:,2];labels=arr[:,3].astype(np.uint8);conflict=arr[:,4].astype(bool)
    # One arcsecond is a conservative identity grouping radius, not proof of
    # astrophysical identity. Cross-class close candidates are excluded.
    print('spatial grouping',len(ids),flush=True)
    tree=cKDTree(xyz(ra,dec));pairs=tree.query_pairs(2*np.sin(np.deg2rad(1/3600)/2),output_type='ndarray')
    parents=np.arange(len(ids),dtype=np.int64)
    def root(i):
        while parents[i]!=i:
            parents[i]=parents[parents[i]];i=parents[i]
        return i
    for a,b in pairs:
        x=root(a);y=root(b)
        if x!=y: parents[max(x,y)]=min(x,y)
        if labels[a]!=labels[b]: conflict[a]=True;conflict[b]=True
    for i in np.unique(pairs): parents[i]=root(i)
    badroots=set(parents[conflict].tolist())
    if badroots:
        conflict|=np.isin(parents,np.fromiter(badroots,dtype=np.int64))
    groups=ids[parents]
    updates=[(int(groups[i]),int(conflict[i]),int(ids[i])) for i in np.unique(pairs)]
    db.executemany('update objects set spatial_group_id=?,spatial_label_conflict=? where object_rowid=?',updates)
    db.execute('update objects set spatial_group_id=object_rowid where spatial_group_id is null')
    db.commit()
    np.savez_compressed(OUT/'candidate_index.npz',object_rowid=ids,ra_deg=ra,dec_deg=dec,label_code=labels,label_conflict=conflict,spatial_group_id=groups)
    # Deterministic geographically dispersed retrieval candidates. These are
    # NOT final training objects and contain no fabricated measurements.
    rng=np.random.default_rng(20261017)
    chosen=[]
    for code in range(3):
        ind=np.flatnonzero((labels==code)&~conflict&(dec>-28))
        chosen.extend(rng.choice(ind,min(len(ind),20000),replace=False).tolist())
    columns=['object_rowid','object_key','label','subclass','ra_deg','dec_deg','coord_epoch','catalog','source_file','source_data_row','source_id','label_rule','raw_label','raw_json','spatial_group_id']
    with (OUT/'retrieval_candidates.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f);writer.writerow(columns)
        for i in chosen: writer.writerow(db.execute('select '+','.join(columns)+' from objects where object_rowid=?',(int(ids[i]),)).fetchone())
    summary={'label_codes':LABELS,'source_inventory':inventory,'excluded_record_counts':dict(excluded),'candidate_counts_before_measurement_matching':{},'one_arcsec_neighbor_pairs':len(pairs),'label_conflict_object_rows':int(conflict.sum()),'elapsed_seconds':time.time()-started,
      'rules':{'AGN':'DR16Q QSO=1 or MPAJHU reliable=1,bptclass=4','STAR_FORMING_GALAXY':'MPAJHU reliable=1,bptclass=1 only; low-SNR/composite/unknown never negative','VARIABLE':'published Gaia RR Lyrae class or eclipsing-binary membership; Rank retained, not class probability','identity':'exact Gaia ID/SDSS bestObjID/DR16Q designation; any <=1 arcsec linked candidates share group; cross-class linked groups excluded','raw_values':'IDs retained text; source_data_row is 1-based data row (header is physical line1); raw_json preserves source strings','measurement_leakage':'Do not use label-defining BPT line ratios, QSO flag, variable class/period/frequency as three-class input features. Catalogue labels alone are not training samples.'}}
    for label,code in LABELS.items():
        m=(labels==code)&~conflict
        summary['candidate_counts_before_measurement_matching'][label]={'catalog_object_ids':int(m.sum()),'independent_spatial_groups':int(np.unique(groups[m]).size)}
    (OUT/'LABEL_SUMMARY.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    db.execute('pragma wal_checkpoint(TRUNCATE)');db.close()
    print(json.dumps(summary['candidate_counts_before_measurement_matching']),flush=True)

if __name__=='__main__':main()
