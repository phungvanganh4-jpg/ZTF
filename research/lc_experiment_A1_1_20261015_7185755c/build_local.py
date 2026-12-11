from pathlib import Path
import json,csv,io,math,zipfile

ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'sci_data_bridge_20261015_f676d761'
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def save(name,obj): (ROOT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
follow=read(OLD/'FOLLOW_EVIDENCE.ui.json')
record=next(x for x in follow['records'] if '/CCD01/' in x['path'] and x['path'].endswith('/sources_r.csv'))
rows=list(csv.DictReader(io.StringIO(record['text'])))
assert len(rows)==20 and sum(int(x['matched_epochs']) for x in rows)==233
summary=read(OLD/'PILOT_SUMMARY.ui.json')
refcat=next(x['path'] for x in summary['read_detail']['catalogs'] if 'var_2_' in x['path'])
order=[18,19,14]+[i for i in range(20) if i not in [18,19,14]]
objects=[]; decisions=[]; qualification=[]
for sid in order:
 r=next(x for x in rows if int(x['source_id'])==sid)
 n=int(r['matched_epochs']); ref=int(r['ref_catalog_index'])
 cards=[]
 for role in ['参考','最早实际匹配','最晚实际匹配']:
  v=2 if role=='参考' or n==1 else None
  cards.append({'role':role,'var':v,'image':None,'image_status':'BLOCKED_TRANSFER_H_UNKNOWN',
   'reason':'图像未取得：本地无已绑定真实小图；历史下载H未知。'+('仅参考窗有1次历史匹配，无其他历元。' if n==1 else ('最早/最晚匹配窗待读取服务器已有索引。' if role!='参考' else '')),
   'source_id':sid,'reference_row_zero_based':ref,'catalog_parent':refcat if v==2 else None,'catalog_hdu':1 if v==2 else None,
   'image_parent':None,'image_hdu':None,'cutout_center':None,'size_pixels':None,'pixel_scale':None,
   'band':'r（历史索引；本产品绑定待核）','alignment':'未对齐','time_support':None,'time_basis':'真实输入支持未确认；不将候选分组区间当真实epoch',
   'position_basis':'历史参考行定位，尚无本图像坐标链；未绘制精确标记'})
 objects.append({'source_id':sid,'reference_var':2,'ref_catalog_index':ref,'matched_epochs':n,'cards':cards,
  'physical_identity':'NOT_EVALUATED','external_counterpart':'NOT_CHECKED','label':'UNKNOWN',
  'science_state':'FAIL: 原范围内窗口数上限不足10' if n<10 else 'NOT_RUN: 等待服务器输入与人工身份核对'})
 reason=['MATCH_COUNT_UPPER_BOUND_LT10'] if n<10 else ['SERVER_SESSION_EXPIRED','PARENT_TIME_SUPPORT_NOT_EVALUATED','HUMAN_IDENTITY_PENDING']
 qualification.append({'source_id':sid,'canonical_id':None,'physical_identity':'NOT_EVALUATED','external_counterpart':'NOT_CHECKED','label':'UNKNOWN',
  'original_match_count':n,'count_basis':record['path']+' /matched_epochs; reused local evidence',
  'mag_pass_AUTO':None,'mag_pass_PSF':None,'window_support_count':None,'G_AUTO':None,'G_PSF':None,
  'opportunity_YES':0,'opportunity_NO':0,'opportunity_UNKNOWN':21,'denominator_upper':21,
  'coverage_lower_AUTO':None,'coverage_lower_PSF':None,'coverage_upper_from_matches_if_D21':n/21,
  'minimum_proven_NO_for_count_feasibility':max(0,21-math.floor(n/0.8)),
  'calibration_cell':None,'error_qualification':'NOT_EVALUATED','mean_snr_AUTO':None,'mean_snr_PSF':None,
  'L1_AUTO':False if n<10 else None,'P12_AUTO':False if n<10 else None,'L1_PSF':False if n<10 else None,'P12_PSF':False if n<10 else None,
  'evaluation_state':'FAIL' if n<10 else 'NOT_RUN','evaluation_scope':'count feasibility only; raw science not locally available',
  'reasons':reason,'p1':None,'p2':None,'p3_status':'DISABLED','p3':None,'Fvar_status':'DISABLED','Fvar':None})
 for var in range(21):
  matched=True if var==2 else False if n==1 else None
  decisions.append({'source_id':sid,'var':var,'historical_match':matched,
   'status':'REFERENCE_INDEX_REUSED' if var==2 else 'NO_HISTORICAL_MATCH' if n==1 else 'SERVER_INDEX_NOT_LOADED',
   'raw_measurement':None,'raw_measurement_location':'SERVER_ONLY_NOT_DOWNLOADED',
   'raw_measurement_availability':'NOT_IN_LOCAL_VIEW',
   'original_row_zero_based':ref if var==2 else None,'opportunity':'UNKNOWN',
   'AUTO_mag_mask':None,'PSF_mag_mask':None,'identity':'NOT_EVALUATED','time_support':'NOT_EVALUATED',
   'calibration':'NOT_RUN','error':'NOT_EVALUATED','L1_AUTO':None,'L1_PSF':None})
data={'dataset_version':'LC-PILOT-A1.1-CCD1-r-original233-7185755c','source_description':'复用CCD1 r固定20源/21窗/233条历史匹配；参考var2。当前本地仅索引摘要，无新科学载荷。',
 'source_ids':list(range(20)),'display_order':order,'real_image_count':0,'completion':'PARTIAL_INTERFACE_ONLY',
 'blockers':['H_UNKNOWN','SERVER_SESSION_EXPIRED'],'objects':objects}
save('GALLERY_METADATA.json',data)
save('OBJECT_QUALIFICATION.json',qualification)
save('WINDOW_MEASUREMENT_DECISIONS_LOCAL_VIEW.json',{'completion':'PARTIAL; 420 slots, original 233 measurement values remain server only; not an assembled science dataset','slots':decisions})
save('CELL_CALIBRATION.json',{'status':'NOT_RUN','cells':[],'reason':'Parent product/support prerequisites not evaluated; no calibration stars extracted.'})
save('CALIBRATION_DEPENDENCE.json',{'status':'NOT_RUN','C_z':None,'C_f':None,'VERIFIED_FULL_COVARIANCE':False,'target_random_error_bounds':None,'systematic_bias_bounds':None})
save('RESULT_STATUS.json',{'state':'EVIDENCE_UNRESOLVED','N_L1_AUTO':None,'N_P12_AUTO':None,'N_L1_PSF':None,'N_P12_PSF':None,'fixed_sources':20,
 'count_feasibility_evaluated':20,'decisive_count_FAIL':2,'full_science_evaluated':0,'NOT_RUN':18,'UNCERTIFIED':0,'PASS':0,
 'p3_status':'DISABLED','p3':None,'Fvar_status':'DISABLED','Fvar':None,'training':False,'final_test_access':False,
 'real_cutouts_local':0,'gallery_status':'PARTIAL_INTERFACE_ONLY','H':'UNKNOWN'})
with (ROOT/'GALLERY_ASSET_STATUS.csv').open('w',newline='',encoding='utf-8-sig') as f:
 w=csv.writer(f);w.writerow(['source_id','matched_epochs','reference_var','actual_local_images','reason'])
 for o in objects:w.writerow([o['source_id'],o['matched_epochs'],2,0,'H_UNKNOWN; no bound local cutout; server login expired'])
gallery=ROOT/'离线确认画廊';(gallery/'assets').mkdir(parents=True,exist_ok=True)
(gallery/'assets/缺图说明.txt').write_text('没有真实图像。此目录为空图像目录，不含占位天文图。历史累计下载H未知，服务器登录待恢复。',encoding='utf-8-sig')
template=(ROOT/'gallery_template.html').read_text(encoding='utf-8')
(gallery/'index.html').write_text(template.replace('__EMBEDDED_DATA__',json.dumps(data,ensure_ascii=False).replace('<','\\u003c')),encoding='utf-8')
(gallery/'使用说明.txt').write_text('解压后双击 index.html，完全离线使用。\n当前是界面部分交付：真实图片0张，无法开展图像确认，缺图原因逐源列明。\n所有观察初始为未查看，AI未替用户判断。观察不等于身份认证或标签。\n方向键或上一源/下一源切换；编辑备注时方向键不切换。选择观察、输入备注后自动保存在当前浏览器。\n浏览器更换、文件移动或清理可能丢记录；请用下载JSON备份，CSV用于阅读。导入JSON校验版本和固定源集合，冲突先询问。\n真实图片接入后可滚轮缩放、拖拽平移和恢复视图；目前无图，这些操作不可验收。没有可靠配准时不提供闪烁。\n不依赖服务器、网络、CDN、npm或第三方服务。\n',encoding='utf-8-sig')
with zipfile.ZipFile(ROOT/'ZTF_A1.1_离线画廊_界面已备真实图像受阻.zip','w',zipfile.ZIP_DEFLATED) as z:
 for p in gallery.rglob('*'):
  if p.is_file():z.write(p,p.relative_to(gallery))
print('LOCAL_BUILT',len(objects),len(decisions),'REAL_IMAGES=0; NOT_SCIENCE_COMPLETE')
