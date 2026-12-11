# 已有证据及其边界

编制日期 2026-10-15。本文根据包内三份原报告及已有规划整理。三份原报告已完整读取，evidence 中保留原字节副本。编制者没有在本次打包中重新连接服务器、检查原 FITS、运行清洗或训练；“通过”均指报告所述通过，不代表本次独立复验。

## 用户约束

本机 D:\Arron_DOC\Desktop\Coding\大创模型；RTX5070，SSD 用户称 2TB。实际显存、内存和剩余磁盘应运行前核对，不把历史空闲量当当前值。服务器清洗，本机 Codex Astra 训练。Chat Astra Pro 已完成路线规划，不需再消耗一次规划调用；小规模辅助标注若另行安排可用 Sol6.1，但建议标签不能冒充人工真值。

服务器不是用户自有：既有文件不改不删；新建隔离目录。本轮基础 Linux 无预览功能可依赖。经用户确认，训练范围可以超出 CCD2/6。旧报告中“不得扩大”的停止点针对旧一轮，本任务允许的扩展仅为 01_TASK 的有界审计，不等于批准全量处理。

## 三份报告

1. ZTF_任务总报告_2026-10-14_724a8f57.txt：目录勘查。CCD2/6 各看到 64 个 FITS（32 .cat 和 32 其他），合计 128；只有代表性记录，不是完整文件库存。用户工作会话通过已登录的应用内浏览器访问成功。根目录出现 egs47_all_ccd、egs47_all_results 等名称，但其内容当时未审计。
2. ZTF_CCD2_CCD6_FITS头信息与表结构检查报告_2026-10-14.txt：只读头探查。目录 REDACTED_LOCAL_PATH/ztf_probe_20261014_bMfkNnNf。报告 Python3.6.8、Astropy4.1、NumPy1.19.5，已有 timeout/prlimit；不是本次新检查。
3. 试点完成报告.txt：北京时间 2026-10-15 完成，目录日期沿用 20261014。目录 REDACTED_LOCAL_PATH/ztf_thinpilot_20261014_7kXFFpYm。两表各取前 1000 行，无筛选、校准、交叉匹配或训练，状态 SEMANTICS_PENDING / UNLABELED。

## 试点文件和结构

- REDACTED_LOCAL_PATH/CCD2/ccd2_g_coadd_var_0_ztf_coadd_WEIGHTED.cat.fits，288,936,000 字节，HDU1 OBJECTS，56,166 行。
- REDACTED_LOCAL_PATH/CCD6/ccd6_g_coadd_var_0_ztf_coadd_WEIGHTED.cat.fits，277,568,640 字节，HDU1 OBJECTS，53,956 行。
- 两表均 39 原列，行宽 5144 字节。VIGNET 是 35×35 float32，即 4900 字节/行；逻辑上占 95.26%，不能因此宣称物理 I/O 减少 95%。
- 非 VIGNET 数值保留，MAG_APER/MAGERR_APER 各展开索引0..5，最终48数值列+5来源/状态列。record_id 是测量身份，不是跨文件天体身份。
- ccd2_thin.csv：1000行，1,022,431字节；ccd6_thin.csv：1000行，1,032,777字节。报告各自约0.88/0.95秒、峰值RSS约46.3MiB，不能外推全量运行时长。
- 报告称64行块、单进程单线程、1GiB地址空间和60秒CPU/墙钟硬限；不索引VIGNET、不复制整条记录。两次read_bytes=0可能来自缓存，不表示没有物理读取。

## 科学质量尚未解决

两份前缀样本的数值NaN/Inf均0，但可能有语义缺失。CCD2/6的PSF flux与error同时为0、PSF mag与error为99的字段计数分别447/364；极大SNR各2/3；负AUTO流量各11/2。逐字段计数不能相加当异常行数，前缀比例不能视作总体比例。全部原样保留。

FLAGS/FLAGS_WEIGHT已统计原值和置位次数，但位含义未确认；不能按大小阈值随意筛选。ERRTHETAWIN_IMAGE是角度，负值不是负测量误差的直接证据。CLASS_STAR不是AGN/SF/Var真值。

workspace_ccdid-2/auto_group.csv 与 workspace_ccdid-6/auto_group.csv各16窗口，源码使用obsjd和枚举var_idx，支持预期编号但未连通指定根目录文件生成链。窗口首行分别为：
- CCD2：2458198.8699769，2458234.8053935，240，571
- CCD6：2458198.8699769，2458233.8031019，241，606
列名start_jd,end_jd,num_g,num_r；时标、精确曝光成员与实际合并数未知。

源码零点公式为 median(参考星等−原测量星等)，但目标副本是否已应用、参考系统/版本和颜色项未知。源码批参数WEIGHTED与默认swarp.conf的MEDIAN不同。默认PHOT_APERTURES是2,4,6,8,10,12像素直径，不能自动认定目标表实际采用。相关.head有ICRS、EQUINOX2000和TPV，完整关联及观测历元未知。以上都只能作为待连通证据，不能直接做校准/时序/天体合并。

## 已有成果及账本

上一轮服务器产物65文件，合计2,573,646字节；其中manifest收录63文件。报告称大小和SHA256均核对通过。原始FITS只核对stat，没有全文件哈希。

报告中SHA256：
- ccd2_thin.csv：fa4c64c67a8e1fecd5fc3efaf3bb8283b74c0126709a3ba0b7f0fab85f5f835f
- ccd6_thin.csv：deb34b928812ca42155eda43a643853096b7953b8cea947544ec094cd50bf0b1
- manifest.json：c30c382417fb73d19910374d845b9a65752101bd5104726a27db38f0b36dc9ce

上一轮文件下载0，全球历史累计UNKNOWN。服务器完整CSV/字典/证据未下载；本地只有自编材料、报告及终端截图。不得把本轮0继承成历史0。总下载预算50,000,000,000字节，未来还包括失败和重传的实际文件字节。

## 规划中要保留的区别

旧538例模型结果是历史研究报告，未在本轮复现。已有标签或特征表若找到，应先核验来源、重复天体、旧开发使用情况，不能直接宣布独立测试。模型训练、校准与AGN保护阈值均不是这一轮任务。最终测试只能在规则及模型冻结后解封一次；开发用另一个集合。没有可靠真值时只允许未标注准备/候选检索规格，不制造分类性能。
