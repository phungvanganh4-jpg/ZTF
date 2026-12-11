**dataset_v2 三分类基线结果｜2026-10-17**

**扩充数据没有改善本轮旧测试表现。** 在与 v1 完全相同的 498 个测试对象上，①全部发布统计的 macro-F1 从 v1 的 **92.40% 降到 87.61%（−4.79 个百分点）**。这是固定参数下的实际结果，不能据此把变化全部归因于数据数量；v1/v2 的验证对象不同，验证分数也不能直接作为扩充效果比较。v1 模型保持原样。

**P1/P2 单独有一定分类能力，但明显弱于 11 项统计。** 在完全相同的对象及划分上，②P1/P2 与③统计对照的 macro-F1 分别为：验证 **60.41% / 91.70%**，旧测试 **58.47% / 90.73%**，新天区 **22.17% / 47.76%**。②验证结果高于训练多数类基线的 18.11%，但新天区中 377 个 VARIABLE 有 279 个被错判为星系。这里的 P1/P2 是 `p1_observed/p2_observed` 观测描述量，不能视为已具备物理资格的 P1/P2；P3 未使用、未填零。

**新天区表现明显下降，不能据此宣称可靠泛化。** ①在 782 个新天区对象上的 macro-F1 为 **62.23%**。其中星系仅 13 个（识别出 11 个），却有 67 个其他类别被预测成星系，星系 precision 只有 **14.10%**。②③的新天区对象只有 489 个，与①不同，不能横向把 62.23% 与 47.76% 当成同对象提升；各组新天区星系均只有 13 个，类别也很不均衡。

所有组均由验证集选出 **HistGradientBoosting（HGB）**；表内指标均为百分比。对象数是实际进入模型的数量。

| 组别 | 训练 | 验证 | 旧测试 | 新天区 | 验证 LR / HGB macro-F1 | 旧测试 macro-F1 | 新天区 macro-F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| ① 全部 11 项发布统计 `all_published` | 50,848 | 5,698 | 498 | 782 | 79.83 / **85.39** | 87.61 | 62.23 |
| ② 配对 P1/P2 `paired_p1p2` | 4,546 | 563 | 497 | 489 | 59.97 / **60.41** | 58.47 | 22.17 |
| ③ 配对 11 项统计 `paired_published` | 4,546 | 563 | 497 | 489 | 88.34 / **91.70** | 90.73 | 47.76 |

星系指 `STAR_FORMING_GALAXY`；下表为所选 HGB 的各类召回率。完整验证/测试指标见 [metrics_summary.csv](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/metrics_summary.csv)。混淆矩阵 CSV 的行是真实类别、列是预测类别，顺序为 AGN、STAR_FORMING_GALAXY、VARIABLE。

| 组别 / 测试集 | AGN recall | 星系 recall | VARIABLE recall | balanced accuracy | 混淆矩阵 |
|---|---:|---:|---:|---:|---|
| ① 旧测试 | 90.36 | 83.63 | 88.82 | 87.60 | [CSV](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/all_published/test/selected_confusion_matrix.csv) |
| ① 新天区 | 75.49 | 84.62 | 86.21 | 82.10 | [CSV](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/all_published/test_new_sky/selected_confusion_matrix.csv) |
| ② 旧测试 | 39.16 | 84.21 | 55.00 | 59.46 | [CSV](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/paired_p1p2/test/selected_confusion_matrix.csv) |
| ② 新天区 | 32.32 | 92.31 | 14.06 | 46.23 | [CSV](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/paired_p1p2/test_new_sky/selected_confusion_matrix.csv) |
| ③ 旧测试 | 92.77 | 91.81 | 87.50 | 90.69 | [CSV](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/paired_published/test/selected_confusion_matrix.csv) |
| ③ 新天区 | 72.73 | 76.92 | 55.17 | 68.27 | [CSV](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/paired_published/test_new_sky/selected_confusion_matrix.csv) |

使用 `dataset_v2/releases/batch_0003_final` 的既有划分和 r 波段特征。11 项为 `pub_meanmag, pub_medianmag, pub_magrms, pub_medianabsdev, pub_medmagerr, pub_chisq, pub_minmag, pub_maxmag, pub_skewness, pub_vonneumannratio, pub_mag_range`。②③要求真实 r 时序至少 20 点且两类特征同时存在；训练集 6,161 个时序对象中 1,615 个缺少 r 发布统计，因此公平对照共同使用 4,546 个对象。ID、目录来源、标签及其他非白名单字段不入模。

沿用 v1 固定参数：LR 为 `C=1, lbfgs, max_iter=500`；HGB 为 `learning_rate=0.1, max_iter=100, max_leaf_nodes=15, min_samples_leaf=20, early_stopping=False`，随机种子均为 `20261015`。train 与 validation 显式分开，标签通过 `object_id` 对齐 `X.index`；中位数填补及 LR 标准化仅拟合 train。未重新清洗、改标签或划分，未调参；验证选定后未合并验证集重训，每组模型对两个测试集各评估一次。v1 对比复用已有预测，②③对应的 497 个旧测试对象上 v1 为 92.38%，③低 1.66 个百分点。

交付根目录：[training_v2](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2)。可直接加载的完整模型（含预处理）：[①](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/all_published/selected_model.joblib)、[②](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/paired_p1p2/selected_model.joblib)、[③](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/paired_published/selected_model.joblib)。各组同目录保存独立预处理 `selected_preprocessor.joblib`、特征清单 `feature_list.json` 和两种基线模型；各 `validation/test/test_new_sky` 子目录保存分类指标、预测及实际误分类样例 `*_misclassified_examples.csv`。[预测脚本](D:/Arron_DOC/Desktop/Coding/大创模型/training_v2/predict.py) 支持用 `--group` 选择三组。三组各用 12 行验证集输入完成一次模型加载及脚本预测检查，与原预测的最大概率差均为 0。进入 `training_v2` 后可运行：

```powershell
..\training_baselines_20261017\.venv\Scripts\python.exe .\predict.py --group all_published --input .\all_published\prediction_example_input.csv --output .\all_published\prediction_example_output.csv
```
