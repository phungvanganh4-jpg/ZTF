打开 TRAINING_HANDOFF.md。这是本轮唯一训练交接入口。

默认输入：objects.csv + features.csv + features_schema.json + splits.csv。
4980个真实独立天体的IRSA DR24发布光变统计，三类各超过1000；不是4980条完整逐次光变。
只使用schema内11列白名单。load_dataset.py可直接加载训练/验证集，不训练模型。

measurements.csv.gz / lightcurve_subset/ 是实际下载的逐次测量子集。
published_summary_observables.csv.gz 是发布统计原值和逐项屏蔽信息，不能冒充逐次观测。
supplemental_existing_coadds/ 是已有服务器星表匹配结果，时间/零点未确认，不进入默认训练。
all_view_splits.csv 是跨上述视图的身份划分登记，补充数据不得重新独立随机划分。

provenance/保存来源、匹配和资源证据。scripts/保存本轮相关处理代码。
work/是本机可复算工作缓存，不需要交给训练对话，不放入交付ZIP。
本轮未训练，未下载整幅星图，未使用旧538样本或18号源实验。
