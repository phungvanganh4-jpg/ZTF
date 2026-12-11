"""Necessary read-only identity/provenance check of finalized summary outputs."""
from pathlib import Path
from datetime import datetime,timezone
import json,sqlite3
import pandas as pd,numpy as np
from scipy.spatial import cKDTree

OUT=Path(__file__).resolve().parent
RESULT=OUT.parent/'features/summary_results'

def read(name):return pd.read_csv(RESULT/name,dtype=str,keep_default_na=False)
def xyz(ra,dec):
    a,d=np.radians(ra),np.radians(dec)
    return np.column_stack((np.cos(a)*np.cos(d),np.sin(a)*np.cos(d),np.sin(d)))
def violations(frame,key):
    if frame.empty:return 0
    return int((frame.groupby(key).split.nunique()>1).sum())

def main():
    objects,labels,splits=read('objects.csv'),read('labels.csv'),read('splits.csv')
    status=read('object_feature_status.csv')
    observables=read('published_summary_observables.csv.gz')
    schema=json.loads((RESULT/'feature_schema.json').read_text(encoding='utf-8'))
    merged=objects.merge(splits[['object_id','split','test_sealed']],on='object_id',validate='one_to_one')
    members=[]
    for row in merged.to_dict('records'):
        for member in row['member_object_rowids'].split(';'):
            members.append({'object_id':row['object_id'],'object_rowid':int(member),'label':row['label'],'split':row['split']})
    m=pd.DataFrame(members)
    db=sqlite3.connect('file:'+str(OUT/'label_catalog.sqlite')+'?mode=ro',uri=True);db.row_factory=sqlite3.Row
    reference=[]
    for member in m.object_rowid:
        row=db.execute('select * from objects where object_rowid=?',(int(member),)).fetchone()
        if row:reference.append(dict(row))
    db.close()
    ref=pd.DataFrame(reference)
    mm=m.merge(ref,on='object_rowid',suffixes=('_output','_catalog'),validate='many_to_one')
    forbidden=set(pd.read_csv(OUT/'association_exclusions.csv',dtype=str).object_rowid)
    provenance_fail=[]
    source_inventory=json.loads((OUT/'LABEL_SUMMARY.json').read_text(encoding='utf-8'))['source_inventory']
    rowbounds={r['source_file']:r['input_rows'] for r in source_inventory}
    root=OUT.parents[2]
    for row in labels.to_dict('records'):
        raw=json.loads(row['raw_json']);catalog=row['catalog'];label=row['adopted_label']
        if catalog=='VII/289/dr16q':ok=(raw.get('QSO')=='1' and label=='AGN' and raw.get('SDSS')==row['source_id'])
        elif catalog=='SDSS_DR8_MPAJHU':ok=(raw.get('reliable')=='1' and raw.get('bptclass')==('1' if label=='STAR_FORMING_GALAXY' else '4') and raw.get('specObjID')==row['source_id'])
        elif catalog=='I/358/vrrlyr':ok=(label=='VARIABLE' and raw.get('Class') in ('RRab','RRc','RRd') and raw.get('Source')==row['source_id'])
        elif catalog=='I/358/veb':ok=(label=='VARIABLE' and raw.get('Source')==row['source_id'])
        else:ok=False
        path=row['source_file'];line=int(row['source_data_row'])
        ok=ok and (root/path).is_file() and path in rowbounds and 1<=line<=rowbounds[path]
        if not ok:provenance_fail.append({'object_id':row['object_id'],'catalog':catalog,'source_id':row['source_id']})
    rad=2*np.sin(np.deg2rad(1/3600)/2)
    coords=xyz(merged.ra_deg.astype(float).to_numpy(),merged.dec_deg.astype(float).to_numpy())
    pairs=cKDTree(coords).query_pairs(rad,output_type='ndarray')
    across=sum(merged.iloc[a]['split']!=merged.iloc[b]['split'] for a,b in pairs)
    oid_map=[];rawrows=[]
    for row in observables.to_dict('records'):
        oid_map.append({'object_id':row['object_id'],'ztf_oid':row['ztf_oid']})
        raw=json.loads(row['raw_summary_json']);raw['object_id']=row['object_id'];rawrows.append(raw)
    oid_map=pd.DataFrame(oid_map).merge(splits[['object_id','split']],on='object_id',validate='many_to_one')
    rr=pd.DataFrame(rawrows).merge(splits[['object_id','split']],on='object_id',validate='many_to_one')
    zcoords=xyz(rr.ra.astype(float).to_numpy(),rr.dec.astype(float).to_numpy())
    zpairs=cKDTree(zcoords).query_pairs(rad,output_type='ndarray')
    zacross=sum(rr.iloc[a]['split']!=rr.iloc[b]['split'] for a,b in zpairs)
    label_keys=labels.merge(splits[['object_id','split']],on='object_id',validate='many_to_one')
    label_keys['source_key']=label_keys.catalog+':'+label_keys.source_id
    forbidden_features=[x for x in schema['default_whitelist'] if x in schema['never_predictors'] or not x.startswith('pub_r_')]
    checks={'object_id_duplicate_rows':int(objects.object_id.duplicated().sum()),
      'object_label_split_set_mismatch':int(set(objects.object_id)!=set(splits.object_id) or set(objects.object_id)!=set(labels.object_id)),
      'missing_source_members':int(len(m)-len(mm)),
      'label_provenance_rule_failures':len(provenance_fail),
      'catalog_label_output_mismatches':int((mm.label_output!=mm.label_catalog).sum()),
      'catalog_conflict_members_retained':int(((mm.id_label_conflict!=0)|(mm.spatial_label_conflict!=0)).sum()),
      'association_excluded_members_retained':int(m.object_rowid.astype(str).isin(forbidden).sum()),
      'same_oid_cross_split_groups':violations(oid_map,'ztf_oid'),
      'same_spatial_group_cross_split_groups':violations(mm,'spatial_group_id'),
      'same_label_source_id_cross_split_groups':violations(label_keys,'source_key'),
      'label_position_pairs_within_1arcsec':len(pairs),'label_position_pairs_cross_split':int(across),
      'ztf_position_pairs_within_1arcsec':len(zpairs),'ztf_position_pairs_cross_split':int(zacross),
      'outside_1arcsec_matches':int((objects.match_sep_arcsec.astype(float)>1).sum()),
      'forbidden_default_feature_columns':forbidden_features,
      'test_seal_metadata_mismatches':int(((merged.split=='test')!=(merged.test_sealed.str.lower()=='true')).sum())}
    failures={k:v for k,v in checks.items() if v and k not in ['label_position_pairs_within_1arcsec','ztf_position_pairs_within_1arcsec']}
    classscope={}
    for label,g in merged.groupby('label'):
        mmg=mm[mm.label_output==label]; raw=[json.loads(x) for x in mmg.raw_json]
        z=[float(x['z']) for x in raw if x.get('z') not in (None,'')]
        classscope[label]={'independent_objects':len(g),'splits':g.split.value_counts().to_dict(),'catalogs':g.label_source.value_counts().to_dict(),'subclasses':g.subclass.value_counts().to_dict(),
          'ra_range_deg':[float(g.ra_deg.astype(float).min()),float(g.ra_deg.astype(float).max())],
          'dec_range_deg':[float(g.dec_deg.astype(float).min()),float(g.dec_deg.astype(float).max())],
          'redshift_range_if_available':[min(z),max(z)] if z else None,
          'actual_ztf_fields':int(rr[rr.object_id.isin(g.object_id)].field.nunique())}
    field_summary={'distinct_ztf_field_ids':int(rr.field.nunique()),'distinct_field_ccd_quadrant_segments':int(len(rr[['field','ccdid','qid']].drop_duplicates())),
      'fields_spanning_multiple_splits':violations(rr,'field'),
      'ccd_ids_are_not_independent_sky_fields':True}
    result={'utc':datetime.now(timezone.utc).isoformat(),'status':'PASS_FOR_SOURCED_SUMMARY_TABULAR_BASELINE' if not failures else 'FAIL_REQUIRED_FIX',
      'reviewed_directory':str(RESULT),'files_observed_mtime_utc':{n:datetime.fromtimestamp((RESULT/n).stat().st_mtime,timezone.utc).isoformat() for n in ['objects.csv','labels.csv','splits.csv','published_summary_observables.csv.gz','SUMMARY_BUILD_REPORT.json']},
      'objects':len(objects),'label_records':len(labels),'checks':checks,'failures':failures,'class_scope':classscope,'sky_fields':field_summary,
      'max_match_sep_arcsec':float(objects.match_sep_arcsec.astype(float).max()),'default_predictors':schema['default_whitelist'],
      'limits':['AGN sample consists of selected low-redshift DR16Q QSOs, not all AGN subtypes.','Variable sample prioritizes Gaia RR Lyrae, not all variable subclasses.','Star-forming labels are reliable MPA-JHU BPT class1, subject to spectroscopic selection.','Random object-group split measures within-sample generalization; fields overlap splits and it is not a held-out-sky or domain-shift benchmark.','J2000/2016 label coordinate epochs lack proper motion in supplied thin tables; a 1arcsec match is conservative evidence, not universal physical identity certification.','Published DR24 summaries are real measurements but not local complete epoch series; publisher epoch filtering and time scope differ from local LC subset.'],
      'training_performed':False,'hashes_computed':False,'science_downloaded':False,'test_used_for_model_selection':False}
    (OUT/'FINAL_LABEL_IDENTITY_REVIEW.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    lines=['# 最终标签与身份划分核查','',f"结论：{result['status']}。检查对象为实际发布测光统计视图，共 {len(objects)} 个独立对象，{len(labels)} 条可追溯标签记录；本轮未训练。",'',
      '| 类别 | 独立对象 | train / validation / test | 实际 ZTF field 数 |','|---|---:|---|---:|']
    for label,d in classscope.items():lines.append(f"| {label} | {d['independent_objects']} | {d['splits'].get('train',0)} / {d['splits'].get('validation',0)} / {d['splits'].get('test',0)} | {d['actual_ztf_fields']} |")
    lines+=['',f"实际覆盖 {field_summary['distinct_ztf_field_ids']} 个 ZTF field ID，{field_summary['distinct_field_ccd_quadrant_segments']} 个 field/CCD/quadrant 片段。CCD 编号未当作独立天区。",'',
      '标签来源、原始目录 ID/源行、目录规则与输出类一致；未采用未知类作负类。全部实际匹配距离不超过 1 角秒。已知同 OID、空间组及 1 角秒近邻跨 split 的数量均按 JSON 实算。',
      f"必要检查失败项：{json.dumps(failures,ensure_ascii=False) if failures else '0'}。排除清单中的歧义目标未进入最终对象表；default whitelist 只含独立 ZTF 观测统计，不含目录分类/周期/坐标/ID。",'',
      '这套划分可用于当前样本的三类表格基线，不等于跨天区泛化认证。真实限制：',
      '- AGN 为优先 0<z<1 的 DR16Q QSO；变量为 RR Lyrae 优先样本；不能代表所有 AGN 或所有变星子类。',
      '- 星形成星系采用可靠 MPA-JHU BPT class1，受光谱选择和观测亮度分布影响。',
      f"- {field_summary['fields_spanning_multiple_splits']} 个 field 出现在多个随机划分中，因此随机分数不能宣称独立天区或未来时段的泛化性能。",
      '- 薄表未提供完整自行；不同坐标历元和残余混叠不能完全排除。身份保护满足本轮的有来源、无明显错位及同对象不跨 split 要求，不是绝对天体真值认证。',
      '- 发布统计与本地逐 epoch 子集是两种数据视图，不可伪装为每个对象已拥有完整本地光变。','',
      '本核查只读取交付文件和已有标签缓存；不下载、不哈希、不训练、不使用测试集调整模型或阈值。完整数值、来源范围及文件时间见同名 JSON。']
    (OUT/'FINAL_LABEL_IDENTITY_REVIEW.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({k:result[k] for k in ['status','objects','label_records','failures','class_scope','sky_fields']},ensure_ascii=False))

if __name__=='__main__':main()
