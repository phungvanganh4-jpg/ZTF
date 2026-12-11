# 分类基线结果 · 2026-10-17

**已选 HistGradientBoosting（HGB）**：测试 macro-F1 **92.40%**、balanced accuracy（BA）**92.37%**，460/498 个预测正确。比始终预测训练多数类 STAR_FORMING_GALAXY 的基线分别提高 **75.36、59.04 个百分点**。

沿用 `dataset_v1` 的 **4,980 对象及原划分 3,984/498/498（训练/验证/测试）**，未重新清洗、改标签或划分。数据是 IRSA DR24 r 波段发布光变汇总，并非4,980条完整时序。仅用11项白名单：`pub_r_` 前缀加 `meanmag, medianmag, magrms, medianabsdev, medmagerr, chisq, minmag, maxmag, skewness, vonneumannratio, mag_range`；[特征清单](<D:/Arron_DOC/Desktop/Coding/大创模型/training_baselines_20261017/feature_list.json>)含定义。ID、标签/目录来源、位置、观测计数、目录周期/谱线及停用特征均不作输入。

复用原加载器与 `baseline_v2.py` 模型工厂：LR C=1、最多500次迭代；HGB 100轮、最多15叶节点、学习率0.1。中位数填补仅在训练集拟合，LR另加训练集标准化；本批11列无缺失。CPU 4线程，无参数搜索。按验证 macro-F1、再按BA选型，未合并验证集重拟合；**冻结模型后仅评估一次测试集，未再调参**。

| 模型 / 数据集 | macro-F1 | BA |
|---|---:|---:|
| 多数类 / 验证、测试 | 17.04% | 33.33% |
| 逻辑回归（LR）/ 验证 | 90.25% | 90.25% |
| HGB / 验证 | **92.13%** | **92.12%** |
| 选定 HGB / 测试 | **92.40%** | **92.37%** |

每类 **precision / recall（%）**；下表以 G 缩写 STAR_FORMING_GALAXY，V 缩写 VARIABLE：

| 类别 | LR 验证 | HGB 验证 | HGB 测试 |
|---|---:|---:|---:|
| AGN | 90.29 / 95.18 | 92.81 / 93.37 | 95.03 / 92.17 |
| G | 87.91 / 93.57 | 91.48 / 94.15 | 89.77 / 92.40 |
| V | 93.62 / 81.99 | 92.26 / 88.82 | 92.55 / 92.55 |

混淆矩阵均为**行真值、列预测，顺序 [AGN, G, V]**：LR 验证 `[[158,4,4],[6,160,5],[11,18,132]]`；HGB 验证 `[[155,4,7],[5,161,5],[7,11,143]]`；HGB 测试 `[[153,12,1],[2,158,11],[6,6,149]]`。

**主要错误：**测试38例中，AGN→G 12例、G→V 11例，占60.5%。真实错例 `obj_0000516465`：AGN→G，预测概率0.9730；`obj_0000891949`：G→V，0.9890。高预测概率仍可能误判，物理原因未经逐源确认。

**文件与使用：**目录 `D:\Arron_DOC\Desktop\Coding\大创模型\training_baselines_20261017`。[selected_model.joblib](<D:/Arron_DOC/Desktop/Coding/大创模型/training_baselines_20261017/selected_model.joblib>)可由 `joblib.load` 加载，**已包含预处理**；另有 `selected_preprocessor.joblib`、`selected_estimator.joblib`、两个基线模型、[predict.py](<D:/Arron_DOC/Desktop/Coding/大创模型/training_baselines_20261017/predict.py>)。scikit-learn **1.7.2**，依赖版本见 `requirements.txt`。在该目录运行：

```powershell
.\.venv\Scripts\python.exe .\predict.py --input .\prediction_example_input.csv --output .\prediction_example_output.csv
```

完整指标：`validation_metrics.json`、`test_metrics.json`；[真实测试错例](<D:/Arron_DOC/Desktop/Coding/大创模型/training_baselines_20261017/test/selected_misclassified.csv>)含ID、真值、预测、概率和11项输入。各模型预测、错例及混淆矩阵见 `validation/`、`test/`。已核验模型重载、CLI及训练集预处理统计一致，证据见 `verification.json`，未再次访问测试集。ZIP不含本机虚拟环境，异机需先安装 `requirements.txt`。

**适用边界**：这是低 z QSO、BPT=1 星系、RR Lyrae 样本的**分布内、对象独立持出**结果；424 个 fields 跨数据划分出现，未证明新天区泛化，也未覆盖全部 AGN 或变星子型。
