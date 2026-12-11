import pathlib,json,csv,hashlib,datetime,zipfile,ast
from rules_engine import selftest
B=pathlib.Path(__file__).resolve().parent
def load(n):return json.loads((B/n).read_text(encoding='utf-8'))
def js(n,o):
    with (B/n).open('x',encoding='utf-8') as f:json.dump(o,f,ensure_ascii=False,indent=2,allow_nan=False)
def txt(n,s):
    with (B/n).open('x',encoding='utf-8',newline='') as f:f.write(s)
def csvout(n,rows,keys):
    with (B/n).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore');w.writeheader();w.writerows(rows)
obs=load('observed_summary.json');headers=obs['headers'];samples=obs['samples'];RUN=obs['server_run'];ROOT='REDACTED_LOCAL_PATH/'
portal='REDACTED_PRIVATE_PORTAL_URL'+RUN
server_sha='f4a01d4b143d5bc01b9343eb7f4dbd10e92eb20dbe8eaf24dbb7c22546cb9c67'
assert len(server_sha)==64
js('SERVER_ARTIFACT_REFERENCE.json',dict(server_directory=RUN,portal=portal,manifest_sha256=server_sha,manifest_entries=106,manifest_payload_bytes=10521690,manifest_verified_in_terminal=True,evidence='completion-proof.png',downloaded=False,full_inventory=RUN+'/inventory.csv',full_quality=RUN+'/QUALITY_SUMMARY.json',source_stat=RUN+'/SOURCE_STAT_CHECK.json',local_scope='Locally authored rules, reports and summary tables. No server evidence package or measurement CSV downloaded. Local inventory/quality are explicitly summary subsets, not server full-file replicas.'))
directory_counts=[('.',61)]+[('CCD'+str(i+1),n) for i,n in enumerate([31,64,76,54,80,64,72,72,80,76,76,80,80,88,88,84])]+[('egs47',29),('egs47_all_ccd',17),('egs47_all_results',21),('egs47/AGN-curve',76),('egs47_all_results/summary',6),('egs47_all_results/logs',16)]+[('egs47_all_results/CCD'+s,2) for s in ['01','02','06','16']]+[('egs47/AGN-curve/workspace_ccdid-1',16),('egs47/AGN-curve/workspace_ccdid-3',15),('egs47/AGN-curve/workspace_ccdid-16',15)]
assert len(directory_counts)==30 and sum(n for _,n in directory_counts)==1445
inv=[]
for path,n in directory_counts:inv.append(dict(path=ROOT if path=='.' else ROOT+'/'+path,type='directory_summary',size_bytes='NOT_COPIED_LOCAL',mtime_ns='NOT_COPIED_LOCAL',readability='VERIFIED_LISTING',directory_source='explicit queue',ccd='UNKNOWN',field='UNKNOWN',filter='UNKNOWN',window='UNKNOWN',attribute_evidence='terminal directory summaries; root count derived from total minus other directories',truncated=False,entry_count=n,scope='LOCAL_SUMMARY; full 1445 entries retained on server'))
for h in headers:inv.append(dict(path=h['path'],type='selected_FITS',size_bytes='IN_SERVER_STAT',mtime_ns='IN_SERVER_STAT',readability='VERIFIED_HEADER',directory_source=h['path'].rsplit('/',1)[0],ccd=h['ccd_candidate'],field='UNKNOWN',filter=h['filter_candidate'],window=h['window_candidate'],attribute_evidence='filename candidate only; header rows and row width directly checked',truncated=False,entry_count='',scope='LOCAL_SUMMARY; detailed source stat in server header_%02d.json'%h['header_index']))
csvout('inventory.csv',inv,list(inv[0].keys()))
coverage=[];batch=[];samplemap={s['path']:s for s in samples}
for h in headers:
    s=samplemap.get(h['path'])
    coverage.append(dict(path=h['path'],ccd_candidate=h['ccd_candidate'],filter_candidate=h['filter_candidate'],window_candidate=h['window_candidate'],candidate_evidence='FILENAME_ONLY',field='UNKNOWN',sky_footprint='UNKNOWN',coordinate_axes_frame='UNKNOWN',coordinate_unit='deg',X_WORLD_min=s['X_WORLD_range'][0] if s else 'NOT_CHECKED',X_WORLD_max=s['X_WORLD_range'][1] if s else 'NOT_CHECKED',Y_WORLD_min=s['Y_WORLD_range'][0] if s else 'NOT_CHECKED',Y_WORLD_max=s['Y_WORLD_range'][1] if s else 'NOT_CHECKED',sample_rows=s['n'] if s else 'NOT_CHECKED',physical_time='UNKNOWN',associated_windows='See server ASSOCIATED_TIME_WINDOWS.json; not linked to root copies',conditions='UNKNOWN'))
    n=h['rows'];batch.append(dict(path=h['path'],reason='deterministic metadata coverage',structure_status='VERIFIED_FIXED_WIDTH_BINTABLE_39',semantic_status='PARTIAL',expected_rows=n,row_width=h['row_width'],native_numeric_payload_bytes=n*(h['row_width']-4900),thin_csv_lower_bytes=n*800,thin_csv_upper_bytes=n*1600,estimate_basis='0.8-1.6 kB/row scenario; prior small CSV about 1.02-1.03 kB/row; not guarantee or runtime extrapolation',needs_labels_for_raw=False,needs_identity_for_raw=False,needs_labels_for_training=True,needs_identity_for_split=True,dependencies='dot review; new batch caps; unchanged source stat/schema; historical download reconciliation before transfer',candidate_domain='UNLABELED_DEVELOPMENT_ONLY_NOT_FINAL_HOLDOUT',proposed_action='RAW_THIN_PREPARATION_ONLY',execution_started=False,server_evidence=RUN+'/header_%02d.json'%h['header_index']))
csvout('coverage.csv',coverage,list(coverage[0].keys()));csvout('batch_manifest_proposed.csv',batch,list(batch[0].keys()))
js('QUALITY_SUMMARY.json',dict(scope='Local summary of actually displayed fields; full per-column/per-window diagnostics remain on server. Not population prevalence.',files=samples,total_rows=4800,not_displayed_fields='NOT_COPIED_LOCAL; see server QUALITY_SUMMARY.json',unsampled_files=14,raw_values_modified=False,global_deletions=0,annotations=RUN+'/sample_quality_annotations.csv',raw_csv_status='SERVER_ONLY'))
js('RESOURCE_LEDGER.json',dict(source='completion-proof.png and evidence_resource_semantics.png; exact per-phase details on server',inventory={'directories':30,'entries':1445,'max_relative_depth':3,'truncated_directories':0},headers={'files':22,'bytes':380160,'per_file':17280},texts={'files':37,'bytes':482809,'truncated':['REDACTED_LOCAL_PATH/egs47_all_results/preflight.json at 131072 bytes'],'missing_attempt':['REDACTED_LOCAL_PATH/egs47_all_ccd/pipeline_provenance.json; correct observed name provenance.json read subsequently']},samples={'files':8,'rows':4800,'max_rows_each':600,'max_chunk_rows':64,'range_bytes':24871424,'range_including_unsampled_headers':25113344,'largest_file_range_bytes':3117056,'requested_numeric_pread_bytes':1152000,'mmap_bytes':0,'physical_read_bytes_delta':0,'physical_note':'Cache/backing store dependent; not zero actual reads or proof of physical I/O hard cap'},audit_phases={'cpu_seconds':3.5181649999999998,'wall_seconds':8.662222508341074,'peak_rss_kib':14364,'exit_codes':[0]*7},sample_phase={'cpu_seconds':2.4725439999999996,'wall_seconds':5.253700487315655,'peak_rss_kib':11572},hard_limits={'address_space_bytes':1073741824,'cpu_seconds':60,'wall_seconds':60,'max_threads':1,'max_concurrency':1},auxiliary_status='NOT_FULLY_METERED',exact_full_session_cpu_wall=None,limitation='Bootstrap version check and directory-summary formatter were not fully included in measured ledger; later p10 helpers limited to 10 seconds. Phase totals must not be described as full-session exact totals. AS verified as a hard limit, peak virtual address space was not separately measured.',server_finalizer={'exit_code':0,'hard_limit_cpu_wall_seconds':60,'resource_detail':RUN+'/RESOURCE_LEDGER.json'},source_stats_checked=59,source_stats_unchanged=59,source_whole_file_hashes=0,audit_session_started_local='2026-10-15T09:22:00+08:00',server_finalization_observed_local='2026-10-15T09:44+08:00',session_limit_minutes=45,network_human_wait_seconds=None,budget_stops=['8 sample files / 4800 rows: stopped','preflight per-file text cap: stopped'],background_tasks_started=0))
read_inputs=['01_TASK.md','02_VERIFIED_CONTEXT.md','04_CONTRACT.json','03_REPORT_TEMPLATE.md','PACKAGE_MANIFEST.json','ZTF_服务器环境须知_交接给Agent.txt','local prior SEMANTICS.json','local prior 试点完成报告.txt','local prior FITS头信息与表结构检查报告']
js('ACCESS_ENVIRONMENT.json',dict(local_directory=str(B),browser_inventory={'Chrome':'detected, not used','Codex In-app Browser':'detected; requested and used'},portal=portal,terminal='https://science.china-vo.org/sp/portal/shell/cluster_admin1/10.2.100.40REDACTED_LOCAL_PATH/',account='linjq',server_hostname='admin1',portal_node_label='vegalogin01',python='3.6.8',numpy='1.19.5',astropy='4.1',local_gpu='NVIDIA GeForce RTX 5070',local_vram_mib=12227,local_D_free_bytes_at_start=547388776448,local_memory_bytes=None,local_memory_probe='Get-CimInstance Win32_ComputerSystem failed: 无法从客户端中访问 CIM 资源',local_astropy='ModuleNotFoundError in project venv; no installation attempted; bounded reader uses standard library',inputs_read=read_inputs,credentials_accessed=False,settings_modified=False,old_scripts_executed=False))
errors=[dict(stage='local_environment',error='CIM access unavailable; physical RAM UNKNOWN',resolution='Record uncertainty; no training this round'),dict(stage='local_validation',error='Project venv has no astropy',resolution='No install; standard-library synthetic reader test passed'),dict(stage='terminal_input',error='Early fill/paste duplicated unsent input; an unexpected prefix was also observed before isolation command',resolution='Cleared entire unsent line, repasted and visually verified before Enter; no duplicated command execution'),dict(stage='semantic_read',error='pipeline_provenance.json missing',resolution='Actual inventory name provenance.json read within budget'),dict(stage='semantic_read',error='preflight.json truncated at 128 KiB',resolution='Stopped file; did not page through or lift limit'),dict(stage='accounting',error='Auxiliary timing not completely measured',resolution='Report partial accounting; no false full-session exact CPU/I/O claim')]
js('FAILURE_LOG.json',errors)
ix=[]
for finding in load('SEMANTICS.json')['findings']:
    for ref in finding['evidence']:ix.append(dict(topic=finding['topic'],status=finding['status'],reference=ref,server_base=RUN,local_support='completion-proof.png; evidence_*.png; supplied prior reports'))
for h in headers:ix.append(dict(topic='header',status='VERIFIED',reference='header_%02d.json:HDUs/cards/stat'%h['header_index'],server_base=RUN,local_support='evidence_headers.png'))
for s in samples:ix.append(dict(topic='sample',status='VERIFIED_POSITIONAL_ONLY',reference='sample_%02d.json:aggregate/by_window/stat/approved_read_ranges'%s['header_index'],server_base=RUN,local_support='evidence_samples.png'))
csvout('EVIDENCE_INDEX.csv',ix,list(ix[0].keys()))
js('RULES_TEST_RESULT.json',selftest(load('cleaning_rules_v1.json')))
text_params={1:'text 1 ztf_thinpilot_20261014_7kXFFpYm/{SUMMARY.json,SEMANTICS.json,ccd2_dictionary.json,ccd6_dictionary.json,ccd2_quality.json,ccd6_quality.json,ccd2_run.json,ccd6_run.json,DOWNLOAD_LEDGER.json}',2:'inventory 2 . CCD{1..16} egs47 egs47_all_ccd egs47_all_results egs47/AGN-curve',3:'inventory 3 egs47_all_results/{summary,logs,CCD01,CCD02,CCD06,CCD16} egs47/AGN-curve/workspace_ccdid-{1,3,16}',4:'text 4 egs47_all_ccd/{README.md,config.json,pipeline_provenance.json,run_batch.py} egs47_all_results/{invocation.json,preflight.json,summary/REPORT.md,summary/batch_summary.json,CCD01/state.json,CCD02/state.json,CCD06/state.json,CCD16/state.json} egs47/copy_coadd_data.sh egs47/AGN-curve/README.md egs47/AGN-curve/workspace_ccdid-{1,3,16}/auto_group.csv',5:'headers 5',6:'sample 6 16 1 18 2 20 21 7 13',7:'text 7 egs47_all_ccd/README_服务器运行说明.md egs47_all_ccd/provenance.json egs47/AGN-curve/workspace_ccdid-{4,5,7,8,10}/auto_group.csv egs47/AGN-curve/src/AGN_curve/{catalog/zero_mag.py,coadd_main_cli.py,batch_workspace_coadd.py} egs47/AGN-curve/default_config/{PSF_final.sex,swarp.conf}'}
commands=['# Archive of executed commands, not a request to rerun. Existing run is frozen.','unset HISTFILE','id -un; hostname; hostname -I; pwd; command -v python3 timeout prlimit; python3 -B --version; df -Pk REDACTED_LOCAL_PATH/; ulimit -a','RUN=$(mktemp -d REDACTED_LOCAL_PATH/ztf_audit2_20261015_XXXXXXXX)','test -d "$RUN" && test ! -L "$RUN" && mkdir "$RUN/tmp" "$RUN/cache" "$RUN/config"','export RUN TMPDIR="$RUN/tmp" XDG_CACHE_HOME="$RUN/cache" XDG_CONFIG_HOME="$RUN/config" PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1','cd "$RUN"; set -C','export AUDIT_START=1792027320','# New scripts uploaded through portal UI; local/server SHA256 matched.']
commands+=['timeout --signal=KILL 60s prlimit --as=1073741824:1073741824 --cpu=60:60 -- python3 -B audit.py '+args+' > phase%02d_stdout.log 2>&1'%seq for seq,args in text_params.items()]
commands+=['p10(){ timeout --signal=KILL 10s prlimit --as=1073741824:1073741824 --cpu=10:10 -- python3 -B "$@"; }','# Four p10 display helpers read only current text/header evidence; no additional original data rows.','timeout --signal=KILL 10s sha256sum finalize_server.py rules_engine.py review_spec.json','timeout --signal=KILL 60s prlimit --as=1073741824:1073741824 --cpu=60:60 -- python3 -B finalize_server.py',"printf 'FINAL_EXIT=%s\\n' $?",'# FINAL_EXIT=0; MANIFEST_VERIFIED 106 files 10521690 bytes.']
txt('COMMANDS.txt','\n'.join(commands)+'\n')
table='\n'.join('| CCD%d %s var_%d | 600 | %d | %d | %d |'%(headers[s['header_index']]['ccd_candidate'],headers[s['header_index']]['filter_candidate'],headers[s['header_index']]['window_candidate'],s['FLUX_PSF_zero'],s['MAG_PSF_eq99'],s['FLUX_AUTO_negative']) for s in samples)
report=f'''# ZTF 扩展审计完成报告

## 结论先行

**状态：PARTIAL。** 本轮审计和交付已完成；下一轮可交 dot 审核的是 **22 份明确列出的星表的未标注 raw 瘦表准备规格**，不是训练许可。完整清单见 `batch_manifest_proposed.csv`。22 表共 **1,639,079 个测量记录**，不能解释为同样数量的独立天体。

实际完成：读取核心任务与限额；在内置浏览器核对门户及终端；复用上一轮 9 份小证据；有界盘点 30 个目录；检查 22 个 FITS 头；对 8 表共 4,800 行做首、中、尾诊断；冻结可执行规则、身份和分组方案、批处理提案及校验文件。没有训练、全量清洗、外部星表查询、服务器文件下载。

最小契约：保留 48 个非 VIGNET 数值分量和文件/HDU/原行号/stat；提供逐字段数值检查、quality_reason 与用途有效性。**可靠物理测量视图及训练特征均未放行**；raw 安全准备与训练就绪分开。

训练阻塞：可信标签、canonical_id、目标副本生成链尚缺；SF 定义与类别互斥性未知；坐标轴/参考架/历元、精确时间、零点应用和真实孔径配置不全。CLASS_STAR、历史候选、未匹配到 AGN 都不是真值。

服务器在北京时间约 09:44 冻结，退出码 0，回到空闲提示符；本轮未启动后台作业。此本地交付完成后停止，等待 dot 审核。

## 环境与隔离

- 本机项目 `D:\\Arron_DOC\\Desktop\\Coding\\大创模型`；本轮独立目录 `{B}`。
- 工具先识别到 Chrome 与 Codex In-app Browser；按用户要求实际使用 **Codex 内置浏览器**。门户目录和 Terminal input 均成功访问，没有索取或提取凭证。
- 实测账号 linjq、hostname admin1，门户显示 vegalogin01，保留命名差异。Python 3.6.8 / NumPy 1.19.5 / Astropy 4.1。审计读取器使用标准库，没有安装软件。
- 唯一服务器目录 `{RUN}`，由 mktemp 独占创建；所有新代码、日志、缓存、样本及产物仅写其中。既有脚本只读，没有执行或修改；未改浏览器、网络或服务器配置。
- 被读取的 **59 个原文件**在读取前、后及收尾的 size、mtime_ns、inode、device 均一致；没有全文件内容哈希，因此不是逐字节不变证明。完整 stat 记录留在服务器。
- 本机 RTX 5070，实测显存 12,227 MiB；开始时 D 盘可用 547,388,776,448 字节。CIM 内存查询失败，RAM=UNKNOWN；项目 venv 无 Astropy，没有安装。均不影响本轮标准库读取器与合成测试。
- 错误/限制：旧 `pipeline_provenance.json` 名称不存在，实际观察到 `provenance.json` 后读取；`preflight.json` 达 128 KiB 截断即停止。源代码出现范围外历史路径，未访问。

## 覆盖和资源

| 项目 | 本轮实际值 | 限额/含义 |
|---|---:|---|
| 目录 / 条目 | 30 / 1,445 | ≤32 / ≤4,096；最大相对深度 3 |
| 目录截断 | 0 | 每目录 ≤256；并非全服务器扫描 |
| FITS 头 | 22；合计 380,160 B | 每份 17,280 B，≤256 KiB |
| 语义文本 | 37；482,809 B | ≤40、≤4 MiB；preflight 单文件截断 |
| 样本 | 8 × 600 = 4,800 行 | 达文件及总行数上限，停止取样 |
| 样本保守行/页范围 | 24,871,424 B | 最大单表 3,117,056 B |
| 加其余头部后的范围 | 25,113,344 B | 文本预算另列 |
| 显式数值 pread 请求 | 1,152,000 B | 不是物理 I/O 计费值 |
| 七个审计阶段 CPU / 墙钟 | 3.518165 / 8.662223 s | 不含全部辅助命令与交付汇总 |
| 七阶段峰值 RSS | 14,364 KiB | AS 硬限 1 GiB；未单独测峰值虚拟地址空间 |

每个主要过程内核对 AS/CPU 限额，外层墙钟 60 秒；串行单进程、单线程。八表诊断 CPU 2.472544 秒、墙钟 5.253700 秒、RSS 11,572 KiB。逐列、≤64 行块处理；请求范围强制检查，未 mmap，未复制 VIGNET 或整条记录。内核页/预读可能带入相邻字节；`/proc/self/io read_bytes` 增量 0 可能来自缓存，不能声称物理读取为零或被严格限制到逻辑范围。

**计时审计缺口：** 软件版本检查和一个目录摘要辅助命令未全部纳入精确累计 CPU/墙钟计时，后续展示命令有 10 秒硬限。不能把上表阶段计时说成全会话精确值，也不能把规划预留当实测；完整会话资源验收为部分通过。没有自动扩大任何限额。网络/人工等待未单独精确计量。

选择在质量诊断前固定：CCD 顺序、交替 g/r 文件名、窗口号 0/7/15，再加固定补充组合；24 个预定组合中 2 个未见对应文件，实际检查 22。8 个样本固定为 CCD1 r15、CCD3 g15、CCD4 g0、CCD5 g7、CCD7 r0、CCD8 g7、CCD10 r0、CCD16 r0；每表 `[0,200)`、`[floor(N/2)-100,floor(N/2)+100)`、`[N-200,N)`。旧 CCD2/6 前 1,000 行试点未重做。

CCD1–16 是探测器编号，不是 16 个独立天区。g/r、var 仅为文件名候选属性。样本 WORLD 数值范围已记录，但头部未连通轴/参考架；实证 sky footprint、field、物理时标及观测条件仍为 UNKNOWN。相关 8 个 auto_group 表提供 18–21 个区间，不能套用旧 16 窗口假设，也不能将 var 编号或文件 mtime 当观测时刻。

## 语义和质量

| 主题 | 状态 | 直接证据与处置 |
|---|---|---|
| 表结构 | VERIFIED | `header_00..21.json` 的 NAXIS/TFORM；g 行宽 5144，r 5136；r 的 zero_mag_auto/psf 为 E，g 为 D |
| 生成链 | SUPPORTED_NOT_LINKED | copy 脚本及 4 个实际 state.json 的 source_root 指向 `REDACTED_LOCAL_PATH/egs47`；本轮 `/CCD*` 副本没有可信复制映射 |
| 历史快照一致性 | CONFLICT | CCD2 汇总为 NOT_SELECTED，state 为 COMPLETE；未对账时间/版本，不能拼成一个已核实运行 |
| 时间 | SUPPORTED_NOT_LINKED | auto_group 原区间保留；时标、实际成员、合成权重、目标关联 UNKNOWN；禁用时序特征 |
| 合成方式 | SUPPORTED_NOT_LINKED | batch 源码 WEIGHTED、默认 swarp.conf MEDIAN 同时保留；实际运行参数未确认 |
| 零点/星等系统 | SUPPORTED_NOT_LINKED / UNKNOWN | median(ref−raw) 公式有代码证据；是否已应用、AB/Vega、颜色项及参考版本不明；不加 zero_mag |
| 孔径 | SUPPORTED_NOT_LINKED | 默认直径 2/4/6/8/10/12 pix 未与目标连通；只保留数组索引 0..5 |
| 坐标/身份 | UNKNOWN | deg 单位有头证据；WORLD 不自动等于 RA/Dec。EQUINOX 不当历元；禁用合并/跨集合验证 |
| 哨兵/标志 | SUPPORTED_NOT_LINKED | 官方定义有支持、运行版本未连通；99 不当星等，按位注释，不按 FLAGS 大小筛选 |
| 标签 | UNKNOWN / UNLABELED | 历史 605 候选测量行明示未确认、未跨 CCD 去重；运行说明不把图像请求当确认结果；SF 含义未确认 |

详细证据路径、行号和影响见 `SEMANTICS.json`、`EVIDENCE_INDEX.csv`。官方依据：[参数及星等/误差定义](https://astromatic.github.io/sextractor/Param.html)、[FLAGS 位定义](https://astromatic.github.io/sextractor/Flagging.html)、[FLAGS_WEIGHT 定义](https://astromatic.github.io/sextractor/Weighting.html)。这些文档没有被冒充目标生成版本证据。

| 文件组合 | 实际分母 | FLUX_PSF=0 | MAG_PSF=99 | FLUX_AUTO<0 |
|---|---:|---:|---:|---:|
{table}

这是位置分层工程诊断，不是全表异常率。每字段计数不能相加当异常对象总数。其他列与窗口频数的完整内容在服务器 `QUALITY_SUMMARY.json`；本地同名文件明确是已展示字段摘要，未展示项不填 0。14 个未抽样表的数值质量 NOT_CHECKED。

raw 样本未修改，没有整对象删除。新建 `sample_quality_annotations.csv` 单独保留质量原因与用途状态；PSF 无效不影响 AUTO/APERTURE，负流量可保留，负角度不是坏误差。执行器的合成用例以及服务器 4,800 行 CSV 行号/计数与统计回读一致性通过；不是第二次读原科学文件的逐值对比。

## 下一轮批处理提案

明确范围为清单中 22 表，1,639,079 行，原始文件合计 **8,423,922,240 字节**。按两类实际结构分别估计数值负载，不以 VIGNET 的占比推断物理 I/O 节省。

拟 CSV 体量 **1,311,263,200–2,622,526,400 字节**，按每行 800–1600 B 的情景区间；依据旧试点约 1.02–1.03 kB/行，质量注释与来源字典另计，既不是保证值，也不是下载许可。运行时间 UNKNOWN，不从不到 1 秒试点线性外推。正式批处理必须另定资源限额、输出格式和唯一目录；本轮没有执行。

允许提案：未标注 raw 原值保留、数值诊断及来源记录。暂禁用：绝对标定、跨波段颜色、物理时间特征、半径孔径特征、跨表身份合并及所有训练候选特征。来源键、路径和批次号禁止入模；质量/观测条件代理默认排除，未来使用要预先登记并做分组消融。

身份与划分：measurement_id 仅标识原文件/HDU/行，另绑定 stat；可信 source_id 和 canonical_id 未取得。同源跨 CCD 必须同组；匹配须确认坐标架/单位/历元并传播误差和自行，处理 RA 周期、双侧候选、多对一、重复曝光和歧义；本轮未给任意固定匹配半径、未执行示例或全量匹配。身份不明记录隔离。22 表仅列为未标注开发候选，最终天区/时间封存域尚未分配。历史 538 样本只能作开发资料；最终测试标签本轮未读，未来冻结模型及规则后一次解封，开发监测集另设。

最小补充：目标副本与实际曝光/配置/零点/WCS 的映射；标签来源版本、类定义、source_id 和冲突规则。先在开发域做每拟议类别约 30 个可信唯一对象及 30 个歧义/负例控制的工程核对，可作为最小起步方案，不是统计功效或性能承诺；不得混入旧 538 或封存测试。外部星表来源和版本须在类定义后确定，字段/流量/计算目前 UNKNOWN，仅提案未执行。

## 下载与交付

本轮科学数据文件下载 **0**，报告文件下载 **0**，失败/重复下载 **0**。历史累计继续 **UNKNOWN**，总限额 **50,000,000,000 字节**，可证明余额 UNKNOWN。浏览器显示/终端流量未计量；本地资料由终端摘要和本地附件编制，不是通过终端复制科学测量 CSV。

完整服务器交付：[打开目录]({portal})。`manifest.json` 收录 **106 文件 / 10,521,690 字节**（另有 manifest 与校验文件）；包括服务器原样小样本，所以不能把整个目录当作“小报告包”下载。服务器已验证清单中每个产物的大小及 SHA256，manifest SHA256：

`{server_sha}`

本地提供报告、可执行规则、分组方案、22 表批处理清单、**有明确摘要范围标识的 inventory/coverage/quality**、资源与失败/下载账本、命令、证据索引、校验文件和截图。服务器完整 1,445 条 inventory、逐字段质量、原始 stat 和全部语义文本没有下载；需要明细时应在门户查看，下载前先完成历史账本对账。

本地规则、结构读取器和脚本保留可复现版本；没有包装科学测量 CSV、FITS、星图、VIGNET、凭证或浏览器配置。本地截图证明冻结成功。

完成后停止。等待用户将结果交给 dot 审核，不主动训练、清洗或追加调查。
'''
txt('REPORT.md',report)
# Validate task-package input hashes and executable contracts before sealing local deliverables.
pkg=B/'task_package'/'ZTF_下一轮任务包';pm=json.loads((pkg/'PACKAGE_MANIFEST.json').read_text(encoding='utf-8'))
for name,rec in pm.items():
    b=(pkg/name).read_bytes();assert len(b)==rec['bytes'] and hashlib.sha256(b).hexdigest()==rec['sha256']
for n in ['audit.py','finalize_server.py','rules_engine.py']:
    ast.parse((B/n).read_text(encoding='utf-8'),feature_version=(3,6))
assert sum(h['rows'] for h in headers)==1639079 and sum(s['n'] for s in samples)==4800
assert sum(s['conservative_range_bytes'] for s in samples)==24871424
js('VALIDATION.json',dict(status='PASS_WITH_DISCLOSED_GAPS',task_package_hashes_passed=len(pm),rules_selftest='PASS',synthetic_bounded_reader_test=load('synthetic_test/TEST_RESULT.json'),header_count=22,sample_rows=4800,server_manifest_verified=True,server_source_stats_unchanged=59,local_tables_scope='SUMMARY_ONLY_WHERE_MARKED',full_session_resource_accounting='PARTIAL',training_ready=False))
txt('DELIVERY_README.txt','先阅读 REPORT.md。本地 inventory/quality 是有界审计的摘要，不是服务器完整证据副本。完整证据留在服务器，目录及 manifest 校验见 SERVER_ARTIFACT_REFERENCE.json。历史下载总账 UNKNOWN，未下载服务器文件。rules_engine.py 可在已提取数值记录上执行 cleaning_rules_v1.json；默认禁止物理特征、身份合并和训练。停止，等待 dot 审核。\n')
# Exclude all synthetic fixtures, any source measurement CSV, archives and generated checksums from the package payload.
names=sorted(p.name for p in B.iterdir() if p.is_file() and p.suffix in ['.md','.json','.csv','.txt','.py','.png'] and p.name not in ['manifest.json','SHA256SUMS.txt'])
files=[dict(path=n,bytes=(B/n).stat().st_size,sha256=hashlib.sha256((B/n).read_bytes()).hexdigest()) for n in names]
js('manifest.json',dict(scope='Local authored review deliverables and terminal screenshots only; not server manifest. Synthetic fixtures and scientific measurements excluded.',files=files,total_bytes=sum(x['bytes'] for x in files),created_local=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat()))
mh=hashlib.sha256((B/'manifest.json').read_bytes()).hexdigest();txt('manifest.sha256',mh+'  manifest.json\n');txt('SHA256SUMS.txt',''.join(x['sha256']+'  '+x['path']+'\n' for x in files)+mh+'  manifest.json\n')
archive=B/'ZTF_下一轮审计_交dot审核_20261015.zip'
with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
    for n in names+['manifest.json','manifest.sha256','SHA256SUMS.txt']:z.write(B/n,n)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for x in files:assert hashlib.sha256(z.read(x['path'])).hexdigest()==x['sha256']
for x in files:assert hashlib.sha256((B/x['path']).read_bytes()).hexdigest()==x['sha256']
ah=hashlib.sha256(archive.read_bytes()).hexdigest();txt('ZTF_下一轮审计_交dot审核_20261015.zip.sha256',ah+'  '+archive.name+'\n')
print(json.dumps(dict(status='LOCAL_DELIVERY_VERIFIED',files=len(files),payload_bytes=sum(x['bytes'] for x in files),zip_bytes=archive.stat().st_size,zip_sha256=ah,manifest_sha256=mh),ensure_ascii=False))
