# ZTF 研究勘察报告

记录日期：2026-10-14 UTC。范围：本地只读勘察、既有材料核验、准备一次性 Astra Pro 科学路线任务。未作最终科学路线决策。

## 当前结论

本机命令通道已恢复。用户确认正常使用的 Chrome 已打开并已登录；本任务目前仍无法看到其实时页面。失败来自自动化运行时，不是用户 Chrome 或服务器故障。服务器现场数据与 Pro 选择器尚未核实。所有服务器原文件保持只读，未创建目录、清洗、下载服务器数据、启动作业或训练。

## 本地勘察

| 项目 | 实测结果 |
| --- | --- |
| 固定目录 | D:\Arron_DOC\Desktop\Coding\大创模型 |
| 原有内容 | .venv；research/document_extracts/model_exploration.txt |
| Git | git status 返回不是 Git 仓库；未初始化、重置或覆盖 |
| 项目规则 | 项目及祖先未发现 AGENTS.md；项目无 .agents/skills |
| GPU | RTX 5070；12227 MiB 显存；初次观测占用 2096 MiB；驱动 591.86 |
| RAM | 总计 68421775360 bytes / 63.72 GiB；观测时可用 52369358848 bytes / 48.77 GiB |
| CPU | 32 个逻辑处理器；未核实营销型号 |
| D盘 | 总计 1463527927808 bytes；观测时可用 547714027520 bytes / 547.7 GB |
| C盘 | 总计 535742640128 bytes；观测时可用 156942352384 bytes |
| 磁盘介质 | 尚未独立核实是否为 SSD，不从逻辑分区推断物理型号 |
| 系统/Python | Windows 11；Python 3.13.13 |
| 项目 .venv | 不继承系统包；所查 pip、numpy、pandas、scipy、sklearn、astropy、torch 等未检测到 |
| Conda基础环境 | pip26.0.1、numpy2.3.5、pandas3.0.3、scipy1.18.0、astropy8.0.1、matplotlib3.10.9 |
| 未检测到的基础环境包 | scikit-learn、torch、pyarrow、xgboost、lightgbm、catboost、Jupyter |

资源读数为本轮早期快照，正式下载/运行前应再测。CIM 查询被阻，RAM 和磁盘改由只读 GlobalMemoryStatusEx、DriveInfo 核实。没有安装软件或改动系统/安全设置；没有验证 PyTorch/CUDA 兼容性。

原摘录 SHA-256：f8a190a5c8710d072daea6f039d2db0c49d70a1a49432eab3279db9786a0a3a5。恢复后再次核验不变。

## 现有 Chrome 接入结果

Chrome 程序存在，版本 155.0.8059.40。沙箱 Get-Process 未列出 chrome，只反映本执行环境的进程可见性，不能推翻用户已打开 Chrome 的事实。

最初 CUA 初始化两次失败。恢复后专门调用了文档支持的现有标签接口：

    cua.getTab({url: "REDACTED_PRIVATE_PORTAL_URL"}, {browser: "chrome"})

没有调用 createBrowserTab、IAB、新浏览器、Chrome 启动命令或调试端口。工具在标签绑定前仍报：

    node_repl kernel exited unexpectedly
    MXC launcher: cannot locate required Windows platform directory: HRESULT 0x80070003

不能由此推断 Chrome 扩展缺失或服务器访问失败；没有取得当前页面、登录、扩展状态或网站权限。

当前 CUA 明确 Native computer APIs disabled，当前工具清单没有独立 node_repl；Computer Use 技能要求的 @oai/sky 原生桌面入口因而不可调用。没有通过 shell 自制截图、鼠标控制或浏览器协议绕行。

官方已核实的最小检查路径：桌面端 Settings → Computer Use → Google Chrome，已连接状态应显示 Manage；使用安装扩展的同一 Chrome profile，在任务里 @ 选取 Chrome 或具体已打开标签。若界面显示 Install，再按该官方入口查看安装流程，不自行猜测扩展地址。当前尚无证据需要安装、重新登录或更改网站权限。

来源：[Browser extension](https://learn.chatgpt.com/docs/chrome-extension)；[Browser](https://learn.chatgpt.com/docs/browser)；[Computer Use](https://learn.chatgpt.com/docs/computer-use)。这是已查证的产品说明，不是本机 UI 状态。

## 服务器证据等级

已实际查看物化截图 image(20261014-050633).png 的像素：VEGA 文件管理页位于指定 URL；可见 CCD1–CCD16、egs47、egs47_all_ccd、egs47_all_results、ep、miniconda3。仅记录截图中已有名称，未探查无关目录。

截图有“在终端中打开”“新目录”等入口；权限列显示 rwxrwxr-x。但当前用户/组身份不明，不证明实际可写；终端入口不证明 notebook、作业系统或可用算力。大小列未给出目录体积，修改日期不是观测时间窗。

当前仍未知：实时目录内容、文件数量/体积、g/r等波段、JD/MJD时间窗、可用标签文件、实际终端/notebook/scheduler、CPU/RAM/墙钟/磁盘配额及空闲空间。

文档附录描述 ccd2/ccd6 下 g/r FITS 星表、time/auto_group.csv（start_jd/end_jd）、已知源/AGN.xlsx、SF.xlsx、变星.xlsx，以及特征提取/features_final.csv。这些仅是文档约定，不能认定在线存在，大小写也须现场核查。

拟用新目录：REDACTED_LOCAL_PATH/ztf_astra_work_20261014_<unique_runid>/。尚未创建、未确认不存在或可写。仅在以后父任务按 Pro 决策下达后，在独立新目录清洗；源文件始终只读。

## 材料与研究风险

四份 Library 原材料均本机物化，合计 3348589 bytes；大小/SHA-256 记录见 materials 下 manifests。两张截图均实际查看。后期 DOCX 已用标准库解析 document.xml，正文见 model_exploration_docx_verified.txt，与原摘录去空白后完全一致。早期 DOC 为 OLE 二进制文件，已下载校验，本轮未重新解析全文。

传输首次遇沙箱 WinError10013，经标准权限流程使用原授权签名链接完成；早期 DOC 一次 WinError10054 后同一链接重试成功。没有使用替代下载接口。返回的 POSIX xattrs 不适用 Windows，原始版本信息保留在 manifest，未声称已应用 xattrs。

已核验后期文档报告：538源，AGN96（CCD2=73、CCD6=23）、SF277、Variable165，Top15 HistGBDT，多种子5折OOF。早期150训练/75测试、19特征、四分类LR+RF软投票来自父任务摘要及后期报告；不是本轮复现。

待 Pro 审核：目录来源与 CCD 混杂；选择与评价复用OOF；预测纯度与真类召回混淆；特征名不等于物理定义。附录 tau_err=tau_est/3、sigma_drw=std(flux)。clean_cache 含 os.remove 和 shutil.rmtree，不能直接在原服务器目录运行。上述为文档代码事实，未据此断言线上实现。

## 模型与预算边界

实际本轮 model_id、推理强度及 Pro 模式没有可信回显，不能宣称已使用 Astra Pro。工具元数据可见 gpt-6-astra，但没有明确 Astra Pro 模式入口。官方 [Models](https://learn.chatgpt.com/docs/models) 支持模型与推理强度选择；该页未出现确切 Astra Pro 字符串。Max/Ultra 不作为 Pro 等价证明。未向 Pro 发送测试或正式消息，未静默换模型。

训练必须在本机由 Codex Astra 执行，仅小模型；服务器禁止训练。服务器清洗输出累计下载不超过50 GB，保守按50,000,000,000 bytes记账；分块不能突破累计上限。实际累计服务器数据下载为0。下载前必须核算实际输出总量、累计已传输量及解压/临时/缓存/训练输出空间；超限先报告筛选、分块或特征导出方案。少量Sol6.1辅助标注需区别证据标签和模型建议，不将LLM预测当真值。

剩余阻碍：浏览器接入运行时；实时服务器只读清单与清洗执行配额；明确 Astra Pro 入口。最终路线由 Pro 决策，后续实施由父任务下达。

## 新训练代码补充（2026-10-14）

用户上传训练.py（Library libfile_f343a113506481918745dd4aa5215a7d，29182 bytes）。已通过授权只读内容接口读完751行，对读取文本AST解析通过；未执行、未训练。官方物化助手在Windows来源标记步骤报os.setxattr不存在，inputs/training_code_20261014/训练.py实际不存在；未修改助手或改用原始URL绕行。详见TRAINING_CODE_REVIEW.md。

已确认：脚本从特征CSV训练HistGBDT，无旧模型加载；OOF和学习曲线均先全量拟合中位数填补器再切分；不含校准/拒识/OOD；stratified不是真正跨CCD测试；OOF平均五种子而部署单个seed42；训练集上计算置换重要性。固定输出文件可能覆盖同名成果；本训练脚本未见文档特征提取附录的删除缓存操作。

本轮重新核对实际工具后，仍无原生桌面屏幕/鼠标/键盘或独立node_repl接口，未重试已失败MXC路径，未操作Chrome，不把尚未确认的@VEGA消息当成标签分享成功。用户无需留守进行普通代码审查。旧报告、Pro草案、证据和账本均已备份到versions/before_training_code_20261014T0606Z/。
