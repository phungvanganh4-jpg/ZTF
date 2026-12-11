"""Deterministic inventory + all-level checksum verification; no basename exclusions.

Run after all reports/screenshots are frozen. ZIP verification receipt is outside
the archive to avoid a self-hash cycle. Inner manifests are preserved verbatim.
"""
import hashlib
import io
import json
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
ARCHIVE = 'ZTF_S0-S1_定向补证与无fit修复_20261015.zip'
# EXACT root-relative paths. A nested SHA256SUMS.txt is never excluded.
ROOT_GENERATED = {ARCHIVE, 'SHA256SUMS.txt', 'LOCAL_MANIFEST.json', 'ZIP_VERIFICATION.json'}


def sha(data): return hashlib.sha256(data).hexdigest()


def encoded(obj): return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False).encode()


def safe_relative(base, rel):
    p = PurePosixPath(rel.replace('\\', '/'))
    assert not p.is_absolute() and '..' not in p.parts and ':' not in rel, ('UNSAFE_MANIFEST_PATH', rel)
    return (base/p).as_posix()


def validate_tree(files, namespace):
    checks = []
    for name, raw in sorted(files.items()):
        base = PurePosixPath(name).parent
        if PurePosixPath(name).name in ('SHA256SUMS.txt', 'PM_SHA256SUMS.txt'):
            for line in raw.decode('utf-8-sig').splitlines():
                expected, rel = line.split(maxsplit=1)
                target = safe_relative(base, rel.strip().lstrip('*'))
                assert target in files, ('MISSING_REFERENCED_FILE', namespace, name, target)
                assert sha(files[target]) == expected, ('SHA_MISMATCH', namespace, name, target)
                checks.append({'manifest': name, 'path': target, 'sha256': expected, 'status': 'PASS'})
        if PurePosixPath(name).name in ('LOCAL_MANIFEST.json', 'PM_PACKAGE_MANIFEST.json'):
            doc = json.loads(raw)
            for entry in doc['files']:
                target = safe_relative(base, entry['path'])
                assert target in files, ('MISSING_JSON_REFERENCE', namespace, name, target)
                assert len(files[target]) == entry['bytes'] and sha(files[target]) == entry['sha256'], ('JSON_MANIFEST_MISMATCH', namespace, target)
                checks.append({'manifest': name, 'path': target, 'sha256': entry['sha256'], 'status': 'PASS'})
        if name.endswith('.zip'):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                assert archive.testzip() is None, ('NESTED_ZIP_CRC', name)
                inner = {i.filename: archive.read(i) for i in archive.infolist() if not i.is_dir()}
                nested_checks = validate_tree(inner, namespace + '::' + name)
                checks.append({'nested_zip': name, 'entries': len(inner), 'checks': nested_checks, 'status': 'PASS'})
    return checks


def main():
    payload = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in ROOT.rglob('*') if p.is_file()
               and p.relative_to(ROOT).as_posix() not in ROOT_GENERATED and '__pycache__' not in p.parts}
    # Fail rather than silently include or omit unknown symlinks/external content.
    assert all(not p.is_symlink() for p in ROOT.rglob('*'))
    before = validate_tree(payload, 'local_payload_before_root_manifest')
    inner_path = 'source_package/ZTF_next_stage_decisions_20261015/SHA256SUMS.txt'
    assert len(payload[inner_path]) == 658 and sha(payload[inner_path]) == 'edbb22ad549c3b17558b19f89539a4c5989ee2c879ecfda9efa04393827a8f5a'
    (ROOT/'HIERARCHY_VERIFICATION.json').write_bytes(encoded({'status': 'PASS', 'scope': 'All embedded SHA and local JSON inventory references, including nested original ZIPs', 'checks': before}))
    payload['HIERARCHY_VERIFICATION.json'] = (ROOT/'HIERARCHY_VERIFICATION.json').read_bytes()
    manifest = {'scope': 'No science payload; current repair and clearly historical predecessor evidence',
                'files': [{'path': n, 'bytes': len(b), 'sha256': sha(b)} for n, b in sorted(payload.items())],
                'root_manifest_self_excluded': True, 'root_checksum_covers_manifest': True}
    payload['LOCAL_MANIFEST.json'] = encoded(manifest)
    payload['SHA256SUMS.txt'] = ''.join(f'{sha(b)}  {n}\n' for n, b in sorted(payload.items())).encode()
    for name in ('LOCAL_MANIFEST.json', 'SHA256SUMS.txt'):
        (ROOT/name).write_bytes(payload[name])
    with zipfile.ZipFile(ROOT/ARCHIVE, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, raw in sorted(payload.items()):
            item = zipfile.ZipInfo(name, date_time=(2026, 10, 15, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(item, raw)
    with zipfile.ZipFile(ROOT/ARCHIVE) as archive:
        assert archive.testzip() is None
        actual = {i.filename: archive.read(i) for i in archive.infolist()}
        assert actual == payload, 'ARCHIVE_PAYLOAD_NOT_IDENTICAL'
        checks = validate_tree(actual, 'final_zip')
    raw = (ROOT/ARCHIVE).read_bytes()
    receipt = {'status': 'PASS', 'archive': ARCHIVE, 'bytes': len(raw), 'sha256': sha(raw),
               'entries': len(actual), 'CRC': 'PASS', 'root_manifest_entries': len(manifest['files']),
               'root_checksum_entries': len(actual)-1, 'all_hierarchical_references': 'PASS',
               'restored_inner_checksum_bytes': len(actual[inner_path]), 'restored_inner_checksum_sha256': sha(actual[inner_path]),
               'verification_checks': checks, 'receipt_not_in_zip': 'Avoid self-hash cycle'}
    (ROOT/'ZIP_VERIFICATION.json').write_bytes(encoded(receipt))
    print(json.dumps({k: v for k, v in receipt.items() if k != 'verification_checks'}, ensure_ascii=False))


if __name__ == '__main__': main()
