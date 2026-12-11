# dataset_v1 训练交接

本轮已交付**可直接准备三分类训练的真实发布光变统计表**，没有训练模型。主视图来自 IRSA `ztf_objects_dr24`，每行是一个经标签及位置关联后的独立天体。它不是为每个对象都下载了完整逐时刻光变；本地实际逐时刻数据另存，不能补造缺失时序。

目录：`D:\Arron_DOC\Desktop\Coding\大创模型\dataset_v1`

| 类别 | 真实独立天体 | 发布良好观测数≥20、核心统计有效 |
|---|---:|---:|
| AGN | 1661 | 1661 |
| STAR_FORMING_GALAXY | 1713 | 1713 |
| VARIABLE | 1606 | 1606 |

发布的 `ngoodobsrel` 是该版本中未关联坏像素的检出次数，**不是本机收到的时刻数**。发布统计定义通常引用目录 `nobs`，不能声称已按本地的 `catflags` 过滤重新计算。实际下载光变另有 185 个对象、63807 行，推荐同一r波段OID≥20个实际时刻的有 178 个。

## 文件

- `objects.csv`：规范天体表，一对象一行。`object_id` 是所有表的连接键，`primary_ztf_oid` 为本次特征使用的实际ZTF序列。目录ID与坐标保留作追溯。
- `labels.csv`：被采用标签和原目录记录、目录ID、源文件/行、规则等证据；多条来源不等于多个训练样本。
- `features.csv`：发布统计的特征表；`pub_r_` 前缀明确区分本地重算值。无效或缺失保持空值。
- `features_schema.json`：训练只选 `published_summary_default_whitelist`；其他列不能自动作为特征。
- `object_feature_status.csv`：`published_summary_20obs_recommended` 表示推荐表格训练行；这是发布观测计数及核心数值有效性标记，不是精密测光认证。
- `splits.csv`：唯一权威的固定训练/验证/测试划分。共享目录身份、OID或1″保守近邻身份不会跨集；测试集封存。
- `published_summary_observables.csv.gz`：实际发布统计原值、每列清洗值及屏蔽原因、主OID标志与来源。它是汇总观测表，不能假装成时序长表。
- `measurements.csv.gz`：实际下载的逐时刻测量子集；保留原值、时间、波段、OID、质量状态。未取得的时序没有插入占位科学测量。

## 默认11项特征

全部来自同一个r波段OID，不逐特征选择不同OID，也不混用本地2020–2022时序与目录发布统计。

| 字段 | 含义 |
|---|---|
| `pub_r_meanmag` | 发布的平均星等 |
| `pub_r_medianmag` | 发布的星等中位数 |
| `pub_r_magrms` | 发布的星等RMS离散量 |
| `pub_r_medianabsdev` | 发布的星等绝对偏差中位数 |
| `pub_r_medmagerr` | 发布的星等误差中位数 |
| `pub_r_chisq` | 发布的χ²变异指标；没有擅称约化χ² |
| `pub_r_minmag` | 发布的最小星等 |
| `pub_r_maxmag` | 发布的最大星等 |
| `pub_r_skewness` | 发布的星等偏度 |
| `pub_r_vonneumannratio` | 发布的相邻时刻变异比指标 |
| `pub_r_mag_range` | 发布最大−最小星等 |

真实响应中标称 `percentiles_05` 至 `percentiles_95` 的次序与普通百分位定义矛盾，本轮保留原值但不解释或重新排序，整组及其衍生IQR/百分位幅度不进默认特征。`weightedmeanmag`、`weightedmagrms`、`smallkurtosis`、`stetsonj`、`stetsonk` 实际缺失，不填假值。`lineartrend`、`maxslope` 的时间单位在取得的元数据中未说明，不进默认特征。

MAG>50/99、非有限、明显哨兵和非法误差/离散量逐列屏蔽；保留正常负偏度及其他允许为负的统计量。没有自动加零点。ID、位置、目录类别、来源、计数、标签定义谱线、目录周期/变量分类不进默认预测特征。所有填补、缩放和模型选择仅用训练数据学习。

## 新对话最短加载代码（本轮未训练）

```python
from pathlib import Path
import json
import pandas as pd

root = Path(r"D:\Arron_DOC\Desktop\Coding\大创模型\dataset_v1")
objects = pd.read_csv(root / "objects.csv", dtype={"object_id": str})
features = pd.read_csv(root / "features.csv", dtype={"object_id": str})
splits = pd.read_csv(root / "splits.csv", dtype={"object_id": str})
status = pd.read_csv(root / "object_feature_status.csv", dtype={"object_id": str})
schema = json.loads((root / "features_schema.json").read_text(encoding="utf-8"))
columns = schema["published_summary_default_whitelist"]
ready = status.loc[
    status["published_summary_20obs_recommended"].astype(str).str.lower().eq("true"),
    ["object_id"],
]
data = (ready.merge(objects[["object_id", "label"]], on="object_id", validate="one_to_one")
             .merge(features[["object_id"] + columns], on="object_id", validate="one_to_one")
             .merge(splits[["object_id", "identity_group_id", "split"]], on="object_id", validate="one_to_one"))
train = data.loc[data["split"].eq("train")]
validation = data.loc[data["split"].eq("validation")]
X_train, y_train = train[columns], train["label"]
X_validation, y_validation = validation[columns], validation["label"]
# test保留封存；未来填补、缩放、调参不得访问其标签或表现。
```

## 边界和限制

本次主视图实际标签构成为：AGN类1661个全部是DR16Q QSO，候选检索优先0<z<1；星形成星系类1713个是可靠BPT class1；VARIABLE类1606个全部是RR Lyrae（1095 RRab、485 RRc、26 RRd）。本次没有用食双星补足变量类，也不代表全部AGN或全部变星。未知及冲突标签排除，不充负类。位置采用紧匹配并排除已知歧义；薄表缺自行数据，历元差异和拥挤仍可造成漏配。

采样受目录选择、亮度、ZTF覆盖和发布观测数筛选影响。PSF星等对延展星系不等于总星等。发布统计可能包含本地逐时刻流程会排除的点，不能据此保证毫星等精度。对象来自876个实际ZTF field，其中424个field跨随机划分；本划分按天体独立，适合当前采样分布内持出检验，不能声明独立天区泛化。完整逐时刻模型只能使用真实时序子集，不能把发布统计对象总数报告为已下载完整光变数量。

历史下载H仍UNKNOWN。用户已授权自主资源决策并撤销原约50GB门槛；本轮实际传输及中断请求的不确定上界见DOWNLOAD_LEDGER.json。没有把H重置为0。

本轮没有训练、下载整幅星图或使用旧538样本/18号源循环实验。最终实际数量以 `class_counts.csv` 和交付统计为准。
