"""Package existing A1.1 results for dots; local copies only, no science work."""
from pathlib import Path
import hashlib
import json
import shutil
import uuid
import zipfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / '交付_AI目视检查版_20261016_r3'
ORIGINAL = Path('D:/Arron_DOC/Downloads/ZTF_A1.1_real_candidate_gallery_8f21.zip')
ZIP = ROOT / 'ZTF_A1.1_本轮报告与材料_交dots审核_20261016_R4.zip'
OUT = ROOT / ('交dots审核_20261016_r4_' + uuid.uuid4().hex[:8])
PREFIX = 'ZTF_A1.1_dots审核材料_20261016'
ATT = '附件_R3原始交付'
DATE = '2026-10-16'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write_text(name, content):
    dest = OUT / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content.strip() + '\n', encoding='utf-8')


def write_json(name, obj):
    write_text(name, json.dumps(obj, ensure_ascii=False, indent=2))


assert SOURCE.is_dir()
assert not ZIP.exists(), 'Do not overwrite an existing delivery'
assert ORIGINAL.stat().st_size == 203696
assert sha(ORIGINAL) == '5f340bfde132ca779f79f1744bd08483691db9c4b3d70002dca5a5f07ba54823'

# Validate the existing delivery, without repeating science or UI acceptance.
verified_prior = []
for line in (SOURCE / 'CHECKSUMS_SHA256.txt').read_text(encoding='utf-8').splitlines():
    digest, name = line.split('  ', 1)
    assert sha(SOURCE / name) == digest, name
    verified_prior.append(name)
ai = read_json(SOURCE / 'AI目视检查/AI_VISUAL_REVIEW.json')
assert len(ai['records']) == 20
assert sum(len(r['frames']) for r in ai['records']) == 41
png_manifest = read_json(SOURCE / '离线确认画廊/CHECKSUMS.json')
pngs = {k: v for k, v in png_manifest.items() if k.endswith('.png')}
assert len(pngs) == 41
for name, item in pngs.items():
    assert sha(SOURCE / '离线确认画廊' / name) == item['sha256']

OUT.mkdir()
shutil.copytree(SOURCE, OUT / ATT)
shutil.copytree(ROOT / 'reused_evidence', OUT / '补充材料/复用数量与来源')
shutil.copytree(ROOT / 'LIGHTCURVES', OUT / '补充材料/LIGHTCURVES')
shutil.copy2(ORIGINAL, OUT / '补充材料' / ORIGINAL.name)
shutil.copy2(Path(__file__), OUT / '补充材料/本次打包脚本.py')
for p in SOURCE.rglob('*'):
    if p.is_file():
        assert sha(p) == sha(OUT / ATT / p.relative_to(SOURCE)), str(p)

feedback = {
    'date': DATE,
    'timezone': 'Asia/Shanghai',
    'source': '本对话用户直接消息',
    'verbatim': '我看过了 没问题 你给dots打包这一轮的报告与报告需要材料',
    'recorded_meaning': '用户表示已查看、反馈没问题，并要求把本轮报告及所需材料打包供dots审核。',
    'source_by_source_observations_provided_in_this_message': False,
    'human_observation_written_by_agent': False,
    'scientific_identity_or_training_status_changed': False,
    'scope_note': '保留用户原话作为整体反馈；不据此生成20条逐源判断、真值标签或新的科学资格。',
}
write_json('03_用户查看反馈.json', feedback)

report = '''ZTF A1.1 本轮总报告——提交 dots 审核
日期：2026-10-16（Asia/Shanghai）
交付编号：DOTS-A1.1-20261016-R4。R4仅表示本次汇总打包，不是新科学测量版本。

一、提交结论
本轮完成了旧233条测量的有界证据审计、20源离线画廊、41张真实候选位置小图的特批转移、显示控件修复，以及两个子agent的AI多模态逐源检查。用户随后反馈“我看过了 没问题”，要求交dots打包审核；原话见03_用户查看反馈.json。
科学部分仍停在A1.1规定的旧版本证据停止条件：实际父产品绑定和实际曝光/时间支持未恢复，未进入数值校准。不能把画廊可读、AI亮斑描述或本次整体反馈写成科学通过或训练资格。本包供审核，不自动启动下一轮。

二、范围与完成情况
固定样本为CCD1、r波段、20源、21个候选窗口，共420格位；复用原233条真实测量及来源和逐方法MAG掩码。此范围不能外推为总体数据分布，也不表示未来训练限于这一CCD或波段。
已读取21个候选父叠加产品及21个权重产品的小头，核查正确命名的21个重采样目录、有限运行记录和21对星表文件身份。具体执行证据、代码、服务端路径和科学正文随包保留；本次打包没有重跑这些检查。
后续在原服务器新目录中生成41张独立真实候选位置PNG，供20源的60个展示面板复用。独立图片数41不等于60；AI拼图三种显示也不是三个历元。8、9各只有一张独立图。
用户特批仅下载一个203,696字节小图包；原包、SHA-256、下载回执和41张原PNG均附入。补图后的当前状态是41图，不再是早期报告中的0图。
R2加入亮度、对比度、gamma和原显示/暗背景/弱源显示，保留原PNG；R3加入只读AI面板。无生成式填图、拟合、平滑去噪或原始科学像素改写。
两位子agent各实际查看10源，合计20源/41张独立PNG；主agent另抽查18、19、14、8、9、1、11七源。不是两位各重复审完全部20源。

三、真实数量与科学状态
233条历史匹配的逐方法星等规则保留数：AUTO 233，PSF 226。这些是规则通过的测量条数，不是科学合格光变样本数。
优先源18：匹配20，AUTO 20，PSF 17；19：18/18/17；14：17/17/17。全部20源计数见附件_R3原始交付/科学审计与证据/PER_SOURCE_COUNTS.csv。
源8、9各只有1次历史匹配，不能满足至少10窗的原要求，状态FAIL；其余18源因共同证据缺口为UNCERTIFIED。当前已认证窗口数G=0表示未取得证明，不表示真实天空无覆盖。
N_L1_AUTO、N_P12_AUTO、N_L1_PSF、N_P12_PSF均为null；完整数值实验评价分母0，前提核对分母20。p3/Fvar禁用且值为null。没有已获批准的光变曲线或可供本轮训练的已认证样本，不把null写成实验失败率或物理零值。
AUTO为主、PSF独立；MAG>50按测光方法屏蔽，保留原值和来源；未默认加zero_mag、未用FLAGS数值大小筛选、未把CLASS_STAR作真值。科学规则继续以随包A1.1正文为准。

四、AI目视检查结果
13源可作有限外观描述；3源可读性差（1、10、16）；4源不确定（6、8、9、19）。这只是AI可读性描述，不是新的科学通过阈值。
逐图：24/41张可见中央紧致亮斑，12/41张为弱候选，3/41张不确定，2/41张中央未辨认出亮斑。29/41张有明显平坦边界样区域，涉及17/20源，其中14张边界靠近中央候选。
边界是否对应无覆盖、填充值或零权重，当前PNG本身不能证明。8、9的显眼偏心亮斑不能自动当目标；也不能用图像显示亮度差判定变光。详细逐帧描述和工程建议见AI报告、JSON、两位reviewer记录与20幅拼图。

五、用户反馈与验收层次
用户已表示看过并反馈“没问题”。本包如实记录这一整体反馈，不要求用户重看或重填。
没有在本次消息中收到逐源观察表或指定对象身份结论，因此未代填human_observation、未新增ACCEPTED_LOCAL、未生成标签。AI检查、用户整体反馈、科学资格三者保留独立来源。
既有工程验证包括41张原图哈希/嵌入像素保持、显示映射行为、JavaScript语法和无外链静态检查。自动化实际file://浏览器交互仍NOT_RUN，不能将用户整体反馈改写为逐项自动化测试PASS。详见R2_CHECKS.json、AI_REVIEW_CHECKS.json。

六、下载账与工程预算
历史累计科学下载H仍为UNKNOWN；总50,000,000,000字节预算是否合规未核清。一次特批仅覆盖203,696字节原小图包，不能扩展到其他新科学下载。
R2显示修复、R3 AI检查及本次打包均无新增科学下载；本次只复制本机现存材料。
继承服务器累计保守预留：CPU 650/900秒、受控墙钟1125/1200秒，读取上界含缓存23,621,559/33,554,432字节；不清零、不扩容。记录中的LIVE_VERIFIED是当时执行状态，本次未重新测试门户登录或终端。
服务器原始文件保持只读。未训练、未访问最终测试集、未启动全量清洗或下一版本重建。

七、审核所需材料与可复核边界
附件_R3原始交付完整保留报告、科学正文、资格/决策引用视图、计数、脚本、41张PNG、离线画廊、20幅AI拼图、两个reviewer原记录及主agent抽查记录。
补充材料含本地复用的20行来源计数、未生成光变曲线说明、特批下载原始ZIP和本次打包脚本。
服务器完整233条原值、420格位科学载荷、父产品证据和部分回执仍仅在服务器；位置及缺件性质见04_证据索引.json和附件内SERVER_ARTIFACTS.json。本地WINDOW_MEASUREMENT_DECISIONS_LOCAL_VIEW.json为引用视图，不冒充完整原测量。当前包足以复核本地画廊、AI记录及所报状态的一致性，但不能离线复算未转移的完整科学载荷，也没有声称数值实验已完成。
早期历史报告中的“0图/未传科学载荷”和较早资源数字属于补图前快照。当前传输/图片数量以DOWNLOAD_LEDGER.json及本总报告为准；旧233条的科学停止状态没有被补图改变。

八、交回dots的事项
请审核本轮交付是否满足有界审计与画廊/AI说明要求，以及对科学停止原因和材料局限的表述是否充分。
后续工程候选为局部有效覆盖/权重与平坦边界核查、旧星表—产品—像素坐标关系复核、含大量平坦区域的显示范围估计修复；本轮未执行。
如需A1.1 §7的新版本局部端到端21窗实例，以已有NEW_VERSION_REQUEST.txt为待审范围，优先18；任何身份转用、科学规则调整、预算或下载豁免均不能由本包自动生效。新科学决策交回用户让Astra Pro决定，不调用新Pro。
本轮至此打包收尾，等待dots审核意见。
'''
write_text('01_本轮总报告.txt', report)
write_text('HANDOFF_REPORT.txt', report)
next_actions = '''提交dots审核；当前停止，不自动继续执行。
1. 先审01_本轮总报告.txt，再用04_证据索引.json定位附件。旧报告保留为历史证据，时态差异以总报告说明为准。
2. 用户已反馈看过、没问题；不再要求逐张填表。此反馈不代替缺失的产品绑定、时间支持、可靠身份或标签。
3. 工程待审：局部有效覆盖/权重与边界；旧星表—产品—像素对应；平坦区域过多时的显示范围估计。尚未新增执行。
4. 科学待审：是否另行授权A1.1 §7的新版本局部端到端实例；维持原先source18优先与19/14顺延原则，不按曲线择优。旧233条不能被新版本倒推认证。
5. 如下一步需要科学下载，历史H仍UNKNOWN，旧203,696字节特批不可复用。服务器剩余预算也必须继承并核算，不能清零。
6. 不训练、最终测试保持封存。新的科学决策交回用户让Astra Pro决定。
'''
write_text('02_交dots审核与待决事项.txt', next_actions)
write_text('NEXT_ACTIONS.txt', next_actions)
write_text('00_给dots_先读这里.txt', '''这是本轮唯一推荐提交的汇总审核包：DOTS-A1.1-20261016-R4。
内容范围：A1.1有界旧版本审计 → 41张真实图画廊 → 显示修复 → AI目视检查 → 用户查看反馈。R4只是打包版，不是新测量版本。
阅读顺序：
1. 01_本轮总报告.txt（或同内容HANDOFF_REPORT.txt）
2. 02_交dots审核与待决事项.txt
3. 03_用户查看反馈.json
4. 04_证据索引.json，对照所需附件
可选打开：附件_R3原始交付/离线确认画廊/index.html
逐源检查：附件_R3原始交付/AI逐源汇总.csv及AI目视检查汇报.txt
本包含41张原PNG、20幅AI检查拼图、两个子agent原记录、科学正文、报告所需本地证据、脚本与校验表。补充材料内原小图ZIP是相同图片的下载原件，不代表新增图或新增下载。
服务器独有的原始测量不在本包，索引明确列出服务端位置；不下载缺件、不把引用视图当原值。
历史报告保留原样，其中缺图、下载及连接状态具有历史时态；当前状态以本包总报告和05_当前交付状态.json为准。
校验：在解压目录运行 python 校验本包.py；只读检查，不运行科学脚本。
本轮停止等待审核。无需同时发送旧R2/R3 ZIP。
''')

evidence = [
    ('本轮科学停止状态、233条计数与20源资格', [f'{ATT}/科学审计与证据/RESULT_SERVER_SUMMARY.ui.json', f'{ATT}/科学审计与证据/OBJECT_QUALIFICATION.json', f'{ATT}/科学审计与证据/PER_SOURCE_COUNTS.csv'], 'LOCAL_STATUS_AND_COUNTS; complete raw science payload remains server-only'),
    ('唯一科学规则正文及本轮入口', [f'{ATT}/科学审计与证据/任务包原文/01_本轮统一入口_先读.txt', f'{ATT}/科学审计与证据/任务包原文/02_本轮确认画廊要求.txt', f'{ATT}/科学审计与证据/任务包原文/科学规范_A1.1_原版/01_统一科学决策与Codex执行规范.md'], 'LOCAL_ORIGINAL_TASK_TEXT'),
    ('本地420格位引用视图', [f'{ATT}/科学审计与证据/WINDOW_MEASUREMENT_DECISIONS_LOCAL_VIEW.json'], 'REFERENCE_VIEW_NOT_FULL_ORIGINAL_FLUX'),
    ('未运行校准、未生成曲线', [f'{ATT}/科学审计与证据/CELL_CALIBRATION.json', f'{ATT}/科学审计与证据/CALIBRATION_DEPENDENCE.json', '补充材料/LIGHTCURVES/未生成说明.txt'], 'NOT_RUN; no numerical experiment fabricated'),
    ('真实小图与来源、原图哈希', [f'{ATT}/离线确认画廊/GALLERY_METADATA_SERVER_ONLY.json', f'{ATT}/离线确认画廊/CHECKSUMS.json', f'{ATT}/离线确认画廊/assets', '补充材料/' + ORIGINAL.name], 'LOCAL: SERVER_ONLY in metadata filename is historical provenance; image metadata was included in approved download'),
    ('离线画廊及显示修复与AI绑定验证', [f'{ATT}/离线确认画廊/index.html', f'{ATT}/R2_CHECKS.json', f'{ATT}/AI_REVIEW_CHECKS.json', f'{ATT}/显示修复脚本'], 'EXISTING_CHECKS; actual automated browser interaction NOT_RUN'),
    ('AI逐源/逐图结论与真实输入拼图', [f'{ATT}/AI目视检查汇报.txt', f'{ATT}/AI逐源汇总.csv', f'{ATT}/AI目视检查/AI_VISUAL_REVIEW.json', f'{ATT}/AI目视检查/reviewer_a.json', f'{ATT}/AI目视检查/reviewer_b.json', f'{ATT}/AI目视检查/parent_spotcheck.json', f'{ATT}/AI目视检查/MONTAGE_INDEX.json', f'{ATT}/AI目视检查/montages'], 'AI_VISUAL_DESCRIPTION; not human or scientific identity acceptance'),
    ('下载授权范围与累计资源账', [f'{ATT}/DOWNLOAD_LEDGER.json', f'{ATT}/RESOURCE_AND_RESUME.json'], 'H_UNKNOWN; resource accounting retained, live access not rechecked'),
    ('本地复用来源与未执行的下一版本请求', ['补充材料/复用数量与来源/来源说明.txt', '补充材料/复用数量与来源/sources_r_first20_reused.csv', f'{ATT}/科学审计与证据/NEW_VERSION_REQUEST.txt'], 'REUSED_EVIDENCE_AND_UNEXECUTED_PROPOSAL'),
    ('本轮用户查看反馈', ['03_用户查看反馈.json'], 'DIRECT_USER_MESSAGE; no inferred per-source decisions'),
    ('旧版历史审计、服务器证据索引与执行脚本', [f'{ATT}/科学审计与证据/历史审计报告_补图前.txt', f'{ATT}/科学审计与证据/EVIDENCE_INDEX.json', f'{ATT}/科学审计与证据/SERVER_ARTIFACTS.json', f'{ATT}/科学审计与证据/prepare_server_A_B.py', f'{ATT}/科学审计与证据/close_support_evidence.py', f'{ATT}/科学审计与证据/finalize_evidence_stop.py', f'{ATT}/科学审计与证据/make_diagnostic_gallery_8f21.py'], 'HISTORICAL_SNAPSHOTS; server evidence not independently re-executed in packaging'),
]
records = []
for number, (claim, local, status) in enumerate(evidence, 1):
    assert all((OUT / p).exists() for p in local), claim
    records.append(dict(id=f'E{number:02d}', claim=claim, package_relative_paths=local, evidence_type=status))
server = read_json(SOURCE / '科学审计与证据/SERVER_ARTIFACTS.json')
write_json('04_证据索引.json', {
    'date': DATE, 'path_base': 'this package root', 'local_records': records,
    'server_only_artifact_references': server['files'],
    'server_reference_note': 'Copied from prior audited artifact index; no current server recheck or download. Some local status/reference versions share names; they do not replace complete server originals.',
    'historical_path_note': 'Original scripts and reviewer records retain historical absolute paths. Use package-relative mappings here and 07_材料清单.json; scripts are evidence, not automatically rerunnable from the package.',
})
write_json('05_当前交付状态.json', {
    'delivery_id': 'DOTS-A1.1-20261016-R4', 'date': DATE, 'scope': 'A1.1 bounded audit, diagnostic gallery, display repair and AI review',
    'packaging_complete': True, 'user_feedback': feedback['verbatim'], 'user_feedback_record': '03_用户查看反馈.json',
    'sources': 20, 'historical_measurements': 233, 'slots': 420, 'unique_original_images': 41,
    'AI_review': ai['summary'], 'science_state': 'EVIDENCE_STOP_OLD233_NOT_CERTIFIABLE_WITHIN_BOUNDED_SCOPE',
    'N_L1_AUTO': None, 'N_P12_AUTO': None, 'N_L1_PSF': None, 'N_P12_PSF': None,
    'H': 'UNKNOWN', 'total_download_limit_bytes': 50000000000, 'prior_exception_bytes': 203696,
    'this_packaging_new_science_download_bytes': 0, 'this_packaging_new_server_commands': 0,
    'prior_reserved_server_cpu_seconds': 650, 'server_cpu_limit_seconds': 900,
    'prior_reserved_controlled_wall_seconds': 1125, 'server_controlled_wall_limit_seconds': 1200,
    'source_read_upper_including_cache': 23621559, 'source_read_limit_bytes': 33554432,
    'training': False, 'final_test_access': False, 'new_reconstruction_started': False,
    'science_rules_changed': False, 'original_science_files_changed': False,
    'current_browser_login_state': 'NOT_RECHECKED_IN_PACKAGING', 'next_step': 'STOP_WAIT_DOTS_REVIEW',
})

verifier = '''from pathlib import Path
import hashlib
root = Path(__file__).resolve().parent
manifest = root / 'CHECKSUMS_SHA256.txt'
count = 0
for line in manifest.read_text(encoding='utf-8').splitlines():
    expected, name = line.split('  ', 1)
    path = (root / name).resolve()
    assert root in path.parents and path.is_file(), name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name
    count += 1
print('PASS: %s files; read-only SHA-256 verification' % count)
'''
write_text('校验本包.py', verifier)
inventory = []
for p in sorted(OUT.rglob('*')):
    if p.is_file():
        rel = p.relative_to(OUT).as_posix()
        origin = ('existing R3 delivery: ' + p.relative_to(OUT / ATT).as_posix()) if rel.startswith(ATT + '/') else 'packaging addition; see evidence index'
        inventory.append(dict(path=rel, bytes=p.stat().st_size, sha256=sha(p), provenance=origin))
write_json('07_材料清单.json', {'entries': inventory, 'scope': 'All substantive payload before verification/index finalization; final CHECKSUMS_SHA256.txt covers every file except itself.'})
write_json('06_打包核对结果.json', {
    'date': DATE, 'prior_R3_manifest_files_checked': len(verified_prior), 'prior_R3_manifest': 'PASS',
    'all_prior_R3_files_copied_byte_identically': True, 'original_science_PNG_hashes': 'PASS_41',
    'original_approved_archive_bytes': 203696, 'original_approved_archive_hash': sha(ORIGINAL),
    'AI_records': 20, 'AI_frame_records': 41, 'required_evidence_paths_exist': 'PASS',
    'scope': 'Package integrity checks only; no repeated science, server, training or browser acceptance',
    'final_zip_crc_and_checksum_verification': 'See adjacent final delivery receipt; not preclaimed here',
})
all_files = sorted(p for p in OUT.rglob('*') if p.is_file())
write_text('CHECKSUMS_SHA256.txt', '\n'.join(sha(p) + '  ' + p.relative_to(OUT).as_posix() for p in all_files))
with zipfile.ZipFile(ZIP, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for p in sorted(OUT.rglob('*')):
        if p.is_file():
            z.write(p, PREFIX + '/' + p.relative_to(OUT).as_posix())
with zipfile.ZipFile(ZIP) as z:
    assert z.testzip() is None
    names = z.namelist()
    assert len(names) == len(set(names))
    for line in z.read(PREFIX + '/CHECKSUMS_SHA256.txt').decode('utf-8').splitlines():
        digest, name = line.split('  ', 1)
        assert hashlib.sha256(z.read(PREFIX + '/' + name)).hexdigest() == digest, name
receipt = dict(date=DATE, zip=str(ZIP), output_directory=str(OUT), bytes=ZIP.stat().st_size,
    sha256=sha(ZIP), entries=len(names), zip_crc='PASS', all_manifest_entries='PASS',
    prior_original_pngs_preserved=41, new_science_download_bytes=0, H='UNKNOWN',
    status='PACKAGED_FOR_DOTS_NOT_SENT', current='DOTS-A1.1-20261016-R4')
(ROOT / 'FINAL_DELIVERY_DOTS_R4.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
(ROOT / (ZIP.name + '.sha256.txt')).write_text(sha(ZIP) + '  ' + ZIP.name + '\n', encoding='utf-8')
(ROOT / 'CURRENT_DELIVERY.txt').write_text(str(ZIP) + '\n' + str(OUT / '01_本轮总报告.txt') + '\n'
    + str(OUT / '00_给dots_先读这里.txt') + '\n本轮唯一推荐交dots审核包R4；用户反馈已记录，科学状态未改，等待审核。\n', encoding='utf-8')
print(json.dumps(receipt, ensure_ascii=False, indent=2))
