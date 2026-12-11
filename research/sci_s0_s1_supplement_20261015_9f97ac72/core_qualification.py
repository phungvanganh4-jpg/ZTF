"""Evidence-consuming guard for the existing SCI P policy; not a qualification engine.

No feature is approved by this module. A future reviewed qualification artifact
must be pinned in each approved P specification and bind the object and values.
The booleans below describe findings in that artifact, not in the caller's row.
"""
import hashlib
import json
import math
from pathlib import Path

VERSION = 'SCI-20261015-v1'
CORE_P = ('r_relative_iqr', 'r_relative_mad_scaled', 'r_signed_normalized_excess_variance')


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def value_hash(values):
    raw = json.dumps(values, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def load_qualification(registry, core_names):
    if not core_names:
        return None
    link = registry.get('core_qualification', {})
    ensure(link.get('evidence_ref') and link.get('sha256'), 'CORE_EVIDENCE_REQUIRED')
    raw = Path(link['evidence_ref']).read_bytes()
    ensure(hashlib.sha256(raw).hexdigest() == link['sha256'], 'CORE_EVIDENCE_HASH')
    for name in core_names:
        ensure(registry['approved'][name].get('qualification_sha256') == link['sha256'],
               'CORE_EVIDENCE_NOT_PINNED_IN_APPROVAL')
    evidence = json.loads(raw)
    ensure(evidence.get('version') == VERSION, 'CORE_POLICY_VERSION')
    ensure(evidence.get('role') == 'QUALIFICATION_EVIDENCE', 'CORE_EVIDENCE_ROLE')
    return evidence


def validate_core(row, core_names, evidence):
    if not core_names:
        return
    values = {n: row['features'][n] for n in core_names}
    ensure(all(finite_number(v) for v in values.values()), 'CORE_P_MISSING_OR_INVALID')
    item = evidence.get('objects', {}).get(row.get('canonical_object_id'), {})
    ensure(item.get('status') == 'QUALIFIED', 'CORE_OBJECT_NOT_QUALIFIED')
    ensure(set(core_names) <= set(item.get('features', [])), 'CORE_FEATURE_NOT_QUALIFIED')
    # The artifact can cover all three P values even for a registered subset.
    bound = item.get('feature_values', {})
    ensure(set(core_names) <= set(bound) and all(bound[n] == values[n] for n in core_names), 'CORE_VALUES_NOT_BOUND')
    ensure(item.get('feature_values_sha256') == value_hash(bound), 'CORE_VALUES_HASH')
    checks = item.get('checks', {})
    for key in ('r_filter_verified', 'same_photometry_method', 'relative_calibration_verified',
                'error_units_verified', 'window_members_disjoint', 'observation_opportunities_traceable',
                'window_type_known', 'noise_covariance_verified'):
        ensure(checks.get(key) is True, 'CORE_REQUIREMENT:' + key)
    n = checks.get('valid_window_count')
    ensure(type(n) is int and n >= 10, 'CORE_WINDOW_COUNT')
    for key in ('mean_flux', 'median_flux'):
        ensure(finite_number(checks.get(key)) and checks[key] > 0, 'CORE_NORMALIZATION:' + key)
    ensure(finite_number(checks.get('mean_flux_snr')) and checks['mean_flux_snr'] >= 5, 'CORE_MEAN_SNR')
    mode = checks.get('photometry_mode')
    if mode == 'FORCED':
        ensure(checks.get('negative_flux_preserved') is True, 'CORE_FORCED_NEGATIVE_FLUX')
    elif mode == 'DETECTION_ONLY':
        good, total = checks.get('qualified_opportunities'), checks.get('available_opportunities')
        ensure(type(good) is int and type(total) is int and 0 <= good <= total and total > 0, 'CORE_COVERAGE_DENOMINATOR')
        ensure(good / total >= .8, 'CORE_DETECTION_COVERAGE')
        ensure(checks.get('severe_truncation_excluded') is True, 'CORE_DETECTION_TRUNCATION')
    else:
        raise ValueError('CORE_PHOTOMETRY_MODE')

