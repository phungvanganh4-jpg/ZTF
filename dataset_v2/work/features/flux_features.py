"""ZTF native-flux conversion and source-segment variability descriptors.

No model fitting, label-based selection, band mixing, or segment-offset fitting.
P1/P2 are reported as observed-distribution descriptors; approved Pro features
remain null unless their required uncertainty/selection conditions are supplied.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

MAG_REFERENCE = 22.5
LOG_MAG_DERIVATIVE = np.log(10.0) / 2.5
NATIVE_UNIT = "ZTF_native_mag22.5_flux_unit"
PRO_PATH = "research/sci_s0_s1_20261015_8cdb39a8/source_package/ZTF_next_stage_decisions_20261015/01_科学决策与Astra实施规范.md"
KEYS = ["object_id", "ztf_oid", "band", "source_segment", "flux_kind", "flux_system", "flux_unit", "time_kind"]


def _numeric(df, names):
    for name in names:
        if name in df:
            return pd.to_numeric(df[name], errors="coerce")
    return pd.Series(np.nan, index=df.index, dtype=float)


def _string(df, names, default=""):
    for name in names:
        if name in df:
            return df[name].fillna(default).astype(str)
    return pd.Series(default, index=df.index, dtype=object)


def _truth(values):
    return values.fillna("").astype(str).str.lower().isin(["true", "1", "yes", "pass"])


def native_mag_to_flux(magnitude, magnitude_error):
    """Dimensionless native-system flux, not AB Jy or integrated galaxy flux.

    One unit is a native ZTF source at m=22.5 in the same band. The scale is
    common across objects but must never be mixed across bands. Formal sigma
    is first-order propagated catalog magerr, not total systematic uncertainty.
    """
    m = np.asarray(magnitude, dtype=float)
    e = np.asarray(magnitude_error, dtype=float)
    good_m = np.isfinite(m) & (m <= 50)
    good_e = np.isfinite(e) & (e > 0)
    with np.errstate(over="ignore", invalid="ignore"):
        f = np.where(good_m, np.power(10.0, -0.4 * (m - MAG_REFERENCE)), np.nan)
        sigma = np.where(good_m & good_e, LOG_MAG_DERIVATIVE * f * e, np.nan)
        # Transform +/- one quoted mag sigma exactly; asymmetry is retained.
        lower = np.where(good_m & good_e, f * (1.0 - np.power(10.0, -0.4 * e)), np.nan)
        upper = np.where(good_m & good_e, f * (np.power(10.0, 0.4 * e) - 1.0), np.nan)
    return tuple(np.where(np.isfinite(arr), arr, np.nan) for arr in (f, sigma, lower, upper))


def prepare_epochs(frame):
    """Append typed scientific columns, keeping all original input columns.

    Preferred HATS time is HMJD. Existing API rows retain MJD and HJD exactly;
    HMJD is calculated from a supplied HJD, never relabelled from MJD. The
    coordinate time scale (UTC/TDB) remains as published, not guessed.
    """
    df = frame.copy()
    df["input_flux_unit"] = _string(df, ["raw_flux_unit", "input_flux_unit", "flux_unit"], "UNSPECIFIED")
    df["input_flux_kind"] = _string(df, ["raw_flux_kind", "input_flux_kind", "flux_kind"], "UNSPECIFIED")
    # This adapter is explicitly for the DR24 single-exposure PSF detections.
    # Reject an accidentally routed difference-flux/magnitude table rather than
    # applying total-light interpretation to it.
    if df.input_flux_kind.str.contains("DIFF", case=False, na=False).any():
        raise ValueError("Difference photometry requires its own flux/zeropoint adapter; do not mix with DR24 total-PSF detections")
    df["object_id"] = _string(df, ["object_id"])
    df["ztf_oid"] = _string(df, ["ztf_oid", "oid", "objectid"])
    df["source_segment"] = _string(df, ["source_segment", "segment_id", "ztf_oid"])
    band = _string(df, ["band", "filtercode", "filterid"], "unknown").str.lower()
    df["band"] = band.replace({"zg": "g", "zr": "r", "zi": "i", "1": "g", "2": "r", "3": "i"})
    mag = _numeric(df, ["mag", "magnitude"])
    err = _numeric(df, ["magerr", "mag_err"])
    df["mag_input"] = mag
    df["mag_error_input"] = err
    df["catflags_input"] = _numeric(df, ["catflags", "raw_catflags"])
    flags = df.catflags_input
    known_flags = np.isfinite(flags) & (flags >= 0) & (flags <= 65535) & (flags == np.floor(flags))
    flag_int = flags.where(known_flags, 0).astype("int64")
    df["catflags_bit32768"] = known_flags & ((flag_int & 32768) != 0)
    df["catflags_any_nonzero"] = known_flags & (flag_int != 0)
    df["catflags_known"] = known_flags
    f, ferr, elo, ehi = native_mag_to_flux(mag, err)
    df["flux_native"] = f
    df["flux_error_formal_native"] = ferr
    df["flux_error_lower_from_mag_native"] = elo
    df["flux_error_upper_from_mag_native"] = ehi
    df["flux_unit"] = NATIVE_UNIT
    df["flux_system"] = "ZTF_NATIVE_NO_COLOR_CORRECTION"
    df["flux_kind"] = "TOTAL_PSF_DETECTION"
    df["flux_error_scope"] = "PROPAGATED_CATALOG_MAGERR_NOT_TOTAL_COVARIANCE"
    df["flux_conversion"] = "10**(-0.4*(mag-22.5)); no magzp added"
    # Preserve any genuine signed raw flux as a separate quantity. There is no
    # raw-flux unit in DR24 HATS, so an unspecified raw flux is not promoted.
    df["signed_input_flux"] = _numeric(df, ["raw_flux", "flux", "psfflux"])
    df["signed_input_flux_error"] = _numeric(df, ["raw_flux_err", "flux_err", "psffluxerr"])
    # The input time kind is authoritative; only known transformations follow.
    if "time_value" in df and "time_kind" in df:
        df["time_value"] = pd.to_numeric(df.time_value, errors="coerce")
        df["time_kind"] = df.time_kind.fillna("UNKNOWN").astype(str).str.upper()
    else:
        hmjd = _numeric(df, ["hmjd"])
        hjd = _numeric(df, ["hjd", "raw_hjd"])
        mjd = _numeric(df, ["mjd", "time_mjd", "raw_mjd"])
        df["time_value"] = hmjd.where(np.isfinite(hmjd), hjd - 2400000.5)
        df["time_kind"] = np.where(np.isfinite(df.time_value), "HMJD", "UNKNOWN")
        fallback = ~np.isfinite(df.time_value) & np.isfinite(mjd)
        df.loc[fallback, "time_value"] = mjd[fallback]
        df.loc[fallback, "time_kind"] = "MJD"
    df["time_scale_status"] = "AS_PUBLISHED_NOT_INFERRED"
    valid = np.isfinite(f) & np.isfinite(ferr) & (ferr > 0)
    valid &= known_flags & ~df.catflags_bit32768
    valid &= np.isfinite(df.time_value) & df.time_kind.isin(["HMJD", "MJD", "JD", "HJD"])
    valid &= df.band.isin(["g", "r", "i"]) & df.ztf_oid.ne("") & df.object_id.ne("")
    prior_quality = pd.Series(True, index=df.index)
    if "quality_valid" in df:
        prior_quality &= _truth(df.quality_valid)
    if "basic_valid" in df:
        prior_quality &= _truth(df.basic_valid)
    if "quality_valid" in df or "basic_valid" in df:
        valid &= prior_quality
    if "duplicate_excluded" in df:
        valid &= ~_truth(df.duplicate_excluded)
    df["use_flux_native"] = valid
    reasons = pd.Series("", index=df.index)
    for mask, reason in [
        (~np.isfinite(mag) | (mag > 50), "MAG_INVALID_GT50_OR_MISSING"),
        (~np.isfinite(err) | (err <= 0), "MAGERR_NONPOSITIVE_OR_MISSING"),
        (~known_flags, "CATFLAGS_UNKNOWN"),
        (df.catflags_bit32768, "CATFLAGS_BIT32768"),
        (~np.isfinite(df.time_value) | ~df.time_kind.isin(["HMJD", "MJD", "JD", "HJD"]), "TIME_UNKNOWN"),
        (~df.band.isin(["g", "r", "i"]), "BAND_UNKNOWN"),
        (~prior_quality, "PREEXISTING_QUALITY_MASK"),
    ]:
        reasons.loc[mask] = reasons.loc[mask] + reason + "|"
    df["flux_invalid_reason"] = reasons.str.rstrip("|")
    df["flux_jy"] = np.nan
    df["flux_jy_reason"] = "NATIVE_ZTF_NOT_COLOR_CORRECTED_AB_NO_JY_CLAIM"
    return df


def summarize_segment(group, noise_covariance=None, covariance_verified=False,
                      opportunity_coverage_verified=False, relative_system_verified=False):
    """Summarize exactly one object/OID/band/system/time-kind segment.

    p*_observed describes acquired valid detections. p1/p2/p3 hold approved
    Pro quantities only when the passed evidence establishes their conditions.
    No unsupported covariance, P3 error, or intrinsic Fvar is manufactured.
    """
    if any(group[k].nunique(dropna=False) > 1 for k in KEYS):
        raise ValueError("Mixed object, band, flux system, source segment or time kind")
    row = {k: group[k].iloc[0] for k in KEYS}
    use = group.use_flux_native.astype(bool)
    good = group.loc[use].copy()
    # Exact repetitions in a source segment are excluded from descriptors only.
    good = good.drop_duplicates(["time_value", "flux_native", "flux_error_formal_native", "catflags_input"])
    n = len(good)
    row.update(n_rows=len(group), n_valid=n, n_valid_times=int(good.time_value.nunique()),
               n_flagged=int(group.catflags_bit32768.sum()),
               n_other_flagged=int((group.catflags_any_nonzero & ~group.catflags_bit32768).sum()),
               p1=np.nan, p2=np.nan, p3=np.nan, p1_observed=np.nan, p2_observed=np.nan,
               p3_status="DISABLED_UNVERIFIED_NOISE_COVARIANCE", p12_status="NO_VALID_MEASUREMENTS",
               flux_mean=np.nan, flux_median=np.nan, flux_std=np.nan,
               median_formal_flux_error=np.nan, median_magnitude=np.nan, median_magnitude_error=np.nan,
               mean_flux_snr_diagonal_diagnostic=np.nan, mean_flux_snr_reported_marginal_lower_bound=np.nan,
               mean_flux_snr_verified=np.nan,
               reported_marginal_snr_bound_ge5=False,
               mean_snr_bound_scope="Any PSD covariance with EXACTLY reported catalog marginal sigma; unknown systematic terms excluded",
               time_min=np.nan, time_max=np.nan, baseline_days=np.nan,
               observed_detection_fraction=np.nan, opportunity_coverage=np.nan,
               normalization_covariance_verified=bool(covariance_verified),
               opportunity_coverage_verified=bool(opportunity_coverage_verified),
               relative_system_verified=bool(relative_system_verified))
    if not n:
        return row
    f = good.flux_native.to_numpy(float)
    e = good.flux_error_formal_native.to_numpy(float)
    mean = float(np.mean(f)); median = float(np.median(f))
    row.update(flux_mean=mean, flux_median=median,
               flux_std=float(np.std(f, ddof=1)) if n > 1 else np.nan,
               median_formal_flux_error=float(np.median(e)),
               median_magnitude=float(np.median(good.mag_input)),
               median_magnitude_error=float(np.median(good.mag_error_input)),
               time_min=float(good.time_value.min()), time_max=float(good.time_value.max()),
               baseline_days=float(good.time_value.max() - good.time_value.min()),
               observed_detection_fraction=n / len(group),
               mean_flux_snr_diagonal_diagnostic=float(mean * n / np.sqrt(np.dot(e, e))),
               mean_flux_snr_reported_marginal_lower_bound=float(mean / np.mean(e)),
               reported_marginal_snr_bound_ge5=bool(mean / np.mean(e) >= 5),
               mean_snr_bound_scope="Any PSD covariance with EXACTLY reported catalog marginal sigma; unknown systematic terms excluded")
    if n >= 2 and mean > 0 and median > 0:
        q25, q75 = np.percentile(f, [25, 75], method="linear")
        row["p1_observed"] = float((q75 - q25) / median)
        row["p2_observed"] = float(1.4826 * np.median(np.abs(f - median)) / median)
        row["p12_status"] = "OBSERVED_NATIVE_DISTRIBUTION_ONLY"
    else:
        row["p12_status"] = "INSUFFICIENT_POINTS_OR_NONPOSITIVE_NORMALIZATION"
        return row
    if noise_covariance is not None and covariance_verified:
        c = np.asarray(noise_covariance, dtype=float)
        if c.shape != (n, n) or not np.isfinite(c).all() or not np.allclose(c, c.T):
            raise ValueError("Verified covariance must be finite symmetric n x n after masking/dedup")
        eigenvalues = np.linalg.eigvalsh(c)
        if eigenvalues.min() < -1e-10 * max(1.0, float(eigenvalues.max())):
            raise ValueError("Noise covariance is not positive semidefinite")
        mean_variance = float(c.sum() / n**2)
        if mean_variance > 0:
            row["mean_flux_snr_verified"] = mean / np.sqrt(mean_variance)
        # Trace(HC) = trace(C) - sum(C)/n, without constructing H.
        noise_variance = float((np.trace(c) - c.sum() / n) / (n - 1))
        qualify = (row["mean_flux_snr_verified"] >= 5 and relative_system_verified
                   and opportunity_coverage_verified)
        if qualify:
            row["p1"] = row["p1_observed"]
            row["p2"] = row["p2_observed"]
            row["p3"] = float((np.var(f, ddof=1) - noise_variance) / mean**2)
            row["p12_status"] = "PRO_NORMALIZATION_AND_SAMPLING_VERIFIED"
            row["p3_status"] = "PRO_SIGNED_EXCESS_VARIANCE_WITH_VERIFIED_COVARIANCE"
        else:
            row["p3_status"] = "DISABLED_OTHER_PRO_CONDITIONS_UNVERIFIED"
    return row


def summarize_epochs(prepared):
    return pd.DataFrame([summarize_segment(g) for _, g in prepared.groupby(KEYS, sort=False, dropna=False)])


def choose_primary_segments(features):
    """One segment per object/band, selected by actual valid points then OID.

    This is a deterministic data-coverage choice; neither labels nor measured
    variability amplitudes enter the selection. Non-primary segments remain
    in the supplied feature table for provenance and later explicit use.
    """
    if features.empty:
        return features.copy()
    return (features.sort_values(["object_id", "band", "n_valid_times", "n_valid", "ztf_oid"],
                                  ascending=[True, True, False, False, True], kind="stable")
                    .drop_duplicates(["object_id", "band"]).reset_index(drop=True))


def schema():
    return {
        "version": "dataset_v2_flux_v1", "definition_source": PRO_PATH,
        "definition_section": "4.2; lines 170-184", "no_training": True,
        "flux_unit": NATIVE_UNIT, "magnitude_system": "native ZTF, epoch zero points already applied",
        "conversion": "F=10**[-0.4*(m-22.5)]; sigma_F=(ln(10)/2.5)*F*sigma_m",
        "unit_explanation": "1 native flux unit equals m=22.5 in the same native ZTF band; not Jy/nanomaggies/AB flux",
        "reference_magnitude_is_unit_choice_not_added_zeropoint": True,
        "p1_observed": "[Q75(F)-Q25(F)]/median(F), linear quantile interpolation",
        "p2_observed": "1.4826*median(abs(F-median(F)))/median(F)",
        "p3": "[sample_var(F)-tr(H C_noise)/(n-1)]/mean(F)^2; signed; requires verified covariance",
        "approved_features": ["p1", "p2", "p3"],
        "descriptive_features": ["p1_observed", "p2_observed"],
        "disabled_by_default": ["p1", "p2", "p3", "flux_jy"],
        "disabled_reasons": {"p1_p2": "Observed values exist but true observing-opportunity denominator, correlated/systematic uncertainty and mean-SNR eligibility are not certified",
                             "p3": "No verified noise covariance; catalog magerr does not establish full uncertainty",
                             "flux_jy": "Native ZTF is not individually transformed onto PS1 AB system using verified source color"},
        "segments_never_mixed": KEYS,
        "quality_rule": "finite mag<=50, finite positive magerr, real known time, known band, catflags integer with bit32768 unset; preserve other flags and previous masks",
        "psf_flux_scope": "Total-image PSF-fit detection flux; not difference flux or integrated extended-galaxy flux",
        "negative_raw_flux": "Preserved separately if supplied; no clipping, no invented forced flux from magnitude detections",
        "times": "HATS HMJD unchanged; API HJD may become HMJD=HJD-2400000.5; original MJD/HJD retained; no assumed UTC/TDB",
        "reported_errors": "First-order sigma and asymmetric mapped +/-magerr limits; not claimed complete systematic covariance",
        "mean_snr_reported_marginal_bound": "mean(F)/mean(sigma) is a lower bound for ANY PSD covariance with these exact marginal errors; does not bound omitted systematic errors",
        "old_11_summary": "Preserve separately as published control; not epoch values and not P group",
        "official_sources": [
            "https://irsa.ipac.caltech.edu/data/ZTF/docs/releases/dr24/ztf_release_notes_dr24.pdf",
            "https://www.ipac.caltech.edu/doi/10.26131/IRSA598",
            "https://caltech-ipac.github.io/irsa-tutorials/ztf-lightcurves/",
            "https://irsa.ipac.caltech.edu/docs/program_interface/ztf_lightcurve_api.html"],
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--measurements", type=Path, required=True)
    p.add_argument("--outdir", type=Path, required=True)
    args = p.parse_args()
    df = pd.read_parquet(args.measurements) if args.measurements.suffix == ".parquet" else pd.read_csv(args.measurements, low_memory=False, dtype={"object_id": str, "ztf_oid": str, "segment_id": str})
    epochs = prepare_epochs(df)
    features = summarize_epochs(epochs)
    args.outdir.mkdir(parents=True, exist_ok=True)
    epochs.to_csv(args.outdir / "flux_measurements.csv.gz", index=False)
    features.to_csv(args.outdir / "flux_features_by_segment.csv", index=False)
    choose_primary_segments(features).to_csv(args.outdir / "flux_features_primary_by_band.csv", index=False)
    (args.outdir / "flux_feature_schema.json").write_text(json.dumps(schema(), ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"objects": int(epochs.object_id.nunique()), "rows": len(epochs),
               "valid_rows": int(epochs.use_flux_native.sum()), "segments": len(features),
               "p1_observed_segments": int(features.p1_observed.notna().sum()),
               "p2_observed_segments": int(features.p2_observed.notna().sum()),
               "approved_p1": int(features.p1.notna().sum()), "approved_p2": int(features.p2.notna().sum()),
               "approved_p3": int(features.p3.notna().sum())}
    (args.outdir / "FLUX_BUILD_SUMMARY.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
