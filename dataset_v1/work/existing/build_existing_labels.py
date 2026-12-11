"""Join downloaded real existing-coadd matches to local published label records."""
import argparse,csv,gzip,json,sqlite3
from collections import Counter,defaultdict
from pathlib import Path

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--supplement',default='dataset_v1/supplemental_existing_coadds')
    p.add_argument('--labels',default='dataset_v1/work/labels/label_catalog.sqlite')
    a=p.parse_args();out=Path(a.supplement)
    groups={};needed=set()
    with gzip.open(out/'MATCHED_RAW.csv.gz','rt',encoding='utf-8',newline='') as f:
        for r in csv.DictReader(f):
            group=r['spatial_group_id']
            g=groups.setdefault(group,{'row':r,'count':0,'rowids':set(),'files':set(),'bands':set(),
                                       'min_sep':float('inf'),'max_sep':0,'valid_methods':Counter()})
            if g['row']['label']!=r['label']:raise ValueError('Unexpected conflicting matched group '+group)
            rowids={int(i) for i in r['label_object_rowids'].split('|') if i}
            needed.update(rowids);g['rowids'].update(rowids);g['count']+=1
            g['files'].add(r['file_id']);g['bands'].add(r['band_hint'])
            sep=float(r['match_sep_arcsec']);g['min_sep']=min(g['min_sep'],sep);g['max_sep']=max(g['max_sep'],sep)
            for method in ['AUTO','PSF']+['APER_'+str(i) for i in range(6)]:
                g['valid_methods'][method+'_mag']+=int(r[method+'_valid_mag'])
                g['valid_methods'][method+'_flux']+=int(r[method+'_valid_flux'])
    con=sqlite3.connect(Path(a.labels).resolve().as_uri()+'?mode=ro',uri=True);con.row_factory=sqlite3.Row
    ll={};ii=sorted(needed)
    for start in range(0,len(ii),800):
        chunk=ii[start:start+800]
        for r in con.execute('SELECT * FROM objects WHERE object_rowid IN ('+','.join('?' for _ in chunk)+')',chunk):
            ll[int(r['object_rowid'])]=dict(r)
    con.close()
    cols=['object_id','label','ra_deg','dec_deg','catalog_spatial_group_id','catalog_object_rowids',
          'catalog_object_keys','label_alias_count','label_source','label_source_records_json',
          'matched_catalog_rows','source_catalog_files','source_catalog_file_ids','bands',
          'min_match_sep_arcsec','max_match_sep_arcsec','valid_method_counts_json',
          'measurement_origin','time_status','absolute_calibration_status','lightcurve_training_ready','label_conflict']
    counts=Counter();rows=0
    with gzip.open(out/'objects_labels.csv.gz','wt',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader()
        for gid,g in sorted(groups.items(),key=lambda x:int(x[0])):
            labels=[ll[i] for i in sorted(g['rowids'])]
            if len(labels)!=len(g['rowids']):raise ValueError('Missing provenance for '+gid)
            if any(l['label']!=g['row']['label'] or l['id_label_conflict'] or l['spatial_label_conflict'] for l in labels):
                raise ValueError('Conflicting SQLite provenance for '+gid)
            provenance=[{k:l.get(k) for k in ('object_rowid','object_key','catalog','source_file','source_data_row','source_id','label_rule','raw_label','coord_epoch')} for l in labels]
            row={'object_id':'coadd_group_'+gid,'label':g['row']['label'],
                 'ra_deg':g['row']['match_ra_deg'],'dec_deg':g['row']['match_dec_deg'],
                 'catalog_spatial_group_id':gid,'catalog_object_rowids':'|'.join(str(i) for i in sorted(g['rowids'])),
                 'catalog_object_keys':'|'.join(l['object_key'] for l in labels),'label_alias_count':len(labels),
                 'label_source':'|'.join(sorted({l['catalog'] for l in labels})),
                 'label_source_records_json':json.dumps(provenance,ensure_ascii=False),
                 'matched_catalog_rows':g['count'],'source_catalog_files':len(g['files']),
                 'source_catalog_file_ids':'|'.join(sorted(g['files'],key=int)),'bands':'|'.join(sorted(g['bands'])),
                 'min_match_sep_arcsec':g['min_sep'],'max_match_sep_arcsec':g['max_sep'],
                 'valid_method_counts_json':json.dumps(g['valid_methods'],sort_keys=True),
                 'measurement_origin':'existing_coadd','time_status':'TIME_UNKNOWN',
                 'absolute_calibration_status':'UNKNOWN_ZEROPOINT_NOT_ADDED','lightcurve_training_ready':False,
                 'label_conflict':False}
            w.writerow(row);counts[row['label']]+=1;rows+=g['count']
    summary={'matched_independent_catalog_spatial_groups':len(groups),'objects_by_class':dict(counts),
             'matched_catalog_measurement_rows':rows,'eight_method_long_rows':rows*8,
             'label_provenance_rows_used':len(needed),'public_lightcurve_objects_added':0,
             'time_status':'TIME_UNKNOWN','absolute_calibration_status':'UNKNOWN_ZEROPOINT_NOT_ADDED',
             'is_lightcurve_training_dataset':False}
    (out/'OBJECT_LABEL_SUMMARY.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    readme=f'''已有多天区测量补充：真实目录匹配结果，不并入本轮公共 ZTF 光变训练表

本补充包含 {len(groups):,} 个经过标签目录坐标分组去重的真实对象：
AGN {counts['AGN']:,}；恒星形成星系 {counts['STAR_FORMING_GALAXY']:,}；变星 {counts['VARIABLE']:,}。
它们对应 {rows:,} 条原有 coadd 星表记录；八种测光方法展开为 {rows*8:,} 行，不是这些数量的独立天体或真实观测时刻。

从 objects_labels.csv.gz 开始：一行一个 catalog_spatial_group_id，含标签来源目录、原文件、原行号、原源ID、判类规则及全部 alias。
MATCHED_RAW.csv.gz：一行一对象在一张已有星表中的真实匹配；原测量、坐标、FLAGS和零点列保留。
MATCHED_MEASUREMENTS.csv.gz：按 AUTO、PSF、APER_0..5 展开，保留无效原值和逐方法原因。
MATCH_SUMMARY.json：服务器真实运行、逐文件匹配与资源记录。
OBJECT_LABEL_SUMMARY.json：本地标签连接后真实对象数。

关联采用1角秒双向唯一近邻，次近邻在1角秒内则排除，同目录空间分组只有一个对象。CCD编号仅为仪器标识，不能解释为独立天区。
MAG>50（包括99）及非有限值/无效误差逐方法屏蔽；负流量仍保留；FLAGS逐bit记录，不按数值大小筛；CLASS_STAR从未作为标签。

限制：这些是已有叠加图的星表测量，真实时间仍为 TIME_UNKNOWN，零点是否已应用未证实，故没有自动加 zero_mag，没有跨窗口相对校准认证。
这批对象可用于后续有明确语义的静态数据准备或复核，不能按真实时间光变用于本轮训练，不能把文件名var序号当MJD。
本轮根目录的 objects/measurements/features/splits 仅使用另行取得的真实公共ZTF测光；本补充未混入根光变特征，也没有启动训练。
后续若合并其他来源，请以 catalog_object_rowids / catalog_spatial_group_id 继续连接对象身份，不能按coadd行随机划分训练、验证、测试。
'''
    (out/'README_existing.txt').write_text(readme,encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':main()
