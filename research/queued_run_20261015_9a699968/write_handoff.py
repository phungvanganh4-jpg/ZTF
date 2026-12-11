from pathlib import Path
import json,csv,datetime,hashlib,zipfile,ast
R=Path(__file__).resolve().parent
S=json.loads((R/'OBSERVED_SERVER_RESULTS.json').read_text(encoding='utf-8'))
server=S['server_directory']
now=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
start=datetime.datetime.fromtimestamp(R.stat().st_ctime).astimezone().isoformat(timespec='seconds')
rules=hashlib.sha256((R/'CLEANING_RULES.json').read_bytes()).hexdigest()
report=f'''HANDOFF_REPORT.txt

1. 终态：B——条件阻塞但已有可用成果
已串行完成审计接续、最小规则冻结、22个文件的保守测量级清洗、质量验收、封装及10块传输准备。服务器数据包尚未下载；训练未运行，实际fit=0。独立天体身份、可信标签和可核实的历史下载上界仍缺失。不是完整科研项目完成，也不是训练数据已就绪。

2. 接续与时间
本地运行ID：{R.name}。本地目录建立：{start}；交接报告生成：{now}。
服务器批次实际起止：2026-10-15 10:01:07—10:02:44 +08:00（stage_started/finished.txt；97秒）。
复用上一轮 REDACTED_LOCAL_PATH/ztf_audit2_20261015_8LbZF3XY 的22份头结构、8×600行分散抽样、来源/物理语义证据及候选清单；重新只读核对 FINAL_SUMMARY.json 与 manifest SHA，并检查旧目录无非shell工作进程。没有追加范围扫描，没有重跑两份前1000行试点。历史样本统计不冒充本轮全表统计。
旧manifest SHA256：f4a01d4b143d5bc01b9343eb7f4dbd10e92eb20dbe8eaf24dbb7c22546cb9c67。
当前浏览器经核验为Codex内置浏览器IAB。旧终端页已结束时，在同一IAB恢复终端；未切换Chrome或使用直接网络/SSH替代入口。

3. 目录、脚本及规则
服务器：{server}
本地：{R}
版本 queued-thin-1.0；脚本 queue_core.py、bootstrap.py、worker.py、run_serial.sh、finalize_batch.py、prepare_transfer_parts.py 已在服务器执行。
CLEANING_RULES.json SHA256：{rules}。本地规则文件与服务器规则字节哈希一致。
服务器权威 DATA_CONTRACT.json SHA256：293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7。
本地 DATA_CONTRACT.json 是明确标注的引用视图，含48列规则、类型、单位与来源说明；完整逐文件stat、原头和精确dtype在服务器权威契约中。本地PACKAGE/TRANSFER_MANIFEST同样是引用索引，绝不冒充下载来的完整服务器manifest。

4. 实际输入范围与数量
22个目录表，声明原文件大小8,423,922,240字节 < 8GiB；1,639,079测量行 < 2,000,000；16个不同CCD编号；文件名提示g/r及窗口0/7/15。
CCD编号不是独立天区；g/r和窗口在这里仅作文件名来源分组，未用作经确认的滤光片/物理时间。独立天区数、规范天体数、实际空间重叠均UNKNOWN。
全部输出标为UNLABELED；本轮附加可信标签0条，可靠标签源总量/版本仍UNKNOWN。不能把CLASS_STAR、未匹配或不变化当AGN/SF/Var真值。

5. 清洗与验收
文件：成功22，隔离0，跳过0，失败0；行数1,639,079输入=1,639,079输出，整行删除0、整行隔离0。候选异常仍保留，不等于物理质量通过。
每文件首个64行分块试写通过后续写；所有分块写入读回一致。每文件另有首/中/尾3个源行与落盘原值比对，共66个独立行检查。checkpoint范围恰好覆盖原始行区间，无重复测量键；未进行无依据的跨文件天体合并或按数值内容去重。
全部22个原文件size/mtime_ns/inode/device前后一致；没有完整哈希原大文件。这里只能证明stat一致，不宣称原文件内容经过全量密码学验证。
本轮全表聚合：MAG_PSF=99 为472,024行；FLUX_PSF=0同为472,024行；MAG_AUTO=99 为2,677行；FLUX_AUTO负值2,668行、零值9行。上述四列非有限数0；这不代表所有物理值有效。完整48列及逐文件分组统计保留于服务器quality_*.json和QUALITY_ACCEPTANCE.json。
MAG_PSF负值1,167,055、MAG_AUTO负值1,635,185；这些是原始数值，未擅自加零点或解读为绝对校准星等。

6. 物理与标签契约
已确认：39原列、去除VIGNET后48数值分量；固定BINTABLE；不同记录宽度5136/5144；TUNIT中pix/deg/count/mag按原头保留。原值字节保留；派生值另存；finite数值掩码不等于物理有效性。
未确认哨兵99/PSF零通量只标记；99未被当成普通物理星等使用，未无证据替换为缺失。非有限数才在派生视图置NaN。保留负通量和合法负角；FLAGS保留原整数，不按大小筛选。没有默认zero_mag相加。
UNKNOWN：坐标轴/参考系及epoch、时间尺度与曝光成员、零点生成/应用和参考星等制、实际孔径配置、根目录文件复制/生成链、规范ID、AGN/SF/Var的可靠定义/标签源/冲突策略。
因此禁用：绝对校准星等、颜色、DRW/物理tau、天空交叉匹配及对象级特征。ASSOCIATION_MAP.csv用逐文件行区间表达测量键映射，canonical_id=UNKNOWN；它不是已完成的天体关联表。身份冲突、标签冲突、真实空间重叠均UNKNOWN，未填0。

7. 预算与资源
服务器Python3.6.8、NumPy1.19.5、Astropy4.1实测；未安装软件。timeout墙钟终止、CPU终止及prlimit继承检查通过。
每个工作进程单线程、AS硬上限1GiB、CPU硬上限120秒、墙钟硬上限300秒；shell仅串行调度，一个科学计算worker同时运行。
批次worker实测CPU合计30.969466秒；含逐文件启动余量和保守预留的计费72.969466秒 < 1800秒。批次墙钟97秒 < 7200秒；最大单文件CPU2.047091秒、墙钟7.676038秒；峰值worker RSS61,420KiB。
封装完整实测CPU16.627827秒、墙钟24.465322秒、峰值RSS76,644KiB；分块准备CPU8.080293秒、墙钟12.432643秒、峰值RSS44,268KiB。辅助调用受各自限制；整会话shell的完整CPU未独立计量，未把上述阶段数值称为完整会话总资源。
原源数据pread请求3,278,312次、392,421,724字节；VIGNET请求0字节。worker /proc read_bytes=0是缓存计数，不能解释为零实际I/O；8GiB限额是选定原文件声明大小，不是物理I/O上限。
数值产物1,257,459,436字节；ZIP1,258,994,761字节 < 2GiB；10个分块最大128MiB。最终新目录总量3,776,991,942字节 < 4,294,967,296字节，包含原瘦表、ZIP、分块和日志。可用空间预检及每块写入检查均保留至少10GiB；服务器配额UNKNOWN。
本机实测可用物理内存50,346,889,216字节，D盘可用547,380,891,648字节；训练上限如将来执行为8GiB。项目.venv缺numpy/sklearn；现有bundled Python有numpy2.3.5、无sklearn；未安装或改变全局环境。
初次bootstrap的CPU20父限制阻止CPU120子探针，保留失败日志；一次有原因重试使用任务允许的CPU120后通过，无科学输出重洗。封装shell尾部输入造成退出码文件未可靠捕获，退出码保持UNKNOWN；FINALIZER_TOTAL结束标记、ZIP CRC、独立ZIP SHA复核和无遗留Python工作进程共同验证产物完成。详细记录见FAILURE_LOG.json。

8. 下载账
历史实际累计=UNKNOWN；历史可验证上界=UNKNOWN；累计剩余预算=UNKNOWN。本轮科学文件下载尝试/成功/失败/重试均0。浏览器显示流量未计量，与科学文件下载分开披露。
旧server_transfer_ledger.json的0来自空transfer清单及早期任务，版本副本和后续转述不是独立全历史证据；项目现存文件大小也不能证明历史传输次数。累计没有重置为0。
下载因历史账阻塞，ZIP和全部分块仅留服务器。若日后采用一整包重试预留，则须有可信历史上界H，且H+1,258,994,761+1,258,994,761 ≤50,000,000,000；即H≤47,482,010,478。该数是预算条件，不是历史事实或已获准下载。逐块记录实际传输；失败字节无法测量时计入该请求块的完整大小上界。

9. 划分与最终测试
SPLIT_CONTRACT.json冻结的是约束政策，尚无可验证的天体划分清单。按可靠规范天体ID跨CCD/波段/历元分组；歧义保守合并或隔离，禁止随机行划分。CCD不同不证明空间独立。
历史538对象只能视为已被开发查看；不能当全新最终测试。当前全部测量是准备/开发证据，未选为独立最终测试。本轮没有读取最终测试特征或标签、没有测试集评估和调参；既有最终测试状态本身未另行审计。

10. 训练
实际fit=0；开发样本/对象/类计数及分类指标=N/A；模型文件未生成。baseline.py已生成并通过Python语法检查和默认前置门检查；真正的拟合路径及Windows内存约束路径没有因缺少依赖/数据而执行，不能宣称端到端模型测试通过。
预先限制：LogisticRegression(C=1,max_iter=500)与HistGradientBoosting(max_iter=100,max_leaf_nodes=15,learning_rate=0.1,early_stopping=False)；种子20261015，最多3折，3折时计划6次验证fit+2次开发集重拟合=8次，总硬门24次；无校准/拒识优化。插补/缩放在折内；默认排除坐标、CCD、文件、ID、标签来源及未经核实的物理特征；最终测试从入口拒绝。

11. 产物与校验位置
服务器完整文件列表/每项用途、字节、SHA：{server}/PACKAGE_MANIFEST.json（265项载荷），以及TRANSFER_MANIFEST.json（10个分块）。
ZIP：{server}/UNLABELED_THIN_PACKAGE.zip
ZIP SHA256：{S['archive_sha256']}
载荷manifest SHA256：{S['server_payload_manifest_sha256']}
分块manifest SHA256：{S['transfer_manifest_sha256']}
额外完成与资源侧车：SERVER_FINAL_SUMMARY.json、FINALIZER_TOTAL.json、TRANSFER_PREPARATION.json；其创建时序晚于包内manifest，不冒充包内载荷。
本地：本报告、NEXT_ACTIONS.txt、规则/引用契约/选择清单、资源与质量摘要、下载账、SPLIT_CONTRACT、训练入口及清洗/验收脚本、EVIDENCE_INDEX.csv、真实终端截图；LOCAL_MANIFEST.json/SHA256SUMS.txt列本地字节与哈希，交接ZIP只含本地文档和代码，不含服务器科学数据。

12. 下一步与停止
具体最小依赖见NEXT_ACTIONS.txt。所有服务器计算已结束，目录保留，不删除/覆盖旧产物；不自动重跑清洗、下载、安装或训练。等待用户将结果交dot审核。
'''
(R/'HANDOFF_REPORT.txt').write_text(report,encoding='utf-8')
actions=f'''NEXT_ACTIONS.txt
状态：终点B；已停止。无需重做已通过的22文件清洗。

1. 用户/dot：审核HANDOFF_REPORT.txt、completion_proof.png和服务器manifest；先确认这版成果是“未标注测量级瘦表”，不是天体级训练集。
2. 用户或有完整传输记录的人：提供可核查的全历史科学下载累计实际值或保守上界，包含失败/重复传输、此前会话。现有早期空账本的0不足以解除门限。预算核实后，Agent才可在已有IAB逐块下载；每块校验大小/SHA后下一块，记录实际字节，失败未知计完整请求块上界。已有10块在 {server}/TRANSFER_PARTS；不要重清洗或再复制大图。
3. 数据生成者：给出这22个根目录文件与实际生成日志/配置/曝光成员的可核实对应，以及WORLD轴/坐标系/epoch。优先提供可靠原生天体ID及生成链；否则坐标语义可靠后才设计交叉匹配半径与歧义处理。目标是解除身份门；不能用行号或CCD代替。
4. 标签持有人：提供AGN/SF/Var的明确任务定义、是否互斥、可信目录/版本、对象匹配依据与冲突处理。无标签、CLASS_STAR、没有变化均不能当SF；605候选和历史538也不能自动当金标准或新最终测试。
5. 用户/Agent：身份与标签门通过后，提供已验收本地开发特征和真实分组清单，另行冻结独立最终holdout，保持其特征/标签不被开发读取。TRAINING_READINESS.json当前全false，不得只改布尔值而不补证据。
6. 本机环境负责人：若要训练，指定已有且包含numpy/scipy/sklearn/joblib的本机环境；当前两个检查过的环境均缺sklearn。本轮不安装软件。随后运行baseline.py默认前检；只有证据与依赖齐备且硬内存限制可设置时才可--run。计划8次fit，仍受24次/3折/4线程/8GiB/60分钟限额。

可立即复核的本地命令（不训练、不联网）：
  & 'D:\\Arron_DOC\\Desktop\\Coding\\大创模型\\.venv\\Scripts\\python.exe' -B '{R / 'baseline.py'}'
预期输出BLOCKED、actual_fit_count=0、final_test_opened=false。

恢复原则：verify_completed_batch.py是已生成未运行的只读复核入口，核对原stat、规则hash、版本、checkpoint范围和新输出哈希后才允许跳过已完成文件。若需再次核对服务器，先在同一IAB上传该新增脚本到本轮目录，保持所有旧文件只读；用timeout 60s/prlimit AS1GiB CPU30执行。它不会继续写.partial或删除文件。任何未验收/源stat变更均停止该项，不能直接重跑run_serial.sh覆盖已有结果。
本轮不存在待续写的失败科学文件；后续恢复重点是账本、身份、标签和本机依赖。不要自动重复全量hash或扫描已经核验的原始目录。
'''
(R/'NEXT_ACTIONS.txt').write_text(actions,encoding='utf-8')
(R/'COMMANDS.txt').write_text('''Executed through IAB terminal only; no direct SSH/API/network for server access.
1. Read old FINAL_SUMMARY and verify old manifest SHA; inspect old cwd workers: [].
2. mktemp unique REDACTED_LOCAL_PATH/ztf_queued_20261015_XXXXXXXX; mkdir tmp/cache/config; unset HISTFILE; set -C; per-process environment only.
3. Browser uploads of authored scripts; sha256sum matches local scripts.
4. timeout 60s prlimit AS1073741824 CPU20 python3 -B bootstrap.py -> assertion at child CPU120 probe; no science output.
5. One retry: timeout 60s prlimit AS1073741824 CPU120 python3 -B bootstrap.py -> dry-run PASS and limits PASS.
6. timeout --signal=KILL 7200s bash run_serial.sh -> 22 FILE_PASS, SERIAL_STAGE_ENDED. Each worker timeout300s CPU120 AS1GiB, single thread.
7. timeout300s prlimit AS1GiB CPU120 python3 -B finalize_batch.py -> completed artifact/end-marker; shell exit file not captured because of multiline UI input tail. No second science run.
8. New IAB terminal read-only postcheck: independent archive SHA assertion PASS; metadata/end-marker present; other Python workers [].
9. Hash-gated prepare_transfer_parts.py, timeout120s CPU30 AS1GiB -> 10 parts, exit0.
10. Final readonly directory-size check, screenshot, no more server writes.
Full scripts specify every path, constraint, source-read span and checkpoint. This log does not invent an exit code for step7.
''',encoding='utf-8')
evidence=[
 ('E01','task authority and caps','QUEUE_MASTER.txt; REPORT_TEMPLATE.txt','User supplied ZIP and standalone master SHA identical'),
 ('E02','previous completed audit','CURRENT_STATE.txt; ../ztf_audit2_20261015_1d29e35d/VALIDATION.json','Reused; old manifest hash checked via IAB'),
 ('E03','rules, schema, dry-run, versions','dry_run_proof.png; '+server+'/DRY_RUN.json; '+server+'/ENVIRONMENT.json','Current runtime evidence'),
 ('E04','source rows/raw preservation','worker.py; '+server+'/result_00..21.json; checkpoints_00..21.jsonl','All chunks write/read equal; 66 independent source-row checks'),
 ('E05','source stat conservation','finalize_batch.py; '+server+'/SOURCE_STAT_FINAL.json','22 unchanged stats; no original content hash'),
 ('E06','quantity/quality/resources','acceptance_detail.png; OBSERVED_SERVER_RESULTS.json; QUALITY_SUMMARY.json','Local aggregate transcript; full per-file counts server-only'),
 ('E07','package integrity','completion_proof.png; PACKAGE_MANIFEST.json','ZIP CRC and independent SHA passed; full 265-entry manifest server-only'),
 ('E08','transfer preparation','completion_proof.png; TRANSFER_MANIFEST.json','10 parts verified on server; no science download'),
 ('E09','download budget blocker','DOWNLOAD_LEDGER.json','Historical cumulative UNKNOWN; earlier empty 0 ledger insufficient'),
 ('E10','semantic gates','REUSED_SEMANTICS.json; DATA_CONTRACT.json; CLEANING_RULES.json','Prior evidence reused; no invented frame/time/zero point/labels'),
 ('E11','training not run','baseline.py; TRAINING_READINESS.json; BASELINE_PREFLIGHT.json','Preflight BLOCKED; fit0; final test not opened'),
 ('E12','failure and evidence limits','FAILURE_LOG.json; HANDOFF_REPORT.txt sections7,11','One bootstrap retry; finalizer wrapper exit UNKNOWN; local manifests are reference views'),
 ('E13','local engineering checks','test_core.py; LOCAL_VALIDATION.json; LOCAL_ENVIRONMENT.json','Synthetic tests not science or training; no packages installed')]
with (R/'EVIDENCE_INDEX.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['id','claim','evidence','scope_limit']);w.writerows(evidence)
preflight=dict(status='BLOCKED',actual_fit_count=0,final_test_opened=False,
    blocks=['features_accepted_local','trusted_labels_verified','canonical_identity_verified','class_definitions_verified','split_frozen','final_holdout_sealed','scientific_features_approved','package_missing:numpy','package_missing:sklearn','package_missing:scipy','package_missing:joblib'],
    evidence='Actual local .venv baseline.py default preflight output. Model fit branch not run.')
(R/'BASELINE_PREFLIGHT.json').write_text(json.dumps(preflight,indent=2),encoding='utf-8')
validation=dict(status='PASS_PREPARATION_WITH_DECLARED_BLOCKERS',synthetic_reader='PASS_2_SCHEMAS_6_SYNTHETIC_ROWS',
    scripts_python36_ast='PASS',rules_local_server_hash_equal=True,server_files_passed=22,server_source_stats_unchanged=22,
    server_independent_archive_sha='PASS',server_transfer_parts_verified=10,baseline_preflight='BLOCKED_EXPECTED',
    baseline_training_path='NOT_EXECUTED',resume_verifier='GENERATED_NOT_EXECUTED',full_local_server_manifest_copy=False,
    historical_download_upper_bound='UNKNOWN',final_test_opened=False)
for f in R.glob('*.py'): ast.parse(f.read_text(encoding='utf-8'),feature_version=(3,6))
(R/'LOCAL_VALIDATION.json').write_text(json.dumps(validation,indent=2),encoding='utf-8')
print('HANDOFF_AND_NEXT_ACTIONS_WRITTEN',now)
