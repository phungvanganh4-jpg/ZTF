已有多天区测量补充：真实目录匹配结果，不并入本轮公共 ZTF 光变训练表

本补充包含 6,742 个经过标签目录坐标分组去重的真实对象：
AGN 5,669；恒星形成星系 951；变星 122。
它们对应 9,235 条原有 coadd 星表记录；八种测光方法展开为 73,880 行，不是这些数量的独立天体或真实观测时刻。

从 objects_labels.csv.gz 开始：一行一个 catalog_spatial_group_id，含标签来源目录、原文件、原行号、原源ID、判类规则及全部 alias。
MATCHED_RAW.csv.gz：一行一对象在一张已有星表中的真实匹配；原测量、坐标、FLAGS和零点列保留。
MATCHED_MEASUREMENTS.csv.gz：按 AUTO、PSF、APER_0..5 展开，保留无效原值和逐方法原因。
MATCH_SUMMARY.json：服务器真实运行、逐文件匹配与资源记录。
OBJECT_LABEL_SUMMARY.json：本地标签连接后真实对象数。

关联采用1角秒双向唯一近邻，次近邻在1角秒内则排除，同目录空间分组只有一个对象。CCD编号仅为仪器标识，不能解释为独立天区。
MAG>50（包括99）及非有限值/无效误差逐方法屏蔽；负流量仍保留；FLAGS逐bit记录，不按数值大小筛；CLASS_STAR从未作为标签。

限制：这些是已有叠加图的星表测量，真实时间仍为 TIME_UNKNOWN，零点是否已应用未证实，故没有自动加 zero_mag，没有跨窗口相对校准认证。
这批对象可用于后续有明确语义的静态数据准备或复核，不能按真实时间光变用于本轮训练，不能把文件名var序号当MJD。
本轮根目录的 objects/measurements/features/splits 仅使用另行取得的真实公共ZTF测光；本补充未混入根光变特征，也没有启动训练。
后续若合并其他来源，请以 catalog_object_rowids / catalog_spatial_group_id 继续连接对象身份，不能按coadd行随机划分训练、验证、测试。
