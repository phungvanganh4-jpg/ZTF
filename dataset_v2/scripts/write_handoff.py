from pathlib import Path
import json,shutil,sys
import pandas as pd
R=Path(__file__).resolve().parents[1]
p=json.loads((R/'CURRENT_RELEASE.json').read_text(encoding='utf8'))
release=R/p['release_path'];feat=R/p['feature_snapshot']
card=json.loads((release/'DATASET_CARD.json').read_text(encoding='utf8'))
counts=pd.read_csv(release/'class_counts.csv')
splits=pd.read_csv(release/'split_counts.csv')
names={'AGN':'AGN','STAR_FORMING_GALAXY':'恒星形成星系','VARIABLE':'变星'}
rows=[]
for r in counts.to_dict('records'):
    rows.append(f"| {names[r['label']]} | {r['objects_with_features_or_epochs']:,} | {r['only_published_statistics']:,} | {r['objects_with_valid_epochs_any_band']:,} | {r['objects_with_r_primary_ge20']:,} | {r['legacy_primary_with_valid_epochs']:,}/{r['legacy_primary_objects']:,} |")
table='\n'.join(rows)
oldcov=int(counts.legacy_primary_with_valid_epochs.sum())
old_gaps=pd.read_csv(release/'old4980_missing_sequences.csv',dtype=str).fillna('')
old_gap_note='；'.join(f"{r.object_id}（OID {r.primary_ztf_oid}，{r.last_request_status}）" for r in old_gaps.itertuples()) or '无'
newtest=splits[splits.split.eq('test_new_sky')]
nt='；'.join(f"{names[r.label]} {r.actual_timeseries} 个有时序（r≥20点 {r.r_ge20}）" for r in newtest.itertuples())
point_dist=pd.read_csv(release/'valid_points_distribution.csv')
point_summary='；'.join(f"{names[r['label']]} {r['50%']:.0f}" for r in point_dist.to_dict('records'))
subclasses=pd.read_csv(release/'subclass_counts.csv')
sub_summary='；'.join(f"{r.subclass} {int(r.actual_timeseries)}" for r in subclasses.itertuples() if r.subclass in ['BPT_AGN','ECLIPSING_BINARY','RRab','RRc','RRd'])
newfield_summary='实际field与亮度覆盖见本批actual_field_coverage.csv和actual_timeseries_brightness_coverage.csv。'
if (release/'actual_time_series_object_fields.csv').exists():
    field_table=pd.read_csv(release/'actual_time_series_object_fields.csv')
    new_field_count=int(field_table.loc[field_table.not_in_old_published_fields,'fieldid'].nunique())
    newfield_summary=f'实际时序涉及{new_field_count}个此前未见的ZTF field ID（不是独立曝光足迹或面积计数）；具体亮度范围见actual_timeseries_brightness_coverage.csv。'
text=f'''# dataset_v2 训练交接

本轮只构建数据，未训练，dataset_v1及既有模型未覆盖。当前冻结批次：`{p['release_path']}`。

| 类别 | 有统计特征或实际时序的独立对象 | 只有发布统计 | 已有有效时序（任意波段） | r主段≥20有效时刻 | 原4,980对象中的时序覆盖 |
|---|---:|---:|---:|---:|---:|
{table}

共 {card['valid_timeseries_objects']:,} 个对象有真实有效时序；保留 {card['actual_rows']:,} 条实际测量，其中 {card['actual_valid_measurements']:,} 条满足基本质量规则。原4,980个对象覆盖从185提高到{oldcov}，本批还没有补全的旧对象保留原身份与划分。旧对象剩余缺项：{old_gap_note}。各类每万对象是目录扩展目标，不意味着每类已有一万条时序。

`label_only_awaiting_snapshot`如非零，是标签已关联但尚未进入这份冻结测量快照的对象，不计入上表“有统计或时序”人数，也不作为可训练样本。最终清单以当前批次为准，后续缓存不自动更改冻结数字。

## 从哪里读取

- `loader.py`：直接读取入口，`CURRENT_RELEASE.json`固定当前版本。
- `objects.csv`、`labels.csv`、`splits.csv`：对象、带原目录/文件/行号/规则的标签来源、固定划分。
- `published_features.csv`：原11项发布统计的独立对照视图，保留真实band；不是本地计算的完整光变。
- `{p['feature_snapshot']}/measurements/part_*.parquet`：实际测量长表。`measurement_parts.csv`给分块清单。
- 同一快照的`features_by_segment.csv`、`primary_features_by_band.csv`、`primary_r_features.csv`：分段特征、逐band主段、仅r主视图。
- 当前批次的`class_counts.csv`、`valid_points_distribution.csv`、`subclass_counts.csv`、`split_counts.csv`：真实数量与有效点分布。

在项目根目录（D:\\Arron_DOC\\Desktop\\Coding\\大创模型），用现有Python执行：

```python
from dataset_v2.loader import load_objects, load_features, iter_measurements
objects = load_objects(split='train', require_timeseries=True, min_points=20, band='r')
features = load_features(view='observed_flux', split='train', band='r', min_points=20)
for chunk in iter_measurements(objects.object_id, band='r', valid_only=True):
    # 保持每个source_segment和time_kind独立；这里不训练。
    pass
```

测试视图必须显式`include_test=True`。`test`是已使用过的旧测试集，不是新测试；`test_new_sky`为本轮新天区封存对象。本批新天区实际覆盖：{nt or '暂未取得有效时序'}。

## 测量和特征的含义

实际测量保留object_id、ZTF OID、band、真实时间及time_kind、mag、magerr、catflags、来源URL和分段、field/rcid等。HMJD与MJD分别保存，不能直接拼接；不同band、相机测量段不拟合成混合曲线。完整HATS同OID序列优先于API，同一批数据的重复缓存不重复计点。CCD编号不是天区。原185个对象的旧下载可能仅含原先有限时间子集，按`API_V1_TIME_SUBSET`标记；未被新HATS覆盖的旧片段照实保留，不宣称完整DR24。分来源的覆盖与时间跨度见`time_series_source_coverage.csv`。

基本屏蔽：非有限星等、星等>50、非正/非有限误差、缺失时间或质量位、catflags的32768位。其它质量位原样保留，可进一步按位筛选；无效原测量仍保留并标明原因。没有根据FLAGS数值大小筛选。

流量采用 `F=10**[-0.4*(mag-22.5)]`，单位是**同波段native ZTF的22.5等流量单位**，不是Jy或μJy；22.5只定义单位，不额外添加零点。`sigma_F=(ln(10)/2.5)*F*sigma_mag`是目录星等误差的一阶传播，另保留上下非对称换算。原发布星等已含逐历元零点，未做统一PS1颜色变换，因此不冒称严格统一AB系统。是检测源PSF测光，不是差分通量，也不保证为扩展星系总光。

按原Pro公式计算可支撑的观测分布量：`p1_observed=IQR(F)/median(F)`，`p2_observed=1.4826*MAD(F)/median(F)`。它们可用于数据驱动分类的描述特征，但不等于已通过原Pro完整物理资格的P1/P2。正式`p1/p2/p3`及验证状态单独保留；未经证实的相对系统误差/协方差不会假设为零，因此本批正式P3留空。原Pro公式与缺项详见`work/features/PRO_FEATURE_DEFINITIONS.md`及快照`flux_feature_schema.json`。

加载器`observed_flux`只返回真实计算的P1/P2观测描述列；`published_comparison`返回11项单band发布统计（均值、中位数、RMS、MAD、中位误差、chisq、最小/最大星等、偏度、von Neumann比、极差）。标签来源、红移、目录周期与坐标不混入默认特征。20有效时刻是默认工程视图参数，可按任务修改，不宣称科学认证门槛。

## 身份、划分和限制

旧对象保持原ID、标签与split；同一空间身份不跨训练/验证/测试。新对象用可靠目录标签及1角秒内唯一匹配，冲突保持待定，不把未知标签当负类。没有查看或针对旧38个错例选数据。

新测试固定165个5度网格区域，来自事先冻结的503个候选。严格新测试对象要求所在网格无旧开发身份、离全部旧身份至少1度、所有已匹配波段/段的field均未出现在旧集合；整个网格的其它新增对象也封存，资格不足为`heldout_quarantine`。这是坐标/网格/field隔离，不声称未经边界多边形核验的曝光足迹完全不重叠。

新增标签支持高红移QSO、BPT AGN、BPT恒星形成星系、食双星以及RR Lyrae子类。实际各亚型时序数量见`subclass_counts.csv`。标签目录存在选择偏差，不能仅凭当前类别数声称天体总体代表性。星系的PSF检测时序可能包含宿主/seeing影响；本批没有把它升格为核区精密光变。

本批已足以建立真实r时序/描述特征的分类输入，但**并未达到每类一万对象都有完整时序**，也没有得到完整物理P3。未返回测量的对象、不足点数、g-only、不同时间系统都有明确状态；不要用发布nobs当本地有效点数。

采集断点、请求失败和每次实际传输字节保留在`work/acquisition`、`work/api`、`work/api_sky`及`work/api_bulk`。历史累计下载H仍UNKNOWN；用户已撤销先前拍定50GB上限，本轮新传输仍计账。全程没有下载整幅星图、触及服务器原文件或训练模型。

官方格式依据：[ZTF光变API](https://irsa.ipac.caltech.edu/docs/program_interface/ztf_lightcurve_api.html)、[官方HATS批量示例](https://caltech-ipac.github.io/irsa-tutorials/ztf-lightcurves/)、[DR24发布说明](https://irsa.ipac.caltech.edu/data/ZTF/docs/releases/dr24/ztf_release_notes_dr24.pdf)。
'''
(release/'DATA_NOTES.md').write_text(text,encoding='utf8')
short=f'''# dataset_v2 — 直接训练的数据交接（本轮未训练）

当前版本`{p['release_path']}`。dataset_v1和既有模型保持原样。

| 类别 | 有统计特征或时序的独立对象 | 仅发布统计 | 真实有效时序对象 | r主段≥20时刻 | 旧对象时序覆盖 |
|---|---:|---:|---:|---:|---:|
{table}

真实测量共{card['actual_rows']:,}条，基本质量有效{card['actual_valid_measurements']:,}条；原4,980个对象的本地时序从185增至{oldcov}。每类超过一万的是有标签的对象输入规模，**并非每类一万条完整时序**。点数分布、子类和划分计数见本批`valid_points_distribution.csv`、`subclass_counts.csv`、`split_counts.csv`。

r主段有效时刻中位数：{point_summary}。真实时序中已支持的亚型数量：{sub_summary}。{newfield_summary}

## 直接读取

路径：`D:\\Arron_DOC\\Desktop\\Coding\\大创模型\\dataset_v2`。从项目根目录运行现有Python：

```python
from dataset_v2.loader import load_objects, load_features, iter_measurements
objects = load_objects(split='train', require_timeseries=True, min_points=20, band='r')
X = load_features(view='observed_flux', split='train', min_points=20, band='r')
for rows in iter_measurements(objects.object_id, band='r', valid_only=True):
    pass  # 此处可接时序模型，保持来源段与时间类型。
```

- `objects.csv / labels.csv / splits.csv`：身份、标签原目录/原行/规则、固定划分。
- `{p['feature_snapshot']}/measurements/`：真实Parquet长表；同目录`measurement_parts.csv`为清单。
- 同快照`features_by_segment.csv / primary_r_features.csv`：流量分段特征与r主段。
- `published_features.csv`：原11项发布统计，独立对照视图，用`view='published_comparison'`读取。不当作本地完整时序。
- `CURRENT_RELEASE.json`：固定当前批次；详细方法和限制见本批`DATA_NOTES.md`。

## 可用与缺项

测量保留实际时间、band、mag、magerr、catflags和来源段；MJD/HMJD分别保留，不混合band或相机段。旧185对象中未被新HATS覆盖的原有时间子集标为`API_V1_TIME_SUBSET`，不冒称完整DR24。无效值/星等>50/非正误差/缺时间/质量位32768屏蔽并保留原行。20点是可调整的工程加载条件，不是旧单星科学门槛。

流量为同band native ZTF单位：`F=10**[-0.4*(mag-22.5)]`，`σF=ln(10)/2.5*F*σmag`；不是Jy/μJy，不另加零点。P1/P2观测描述值已计算：IQR/中位数、1.4826MAD/中位数。正式物理P1/P2/P3及完整噪声协方差资格未证实，保留空值与原因；**不能宣称已获得可靠P3**。默认流量特征不含标签目录红移、周期或坐标。检测时序不包含所有未检出的上限；星系PSF测光不等于宿主积分总光。

旧ID/split沿用，旧test不得回流训练。新的165个5度网格整区封存；严格新测试还要求离旧对象≥1度且全部匹配field为旧集合之外，其余封存为quarantine。新测试实际时序：{nt or '暂无'}。默认加载器不读取测试，显式`include_test=True`才放行；未用旧38个错例选数据，未把旧测试称新测试。

剩余：未获时序对象仍为summary-only；旧对象的具体缺项为{old_gap_note}。本批没有仅有标签但尚未进入快照的占位样本。网络局部失败和续传缓存保留。历史下载H仍UNKNOWN，本轮新字节单独记账；没有训练、下载整幅星图或修改服务器原文件。
'''
(release/'TRAINING_HANDOFF.md').write_text(short,encoding='utf8')
shutil.copy2(release/'TRAINING_HANDOFF.md',R/'TRAINING_HANDOFF.md')
print('HANDOFF_WRITTEN',release.name)
