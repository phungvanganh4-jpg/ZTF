# 本地标签候选与匹配接口

这些是标签候选目录，**不是已经有光变测量的训练对象数**。训练对象必须在最终交付中与实际可用测量求交后计数。

原始输入只读：项目 `vizier/` 内 18 个已下载目录。`normalize_labels.py` 不联网，不读星图，不训练。

## 文件和连接键

- `label_catalog.sqlite`: `objects` 表每个目录对象 ID 一行；`label_records` 保存被采用的每条标签记录，包括同一 SDSS bestObjID 的重复谱和 Gaia 双目录记录。
- `candidate_index.npz`: `object_rowid`、`ra_deg`、`dec_deg`、`label_code`、`label_conflict`、`spatial_group_id`。`label_code` 0=AGN，1=STAR_FORMING_GALAXY，2=VARIABLE。只能选择 `label_conflict=False` 的候选。NPZ 中 `object_rowid` 对应 SQLite 主键，不能误当天体编号。
- `retrieval_candidates.csv`: 从无冲突且 Dec>-28° 的候选中，固定种子按类别各取最多 20,000 个的公共测光查询队列。只是检索候选，不是训练样本或实际 ZTF 覆盖保证。
- `LABEL_SUMMARY.json`: 各输入实际行数、保留/排除记录、目录对象和空间分组数量、采用规则。

SQLite `objects` 可按 `object_rowid` 分块提取字段：`object_key,label,subclass,ra_deg,dec_deg,coord_epoch,catalog,source_file,source_data_row,source_id,label_rule,raw_label,raw_json,n_label_records,id_label_conflict,spatial_label_conflict,spatial_group_id`。`source_data_row` 是从 1 起算的数据行序号；有一行表头，CSV/TSV 物理行号通常为它加 1。原始目录 ID 始终按文本保留；不经过浮点转换。

`raw_json` 是本地源文件该行原始字符串字典，保留空值及原始哨兵值；没有把负值或空值自动变成有效测量。其 ID、分类字段、周期和发射线等均不能自动用作模型特征。

## 标签规则

- AGN：DR16Q `QSO=1`；或 MPA-JHU `reliable=1,bptclass=4`。QSO 是 AGN 的一个子类，不表示所有 AGN 都是 QSO。
- 星形成星系：MPA-JHU `reliable=1,bptclass=1`。不把所有星系、低信噪比 class 2、复合 class 3 或未知值当成此类。
- 变星：Gaia DR3 已发布 RRab/RRc/RRd 分类或 eclipsing-binary 目录成员。目录标签不等于独立确认的真值；EB 的 Rank 原值保留，它不是概率。RR 与 EB 同 Gaia Source 时优先用 RR 作为代表记录，保留全部来源。
- MPA-JHU 用 `bestObjID` 合并重复光谱；无有效 bestObjID 才以 `specObjID` 回退。优先 `sciencePrimary=1`，并保留不同可靠类冲突。
- 同一 ID 的跨类冲突排除；任意候选坐标在 1 角秒内连接成一个保守空间组。跨类组全部标冲突，不分配训练标签；同类近邻共享 group，后续所有划分必须以此组或更强的实际测量身份组为单位。1 角秒分组是防泄漏保护，不是对物理同一性的证明。

Gaia 坐标参考历元为 2016.0；SDSS 为 J2000。输入薄表没有自行运动或位置误差。ZTF 匹配应保存距离和歧义；高自行/拥挤源可能需要排除。不得用较大半径强行凑匹配数量。

## 防止标签泄漏

MPA-JHU BPT 谱线比、QSO 分类标志、Gaia 变量 Class/周期/频率都是标签定义或标签产品直接相关字段。它们保存用于来源追溯，不进入通用三类训练特征。三类共同可比的输入应来自独立匹配的测光。

## 来源

- DR16Q 官方目录说明随包 `vizier/dr16q_qso1_catalog/ReadMe`；https://vizier.cfa.harvard.edu/ftp/cats/VII/289/ReadMe
- MPA-JHU 官方说明：https://www.sdss4.org/dr17/spectro/galaxy_mpajhu/ （本轮已读取，核实旧 DR7/DR8 适用范围与 RELIABLE=0 不可靠）。
- Gaia DR3 薄表及查询来源均见相应本地 `README.txt`；目录 I/358/vrrlyr、I/358/veb，DOI 10.26093/cds/vizier.1358。

本轮没有重跑已有目录哈希/下载校验；只完成规范化、ID 去重和匹配必需的坐标冲突分组。
