from pathlib import Path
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
