import csv,io,json,pathlib,xml.etree.ElementTree as ET
P=pathlib.Path(__file__).resolve().parent
def read(n):return json.loads((P/n).read_text(encoding='utf8'))
pilot=read('PILOT_SUMMARY.ui.json');e44=read('EVIDENCE_44.ui.json')['records']
records=[]
for file in ['EVIDENCE_44.ui.json','FOLLOW_EVIDENCE.ui.json','LINEAGE_EVIDENCE.ui.json','METHOD_EVIDENCE.ui.json','IMAGE_LINK_EVIDENCE.ui.json','HEADER_LINK_EVIDENCE.ui.json','RUNTIME_EVIDENCE.ui.json','PSF_HEADER_EVIDENCE.ui.json']:
 for i,r in enumerate(read(file)['records']):
  records.append(dict(id='E%03d'%(len(records)+1),local_report=file,json_pointer='/records/'+str(i),source_path=r['path'],mode=r.get('mode','full_text'),bytes_read=r.get('source_bytes_read',r.get('bytes',0)),error=r.get('error')))
(P/'EVIDENCE_INDEX.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf8')
methods=[]
for m,c in pilot['counts_by_method'].items():
 methods.append(dict(method=m,pilot_sources=20,matched_measurements=c['matched_measurements'],excluded_mag_gt50=c.get('excluded_mag_gt50',0),excluded_nonfinite_missing=c.get('excluded_nonfinite_missing',0),remaining_after_magnitude_rule=c['magnitude_rule_pass'],sources_ge10_magnitude_pass=c['sources_ge10_mag_pass'],certified_scientifically_usable_sources=0,population_remaining='UNKNOWN'))
with (P/'REMAINING_COUNTS.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(methods[0]));w.writeheader();w.writerows(methods)
historical=[]
for r in e44:
 if r['path'].endswith('/summary.json'):
  j=json.loads(r['text']);c=j['exploratory_gate']['coverage']['r']
  historical.append(dict(ccd=j['ccd'],reference_sources=c['sources'],historical_exploratory_ge12=c['sources_with_qualified_target_epochs'],status='HISTORICAL_NOT_CURRENT_SCI_QUALIFIED',source=r['path']))
with (P/'HISTORICAL_CANDIDATE_COUNTS.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(historical[0]));w.writeheader();w.writerows(historical)
facts=[
 ['目录/版本','6个与44份证据交集内的根CCD文件，与egs47同名同大小，inode/mtime不同，samefile=False；根22表至egs47的逐文件版本桥尚未成立。','METHOD_EVIDENCE.ui.json stat_pair；EVIDENCE_44.ui.json slim manifest/output_sha256与checksum_audit历史记录。','复制清单或既有版本/来源记录；不重哈希大FITS。'],
 ['坐标/波段','CCD1 r目录var0/2的.psf1.cat内LDAC_IMHEAD实含ICRS、RA---TPV、DEC--TPV、EQUINOX=2000；同一生成函数以相同影像制作初始LDAC及最终FITS_1.0。4321条r_data元数据均fid=2/filtercode=zr/field=792。','PSF_HEADER_EVIDENCE.ui.json；RUNTIME_EVIDENCE.ui.json sex_warp.py:69-74,129-141；PILOT_SUMMARY exposure_metadata。','来源头未给出FILTER、DATE-OBS/MJD-OBS/TIMESYS；还缺到全部21窗口及最终复制版本的执行绑定。EQUINOX不能当观测epoch。'],
 ['时间/曝光/机会','epoch_map是半开窗口、qid中心和unique-visit中位JD；不是曝光成员表。r_data有文件名/JD/qid；重建4170个候选曝光条目、跨窗口同名曝光重复0。','EVIDENCE_44 epoch_map；FOLLOW_EVIDENCE r_data schema；PILOT_SUMMARY windows。','实际成功叠加成员、逐曝光权重/掩膜与对象位置机会分母；候选分组无重复不等于实际叠加输入独立。'],
 ['测光/校准','历史ingest先按MAG<90等规则屏蔽，再加zero_mag，之后减逐qid/epoch/method残差offset；通用corrected数组不强制校准ok。四CCD r严格表通过项全部是参考自比较，非参考通过数0。后续0.7/30校准审计仅探索门。','METHOD_EVIDENCE ingest.py:276-362,918-974；EVIDENCE_44 zeropoint_audit/summary；RUNTIME weighting.py。','共同光度尺度、误差传播、共享参考与标定协方差的适用版本证明；不能用探索门自动批准核心P。'],
 ['对象/标签','source_id为各band参考筛选行的arange局部编号；ref_catalog_index和matched_index可追溯星表行。旧匹配为固定0.8角秒互为最近邻，与SCI可信身份验收不同。','FOLLOW_EVIDENCE sources_g/r最多20行；METHOD_EVIDENCE ingest.py:652-669,982-985；EVIDENCE_44 run_summary/match_audit。','规范对象ID、坐标epoch/自行、定位误差与混淆/无对应体模型，以及E2/E3标签源和交叉索引。']]
with (P/'FACT_TABLE.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['问题','已证实/结论','证据','最小缺口']);w.writerows(facts)
report='''ZTF 一次性数据可用性贯通与逐方法星等屏蔽交接
版本：SCI-20261015-v1 + 用户明确新增 MAG>50 屏蔽规则；2026-10-15。

本轮有限执行完成，已产出服务器小批次；“真正可用于科学特征的首批光变”仍受阻，确认通过数为0，不能推断全库真实可用数为0。

实际结果
20个现有CCD1 r参考源 × 21个窗口，按历史索引读取233条精简星表实际行，187个位置无历史匹配。未重做全表匹配，也未重洗22表。保留全部原值、父星表路径、HDU和零基行号。仅这一固定前20源样本，不能代表总体；CCD只是证据入口。
MAG>50严格逐方法/逐孔径屏蔽，恰好50不受此规则排除。AUTO排除0/剩233；PSF排除7/剩226；APER[0..5]分别排除0,0,0,0,1,3，剩233,233,233,233,232,230。各方法均有18源达到至少10个星等规则通过点。这些是星等层剩余数，未冒称满足时间覆盖、标定、身份或训练条件。
原始文件未改；MAG=99不作正常星等；未新增zero_mag算术；FLAGS没有按大小筛；CLASS_STAR未作标签。新规则仅做一次边界和方法独立性核对，旧40项PASS测试与清洗检查没有重跑。

关键事实
1. 指定44个日志一次读完，共732910B。根CCD22表与egs47仍不能宣称逐文件同版本：已关联的6对仅同名同大小，非同一文件。
2. 终于在两个实际PSF初始星表的LDAC内嵌来源头中定位到ICRS和RA/DEC轴；EQUINOX=2000只是分点。头中没有滤光片与观测时间尺度证据。r_data有zr/fid2与4321条曝光元数据，但尚缺这批最终产品的完整执行绑定。
3. 21窗口可重建4170条候选曝光，跨窗口重复文件名0；实际采用成员、权重、坏像素/覆盖与对象机会分母未证实，不能把此结果当曝光独立性或检测覆盖率>=0.8证明。
4. 旧NPZ的mag_auto/psf已加zero_mag并预屏蔽，不能直接用它们执行“原始星等>50”。本次因此只借匹配索引，回读233行原始精简测光。历史严格校准在四CCD的r非参考历元通过数均0；探索性校准门不是SCI核心P许可，协方差和参考噪声仍缺。
5. 局部source_id可追溯但不是全局物理对象真值；没有已确认可靠标签。标注UNLABELED/身份未验收；不训练、不启用P、不打开最终测试。
6. 全局swarp.xml实际指向CCD11 g/var16，scamp.xml指向CCD15 r/var9，不能拼接为本批CCD1 r证据。SWarp XML表明运行记录可含实际成员、光度缩放和权重字段，但当前文件版本不适配本批。

数量边界
历史探索审计的r“>=12合格历元”参考源数：CCD1 14444/32693；CCD2 10244/30796；CCD6 12549/30904；CCD16 8715/31225。这些不是新>50规则后的数量，也不是跨CCD去重对象数，不能据此报训练集规模。
本轮确认科学可用光变0；全库按新规则剩余数UNKNOWN。可靠标签缺失阻止监督训练，不单独作为否定无标签光变数据存在的理由。

阶段结论与交付
S2：有可追溯的候选关联和两窗口坐标头，适合围绕这20源核对身份；尚不具备SCI自动接受身份的条件。
S4：本轮只完成用户新授权的小批次提取/屏蔽；科学光变资格仍未通过。先补NEXT_ACTIONS的具体材料，再复用这份小批次，无需再次全表清洗或检验。
科学小样本留在 REDACTED_LOCAL_PATH/ztf_data_bridge_20261015_f676d761/PILOT_RAW_MASKED_SERVER_ONLY.json；本地包仅报告、必要元数据证据和新脚本。累计科学下载历史H仍UNKNOWN；未下载这份光变或其他科学数据包。报告含允许的源schema/少量示例，不冒充网络流量的完整结算。
服务器新读取保守计数2971872B（其中148429B为已生成旧代码证据缓存），远低于32MiB；最终产物大小与受控资源记录见RUN_STATUS.json。保留旧阶段CPU275/300、受控墙钟310/600；本阶段独立900/1200限额，不把旧历史归零。所有受控调用单进程单线程、1GiB限制。
未安装软件、未改配置、未执行历史生成脚本、未fit。最终测试未访问，实际历史测试集封存证明仍UNKNOWN。已停止，交回用户/Pro审核科学缺口。
'''
(P/'HANDOFF_REPORT.txt').write_text(report,encoding='utf8')
nexts='''只需补齐以下5项具体问题/材料；无需重洗或重新建立框架。

1. 版本：请提供根 REDACTED_LOCAL_PATH/CCD* 所选22表从 REDACTED_LOCAL_PATH/egs47/CCD* 复制/生成的既有清单（两端路径、时间、版本或既有校验）；重点6对在METHOD_EVIDENCE的stat_pair。只有同名同大小不够，不要求重哈希大FITS。
2. 时间与机会：请提供CCD1 r var_0..20对应的实际SWarp成功运行XML/输入清单、采用/拒绝的曝光文件名、各曝光权重或权重生成版本、对象覆盖/坏像素掩膜说明，以及obsjd时间尺度。已有r_data候选清单无需再发；需要能证明哪些实际参与叠加。两个.psf1.cat头ICRS已找到，无须再次确认同一字段。
3. 校准：请给出本批21窗口实际采用的逐qid逐AUTO/PSF校准产物、适用输入版本、zero_mag应用约定和共享参考/标定误差协方差或可复现估计材料。历史严格表非参考通过0，0.7/30探索门如何符合SCI相对校准要求属于科学决策，交用户给Astra Pro；本机不自行降低门槛。
4. 身份与标签：请提供上述20个局部参考源到规范物理对象ID的关联记录及坐标epoch/自行、定位误差与混淆/无对应体依据；若有SDSS/Gaia可靠标签，同时给出源表版本、原始ID、标签字段/质量规则和交叉索引。未关联不能当负类，Gaia接纳规则由Pro决定。
5. 下载：请恢复既有累计下载账H（包括历史成功/失败/重试及实际字节口径）。H仍UNKNOWN时只读服务器小报告，不能下载科学光变。无需把未知设为0。

材料齐备后的最小动作：复用现有20源233测量小批次（服务器文件实际字节见RUN_STATUS）；仅补其对象/成员/校准关系并复核资格，不扩到全库。已有两种主要测光通道各18源满足>=10个星等层点，但不能预承诺通过物理条件。
若仍缺生成者材料，保留候选为未验收，停止依赖步骤。不得自动切换静态形态路线，不启动训练或最终测试。
'''
(P/'NEXT_ACTIONS.txt').write_text(nexts,encoding='utf8')
(P/'汇报摘要.txt').write_text('已执行MAG>50逐测光方法屏蔽，原始文件未动。20源/21窗口共233条匹配测量；AUTO剩233，PSF剩226，六孔径剩233/233/233/233/232/230；各方法18源>=10个星等层点。科学资格确认0，全库剩余UNKNOWN。新证据找到ICRS/RA/DEC来源头、曝光候选与历史索引；实际成员、覆盖率、校准协方差和可靠身份仍缺。科学小批次留服务器，H未知禁止下载；无训练，已交回具体5项材料需求。',encoding='utf8')
print('Reports and concise evidence tables prepared')
