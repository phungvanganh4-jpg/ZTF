"""Frozen S18-METHOD-v1.3 numerical statistics; no pixel IO or A0 remeasurement.

Compatible with Python 3.9 and NumPy already installed on the science server.
Every missing scientific support flag is treated as unknown, never as approval.
"""
import csv
import json
import math
import pickle
import warnings
from pathlib import Path

import numpy as np

METHODS = ('A1', 'A2', 'P1')
NBOOT = 1000
REF = 2
K_MAG = 2.5 / np.log(10.)
K_FLUX = .4 * np.log(10.)


def finite(value, default=np.nan):
    try:
        x = float(value)
        return x if np.isfinite(x) else default
    except (ValueError, TypeError):
        return default


def truth(value):
    return value is True or (isinstance(value, (str, int, np.bool_)) and str(value).lower() in ('true', '1', 'pass', 'yes'))


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, np.ndarray)):
        return [clean(v) for v in value]
    if isinstance(value, (np.floating, float)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def write_json(path, data):
    Path(path).write_text(json.dumps(clean(data), ensure_ascii=False, indent=2), encoding='utf-8')


def write_csv(path, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with Path(path).open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        for row in rows:
            c = clean(row)
            w.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in c.items()})


def save_stat_checkpoint(path, payload):
    """Atomically publish only a completed stage; no pixel arrays are included."""
    path = Path(path)
    tmp = path.with_name(path.name + '.writing')
    with tmp.open('wb') as f:
        pickle.dump(payload, f, protocol=4)
    tmp.replace(path)


def load_stat_checkpoint(path, config):
    """Checkpoints belong to this fixed run; changed inputs must not silently reuse them."""
    with Path(path).open('rb') as f:
        payload = pickle.load(f)
    if payload.get('config') != config:
        raise ValueError('Fixed-run statistics checkpoint/config mismatch: ' + str(path))
    return payload


def med(x, axis=None):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        return np.nanmedian(x, axis=axis)


def mad(x):
    a = np.asarray(x, float)
    return float(1.4826 * med(np.abs(a - med(a)))) if np.any(np.isfinite(a)) else np.nan


def interval(x):
    a = np.asarray(x, float)
    a = a[np.isfinite(a)]
    return np.percentile(a, [2.5, 97.5]) if len(a) >= 2 else np.array([np.nan, np.nan])


def bound(x):
    ci = interval(x)
    return float(np.max(np.abs(ci))) if np.all(np.isfinite(ci)) else np.nan


def std(x):
    a = np.asarray(x, float)
    a = a[np.isfinite(a)]
    return float(np.std(a, ddof=1)) if len(a) >= 2 else np.nan


def window(row):
    return int(row.get('window', row.get('window_var', -1)))


def oid(row):
    if str(row.get('role', '')).upper() == 'TARGET' or str(row.get('object_id', '')).upper() == 'TARGET':
        return 120
    return int(row.get('object_id', row.get('control_id', -1)))


def model(row):
    x = str(row.get('model_fold', 'ALL')).upper()
    return 3 if x == 'ALL' else int(x)


def basic_valid(row):
    f = finite(row.get('flux'))
    mag_ok = not (f > 0 and -K_MAG * np.log(f) > 50.)
    return truth(row.get('valid', False)) and np.isfinite(f) and finite(row.get('sigma_formal')) > 0 and mag_ok


def zero_valid(row):
    f, s = finite(row.get('flux')), finite(row.get('sigma_formal'))
    return basic_valid(row) and truth(row.get('original_quality_pass', False)) and finite(row.get('snr_win', row.get('SNR_WIN'))) > 20 and f / s > 20


def cov_pairwise(arr):
    """Retain NaNs for unsupported windows, plus an explicit pair draw-count matrix."""
    arr = np.asarray(arr, float)
    n = arr.shape[1]
    c = np.full((n, n), np.nan)
    count = np.zeros((n, n), int)
    for a in range(n):
        for b in range(a, n):
            good = np.isfinite(arr[:, a]) & np.isfinite(arr[:, b])
            count[a, b] = count[b, a] = int(good.sum())
            if good.sum() >= 2:
                c[a, b] = c[b, a] = float(np.cov(arr[good, a], arr[good, b], ddof=1)[0, 1])
    return c, count


def method_arrays(rows, meth, folds):
    lookup = {(window(r), model(r), oid(r)): dict(r) for r in rows if r.get('method') == meth}
    if meth in ('A1', 'A2'):
        for (v, g, s), row in list(lookup.items()):
            if g == 3:
                for h in range(3):
                    lookup.setdefault((v, h, s), dict(row, model_fold=str(h)))
    flux = np.full((21, 4, 121), np.nan)
    sig = flux.copy()
    valid = np.zeros_like(flux, dtype=bool)
    zvalid = valid.copy()
    ap = flux.copy()
    for (v, g, s), row in lookup.items():
        if 0 <= v < 21 and 0 <= g < 4 and 0 <= s < 121:
            flux[v, g, s] = finite(row.get('flux'))
            sig[v, g, s] = finite(row.get('sigma_formal'))
            valid[v, g, s] = basic_valid(row)
            zvalid[v, g, s] = s < 100 and zero_valid(row)
            small, large = finite(row.get('ap_small')), finite(row.get('ap_large'))
            if truth(row.get('ap_valid', False)) and small > 0 and large > 0 and zvalid[v, g, s]:
                ap[v, g, s] = large / small
    return lookup, flux, sig, valid, zvalid, ap


def calibration_for_method(rows, meth, folds, ids, output_dir):
    lookup, flux, sig, valid, zv, aprat = method_arrays(rows, meth, folds)
    ac = np.ones((21, 4))
    acboot = np.ones((NBOOT, 21, 4))
    acn = np.zeros((21, 4), int)
    if meth in ('A1', 'A2'):
        for v in range(21):
            for g in range(4):
                train = np.ones(100, bool) if g == 3 else folds != g
                a = np.where(train, aprat[v, g, :100], np.nan)
                ac[v, g] = med(a)
                acn[v, g] = int(np.isfinite(a).sum())
                acboot[:, v, g] = med(a[ids], axis=1)
    corrected = flux * ac[:, :, None]
    corrected_sig = sig * np.abs(ac[:, :, None])
    d = np.full((21, 4, 100), np.nan)
    dbase = d.copy()
    for v in range(21):
        for g in range(4):
            good = zv[v, g, :100] & zv[REF, g, :100]
            if np.isfinite(ac[v, g]) and np.isfinite(ac[REF, g]):
                dbase[v, g, good] = -K_MAG * np.log(flux[v, g, :100][good] / flux[REF, g, :100][good])
                d[v, g, good] = dbase[v, g, good] - K_MAG * np.log(ac[v, g] / ac[REF, g])
    zboot = np.full((NBOOT, 21), np.nan)
    oofboot = zboot.copy()
    fcalboot = zboot.copy()
    groupboot = np.full((NBOOT, 21, 3), np.nan)
    z = np.full(21, np.nan)
    residuals = np.full((21, 100), np.nan)
    metrics = []
    ff = folds[ids]
    for v in range(21):
        good = np.isfinite(d[v, 3])
        n = int(good.sum())
        fc = [int(np.sum(good & (folds == g))) for g in range(3)]
        fold_counts = []
        for g in range(3):
            fg = np.isfinite(d[v, g])
            fold_counts.append({'fold': g, 'test': int(np.sum(fg & (folds == g))), 'train': int(np.sum(fg & (folds != g)))})
        count_pass = n >= 30 and all(c['test'] >= 5 and c['train'] >= 20 for c in fold_counts)
        z[v] = med(d[v, 3])
        shift = -K_MAG * np.log(acboot[:, v, 3] / acboot[:, REF, 3])
        zboot[:, v] = med(dbase[v, 3][ids], axis=1) + shift
        rb = np.full((NBOOT, 100), np.nan)
        groupmeds = []
        for g in range(3):
            train = np.isfinite(d[v, g]) & (folds != g)
            test = np.isfinite(d[v, g]) & (folds == g)
            tz = med(d[v, g][train])
            residuals[v, test] = d[v, g][test] - tz
            groupmeds.append(med(residuals[v, test]))
            vals = dbase[v, g][ids]
            tr = np.where(ff != g, vals, np.nan)
            te = np.where(ff == g, vals, np.nan)
            trainz = med(tr, axis=1)
            rr = te - trainz[:, None]
            # Both train and test use identical fold aperture factor; it cancels.
            rb = np.where(np.isfinite(rr), rr, rb)
            groupboot[:, v, g] = med(rr, axis=1)
        oofboot[:, v] = med(rb, axis=1)
        se = std(zboot[:, v])
        scatter = mad(d[v, 3])
        obound = bound(oofboot[:, v])
        inverse_ci = np.array([np.nan, np.nan])
        inverse_boot = np.full(NBOOT, np.nan)
        ref_f = corrected[REF, 3, :100]
        inv = np.where(good & (ref_f > 0), 1 / ref_f, np.nan)
        if np.isfinite(inv).sum() >= 3:
            span = np.nanmax(inv) - np.nanmin(inv)
            if span > 0:
                xx = (inv - med(inv)) / span
                xb, yb = xx[ids], d[v, 3][ids]
                ok = np.isfinite(xb) & np.isfinite(yb)
                nn = ok.sum(axis=1)
                xm = np.nansum(np.where(ok, xb, np.nan), axis=1) / np.maximum(nn, 1)
                ym = np.nansum(np.where(ok, yb, np.nan), axis=1) / np.maximum(nn, 1)
                dx, dy = xb - xm[:, None], yb - ym[:, None]
                den = np.nansum(np.where(ok, dx * dx, np.nan), axis=1)
                num = np.nansum(np.where(ok, dx * dy, np.nan), axis=1)
                use = (nn >= 3) & (den > 0)
                inverse_boot[use] = num[use] / den[use]
                inverse_ci = interval(inverse_boot)
        additive_bad = bool(np.all(np.isfinite(inverse_ci)) and (inverse_ci[0] > .01 or inverse_ci[1] < -.01))
        reasons = []
        if n < 30:
            reasons.append('N_CONTROLS_BELOW_30')
        if any(c['test'] < 5 or c['train'] < 20 for c in fold_counts):
            reasons.append('FIXED_FOLD_TEST_LT5_OR_TRAIN_LT20')
        for key, value, limit in [('SCATTER', scatter, .03), ('SE_Z', se, .005), ('OOF_MEDIAN_95_BOUND', obound, .01)]:
            if not np.isfinite(value):
                reasons.append(key + '_UNAVAILABLE')
            elif value > limit:
                reasons.append(key + '_ABOVE_' + str(limit))
        if any(not np.isfinite(x) or abs(x) > .01 for x in groupmeds):
            reasons.append('GROUP_MEDIAN_UNAVAILABLE_OR_ABS_ABOVE_0.01')
        if additive_bad:
            reasons.append('SIGNIFICANT_BRIGHTNESS_OR_ADDITIVE_RESPONSE')
        if np.isfinite(zboot[:, v]).sum() != NBOOT:
            reasons.append('JOINT_BOOTSTRAP_NOT_ALL_1000_DRAWS_COMPUTABLE')
        calpass = count_pass and not reasons
        status = 'PASS_NUMERICAL_CALIBRATION' if calpass else ('FAIL_INSUFFICIENT_CONTROLS_OR_FOLDS' if not count_pass else 'FAIL_PRECISION_OR_PREDICTION')
        if additive_bad:
            status = 'FAIL_SIGNIFICANT_BRIGHTNESS_OR_ADDITIVE_RESPONSE'
        if v == REF:
            z[v] = 0.
            zboot[:, v] = 0.
            status = 'REFERENCE_SCALE_ONLY'
            reasons = []
            se = 0.
        if not np.isfinite(flux[v, 3, 120]):
            target_scalar = np.nan
        else:
            target_scalar = flux[v, 3, 120]
        fcalboot[:, v] = target_scalar * acboot[:, v, 3] * np.power(10., .4 * zboot[:, v])
        metrics.append({'window_var': v, 'method': meth, 'n_controls': n, 'fold_counts': fc,
                        'fold_model_counts': fold_counts, 'CAL_STATUS': status, 'z': z[v] if (calpass or v == REF) else np.nan,
                        'SE_z': se, 'z_estimate_diagnostic': z[v], 'scatter_mag': scatter,
                        'oof_scatter_mag': mad(residuals[v]), 'oof_bias_95_upper': obound,
                        'group_medians': groupmeds, 'group_intervals': [interval(groupboot[:, v, g]) for g in range(3)],
                        'inverse_flux_slope_ci': inverse_ci, 'nonmultiplicative_response_status': 'SIGNIFICANT_RESPONSE_WARNING' if additive_bad else 'NO_SIGNIFICANT_RESPONSE_DETECTED_NOT_PROOF',
                        'scalar_diagnostic_allowed': not additive_bad, 'aperture_correction': ac[v, 3],
                        'aperture_correction_training_count': int(acn[v, 3]), 'bootstrap_draws': NBOOT,
                        'bootstrap_valid_draws': int(np.isfinite(zboot[:, v]).sum()), 'failure_reasons': reasons})
        print('V13_CAL', meth, v, n, status, flush=True)
    cdiag, cn = cov_pairwise(zboot)
    cscience = cdiag.copy()
    passed = np.array([m['CAL_STATUS'] in ('PASS_NUMERICAL_CALIBRATION', 'REFERENCE_SCALE_ONLY') for m in metrics])
    cscience[~passed, :] = np.nan
    cscience[:, ~passed] = np.nan
    cfc, cfn = cov_pairwise(fcalboot)
    out = Path(output_dir) / 'CALIBRATION_COVARIANCE'
    out.mkdir(parents=True, exist_ok=True)
    for suffix, a in [('C_z_diagnostic', cdiag), ('C_z_scientific', cscience), ('C_z_pair_draw_counts', cn), ('z_joint_bootstrap', zboot), ('identity_draws', ids), ('aperture_correction_bootstrap', acboot), ('target_calibration_only_covariance_diagnostic', cfc), ('target_calibration_only_pair_draw_counts', cfn)]:
        np.save(str(out / (meth + '_' + suffix + '.npy')), a)
    return {'lookup': lookup, 'flux': flux, 'sig': sig, 'valid': valid, 'zvalid': zv,
            'ac': ac, 'acboot': acboot, 'corrected': corrected, 'corrected_sig': corrected_sig,
            'd': d, 'residuals': residuals, 'z': z, 'zboot': zboot, 'fcalboot': fcalboot,
            'metrics': metrics, 'groupboot': groupboot}


def block_boot_median(values, block_ids, rng):
    """One 1000-replicate spatial-cluster resampling; pixels are not independent draws."""
    values = np.asarray(values, float)
    good = np.isfinite(values)
    keys = np.asarray([str(x) for x in block_ids])
    unique = sorted(set(keys[good]))
    if len(unique) < 2:
        return np.full(NBOOT, np.nan), len(unique)
    groups = [values[good & (keys == k)] for k in unique]
    draw = rng.randint(0, len(groups), size=(NBOOT, len(groups)))
    return np.array([med(np.concatenate([groups[j] for j in d])) for d in draw]), len(unique)


def position_bias_summary(opportunities, rng):
    """Position perturbation response on existing scenes, with no survivor filtering.

    Every matched-condition scene is an opportunity, including unsuccessful or
    boundary-censored probes. One unsupported scene leaves that level uncertified.
    Offsets must come from other spatial blocks, never from that same weak image.
    """
    per_level = []
    for level in (0, 1, 2):
        rr = [r for r in opportunities if int(r.get('level', -1)) == level]
        good = []
        rejected_reasons = {}
        for r in rr:
            why = None
            if not truth(r.get('position_response_supported', False)):
                why = str(r.get('position_response_reason', 'POSITION_PROBE_UNSUPPORTED_OR_CENSORED'))
            elif not truth(r.get('independent_template', False)):
                why = 'INJECTION_RECOVERY_TEMPLATE_NOT_INDEPENDENT'
            elif r.get('position_probe_source') != 'OTHER_SPATIAL_BLOCK_INJECTION_CENTROID_ERROR':
                why = 'POSITION_OFFSET_PROVENANCE_NOT_OTHER_SPATIAL_BLOCK'
            elif not np.isfinite(finite(r.get('position_response_ratio'))):
                why = 'POSITION_RESPONSE_RATIO_NONFINITE'
            elif not all(np.isfinite(finite(r.get(k))) for k in ('position_probe_dx', 'position_probe_dy')):
                why = 'POSITION_PROBE_OFFSET_MISSING'
            elif r.get('spatial_block', 'UNKNOWN') == 'UNKNOWN':
                why = 'POSITION_SPATIAL_BLOCK_MISSING'
            if why is not None:
                rejected_reasons[why] = rejected_reasons.get(why, 0) + 1
            else:
                good.append(r)
        values = [finite(r.get('position_response_ratio')) for r in good]
        blocks = [r['spatial_block'] for r in good]
        nblocks = len(set(str(x) for x in blocks))
        pb = np.nan
        point = med(values)
        bias = -K_MAG * np.log(point) if point > 0 else np.nan
        if not rr or len(good) != len(rr) or nblocks < 2:
            status = 'UNSUPPORTED'
        else:
            boot_ratio, nblocks = block_boot_median(values, blocks, rng)
            if not np.isfinite(boot_ratio).all():
                status = 'UNSUPPORTED'
            elif not np.all(boot_ratio > 0):
                status = 'FAIL_NONPOSITIVE_RESPONSE'
            else:
                pb = bound(-K_MAG * np.log(boot_ratio))
                status = 'PASS' if np.isfinite(pb) and pb <= .01 else 'FAIL_BOUND_ABOVE_0.01'
        per_level.append({'level': level, 'opportunity_count': len(rr), 'supported_count': len(good),
                          'failed_or_censored_count': len(rr) - len(good), 'spatial_block_count': nblocks,
                          'nonpositive_supported_ratios': int(np.sum(np.asarray(values) <= 0)),
                          'bias_mag': bias, 'bound_95_mag': pb, 'status': status,
                          'unsupported_reason_counts': rejected_reasons})
    statuses = [r['status'] for r in per_level]
    pbound = max(r['bound_95_mag'] for r in per_level) if all(np.isfinite(r['bound_95_mag']) for r in per_level) else np.nan
    if any(s.startswith('FAIL') for s in statuses):
        status = 'FAIL'
    elif all(s == 'PASS' for s in statuses):
        status = 'PASS'
    else:
        status = 'UNSUPPORTED'
    return {'position_bias_bound_95_mag': pbound, 'position_bias_status': status,
            'position_bias_validated': status == 'PASS', 'position_bias_levels': per_level,
            'position_probe_opportunities': sum(r['opportunity_count'] for r in per_level),
            'position_probe_supported': sum(r['supported_count'] for r in per_level),
            'position_probe_failed_or_censored': sum(r['failed_or_censored_count'] for r in per_level)}


def noise_transfer(meth, cal, rows, injections, blanks, rng, check_ids):
    outputs = []
    lookup = cal['lookup']
    refcheck = cal['corrected'][REF, 3, 100:120]
    for v in range(21):
        metric = cal['metrics'][v]
        target = lookup.get((v, 3, 120), {})
        ac = cal['ac'][v, 3]
        bs = [r for r in blanks if r.get('method') == meth and window(r) == v and truth(r.get('valid', False)) and truth(r.get('supports_target_conditions', False))]
        ins = [r for r in injections if r.get('method') == meth and window(r) == v and truth(r.get('valid', False)) and truth(r.get('independent_template', False)) and truth(r.get('supports_target_conditions', False))]
        position_opportunities = [r for r in injections if r.get('method') == meth and window(r) == v and truth(r.get('supports_target_conditions', False))]
        posbias = position_bias_summary(position_opportunities, rng)
        bvals = [finite(r.get('flux')) * cal['ac'][v, model(r)] for r in bs]
        bblocks = [r.get('spatial_block', 'UNKNOWN') for r in bs]
        # Do not silently fabricate independent blocks when metadata are missing.
        if any(x == 'UNKNOWN' for x in bblocks):
            bblocks = ['UNKNOWN'] * len(bblocks)
        empirical = mad(bvals)
        bboot, nb = block_boot_median(bvals, bblocks, rng)
        responses, blocks, unpaired, levels = [], [], [], []
        for r in ins:
            expected = finite(r.get('input_flux'))
            experiment_ac = cal['ac'][v, model(r)]
            paired = (finite(r.get('recovered_flux')) - finite(r.get('blank_flux'))) * experiment_ac
            if expected > 0 and np.isfinite(paired):
                # Keep signed recovery responses. Taking logs only of positive
                # realizations would condition on apparent success and bias recovery.
                responses.append(paired / expected)
                blocks.append(r.get('spatial_block', 'UNKNOWN'))
                unpaired.append(finite(r.get('recovered_flux')) * experiment_ac - expected)
                levels.append(int(r.get('level', -1)))
        if any(x == 'UNKNOWN' for x in blocks):
            blocks = ['UNKNOWN'] * len(blocks)
        # Keep brightness levels separate; cancellation across levels cannot create PASS.
        levelbounds, levelbias, levelwidth = [], [], []
        for level in (0, 1, 2):
            ix = [i for i, x in enumerate(levels) if x == level]
            boot_ratio, nblock = block_boot_median([responses[i] for i in ix], [blocks[i] for i in ix], rng)
            if np.isfinite(boot_ratio).all() and np.all(boot_ratio > 0):
                boot_mag = -K_MAG * np.log(boot_ratio)
                levelbounds.append(bound(boot_mag))
            else:
                levelbounds.append(np.nan)
            point_ratio = med([responses[i] for i in ix])
            levelbias.append(-K_MAG * np.log(point_ratio) if point_ratio > 0 else np.nan)
            levelwidth.append(mad([unpaired[i] for i in ix]))
        injbound = max(levelbounds) if all(np.isfinite(x) for x in levelbounds) else np.nan
        cpairs = np.full(20, np.nan)
        actual_checks = []
        for j, sid in enumerate(range(100, 120)):
            r, rr = lookup.get((v, 3, sid), {}), lookup.get((REF, 3, sid), {})
            f, fr = cal['corrected'][v, 3, sid], cal['corrected'][REF, 3, sid]
            if basic_valid(r) and basic_valid(rr) and fr > 0 and truth(r.get('original_quality_pass', False)) and truth(rr.get('original_quality_pass', False)):
                # Checks are not reselected for small residuals or interpreted as known constants.
                actual_checks.append(sid)
                if truth(r.get('supports_target_conditions', False)) and truth(rr.get('supports_target_conditions', False)):
                    cpairs[j] = (f / fr) * np.power(10., .4 * cal['z'][v])
        checkdraw = med(cpairs[check_ids], axis=1)
        # Propagate check aperture scaling jointly; its current-image component
        # cancels the corresponding zero-point nuisance rather than counting twice.
        checkdraw *= (cal['acboot'][:, v, 3] / cal['acboot'][:, REF, 3]) / (cal['ac'][v, 3] / cal['ac'][REF, 3])
        # Incorporate the same shared-reference zero nuisance, once.
        checkdraw *= np.power(10., .4 * (cal['zboot'][:, v] - cal['z'][v]))
        goodcheckdraw = checkdraw[np.isfinite(checkdraw)]
        checkbound = bound(-K_MAG * np.log(goodcheckdraw)) if np.isfinite(cpairs).sum() >= 2 and len(goodcheckdraw) >= 2 and np.all(goodcheckdraw > 0) else np.nan
        psys = finite(target.get('position_systematic_bound_flux'))
        msys = finite(target.get('model_systematic_bound_flux'))
        tf = cal['corrected'][v, 3, 120]
        if meth == 'P1':
            other = cal['corrected'][v, :3, 120]
            if np.isfinite(other).all() and np.isfinite(tf):
                empirical_model = float(np.max(np.abs(other - tf)))
                msys = max(msys, empirical_model) if np.isfinite(msys) else empirical_model
        else:
            # Variation of training-only aperture correction is propagated in joint bootstrap.
            # Also retain the fixed-fold model spread as a conservative bound;
            # it is not independently added in quadrature to that bootstrap.
            psys = psys * abs(ac) if np.isfinite(psys) else psys
            msys = msys * abs(ac) if np.isfinite(msys) else msys
            other = cal['corrected'][v, :3, 120]
            if np.isfinite(other).all() and np.isfinite(tf):
                empirical_model = float(np.max(np.abs(other - tf)))
                msys = max(msys, empirical_model) if np.isfinite(msys) else empirical_model
        # Position is now constrained by the actual independent-offset experiment.
        # Keep the older sensitivity bound as a diagnostic, without counting the
        # same position effect twice in either a variance sum or the transfer gate.
        position_diagnostic_mag = K_MAG * abs(psys) / abs(tf) if np.isfinite(tf) and tf != 0 and np.isfinite(psys) else np.nan
        sysmag = K_MAG * abs(msys) / abs(tf) if np.isfinite(tf) and tf != 0 and np.isfinite(msys) else np.nan
        components = (injbound, checkbound, sysmag, posbias['position_bias_bound_95_mag'])
        allbound = max(components) if all(np.isfinite(x) for x in components) else np.nan
        reasons = []
        if not truth(target.get('supports_target_conditions', False)):
            reasons.append('TARGET_CONDITIONS_NOT_SUPPORTED')
        if not len(bs) or nb < 2 or not np.isfinite(empirical) or empirical <= 0:
            reasons.append('MATCHED_SPATIAL_BACKGROUND_ERROR_UNCERTIFIED')
        if not np.isfinite(injbound):
            reasons.append('INDEPENDENT_INJECTION_BOUND_UNCERTIFIED')
        elif injbound > .01:
            reasons.append('INJECTION_RESPONSE_BOUND_ABOVE_0.01')
        if not np.isfinite(checkbound):
            reasons.append('REAL_CHECK_TRANSFER_BOUND_UNCERTIFIED')
        elif checkbound > .01:
            reasons.append('REAL_CHECK_TRANSFER_BOUND_ABOVE_0.01')
        if posbias['position_bias_status'] == 'UNSUPPORTED':
            reasons.append('POSITION_FORCED_BIAS_UNSUPPORTED_OR_CENSORED')
        elif posbias['position_bias_status'] == 'FAIL':
            reasons.append('POSITION_FORCED_BIAS_BOUND_ABOVE_0.01_OR_NONPOSITIVE')
        if not np.isfinite(sysmag):
            reasons.append('MODEL_SYSTEMATIC_BOUND_UNAVAILABLE')
        elif sysmag > .01:
            reasons.append('MODEL_SYSTEMATIC_BOUND_ABOVE_0.01')
        status = 'PASS' if not reasons else 'UNCERTIFIED_OR_ABOVE_BOUND'
        metric.update(TARGET_TRANSFER_STATUS=status, transfer_bound_95=allbound, injection_bound_95_mag=injbound,
                      real_check_bound_95_mag=checkbound, n_checks_actual=len(actual_checks),
                      n_checks_target_supported=int(np.isfinite(cpairs).sum()), transfer_failure_reasons=reasons)
        metric.update(posbias)
        outputs.append({'method': meth, 'window_var': v, 'TARGET_TRANSFER_STATUS': status,
                        'sigma_background_empirical': empirical, 'blank_median_flux': med(bvals),
                        'blank_median_interval': interval(bboot), 'n_blank_positions': len(bs), 'n_spatial_blocks': nb,
                        'n_injections': len(ins), 'n_valid_positive_paired_responses': int(np.sum(np.asarray(responses) > 0)),
                        'n_nonpositive_paired_responses': int(np.sum(np.asarray(responses) <= 0)),
                        'injection_bias_mag': -K_MAG * np.log(med(responses)) if med(responses) > 0 else np.nan, 'injection_bound_95_mag': injbound,
                        'injection_level_bias_mag': levelbias, 'injection_level_bound_95_mag': levelbounds,
                        'injection_unpaired_error_width_by_level': levelwidth, 'n_checks_actual': len(actual_checks),
                        'noise_recovery_model_folds': sorted(set(str(r.get('model_fold', 'ALL')) for r in bs + ins)),
                        'n_checks_target_supported': int(np.isfinite(cpairs).sum()), 'check_bias_mag': -K_MAG * np.log(med(cpairs)) if med(cpairs) > 0 else np.nan,
                        'n_nonpositive_check_flux_ratios': int(np.sum(np.isfinite(cpairs) & (cpairs <= 0))),
                        'check_bootstrap_computable_draws': int(len(goodcheckdraw)),
                        'real_check_bound_95_mag': checkbound, 'transfer_bound_95': allbound,
                        'position_systematic_bound_flux': psys, 'model_systematic_bound_flux': msys,
                        'model_systematic_bound_mag': sysmag, 'position_sensitivity_diagnostic_mag': position_diagnostic_mag,
                        'failure_reasons': reasons,
                        'source_poisson_status': 'UNKNOWN_LOCAL_GAIN', 'full_cross_image_covariance_status': 'UNKNOWN_SHARED_EXPOSURES',
                        'sigma_total': None, 'sigma_total_status': 'INCOMPLETE_NOT_QUADRATURE_SUM'})
        outputs[-1].update(posbias)
    return outputs


def targets_for_method(meth, cal, noise):
    targets = []
    for v in range(21):
        m, n = cal['metrics'][v], noise[v]
        r = cal['lookup'].get((v, 3, 120), {})
        raw, f = cal['flux'][v, 3, 120], cal['corrected'][v, 3, 120]
        valid = bool(cal['valid'][v, 3, 120] and np.isfinite(f) and not (f > 0 and -K_MAG * np.log(f) > 50.))
        zz = cal['z'][v]
        factor = np.power(10., .4 * zz) if np.isfinite(zz) else np.nan
        diag = f * factor if valid and m['scalar_diagnostic_allowed'] else np.nan
        calpass = m['CAL_STATUS'] == 'PASS_NUMERICAL_CALIBRATION' or v == REF
        posstatus = r.get('position_status', r.get('IDENTITY_STATUS', 'FORCED_AT_CANDIDATE_POSITION'))
        identity = posstatus == 'ACCEPTED_LOCAL_POSITION'
        conditional_error = truth(r.get('conditional_error_bound_validated', False)) or (np.isfinite(n['sigma_background_empirical']) and n['sigma_background_empirical'] > 0 and n['position_bias_validated'] and np.isfinite(n['model_systematic_bound_flux']))
        # Reference is a scale definition, but its measurement/identity/error/response support must still exist.
        recovered = valid and identity and calpass and n['TARGET_TRANSFER_STATUS'] == 'PASS' and conditional_error
        reasons = list(r.get('failure_reasons', [])) if isinstance(r.get('failure_reasons', []), list) else [r.get('failure_reasons')]
        if not valid:
            reasons.append('MEASUREMENT_PIXEL_SUPPORT_OR_ERROR_INVALID')
        if not identity:
            reasons.append('IDENTITY_NOT_ACCEPTED')
        reasons += m['failure_reasons'] + n['failure_reasons']
        target = dict(r)
        target.update({'source_id': 18, 'window_var': v, 'method': meth, 'reference_var': REF,
                       'measurement_type': 'FIXED_POSITION_FORCED_FLUX', 'raw_estimator_flux': raw,
                       'F_raw': f, 'aperture_correction': cal['ac'][v, 3],
                       'sigma_formal': cal['corrected_sig'][v, 3, 120],
                       'MAG': -K_MAG * np.log(f) if f > 0 else None,
                       'MAG_STATUS': 'DEFINED_IN_INDEPENDENT_METHOD_UNITS' if f > 0 else 'MAG_NOT_DEFINED',
                       'measurement_valid': valid, 'detected': truth(r.get('detected', False)),
                       'n_controls': m['n_controls'], 'z': m['z'], 'SE_z': m['SE_z'],
                       'z_estimate_diagnostic': zz, 'f_cal': diag if calpass else None, 'f_cal_diagnostic': diag,
                       'sigma_formal_scaled': cal['corrected_sig'][v, 3, 120] * factor,
                       'sigma_background_empirical': n['sigma_background_empirical'],
                       'sigma_background_empirical_scaled': n['sigma_background_empirical'] * factor,
                       'sigma_calibration': std(cal['fcalboot'][:, v]),
                       'position_systematic_bound_flux': n['position_systematic_bound_flux'],
                       'position_bias_bound_95_mag': n['position_bias_bound_95_mag'],
                       'position_bias_status': n['position_bias_status'],
                       'position_bias_validated': n['position_bias_validated'],
                       'model_systematic_bound_flux': n['model_systematic_bound_flux'],
                       'sigma_total': None, 'sigma_total_status': 'UNKNOWN_SOURCE_POISSON_AND_SHARED_EXPOSURES',
                       'CAL_STATUS': m['CAL_STATUS'], 'TARGET_TRANSFER_STATUS': n['TARGET_TRANSFER_STATUS'],
                       'IDENTITY_STATUS': posstatus, 'TIME_STATUS': 'TIME_UNKNOWN',
                       't_eff': None, 't_start': None, 't_end': None, 'L1_window': False,
                       'numerical_recovery': recovered, 'conditional_error_estimated': conditional_error,
                       'failure_reasons': list(dict.fromkeys(x for x in reasons if x)),
                       'position_version': r.get('position_version', 'S18-METHOD-v1.3_COMMON_LOO'),
                       'flux_unit': 'METHOD_' + meth + '_VAR2_2.5FWHM_SUPPORT'})
        targets.append(target)
    return targets


def a0_copies(baseline):
    targets = []
    old = {window(r): r for r in baseline.get('target', [])}
    for v in range(21):
        r = dict(old.get(v, {}))
        r.update(window_var=v, method='A0', measurement_type='UNCHANGED_OLD_AUTO_BASELINE', baseline_recomputed=False)
        r['measurement_valid'] = np.isfinite(finite(r.get('F_raw'))) or np.isfinite(finite(r.get('candidate_F_raw')))
        r['numerical_recovery'] = False
        # Candidate is not silently promoted to strict F_raw.
        r['comparison_flux_available'] = finite(r.get('F_raw', r.get('candidate_F_raw')))
        if not np.isfinite(r['comparison_flux_available']):
            r['comparison_flux_available'] = finite(r.get('candidate_F_raw'))
        r['f_cal_diagnostic'] = finite(r.get('candidate_f_cal_diagnostic', r.get('f_cal')))
        targets.append(r)
    metrics = []
    oldm = {window(r): r for r in baseline.get('calibration', [])}
    for v in range(21):
        r = dict(oldm.get(v, {}))
        r.update(window_var=v, method='A0', baseline_recomputed=False)
        metrics.append(r)
    old_reference = {int(r.get('control_id', -1)): r for r in baseline.get('control', []) if window(r) == REF}
    controls = []
    for r in baseline.get('control', []):
        sid = int(r.get('control_id', -1))
        refrow = old_reference.get(sid, {})
        area = finite(r.get('a_auto_pix')) * finite(r.get('b_auto_pix'))
        refarea = finite(refrow.get('a_auto_pix')) * finite(refrow.get('b_auto_pix'))
        ratio = area / refarea if area > 0 and refarea > 0 else np.nan
        copied = dict(r, method='A0', object_id=sid, model_fold='ALL', baseline_recomputed=False,
                      fold=r.get('fixed_fold'),
                      flux_corrected=finite(r.get('F_raw')),
                      reference_flux_corrected=finite(refrow.get('F_raw')),
                      auto_area_ratio=ratio, log_auto_area_ratio=np.log(ratio) if ratio > 0 else np.nan,
                      local_background=None,
                      local_background_provenance='A0_LOCAL_RESIDUAL_BACKGROUND_NOT_AVAILABLE',
                      plot_covariate_provenance='READ_ONLY_MAPPING_OF_EXISTING_A0_F_RAW_AND_AUTO_SEMIAXES;PI_CANCELS_IN_AREA_RATIO',
                      is_oof=bool(sid < 100 and np.isfinite(finite(r.get('unclipped_oof_residual_mag')))))
        # The old OOF residual is copied verbatim above, never estimated again.
        controls.append(copied)
    return targets, metrics, controls


def paired_comparisons(cals, baseline):
    oldres = np.full((21, 100), np.nan)
    for r in baseline.get('control', []):
        s, v = int(r.get('control_id', -1)), window(r)
        if 0 <= s < 100 and 0 <= v < 21:
            oldres[v, s] = finite(r.get('unclipped_oof_residual_mag'))
    res = dict(A0=oldres, **{m: cals[m]['residuals'] for m in METHODS})
    outputs = []
    for a, b in [('A0', 'A1'), ('A1', 'A2'), ('A2', 'P1')]:
        for v in range(21):
            g = np.isfinite(res[a][v]) & np.isfinite(res[b][v])
            sa, sb = mad(res[a][v, g]), mad(res[b][v, g])
            outputs.append({'window_var': v, 'from_method': a, 'to_method': b, 'intersection_n': int(g.sum()),
                            'from_intersection_oof_scatter_mag': sa, 'to_intersection_oof_scatter_mag': sb,
                            'paired_scatter_change_mag': sb - sa, 'paired_median_residual_change_mag': med(res[b][v, g] - res[a][v, g]),
                            'same_object_identity_intersection': list(np.flatnonzero(g)),
                            'interpretation': 'DEVELOPMENTAL_SAME_FIXED_SAMPLE_NOT_CAUSAL_OR_POPULATION_VALIDATION'})
    return outputs


def run_statistics(measurements, injections, blanks, baseline_rows, position, output_dir, seed=180213, execution_status='COMPLETE'):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    # Frozen identities are inferred only from explicit fixed rows, never reselected by residual.
    folds = np.full(100, -1, int)
    for r in measurements:
        s = oid(r)
        if 0 <= s < 100:
            g = int(r.get('fold', r.get('fixed_fold', -1)))
            if g not in (0, 1, 2):
                raise ValueError('Missing frozen fold for zero candidate %s' % s)
            if folds[s] != -1 and folds[s] != g:
                raise ValueError('Conflicting frozen fold for zero candidate %s' % s)
            folds[s] = g
    if np.any(folds < 0):
        for r in baseline_rows.get('control', []):
            s = int(r.get('control_id', -1))
            if 0 <= s < 100:
                folds[s] = int(r.get('fixed_fold', -1))
    if np.any(folds < 0) or set(folds) != {0, 1, 2}:
        raise ValueError('Cannot reconstruct all 100 frozen group identities; no reselection permitted')
    cals, noises, targets, bridges = {}, {}, {}, {}
    checkpoint_status = {}
    old_ref = np.full(100, np.nan)
    for r in baseline_rows.get('control', []):
        s = int(r.get('control_id', -1))
        if window(r) == REF and 0 <= s < 100:
            old_ref[s] = finite(r.get('F_raw'))
    allcontrols = []
    for mi, meth in enumerate(METHODS):
        rng = np.random.RandomState(seed + mi)
        calpath = output_dir / ('_stat_checkpoint_' + meth + '.pkl')
        noisepath = output_dir / ('_noise_checkpoint_' + meth + '.pkl')
        calconfig = {'schema': 'S18_METHOD_v13_FIXED_RUN_CHECKPOINT_1', 'method': meth,
                     'seed': int(seed + mi), 'bootstrap_draws': NBOOT, 'reference': REF,
                     'fixed_folds': folds.tolist(),
                     'measurement_row_count': sum(r.get('method') == meth for r in measurements)}
        noiseconfig = dict(calconfig, injection_row_count=sum(r.get('method') == meth for r in injections),
                           blank_row_count=sum(r.get('method') == meth for r in blanks))
        reused_cal = calpath.exists()
        if reused_cal:
            checkpoint = load_stat_checkpoint(calpath, calconfig)
            cal, ids, checks = checkpoint['calibration'], checkpoint['identity_draws'], checkpoint['check_draws']
            rng.set_state(checkpoint['rng_state_before_noise'])
            print('REUSE_V13_CALIBRATION_CHECKPOINT', meth, 'NO_NEW_BOOTSTRAP_DRAWS', flush=True)
        else:
            ids = np.concatenate([rng.choice(np.flatnonzero(folds == g), size=(NBOOT, int(np.sum(folds == g))), replace=True) for g in range(3)], axis=1)
            checks = rng.randint(0, 20, size=(NBOOT, 20))
            cal = calibration_for_method(measurements, meth, folds, ids, output_dir)
            save_stat_checkpoint(calpath, {'config': calconfig, 'calibration': cal,
                                          'identity_draws': ids, 'check_draws': checks,
                                          'rng_state_before_noise': rng.get_state()})
        reused_noise = noisepath.exists()
        if reused_noise:
            checkpoint = load_stat_checkpoint(noisepath, noiseconfig)
            noise = checkpoint['noise']
            cal['metrics'] = checkpoint['metrics_after_noise']
            rng.set_state(checkpoint['rng_state_after_noise'])
            print('REUSE_V13_NOISE_CHECKPOINT', meth, 'NO_NEW_BLOCK_DRAWS', flush=True)
        else:
            noise = noise_transfer(meth, cal, measurements, injections, blanks, rng, checks)
            save_stat_checkpoint(noisepath, {'config': noiseconfig, 'noise': noise,
                                            'metrics_after_noise': cal['metrics'],
                                            'rng_state_after_noise': rng.get_state()})
        checkpoint_status[meth] = {'calibration_reused': reused_cal, 'noise_reused': reused_noise,
                                   'joint_bootstrap_draws_new_this_invocation': 0 if reused_cal else NBOOT,
                                   'joint_bootstrap_draws_completed_this_run': NBOOT,
                                   'calibration_checkpoint': calpath.name, 'noise_checkpoint': noisepath.name,
                                   'inputs_must_remain_frozen': True}
        cals[meth], noises[meth] = cal, noise
        targets[meth] = targets_for_method(meth, cal, noise)
        new_ref = cal['corrected'][REF, 3, :100]
        bridge_good = cal['zvalid'][REF, 3, :100] & (old_ref > 0) & (new_ref > 0)
        bridge_ratios = np.where(bridge_good, old_ref / new_ref, np.nan)
        bridge = med(bridge_ratios)
        bridge_boot = med(bridge_ratios[ids], axis=1)
        bridges[meth] = {'new_to_old_AUTO_reference_constant': bridge,
                         'n_same_training_controls': int(bridge_good.sum()),
                         'fixed_control_ids': list(np.flatnonzero(bridge_good)),
                         'bridge_diagnostic_bootstrap_SE': std(bridge_boot),
                         'status': 'EMPIRICAL_CONSTANT_UNIT_BRIDGE' if np.isfinite(bridge) else 'INDEPENDENT_METHOD_UNITS_ONLY',
                         'interpretation': 'Constant training-control unit bridge, not a target-dependent rescaling or new calibration gate. Bridge uncertainty is shared across all windows.'}
        for r in targets[meth]:
            r['new_to_old_AUTO_reference_constant'] = bridge
            r['F_raw_old_reference_units'] = finite(r.get('F_raw')) * bridge
            r['f_cal_diagnostic_old_reference_units'] = finite(r.get('f_cal_diagnostic')) * bridge
            r['sigma_formal_scaled_old_reference_units'] = finite(r.get('sigma_formal_scaled')) * bridge
        for (v, g, s), row in sorted(cal['lookup'].items()):
            if s >= 120:
                continue
            r = dict(row)
            r.update(window_var=v, object_id=s, model_fold='ALL' if g == 3 else str(g),
                     flux_corrected=cal['corrected'][v, g, s], sigma_formal_corrected=cal['corrected_sig'][v, g, s],
                     reference_flux_corrected=cal['corrected'][REF, g, s], aperture_correction=cal['ac'][v, g],
                     eligible_for_role=bool(np.isfinite(cal['d'][v, g, s])) if s < 100 else basic_valid(row),
                     is_oof=bool(s < 100 and g == folds[s]),
                     unclipped_oof_residual_mag=cal['residuals'][v, s] if s < 100 and g == folds[s] else None)
            allcontrols.append(r)
    at, am, ac = a0_copies(baseline_rows)
    targets['A0'] = at
    paired = paired_comparisons(cals, baseline_rows)
    method_summary = {}
    for meth in METHODS:
        ts, ms = targets[meth], cals[meth]['metrics']
        pair_from, pair_to = ('A1', 'A2') if meth == 'A1' else ('A2', 'P1')
        pair_field = 'to_intersection_oof_scatter_mag' if meth == pair_to else 'from_intersection_oof_scatter_mag'
        common = [r[pair_field] for r in paired if r['from_method'] == pair_from and r['to_method'] == pair_to and r['window_var'] != REF]
        passing = sum(r['CAL_STATUS'] == 'PASS_NUMERICAL_CALIBRATION' and r['TARGET_TRANSFER_STATUS'] == 'PASS' for r in ts)
        ref_eligible = ts[REF]['measurement_valid'] and ts[REF]['TARGET_TRANSFER_STATUS'] == 'PASS' and ts[REF]['IDENTITY_STATUS'] == 'ACCEPTED_LOCAL_POSITION'
        # Selection uses control/check/injection acceptance, never target light-curve smoothness.
        selection_pass = passing + int(ref_eligible)
        method_summary[meth] = {'calibration_pass_nonreference': sum(r['CAL_STATUS'] == 'PASS_NUMERICAL_CALIBRATION' for r in ts if r['window_var'] != REF),
                                'calibration_and_transfer_pass_count': selection_pass,
                                'numerical_recovery_count': sum(r['numerical_recovery'] for r in ts),
                                'measurable_count': sum(r['measurement_valid'] for r in ts),
                                'identity_supported_count': sum(r['IDENTITY_STATUS'] == 'ACCEPTED_LOCAL_POSITION' for r in ts),
                                'detected_count': sum(truth(r.get('detected', False)) for r in ts),
                                'common_intersection_oof_scatter_median': med(common),
                                'common_intersection_pair': [pair_from, pair_to],
                                'common_intersection_scatter_side': meth}
    pgood = method_summary['P1']['numerical_recovery_count'] >= 17
    agood = method_summary['A2']['numerical_recovery_count'] >= 17
    if pgood:
        selected = 'P1'
        selection_reason = 'PREDECLARED_P1_PRIORITY_WHEN_FULL_BATCH_THRESHOLD_MET'
    elif agood:
        selected = 'A2'
        selection_reason = 'ONLY_A2_MET_FULL_BATCH_THRESHOLD'
    else:
        def selection_key(m):
            x = method_summary[m]
            sc = finite(x['common_intersection_oof_scatter_median'], np.inf)
            return (-x['calibration_and_transfer_pass_count'], sc, 0 if m == 'P1' else 1)
        selected = min(('P1', 'A2'), key=selection_key)
        selection_reason = 'DIAGNOSTIC_ONLY_PASS_COUNT_THEN_COMMON_INTERSECTION_OOF_SCATTER_THEN_P1'
    final = targets[selected]
    recovered = sum(r['numerical_recovery'] for r in final)
    improved_pairs = [r for r in paired if r['intersection_n'] > 0 and np.isfinite(r['paired_scatter_change_mag']) and r['paired_scatter_change_mag'] < 0 and r['window_var'] != REF]
    if execution_status != 'COMPLETE':
        endpoint = execution_status
    elif recovered >= 17:
        endpoint = 'NUMERICAL_RECOVERY'
    elif improved_pairs or any(method_summary[m]['calibration_pass_nonreference'] > 0 for m in METHODS):
        endpoint = 'METHOD_IMPROVED_ONLY'
    else:
        endpoint = 'NO_PRECISION_RECOVERY'
    good_checks = []
    cal = cals[selected]
    for sid in range(100, 120):
        count = 0
        for v in range(21):
            r = cal['lookup'].get((v, 3, sid), {})
            if basic_valid(r) and truth(r.get('original_quality_pass', False)) and truth(r.get('noise_precision_compatible', False)):
                count += 1
        if count >= 17:
            good_checks.append(sid)
    expand = 'MEASUREMENT_ONLY_NEXT20' if endpoint == 'NUMERICAL_RECOVERY' and len(good_checks) >= 5 else 'NO_EXPAND'
    failure_count = {}
    for row in final:
        for reason in row.get('failure_reasons', []):
            failure_count[reason] = failure_count.get(reason, 0) + 1
    result = {'version': 'S18-METHOD-v1.3', 'selected_method': selected,
              'selected_method_is_diagnostic': recovered < 17, 'selection_reason': selection_reason,
              'execution_status': execution_status, 'endpoint': endpoint, 'next20_decision': expand,
              'calibration_pass_nonreference': method_summary[selected]['calibration_pass_nonreference'],
              'numerical_recovery_count': recovered, 'measurable_count': method_summary[selected]['measurable_count'],
              'identity_supported_count': method_summary[selected]['identity_supported_count'],
              'detected_count': method_summary[selected]['detected_count'], 'opportunity_denominator': 21,
              'threshold_17_of_21': recovered >= 17, 'L1': 'FAIL_TIME_MEMBERS_AND_TOTAL_ERROR_UNVERIFIED',
              'time_status': 'TIME_UNKNOWN', 'mean_flux_snr_verified': None, 'method_summary': method_summary,
              'checks_at_least_17_windows_with_precision_support': good_checks,
              'failure_reason_window_counts': failure_count, 'key_failure_reasons': sorted(failure_count, key=lambda k: -failure_count[k]),
              'joint_zero_bootstrap_per_new_method': NBOOT, 'old_A0_recomputed': False,
              'statistics_checkpoint_status': checkpoint_status,
              'H': 'UNKNOWN', 'result_transfer_status': 'WAIT_ACCOUNTING', 'training_runs': 0,
              'next20_automatically_started': False}
    comparison = [r for v in range(21) for m in ('A0', 'A1', 'A2', 'P1') for r in targets[m] if window(r) == v]
    metrics = am + [r for m in METHODS for r in cals[m]['metrics']]
    # Same-object paired metrics are retained as an independent finite table, not a new selection filter.
    for r in metrics:
        common = [p for p in paired if p['window_var'] == window(r) and r['method'] in (p['from_method'], p['to_method'])]
        r['paired_same_identity_comparisons'] = common
    write_csv(output_dir / 'SOURCE18_METHOD_COMPARISON.csv', comparison)
    write_csv(output_dir / 'SOURCE18_FINAL.csv', final)
    write_csv(output_dir / 'METHOD_WINDOW_METRICS.csv', metrics)
    write_csv(output_dir / 'CONTROL_CHECK_MEASUREMENTS.csv', ac + allcontrols)
    write_csv(output_dir / 'NOISE_TRANSFER.csv', [r for m in METHODS for r in noises[m]])
    write_csv(output_dir / 'METHOD_PAIRED_COMPARISON.csv', paired)
    write_json(output_dir / 'RESULT.json', result)
    write_json(output_dir / 'POSITION_SOLUTION.json', position)
    write_json(output_dir / 'METHOD_UNIT_BRIDGES.json', bridges)
    write_json(output_dir / 'ERROR_COVARIANCE_NOTES.json', {
        'seed': seed, 'bootstrap': 'Exactly 1000 stratified fixed-identity draws per new method, shared across windows and reference; training aperture corrections and fold zero estimates recomputed in those draws.',
        'aperture_covariance': 'Current aperture correction and calibration zero are correlated. Target calibration uncertainty propagates both together; no independent quadrature addition.',
        'blank_noise': 'Spatial-block background error from unmatched un-injected pixel estimates; paired injection differences do not replace random noise.',
        'injection_scope': 'Post-coadd estimator response only; does not certify historic members, weights, nonlinearity, constancy, or full covariance.',
        'PSF_model': 'Fixed fold-template target differences retained as a conservative model component; no PSF rebuilding in bootstrap.',
        'source_poisson': 'UNKNOWN; no assumed global maximum gain.', 'full_target_cross_image_covariance': 'UNKNOWN_SHARED_EXPOSURES',
        'sigma_total': None, 'mean_flux_snr_verified': None, 'C_z_scientific': 'Only scientific calibration-pass rows plus reference scale. Other entries NaN.',
        'C_z_diagnostic': 'All computable diagnostic zero draws; unsupported pairs NaN, not independence zero.',
        'reference': 'var2 zero is exactly zero by definition; its image noise still induces correlations in every nonreference zero.',
        'inverse_brightness_warning': 'Exploratory response warning with noisy shared reference; CI wholly outside +/-0.01 mag blocks scalar correction, not causal proof.',
        'positions': 'Production positions are supplied by common/leave-one-image solver. Unknown shared exposures mean leave-one-image is not independent-exposure validation.',
        'SCI_features': 'No p3, Fvar, period, DRW, intrinsic variability significance, or time evolution computed.'})
    return clean(result)
