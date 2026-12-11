"""Build the local evidence-based handoff; server bytes are references, not downloads."""
import csv,datetime,hashlib,json,re,shutil,ast
from pathlib import Path

ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'queued_run_20261015_9a699968'
AUDIT=ROOT.parent/'ztf_audit2_20261015_1d29e35d'
SERVER='REDACTED_LOCAL_PATH/ztf_sci_s0s1_20261015_5uk6a319'
Q='REDACTED_LOCAL_PATH/ztf_queued_20261015_nJDvJzDF/'
A='REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY/'
EVIDENCE_SHA='bb7e6dd69162bf0b29633b23915b5886a6d27a28ab9d34038cf641181b330632'
MANIFEST_SHA='22cc88831bcdaeed5d8fc310c266501a063c185acdd1aa79261edc3a625894c0'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(name,x):
    if (ROOT/name).exists():
        assert json.loads((ROOT/name).read_text(encoding='utf-8')) == x, 'EXISTING_DIFFERENT:'+name
        return
    with (ROOT/name).open('x',encoding='utf-8',newline='\n') as f:json.dump(x,f,indent=2,ensure_ascii=False,allow_nan=False);f.write('\n')
def txt(name,s):
    with (ROOT/name).open('x',encoding='utf-8',newline='\n') as f:f.write(s)
def update(name,x):
    p=ROOT/name;d=json.loads(p.read_text(encoding='utf-8'));d.update(x);p.write_text(json.dumps(d,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

def main():
    now=datetime.datetime.now().astimezone().isoformat()
    archive=ROOT/'historical_references';archive.mkdir(exist_ok=True)
    records=[]
    for p in (OLD/'baseline.py',OLD/'HANDOFF_REPORT.txt',OLD/'SPLIT_CONTRACT.json',OLD/'SELECTED_INPUTS.csv',AUDIT/'SEMANTICS.json'):
        dest=archive/p.name
        if dest.exists(): assert sha(dest)==sha(p)
        else: shutil.copyfile(p,dest)
        records.append({'source':str(p),'local_copy':str(dest.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':sha(p),'copy_equal':sha(dest)==sha(p)})
    write('HISTORICAL_REFERENCE_INDEX.json',{'scope':'Read-only reuse; old policies superseded by SCI-20261015-v1','records':records})
    code=ast.parse((ROOT/'s1_readonly.py').read_text(encoding='utf-8'))
    # Literal source paths reconstructed using the same fixed plan; no remote reads here.
    paths=[Q+'DATA_CONTRACT.json',Q+'PACKAGE_MANIFEST.json',Q+'DRY_RUN.json',Q+'SELECTED_INPUTS.csv',Q+'CLEANING_RULES.json',A+'SEMANTICS.json',A+'text_evidence_04.json',A+'text_evidence_07.json',
           'REDACTED_LOCAL_PATH/egs47/copy_coadd_data.sh']
    paths += ['REDACTED_LOCAL_PATH/egs47_all_results/CCD'+i+'/state.json' for i in ('01','02','06','16')]
    paths += ['REDACTED_LOCAL_PATH/egs47/AGN-curve/workspace_ccdid-'+i+'/auto_group.csv' for i in ('1','3')]
    paths += [A+'header_00.json',A+'header_01.json','REDACTED_LOCAL_PATH/egs47_all_ccd/README_服务器运行说明.md',Q+'SERVER_FINAL_SUMMARY.json',Q+'SOURCE_STAT_FINAL.json']
    sizes=[688961,57079,2362,2687,1059,6225,932871,148429,1454,49554,42505,39719,44581,865,775,18924,18925,14576,2488,2555]
    reads=[{'id':i,'path':p,'stat_size':n,'bytes_read':0 if i in (0,6,7) else n,'range':None if i in (0,6,7) else [0,n],
            'status':'OVER_SINGLE_FILE_LIMIT_NOT_READ' if i in (0,6,7) else 'COMPLETE_READ','stat_before_after_final_equal':True,
            'full_source_sha256_authority':SERVER+'/S1_EVIDENCE.json#/evidence/'+str(i),
            'evidence_container_sha256':EVIDENCE_SHA} for i,(p,n) in enumerate(zip(paths,sizes))]
    assert sum(r['bytes_read'] for r in reads)==306333
    write('S1_READ_LEDGER.json',{'scope':'LOCAL_SUMMARY_OF_OBSERVED_SERVER_OUTPUT_NOT_DOWNLOADED_FULL_EVIDENCE',
          'server_evidence_sha256':EVIDENCE_SHA,'paths_attempted':20,'files_read':17,'source_bytes_read':306333,'read_records':reads,
          'single_file_cap':131072,'total_text_cap':2097152,'max_source_files':20,'science_rows':0,'new_FITS_headers':0,
          'overlimit_file_prefixes_read':False,'new_source_reading_stopped':True})
    server_artifacts=[
      ('CONTRACT_REFERENCE_CHECK.json',1439,'3ce3af24509077da43b72878f0c82ed2b662f72bb5d2cf1024321db962f35f72'),
      ('SERVER_FREEZE.json',1022,'6cbf684c3f6ba884268485cdac7edd3fc59934f11c0c73008b369ac058b227a6'),
      ('astrometry_evidence.json',1452,'1703849e5d87276ebf7ddf95723bfa885e2d4b8ff1c967647e01d01ed1019b0f'),
      ('footprint_status_v2.csv',3289,'fbfd43d5f1fa72a7e59608dcaf6881789d16d66d4457e13d0a67a064b7a9719f'),
      ('label_source_evidence.json',754,'16bb420f94d2408e9975b2776fb9e0c4e51460230f7e5a46fe926e4ec0b36b63'),
      ('lineage_evidence.json',4700,'ca1bdde4628113bbd2e7f88f2f39621169d4c4ef79c64063d9dc9622d0cccc67'),
      ('photometry_evidence.json',3349,'a716363f318ba9771b026dff2311cbf68706cbfdbf0f8ad5e2c8b66026eb1de9'),
      ('window_membership.json',7665,'b660f6f96f69cc8d558d7f5edbfb94e5da0db8a1d163dbc5b2cdeb628a3a1d20')]
    for _,_,s in server_artifacts:assert len(s)==64
    write('SERVER_ARTIFACT_REFERENCES.json',{'server_directory':SERVER,'manifest_sha256':MANIFEST_SHA,'manifest_entries_verified':20,
          'manifest_all_sizes_and_hashes_pass':True,'directory_bytes_final':407503,
          'evidence_container':{'path':SERVER+'/S1_EVIDENCE.json','bytes':347379,'sha256':EVIDENCE_SHA},
          'selected_artifacts':[{'path':SERVER+'/'+n,'bytes':b,'sha256':s} for n,b,s in server_artifacts],
          'scope':'References transcribed from visible terminal; none are downloaded full server files',
          'late_manifest_exclusions':['SERVER_ARTIFACT_MANIFEST.json itself','finalize_repair.log','finalize_repair.exit'],
          'obsolete_file':'footprint_status.csv is header-only from failed finalizer; accepted file is footprint_status_v2.csv'})
    common={'artifact_scope':'LOCAL_SUMMARY_VIEW_NOT_SERVER_FULL_FILE','source_container':SERVER+'/S1_EVIDENCE.json','source_container_sha256':EVIDENCE_SHA,'state':'PARTIAL'}
    write('lineage_evidence.json',dict(common,status='SUPPORTED_NOT_LINKED',refs=[1,2,8,9,10,11,12],
          expected_contract_sha256='293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7',
          manifest_and_dry_run_reference_agree=True,actual_contract_content_hash_reverified=False,
          copy_script_base='REDACTED_LOCAL_PATH/egs47/AGN-curve',copy_destination='REDACTED_LOCAL_PATH/egs47',
          state_CCDs=[1,2,6,16],state_values=['COMPLETE']*4,state_source_root='REDACTED_LOCAL_PATH/egs47',
          root_CCD_target_copy_mapping='UNKNOWN',user_location_note='egs47/CCD1..16 has g/r coadds and catalogs; AGN-curve has code/details. User statement is retained but not treated as a per-file lineage certificate.'))
    write('astrometry_evidence.json',dict(common,status='UNKNOWN',refs=[15,16],
          header_cache_paths=[A+'header_00.json',A+'header_01.json'],new_fits_reads=0,
          inspected_WCS_epoch_filter_fields_present_by_header_and_HDU=[[{},{}],[{},{}]],axes_frame_epoch='UNKNOWN',footprint='UNKNOWN',
          canonical_identity='UNKNOWN',association_enabled=False,note='Empty selected fields in each of the two cached headers; not a claim that all possible headers/evidence anywhere are absent.'))
    write('window_membership.json',dict(common,status='INTERVALS_ONLY_MEMBERSHIP_UNKNOWN',refs=[13,14],
          workspace_CCDs=[1,3],interval_counts=[21,19],columns=['start_jd','end_jd','num_g','num_r'],
          exposure_members='UNKNOWN',weights='UNKNOWN',timescale='UNKNOWN',target_copy_link='UNKNOWN',
          exposure_disjointness='UNKNOWN',opportunity_denominator=None,valid_r_windows_per_object=None,
          intervals_full_authority=SERVER+'/window_membership.json',physical_time_features_enabled=False))
    write('photometry_evidence.json',dict(common,status='UNKNOWN',refs=[4,9,10,11,12],
          historical_gate_value='PARTIAL_EXPLORATORY_GATE_AVAILABLE_WITH_CELL_MASKING',
          historical_partial_gate_opens_SCI_gate=False,relative_calibration_verified=False,noise_covariance_verified=False,
          zero_mag_added=False,raw_sentinel_preserved=True,science_sentinel_masked=True,
          absolute_zero_point_unknown_alone_is_not_sufficient_reason_to_block_relative_P=True,
          actual_P_block='No verified relative calibration, memberships, covariance and per-object qualification'))
    write('label_source_evidence.json',dict(common,status='UNLABELED',refs=[17],guide_lines=[14,20,159,166,181,183],
          reliable_labels_added_this_task=0,reliable_labels_total=None,canonical_objects=None,
          public_document_evidence='catalog_document_evidence.json',private_catalog_queries=0,
          policy_definitions_frozen=True,object_evidence_verified=False))
    selected=list(csv.DictReader((OLD/'SELECTED_INPUTS.csv').open(encoding='utf-8')))
    with (ROOT/'footprint_status.csv').open('x',encoding='utf-8',newline='') as f:
        fields=['file_id','source_file','measurement_rows','nominal_ccd','nominal_band','nominal_window','field','footprint','origin_family','class','evidence_grade','verified_band','verified_epoch']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in selected:
            m=re.search(r'/CCD(\d+)/ccd\d+_([gr])_coadd_var_(\d+)',r['source_file'])
            line={k:'UNKNOWN' for k in fields};line.update(file_id=r['file_id'],source_file=r['source_file'],measurement_rows=r['rows'],nominal_ccd=m[1],nominal_band=m[2],nominal_window=m[3]);w.writerow(line)
    write('FOOTPRINT_CROSSTAB_STATUS.json',{'state':'BLOCKED','true_field_by_origin_class_grade_band_crosstab':None,
          'reason':'No verified physical field/canonical objects/labels; 22 input-table rows are not independent sky fields or object counts',
          'table_count':22,'measurement_rows':1639079,'CCD_identifiers':16,'independent_field_count':None,
          'source':'Local prior selection CSV plus current server selection metadata; current server actual CSV column is path, local reference is source_file'})
    update('data_contract_v2.json',{'authoritative_previous_contract':{'path':Q+'DATA_CONTRACT.json','expected_sha256':'293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7',
          'stat_size':688961,'new_server_verification':'REFERENCE_CONSISTENT_FULL_CONTENT_BLOCKED_SINGLE_FILE_LIMIT','full_content_hash_reverified':False},
          'server_selection_schema_difference':{'server':'path','local_reference':'source_file','repair_evidence':'FAILURE_LOG.json'}})
    update('READ_AUDIT_CURRENT.json',{'server_new_source_paths_attempted':20,'server_new_reads':17,'server_source_bytes_read':306333,
          'private_science_rows_read':0,'server_full_contract_read':False,'public_document_status':'catalog_document_evidence.json',
          'server_limits_enforced':'S1_READ_LEDGER.json'})
    write('FAILURE_LOG.json',{'events':[
        {'id':'F01','kind':'LOGIN_EXPIRED','detail':'Old shell showed exited process; reconnect redirected to NADC login','resolved':True,'resolution':'User explicitly authorized supplied credentials login in current IAB; no credentials retained in deliverables'},
        {'id':'F02','kind':'FINALIZER_SCHEMA_MISMATCH','detail':'Server CSV has path; local reference has source_file. First finalizer failed KeyError source_file, exit1','resolved':True,
         'resolution':'New finalize_s1_repair.py; new footprint_status_v2.csv; exit0; no new source read, no overwrite/delete','old_failed_file_retained':True},
        {'id':'F03','kind':'PUBLIC_DATAMODEL_ACCESS','detail':'DR16Q_v4 data model:400 Timeout; MPA-JHU three official datamodel links:Internal Error','resolved':False,'effect':'No invented numerical enum/quality adapter'},
        {'id':'F04','kind':'SOURCE_SINGLE_FILE_LIMIT','files':[reads[i] for i in (0,6,7)],'resolved':False,'effect':'No prefix read; no splitting/hash workaround; exact sizes reported'}]})
    command_names=['bootstrap','upload_s1_hash','s1_readonly','display_s1_log','inspect_cached_dryrun_copy','inspect_cached_states_windows','inspect_cached_contract_calibration','inspect_cached_header_rules','upload_finalizer_hash','finalizer_failed','display_finalizer_failure','inspect_cached_csv_header','upload_repair_hash','finalizer_repair','display_repair_result','final_artifact_verify','photometry_hash_transcription_check']
    write('RESOURCE_LEDGER.json',{'server_calls':[{'id':i+1,'purpose':n,'CPU_limit_seconds':30 if i==2 else 10,'wall_limit_seconds':60 if i==2 else 10,'AS_limit_bytes':1073741824,
          'measured_cpu_wall_rss':'Available in BOOTSTRAP/S1_EVIDENCE/SERVER_FREEZE for main processes; otherwise NOT_SEPARATELY_METERED'} for i,n in enumerate(command_names)],
          'server_controlled_calls':17,'server_conservative_CPU_charge_seconds':220,'server_controlled_wall_upper_seconds':220,
          'charge_basis':'16 auxiliary calls*10s + main parent30s +30s conservative reserve for sequential limit-probe children; wall16*10+60. Hard bounds are accounting bounds, not measured durations.',
          'limits':{'cumulative_CPU_seconds':300,'controlled_wall_seconds':600,'per_process_CPU_seconds':30,'per_process_wall_seconds':60,'AS_bytes':1073741824,'output_bytes':16777216,'free_before_write_bytes':10737418240},
          'measured':{'bootstrap_CPU_seconds':0.041241938,'bootstrap_body_wall_seconds':0.0024840794503688812,
          's1_parent_and_children_CPU_seconds':1.039718,'s1_wall_seconds':1.2154336404055357,'s1_parent_maxRSS_KiB':10732,'s1_child_maxRSS_KiB':6372,
          'timeout_probe_exit':124,'CPU_probe_exit':-9,'CPU_probe_wall_seconds':1.0039033144712448,
          'repair_CPU_seconds':0.009737051999999996,'repair_wall_seconds':0.023206233978271484,'repair_maxRSS_KiB':11668,
          'server_directory_bytes_final':407503,'free_bytes_checked':470101065203712},
          'precise_full_session_CPU_wall_RSS':'NOT_AVAILABLE; auxiliary calls and shell overhead not separately measured; no claim that main-process metrics cover entire session',
          'scientific_workers_parallel':False,'server_science_training':False,'source_read_ledger':'S1_READ_LEDGER.json',
          'local_test_resource_scope':'tests_synthetic/RESULTS.json; parent CPU and wall recorded, child CPU/peak memory not separately metered'})
    write('FIT_LEDGER_STATUS.json',{'stage':'SCI_FIRST_BASELINE_CUMULATIVE','limit':24,'actual_science_fit_calls_this_stage':0,'actual_synthetic_fit_calls':0,
          'simulation_START_events':24,'simulation_calls_estimator_fit':False,'real_ledger':'persistent_fit_ledger/fits.jsonl',
          'real_ledger_events':['INIT'],'historical_legacy_research_fits':'NOT_RECONSTRUCTED_NOT_CLAIMED_ZERO',
          'prior_two_preparation_rounds_reported_fit_calls':0})
    with (ROOT/'EVIDENCE_INDEX.csv').open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(['id','topic','evidence','status','limitation'])
        for row in [('E01','policy','SOURCE_VERIFICATION.json','VERIFIED','19 manifest entries; original source bytes retained'),
                    ('E02','S0 tests','tests_synthetic/RESULTS.json','9 PASS;4 PARTIAL;9 NOT_RUN','SYNTHETIC only; actual fits0'),
                    ('E03','contract','lineage_evidence.json;S1_CONTRACT_AND_LABEL_LIMITS.png','REFERENCE_CONSISTENT','688961B full contract not read'),
                    ('E04','lineage','lineage_evidence.json;S1_REFERENCE_LINEAGE.png','SUPPORTED_NOT_LINKED','egs47 to root CCD copy link unknown'),
                    ('E05','astrometry','astrometry_evidence.json','UNKNOWN','two cached headers; no new FITS reads'),
                    ('E06','windows','window_membership.json;S1_REFERENCE_LINEAGE.png','INTERVALS_ONLY','21/19 intervals; actual members unknown'),
                    ('E07','photometry','photometry_evidence.json','UNKNOWN','historical partial gate not SCI approval'),
                    ('E08','labels','label_source_evidence.json;catalog_document_evidence.json','PARTIAL','document fields only; no actual labels'),
                    ('E09','server manifest',SERVER+'/SERVER_ARTIFACT_MANIFEST.json','20/20 VERIFIED',MANIFEST_SHA),
                    ('E10','freeze','S1_FINAL_VERIFICATION.png','VERIFIED','exit0/1/0 preserved; final407503B'),
                    ('E11','resource','RESOURCE_LEDGER.json','BOUNDED_WITH_METERING_GAPS','auxiliary exact timings unavailable'),
                    ('E12','download','DOWNLOAD_LEDGER.json','BLOCKED','H remains UNKNOWN'),
                    ('E13','fit','FIT_LEDGER_STATUS.json','NOT_RUN','S2-S6 not started')]:w.writerow(row)
    txt('QUESTIONS_FOR_ASTRA_PRO.txt','SCI-20261015-v1 未作科学变更；以下仅供用户转交，不自动联系Pro。\n\n'
        'Q1（未来S3前）：Gaia DR3 SOS表已找到类型和质量字段。请确定或提供可复核的专类质量接纳规则，尤其eclipsing binary global_ranking的用途/阈值。该量是几何模型质量，不是恒星身份后验；本轮不擅定阈值、不据此贴标签。\n'
        'Q2（条件问题，尚不执行）：如果目标副本始终无法取得成员表、相对标定及真实r多历元，是否另立“静态形态可分性试点”？现政策未批准它替代P主任务，本轮未启动。\n\n'
        '不是科学裁决的问题：688961B合同超128KiB限额、下载历史H、登录、原始生成资料、依赖安装，分别交dot/用户/证据持有人；不得借这些问题放宽科学门。\n')
    txt('NEXT_ACTIONS.txt','当前停止点：S0材料/新代码/合成检查已交；S1完成20路径有界尝试并冻结。S2—S6均未开始。\n\n'
        '1. dot/用户技术授权：如需完整复核，只增加一次对 '+Q+'DATA_CONTRACT.json 的全文读取，准确688961字节，单文件上限需从131072升至至少688961。建议仍限单过程AS1GiB/CPU30s/墙钟60s，不读科学行，不下载科学载荷。累计文本若追加将为995294B，仍低于2MiB；但本轮不自动追加/重置。\n'
        '2. 证据持有人：提供root /CCD*与egs47/CCD*的复制版本映射、真实WCS/epoch/filter、曝光成员/权重/机会分母、同方法相对标定和噪声协方差的已定位小文件。不要再洗22表。\n'
        '3. SDSS文档持有人：补DR16Q_v4完整data model和MPA-JHU DR8精确字段/数字枚举；已失败链接见catalog_document_evidence.json。\n'
        '4. Astra Pro：审阅QUESTIONS_FOR_ASTRA_PRO.txt。本轮未更改类定义、关联/风险阈值、选型规则。\n'
        '5. 用户/预算持有人：给出可验证科学下载历史上界H及失败/重试账；H仍UNKNOWN，现1.259GB ZIP不下载。\n'
        '6. 环境负责人：已有环境缺sklearn；后续如批准独立环境安装需单独授权。Windows硬内存路径尚未实测，真实fit执行和序列化仍NOT_RUN。\n'
        '7. 只有身份→可靠标签→P资格→真实ID折分→本地环境各门通过、并收到后续阶段授权，才可能DEVELOPMENT_ONLY训练。真实最终测试未建立/封存状态UNKNOWN，不冒充sealed。\n'
        '完成本次交付后停止，等待用户将材料交dot/Pro审阅。\n')
    txt('HANDOFF_REPORT.txt',f'''SCI-20261015-v1 S0 / 有界S1 交接报告
生成时间：{now}
本地目录：{ROOT}
服务器目录：{SERVER}

STATE：S0 PARTIAL；S1 PARTIAL。授权范围内可完成的准备、检查和有界审计已收尾；真实数据就绪与研究尚未完成。
S0契约/修复代码/合成检查已交付，真实环境与模型集成验收尚未通过。S1完成固定20路径尝试，剩余证据缺口和单文件限额阻塞如实保留。不是训练许可。

1. 接续与版本
上一任务两轮报告合并已完成，未打断或并行启动清洗。完整读管理指令、SCI01/02/03/04/06及验收清单；01初次输出截断的163—242行已补读。05_READ_AUDIT和嵌套原ZIP未冒充全文审阅。PM及SCI两份校验清单共19条全部通过；原SCI字节未改。旧QUEUE/baseline只作历史参考。
当前明确使用Codex内置浏览器IAB。旧终端掉线后曾跳转NADC登录；用户随后明确提供凭据授权代登录，现已恢复。凭据没有进入本地/服务器脚本、报告、包或日志。本地新写只在本轮唯一目录；服务器新写只在上列唯一目录。

2. S0产物与实现
scientific_policy_manifest、evidence_requests、data_contract_v2、feature_registry_v1、split_policy_v2、persistent_fit_ledger齐全。
第9节八项修复代码/测试对照见SCI_SECTION9_IMPLEMENTATION_MAP.txt：对象唯一行与leakage group分离、固定ID折分输入/哈希核验、正向特征批准、classes_概率列、正确动作/排序分母、开发与holdout分离、跨进程持久计数、保存加载检查。
baseline_v2默认及--run均保持阻塞；future_fit_adapter只提供未执行的未来二分类单折接线，不是已验证生产训练器。Dummy/LR/HGB模型工厂与24次计划登记，未运行全比较/迁移/三分类。
科学白名单为空，RAW/NUMERIC/SCIENCE三层分开；MAG99保留原值但科学视图屏蔽，不默认加zero_mag，不按FLAGS大小筛选，不把CLASS_STAR当真值。
真实开发ID→fold名单尚无；tests_synthetic名单全部是合成标识。holdout_policy_frozen=true，而实际holdout名单/封存=null（UNKNOWN）。未读真实最终测试特征/标签。

3. 测试与环境
22项清单：9 PASS，4 PARTIAL，9 NOT_RUN，0 FAIL；详见tests_synthetic/RESULTS.json逐项固定输入哈希、代码哈希、预期/实际/未完成内容。
已跑：原值/mask、对象/标签冲突、冻结折分、防泄漏、训练折参考预处理、动作/AP分母、持久锁和重启/失败预算、固定概率替身保存加载、默认阻塞。实际科学fit=0；实际合成fit=0；24个START仅为台账模拟事件。
NOT_RUN主要为S2/S3/S4关联/标签/窗口/特征引擎与真实模型/Windows硬内存路径。静态/合成检查不等于真实训练成功。
现项目Python3.13.13，numpy/sklearn/scipy/astropy均不可用；没有安装。已有旧bundled环境的历史记录不冒充本次完整环境复测。真实模型训练、分类指标和效果均N/A。

4. S1实际证据与限额
固定20个已定位路径；17份完整小文本/JSON读取，共306333B。3份只stat未读：DATA_CONTRACT.json 688961B，text_evidence_04.json 932871B，text_evidence_07.json 148429B，均超过131072B单文件限额。不拆段绕限额，不读前缀，不重哈希大包。
实际科学表行0；新FITS头0（复用2份旧缓存头JSON）；图像/VIGNET0；全库递归枚举0。20路径stat前/后/收尾一致，不能解释为未全文哈希文件的逐字节证明。
当前小PACKAGE_MANIFEST全文哈希与历史值一致，DRY_RUN与其登记契约SHA一致：293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7。但契约原件全文未读/未重新哈希，结论仅REFERENCE_CONSISTENT。
复制脚本与CCD1/2/6/16历史state source_root指向egs47，不能确认根目录CCD副本谱系。用户补充egs47内有CCD1—16和AGN-curve细节，保留为位置线索。
两个缓存头缺所查CTYPE/RADESYS/DATE-OBS/MJD-OBS/FILTER等字段；WORLD单位deg不证明坐标架/epoch。真实天区和足迹UNKNOWN，16CCD不是16天区。
workspace1/3的auto_group分别21/19区间，只含start_jd/end_jd/num_g/num_r；真实曝光成员、权重、时间尺度、目标副本链接、机会分母UNKNOWN。
旧校准门只称PARTIAL_EXPLORATORY_GATE_AVAILABLE_WITH_CELL_MASKING，不等于SCI相对标定或P批准。绝对零点未知并非唯一阻塞原因，当前相对标定/协方差/窗口证据也未过门。
来源指南仍明确候选/图像请求非确认。公开SDSS/Gaia版本文档核对另存catalog_document_evidence.json；部分SDSS datamodel访问失败，未猜枚举。无逐对象目录查询、无标签写入。

5. 数量必须分开
22表、1639079条测量、16个CCD标识来自既有清单，并在当前服务器缓存清单重算确认。
确认规范天体数UNKNOWN，可信标签总量UNKNOWN，本轮新增可信标签0；真实field×origin×class×grade交叉表无法建立。footprint_status列UNKNOWN，不伪造0个冲突或16个独立天区。

6. 资源、错误与冻结
服务器每个受控调用AS≤1GiB；主审计CPU30s/墙钟60s，其他16次调用各CPU10s/墙钟10s。timeout探针返回124；CPU探针被信号9终止，限额继承核对通过。
主审计实测父+子CPU1.039718s、墙钟1.215434s；父RSS10732KiB，子6372KiB。修复整理CPU0.009737s、墙钟0.023206s、RSS11668KiB。辅助命令和shell的精确资源未逐项计量，不能将上述值当全会话总量。
累计保守计费CPU220s≤300s、受控墙钟上界220s≤600s（17调用并为探针额外预留30CPU秒），不是实测耗时。磁盘可用470101065203712B，最终新目录407503B≤16MiB。
首次整理因path/source_file差异退出1，失败文件原样保留；独立修复退出0且无新源读取。主审计退出0。三个退出码0/1/0和产物校验截图齐备。最终manifest20项大小/哈希全部通过。
完整服务器manifest SHA256：{MANIFEST_SHA}
S1_EVIDENCE.json：347379B；SHA256：{EVIDENCE_SHA}
本地同名lineage/astrometry/window/photometry等明确为摘要引用视图，非下载的完整服务器原件；完整源记录、stat和哈希在服务器。

7. 下载/拟合/后续停止
本轮科学下载尝试/成功/失败/重试=0；服务器报告文件下载=0。浏览器显示与公开文档工具流量未计量。历史实际累计与可信H上界仍UNKNOWN，绝不重置0；科学下载BLOCKED，旧1.259GB包仍在服务器。
本轮实际fit0，未来SCI首轮累计硬限24保留；旧历史研究fit未重建，不声称全项目从未训练。所有未来真实训练只能本机且需后续授权和证据门通过。
S2—S6未开始。科学问题见QUESTIONS_FOR_ASTRA_PRO.txt；技术限额/证据/预算/环境事项见NEXT_ACTIONS.txt。此交付后停止，等待用户转交dot/Pro验收。
''')
    txt('SCI_汇报摘要.txt','SCI-20261015-v1 S0/S1 汇报口径\n\n'
        '本次完成了政策和工程门控准备、合成验收及有界补证；未完成训练数据就绪，未训练。\n'
        'S0：新契约、空科学白名单、开发/最终测试分离、对象级/分组/计数/序列化代码；22项测试9通过、4部分、9未执行。\n'
        'S1：固定20路径，17份共306333B可读；3份超128KiB未读。契约索引一致，全文复核仍缺。\n'
        '仍缺：root CCD与egs47复制链、WCS/epoch、曝光成员与相对标定、可信对象与标签。\n'
        '22表1639079是测量条数，不能当独立对象数；CCD不能当天区。\n'
        '资源受限执行结束；407503B服务器小产物，20项manifest校验通过；一次字段错误已保留日志并修复。\n'
        '下载H仍UNKNOWN；本轮科学下载0、实际fit0；测试封存实际状态UNKNOWN，未读取最终测试数据。\n'
        '下一步先补最小证据/合同单文件授权，再按S2—S6另行排程；新的科学质量阈值交Astra Pro。\n')
    write('STAGE_STATE.json',{'generated_at':now,'S0':'PARTIAL','S0_offline_preparation_completed':True,
          'S0_real_environment_model_integration':'NOT_RUN','S1':'PARTIAL','S1_bounded_execution_completed':True,
          'S2':'NOT_STARTED','S3':'NOT_STARTED','S4':'NOT_STARTED','S5':'NOT_STARTED','S6':'NOT_STARTED',
          'real_training':'NOT_RUN','actual_fit_calls':0,'science_download_bytes_this_task':0,
          'stop':'Authorized S0/S1 handoff; no further processing after final delivery'})
    print(json.dumps({'handoff_generated':True,'server_evidence_bytes':347379,'server_directory_bytes':407503,'source_reads':17,'source_bytes':306333}))

if __name__=='__main__':main()
