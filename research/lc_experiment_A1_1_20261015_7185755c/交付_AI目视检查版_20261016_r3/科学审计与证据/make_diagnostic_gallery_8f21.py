"""Bounded display-only cutouts. No calibration, measurements, training or transfer.
Candidate image/catalog version binding and actual time support remain uncertified.
Run once, through the authorized in-app server terminal; output directory must be new.
"""
import collections, hashlib, io, json, math, pathlib, resource, struct, time, zlib, zipfile

ROOT = pathlib.Path(__file__).resolve().parent
assert str(ROOT) == 'REDACTED_LOCAL_PATH/ztf_lc_A1_1_20261015_7185755c'
OUT = ROOT / 'gallery_diagnostic_8f21'
assert not OUT.exists(), 'NEW_DIRECTORY_REQUIRED'
OUT.mkdir()
(OUT / 'assets').mkdir()
T0, C0 = time.monotonic(), time.process_time()
READ_CAP, OUTPUT_CAP = 6 * 1024 * 1024, 4 * 1024 * 1024
read_bytes = 0
written_bytes = 0
payloads = {}
parent_stats = {}
errors = []

class LimitStop(RuntimeError):
    pass

def take(f, n):
    global read_bytes
    if not 0 <= n <= READ_CAP - read_bytes:
        raise LimitStop('READ_LIMIT_STOP')
    b = f.read(n)
    read_bytes += len(b)
    if len(b) != n:
        raise RuntimeError('SHORT_READ')
    return b

def read_file(p):
    before = p.stat()
    with p.open('rb') as f:
        b = take(f, before.st_size)
    after = p.stat()
    assert (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
    return b

def write_file(name, b):
    global written_bytes
    if written_bytes + len(b) > OUTPUT_CAP:
        raise LimitStop('OUTPUT_LIMIT_STOP')
    with (OUT / name).open('xb') as f:
        f.write(b)
    written_bytes += len(b)
    payloads[name] = b

def dump(name, obj):
    write_file(name, json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2).encode('utf-8'))

def png_gray_alpha(gray, valid):
    # Row 0 at top is the highest FITS y. Alpha masks non-finite pixels.
    rgba = np.stack([gray[::-1], valid[::-1].astype('uint8') * 255], axis=2)
    raw = b''.join(b'\x00' + row.tobytes() for row in rgba)
    def chunk(t, b):
        return struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t+b) & 0xffffffff)
    compressed = zlib.compress(raw, 6)
    assert zlib.decompress(compressed) == raw
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', gray.shape[1], gray.shape[0], 8, 4, 0, 0, 0)) + chunk(b'IDAT', compressed) + chunk(b'IEND', b'')

try:
    import numpy as np
    from astropy.io.fits import Header
    from astropy.wcs import WCS

    pilot = json.loads(read_file(ROOT / 'ASSEMBLY_ORIGINAL_233_SERVER_ONLY.json').decode('utf-8'))
    products = json.loads(read_file(ROOT / 'PARENT_PRODUCT_EVIDENCE_SERVER_ONLY.json').decode('utf-8'))
    template = read_file(ROOT / 'gallery_diagnostic_template_8f21.html').decode('utf-8')
    slots = pilot['measurements']
    assert len(slots) == 420 and sum('raw' in r for r in slots) == 233
    rows = {(r['legacy_source_id'], r['epoch_var']): r for r in slots if 'raw' in r}
    headers = {r['var']: r['image_header'] for r in products}
    order = [18, 19, 14] + [s for s in range(20) if s not in (18, 19, 14)]
    data = dict(dataset_version='LC-PILOT-A1.1-CCD1-r-original233-7185755c',
                source_description='固定20源/21窗/原233条的候选图像诊断预览。图像与旧星表版本绑定、真实时间支持、物理身份均未认证。',
                source_ids=list(range(20)), display_order=order, real_image_count=0,
                completion='SERVER_ONLY_DIAGNOSTIC_PREVIEW', objects=[])
    cache = {}
    for sid in order:
        matched = sorted(v for (s, v) in rows if s == sid)
        assert 2 in matched
        cards = []
        for role, var in [('参考候选', 2), ('匹配索引起点候选（非已证实最早）', matched[0]), ('匹配索引终点候选（非已证实最晚）', matched[-1])]:
            r = rows[sid, var]
            if (sid, var) not in cache:
                assert len(cache) < 60
                card = dict(source_id=sid, var=var, image=None,
                            reason='候选图像尚未取得', image_status='NOT_GENERATED',
                            catalog_parent=r['parent_original'], cached_catalog=r['source_catalog'], catalog_hdu=r['hdu'],
                            original_row_zero_based=r['original_row_zero_based'],
                            reference_row_zero_based=r['reference_catalog_index'],
                            image_parent=headers[var]['path'], image_hdu=0,
                            catalog_image_version_binding='NOT_ESTABLISHED',
                            time_support=None, time_order='NOT_VERIFIED',
                            time_basis='仅沿用历史匹配的var索引，不能作为已证实的最早/最晚时间。',
                            alignment='未对齐', marker=None, proper_motion=None,
                            position_basis='原匹配行XWIN_WORLD/YWIN_WORLD数值投影到候选图像WCS；原星表与当前图像版本关系未证实，仅作位置附近诊断，不画目标标记。',
                            band='r（目录标签；不作实际输入证明）',
                            science_state='UNCERTIFIED', human_observation='未查看')
                try:
                    hrec = headers[var]
                    assert hrec['status'] == 'HEADER_READ'
                    path = pathlib.Path(hrec['path'])
                    assert path.name == 'ztf_coadd_WEIGHTED.fits'
                    assert str(path).startswith('REDACTED_LOCAL_PATH/egs47/AGN-curve/workspace_ccdid-1/r_coadd/var_')
                    st = path.stat()
                    expected = hrec['stat']
                    actual = (st.st_size, st.st_mtime_ns, st.st_ino)
                    assert actual == (expected['bytes'], expected['mtime_ns'], expected['inode']), 'PARENT_CHANGED_SINCE_HEADER'
                    h = Header.fromstring(''.join(hrec['cards']), sep='')
                    assert int(h['BITPIX']) == -32 and int(h['NAXIS']) == 2, 'UNSUPPORTED_IMAGE_FORMAT'
                    nx, ny = int(h['NAXIS1']), int(h['NAXIS2'])
                    offset = hrec['bytes_read']
                    assert offset % 2880 == 0 and offset + nx*ny*4 <= st.st_size
                    w = WCS(h).celestial
                    assert w.pixel_n_dim == 2 and w.world_n_dim == 2
                    assert str(w.wcs.ctype[0]).startswith('RA') and str(w.wcs.ctype[1]).startswith('DEC')
                    ra, dec = float(r['raw']['XWIN_WORLD']), float(r['raw']['YWIN_WORLD'])
                    assert math.isfinite(ra) and math.isfinite(dec) and 0 <= ra < 360 and -90 <= dec <= 90
                    x, y = [float(v) for v in w.all_world2pix([[ra, dec]], 0)[0]]
                    assert math.isfinite(x) and math.isfinite(y) and 0 <= x < nx and 0 <= y < ny, 'CENTER_OUTSIDE_IMAGE'
                    cx, cy = int(math.floor(x+0.5)), int(math.floor(y+0.5))
                    x0, x1 = max(0, cx-32), min(nx, cx+33)
                    y0, y1 = max(0, cy-32), min(ny, cy+33)
                    stripes = []
                    # Unbuffered ranged reads: never load/map a whole FITS image.
                    with path.open('rb', buffering=0) as f:
                        for yy in range(y0, y1):
                            f.seek(offset + (yy*nx+x0)*4)
                            stripes.append(take(f, (x1-x0)*4))
                    pixels = np.frombuffer(b''.join(stripes), dtype='>f4').astype('float64').reshape(y1-y0, x1-x0)
                    pixels = pixels*float(h.get('BSCALE', 1.0)) + float(h.get('BZERO', 0.0))
                    valid = np.isfinite(pixels)
                    assert int(valid.sum()) >= 4, 'INSUFFICIENT_FINITE_PIXELS'
                    lo, hi = [float(v) for v in np.percentile(pixels[valid], [1, 99.5])]
                    assert hi > lo, 'NO_DISPLAY_CONTRAST'
                    norm = np.zeros_like(pixels)
                    norm[valid] = np.clip((pixels[valid]-lo)/(hi-lo), 0, 1)
                    gray = np.rint(255*np.arcsinh(10*norm)/np.arcsinh(10)).astype('uint8')
                    b = png_gray_alpha(gray, valid)
                    name = 'assets/source_%02d_var_%02d.png' % (sid, var)
                    after = path.stat()
                    assert actual == (after.st_size, after.st_mtime_ns, after.st_ino), 'PARENT_CHANGED_DURING_READ'
                    parent_stats[str(path)] = list(actual)
                    write_file(name, b)
                    card.update(image=name, image_status='REAL_PIXELS_CANDIDATE_ASSOCIATION_UNCERTIFIED', reason=None,
                                cutout_center_zero_based=[x, y], bounds_zero_based_exclusive=[x0, x1, y0, y1],
                                size_pixels=[x1-x0, y1-y0], world_values_from_original_row=[ra, dec],
                                candidate_image_native_frame=str(w.wcs.radesys),
                                coordinate_frame_binding='NOT_CERTIFIED; numerical projection only',
                                display_stretch='per-cutout p1/p99.5 asinh(10*x); display only, not photometry',
                                display_bounds=[lo, hi], finite_pixels=int(valid.sum()),
                                image_sha256=hashlib.sha256(b).hexdigest(),
                                display_orientation='FITS x increases right; FITS y increases up; no sky-alignment claim',
                                png_bytes=len(b), parent_stat_unchanged=True)
                except LimitStop:
                    raise
                except Exception as exc:
                    card.update(image_status='MISSING', reason=type(exc).__name__+': '+str(exc))
                    errors.append(dict(source_id=sid, var=var, reason=card['reason']))
                cache[sid, var] = card
            cards.append(dict(cache[sid, var], role=role))
        data['objects'].append(dict(source_id=sid, reference_var=2, matched_epochs=len(matched), cards=cards,
                                    science_state='UNCERTIFIED: 候选图像仅供诊断；旧产品绑定/实际时间/物理身份未确认',
                                    physical_identity='NOT_EVALUATED', external_counterpart='NOT_CHECKED', label='UNKNOWN'))
    for p, expected in parent_stats.items():
        st = pathlib.Path(p).stat()
        assert [st.st_size, st.st_mtime_ns, st.st_ino] == expected, 'PARENT_CHANGED_END'
    data['real_image_count'] = sum(bool(c['image']) for c in cache.values())
    data['notice'] = '真实像素诊断预览：%d张独立小图。不能据此认证旧星表对应关系、真实时间、物理身份或训练资格；起终点仅为历史匹配索引顺序。图片未对齐且无精确目标标记。' % data['real_image_count']
    dump('GALLERY_METADATA_SERVER_ONLY.json', data)
    embedded = json.dumps(data, ensure_ascii=False, allow_nan=False).replace('<', '\\u003c')
    write_file('index.html', template.replace('__EMBEDDED_DATA__', embedded).encode('utf-8'))
    write_file('README.txt', ('这是候选叠加图真实像素的诊断预览，并非完整科学确认画廊。\n'
        '参考/索引起点/索引终点来自原20源匹配索引；真实时间和星表版本绑定未认证。\n'
        '不绘制猜测目标标记，不按未核实时间制作闪烁，不把未知自行当作零。\n'
        '物理身份仍NOT_EVALUATED；人工记录不能自动转为科学accepted。\n'
        '保持原dataset_version/source_ids以允许导入原人工记录；不覆盖任何旧记录。\n'
        'H仍UNKNOWN。未经下载预算核实或用户明确修改相关边界，包只能留服务器。\n').encode('utf-8'))
    manifest = {name: dict(bytes=len(b), sha256=hashlib.sha256(b).hexdigest()) for name,b in payloads.items()}
    dump('CHECKSUMS.json', manifest)
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, b in payloads.items():
            z.writestr(name, b)
    zb = zbuf.getvalue()
    with zipfile.ZipFile(io.BytesIO(zb)) as z:
        assert z.testzip() is None
        assert len([n for n in z.namelist() if n.endswith('.png')]) == data['real_image_count']
        for name, info in manifest.items():
            assert hashlib.sha256(z.read(name)).hexdigest() == info['sha256']
    write_file('ZTF_A1.1_real_candidate_gallery_8f21.zip', zb)
    summary = dict(status='SERVER_DIAGNOSTIC_GALLERY_READY', source_count=20,
                   unique_cutouts=data['real_image_count'], requested_unique_cutouts=len(cache),
                   populated_panels=sum(bool(c['image']) for o in data['objects'] for c in o['cards']),
                   missing=errors, cutout_sizes=[65,65],
                   archive_name='ZTF_A1.1_real_candidate_gallery_8f21.zip', archive_bytes=len(zb),
                   archive_sha256=hashlib.sha256(zb).hexdigest(), read_bytes_including_cache=read_bytes,
                   original_parent_files_read=len(parent_stats), parent_stat_checks_passed=True,
                   output_bytes_before_summary=written_bytes, zip_crc_and_hashes='PASS',
                   browser_visual_QA='NOT_PERFORMED_H_UNKNOWN', original_233_certification='UNCHANGED_UNCERTIFIED',
                   science_transfer=False, H='UNKNOWN', science_download_bytes_this_step=0,
                   training=False, new_measurements=0, original_files_written=False,
                   cpu_seconds=time.process_time()-C0, wall_seconds=time.monotonic()-T0,
                   maxrss_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                   reserved_cpu_total=645, reserved_controlled_wall_total=1115,
                   read_upper_total=14184375+2*1024*1024+READ_CAP)
    dump('GALLERY_DIAGNOSTIC_SUMMARY.json', summary)
    print(json.dumps(summary, ensure_ascii=True, allow_nan=False))
except Exception as exc:
    failure = dict(status='STOPPED', error=type(exc).__name__+': '+str(exc),
                   read_bytes=read_bytes, output_bytes=written_bytes, science_transfer=False, H='UNKNOWN')
    if not (OUT / 'FAILURE.json').exists():
        dump('FAILURE.json', failure)
    print(json.dumps(failure))
    raise
