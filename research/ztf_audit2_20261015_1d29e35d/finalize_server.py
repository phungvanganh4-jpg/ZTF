#!/usr/bin/env python3
"""Create review deliverables from this run's bounded evidence; no new science reads."""
import os,json,csv,re,math,hashlib,time,resource,stat,shlex,io
from rules_engine import apply_rules,selftest
RUN=os.environ['RUN']; ROOT='REDACTED_LOCAL_PATH/'; START=time.monotonic()
assert RUN.startswith(ROOT+'/ztf_audit2_20261015_') and os.getcwd()==RUN and not os.path.islink(RUN)
assert resource.getrlimit(resource.RLIMIT_AS)==(1073741824,1073741824)
assert resource.getrlimit(resource.RLIMIT_CPU)==(60,60)
def load(n):
    with open(n) as f:return json.load(f)
def dump(n,o):
    with open(n,'x') as f:json.dump(o,f,ensure_ascii=False,indent=2,allow_nan=False)
def text(n,s):
    with open(n,'x') as f:f.write(s)
def csvout(n,rows,keys):
    with open(n,'x',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore');w.writeheader();w.writerows(rows)
def sig(s):return dict(size=s.st_size,mtime_ns=s.st_mtime_ns,inode=s.st_ino,device=s.st_dev)
def safestat(p):
    assert p.startswith(ROOT+'/')
    cur=ROOT
    for x in os.path.relpath(p,ROOT).split('/'):
        cur=os.path.join(cur,x);assert not stat.S_ISLNK(os.lstat(cur).st_mode),'SYMLINK'
    return sig(os.lstat(p))
state=load('state_07.json'); spec=load('review_spec.json'); rules=spec['rules']
assert time.time()-state['session_started']<2700
assert state['compute_cpu']+180+60<=300 and state['compute_wall']+180+60<=600
inv=load('inventory_02.json')+load('inventory_03.json')
dirs=load('directory_summary_02.json')+load('directory_summary_03.json')
headers=[load('header_%02d.json'%i) for i in range(state['headers'])]
samples=[load('sample_%02d.json'%i) for i in spec['sample_indices']]
evidence=load('text_evidence_01.json')+load('text_evidence_04.json')+load('text_evidence_07.json')
checks=[]
for x in headers+evidence:
    if 'stat' not in x:continue
    now=safestat(x['path']); assert now==x['stat']['before']==x['stat']['after'],'ORIGINAL_CHANGED'
    checks.append(dict(path=x['path'],before=x['stat']['before'],after_read=x['stat']['after'],final=now,unchanged=True))
dump('SOURCE_STAT_CHECK.json',dict(checked_files=len(checks),checks=checks,scope='size,mtime_ns,inode,device only; not byte hash'))
csvout('inventory.csv',inv,list(inv[0].keys()))
csvout('inventory_directory_summary.csv',dirs,['path','count','truncated'])
dump('cleaning_rules_v1.json',rules);dump('SEMANTICS.json',spec['semantics']);dump('split_policy.json',spec['split']);dump('DOWNLOAD_LEDGER.json',spec['download'])
dump('RULES_TEST_RESULT.json',selftest(rules))
windows={}
for x in evidence:
    if x['path'].endswith('/auto_group.csv') and 'lines' in x:
        c=int(re.search(r'workspace_ccdid-(\d+)',x['path']).group(1)); records=list(csv.DictReader([z['text'] for z in x['lines']]))
        windows[c]=dict(path=x['path'],rows=records)
dump('ASSOCIATED_TIME_WINDOWS.json',dict(status='SUPPORTED_NOT_LINKED',timescale='UNKNOWN',target_file_link='UNKNOWN',sources=windows))
coverage=[];batch=[];schema=[]
samplemap={x['path']:x for x in samples}
for i,hf in enumerate(headers):
    assert hf['status']=='VERIFIED_STRUCTURE' and len(hf['hdus'])==2
    h=hf['hdus'][1]['header']; p=hf['path']; m=re.search(r'ccd(\d+)_([gr])_coadd_var_(\d+)',p);c,band,win=int(m.group(1)),m.group(2),int(m.group(3))
    columns=[dict(name=h['TTYPE'+str(k)],format=h['TFORM'+str(k)],unit=h.get('TUNIT'+str(k),'UNKNOWN'),dim=h.get('TDIM'+str(k))) for k in range(1,h['TFIELDS']+1)]
    actual=[]
    for col in columns:
        if col['name']=='VIGNET':continue
        n=int(re.match(r'\d*',col['format']).group() or 1)
        actual += [col['name'] if n==1 else col['name']+'_'+str(j) for j in range(n)]
    assert actual==[r['output_column'] for r in rules['fields']]
    assert h['PCOUNT']==0 and h['NAXIS1'] in (5136,5144)
    schema.append(dict(path=p,header_index=i,columns=columns))
    s=samplemap.get(p);q=s['aggregate'] if s else {}
    assoc=windows.get(c); w=assoc['rows'][win] if assoc and win<len(assoc['rows']) else None
    coverage.append(dict(path=p,ccd_candidate=c,filter_candidate=band,window_candidate=win,attribute_source='FILENAME_ONLY',verified_field='UNKNOWN',workflow_region_claim='EGS47_SUPPORTED_NOT_LINKED',verified_sky_footprint='UNKNOWN',coordinate_axes_frame='UNKNOWN',coordinate_units='deg',sample_rows=s['rows'] if s else 'NOT_CHECKED',X_WORLD_min=q.get('X_WORLD',{}).get('min','NOT_CHECKED'),X_WORLD_max=q.get('X_WORLD',{}).get('max','NOT_CHECKED'),Y_WORLD_min=q.get('Y_WORLD',{}).get('min','NOT_CHECKED'),Y_WORLD_max=q.get('Y_WORLD',{}).get('max','NOT_CHECKED'),associated_start_jd=w.get('start_jd','UNKNOWN') if w else 'UNKNOWN',associated_end_jd=w.get('end_jd','UNKNOWN') if w else 'UNKNOWN',time_link_status='SUPPORTED_NOT_LINKED' if w else 'UNKNOWN',time_scale='UNKNOWN',exact_exposures='UNKNOWN',actual_weights='UNKNOWN',observing_conditions='UNKNOWN'))
    n=h['NAXIS2']; logical=n*(h['NAXIS1']-4900)
    batch.append(dict(path=p,header_index=i,reason='Deterministic coverage; header verified',structure='FIXED_WIDTH_BINTABLE_39',semantic_status='PARTIAL',expected_rows=n,row_width=h['NAXIS1'],source_size=hf['stat']['before']['size'],native_numeric_payload_bytes=logical,proposed_csv_lower_bytes=n*800,proposed_csv_upper_bytes=n*1600,estimate_basis='Prior 1000-row CSV about 1.02-1.03 kB/row; 0.8-1.6 kB scenario bound, not guarantee; provenance/quality separate',dependencies='dot review; new batch caps; verify original stat/header; identity+labels before training; ledger before download',needs_label_for_raw=False,needs_identity_for_raw=False,needs_label_for_training=True,needs_identity_for_split=True,domain='UNLABELED_DEVELOPMENT_CANDIDATE_NOT_HOLDOUT',allowed_next_action='PROPOSED_RAW_THIN_ONLY',execution_authorized_now=False))
dump('SCHEMA_GROUPS.json',schema)
csvout('coverage.csv',coverage,list(coverage[0].keys()));csvout('batch_manifest_proposed.csv',batch,list(batch[0].keys()))
quality=dict(scope='8 files; head/middle/tail each <=200; not unbiased prevalence',sample_rows=sum(x['rows'] for x in samples),files=samples,record_deletions=0,raw_modified=False)
dump('QUALITY_SUMMARY.json',quality)
# Apply rules only to new sample CSVs already produced in RUN; no additional original file reads.
annotation_count=0
with open('sample_quality_annotations.csv','x',newline='') as out:
    w=csv.DictWriter(out,fieldnames=['measurement_id','quality_reason','numeric_invalid_fields','valid_for_raw_storage','valid_for_scientific_measurement','valid_for_crossmatch','valid_for_supervised_training','label']);w.writeheader()
    for idx,s in zip(spec['sample_indices'],samples):
        seen=[]; counts={k:dict(n=0,nonfinite=0,zero=0,negative=0,eq99=0) for k in s['aggregate']}
        with open('sample_raw_%02d.csv'%idx,newline='') as f:
            for raw in csv.DictReader(f):
                assert raw['source_file']==s['path'] and raw['hdu']=='1'
                row=int(raw['source_row']);seen.append(row)
                numeric={k:float(raw[k]) for k in counts}
                for k,v in numeric.items():
                    a=counts[k];a['n']+=1
                    if not math.isfinite(v):a['nonfinite']+=1
                    else:
                        a['zero']+=int(v==0);a['negative']+=int(v<0);a['eq99']+=int(v==99)
                a=apply_rules(numeric,rules)
                w.writerow(dict(measurement_id=raw['measurement_id'],quality_reason=json.dumps(a['quality_reason']),numeric_invalid_fields=json.dumps([k for k,v in a['numeric_valid'].items() if not v]),valid_for_raw_storage=True,valid_for_scientific_measurement='UNKNOWN',valid_for_crossmatch=False,valid_for_supervised_training=False,label='UNLABELED'))
                annotation_count+=1
        assert seen==[row for a,b in s['windows'] for row in range(a,b)]
        for k,values in counts.items():
            assert all(s['aggregate'][k][name]==v for name,v in values.items()),'RAW_CSV_ROUNDTRIP_MISMATCH'
assert annotation_count==4800
dump('RAW_OUTPUT_VALIDATION.json',dict(status='PASS',rows=annotation_count,checks=['CSV count and exact row provenance','48 numeric columns decoded','nonfinite/zero/negative/99 aggregate roundtrip','immutable raw plus separate quality annotations'],limits='Not a second original-read comparison; binary reader independently tested on local synthetic FITS'))
ix=[]
for seq in [1,4,7]:
    for e in load('text_evidence_%02d.json'%seq):
        ix.append(dict(kind='text',source=e['path'],evidence='text_evidence_%02d.json'%seq,locator='lines 1..'+str(len(e.get('lines',[]))),status=e.get('status','READ'),bytes_read=e.get('bytes_read','UNKNOWN'),truncated=e.get('truncated','UNKNOWN')))
for i,h in enumerate(headers):ix.append(dict(kind='FITS_header',source=h['path'],evidence='header_%02d.json'%i,locator='hdus[].header/cards',status=h['status'],bytes_read=h.get('header_bytes','UNKNOWN'),truncated=False))
for i in spec['sample_indices']:ix.append(dict(kind='sample',source=load('sample_%02d.json'%i)['path'],evidence='sample_%02d.json'%i,locator='windows,aggregate,by_window,stat,approved_read_ranges',status='READ',bytes_read=load('sample_%02d.json'%i)['pread_requested_bytes'],truncated='POSITIONAL_SAMPLE'))
for source in rules['sources']:ix.append(dict(kind='official_docs',source=source['url'],evidence='review_spec.json',locator=source['section'],status='SUPPORTED_NOT_LINKED',bytes_read='NOT_MEASURED',truncated='Selected passages; no catalog queries'))
csvout('EVIDENCE_INDEX.csv',ix,['kind','source','evidence','locator','status','bytes_read','truncated'])
command_lines=['# Current shell only: unset HISTFILE; unique mktemp; set -C; no global config changes', 'RUN='+shlex.quote(RUN),'export RUN AUDIT_START=1792027320 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1','export TMPDIR="$RUN/tmp" XDG_CACHE_HOME="$RUN/cache" XDG_CONFIG_HOME="$RUN/config"','cd "$RUN"']
for seq in range(1,8):
    start=load('phase_%02d_start.json'%seq);mode=start['mode'];args=[]
    if mode=='text':args=[x['path'] for x in load('text_evidence_%02d.json'%seq)]
    if mode=='inventory':args=[os.path.relpath(x['path'],ROOT) for x in load('directory_summary_%02d.json'%seq)]
    if mode=='sample':args=list(map(str,spec['sample_indices']))
    command_lines.append('timeout --signal=KILL 60s prlimit --as=1073741824:1073741824 --cpu=60:60 -- python3 -B audit.py %s %d %s > phase%02d_stdout.log 2>&1'%(mode,seq,' '.join(shlex.quote(a) for a in args),seq))
command_lines += ['# Reproduction only: commands intentionally refuse overwrite. Do not rerun in this frozen directory.','# Display helpers read only newly produced evidence; p10 uses 10 s CPU/wall and 1 GiB AS.','timeout --signal=KILL 60s prlimit --as=1073741824:1073741824 --cpu=60:60 -- python3 -B finalize_server.py']
text('COMMANDS.txt','\n'.join(command_lines)+'\n')
resources=[load('phase_%02d_resource.json'%i) for i in range(1,8)]
exitcodes=[open('phase%02d_exit.txt'%i).read().strip() for i in range(1,8)];assert exitcodes==['0']*7
totalrows=sum(x['expected_rows'] for x in batch); inputbytes=sum(x['source_size'] for x in batch)
sample_indices=set(spec['sample_indices']);header_extra=sum(h['header_bytes'] for i,h in enumerate(headers) if i not in sample_indices)
summary=dict(status='PARTIAL',server_run=RUN,directories=len(dirs),entries=len(inv),max_relative_depth=max(x['relative_depth'] for x in inv),inventory_truncated=sum(bool(x['truncated']) for x in dirs),header_files=len(headers),header_bytes=sum(h['header_bytes'] for h in headers),sample_files=len(samples),sample_rows=4800,sample_range_bytes=state['range_bytes'],range_plus_unsampled_headers=state['range_bytes']+header_extra,text_files=state['text_files'],text_bytes=state['text_bytes'],source_stat_files=len(checks),proposed_files=len(batch),proposed_rows=totalrows,proposed_input_bytes=inputbytes,proposed_csv_lower_bytes=totalrows*800,proposed_csv_upper_bytes=totalrows*1600,training=False,downloads=spec['download'],audit_phases_cpu_seconds=state['compute_cpu'],audit_phases_wall_seconds=state['compute_wall'],audit_phases_peak_rss_kib=max(x['peak_rss_kib'] for x in resources),sample_read_bytes_delta=resources[5]['io_after']['read_bytes']-resources[5]['io_before']['read_bytes'],source_content_hashes=0)
dump('FINAL_SUMMARY.json',summary)
rows_table='\n'.join('| %s | %d | %d | %d | %d |'%(os.path.basename(s['path']),s['rows'],s['aggregate']['FLUX_PSF']['zero'],s['aggregate']['MAG_PSF']['eq99'],s['aggregate']['FLUX_AUTO']['negative']) for s in samples)
report='''# ZTF 扩展审计完成报告

## 结论先行
- 状态：PARTIAL。可交 dot 审核的明确范围是 batch_manifest_proposed.csv 中 22 份已核对头部的星表，下一步限于未标注 raw 瘦表准备；本报告不启动批处理。
- 本轮完成目录盘点、旧证据复用、头结构与位置分层样本诊断、规则 v1、身份与划分方案。没有训练、全量清洗、外部星表查询、科学数据或报告文件下载。
- 最小契约：原样保存 48 个非 VIGNET 数值分量及文件/HDU/原行号/stat；允许数值诊断视图和逐字段质量原因。未确认的物理标定、时标、孔径大小、天体合并及训练特征禁用。
- 监督训练受阻：缺可信真值及 canonical_id；SF 定义、类间互斥性、根目录文件生成链、坐标框架及历元尚未确认。CLASS_STAR 和历史候选均不是真值。
- 服务器步骤均前台串行；未提交后台任务。报告冻结后停止；服务器时钟 UTC %s。

## 环境与隔离
- 本机 D:\\Arron_DOC\\Desktop\\Coding\\大创模型；实际使用 Codex In-app Browser，经门户终端登录 linjq；hostname admin1（门户标签 vegalogin01）。Python 3.6.8、NumPy 1.19.5、Astropy 4.1。审计读取器仅使用标准库。
- 唯一新目录：%s。原有代码仅阅读；所有新脚本、缓存、日志、样本和报告仅写此目录。无安装、sudo、配置/权限修改。下载历史 UNKNOWN，未绕过门户。
- %d 个被读原文件的 size/mtime_ns/inode/device 前后及收尾一致；不是逐字节哈希证明。详见 SOURCE_STAT_CHECK.json。
- 主要审计进程均在内部验证 AS=1 GiB、CPU=60s，外层 timeout 60s；单进程单线程。软件版本与目录摘要辅助命令没有全部纳入精确阶段计时，完整会话 CPU/墙钟累计未获得严格测量证明，见 RESOURCE_LEDGER.json。没有以此扩大预算。
- 读取历史脚本发现范围外路径，只当文本证据，未访问。错误：pipeline_provenance.json 不存在，盘点实际名称为 provenance.json，后者已单独核对；preflight.json 在 128 KiB 截断，不继续读取。

## 覆盖和资源
- %d 目录 / %d 条目，最大相对深度 %d，目录截断 %d。inventory.csv 是完整本轮有界盘点，不代表全部服务器。
- 22 个星表头，每个读取 17,280 字节；确定性规则为 CCD 顺序、交替 g/r 与窗口 0/7/15，再加固定补充组合；两个预定组合缺文件，未用质量结果补选。
- 8 表 × 600 行 = 4,800 行，首/中/尾各 200；达到样本文件及行数上限后停止。并非无偏总体质量估计。
- 数值 WORLD 坐标范围已保存，但轴/参考架未连通，不能宣布已确认独立天区。CCD、g/r、var 为文件名候选属性。8 个相关 auto_group 文件有 18–21 窗口；区间关联为 SUPPORTED_NOT_LINKED，时标、曝光成员、合成权重 UNKNOWN。
- 语义文本 %d 文件 / %d 字节；样本保守完整行及页范围 %d 字节，加其余头部为 %d 字节。逐列 pread 在批准范围内检查；不 mmap、不读取 VIGNET、不复制完整记录。内核可能读取相邻页，物理 read_bytes=0 不能解释成零读取。
- 七个审计阶段合计 CPU %.6fs、墙钟 %.6fs，峰值 RSS %d KiB；八表诊断物理 read_bytes 增量 %d。退出码全部 0；精确辅助计时的缺口单列。

## 语义和质量
逐项证据、行号/头键、推断、状态和影响见 SEMANTICS.json、EVIDENCE_INDEX.csv。
- 新发现：g/r 的 zero_mag_auto/psf 分别是 D/E，行宽 5144/5136；必须分结构处理。历史结果实际 source_root 指向 /egs47，与本轮 /CCD* 根目录仍缺拷贝关系。
- 默认 MEDIAN 与源码请求 WEIGHTED 同时保留；不默认零点、不指定孔径半径、不构造精确时刻。
- 官方 SExtractor 定义支持 99 哨兵和按位解释，但实际提取版本尚未连通。参考 [参数文档](https://astromatic.github.io/sextractor/Param.html)、[FLAGS](https://astromatic.github.io/sextractor/Flagging.html)、[权重标志](https://astromatic.github.io/sextractor/Weighting.html)。规则只按位注释，不按数值大小筛选。
- 历史 batch_summary 明示 605 候选测量行、未跨 CCD 去重且候选未经确认；运行说明明确图像请求不是确认。CCD2 汇总 NOT_SELECTED 与 state COMPLETE 存在未对账差异。
- 本轮没有整行/对象删除；原值和独立质量注释都在服务器。PSF 无效不连带 AUTO/APERTURE；负 flux 保留，负 ERRTHETAWIN_IMAGE 角度不判坏。

| 文件 | 实际分母 | FLUX_PSF=0 | MAG_PSF=99 | FLUX_AUTO<0 |
|---|---:|---:|---:|---:|
%s

所有列、每窗口的缺失/范围/哨兵/标志频数见 QUALITY_SUMMARY.json；未抽样的 14 表质量 NOT_CHECKED。单字段计数不可相加解释为异常对象总数。

## 下一轮批处理提案
- 明确 22 文件，%d 测量行，原始文件总计 %d 字节；都列入未标注开发候选，未分配最终测试集。样本数不等于天体数。
- CSV 体量情景估计 %.3f–%.3f GB（十进制），按 800–1600 B/行，参考上一轮约 1.02–1.03 kB/行；不是压缩后保证，质量注释和来源字典另计，不能用旧试点耗时线性外推总时长。正式批处理需新限额与新唯一目录，仍未运行。
- 身份：measurement_id、可信 catalog/source_id、canonical_id 分开。匹配半径暂不指定；要有坐标架、历元、自行、误差与候选密度证据；RA 周期、多对一、歧义和重复曝光须隔离。同源跨 CCD 必须同组。
- 划分前先固定身份与真实天区/时间边界。历史 538 样本只能算开发；最终测试标签本轮未打开，不参与选择/调参；另设开发监测集。
- 最小补证：目标文件复制/生成映射及实际配置；标签目录版本、类定义、来源及可信 source_id。建议先在开发域做每拟议类别 30 个可信唯一对象及 30 个歧义/负例控制的工程核对，规模不是性能保证；不能侵入封存测试集。
- 外部星表仅提案：待类定义后选择正式来源及版本、计算必要字段和流量；本轮未查询或下载。下载前必须恢复历史账本并证明余额。

## 下载与交付
- 科学数据文件下载 0；报告文件下载 0；失败/重传文件下载 0。历史累计 UNKNOWN；50,000,000,000 字节上限未重置，不能给出可证明余额。
- 浏览器展示/终端流量未计量。本目录完整产物保留服务器；本地报告、规则和截图由观察摘要编制，未转移科学测量 CSV、星图或 VIGNET。
- 交付 REPORT.md、inventory.csv、coverage.csv、SEMANTICS.json、QUALITY_SUMMARY.json、cleaning_rules_v1.json、split_policy.json、batch_manifest_proposed.csv、RESOURCE_LEDGER.json、DOWNLOAD_LEDGER.json、COMMANDS.txt、EVIDENCE_INDEX.csv、manifest.json、SHA256SUMS.txt、manifest.sha256，并附原始读证与规则执行器。仅哈希本轮小产物。
- 到此停止，等待 dot 审核；不自动批处理或训练。
'''%(time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),RUN,len(checks),len(dirs),len(inv),summary['max_relative_depth'],summary['inventory_truncated'],state['text_files'],state['text_bytes'],state['range_bytes'],summary['range_plus_unsampled_headers'],state['compute_cpu'],state['compute_wall'],summary['audit_phases_peak_rss_kib'],summary['sample_read_bytes_delta'],rows_table,totalrows,inputbytes,totalrows*800/1e9,totalrows*1600/1e9)
text('REPORT.md',report)
r=resource.getrusage(resource.RUSAGE_SELF)
ledger=dict(contract='04_CONTRACT.json v1.0',inventory={'directories':len(dirs),'entries':len(inv),'max_depth':summary['max_relative_depth'],'truncated_directories':summary['inventory_truncated']},headers={'files':len(headers),'bytes':summary['header_bytes'],'max_per_file':17280},semantic_text={'files':state['text_files'],'bytes':state['text_bytes'],'truncated':['egs47_all_results/preflight.json']},samples={'files':8,'rows':4800,'range_bytes':state['range_bytes'],'range_with_unsampled_headers':summary['range_plus_unsampled_headers'],'max_per_file':max(s['range_bytes'] for s in samples),'pread_numeric_bytes':sum(s['pread_requested_bytes'] for s in samples),'mmap_bytes':0,'physical_io':'/proc/self/io available, read_bytes delta 0; cache/backing-store caveat'},audit_phases=resources,phase_exit_codes=exitcodes,measured_phase_cpu=state['compute_cpu'],measured_phase_wall=state['compute_wall'],finalizer_preseal={'cpu_seconds':r.ru_utime+r.ru_stime,'wall_seconds':time.monotonic()-START,'peak_rss_kib':r.ru_maxrss},finalizer_hard_limits={'as':1073741824,'cpu':60,'wall':60},auxiliary_status='NOT_FULLY_METERED',auxiliary_gap=spec['auxiliary_resource_gap'],auxiliary_planning_reservation_seconds=180,auxiliary_reservation_is_measurement=False,full_session_cpu_wall_exact=None,audit_started_epoch=state['session_started'],audit_end_before_seal_epoch=time.time(),network_and_human_wait='separate; not individually metered',budget_stops=['8 sample files and 4800 rows reached: no further rows','preflight per-file 131072-byte cap: stopped that file'],admin_quota='UNKNOWN; no administrative grant inferred from engineering caps',backward_original_hashing=False)
dump('RESOURCE_LEDGER.json',ledger)
dump('VALIDATION.json',dict(status='PASS_WITH_RESOURCE_ACCOUNTING_LIMITATION',rules_selftest='PASS',raw_csv_validation='PASS',all_current_headers_match_rule_columns=True,original_stats_unchanged=len(checks),required_artifacts_present=True,background_jobs_started=0))
files=[]
for name in sorted(os.listdir('.')):
    if os.path.isfile(name) and not os.path.islink(name):
        b=open(name,'rb').read();files.append(dict(path=name,bytes=len(b),sha256=hashlib.sha256(b).hexdigest()))
manifest=dict(scope='All regular top-level artifacts frozen before this manifest; excludes manifest.json and checksum files themselves; no original science-file hashes',files=files,total_bytes=sum(x['bytes'] for x in files),created_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
dump('manifest.json',manifest)
mh=hashlib.sha256(open('manifest.json','rb').read()).hexdigest();text('manifest.sha256',mh+'  manifest.json\n')
text('SHA256SUMS.txt',''.join(x['sha256']+'  '+x['path']+'\n' for x in files)+mh+'  manifest.json\n')
for x in files:
    b=open(x['path'],'rb').read();assert len(b)==x['bytes'] and hashlib.sha256(b).hexdigest()==x['sha256']
print('FINAL',json.dumps(summary,sort_keys=True))
print('MANIFEST_VERIFIED',len(files),'files',manifest['total_bytes'],'bytes','manifest_sha256',mh)
print('FROZEN_NO_BACKGROUND_JOBS; STOP_FOR_DOT_REVIEW')
