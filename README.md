# ZTF 时域分类与测光研究

本仓库归档 Zwicky Transient Facility（ZTF）光变数据、三分类模型与 18 号源测光研究。分类任务覆盖活动星系核、恒星形成星系和变星。

| 成果 | 入口 |
| --- | --- |
| 研究结论和分类指标 | [研究摘要](RESEARCH_SUMMARY.md) · [指标 CSV](classification_metrics.csv) |
| v1 逐对象数据、特征和时序 | [数据说明](dataset_v1/FEATURES_AND_LIMITS.md) |
| v1 训练代码、模型和逐对象预测 | [训练报告](training_baselines_20261017/RESULT.md) |
| v2 逐对象数据和 Parquet 时序 | [数据发布页](https://github.com/phungvanganh4-jpg/ZTF/releases/tag/dataset-v2-20261017) · [数据交接](dataset_v2/TRAINING_HANDOFF.md) |
| v2 训练代码、模型和逐对象预测 | [训练报告](training_v2/RESULT.md) |
| v2 训练集和验证集诊断 | [诊断报告](diagnosis_v2_trainval_20261017/DIAGNOSIS.md) |
| 18 号源测光及早期实验 | [v1.2 测光交付](research/s18cal_v12_resume_20261016_c63f8b2e/delivery/) · [v1.3 方法](research/s18method_v13_20261017_a4829d61/00_README.md) · [研究目录](research/) |

## 读取数据

v1 主表、固定划分、已下载的部分实际时序和补充测光在 `dataset_v1/`。v2 的数据发布页提供最终快照、前两批冻结数据和 SHA-256 校验文件。将最终快照解压到仓库根目录，保持 `dataset_v2/releases/batch_0003_final/` 目录结构。历史包可选解压到同一位置，供核查早期批次。

v2 的本地加载入口是 `dataset_v2/loader.py`。例如在仓库根目录运行 `python -c "from dataset_v2.loader import load_objects; print(load_objects(split='train').shape)"`。读取 Parquet 时序还需安装 `pyarrow`。

## 运行模型

两个训练目录都提供已冻结的模型、预处理器、输入字段清单、样例和预测脚本。模型使用 scikit-learn 1.7.2。版本记录在 [训练依赖](training_baselines_20261017/requirements.txt)。例如在仓库根目录运行：

```text
python training_baselines_20261017/predict.py --input training_baselines_20261017/prediction_example_input.csv --output prediction-v1.csv
python training_v2/predict.py --group all_published --input training_v2/all_published/prediction_example_input.csv --output prediction-v2.csv
```

发布包保留项目生成的表、模型和复现代码。下载缓存、第三方原始目录副本、虚拟环境和工作数据库留在本地。依赖私有服务器的历史脚本可能需要配置本地路径。
