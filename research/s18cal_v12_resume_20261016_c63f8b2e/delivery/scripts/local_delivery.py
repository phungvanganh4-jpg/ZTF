from pathlib import Path
import json,csv,shutil,sys,collections
P=Path(sys.argv[1]);work=P.parent
rows=json.loads((P/'SOURCE18_CALIBRATED.json').read_text(encoding='utf-8'))
metrics=json.loads((P/'WINDOW_CALIBRATION.json').read_text(encoding='utf-8'))
r=json.loads((P/'RESULT.json').read_text(encoding='utf-8'))
review=json.loads((work/'VISUAL_REVIEW_PARALLEL.json').read_text(encoding='utf-8'))
ledger=json.loads((P/'RESOURCE_LEDGER.json').read_text(encoding='utf-8'))
failed=collections.defaultdict(list)
for m in metrics:
    if m['window_var']!=2:
        for why in m['failure_reasons']:failed[why].append(m['window_var'])
lines=['# 18号源全部21窗口结果 — S18-CAL-v1.2',
f"最终提取完成 **{r['final_extractions_completed']}/21窗**（复用var0、1、2、4，新完成{r['new_final_extractions']}窗；var3按授权仅重试一次）。固定100颗零点候选、20颗检查源及三组身份，未补星或改组。",
f"**非参考窗数值校准通过 {r['calibration_pass_nonreference']}/20；参考var2只固定单位，不计成功。** 得到严格数值关联原始目标值{r['new_target_measurements']}个，另保存候选关联未决值{r['candidate_only_raw_values']}个；数值关联、外观支持及测量质量同时满足{r['target_raw_quality_pass']}个。科学可用值 **{r['scientifically_usable_values']}个**。",
f"下载359,076字节的三张真实PNG后，两位子agent独立审查全部21窗：{review['concordant_support_count']}窗一致支持局部紧致信号，{len(review['unresolved_windows'])}窗未决（var{', '.join(map(str,review['unresolved_windows']))}）；未将外观支持等同于身份确认，分歧和弱信号未升级为通过。两份逐窗审查随包保存。",
f"{r['z_estimated_nonreference']}个非参考窗保留标量诊断估计；含参考共有{r.get('diagnostic_correction_values_including_candidates',0)}个诊断校正值，其中{r['f_cal_values']}个有严格数值关联。var17的原始统计及bootstrap SE另存诊断列，因显著响应失败未用于校正。目标处转移通过{r['transfer_pass']}窗；21窗均TIME_UNKNOWN，本轮未重复追查。",
'**结论：本批只能作为按图像ID排列的诊断测光，不能宣称科学光变或用于训练。** L1与P12依独立条件计算；时间及曝光成员关系未知、完整目标噪声未验证，sigma_total保留空值。',
'| 未通过项目（可重叠） | 窗口var |','|---|---|']
labels={'COMMON_CONTROLS_OR_FOLDS_BELOW_MINIMUM':'共同控制星/三组数量不足','scatter_mag>0.03':'控制星散布>0.03 mag','SE_z>0.005':'零点SE>0.005 mag','oof_bias_95_upper>0.01':'折外中位偏差95%界>0.01 mag','GROUP_MEDIAN_ABS>0.01':'至少一组三组偏差>0.01 mag','FAIL_SIGNIFICANT_BRIGHTNESS_OR_ADDITIVE_RESPONSE':'显著亮度/加性响应，禁止标量校正'}
def ranges(vs):
    groups=[];start=last=vs[0]
    for x in vs[1:]:
        if x==last+1:last=x
        else:groups.append(str(start) if start==last else f'{start}–{last}');start=last=x
    groups.append(str(start) if start==last else f'{start}–{last}')
    return ', '.join(groups)
for why,vs in failed.items():lines.append('|'+labels.get(why,why)+'|'+ranges(vs)+'|')
lines += [
'采用同AUTO/GLOBAL背景、母图256像素网格和缓冲区；孔径为KRON_RADIUS×A/B_IMAGE，seeing来自实测点源剖面。未降低关联、FLAGS、MAG>50、控制星数或精度门槛。完成一次1000次整星21窗向量联合bootstrap；固定组别和共同var2参考保留，C_z不合格行列为NaN，完整估计协方差另存诊断文件。',
f"累计原图局部像素读取 **{r['cumulative_original_pixel_bytes']:,} / 2,147,483,648字节**，包含此前读取及更早保守上界；本次新增{r['original_pixels_read_this_run']:,}字节。单科学工作进程，历史用量和下载H=UNKNOWN保留，无原始FITS下载、训练、重洗或重复哈希。实际CPU/内存记录见RESOURCE_LEDGER.json。",
'**交接只需本结果压缩包。** 入口为本页及SOURCE18_RESULT.png；对应完整21行SOURCE18_CALIBRATED.csv、2520行CONTROL_MEASUREMENTS.csv、WINDOW_CALIBRATION.csv、C_z.npy、SEEING_TIME.csv。原/新/候选值及失败原因保留；薄误差棒只表示形式误差，黑色帽表示零点误差分量。',
'**需Pro决定的具体问题：** 在固定候选与现有AUTO方法下，失败窗的实测散布、三组偏差和目标处转移支持不足应如何处理？部分低信噪比目标落在唯一候选位置附近但超出亮控制星定位残差半径，是否另行批准并验证目标质心误差模型？若需要物理光变解释，仍需这21张输出实际成功使用的曝光ID清单及相关像素/共享曝光总误差模型。本轮不自行更换目标、测光方法或门槛。']
paragraphs=[];tablelines=[]
for line in lines:
    if line.startswith('|'):tablelines.append(line)
    else:
        if tablelines:paragraphs.append('\n'.join(tablelines));tablelines=[]
        paragraphs.append(line)
if tablelines:paragraphs.append('\n'.join(tablelines))
(P/'RESULT.md').write_text('\n\n'.join(paragraphs),encoding='utf-8')
prev=work.parent/'s18cal_v12_20261016_9b27d4ac/delivery/scripts'
(P/'scripts/figure_support').mkdir(exist_ok=True,parents=True)
shutil.copyfile(prev/'figure_support/audit_panel_alignment.py',P/'scripts/figure_support/audit_panel_alignment.py')
s=(prev/'plot_result.py').read_text(encoding='utf-8')
s=s.replace("fig.suptitle('S18-CAL-v1.2 | partial result: 5 image regions measured, 16 stopped by read quota\\n0 nonreference windows passed all calibration precision requirements',fontsize=12)","fig.suptitle('S18-CAL-v1.2 | 21-window result: %d final extractions completed\\n%d nonreference windows passed numerical calibration; all times unknown',fontsize=12)"%(r['final_extractions_completed'],r['calibration_pass_nonreference']))
s=s.replace("axes[0].legend(loc='upper left',fontsize=9)","axes[0].legend(loc='upper left',fontsize=9)")
(P/'scripts/plot_result.py').write_text(s,encoding='utf-8')
(P/'FIGURE_QA.md').write_text('Figure contract: show actual 21-window measurement availability and independently qualified calibration. Panel a: preserved old vs common-background new measurements and unresolved candidates. Panel b: scale-corrected values with numerical status. Python quantitative grid, report size 11×7.8 inches; PNG/PDF/SVG, no journal submission claim. No invented timestamps or connecting curve; no sample omitted except null explicitly marked. One target, 21 window opportunities, not 21 independent epochs. Thin error bars are formal only; black caps are calibration component, not total error. Common-reference covariance is numeric, not full target covariance. New render QA only; previous audits are not rerun.\n',encoding='utf-8')
print(json.dumps(r,ensure_ascii=True,indent=2))
