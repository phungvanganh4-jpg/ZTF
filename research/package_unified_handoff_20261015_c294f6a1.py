from pathlib import Path, PurePosixPath
from datetime import datetime, timezone, timedelta
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / '交付' / 'ZTF_统一交接_20261015_c294f6a1'
OUT.mkdir(parents=True, exist_ok=False)
CURRENT = ROOT / 'research/sci_data_bridge_20261015_f676d761'
SOURCES = [
    ('01_本轮报告与证据', CURRENT / 'ZTF_数据可用性与逐方法屏蔽_20261015.zip', 'bcb249d28a819b94da2aaff6cc0b169d5a6fc942253f35e6901bd007df7cdb2b'),
    ('02_历史材料/01_前两轮审计与串行清洗', ROOT / 'research/ztf_two_round_handoff_20261015_19cb50c1/ZTF_两轮报告与汇报材料_合并包_20261015.zip', '54f894af3017c5f1ee0e01ee7d7315c17fb502aaf659318b616dda5de75e49a9'),
    ('02_历史材料/02_SCI初始S0S1', ROOT / 'research/sci_s0_s1_20261015_8cdb39a8/ZTF_SCI_S0-S1_验收交接包_20261015.zip', '2c8599763a93438450d846e575ede74d9fede00a564ef63fad80f01a9d6e7a9c'),
    ('02_历史材料/03_定向补证与无fit修复', ROOT / 'research/sci_s0_s1_supplement_20261015_9f97ac72/ZTF_S0-S1_定向补证与无fit修复_20261015.zip', 'e2c28f8b338b3aaaed7ebccd0d7d51232bb0fccb8fcff48aa68eb235d1e2be25'),
]
sha = lambda data: hashlib.sha256(data).hexdigest()
payload = {}
provenance = []
for prefix, path, expected in SOURCES:
    raw = path.read_bytes()
    actual = sha(raw)
    assert actual == expected, f'Source archive changed: {path.name}'
    with zipfile.ZipFile(path) as source:
        assert source.testzip() is None, f'CRC failure: {path.name}'
        infos = [info for info in source.infolist() if not info.is_dir()]
        assert sum(info.file_size for info in infos) < 256 * 1024 * 1024
        for info in infos:
            name = info.filename.replace('\\', '/')
            parts = PurePosixPath(name).parts
            assert not name.startswith('/') and '..' not in parts and ':' not in name
            target = f'{prefix}/{name}'
            assert target.casefold() not in {n.casefold() for n in payload}
            payload[target] = source.read(info)
    provenance.append({'folder': prefix, 'source_archive': str(path), 'source_bytes': len(raw), 'source_sha256': actual, 'entries': len(infos), 'source_crc': 'PASS', 'original_entry_bytes_preserved': True})

cover = '''ZTF 统一交接总包 — 本次只交这一个 ZIP
日期：2026-10-15
接收：dot 审核；需要新的科学决策时，由用户转交 Astra Pro。

本次无需再挑选任何旧 ZIP 或单个报告。此前两轮、SCI S0/S1、补证修复以及本轮数据贯通材料已合并。

建议阅读顺序（根目录）
1. 01_总报告与汇报材料.txt：先看当前结论、数量、已完成阶段和未通过条件。
2. NEXT_ACTIONS.txt：只列当前仍需的五项材料/决策及最小后续动作。
3. 需要核验时进入 01_本轮报告与证据/：完整报告、数量表、规则、证据索引、资源账和脚本。
4. 02_历史材料/：前两轮审计与串行清洗、SCI初始S0/S1、定向补证与无fit修复的原交付内容。

版本优先级
本轮结论以 01_本轮报告与证据/HANDOFF_REPORT.txt 和根目录 NEXT_ACTIONS.txt 为准。
科学规则为 SCI-20261015-v1，加用户后来明确授权的“原始星等 MAG>50 按方法/孔径分别屏蔽”。其余科学规则保持不变。
历史目录的“最新”“下一步”“当前规则”仅指各自当时的阶段，不能覆盖本轮结论或再次触发旧工作。原文件逐字节保留以便追溯。
这些材料是审核证据和历史记录，不构成自动执行、训练、下载或改变科学规则的授权。

当前状态
服务器已生成20个局部参考源、233条实际测量的小批次；逐方法屏蔽完成。
通过星等规则不等于科学可用：本轮确认科学资格的光变源为0，全库真实剩余数UNKNOWN。
对象身份、实际曝光成员/覆盖、校准协方差等仍缺；没有可靠监督标签。
科学小批次保留服务器，未收入本包；历史累计下载H仍UNKNOWN。本轮未训练，最终测试未访问。

完整性
SOURCE_PACKAGES.json 记录四个源交付包的SHA256及来源，交付包内容已展开到对应目录。
FILE_MANIFEST.json 与 SHA256SUMS.txt 覆盖本总包材料；ZIP外的核验回执记录最终ZIP校验。
本次只在本地整理和校验已有材料，没有访问服务器、重跑审计/清洗或改变原文件。
'''

overview = '''ZTF 交给 dot 的总报告与汇报材料
日期：2026-10-15

一、可以直接汇报的结论
本轮已完成有界补证、小批次提取及 MAG>50 逐测光方法屏蔽，科学数据就绪仍未通过。
20个历史CCD1 r局部参考源覆盖21个候选窗口，共233条实际匹配测量，187个位置无历史匹配。
AUTO剩233；PSF剩226；APER[0..5]剩233/233/233/233/232/230。各方法均有18源达到至少10个星等规则通过点。
上述仅为这一固定小样本的星等层数量，不能推算全库，也不能当作已确认科学可用或可训练的数量。
本轮确认科学资格的源为0；全库按新规则剩余数量UNKNOWN。没有启动真实训练或打开最终测试。

二、已有阶段和对应材料
前两轮：有界审计、最小数据规则与有限串行清洗，完整报告和汇报材料见 02_历史材料/01_前两轮审计与串行清洗/。
SCI初始S0/S1：工程准备和有界审计，科学就绪未通过，见 02_历史材料/02_SCI初始S0S1/。
定向补证与无fit修复：22表合同引用补证、无fit守卫修复，沿用40 PASS检查，见 02_历史材料/03_定向补证与无fit修复/。
本轮：贯通来源/对象/时间/校准证据并生成逐方法屏蔽小批次，见 01_本轮报告与证据/。
这里复用各阶段已经完成的核验；打包本身只校验文件完整性，没有重新执行科学或工程测试。

三、当前审核重点
已通过：小样本原值和来源保留、严格MAG>50边界、逐方法独立屏蔽、新产物一致性检查。
仍受阻：根CCD与egs47版本绑定、实际曝光成员/权重/对象覆盖、逐历元校准与共享误差、规范对象身份与可靠标签。
历史下载账H仍UNKNOWN；科学数据下载保持阻塞。新的科学决策交用户转Astra Pro；不擅自降低门槛。
下一步只需根目录 NEXT_ACTIONS.txt 的五项材料；齐备后复用已有20源小批次核验资格，无需重洗全库。

四、本轮完整报告（以下原文引用）
============================================================
'''
overview += (CURRENT / 'HANDOFF_REPORT.txt').read_text(encoding='utf-8-sig')

payload['00_先读_只交这个包.txt'] = cover.encode('utf-8-sig')
payload['01_总报告与汇报材料.txt'] = overview.encode('utf-8-sig')
payload['NEXT_ACTIONS.txt'] = (CURRENT / 'NEXT_ACTIONS.txt').read_bytes()
payload['SOURCE_PACKAGES.json'] = json.dumps({'created_at': datetime.now(timezone(timedelta(hours=8))).isoformat(), 'scope': 'Local consolidation only; current report plus all four listed source packages', 'sources': provenance, 'historical_download_H': 'UNKNOWN', 'server_access_for_packaging': False, 'new_science_download': False, 'new_training': False}, ensure_ascii=False, indent=2).encode('utf-8')

manifest = [{'path': name, 'bytes': len(data), 'sha256': sha(data)} for name, data in sorted(payload.items())]
payload['FILE_MANIFEST.json'] = json.dumps({'scope': 'All payload files excluding FILE_MANIFEST.json and SHA256SUMS.txt to avoid self reference', 'files': manifest}, ensure_ascii=False, indent=2).encode('utf-8')
payload['SHA256SUMS.txt'] = ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(payload.items())).encode('utf-8')

archive = OUT / 'ZTF_交给dot审核_全部报告与汇报材料_20261015.zip'
with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as target:
    for name, data in payload.items():
        target.writestr(name, data)
with zipfile.ZipFile(archive) as target:
    assert target.testzip() is None
    assert len(target.namelist()) == len(payload)
    for name, data in payload.items():
        assert target.read(name) == data, name
    for entry in manifest:
        data = target.read(entry['path'])
        assert len(data) == entry['bytes'] and sha(data) == entry['sha256']
    for line in target.read('SHA256SUMS.txt').decode('utf-8').splitlines():
        digest, name = line.split('  ', 1)
        assert sha(target.read(name)) == digest

archive_sha = sha(archive.read_bytes())
(OUT / '总包核验回执.json').write_text(json.dumps({'status': 'PASS', 'archive': archive.name, 'bytes': archive.stat().st_size, 'sha256': archive_sha, 'files': len(payload), 'source_packages': len(provenance), 'source_sha256_and_crc': 'PASS', 'archive_crc': 'PASS', 'all_entry_byte_equality': 'PASS', 'manifest_and_checksums': 'PASS'}, ensure_ascii=False, indent=2), encoding='utf-8')
(OUT / (archive.name + '.sha256')).write_text(f'{archive_sha}  {archive.name}\n', encoding='utf-8')
print(json.dumps({'archive': str(archive), 'bytes': archive.stat().st_size, 'files': len(payload), 'sha256': archive_sha, 'verification': 'PASS'}, ensure_ascii=False))
