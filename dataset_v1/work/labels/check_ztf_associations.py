"""Inspect already-downloaded ZTF association evidence; never network access.

Run again after acquisition completes: new metadata then represents new evidence,
not a repeated audit of unchanged files. This script owns only labels/ outputs.
"""
from pathlib import Path
from datetime import datetime,timezone
import argparse,json,sqlite3
import pandas as pd

OUT=Path(__file__).resolve().parent
ACQ=OUT.parent/'acquisition'
COLS=['target_id','oid','field','ccdid','qid','fid','source_file']
EXCOL=['object_rowid','reason','details_json','evidence_files']
EDGECOL=['target_id_a','target_id_b','oid','label_a','label_b','reason','evidence_files']

def int_text(value):
    s=str(value).strip()
    if not s or s.lower() in ('nan','none'):return ''
    try:return str(int(s,16) if s.lower().startswith('0x') else int(s))
    except ValueError:
        try:
            v=float(s)
            return str(int(v)) if v.is_integer() else ''
        except ValueError:return ''

def atomic_csv(df,name):
    path=OUT/name;tmp=OUT/(name+'.tmp')
    df.to_csv(tmp,index=False);tmp.replace(path)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--final',action='store_true');args=ap.parse_args()
    frames=[];inputs=[];unavailable=[];invalid=[]
    for path in sorted((ACQ/'tap').glob('matches_*.csv')):
        try:
            d=pd.read_csv(path,dtype=str)
            required={'target_id','oid','field','ccdid','qid','fid'}
            if not required.issubset(d):raise ValueError('MISSING_TAP_IDENTITY_COLUMNS')
            d=d[list(required)].copy();d['source_file']=str(path.relative_to(ACQ))
            frames.append(d[COLS]);inputs.append({'path':str(path.relative_to(ACQ)),'bytes':path.stat().st_size,'rows':len(d)})
        except Exception as e:unavailable.append({'file':str(path),'reason':repr(e)})
    # Individual position-response filenames are SQLite rowids. Bulk responses
    # are covered by the more complete pre-selection TAP result, not conflated.
    for path in sorted((ACQ/'responses').glob('*.csv.gz')):
        target=path.name.removesuffix('.csv.gz')
        if not target.isdigit():continue
        try:
            d=pd.read_csv(path,dtype=str,usecols=lambda x:x in {'oid','field','ccdid','qid','filtercode','fid'})
            required={'oid','field','ccdid','qid'}
            if not required.issubset(d):
                unavailable.append({'file':str(path.relative_to(ACQ)),'reason':'Not an LC data table; failed/empty response excluded'})
                continue
            if 'fid' not in d:
                d['fid']=d['filtercode'].str.strip().str.lower().map({'zg':'1','g':'1','zr':'2','r':'2','zi':'3','i':'3'}) if 'filtercode' in d else ''
            d['target_id']=target;d['source_file']=str(path.relative_to(ACQ))
            d=d[COLS].drop_duplicates();frames.append(d)
            inputs.append({'path':str(path.relative_to(ACQ)),'bytes':path.stat().st_size,'unique_identity_rows':len(d)})
        except Exception as e:unavailable.append({'file':str(path.relative_to(ACQ)),'reason':repr(e)})
    evidence=pd.concat(frames,ignore_index=True) if frames else pd.DataFrame(columns=COLS)
    for col in ['target_id','field','ccdid','qid','fid']:evidence[col]=evidence[col].map(int_text)
    evidence['oid']=evidence['oid'].fillna('').str.strip()
    missing=evidence[['target_id','oid','field','ccdid','qid','fid']].eq('').any(axis=1)
    invalid=evidence.loc[missing].to_dict('records')
    evidence=evidence.loc[~missing].drop_duplicates()
    exclusions=[];edges=[]
    for key,g in evidence.groupby(['target_id','field','ccdid','qid','fid'],sort=True):
        oids=sorted(g.oid.unique())
        if len(oids)>1:
            detail={'field':key[1],'ccdid':key[2],'qid':key[3],'fid':key[4],'oids':oids,'n_oids':len(oids)}
            exclusions.append([key[0],'MULTIPLE_ZTF_OIDS_SAME_CAMERA_SEGMENT',json.dumps(detail,separators=(',',':')),';'.join(sorted(g.source_file.unique()))])
    # Existing source identity keys are public identifiers; labels remain from
    # local sourced catalogues. The DB is opened read-only.
    db=sqlite3.connect('file:'+str(OUT/'label_catalog.sqlite')+'?mode=ro',uri=True)
    labels={}
    for target in evidence.target_id.unique():
        row=db.execute('select label from objects where object_rowid=?',(int(target),)).fetchone()
        labels[target]=row[0] if row else 'UNKNOWN'
    db.close()
    for oid,g in evidence.groupby('oid',sort=True):
        targets=sorted(g.target_id.unique(),key=int)
        if len(targets)<2:continue
        files=';'.join(sorted(g.source_file.unique()))
        for target in targets[1:]:edges.append([targets[0],target,oid,labels.get(targets[0],'UNKNOWN'),labels.get(target,'UNKNOWN'),'SAME_ZTF_OID_REQUIRES_SHARED_IDENTITY_GROUP',files])
        distinct={labels.get(t,'UNKNOWN') for t in targets}
        if len(distinct-{'UNKNOWN'})>1:
            detail=json.dumps({'oid':oid,'target_ids':targets,'labels':sorted(distinct)},separators=(',',':'))
            for target in targets:exclusions.append([target,'CROSS_CLASS_SHARED_ZTF_OID',detail,files])
    # Unknown camera identity prevents checking a real returned association.
    for row in invalid:
        if row.get('target_id'):
            exclusions.append([row['target_id'],'UNVERIFIABLE_ZTF_CAMERA_SEGMENT',json.dumps(row,separators=(',',':')),row.get('source_file','')])
    ex=pd.DataFrame(exclusions,columns=EXCOL).drop_duplicates()
    ed=pd.DataFrame(edges,columns=EDGECOL).drop_duplicates()
    atomic_csv(ex,'association_exclusions.csv')
    atomic_csv(ed,'association_identity_edges.csv')
    atomic_csv(evidence,'association_evidence.csv')
    summary={'utc':datetime.now(timezone.utc).isoformat(),'snapshot_final_requested':args.final,'input_completed_files':inputs,
      'tap_files':sum(x['path'].startswith('tap') for x in inputs),'initial_lc_files':sum(x['path'].startswith('responses') for x in inputs),
      'association_evidence_rows':len(evidence),'distinct_targets_with_evidence':int(evidence.target_id.nunique()),
      'excluded_targets':int(ex.object_rowid.nunique()),'exclusions_by_reason':ex.reason.value_counts().to_dict(),
      'shared_oid_identity_edges':len(ed),'invalid_identity_rows':invalid,'unavailable_response_files':unavailable,
      'interpretation':'Exclude all listed target IDs before final training-object counts and features. Union identity edges plus local spatial-group IDs before split. Several OIDs across field/quadrant/band are allowed; do not combine their raw magnitudes as one uncalibrated sequence.',
      'limits':'TAP acquisition requested zr and ngoodobsrel>=20; this check cannot assert absence of other fainter/lower-count nearby ZTF entries that were not downloaded. Initial API radius was 1 arcsec. No added science downloads.'}
    p=OUT/'ASSOCIATION_SUMMARY.json';tmp=OUT/'ASSOCIATION_SUMMARY.json.tmp';tmp.write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8');tmp.replace(p)
    print(json.dumps({k:summary[k] for k in ['tap_files','initial_lc_files','association_evidence_rows','distinct_targets_with_evidence','excluded_targets','exclusions_by_reason','shared_oid_identity_edges']},ensure_ascii=False))

if __name__=='__main__':main()
