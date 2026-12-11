"""Package already downloaded, user-authorized real cutouts with current reports.
No network, server work, science recomputation or modification of old deliverables.
"""
from pathlib import Path
import csv, hashlib, json, re, shutil, zipfile

ROOT = Path(__file__).resolve().parent
OUT = ROOT / '交付_真实图片画廊与报告_8f21'
assert not OUT.exists()
OUT.mkdir()
G = OUT / '离线确认画廊'
shutil.copytree(ROOT / '真实图片画廊_8f21', G)
meta = json.loads((G / 'GALLERY_METADATA_SERVER_ONLY.json').read_text(encoding='utf-8'))
meta['completion'] = 'LOCAL_REAL_DIAGNOSTIC_IMAGES_AVAILABLE_SCI_UNCERTIFIED'
meta['gallery_revision'] = '8f21-local-real-images'
meta['notice'] = '已取得41张真实小图，20个源均有图。图片只供候选位置附近的人工查看：旧星表与当前叠加图的对应关系、真实时间和物理身份尚未确认。三图未对齐；没有精确目标标记。'
for obj in meta['objects']:
    if obj['source_id'] in (8, 9):
        obj['cards'][0]['role'] = '参考候选（唯一历史匹配窗）'
        obj['cards'][1]['role'] = '无其他历史匹配：共用参考图'
        obj['cards'][2]['role'] = '无其他历史匹配：共用参考图'
    for card in obj['cards']:
        card['pixel_scale'] = None
        card['pixel_scale_status'] = '未作局部尺度验证，不绘制标尺'
        card['proper_motion_status'] = 'UNKNOWN，不按零自行传播'

template = (ROOT / 'gallery_diagnostic_template_8f21.html').read_text(encoding='utf-8')
template = template.replace('object-fit:contain;transform-origin:center', 'object-fit:contain;image-rendering:pixelated;transform-origin:center')
template = template.replace('<h1>20 源确认画廊</h1>', '<h1>20 源确认画廊 · 已含真实图片</h1>')
embedded = json.dumps(meta, ensure_ascii=False, allow_nan=False).replace('<', '\\u003c')
(G / 'index.html').write_text(template.replace('__EMBEDDED_DATA__', embedded), encoding='utf-8')
# Retain original server metadata/checksums under their exact names as source records.
(G / 'GALLERY_METADATA_LOCAL.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
(G / 'README.txt').write_text('本地真实图片版，41张独立PNG，20源60个显示位置。\n双击index.html。\n'
    '重复窗口共用图片，Source8/9只有参考窗，不能作多历元判断。\n'
    '起点/终点只是历史匹配var索引；真实时间、旧星表与当前图像绑定未认证。\n'
    '点击上一源/下一源或对象列表；可放大、平移、恢复。\n'
    '只记录你自己看到的情况；不确定就选“不确定”。人工记录不是科学标签。\n'
    '填写后下载JSON备份；可导入原画廊相同数据版本的JSON。遇冲突由你选择。\n'
    '改换浏览器或移动文件可能改变本地存储，请先导出旧页面JSON，避免丢失记录。\n'
    '原CHECKSUMS.json是服务器下载包生成时的校验记录；本地显示文字更新后的校验见交接包根目录CHECKSUMS_SHA256.txt。\n', encoding='utf-8')

receipt = json.loads((ROOT / 'GALLERY_TRANSFER_RECEIPT.json').read_text(encoding='utf-8'))
summary = {
  'status':'SERVER_DIAGNOSTIC_GALLERY_READY', 'source_count':20, 'unique_cutouts':41,
  'requested_unique_cutouts':41, 'populated_panels':60, 'missing':[], 'cutout_sizes':[65,65],
  'archive_name':'ZTF_A1.1_real_candidate_gallery_8f21.zip', 'archive_bytes':203696,
  'archive_sha256':'5f340bfde132ca779f79f1744bd08483691db9c4b3d70002dca5a5f07ba54823',
  'read_bytes_including_cache':2169444, 'original_parent_files_read':6,
  'parent_stat_checks_passed':True, 'output_bytes_before_summary':680177,
  'zip_crc_and_hashes':'PASS', 'browser_visual_QA':'NOT_PERFORMED_AT_SERVER_STAGE',
  'original_233_certification':'UNCHANGED_UNCERTIFIED', 'H':'UNKNOWN',
  'cpu_seconds':1.6544618340000001, 'wall_seconds':42.806259118020535, 'maxrss_KiB':53292,
  'provenance':'Small summary read through authenticated IAB read-only file preview. No image/flux payload transferred through clipboard.'
}
(OUT / 'GALLERY_DIAGNOSTIC_SUMMARY.ui.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(ROOT / 'GALLERY_TRANSFER_RECEIPT.json', OUT / 'DOWNLOAD_LEDGER.json')
with (OUT / 'GALLERY_COUNTS.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f);w.writerow(['source_id','unique_real_images','display_panels','var_indices_not_times','missing_images','scientific_binding'])
    for r in receipt['per_source']:
        w.writerow([r['source_id'],r['unique_images'],r['panels'],'|'.join(map(str,r['vars'])),r['missing'],'UNCERTIFIED'])

report = '''当前交接：41张真实小图已下载到本机，并随本包提供。20个固定源全部有图，60个展示位置共用41张独立图片。旧版本SCI资格仍未认证，未运行数值校准或训练。

为什么旧画廊没有图
旧包确实只有界面和缺图说明，不是浏览器显示故障。此前将科学资格证据不足与服务器侧可做的诊断小图提取一并停下，导致交付不完整。服务器的重采样中间目录为空，并不意味着叠加FITS不存在。这一处理已纠正。

本次实际补做
复用原20源/21窗/233条匹配索引，不重清洗，不重新测光。由匹配行XWIN_WORLD/YWIN_WORLD投影到候选叠加图的实际WCS，只读取中心附近65×65像素；六个父图像按所需行范围只读。41张PNG均来自真实像素，没有模拟图。图片保留父路径、HDU、原始行、裁切位置、显示拉伸、像素SHA-256和原图stat不变记录。
每源显示参考var2和匹配var索引的起终点。真实时间支持没有恢复，因此没有冒称“真实最早/最晚”；没有按亮暗挑图。18、19、14各3张，8、9各1张，其余15源各2张。Source8/9三个位置共用唯一参考图，并明确说明没有其他历史匹配。
图像原生WCS报告ICRS，但原星表与当前候选图像的版本绑定仍未证实；仅作原坐标附近诊断。不绘制猜测精确标记，不将未知自行当0，不作配准或闪烁。显示是每图p1/p99.5的asinh拉伸，不是可直接比较的测光量。个别图可能难以辨认目标，不能据此强行确认身份。

下载授权与实际账目
用户本回合明确答复：“特批仅下载这个 203,696 字节小图包”。只点击一次该包的下载按钮，取得203696字节，SHA-256为5f340bfde132ca779f79f1744bd08483691db9c4b3d70002dca5a5f07ba54823，与服务器回执一致。没有下载整幅FITS、整表或233条通量包。
历史累计H仍UNKNOWN，未归零，未宣称累计50GB已核清。该一次性特批不扩大其他下载授权。当前已核实的本次例外科学载荷为203696字节，协议开销/历史流量未知。最终本地交接ZIP由已在本机的报告与已获准下载的图片重新打包，不是另一次服务器下载。

检查结果
下载包字节数、SHA-256、ZIP CRC及包内清单全部通过；41张PNG的块CRC、解压、65×65尺寸通过。20源/60展示位置的图片引用全部存在。人工观察均未查看，未由AI填判断。查看了Source18三个实际PNG，未据此认定物理身份。JavaScript语法与离线资源引用静态检查通过。
浏览器file://完整交互验收仍未完成：先前IAB安全策略拒绝file协议，未通过其他浏览器/协议绕过。用户截图证明旧界面能打开，不代表新版导航、存储、导入导出已经实际验收。本包真实图片的本地解码和结构已验，不能将其写成浏览器全功能PASS。

工程账目
继承历史保守预留，不清零。补图脚本CPU实测1.654461834秒、墙钟42.806259118秒、峰值RSS53292KiB；小图任务读取含缓存2169444字节，新增产物摘要前680177字节。累计保守调用上限650/900 CPU秒、1125/1200受控墙钟秒；包括缓存的累计读取上界23621559/33554432字节。旧、新产物总额仍小于32MiB。限制未扩大。
Astropy曾提示本地闰秒表过期；本次没有运行时间换算或自行传播，也没有据此安装/更新软件。物理时间继续未知。

科学结论没有改变
原233条匹配的逐方法星等层AUTO233、PSF226保留。source8/9因各仅1次匹配不足10窗；其余18源因旧产品输入/实际时间支持不充分而UNCERTIFIED。数值校准未运行，新实验N_L1/N_P12等仍null；p3/Fvar禁用。可靠身份与标签未确认，不能训练。最终测试集未访问。
历史审计全文及原规则/证据在“科学审计与证据”目录。该目录“历史审计报告_补图前.txt”中的0张图与0下载描述仅指补图前，当前交接状态以本报告及DOWNLOAD_LEDGER.json为准。

入口与交接
看图：离线确认画廊/index.html。报告：本文件。数量：GALLERY_COUNTS.csv。下一步：NEXT_ACTIONS.txt。校验：CHECKSUMS_SHA256.txt。只交接外层的“ZTF_A1.1_交接包_含41张真实图片.zip”即可。
本地真实图片诊断预览已交付；严格意义的科学确认画廊仍缺旧产品版本绑定、真实时间支持和可靠目标定位，不能报告完整科学确认已通过。
'''
(OUT / 'HANDOFF_REPORT.txt').write_text(report,encoding='utf-8')
(OUT / 'NEXT_ACTIONS.txt').write_text('1. 解压外层ZIP，双击“离线确认画廊/index.html”。如有旧观察，先从旧页面导出JSON，再在新版导入，冲突由用户选择。\n'
  '2. 用户逐源看图并记录；无把握选“不确定”。导出JSON交回；不要将观察自动当身份、标签或L1通过。\n'
  '3. 科学负责人审阅旧产品绑定/时间支持缺口，以及科学审计与证据/NEW_VERSION_REQUEST.txt。未授权新测量版本，不自动启动。\n'
  '4. 后续任何新科学下载仍需历史账或新的明确授权；本次203696字节特批已使用，不延伸到其他包。\n'
  '5. 本轮不训练、不重清洗、不重跑已完成验收、不访问最终测试。完成本次报告与图片交接后停止，等待审核。\n',encoding='utf-8')
(OUT / '先看这里.txt').write_text('本包已经包含41张真实PNG，20个源全部有图。\n\n看图：双击 离线确认画廊/index.html\n'
  '交接：把整个 ZTF_A1.1_交接包_含41张真实图片.zip 交给审核方即可。\n'
  '汇报：HANDOFF_REPORT.txt\n'
  '请使用本包的新入口；此前桌面“服务器核查后更新”文件夹是缺图旧版，不会自动更新。\n'
  '图片是候选位置的诊断预览，来源对应关系和时间尚未确认。人工观察不会自动成为科学认证。\n',encoding='utf-8')

audit = OUT / '科学审计与证据'; audit.mkdir()
shutil.copy2(ROOT / 'HANDOFF_REPORT.txt', audit / '历史审计报告_补图前.txt')
files=['OBJECT_QUALIFICATION.json','WINDOW_MEASUREMENT_DECISIONS_LOCAL_VIEW.json','CELL_CALIBRATION.json',
 'CALIBRATION_DEPENDENCE.json','PER_SOURCE_COUNTS.csv','SERVER_ARTIFACTS.json','EVIDENCE_INDEX.json',
 'NEW_VERSION_REQUEST.txt','SOURCE_PACKAGE.json','RESULT_SERVER_SUMMARY.ui.json',
 'prepare_server_A_B.py','close_support_evidence.py','finalize_evidence_stop.py','make_diagnostic_gallery_8f21.py',
 'gallery_diagnostic_template_8f21.html']
for name in files:
    shutil.copy2(ROOT / name, audit / name)
shutil.copytree(ROOT / 'task_package', audit / '任务包原文')

resource=json.loads((ROOT / 'RESOURCE_AND_RESUME.json').read_text(encoding='utf-8'))
resource['current_turn_calls'][-1]['result']='SERVER_COMMAND_SUBMITTED; exact per-source counts additionally verified from authorized downloaded metadata locally'
resource['gallery_repair_state']='LOCAL_REAL_CANDIDATE_IMAGES_DELIVERED'
resource['science_transfer']=True
resource['science_downloads_this_task']=203696
resource['H']='UNKNOWN'
resource['science_download_scope']='ONE_USER_APPROVED_203696_BYTE_ARCHIVE; not total historical network usage'
resource['gallery_unique_images']=41
resource['gallery_full_scientific_confirmation']='NOT_PASSED'
resource['last_server_command']='per-source count summary, max5CPU/10wall; no further server computation required'
(ROOT / 'RESOURCE_AND_RESUME.json').write_text(json.dumps(resource,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(ROOT/'RESOURCE_AND_RESUME.json', OUT/'RESOURCE_AND_RESUME.json')
checks=dict(archive_size_hash='PASS',archive_crc='PASS',png_count=41,png_crc_dimensions_decode='PASS',
 source_count=20,reference_panels=60,missing_image_paths=0,science_state='UNCHANGED',
 browser_file_interaction='NOT_RUN_IAB_FILE_PROTOCOL_POLICY',raw_png_viewed=['source_18_var_02.png','source_18_var_01.png','source_18_var_20.png'],
 human_observations_generated=False,training=False,final_test_access=False)
html=(G/'index.html').read_text(encoding='utf-8')
assert '__EMBEDDED_DATA__' not in html and 'connect-src \'none\'' in html
assert not re.search(r'<(?:script|img|link)[^>]+(?:src|href)=["\']https?://',html,re.I)
assert sum(bool(c['image']) for o in meta['objects'] for c in o['cards'])==60
assert all((G/c['image']).is_file() for o in meta['objects'] for c in o['cards'])
(OUT/'GALLERY_CHECKS.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
allfiles=sorted(p for p in OUT.rglob('*') if p.is_file())
(OUT/'CHECKSUMS_SHA256.txt').write_text('\n'.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(OUT).as_posix() for p in allfiles)+'\n',encoding='utf-8')
zip_path=ROOT/'ZTF_A1.1_交接包_含41张真实图片.zip'
assert not zip_path.exists()
with zipfile.ZipFile(zip_path,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for p in sorted(OUT.rglob('*')):
        if p.is_file(): z.write(p,p.relative_to(OUT))
with zipfile.ZipFile(zip_path) as z:
    assert z.testzip() is None
    assert sum(n.endswith('.png') for n in z.namelist())==41
    final=dict(zip=str(zip_path),bytes=zip_path.stat().st_size,sha256=hashlib.sha256(zip_path.read_bytes()).hexdigest(),entries=len(z.namelist()),real_png_count=41,crc='PASS')
(ROOT/'FINAL_DELIVERY_8f21.json').write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(final,ensure_ascii=False,indent=2))
