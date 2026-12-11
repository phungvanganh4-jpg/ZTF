"""Freeze the successful bounded supplement, reusing already-tested local fixes."""
import ast
import csv
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRIOR = ROOT.parent/'sci_s0_s1_repair_20261015_62c42492'
SERVER = 'REDACTED_LOCAL_PATH/ztf_s0s1_repair_20261015_9f97ac72'
OLD_SERVER = 'REDACTED_LOCAL_PATH/ztf_sci_s0s1_20261015_5uk6a319'


def sha(raw): return hashlib.sha256(raw).hexdigest()


def read(name): return json.loads((ROOT/name).read_text(encoding='utf-8'))


def write(name, value):
    path = ROOT/name; path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def csv_write(name, rows):
    output=io.StringIO(); fields=list(rows[0]); writer=csv.DictWriter(output,fieldnames=fields)
    writer.writeheader(); writer.writerows(rows); write(name,output.getvalue())


view=read('server_views/CONTRACT_REVIEW_SUMMARY.ui.json')
summary=read('server_views/PROBE_SUMMARY.ui.json')
final=read('server_views/FINAL_VERIFICATION.ui.json')
server_manifest=read('server_views/FINAL_SERVER_MANIFEST.ui.json')
details=read('server_views/CACHE_STRUCTURED_DETAILS.ui.json')
assert summary['read_result']['hash_equal'] and summary['read_result']['stat_equal']
assert final['contract_final_stat']==summary['read_result']['stat_before']
assert final['CPU_charge_cumulative']==275 and final['controlled_wall_upper_cumulative']==310
assert view['file_count']==22 and view['row_sum']==1639079 and view['column_record_count']==1056

# UI clipboard preserves integer digits but changes LF to CRLF. Keep the raw UI
# text, and verify LF-normalized bytes against server SHA256. Never round-trip
# stat nanoseconds through JavaScript Number.
ui_checks=[]
expected={x['path']:x for x in server_manifest['files']}
expected['FINAL_SERVER_MANIFEST.json']={'sha256':final['manifest_sha256']}
expected['FINAL_VERIFICATION.json']={'sha256':'9c018adad02a634f26b413d495046c5eb091b3789dba0c52ae0935c200e51157'}
for p in sorted((ROOT/'server_views').glob('*.ui.json')):
    name=p.name.replace('.ui.json','.json'); raw=p.read_bytes(); normalized=raw.replace(b'\r\n',b'\n')
    assert name in expected and sha(normalized)==expected[name]['sha256'], ('UI_COPY_HASH_MISMATCH',name)
    ui_checks.append({'view':p.relative_to(ROOT).as_posix(),'server_file':SERVER+'/'+name,
        'UI_bytes':len(raw),'normalized_LF_bytes':len(normalized),'sha256_normalized':sha(normalized),
        'matches_server_hash':True,'scope':'Generated metadata/reference report, not original scientific file'})
write('UI_VIEW_VERIFICATION.json',{'status':'PASS','method':'Read-only file preview, Select All + Copy; CRLF normalized solely for hash comparison',
    'integer_precision':'Original clipboard text retained and parsed with Python integer support; no JS numeric reserialization',
    'copies':ui_checks,'original_contract_copied_to_local':False,
    'file_download_operations':0,'UI_metadata_text_bytes_copied':sum(x['UI_bytes'] for x in ui_checks)})

write('SERVER_CONTRACT_REFERENCE_VIEW.json',{'scope':'LOCAL_REFERENCE_VIEW_OF_FULLY_HASH_VERIFIED_SERVER_CONTRACT',
    'status':'PASS_CONTRACT_VERSION_ONLY','read_result':summary['read_result'],'final_stat':final['contract_final_stat'],
    'difference_from_expected_contract':'NONE_BYTE_HASH_MATCH','all_science_files_reverified':False,
    'semantic_status':'UNLABELED; CANONICAL_ID_UNKNOWN; P_NOT_APPROVED',
    'source_JSON_keys':view['top_level_keys'],'top_level_raw_values':view['top_level_values_except_files_columns'],
    'source_version':view['top_level_values_except_files_columns']['version'],
    'science_policy_version':'SCI-20261015-v1; separate from historical queued-thin-1.0 data contract',
    'details_view':'server_views/CONTRACT_REVIEW_SUMMARY.ui.json','source_text_cumulative':995294,
    'new_original_source_paths':0,'other_oversize_files_read':False})

table=[]
for entry in view['files']:
    table.append({'file_id':entry['file_id'],'json_pointer':entry['json_pointer'],'path':entry['path'],
        'size_in_contract':entry['stat']['size'],'mtime_ns_in_contract':entry['stat']['mtime_ns'],
        'inode_in_contract':entry['stat']['inode'],'device_in_contract':entry['stat']['device'],
        'rows':entry['rows'],'row_width':entry['row_width'],'raw_numeric_row_bytes':entry['raw_row_bytes'],
        'data_offset':entry['data_offset'],'ccd':entry['ccd'],'band_hint':entry['band_hint'],
        'window_hint':entry['window_hint'],'hint_evidence':entry['hint_evidence'],
        'band_verified':entry['band_verified'],'time_verified':entry['time_verified'],
        'independent_sky_domain':entry['independent_sky_domain'],'original_header_evidence':entry['original_header_evidence'],
        'selected_WCS_epoch_filter_header_fields':json.dumps(entry['selected_header_fields']),
        'current_original_science_file_stat_reverified':False})
csv_write('CONTRACT_22_FILE_REFERENCE.csv',table)
write('CONTRACT_FIELD_REFERENCE.json',{'scope':'Exact schema/raw values from verified historical contract, not science approval',
    'file0_columns':view['first_file_columns'],'all22_dtypes':[{'file_id':f['file_id'],'pointer':f['json_pointer']+'/dtype','dtype':f['dtype']} for f in view['files']],
    'full1056_column_records_server_pointer':SERVER+'/CONTRACT_POINTER_INDEX.json#/groups/version_stat_columns',
    'excluded_from_thin_numeric_data':'VIGNET source column 30; no VIGNET values requested',
    'selected_header_fields_checked':['CTYPE1','CTYPE2','CUNIT1','CUNIT2','RADESYS','RADECSYS','EQUINOX','MJD-OBS','DATE-OBS','FILTER','FILTERID','CRVAL1','CRVAL2','CRPIX1','CRPIX2','TIMESYS','PHOTZP','MAGZP','ZP','FLXSCALE','EXPTIME','ORIGIN','HISTORY'],
    'selected_fields_present_count_by_file':[len(f['selected_header_fields']) for f in view['files']],
    'meaning':'Those exact keys absent from all 22 contract-embedded headers; not proof that no other evidence exists.'})

# Product references are joins of two observed JSON values. Record that inference
# and the original pointer, and never claim the target path was opened or exists now.
candidates=[]
for item in details['details']:
    if item['record_id'] not in (9,10,11,12): continue
    leaves={x['json_pointer']:x['raw_value'] for x in item['exact_pointer_values']}
    for stage_name in ('calibration','ingest','slim'):
        base=leaves.get('/stages/'+stage_name+'/path')
        for pointer,value in leaves.items():
            if pointer.startswith('/stages/'+stage_name+'/products/') and pointer.endswith('/relative_path'):
                prefix=pointer.rsplit('/',1)[0]
                if stage_name=='slim' and str(value).endswith('.fits'): continue
                candidates.append({'record_id':item['record_id'],'source_state':item['source_path'],
                    'source_state_sha256':item['source_sha256'],'json_pointer':pointer,'stage':stage_name,
                    'stage_path_raw':base,'relative_path_raw':value,
                    'candidate_path':base+'/'+value if base else 'UNKNOWN',
                    'path_basis':'JOIN_OF_OBSERVED_STAGE_PATH_AND_RELATIVE_PATH_NOT_DEREFERENCED',
                    'recorded_bytes':leaves.get(prefix+'/bytes'),'recorded_sha256':leaves.get(prefix+'/sha256'),
                    'target_read_this_supplement':False,'exists_now':'NOT_CHECKED'})
csv_write('OBSERVED_CANDIDATE_POINTERS.csv',candidates)
write('OBSERVED_CANDIDATE_POINTERS.json',{'scope':'References only; no new source paths read','candidates':candidates})

requests=read('PRECISE_EVIDENCE_REQUESTS.json')['requests']
for request in requests:
    if request['gap']=='CONTRACT_VERSION':
        request.update(status='PASS_VERSION_ONLY',existing_support='688961B single read; full SHA matches; before/after/final stat equal; version queued-thin-1.0',
                       specific_missing_fields='No contract version gap; does not verify science source files',question_to_data_holder='合同补读已完成，无需重复。',
                       evidence_reference='SERVER_CONTRACT_REFERENCE_VIEW.json; server_views/FINAL_VERIFICATION.ui.json')
    if request['gap']=='WCS_EPOCH_FILTER':
        request['existing_support']='22个合同内header均无所查WCS/epoch/filter键；/coordinates/axes_frame=UNKNOWN,/coordinates/epoch=UNKNOWN；/files/i/band_verified=UNKNOWN'
    if request['gap']=='CANONICAL_ID_AND_LABELS':
        request['existing_support']='/canonical_source_id=UNKNOWN; /measurement_identity=exact source path | HDU1 | zero-based original row; /labels/state=UNLABELED; /labels/trusted_label_count=UNKNOWN'
    if request['gap']=='WINDOW_MEMBERS':
        request['existing_support']+="；合同/time/membership=UNKNOWN,/time/timescale=UNKNOWN。缓存state登记了epoch_map.csv和r_data.csv候选指针，未读取内容。"
    relevant={'ROOT_COPY_LINEAGE':('manifest.csv','input_integrity.csv','raw_ingest_reconciliation.csv','checksum_audit.csv'),
              'WINDOW_MEMBERS':('epoch_map.csv','auto_group.csv','g_data.csv','r_data.csv','this_ccdid.csv'),
              'RELATIVE_CALIBRATION':('findings.md','summary.json','global_metrics.csv','input_integrity.csv','zeropoint_audit.csv'),
              'NOISE_COVARIANCE':('zeropoint_audit.csv','run_summary.json','findings.md'),
              'CANONICAL_ID_AND_LABELS':('sources_g.csv','sources_r.csv','match_audit.csv')}.get(request['gap'])
    if relevant:
        found=[c for c in candidates if Path(c['relative_path_raw']).name in relevant]
        request['observed_candidate_paths']=' | '.join(c['candidate_path'] for c in found)
        request['evidence_reference']+='; OBSERVED_CANDIDATE_POINTERS.csv (exact source pointer, recorded size/hash; paths joined from observed values)'
        request['specific_missing_fields']+='；现已定位候选文件引用，尚未跟读或验证内容。请持有人确认所需字段是否存在及数据版本绑定。'
write('PRECISE_EVIDENCE_REQUESTS.json',{'scope':'Updated from verified contract and reused cached evidence; no recursive search or followed paths',
    'requests':requests,'source_contract_sha256':summary['read_result']['sha256'],'no_new_path_followed':True})
csv_write('PRECISE_EVIDENCE_REQUESTS.csv',requests)

write('RESOURCE_LEDGER.json',{'scope':'Cumulative conservative controlled-server accounting, not total infrastructure utilization',
    'previous_CPU_charge_seconds':220,'previous_controlled_wall_upper_seconds':220,
    'calls_this_supplement':[{'id':1,'purpose':'bootstrap/free disk/new unique directory','CPU_cap':5,'wall_cap':10},
      {'id':2,'purpose':'script hash + single contract read + reuse cache','CPU_cap':30,'wall_cap':60},
      {'id':3,'purpose':'script hash + cached structure + final manifest','CPU_cap':5,'wall_cap':10},
      {'id':4,'purpose':'all artifact hashes/final source stat/freeze receipt','CPU_cap':5,'wall_cap':10}],
    'supervision_CPU_reserve_seconds':10,'cumulative_CPU_charge_seconds':275,'CPU_limit_seconds':300,'remaining_CPU_seconds':25,
    'cumulative_controlled_wall_upper_seconds':310,'wall_limit_seconds':600,'remaining_wall_seconds':290,
    'per_process_AS_bytes':1073741824,'source_paths_cumulative':20,'new_original_source_paths':0,
    'source_text_before_bytes':306333,'new_original_source_bytes':688961,'source_text_cumulative_bytes':995294,
    'source_text_limit_bytes':2097152,'generated_cache_reuse_bytes':347379*2,
    'cache_reuse_note':'S1_EVIDENCE already-read generated cache reused twice; original sources not reread and not recharged as new text',
    'main_measured':{k:summary[k] for k in ('cpu_seconds','wall_seconds','maxrss_KiB')},
    'finalizer_measured':{'CPU_seconds':0.08460356000000002,'wall_seconds':0.1045389175415039},
    'verification_measured':{k:final[k] for k in ('verification_cpu_seconds','verification_wall_seconds','verification_maxrss_KiB')},
    'new_server_directory':SERVER,'old_S1_directory':OLD_SERVER,'old_S1_bytes':407503,
    'old_plus_new_bytes_final':2911925,'output_cap_bytes':16777216,'free_bytes_before_final_write':final['free_bytes'],
    'minimum_free_before_write_bytes':10737418240,
    'UI_and_supervisory_exact_resources':'Not separately measured. CPU charges are caps plus conservative reserve, not measured session total; no claim of metering portal infrastructure.',
    'budget_reset':False,'new_science_rows':0,'new_FITS_headers':0,'science_downloads':0,'fit_calls':0})
source_ledger=read('predecessor/S1_READ_LEDGER.json')
source_ledger.update(scope='LOCAL_REFERENCE_VIEW_WITH_SINGLE_AUTHORIZED_CONTRACT_SUPPLEMENT',source_bytes_read=995294,files_read=18,
    source_original_files_fully_read_cumulative=18,paths_attempted=20,new_source_paths=0,single_file_cap=131072,
    single_file_exception={'path':summary['read_result']['source'],'cap':688961,'used_once':True},
    contract_full_read_record=summary['read_result'],final_contract_stat=final['contract_final_stat'])
source_ledger['read_records'][0].update(bytes_read=688961,range=[0,688961],status='COMPLETE_READ_HASH_VERIFIED',
    full_source_sha256=summary['read_result']['sha256'],supplement_server_reference=SERVER+'/CONTRACT_READ_RESULT.json')
write('S1_READ_LEDGER.json',source_ledger)
download=read('DOWNLOAD_LEDGER.json'); download.update(UI_metadata_text_bytes_copied=sum(x['UI_bytes'] for x in ui_checks),
    UI_transport_bytes='NOT_METERED; copied metadata text length is not total network bytes',history_upper_H='UNKNOWN',
    total_actual_history_bytes='UNKNOWN',new_science_download_bytes=0,new_science_download_attempts=0,new_server_report_file_downloads=0,
    reference_reports_copied_via_UI=True,original_contract_downloaded=False)
write('DOWNLOAD_LEDGER.json',download)

results=read('no_fit_tests/RESULTS.json')
checks=[]
for record in results['tests']:
    for name,digest in record.get('code_sha256',{}).items():
        assert sha((ROOT/name).read_bytes())==digest, ('TEST_CODE_CHANGED',name)
assert (ROOT/'persistent_fit_ledger/fits.jsonl').read_bytes()==(PRIOR/'persistent_fit_ledger/fits.jsonl').read_bytes()
write('LOCAL_TEST_REUSE_VERIFICATION.json',{'status':'PASS','tests_reexecuted_this_supplement':False,
    'reason':'No tested engineering code changed; all per-test code hashes match current files',
    'prior_result_sha256':sha((PRIOR/'no_fit_tests/RESULTS.json').read_bytes()),'current_result_sha256':sha((ROOT/'no_fit_tests/RESULTS.json').read_bytes()),
    'summary':results['summary'],'actual_fit_new_calls':0,'real_fit_new_START_events':0,
    'persistent_stage_ledger_note':'Inactive original repair INIT preserved; canonical future path remains pinned to prior repair. No second live budget created.'})
write('RESUMPTION.json',{'previous_repair_root':str(PRIOR),'previous_archive_sha256':'d0f0251fe288017fdf02efacf44398c4c8f86fe511213392ac13693ed0a6ccbe',
    'current_root':str(ROOT),'reason':'User restored server login; finish already-authorized single-contract supplement',
    'old_local_artifacts_changed':False,'new_server_root':SERVER,'policy_unchanged':True})
write('STATIC_VERIFICATION.json',{'scope':'AST checks of supplemental scripts; previously tested code unchanged',
    'files':[{'path':name,'sha256':sha((ROOT/name).read_bytes()),'parse':'PASS' if ast.parse((ROOT/name).read_text(encoding='utf-8')) else 'FAIL'}
        for name in ('prepared_contract_probe.py','finalize_supplement.py','update_supplement_reports.py','package_handoff.py')],
    'server_script_execution':'Both scripts completed; FINAL_VERIFICATION PASS',
    'real_model_and_Windows_hard_limit':'NOT_RUN'})

write('CONTRACT_FINDINGS.txt', '''合同全文核验与差异：PASS_VERSION_ONLY。
大小688961B，SHA256=293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7，前/后/收尾stat一致。与历史引用版本无字节差异；这不等于原始科学表重新核验。
完整合同留在服务器，本地是摘要引用视图。UI复制报告仅因CRLF/LF换行有字节差异，LF归一化后与服务器报告hash一致；原始UI文本也保留。纳秒时间按原文本由Python整数解析，未用JavaScript浮点重写。

准确键和值：
/version = queued-thin-1.0；这是历史薄表契约版本，当前科学政策仍SCI-20261015-v1。
/files 包含22项，/columns_by_file共1056项（22×48）；/files/i/stat、/dtype、/rows、/row_width、/data_offset及/original_header_evidence记录来源。逐表见CONTRACT_22_FILE_REFERENCE.csv，全部dtype及第一表48字段见CONTRACT_FIELD_REFERENCE.json。
/files/i/hint_evidence = FILENAME_ONLY；/band_verified、/time_verified、/independent_sky_domain均UNKNOWN。16个CCD编号不能当独立天区。每个名义CCD×band只有一个所选文件，不能由此得到对象多历元曲线。
22个合同内header均无本轮明确列出的WCS/epoch/filter等关键字；这是对合同内这22份header的检查，不是对服务器所有影像头的否定。
/coordinates/unit = deg as header；/axes_frame、/epoch = UNKNOWN；/EQUINOX_not_epoch = true。
/time/membership、/timescale = UNKNOWN；/filename_window_is_not_epoch = true。
/photometry/aperture_assignment、/zero_point_application、/AB_Vega = UNKNOWN。
/canonical_source_id = UNKNOWN；/measurement_identity仅为exact source path | HDU1 | zero-based original row，不是天体身份。
/labels/state = UNLABELED；/trusted_label_count = UNKNOWN；AGN/SF/Var字符串为历史未决说明，不替换SCI冻结的AGN/SF_SPEC/VSTAR定义。
/split_eligibility=false、/final_test_access=false；未读取最终测试集。
X/Y WORLD字段unit=deg，FLUX/FLUXERR字段unit=count；zero_mag_*字段unit=UNKNOWN，不能自动加到MAG上。MAG=99候选哨兵仍保留原值且科学视图禁用；FLAGS不按数值大小筛选；CLASS_STAR不当真值。

生成链和后续定位：缓存state给出了slim/ingest/calibration路径、products相对路径及登记bytes/hash。发现epoch_map.csv、zeropoint_audit.csv、input_integrity.csv、raw_ingest_reconciliation.csv、findings.md、summary.json、sources_*.csv、match_audit.csv及lightcurve NPZ的引用。准确JSON指针见OBSERVED_CANDIDATE_POINTERS；组合路径是由已见stage path + relative_path推导，未跟读、未重新stat。
这些指针改善下一轮定向取证位置，不能证明成员表已包含曝光ID或相对标定已符合SCI。候选表和历史COMPLETE状态不等于可信标签。科学门仍保持关闭。
''')

write('NEXT_ACTIONS.txt', '''本次定向补证和无fit修复已交付并停止，不继续S2—S6。
无需再读688961B合同或重洗22表。下一项最小依赖：证据持有人按PRECISE_EVIDENCE_REQUESTS与OBSERVED_CANDIDATE_POINTERS确认已定位的小文件能提供哪些字段，并给下一轮明确读取范围。
优先核查缓存登记的calibration/findings.md、summary.json、input_integrity.csv、raw_ingest_reconciliation.csv和ingest/epoch_map.csv、zeropoint_audit.csv：它们是否可绑定根CCD副本版本、真实r滤光片/时标、曝光成员/权重/机会分母、同方法相对标定及协方差？这里只定位了指针，没有自动读这些新路径。
候选指针表含历史登记大小/hash；超过128KiB的目标不能按旧单文件额度直接读取。当前20个原始路径额度已用尽，合同唯一例外已用一次；新路径需要下一轮明确授权，不能靠剩余资源自动扩范围。
当前累计服务器CPU275/300秒、受控墙钟310/600秒、原始文本995294/2097152B。剩余25CPU秒/290墙钟秒不自动使用，不重置。
对象身份、可信标签、P资格、真实开发折分仍缺证；白名单仍{}，不能训练。H仍UNKNOWN，科学下载BLOCKED。
现有科学问题仅保留Gaia DR3专类质量接纳，尤其EB global_ranking的用途/阈值。只有未来证明r多历元/相对标定/成员不可取得才考虑另立静态形态试点；目前不放弃P。
Windows硬限制与真实sklearn集成仍NOT_RUN；本次40项无fit通过记录已按代码hash复核沿用，没有重复fit或模拟测试。
最终测试集未读取；实际名单/封存证明仍UNKNOWN。交用户转dot/Pro审核后等待下一步。
''')
write('HANDOFF_REPORT.txt', f'''ZTF S0/S1 定向补证与无fit工程修复：服务器恢复后的更新交接
时间：{datetime.now().astimezone().isoformat()}
本地：{ROOT}
服务器：{SERVER}

结论：本次授权的合同定向补证、本地无fit修复与验收打包已完成。科学研究仍为PARTIAL/NOT_TRAINING_READY；不能称S0科学流水线全部完成或许可训练。

1. 已完成的补证
用户恢复登录后重新识别浏览器，使用实际IAB（本次ID3；历史ID2当前映射Chrome，未用Chrome执行任务）。原生终端可用；新服务器目录独立建立并检查≥10GiB可用。
唯一例外合同先stat=688961B，单次读入内存完成hash/JSON与摘要，SHA与历史引用一致，前后及最终stat相同。未重复读取合同；仅另外复用已读S1生成缓存两次，没有跟读新原始路径。
22表、1639079条测量、1056列定义记录得到合同内确认；stat/dtype/来源头路径及准确JSON键值进入引用清单。所有22合同内头均无本次指定WCS/epoch/filter键；波段/时间/天区验证、规范身份、可信标签及成员仍UNKNOWN。合同版本通过不等于原科学文件重新通过验证。
缓存精确定位了epoch_map、zeropoint_audit、calibration summary/findings等候选路径、bytes/hash和JSON指针。路径只登记，不读取其内容；详见精确证据请求表。

2. 无fit修复与验证
上版完成的内层658B SHA清单修复、核心P缺失/资格证据守卫、持久阶段期限均原样保留；代码hash与已运行的每条测试匹配。本轮沿用40 PASS、0 FAIL、3 NOT_RUN，没有无故重复测试。真实Windows硬限制/模型集成/P资格引擎保持NOT_RUN。
baseline默认和--run仍BLOCKED（前次实际检查及当前代码hash验证）；实际fit0，真实fit账新增START0。24个模拟START仅是SIMULATION_NO_FIT。真实阶段账仍未BEGIN，不因复制目录产生新预算。
科学规则/阈值/公式/类别与批准白名单未变，approved仍{{}}。MAG99、FLAGS、CLASS_STAR、zero_mag原处理边界保持。

3. 账目与验证
本次4个受控服务器调用：CPU上限5/30/5/5秒，墙钟10/60/10/10秒，AS均1GiB；另保守计入10CPU秒监督开销预留。累计CPU275/300秒，受控墙钟上界310/600秒，不是实测整机CPU总量。
主脚本实测CPU{summary['cpu_seconds']:.6f}秒/墙钟{summary['wall_seconds']:.6f}秒/RSS{summary['maxrss_KiB']}KiB；其他测量与范围见RESOURCE_LEDGER。门户基础设施与UI传输不冒充已完整计量。
原始文本累计995294B（306333+688961），原始路径仍20；科学表行0、新FITS头0、VIGNET0。复用缓存不重复计为新原始文本。
旧+新有界产物最终2911925B<16MiB；新目录约2504422B。最终11项服务器manifest逐项大小/hash全部PASS，合同收尾stat一致；验收回执与截图齐备。
科学下载尝试/成功/失败/重试均0，H仍UNKNOWN且不重置。通过浏览器只读预览复制了若干生成的元数据报告；UI文本字节数单独记录，不冒充网络流量或历史H。原始合同和科学包未下载。

4. 本地材料与闭合
报告、汇报摘要、合同22表引用、字段引用、精确证据请求、候选指针、修复差异、无fit结果、资源/下载/fit账、服务器引用视图、截图、各层清单均在更新包。
UI文本保留原始数字精度，换行LF归一化后hash与对应服务器报告一致。它们是生成的摘要/指针报告，不是完整原合同或科学数据。完整1.87MB合同指针索引留在服务器，其hash由最终manifest核验。
最终ZIP的CRC/本地各层manifest校验见ZIP_VERIFICATION.json（包外）；根清单不会再按basename漏掉内层SHA文件。旧交接包、旧代码和旧服务器产物均未改。

5. 仍未通过的条件与停止
真实对象身份/可靠标签/真实r多历元成员/相对标定和协方差/批准P/真实折分/本地真实模型环境仍未齐备；可信对象数与标签总数UNKNOWN，分类指标N/A。实际最终测试名单及封存证明仍UNKNOWN，本次未开启最终测试。
下一轮先核定已定位小证据文件的读取范围，不重洗22表、不因剩余预算扩路径。科学问题集中交用户给Astra Pro，本轮未调用新Pro。
已停止；S2—S6、训练、全量清洗和科学下载均未启动。下一项最小依赖见NEXT_ACTIONS.txt。
''')
write('汇报摘要.txt','''更新版交接已完成：服务器登录阻塞解除，688961B合同全文hash与历史版本一致，前/后/最终stat相同。
合同给出22表、1639079测量和1056字段记录；它仍明确身份/标签/时间成员/坐标架/波段验证等UNKNOWN。新增成果是准确合同引用与已定位的epoch_map、zeropoint_audit等候选指针，不是新可靠标签或训练数据。
三项本地工程修复保留，40无fit检查PASS、0FAIL、3真实集成NOT_RUN，代码hash复核一致。实际fit0；科学规则未变。
累计CPU275/300秒、受控墙钟310/600秒、文本995294/2097152B；旧+新服务器产物2911925B。11项服务器manifest验收PASS，最终本地包各层清单闭合。
H仍UNKNOWN，科学下载0；未重洗22表、未开S2—S6、未读取最终测试。已停止交用户审核。
''')
write('README.txt','''这是服务器恢复后的最终更新包，先读HANDOFF_REPORT.txt、CONTRACT_FINDINGS.txt和NEXT_ACTIONS.txt。
本次补证与无fit修复范围已完成；科学条件未齐备，不能训练。旧登录阻塞截图LOGIN_REQUIRED.png为历史状态，当前完成证据是SUPPLEMENT_FINAL_VERIFICATION.png。
no_fit_tests是上一版已跑结果，本轮按代码hash确认沿用，未重新执行。persistent_stage_ledger为未启动的旧INIT参考，不能复制或重置后获得新预算。
server_views里的.ui.json是门户只读预览复制文本。CRLF/LF归一化后的hash与服务器生成报告一致，见UI_VIEW_VERIFICATION.json；这些报告本身仍为原合同/缓存的摘要引用视图。服务器manifest引用的是远端文件，不要求把完整科学数据或原始合同打进本地包。
build_reports.py是此前登录阻塞版的生成源码，保留供溯源，不要直接重新运行覆盖新报告。本次更新用update_supplement_reports.py；package_handoff.py只在材料冻结后构建最终包。ZIP_VERIFICATION.json置包外避免自哈希。
source_package为冻结科学依据；predecessor为最初S0/S1历史材料。旧根目录及旧ZIP均保持原样，本包为唯一新增目录版本。
''')
index=[]
for name,scope in [('SERVER_CONTRACT_REFERENCE_VIEW.json','Verified full-contract status; reference view'),
    ('CONTRACT_22_FILE_REFERENCE.csv','Contract-listed file stats, not freshly re-statted science files'),
    ('OBSERVED_CANDIDATE_POINTERS.csv','Observed cache pointers; targets not opened'),
    ('UI_VIEW_VERIFICATION.json','LF-normalized server report hash comparisons'),
    ('SUPPLEMENT_FINAL_VERIFICATION.png','Current server freeze proof'),('no_fit_tests/RESULTS.json','Prior tests, code hashes reverified'),
    ('RESOURCE_LEDGER.json','Continued resource charges'),('DOWNLOAD_LEDGER.json','H remains UNKNOWN'),
    ('LOCAL_TEST_REUSE_VERIFICATION.json','No duplicate tests or fit')]:
    raw=(ROOT/name).read_bytes(); index.append({'path':name,'bytes':len(raw),'sha256':sha(raw),'scope':scope})
csv_write('EVIDENCE_INDEX.csv',index)
write('SERVER_ARTIFACT_REFERENCES_CURRENT.json',{'server_root':SERVER,'final_manifest_sha256':final['manifest_sha256'],
    'final_verification_sha256':expected['FINAL_VERIFICATION.json']['sha256'],
    'files':server_manifest['files'],'local_view_map':ui_checks,'server_manifest_verified_entries':11,
    'remote_reference_manifest_not_local_payload_manifest':True})
print(json.dumps({'status':'REPORTS_UPDATED','contract':'PASS_VERSION_ONLY','test_reuse':results['summary'],
                  'candidate_references':len(candidates),'copied_metadata_UI_bytes':sum(x['UI_bytes'] for x in ui_checks)}))
