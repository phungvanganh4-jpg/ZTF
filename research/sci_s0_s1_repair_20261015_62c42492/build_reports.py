"""Create this no-fit repair handoff; server state is explicitly blocked by login."""
import ast
import csv
import difflib
import hashlib
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent/'sci_s0_s1_20261015_8cdb39a8'
SERVER = 'REDACTED_LOCAL_PATH/ztf_sci_s0s1_20261015_5uk6a319'
CONTRACT = 'REDACTED_LOCAL_PATH/ztf_queued_20261015_nJDvJzDF/DATA_CONTRACT.json'


def sha(raw): return hashlib.sha256(raw).hexdigest()


def write(name, value):
    path = ROOT/name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n'
    path.write_text(value, encoding='utf-8')


original_zip = ROOT/'source_package/原始SCI任务包_20261015.zip'
with zipfile.ZipFile(original_zip) as archive:
    raw = archive.read('ZTF_next_stage_decisions_20261015/SHA256SUMS.txt')
expected = 'edbb22ad549c3b17558b19f89539a4c5989ee2c879ecfda9efa04393827a8f5a'
assert len(raw) == 658 and sha(raw) == expected
restored = ROOT/'source_package/ZTF_next_stage_decisions_20261015/SHA256SUMS.txt'
restored.write_bytes(raw)
write('INNER_CHECKSUM_RESTORATION.json', {'status': 'PASS', 'source_archive': str(original_zip.relative_to(ROOT)),
    'source_member': 'ZTF_next_stage_decisions_20261015/SHA256SUMS.txt',
    'restored_path': str(restored.relative_to(ROOT)), 'bytes': len(raw), 'sha256': sha(raw),
    'old_server_and_local_files_modified': False})

policy_files = ['feature_registry_v1.json', 'scientific_policy_manifest.json', 'actual_evidence_gates.json',
                'split_policy_v2.json', 'data_contract_v2.json', 'FIT_PLAN.json']
unchanged = []
for name in policy_files:
    current, prior = (ROOT/name).read_bytes(), (OLD/name).read_bytes()
    assert current == prior
    unchanged.append({'path': name, 'sha256': sha(current), 'same_as_predecessor': True})
write('SCIENTIFIC_POLICY_PRESERVATION.json', {'status': 'PASS', 'policy': 'SCI-20261015-v1',
    'approved_features': {}, 'class_definitions_and_thresholds_changed': False, 'files': unchanged})

syntax = []
for name in ['sci_core.py', 'core_qualification.py', 'stage_budget.py', 'future_fit_adapter.py',
             'baseline_v2.py', 'prepared_contract_probe.py', 'test_repair.py', 'package_handoff.py', 'build_reports.py']:
    path = ROOT/name; ast.parse(path.read_text(encoding='utf-8'), filename=name)
    syntax.append({'path': name, 'sha256': sha(path.read_bytes()), 'AST_parse': 'PASS'})
write('STATIC_VERIFICATION.json', {'files': syntax, 'prepared_server_probe_execution': 'NOT_RUN_LOGIN_REQUIRED',
    'prepared_probe_import_on_Windows': 'NOT_RUN_LINUX_RESOURCE_MODULE',
    'future_fit_adapter_real_execution': 'NOT_RUN', 'old_code_write_operations': 0})

diffs = []
for name in ['sci_core.py', 'future_fit_adapter.py']:
    diffs.extend(difflib.unified_diff((OLD/name).read_text(encoding='utf-8').splitlines(True),
        (ROOT/name).read_text(encoding='utf-8').splitlines(True), fromfile='predecessor/'+name, tofile=name))
write('ENGINEERING_DIFF.patch', ''.join(diffs))
write('REPAIR_BEFORE_AFTER.txt', '''科学政策：SCI-20261015-v1，字节级冻结清单见SCIENTIFIC_POLICY_PRESERVATION.json。

1. 清单闭合
前：按basename排除SHA256SUMS.txt，遗漏source_package内658字节清单。
后：从原始SCI嵌套ZIP按原字节恢复；打包只排除4个精确根相对输出路径；所有内层同名文件均入包。包内PM清单、SCI清单、历史根清单及嵌套ZIP均逐项验证。最终回执ZIP_VERIFICATION.json置包外，避免自哈希循环。

2. 核心P缺失与资格
前：core_qualified=true + None可通过feature_matrix，随后通用插补可能填出P。
后：被启用P必须是原SCI三个名字之一，不能改标为Q；仅接受有限非布尔数值，None/NaN/Inf/字符串/容器拒绝。另须读取被每项批准记录固定SHA的资格证据，绑定canonical_object_id、具体P值及其hash；按原SCI n≥10、SNR≥5、mean/median>0、真实r/成员不共享/同方法相对标定/机会与协方差等条件消费资格结论。检测目录按真实分母≥0.8；强制测光保留负流量。一个row布尔值不能代替证据。
该工程模块不生成真实资格，也不证明证据内容的科学真实性；证据生成与审核引擎仍NOT_RUN。实际白名单保持{}，不会因合成fixture而新增批准。
辅助None仅在该项已批准且missing_policy明确为TRAIN_FOLD_MEDIAN_WITH_INDICATOR时进入原折内预处理；不允许把P换组绕过。

3. 完整阶段与fit事务
前：构造/预处理早于fit计时，fit事务墙钟合计不等于完整阶段。
后：stage_budget.py提供独立持久阶段账，在受控入口任何证据验证、构造或预处理之前BEGIN；第一次受控调用固定UTC+3600秒deadline，后续进程读取同一期限，操作之间的空闲也保守计入。每次操作同时检查单调时钟；时间回退、截断、未结束BEGIN、并发锁冲突和期限耗尽均关闭入口。异常也写FAILED；崩溃留下BEGIN则需人工复核，程序无reset接口。
future_fit_adapter外层覆盖输入验证、模型构造、预处理、fit事务、预测、保存重载与异常。fit计数账仍独立累计24次，失败不返还次数；其wall字段只代表事务，禁止称完整阶段耗时。未来完整驱动须在加载/构造传入payload前就进入同一StageBudget；当前交付并非完整S6驱动。
采用“首次开始后的连续60分钟”作为保守实现，会把操作间空闲一并计费，不扩大原60分钟预算。当前无真实阶段BEGIN；新阶段INIT是未启动预算设计，不是旧预算重置。
真实Windows Job/强制超时终止和sklearn构造/拟合/预测/保存路径均NOT_RUN。mock时钟检查通过不能替代这些真实集成验收。

4. 入口
baseline默认与--run仍BLOCKED，--run退出2；没有调用估计器fit。真实账复制沿用旧INIT且SHA不变；模拟账24个START明确为SIMULATION_NO_FIT。
''')

fit = ROOT/'persistent_fit_ledger/fits.jsonl'
assert fit.read_bytes() == (OLD/'persistent_fit_ledger/fits.jsonl').read_bytes()
stage = {'event': 'INIT', 'version': 'SCI-20261015-v1', 'namespace': 'REAL_SCI_STAGE',
         'wall_limit_seconds': 3600, 'stage': 'SCI_FIRST_BASELINE_CUMULATIVE',
         'fit_ledger_path': str(fit.resolve()), 'known_started_operations': 0,
         'basis': 'New whole-stage ledger design; no actual training stage started in predecessor or current task. Not a reset of server or download budgets.'}
write('persistent_stage_ledger/stage.jsonl', json.dumps(stage, ensure_ascii=False)+'\n')
write('FIT_LEDGER_STATUS.json', {'real_fit_ledger': 'persistent_fit_ledger/fits.jsonl',
    'canonical_future_fit_ledger_path': str(fit.resolve()), 'predecessor_path': str(OLD/'persistent_fit_ledger/fits.jsonl'),
    'predecessor_sha256': sha(fit.read_bytes()), 'current_sha256': sha(fit.read_bytes()), 'bytes_identical': True,
    'real_fit_START_events': 0, 'new_actual_estimator_fit_calls': 0, 'cumulative_SCI_stage_known_started_fits': 0,
    'legacy_project_fit_history': 'NOT_RECONSTRUCTED_NOT_CLAIMED_ZERO', 'fit_limit': 24,
    'mock_START_events_this_repair': 24, 'mock_ledger': 'no_fit_tests/SIMULATION_NOT_FIT_LEDGER.jsonl',
    'whole_stage_ledger': 'persistent_stage_ledger/stage.jsonl', 'real_stage_BEGIN_events': 0,
    'authority': 'Future execution requires later authorization and pinned canonical paths; copied historical ledgers cannot confer a new budget.'})

write('SERVER_CONTRACT_REFERENCE_VIEW.json', {'scope': 'LOCAL_REFERENCE_VIEW_NOT_SERVER_FULL_CONTRACT',
    'status': 'BLOCKED_LOGIN_REQUIRED_NOT_READ_THIS_REPAIR', 'contract': CONTRACT, 'expected_size': 688961,
    'expected_sha256': '293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7',
    'actual_stat_this_repair': None, 'actual_full_hash_this_repair': None, 'actual_JSON_keys_this_repair': None,
    'hash_comparison': 'NOT_RUN', 'source_diff': 'UNKNOWN_NOT_RECOMPUTED', 'reference_consistency': 'PREDECESSOR_REFERENCE_CONSISTENT_ONLY',
    'new_source_bytes_read': 0, 'source_bytes_cumulative': 306333,
    'anticipated_total_if_authorized_single_read_succeeds': 995294,
    'proof_if_hash_matches': 'Contract version only, not all original scientific files',
    'login_observation': 'Existing IAB terminal reported Process exited with code 1 and signal undefined; native reconnect redirected to NADC login.',
    'user_instruction': 'instructions/1-S0-S1_定向补证与工程修复_排队指令.txt section 1: 登录失效请用户接管',
    'prepared_script': 'prepared_contract_probe.py', 'prepared_script_state': 'AST_ONLY_NOT_RUN',
    'contract_read_exception_used': False, 'other_oversize_files_read': False})

write('RESOURCE_LEDGER.json', {'scope': 'Continue accepted predecessor charges; no new controlled server command executed',
    'predecessor_ledger': 'predecessor/RESOURCE_LEDGER.json', 'predecessor_CPU_charge_seconds': 220,
    'predecessor_controlled_wall_upper_seconds': 220, 'new_server_command_count': 0,
    'new_server_CPU_charge_seconds': 0, 'new_server_controlled_wall_charge_seconds': 0,
    'cumulative_CPU_charge_seconds': 220, 'CPU_limit_seconds': 300, 'remaining_CPU_seconds': 80,
    'cumulative_controlled_wall_upper_seconds': 220, 'wall_limit_seconds': 600, 'remaining_wall_seconds': 380,
    'source_paths_cumulative': 20, 'source_text_cumulative_bytes': 306333, 'source_text_limit_bytes': 2097152,
    'new_server_output_directory': None, 'new_server_write_bytes': 0,
    'last_observed_old_output_bytes': 407503, 'old_directory_size_reverified_this_repair': False,
    'old_plus_new_output_cap_bytes': 16777216, 'required_free_before_any_future_write': 10737418240,
    'per_process_limits': {'AS_bytes': 1073741824, 'CPU_seconds': 30, 'wall_seconds': 60},
    'login_UI_traffic': 'Not scientific payload, not a new shell audit command; portal backend resource overhead not separately measured',
    'local_test_accounting': 'no_fit_tests/RESULTS.json; local CPU does not debit server budget',
    'budget_was_reset': False})
write('DOWNLOAD_LEDGER.json', {'history_upper_H': 'UNKNOWN', 'total_actual_history_bytes': 'UNKNOWN',
    'total_cap_bytes': 50000000000, 'new_science_download_attempts': 0, 'new_science_download_bytes': 0,
    'new_server_report_file_downloads': 0, 'failed_or_retry_science_transfers': 0,
    'status': 'BLOCKED_HISTORY_UPPER_UNKNOWN', 'browser_UI_transport_bytes': 'NOT_METERED',
    'history_reset_to_zero': False})

requests = [
['CONTRACT_VERSION', '既有manifest与DRY_RUN引用一致；原合同688961B尚未全文读取', CONTRACT,
 '完整JSON键、22表版本/stat/字段及引用；先stat必须688961B', '恢复登录后执行唯一例外读取；版本变化则报告差异并停止',
 'predecessor/S1_READ_LEDGER.json#/read_records/0', 'BLOCKED_LOGIN'],
['ROOT_COPY_LINEAGE', 'copy_coadd_data.sh表明AGN-curve→egs47；state /source_root=REDACTED_LOCAL_PATH/egs47，四CCD状态COMPLETE',
 'REDACTED_LOCAL_PATH/egs47/copy_coadd_data.sh | REDACTED_LOCAL_PATH/egs47_all_results/CCD01/state.json | CCD02/state.json | CCD06/state.json | CCD16/state.json',
 '根REDACTED_LOCAL_PATH/CCD*与egs47/CCD*逐文件复制版本映射；来源路径/目标路径/生成脚本版本/hash/stat',
 '22个被选根目录文件分别对应哪一个egs47副本和生成批次？请提供已定位小型映射记录。', 'predecessor/lineage_evidence.json; cache record 8..12', 'UNKNOWN'],
['WCS_EPOCH_FILTER', '两份缓存头所查字段为空；WORLD单位deg不能证明坐标架和历元',
 'REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY/header_00.json | REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY/header_01.json',
 '与目标星表绑定的CTYPE/CUNIT/CRVAL/CRPIX/RADESYS/EQUINOX、MJD-OBS或DATE-OBS及时标、真实FILTER/FILTERID；对应影像文件路径尚未确认',
 '请给出有坐标架/历元/真实滤光片信息且可绑定这22表的具体小文件、HDU和关键字位置。', 'predecessor/astrometry_evidence.json; cache record 15,16', 'UNKNOWN'],
['WINDOW_MEMBERS', 'auto_group.csv仅start_jd,end_jd,num_g,num_r；workspace1/3分别21/19区间',
 'REDACTED_LOCAL_PATH/egs47/AGN-curve/workspace_ccdid-1/auto_group.csv | REDACTED_LOCAL_PATH/egs47/AGN-curve/workspace_ccdid-3/auto_group.csv',
 '窗口ID→曝光ID成员表、时间/时标、权重、真实band、质量/非检出状态、与目标coadd副本的链接；成员表准确文件名未观察到',
 '成员表保存在哪里？相邻窗口是否共享曝光？机会总分母来自哪份完整观测清单？', 'predecessor/window_membership.json; cache record 13,14', 'UNKNOWN'],
['RELATIVE_CALIBRATION', '历史/calibration_gate原值PARTIAL_EXPLORATORY_GATE_AVAILABLE_WITH_CELL_MASKING，仅探索门',
 'REDACTED_LOCAL_PATH/egs47_all_results/CCD01/state.json | CCD02/state.json | CCD06/state.json | CCD16/state.json',
 '同方法跨历元相对归一化、单元mask、标定参考/系数/残差及适用数据版本；准确标定结果文件未确认',
 '现有标定结果能否证明目标r历元间使用同一相对流量尺度？请给出绑定数据版本的字段与小文件。', 'predecessor/photometry_evidence.json; cache record 9..12', 'UNKNOWN'],
['NOISE_COVARIANCE', '现有材料未验证测量误差单位、共享参考/标定相关误差',
 'REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY/SEMANTICS.json | REDACTED_LOCAL_PATH/egs47/AGN-curve (用户提供目录线索，仅位置线索)',
 '各测光量单位/误差定义、负流量与非检出编码、共享参考/标定协方差或独立近似证据；准确文件名未知',
 '请指出误差与协方差生成代码及其绑定输出；不能用伪误差或默认zero_mag替代。', 'predecessor/photometry_evidence.json; cache record 5', 'UNKNOWN'],
['CANONICAL_ID_AND_LABELS', '指南明确候选/图像请求非确认；规范对象数和可靠标签数UNKNOWN',
 'REDACTED_LOCAL_PATH/egs47_all_ccd/README_服务器运行说明.md',
 '逐对象canonical_object_id、关联证据、leakage_group、可信类别及E2/E3来源记录；目录版本/匹配不确定性',
 '是否存在已验证的对象身份与可靠标签表？请提供明确文件与字段；CCD编号不构成独立天区。', 'predecessor/label_source_evidence.json; guide lines 14,20,159,166,181,183', 'UNKNOWN'],
['OVERSIZE_CACHE_NOT_AUTHORIZED', '932871B与148429B文件仅stat，本次例外不涵盖它们',
 'REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY/text_evidence_04.json | REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY/text_evidence_07.json',
 '先从合同/已读cache确认必要指针；目前目标键与精确读取范围尚不能确定',
 '如后续确需其中内容，另列目标字段、范围与预算再申请；本轮不读取、不拆段绕限额。', 'predecessor/S1_READ_LEDGER.json#/read_records/6,7', 'NOT_AUTHORIZED']]
fields = ['gap', 'existing_support', 'observed_candidate_paths', 'specific_missing_fields', 'question_to_data_holder', 'evidence_reference', 'status']
buf = io.StringIO(); writer = csv.writer(buf); writer.writerow(fields); writer.writerows(requests)
write('PRECISE_EVIDENCE_REQUESTS.csv', buf.getvalue())
write('PRECISE_EVIDENCE_REQUESTS.json', {'scope': 'REFERENCE_VIEW_OF_PREDECESSOR_EVIDENCE; contract-derived additions NOT_RUN due login',
    'no_new_path_followed': True, 'requests': [dict(zip(fields, r)) for r in requests],
    'unknown_paths_not_invented': True})

write('QUESTIONS_FOR_ASTRA_PRO.txt', '''仅保留科学裁决，不重复规划工程事项：
1. Gaia DR3专类质量接纳规则，尤其eclipsing binary的global_ranking应如何使用、采用何阈值及适用边界？当前不自行设定。
2. 条件问题暂不启动：只有后续定向证据证明真实r多历元、相对标定或成员表无法取得，才请决定是否另立静态形态试点。当前证据缺口不等于不可取得，不默认放弃P。
合同读取、清单、预算、SDSS文档访问、登录、H、依赖环境均交工程/证据持有人，不作为新Pro科学规划。
本轮未调用或联系Pro；此文件供用户转交。
''')
write('NEXT_ACTIONS.txt', f'''当前停止点：本地无fit修复及打包完成；服务器定向补证因登录失效未执行。

唯一即时依赖：用户在当前内置浏览器完成NADC登录。新排队指令明确要求“登录失效请用户接管”。本轮未沿用此前凭据代填，也未索取/读取/导出凭据。
随后仅续做获准合同核验：{CONTRACT}，先stat=688961，完整只读一次并hash/解析同一份内存。预期SHA=293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7。执行前建立唯一新服务器目录并核实≥10GiB可用；旧+新产物≤16MiB。准备脚本prepared_contract_probe.py尚未上传或执行。
服务器预算从CPU220/300、墙钟220/600、文本306333/2097152继续。所有bootstrap、上传后hash、主调用、日志显示和重试都从剩余CPU80秒/墙钟380秒扣除。建议事先预留：bootstrap5CPU/10wall、脚本hash3/10、主读30/60、摘要读取与核验合计≤20/80；余22CPU/220wall不自动花尽。不能可靠限额/计账则不执行。
若唯一读成功，文本才成为995294；本轮当前仍306333。合同hash仅验证合同版本。只复用已读缓存提取指针，不跟读新路径、不读取另外两份超限缓存、不读科学行、不重洗22表。
证据持有人下一项依赖见PRECISE_EVIDENCE_REQUESTS.csv：根CCD副本映射、真实WCS/epoch/filter、曝光成员/权重/机会分母、相对标定与协方差、对象身份和标签。记录中未知文件名明确UNKNOWN，不构造猜测路径。
历史下载上界H=UNKNOWN，全部科学下载继续BLOCKED。没有新可靠身份/标签/批准P/真实折分，因此不能训练。
工程后续：资格证据生成与审核引擎、完整未来驱动的最外层阶段保护、已有环境许可和Windows硬限制集成仍待验收。当前只交无fit守卫/预算实现；不得把模拟台账当真实fit。
真实最终测试未读取；其名单与封存证明仍UNKNOWN，不能声明已完成真实封存。S2—S6不启动。本次交付后停止，等待用户转交dot/Pro。
''')

results = json.loads((ROOT/'no_fit_tests/RESULTS.json').read_bytes())
write('HANDOFF_REPORT.txt', f'''ZTF S0/S1 定向补证与无fit工程修复交接
生成时间：{datetime.now().astimezone().isoformat()}
本地唯一新目录：{ROOT}
总体状态：PARTIAL。三项本地工程修复已完成并做无fit验证；服务器合同补证BLOCKED_LOGIN_REQUIRED，未执行。不得将本次交付称为训练就绪或S0全部完成。

一、执行边界
完整读当前排队指令、验收意见、前轮HANDOFF/NEXT_ACTIONS/资源/读取账和相关实现。旧本地与服务器产物只读；新代码/报告/模拟账仅写本目录。内置浏览器IAB旧终端退出，点击页面原生重新连接后到NADC登录页。按本次“登录失效请用户接管”要求已请求接管并继续本地工作。没有新的服务器shell命令、上传、新目录、源读取或科学下载。

二、本地修复结果
清单：从原始嵌套ZIP恢复缺少的658B内层SHA256SUMS，SHA=edbb22ad549c3b17558b19f89539a4c5989ee2c879ecfda9efa04393827a8f5a。打包器仅按根相对路径排除自身输出；保留全部内层清单。最终包CRC、每层manifest与checksum核对见包外ZIP_VERIFICATION.json和包内HIERARCHY_VERIFICATION.json。
P保护：核心P必须为有限有效值且通过固定SHA、对象与值绑定的资格证据检查；None/NaN/Inf/字符串/布尔值等不能进入插补。允许的辅助None按明确批准的缺失策略进入原折内预处理。科学白名单仍为空；SCI三个P名称、公式、门槛和类定义均未改。真实资格引擎仍未实现/验收。
阶段预算：独立持久阶段期限从第一次受控工作开始，固定3600秒期限，覆盖验证、构造、预处理、预测、保存、异常；重启继承期限，操作间空闲亦保守计费。原24次累计fit事务账继续单独计数。跨进程锁和模拟时钟验证通过；真实Windows限制/强制终止路径仍NOT_RUN。完整未来驱动必须在payload加载前进入同一守卫，本轮不是完整S6驱动。

三、检查
no_fit_tests：{results['summary']['PASS']} PASS、{results['summary']['FAIL']} FAIL、{results['summary']['PARTIAL']} PARTIAL、{results['summary']['NOT_RUN']} NOT_RUN。每条含固定输入/引用、输入hash、预期、实际、代码hash。
实际估计器fit=0；真实fit账新增START=0，旧INIT逐字节沿用；24 START仅在SIMULATION_NO_FIT模拟账。默认baseline仍BLOCKED，--run仍BLOCKED并退出2。未安装依赖。
静态检查通过不等于真实科学流水线已验收。三项NOT_RUN：Windows硬限制/终止、真实模型构造预处理预测保存集成、真实P资格引擎与数据验证。

四、合同补证与证据请求
唯一获准合同688961B仍未重新stat/全文读/hash，比较结果NOT_RUN，内容差异UNKNOWN。保留旧REFERENCE_CONSISTENT状态，不升级。科学原始文件未重新核验。
服务器本次新增读取0B；累计仍306333B，不提前写995294B。精确请求表由已读历史引用视图生成，列支持、缺字段、已观察路径和持有人问题；合同产生的新键/来源提取待登录恢复，未知路径不猜测。
另两份超限text_evidence_04/07仍未读；原22表不重洗。旧22表1639079条测量、16个CCD标识仅为历史清单数量，不等于对象数或16天区。可信规范对象数/可靠标签总数UNKNOWN，新增可靠标签0，分类效果N/A。

五、累计账与冻结
服务器CPU220/300秒、受控墙钟220/600秒沿用；本轮服务器受控命令0次，剩余CPU80秒、墙钟380秒。旧产物407503B为上次最终观测，本次未复验；新服务器写入0。
科学下载H仍UNKNOWN，历史累计不重置0；本次下载0，科学下载BLOCKED。真实最终测试未开启；真实名单与封存状态仍UNKNOWN，政策封存不冒充数据已经封存。
没有开启S2—S6、全量清洗、训练或新Pro规划。科学问题仅保留Gaia专类质量规则；静态形态替代仅是后续证据确证不可得后的条件问题。

六、材料位置
修复对照REPAIR_BEFORE_AFTER.txt；差异ENGINEERING_DIFF.patch；无fit记录no_fit_tests/RESULTS.json；合同状态SERVER_CONTRACT_REFERENCE_VIEW.json；精确请求PRECISE_EVIDENCE_REQUESTS.csv/json；累计RESOURCE/DOWNLOAD/FIT_LEDGER_STATUS；下一项最小依赖NEXT_ACTIONS.txt。
predecessor/是原S0/S1交付工作目录的历史副本，保留原代码/测试/清单，供审阅对照；其中状态和时间不代表本轮重新执行。source_package是未修改的科学依据。当前结论以本目录根报告为准。
交接即停止；服务器补证仍需登录接管，不能把checkpoint标成全部完成。
''')
write('汇报摘要.txt', '''本次可验收：三项本地工程修复与无fit验证。科学规则、批准白名单及训练门保持不变。
已修：补齐658B内层校验文件并检查各层闭合；堵住核心P缺失靠插补通过的路径；增加跨进程固定阶段期限，覆盖预处理/构造/预测/保存/失败。
证据：40项PASS、0FAIL、3项真实集成NOT_RUN；实际fit0，真实账新增START0；模拟24次事务不算训练。
未完成：合同全文补证。内置浏览器原生重连进入登录页，新指令要求用户接管，故未读取688961B合同。
累计：服务器CPU220/300、墙钟220/600、文本306333/2097152未重置；科学下载H=UNKNOWN、下载0。
下一项最小依赖：恢复登录后只完成已授权合同单次读/hash与缓存指针整理。身份/标签/窗口/相对标定/协方差仍缺证，不重洗22表，不启动S2—S6或训练。
''')
write('README.txt', '''先读HANDOFF_REPORT.txt及NEXT_ACTIONS.txt。此包是定向修复交接，状态PARTIAL；服务器登录阻塞如实保留。
运行no_fit_tests属于已经完成的记录，勿通过重新运行来创建重复工作。需要复现实验时应在另一个明确记录的唯一测试目录运行；test_repair.py的固定输出目录已存在时会停止，避免覆盖测试证据。
package_handoff.py可重新生成当前包及根清单，排除规则按精确根相对路径；内层同名清单全部保留。ZIP_VERIFICATION.json在包外，用于核验最终ZIP本身。
prepared_contract_probe.py仅语法检查，未上传/执行；不得自行突破登录、剩余预算或文件范围。
所有真实科学政策文件逐字节未变。合成资格fixture明确不是实际科学批准；不要作为真实训练输入。
''')
index = [
    ('TASK_SCOPE', 'instructions/1-S0-S1_定向补证与工程修复_排队指令.txt', 'User-invoked instructions'),
    ('PM_REVIEW', 'instructions/2-S0-S1_项目管理验收意见.txt', 'Prior independent review supplied by user'),
    ('LOGIN_BLOCK', 'LOGIN_REQUIRED.png', 'Current native reconnect reached login'),
    ('CODE_TESTS', 'no_fit_tests/RESULTS.json', 'Fixed synthetic no-fit checks'),
    ('SOURCE_POLICY', 'SCIENTIFIC_POLICY_PRESERVATION.json', 'Byte-identical frozen policy files'),
    ('CONTRACT_STATUS', 'SERVER_CONTRACT_REFERENCE_VIEW.json', 'Reference view; current full read NOT_RUN'),
    ('PRIOR_SERVER', 'predecessor/S1_FINAL_VERIFICATION.png', 'Historical server proof, not current verification'),
    ('REPAIR_DIFF', 'ENGINEERING_DIFF.patch', 'Changed existing code; added modules listed in root manifest')]
buf = io.StringIO(); writer = csv.writer(buf); writer.writerow(['evidence_id', 'local_path', 'bytes', 'sha256', 'scope'])
for ident, name, scope in index:
    raw = (ROOT/name).read_bytes(); writer.writerow([ident, name, len(raw), sha(raw), scope])
write('EVIDENCE_INDEX.csv', buf.getvalue())
print(json.dumps({'status': 'REPORTS_PREPARED_PARTIAL_SERVER_LOGIN_BLOCK', 'local_root': str(ROOT),
                  'restored_checksum_sha256': expected, 'tests': results['summary']}, ensure_ascii=True))
