# dataset_v2 — 直接训练的数据交接（本轮未训练）

当前版本`releases/batch_0003_final`。dataset_v1和既有模型保持原样。

| 类别 | 有统计特征或时序的独立对象 | 仅发布统计 | 真实有效时序对象 | r主段≥20时刻 | 旧对象时序覆盖 |
|---|---:|---:|---:|---:|---:|
| AGN | 21,550 | 18,342 | 3,208 | 3,061 | 1,660/1,661 |
| 恒星形成星系 | 21,574 | 19,048 | 2,526 | 2,488 | 1,713/1,713 |
| 变星 | 19,815 | 17,445 | 2,370 | 2,344 | 1,606/1,606 |

真实测量共6,033,003条，基本质量有效5,558,756条；原4,980个对象的本地时序从185增至4979。每类超过一万的是有标签的对象输入规模，**并非每类一万条完整时序**。点数分布、子类和划分计数见本批`valid_points_distribution.csv`、`subclass_counts.csv`、`split_counts.csv`。

r主段有效时刻中位数：AGN 351；恒星形成星系 520；变星 516。真实时序中已支持的亚型数量：BPT_AGN 111；ECLIPSING_BINARY 681；RRab 1157；RRc 505；RRd 27。实际时序涉及166个此前未见的ZTF field ID（不是独立曝光足迹或面积计数）；具体亮度范围见actual_timeseries_brightness_coverage.csv。

## 直接读取

路径：`D:\Arron_DOC\Desktop\Coding\大创模型\dataset_v2`。从项目根目录运行现有Python：

```python
from dataset_v2.loader import load_objects, load_features, iter_measurements
objects = load_objects(split='train', require_timeseries=True, min_points=20, band='r')
X = load_features(view='observed_flux', split='train', min_points=20, band='r')
for rows in iter_measurements(objects.object_id, band='r', valid_only=True):
    pass  # 此处可接时序模型，保持来源段与时间类型。
```

- `objects.csv / labels.csv / splits.csv`：身份、标签原目录/原行/规则、固定划分。
- `releases/batch_0003_final/epochs/measurements/`：真实Parquet长表；同目录`measurement_parts.csv`为清单。
- 同快照`features_by_segment.csv / primary_r_features.csv`：流量分段特征与r主段。
- `published_features.csv`：原11项发布统计，独立对照视图，用`view='published_comparison'`读取。不当作本地完整时序。
- `CURRENT_RELEASE.json`：固定当前批次；详细方法和限制见本批`DATA_NOTES.md`。

## 可用与缺项

测量保留实际时间、band、mag、magerr、catflags和来源段；MJD/HMJD分别保留，不混合band或相机段。旧185对象中未被新HATS覆盖的原有时间子集标为`API_V1_TIME_SUBSET`，不冒称完整DR24。无效值/星等>50/非正误差/缺时间/质量位32768屏蔽并保留原行。20点是可调整的工程加载条件，不是旧单星科学门槛。

流量为同band native ZTF单位：`F=10**[-0.4*(mag-22.5)]`，`σF=ln(10)/2.5*F*σmag`；不是Jy/μJy，不另加零点。P1/P2观测描述值已计算：IQR/中位数、1.4826MAD/中位数。正式物理P1/P2/P3及完整噪声协方差资格未证实，保留空值与原因；**不能宣称已获得可靠P3**。默认流量特征不含标签目录红移、周期或坐标。检测时序不包含所有未检出的上限；星系PSF测光不等于宿主积分总光。

旧ID/split沿用，旧test不得回流训练。新的165个5度网格整区封存；严格新测试还要求离旧对象≥1度且全部匹配field为旧集合之外，其余封存为quarantine。新测试实际时序：AGN 107 个有时序（r≥20点 99）；恒星形成星系 13 个有时序（r≥20点 13）；变星 383 个有时序（r≥20点 377）。默认加载器不读取测试，显式`include_test=True`才放行；未用旧38个错例选数据，未把旧测试称新测试。

剩余：未获时序对象仍为summary-only；旧对象的具体缺项为obj_0000746707（OID 499216100001466，NO_ROWS）。本批没有仅有标签但尚未进入快照的占位样本。网络局部失败和续传缓存保留。历史下载H仍UNKNOWN，本轮新字节单独记账；没有训练、下载整幅星图或修改服务器原文件。
