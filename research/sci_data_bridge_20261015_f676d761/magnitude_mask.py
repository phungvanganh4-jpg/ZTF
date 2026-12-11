"""User override 2026-10-15: mask magnitude > 50 per method/aperture.

Returns masks only. Never edits raw values, files, other methods, FLAGS,
CLASS_STAR or zero_mag. Magnitude-error columns are not magnitudes.
"""
import math

def method_mask(magnitude, existing_reasons=()):
    reasons = list(existing_reasons)
    if magnitude is None or not math.isfinite(float(magnitude)):
        reasons.append('MAG_NONFINITE_OR_MISSING')
    elif float(magnitude) > 50:
        reasons.append('USER_MAG_GT_50')
    return {'excluded': bool(reasons), 'reasons': reasons}

def independent_masks(raw_magnitudes, existing_reasons=None):
    existing_reasons = existing_reasons or {}
    return {method: method_mask(value, existing_reasons.get(method, ()))
            for method, value in raw_magnitudes.items()}
