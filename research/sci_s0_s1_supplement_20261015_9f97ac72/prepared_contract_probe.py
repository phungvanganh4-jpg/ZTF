"""PREPARED, NOT EXECUTED. Upload only into a new, budgeted server directory.

Launcher must use: timeout 60s prlimit --as=1073741824 --cpu=30 -- python3 -B SCRIPT
This is the only original source read; generated S1 cache is reused separately.
It never follows content pointers or opens FITS/scientific rows.
"""
import hashlib
import json
import os
import re
import resource
import time
from pathlib import Path

EXPECTED_BYTES = 688961
EXPECTED_SHA = '293df0ba79debcd2fa184aa27357b7cd8dee75024295423e74b4274e116040c7'
CONTRACT = Path('REDACTED_LOCAL_PATH/ztf_queued_20261015_nJDvJzDF/DATA_CONTRACT.json')
OLD = Path('REDACTED_LOCAL_PATH/ztf_sci_s0s1_20261015_5uk6a319')
CACHE = OLD/'S1_EVIDENCE.json'
CACHE_SHA = 'bb7e6dd69162bf0b29633b23915b5886a6d27a28ab9d34038cf641181b330632'
OUT = Path(__file__).resolve().parent
START_WALL, START_CPU = time.monotonic(), time.process_time()
LIMIT = 16*1024*1024


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def stat(path):
    value = path.stat()
    return {'bytes': value.st_size, 'mtime_ns': value.st_mtime_ns, 'inode': value.st_ino, 'device': value.st_dev}


def directory_bytes(directory):
    # Flat, already-created artifact directory only; never enumerate scientific trees.
    entries = list(directory.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in entries), 'UNEXPECTED_ARTIFACT_DIRECTORY_ENTRY')
    return sum(p.stat().st_size for p in entries)


def free_bytes():
    value = os.statvfs(OUT)
    return value.f_bavail * value.f_frsize


def write_new(name, value):
    raw = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode()
    require(free_bytes() >= 10*1024**3, 'FREE_DISK_BELOW_10GIB')
    require(directory_bytes(OLD) + directory_bytes(OUT) + len(raw) <= LIMIT, 'OUTPUT_BUDGET')
    with (OUT/name).open('xb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return {'path': name, 'bytes': len(raw), 'sha256': sha(raw)}


def walk(value, pointer=''):
    if isinstance(value, dict):
        for key, child in value.items():
            escaped = str(key).replace('~', '~0').replace('/', '~1')
            yield from walk(child, pointer+'/'+escaped)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from walk(child, pointer+'/'+str(i))
    else:
        yield pointer or '/', value


def main():
    require(OUT.parent == Path('REDACTED_LOCAL_PATH/') and OUT.name.startswith('ztf_s0s1_repair_'), 'UNIQUE_OUTPUT_DIRECTORY_REQUIRED')
    require(OUT != OLD and OUT != CONTRACT.parent, 'OLD_DIRECTORY_WRITE_FORBIDDEN')
    require(0 < resource.getrlimit(resource.RLIMIT_AS)[0] <= 1073741824 and
            0 < resource.getrlimit(resource.RLIMIT_CPU)[0] <= 30, 'MISSING_HARD_LIMITS')
    require(free_bytes() >= 10*1024**3, 'FREE_DISK_BELOW_10GIB')
    before = stat(CONTRACT)
    require(before['bytes'] == EXPECTED_BYTES, 'SOURCE_SIZE_CHANGED_STOP_BEFORE_READ')
    with CONTRACT.open('rb') as stream:
        raw = stream.read(EXPECTED_BYTES)  # sole read, not reread for hashing/JSON
    after = stat(CONTRACT)
    digest = sha(raw)
    read_result = {'scope': 'FULL_CONTRACT_ONLY_NOT_SCIENTIFIC_FILES_REVALIDATION', 'source': str(CONTRACT),
        'stat_before': before, 'stat_after': after, 'range': [0, len(raw)], 'bytes_read': len(raw),
        'sha256': digest, 'expected_sha256': EXPECTED_SHA, 'hash_equal': digest == EXPECTED_SHA,
        'stat_equal': before == after, 'source_bytes_predecessor': 306333,
        'source_bytes_cumulative': 306333+len(raw), 'source_paths_cumulative': 20,
        'other_oversize_exceptions': [], 'science_rows': 0, 'new_fits_headers': 0, 'science_downloads': 0}
    artifacts = [write_new('CONTRACT_READ_RESULT.json', read_result)]
    require(before == after and len(raw) == EXPECTED_BYTES, 'SOURCE_CHANGED_DURING_READ')
    require(digest == EXPECTED_SHA, 'CONTRACT_VERSION_CHANGED_STOP')
    data = json.loads(raw)
    selected_headers = ('CTYPE1','CTYPE2','CUNIT1','CUNIT2','RADESYS','RADECSYS','EQUINOX','MJD-OBS',
                        'DATE-OBS','FILTER','FILTERID','CRVAL1','CRVAL2','CRPIX1','CRPIX2','TIMESYS',
                        'PHOTZP','MAGZP','ZP','FLXSCALE','EXPTIME','ORIGIN','HISTORY')
    file_view = []
    for index, entry in enumerate(data.get('files', [])):
        view = {key: value for key, value in entry.items() if key not in ('header','dtype','segments')}
        view['json_pointer'] = '/files/'+str(index)
        view['dtype'] = entry.get('dtype')
        view['selected_header_fields'] = {key: entry.get('header',{}).get(key) for key in selected_headers if key in entry.get('header',{})}
        view['all_header_keys'] = list(entry.get('header',{}))
        file_view.append(view)
    artifacts.append(write_new('CONTRACT_REVIEW_SUMMARY.json', {
        'scope': 'REFERENCE_VIEW_OF_HASH_VERIFIED_CONTRACT_NOT_NEW_SCIENCE_VERIFICATION',
        'source': str(CONTRACT), 'source_sha256': digest,
        'top_level_keys': list(data),
        'top_level_values_except_files_columns': {key:value for key,value in data.items() if key not in ('files','columns_by_file')},
        'file_count': len(file_view), 'row_sum': sum(entry['rows'] for entry in data.get('files',[])),
        'column_record_count': len(data.get('columns_by_file',[])),
        'first_file_columns': [entry for entry in data.get('columns_by_file',[]) if entry.get('file_id') == 0],
        'files': file_view}))
    cache_before = stat(CACHE)
    require(cache_before['bytes'] == 347379, 'CACHE_VERSION_SIZE_CHANGED')
    with CACHE.open('rb') as stream:
        cache_raw = stream.read(347379)
    require(stat(CACHE) == cache_before and sha(cache_raw) == CACHE_SHA, 'CACHE_VERSION_CHANGED')
    cache = json.loads(cache_raw)
    # Index exact original JSON pointers/raw values, rather than inferred science facts.
    patterns = {
        'version_stat_columns': r'(?i)(version|stat|mtime|inode|device|sha256|column|schema|tform|tunit|ttype|naxis|row_width)',
        'lineage': r'(?i)(source|origin|lineage|parent|input|generator|command|copy|pipeline)',
        'astrometry_filter': r'(?i)(wcs|ctype|crval|crpix|radesys|radecsys|equinox|epoch|date-obs|mjd-obs|filter|band)',
        'windows': r'(?i)(window|exposure|member|weight|start_jd|end_jd|timescale|opportunit)',
        'photometry': r'(?i)(calib|zero_mag|zeropoint|zero_point|covarian|noise|photometr|flux)',
        'identity_labels': r'(?i)(object_id|source_id|canonical|label|class_star|ra_world|dec_world|x_world|y_world)'}
    leaves = list(walk(data))
    extracted = {category: [{'json_pointer': pointer, 'raw_value': value} for pointer, value in leaves
                            if re.search(pattern, pointer)] for category, pattern in patterns.items()}
    artifacts.append(write_new('CONTRACT_POINTER_INDEX.json', {
        'source_sha256': digest, 'scope': 'EXACT_POINTERS_AND_RAW_SCALAR_VALUES_NOT_APPROVAL',
        'top_level_structure': {k: type(v).__name__ for k, v in data.items()} if isinstance(data, dict) else type(data).__name__,
        'total_scalar_leaves': len(leaves), 'groups': extracted,
        'missing_category_meaning': 'No matched pointer, not proof that evidence does not exist elsewhere'}))
    pointers = []
    for record in cache['evidence']:
        if 'text' not in record:
            continue
        text = record['text']
        for line_no, line in enumerate(text.splitlines(), 1):
            # Observed references only, do not dereference any path.
            if re.search(r'(?i)(/data/|calibration_gate|source_root|start_jd|end_jd|num_g|num_r|CTYPE|RADESYS|FILTER|candidate)', line):
                pointers.append({'record_id': record['id'], 'source_path': record['path'], 'line': line_no, 'raw_line': line})
    artifacts.append(write_new('CACHED_POINTER_INDEX.json', {'cache': str(CACHE), 'sha256': CACHE_SHA,
        'cache_bytes_reused': len(cache_raw), 'original_source_bytes_reread': 0, 'records': pointers,
        'note': 'Reuse of already-read generated cache; not a new original-source read or new science approval.'}))
    artifacts.append(write_new('PROBE_SUMMARY.json', {'status': 'CONTRACT_VERSION_VERIFIED_REVIEW_POINTER_INDEX_NEXT',
        'read_result': read_result, 'pointer_counts': {k: len(v) for k, v in extracted.items()},
        'cached_pointer_lines': len(pointers), 'source_text_cumulative': 995294,
        'free_bytes': free_bytes(), 'cpu_seconds': time.process_time()-START_CPU,
        'wall_seconds': time.monotonic()-START_WALL, 'maxrss_KiB': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'does_not_prove_all_science_files': True, 'new_labels': 0, 'fits': 0}))
    manifest = write_new('PROBE_MANIFEST.json', {'files': artifacts, 'excludes': ['PROBE_MANIFEST.json', 'uploaded script and external launcher logs']})
    print(json.dumps({'status': 'COMPLETE', 'contract_sha256': digest, 'source_text_cumulative': 995294,
                      'pointer_counts': {k: len(v) for k, v in extracted.items()}, 'manifest': manifest,
                      'old_plus_new_artifact_bytes': directory_bytes(OLD)+directory_bytes(OUT)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
