# dataset_v1 训练交接

**已交付4980个真实独立天体，可直接开始11项发布光变统计特征的三分类训练；本轮未训练。** 主数据来自IRSA ZTF DR24，标签来自本机VizieR/SDSS目录。它不是4980条已下载完整光变。逐时刻光变只有185个对象，尚不满足三类各1000个完整时序样本的目标。

本地目录：`D:\Arron_DOC\Desktop\Coding\大创模型\dataset_v1`。压缩包：项目目录的 `dataset_v1_results_20261017.zip`。新对话只需读取本文件，使用此目录；无需继续旧单星实验。

| 类别 | 独立对象 | 训练 | 验证 | 封存测试 |
|---|---:|---:|---:|---:|
| AGN | 1661 | 1329 | 166 | 166 |
| STAR_FORMING_GALAXY | 1713 | 1371 | 171 | 171 |
| VARIABLE | 1606 | 1284 | 161 | 161 |
| 合计 | **4980** | **3984** | **498** | **498** |

这些是已关联真实测光统计的对象数；5102条标签来源记录不另算样本。所有默认11维特征均为有效有限数值，发布良好观测计数均≥20；发布计数不是本地收到的时刻数。

文件入口：

- `objects.csv`：一对象一行，连接键`object_id`；目录身份、位置及主ZTF OID保留。
- `labels.csv`：标签、原目录ID、来源文件/行号和采用规则。
- `features.csv` + `features_schema.json`：仅选`published_summary_default_whitelist`内11列。平均/中位星等、RMS、MAD、星等误差中位数、χ²、最亮/最暗星等、偏度、von Neumann比、星等范围；含义详见`FEATURES_AND_LIMITS.md`。
- `splits.csv`：冻结的对象组划分；所有视图统一登记于`all_view_splits.csv`。不重新划分光变子集。测试标签/表现不得用于调参。
- `published_summary_observables.csv.gz`：发布统计原值及逐列无效原因；它是统计表，不能当时序长表。
- `measurements.csv.gz`：185对象的63807行真实逐时刻测量，60021行有效、3786行被屏蔽但保留。`measurement_coverage.csv`指出哪些主对象具有本地时序。
- `lightcurve_subset/`：这185对象的独立特征、源表、质量标记、主OID和继承划分。AGN64/SFG62/VARIABLE59，其中同一主OID≥20真实时刻分别62/62/54；共7个不足20，含3个不足5，具体见`FINAL_LC_LIMITATIONS.csv`。只可用于小样本时序试验，不能宣称千例每类。
- `supplemental_existing_coadds/`：既有多CCD缓存匹配6742对象（AGN5669/SFG951/VARIABLE122）；时间/零点未确认，**不进入默认训练，也不用于补足时序数量**。其中6个身份与主数据重合，不相加。
- `provenance/`、`DOWNLOAD_LEDGER.json`、`DELIVERY_VALIDATION.json`：来源、匹配、传输及最终完整性证据。`work/`只是在本机保留的处理缓存，不需要用于训练。

最短加载方式（仅读表，不训练）：

```python
import sys
sys.path.insert(0, r"D:\Arron_DOC\Desktop\Coding\大创模型\dataset_v1")
from load_dataset import load_split
X_train, y_train, train_ids = load_split("train")
X_val, y_val, val_ids = load_split("validation")
```

以后训练时只在训练集拟合填补、缩放和模型；验证集用于模型选择，测试集保持封存。ID、坐标、类别、目录来源、观测计数和标签目录中的周期/谱线不作默认输入。已确认同目录身份、同ZTF OID及1角秒保守近邻组无跨集。

实际范围与限制：AGN全部为低红移QSO（z约0.062–1），变星全部为RR Lyrae（RRab1095/RRc485/RRd26），星系为可靠MPA-JHU BPT=1星形成类别，不代表各大类全部子型。覆盖876个ZTF field；CCD不是独立天区，且424个field跨随机划分，所以这是对象独立的分布内基线，不是天区独立泛化测试。高自行/拥挤场仍可能漏配；PSF星等不是延展星系总星等。

主特征为发布全版本统计，本地时序限制于MJD58849–59945（2020–2022）；发布统计没有按本地逐点质量规则重算。语义异常的百分位列和缺失的加权/Stetson等列已停用，原值保留；不得自行翻转百分位解释。MAG>50/99和非法误差逐项屏蔽，不追加零点、不按FLAGS数值大小筛选。逐时刻接口间歇返回约60秒ProxyError/RemoteDisconnected，采集成功的结果全部保留，失败不补造。

本轮已停止采集，未训练、未下载整幅星图、未使用旧538样本或18号源实验。历史下载H仍UNKNOWN；用户已撤销约50GB门槛并授权自主资源决策，新传输仍如实记账。ZIP排除大型工作缓存，不进行全量哈希。
