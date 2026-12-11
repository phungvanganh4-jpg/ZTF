"""Package only completed delivery files and bounded provenance; no measurement."""
import json, zipfile, pathlib, time
root=pathlib.Path('REDACTED_LOCAL_PATH/ztf_current18_20261016_8ac7d290')
dest=root/'package_20261016_b864'
dest.mkdir(exist_ok=False)
out=dest/'ZTF_Source18_21windows_delivery_20261016.zip'
files=[
 ('products/TARGET18_DIAGNOSTIC.png','01_18号源诊断图.png'),
 ('products/TARGET18_DIAGNOSTIC.pdf','01_18号源诊断图.pdf'),
 ('products/TARGET18_VALUES.csv','02_18号源数值.csv'),
 ('products/CONTROL_CANDIDATE_VALUES.csv','03_附近候选测量_非合格校准星.csv'),
]
for name in ['TARGET18_RAW_VALUES.csv','TARGET18_VALUES.json','CONTROL_GATE_COUNTS.json','CONTROL_SELECTION.json','CONTROL_VALUES.csv','MEASUREMENT_INPUTS.json','RELATIVE_CALIBRATION.json','RESULT.json','DELIVERY.json','DELIVERY_README.txt','RESOURCE_LEDGER.json']:
    files.append(('products/'+name,'evidence/'+name))
for name in ['INPUT_SEMANTICS.json','target_exclusions.json']:
    files.append((name,'evidence/'+name))
for name in ['measure_current_images.py','finalize_delivery.py']:
    files.append((name,'scripts/'+name))
for name in ['local_auto.sex','local_auto.param','default.nnw']:
    files.append(('config/'+name,'scripts/config/'+name))
for i in range(21):
    name='sex_%02d.log'%i
    files.append(('logs/'+name,'evidence/logs/'+name))
sizes=[(rel,arc,(root/rel).stat().st_size) for rel,arc in files]
assert sum(s for _,_,s in sizes)<=5_000_000, 'DELIVERY_UNCOMPRESSED_LIMIT'
assert all((root/rel).is_file() and not (root/rel).is_symlink() for rel,_,_ in sizes)
readme='''本轮唯一交付包：18号源、固定21窗口、现有FITS局部AUTO测量

先看 01_18号源诊断图.png，再看 02_18号源数值.csv。
科学使用结论：目前只能作诊断测量，不能作为科学光变。

实际结果
- 21张现有SWarp叠加星图及权重图已局部测量；18号源获得20个实际值，CSV保留21行。
- var0没有唯一检出候选，保留为空，不补零。
- 20个目标测量均满足本轮原始MAG≤50规则。var14带FLAGS标志，var18权重支持不完整；图中橙色区分。
- 18个点同时没有所列标志且权重支持完整；这不等于科学资格通过。
- 6个附近候选有126条实际测量，但完整筛选后0颗合格控制星，未达到至少30颗的既定下限；没有有效的非参考相对校准。
- 实际观测时间仍未知；FITS DATE是2026-02-14生成时间。CSV的计划JD单列保留，不能充当实际历元。图横轴只用窗口编号。
- 误差棒仅为SExtractor形式误差；身份、时间支持和总误差未获科学认证。

文件说明
01：PNG及PDF诊断图。
02：目标全部21窗口数值、原始MAG、质量标志、实际时间缺项及输入路径。
03：附近候选原始测量；accepted_calibrator=False，不当作已认证控制星。
evidence：输入头信息、执行参数、筛选/校准状态、日志和已有资源记录。
scripts：本轮实际执行脚本与参数；它们引用服务器绝对路径，复算时须指定新的唯一输出目录，不能直接覆盖现有产物。

交付及账务
按用户“把你的交付文件做个压缩包发来”的最新明确要求，只转移本压缩包。
历史累计科学下载H仍为UNKNOWN，不设为0，也不宣称50GB累计预算已经核清。
包内历史RESULT/DELIVERY中的new_download_bytes=0描述打包前阶段，不能解释为历史累计量。
本次实际压缩包字节数及本地接收状态另记同名DOWNLOAD_RECEIPT.json。
不含科学FITS、整幅图像、整表、缓存或旧轮大包。本次仅包装已有结果，没有重测、重洗、训练或重哈希。
'''
manifest={'source_directory':str(root),'H':'UNKNOWN','authorization':'用户明确要求：把你的交付文件做个压缩包发来','scope':'This compact deliverable archive only','files':[{'source_relative':a,'archive_name':b,'bytes':c} for a,b,c in sizes],'payload_uncompressed_bytes':sum(s for _,_,s in sizes),'packaging_limits':{'cpu_s':30,'wall_s':45,'address_space_bytes':2000000000}}
with zipfile.ZipFile(str(out),'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    z.writestr('00_先读我.txt',readme)
    z.writestr('PACKAGE_MANIFEST.json',json.dumps(manifest,ensure_ascii=False,indent=2))
    for source,arc,_ in sizes:z.write(str(root/source),arc)
assert out.stat().st_size<=2_000_000,'DELIVERY_COMPRESSED_LIMIT'
with (dest/'PACKAGE_READY.json').open('x') as f:json.dump({'archive':str(out),'bytes':out.stat().st_size,'files':len(files)+2,'H':'UNKNOWN','transfer_status':'READY_NOT_YET_DOWNLOADED'},f,indent=2)
print('PACKAGE_READY',str(out),'BYTES',out.stat().st_size,'MEMBERS',len(files)+2,flush=True)
