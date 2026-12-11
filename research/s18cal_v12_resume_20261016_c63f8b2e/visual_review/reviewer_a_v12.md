# Source18 v1.2 独立多模态审查 A

2026-10-16。实际用 view_image 原始细节查看了新下载的 3 张拼图，覆盖 var 0–20 全部 21 窗。没有沿用旧画廊结论，也未读另一审查员结论。

本次能给出的支持是“候选标记附近存在可辨的集中图像特征”。它不是数值关联、同一物理对象、无混叠、真实变光或科学标签的认证。

## 总述

- 仅支持局部外观的窗：var 1–12、16、19，共 14 窗。
- 保留不确定：var 13、14、15、17、18、20，共 6 窗。这些窗的 local_feature_consistent=null，表示视觉证据不足，不是通过或错配判决。
- var 0 不支持：没有青色候选标记，种子圈邻近底部大块无图区，圈内未见安全对应的独立紧致信号。
- var 14、15、18 也有底部无图区，但未直接切过中心圈。需要原有工程证据解释边界；此次未做测量。
- var 1 可见较宽的集中斑；不因其较宽或跨窗亮度不同而判错配。可辨窗没有明显的贴身分离双峰，仍不能证明无混叠。

## 逐窗记录

### var 0

- 中央信号：no_secure_corresponding_compact_signal。虚线圈内主要是起伏纹理，圈中下方可见不规则浅块，但没有可稳妥区分的、与可靠目标标记对应的紧致信号；本窗未绘青色候选十字。
- 邻源风险：uncertain_due_to_no_secure_central_signal。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：high_visible_boundary_near_seed。底部大面积蓝色无图区的斜/台阶上沿紧接虚线圈下侧；这会妨碍种子附近外观解释。
- local_feature_consistent=false；not_supported_by_this_stamp；目视把握：medium。

### var 1

- 中央信号：visible_compact_signal。青色十字附近有一团可见的集中浅色信号，较宽、边缘较缓，近似略竖长；仍能与周围更暗纹理区分。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。本窗画面内未见蓝色无图区或切过中央的直线边界。
- local_feature_consistent=true；supported_visual_only；目视把握：medium。

### var 2

- 中央信号：visible_compact_signal。参考窗青色十字附近有清楚的紧致亮斑，核心较亮，周围渐暗；可见轮廓略呈像素化的不规则椭圆。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。中央及周围未见无图填充边界。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 3

- 中央信号：visible_compact_signal。十字附近有较清楚的紧致亮斑，核心较集中、稍竖长；附近没有同样突出的贴身第二个峰。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见切入中央区域的无图边界。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 4

- 中央信号：visible_compact_signal。十字附近有略宽、偏柔和的集中亮斑；中心仍比紧邻背景明显，外沿不十分清晰。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见蓝色填充边界；背景颗粒与短纹较明显。
- local_feature_consistent=true；supported_visual_only；目视把握：medium。

### var 5

- 中央信号：visible_compact_signal。十字附近有很容易辨认的紧致亮斑，核心亮、略呈竖向像素块；周围较暗间隔可见。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。中央与画面边缘均未见明显填充截断。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 6

- 中央信号：visible_compact_signal。十字处有清楚的集中亮斑，近圆至略竖长，外围逐渐暗下；没有明显相贴的第二个紧致峰。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见明显无图边界。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 7

- 中央信号：visible_compact_signal。十字附近可见紧致、略竖长的浅色斑，核心与周围颗粒纹理有可辨差别。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见蓝色无图区；底部纹理较强，但未切断中心。
- local_feature_consistent=true；supported_visual_only；目视把握：medium。

### var 8

- 中央信号：visible_compact_signal。十字附近有小而集中的亮斑，轮廓近圆或略呈方块，外围有较暗区。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见无图填充边界。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 9

- 中央信号：visible_compact_signal。十字附近有清楚的紧致亮斑，近圆至稍竖长；附近细碎背景没有构成明显独立贴身亮峰。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见明显边界切入。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 10

- 中央信号：visible_compact_signal。十字附近有清楚集中亮斑，核心较亮，局部周围可见较暗间隔；圈旁零散浅纹不足以认作混叠源。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见无图填充边界。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 11

- 中央信号：visible_compact_signal。十字附近有集中、略竖长的亮斑，中心亮度在本图背景中易辨；外围略宽但没有可确定双峰。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见明显无图边界。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 12

- 中央信号：visible_compact_signal。十字附近有清楚的较小集中亮斑，核心与邻近暗背景能区分，像素轮廓略不规则。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见明显蓝色无图区或切过中心的边界。
- local_feature_consistent=true；supported_visual_only；目视把握：high。

### var 13

- 中央信号：weak_or_uncertain_signal。十字附近只有较弱的、略竖向浅色斑，轮廓不如参考窗独立；十字遮盖部分核心，难对微弱峰形作稳妥判断。
- 邻源风险：uncertain_due_to_weak_central_signal。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见无图边界；主要限制是局部弱信号与颗粒纹理。
- local_feature_consistent=null；uncertain_not_a_mismatch_verdict；目视把握：low。

### var 14

- 中央信号：weak_or_uncertain_signal。十字附近有浅色集中区，但偏弱且轮廓与周围短纹衔接，能够描述弱候选，尚不足以可靠辨认独立紧致核心。
- 邻源风险：uncertain_due_to_weak_central_signal。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：visible_boundary_farther_from_seed。底部有蓝色无图区及倾斜/阶梯上沿，距离虚线圈较远，未直接切过圈；不能由此排除测光区域的边缘效应。
- local_feature_consistent=null；uncertain_not_a_mismatch_verdict；目视把握：low。

### var 15

- 中央信号：weak_or_uncertain_signal。十字附近有弱浅斑或小范围变亮，但独立轮廓很不清楚；邻近短纹在视觉上可与其竞争。
- 邻源风险：uncertain_due_to_weak_central_signal。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：visible_boundary_at_bottom_edge。最底边有窄蓝色无图带，离种子圈较远；中央未被可见填充区截断。
- local_feature_consistent=null；uncertain_not_a_mismatch_verdict；目视把握：low。

### var 16

- 中央信号：visible_compact_signal。十字附近有可辨的紧致浅色斑，中央较集中，略呈竖长/像素化轮廓；比周围碎纹更连贯。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见蓝色填充边界切入图中。
- local_feature_consistent=true；supported_visual_only；目视把握：medium。

### var 17

- 中央信号：weak_or_uncertain_signal。十字附近仅有很浅、与背景起伏相近的小块，难以可靠辨认独立紧致亮斑；不能把十字本身当作信号。
- 邻源风险：uncertain_due_to_weak_central_signal。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见明显蓝色填充边界；主要问题为圈内信号可读性。
- local_feature_consistent=null；uncertain_not_a_mismatch_verdict；目视把握：low。

### var 18

- 中央信号：weak_or_uncertain_signal。圈内及十字附近有浅色、较散的局部团块，核心不清楚，似有不规则横向扩展，但不足以区分源形态与背景纹理。
- 邻源风险：uncertain_due_to_weak_central_signal。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：visible_boundary_farther_from_seed。底部蓝色无图区有斜/台阶上沿，与种子圈有明显间隔，未直接切过中央。
- local_feature_consistent=null；uncertain_not_a_mismatch_verdict；目视把握：low。

### var 19

- 中央信号：visible_compact_signal。十字附近有相对集中、近圆至稍竖长的浅色斑，虽然不很亮，仍能在周围颗粒背景中辨出局部核心。
- 邻源风险：no_obvious_resolved_close_neighbor。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见蓝色无图区；图中其它微弱团块没有形成可明确确认的贴身第二峰。
- local_feature_consistent=true；supported_visual_only；目视把握：medium。

### var 20

- 中央信号：weak_or_uncertain_signal。十字附近有弱浅色团块，局部轮廓略散且受条纹起伏干扰；可以记录候选外观，但不足以支持稳定独立核心的判断。
- 邻源风险：uncertain_due_to_weak_central_signal。仅凭当前灰度小图检查明显邻近亮斑；未证明没有更暗、未分辨或圈外影响源。
- 边界：no_boundary_visible_in_stamp。未见蓝色无图填充；下部纹理增强，中央本身未被直线边界截断。
- local_feature_consistent=null；uncertain_not_a_mismatch_verdict；目视把握：low。

## 审查边界

- 虚线圈和青色十字均视为输入图的标记；未重新测量或验证其WCS和数值阈值。
- 没有图像配准、闪烁、科学测量、SNR/FWHM估计或bootstrap。
- 不从跨窗亮度或形状差异推断错配、变量、AGN或恒星类别。
- 图上距离/候选标题来自输入，未作为本次重新验证的结果。
- var1最差seeing来自任务说明，本次仅报告其较宽外观，不重新测量seeing。
- 未使用服务器、浏览器或新增下载；未修改科学规则与状态。

每窗均记录 scientific_status=UNCHANGED_NOT_ASSESSED_BY_VISUAL_REVIEW；未写入人工确认结果。

## 实际查看的文件

- D:/Arron_DOC/Desktop/Coding/大创模型/research/s18cal_v12_resume_20261016_c63f8b2e/visual_review/TARGET_STAMP_REVIEW_0.png
- D:/Arron_DOC/Desktop/Coding/大创模型/research/s18cal_v12_resume_20261016_c63f8b2e/visual_review/TARGET_STAMP_REVIEW_1.png
- D:/Arron_DOC/Desktop/Coding/大创模型/research/s18cal_v12_resume_20261016_c63f8b2e/visual_review/TARGET_STAMP_REVIEW_2.png

补充：var13在十字附近有略竖向的弱浅斑，var18有较散、不规则浅团；二者能描述局部候选外观，但核心轮廓不足以稳妥独立辨认，所以均保留null，不支持据此次目视直接启动依赖视觉通过的后续步骤。

