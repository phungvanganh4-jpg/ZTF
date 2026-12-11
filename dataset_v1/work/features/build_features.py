"""Build genuine measurement features and deterministic identity-level splits.

This module does not acquire data, fit a predictive model, impute missing values,
or manufacture time stamps. Root products are written only by the main agent.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree


TRUE = {"true", "1", "yes", "y", "valid", "pass"}
FALSE = {"false", "0", "no", "n", "invalid", "fail"}
KNOWN_LABELS = {"AGN", "STAR_FORMING_GALAXY", "VARIABLE", "VARIABLE_STAR", "SFG", "VSTAR"}


def read_table(path):
    if path is None:
        return pd.DataFrame()
    p = Path(path)
    if p.suffix.lower() == ".parquet":
        return pd.read_parquet(p)
    return pd.read_csv(p, low_memory=False, dtype={"object_id": str, "ztf_oid": str, "ztf_object_id": str, "gaia_source_id": str})


def finite_float(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else np.nan
    except (TypeError, ValueError):
        return np.nan


def normalize_measurements(measurements, objects):
    """Keep every row, with per-value validity and exact-duplicate disposition."""
    df = measurements.copy()
    if "object_id" not in df:
        if len(df):
            raise ValueError("measurement table has no object_id")
        df["object_id"] = pd.Series(dtype=str)
    df["object_id"] = df["object_id"].astype(str)
    valid_ids = set(objects.object_id)
    missing = sorted(set(df.object_id) - valid_ids)
    if missing:
        raise ValueError("measurement object IDs absent from objects: " + repr(missing[:10]))
    aliases = {"time_mjd": ("mjd",), "mag": ("magnitude", "magpsf"),
               "mag_err": ("magerr", "sigmapsf"), "flux_err": ("fluxerr",)}
    for dest, srcs in aliases.items():
        if dest not in df:
            for src in srcs:
                if src in df:
                    df[dest] = df[src]
                    break
    # No numeric date inference: explicitly JD is converted, otherwise unknown.
    if "time_mjd" not in df and "jd" in df:
        df["time_mjd"] = pd.to_numeric(df.jd, errors="coerce") - 2400000.5
    for c in ("time_mjd", "mag", "mag_err", "flux", "flux_err"):
        if c not in df:
            df[c] = np.nan
        df[c] = pd.to_numeric(df[c], errors="coerce")
        df.loc[~np.isfinite(df[c].to_numpy(dtype=float)), c] = np.nan
    if "band" not in df:
        df["band"] = "unknown"
    df["band"] = df.band.fillna("unknown").astype(str).str.strip().str.lower()
    df["band"] = df.band.replace({"zg": "g", "zr": "r", "zi": "i", "1": "g", "2": "r", "3": "i"})
    if "quality_valid" in df:
        raw = df.quality_valid.fillna("").astype(str).str.strip().str.lower()
        # Supplied unknown quality is not silently certified.
        quality = raw.isin(TRUE)
        quality_unknown = ~raw.isin(TRUE | FALSE)
    else:
        quality = pd.Series(True, index=df.index)
        quality_unknown = pd.Series(True, index=df.index)
    df["quality_status"] = np.where(quality_unknown, "UNSPECIFIED_BASIC_VALUE_FILTER_ONLY", np.where(quality, "SUPPLIED_VALID", "SUPPLIED_INVALID"))
    df["time_valid"] = df.time_mjd.notna()
    # ZTF's documented high-bit quality flag, not a numeric FLAGS threshold.
    if "catflags" in df:
        flags = pd.to_numeric(df.catflags, errors="coerce")
        flagged = flags.notna() & ((flags.fillna(0).astype(np.int64) & 32768) != 0)
    else:
        flagged = pd.Series(False, index=df.index)
    df["catflags_bit32768_rejected"] = flagged
    quality = quality & ~flagged
    df["mag_valid"] = quality & df.mag.notna() & (df.mag <= 50) & df.mag_err.notna() & (df.mag_err > 0)
    df["flux_valid"] = quality & df.flux.notna()
    # Errors are never squared before checking the sign; missing errors do not
    # erase real measurements but prohibit error-based descriptors.
    df["mag_error_valid"] = df.mag_err.notna() & (df.mag_err > 0)
    df["flux_error_valid"] = df.flux_err.notna() & (df.flux_err > 0)
    exact = ["object_id", "band", "time_mjd", "mag", "mag_err", "flux", "flux_err"] + (["ztf_oid"] if "ztf_oid" in df else [])
    # Unknown-time values are not automatically duplicate just because equal.
    duplicate = df.duplicated(exact, keep="first") & df.time_valid
    if "measurement_id" in df:
        mid = df.measurement_id.fillna("").astype(str)
        namespace = "measurement_source" if "measurement_source" in df else None
        keys = ["object_id", "measurement_id"] + ([namespace] if namespace else [])
        duplicate |= df.duplicated(keys, keep="first") & mid.ne("")
    df["duplicate_excluded"] = duplicate
    df["use_mag"] = df.mag_valid & ~duplicate
    df["use_flux"] = df.flux_valid & ~duplicate
    reason = []
    for row in df.itertuples(index=False):
        rr = []
        if row.duplicate_excluded:
            rr.append("EXACT_DUPLICATE")
        if row.quality_status == "SUPPLIED_INVALID":
            rr.append("SUPPLIED_QUALITY_INVALID")
        if row.catflags_bit32768_rejected:
            rr.append("CATFLAGS_BIT32768")
        if not row.mag_valid and not row.flux_valid:
            rr.append("NO_VALID_MAG_OR_FLUX")
        if pd.notna(row.mag) and row.mag > 50:
            rr.append("MAG_GT_50")
        if not row.time_valid:
            rr.append("TIME_UNKNOWN")
        if pd.notna(row.mag) and not row.mag_error_valid:
            rr.append("MAG_ERROR_UNAVAILABLE")
        reason.append(";".join(rr))
    df["feature_exclusion_or_limit"] = reason
    return df


class UnionFind:
    def __init__(self, n):
        self.parent = np.arange(n)
    def find(self, a):
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = int(self.parent[a])
        return a
    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.parent[max(a, b)] = min(a, b)


def assign_splits(objects, match_arcsec=1.0, seed="dataset-v1-20261017"):
    """Conservatively group same IDs and close coordinates before any split."""
    ob = objects.reset_index(drop=True).copy()
    if ob.object_id.duplicated().any():
        raise ValueError("objects must be one row per canonical object_id")
    uf = UnionFind(len(ob))
    for c in ("identity_group_id", "leakage_group_id", "spatial_group_id", "gaia_source_id", "ztf_object_id", "ztf_oid", "_measurement_oid_group_id"):
        if c not in ob:
            continue
        previous = {}
        for i, v in enumerate(ob[c].fillna("").astype(str)):
            if v in ("", "nan", "None", "UNKNOWN", "0"):
                continue
            if v in previous:
                uf.union(i, previous[v])
            else:
                previous[v] = i
    ra = pd.to_numeric(ob.get("ra_deg", pd.Series(np.nan, index=ob.index)), errors="coerce").to_numpy(float)
    dec = pd.to_numeric(ob.get("dec_deg", pd.Series(np.nan, index=ob.index)), errors="coerce").to_numpy(float)
    good = np.flatnonzero(np.isfinite(ra) & np.isfinite(dec) & (dec >= -90) & (dec <= 90))
    pairs_n = 0
    if len(good) > 1 and match_arcsec > 0:
        rr, dd = np.deg2rad(ra[good]), np.deg2rad(dec[good])
        xyz = np.column_stack((np.cos(rr) * np.cos(dd), np.sin(rr) * np.cos(dd), np.sin(dd)))
        pairs = cKDTree(xyz).query_pairs(2 * np.sin(np.deg2rad(match_arcsec / 3600) / 2), output_type="ndarray")
        pairs_n = len(pairs)
        for a, b in pairs:
            uf.union(int(good[a]), int(good[b]))
    roots = [uf.find(i) for i in range(len(ob))]
    groups = {}
    for i, r in enumerate(roots):
        groups.setdefault(r, []).append(i)
    group_ids = {}
    metadata = []
    for root, ii in groups.items():
        canonical = min(str(ob.iloc[i].object_id) for i in ii)
        group_id = "grp_" + hashlib.blake2s(canonical.encode(), digest_size=10).hexdigest()
        known = sorted({str(ob.iloc[i].label) for i in ii if str(ob.iloc[i].label) in KNOWN_LABELS})
        conflicting = len(known) > 1
        label = known[0] if len(known) == 1 else "UNRESOLVED"
        score = hashlib.blake2s((seed + "|" + group_id).encode(), digest_size=16).hexdigest()
        metadata.append((group_id, label, conflicting, score, ii))
        for i in ii:
            group_ids[i] = group_id
    # Exact proportions per class at group level; small classes stay honest.
    allocation = {}
    for label in sorted({m[1] for m in metadata}):
        entries = sorted((m for m in metadata if m[1] == label), key=lambda m: m[3])
        n = len(entries)
        n_valid = max(1, round(n * .1)) if n >= 3 else 0
        n_test = max(1, round(n * .1)) if n >= 3 else 0
        for j, m in enumerate(entries):
            split = "train" if j < n - n_valid - n_test else ("validation" if j < n - n_test else "test")
            if label == "UNRESOLVED":
                split = "excluded_unknown_or_conflicting_label"
            allocation[m[0]] = (split, m[2])
    rows = []
    for i, row in ob.iterrows():
        group_id = group_ids[i]
        split, conflict = allocation[group_id]
        rows.append({"object_id": str(row.object_id), "identity_group_id": group_id,
                     "label": str(row.label), "split": split,
                     "identity_label_conflict": bool(conflict),
                     "test_sealed": split == "test"})
    result = pd.DataFrame(rows)
    leakage = result.groupby("identity_group_id").split.nunique().max() if len(result) else 0
    assert leakage <= 1
    return result, {"seed": seed, "coordinate_group_radius_arcsec": match_arcsec,
                    "close_coordinate_pairs": pairs_n, "independent_identity_groups": len(groups),
                    "conflicting_identity_groups": sum(m[2] for m in metadata),
                    "split_policy": "80/10/10 class-stratified identity-group assignment; test sealed; no model fit",
                    "identity_limit": "Close coordinates grouped conservatively, not asserted a confirmed astrophysical match; unresolved proper-motion/alias identities may remain."}


def describe_values(values, errors, times):
    x = np.asarray(values, float)
    e = np.asarray(errors, float)
    t = np.asarray(times, float)
    n = len(x)
    f = {"n": n}
    if n == 0:
        return f
    median = float(np.median(x))
    f.update(median=median, mad=float(np.median(np.abs(x - median))),
             iqr=float(np.quantile(x, .75) - np.quantile(x, .25)))
    if n >= 2:
        f["std"] = float(np.std(x, ddof=1))
    if n >= 5:
        f["p95_p05"] = float(np.quantile(x, .95) - np.quantile(x, .05))
    witherr = np.isfinite(e) & (e > 0)
    f["n_with_error"] = int(witherr.sum())
    if witherr.any():
        f["median_error"] = float(np.median(e[witherr]))
        w = 1 / np.square(e[witherr])
        mu = float(np.sum(w * x[witherr]) / np.sum(w))
        f["weighted_mean"] = mu
        if witherr.sum() >= 2:
            f["chi2_constant_reduced"] = float(np.sum(w * np.square(x[witherr] - mu)) / (witherr.sum() - 1))
            f["excess_variance"] = float(np.var(x[witherr], ddof=1) - np.mean(e[witherr] ** 2))
    istime = np.isfinite(t)
    tx = pd.DataFrame({"t": t[istime], "x": x[istime]}).groupby("t", sort=True).x.median()
    f["n_unique_times"] = len(tx)
    if len(tx) >= 2:
        tt, xx = tx.index.to_numpy(float), tx.to_numpy(float)
        f["time_span_days"] = float(tt[-1] - tt[0])
        f["cadence_median_days"] = float(np.median(np.diff(tt)))
        variance = float(np.var(xx, ddof=1))
        if variance > 0:
            f["eta"] = float(np.sum(np.diff(xx) ** 2) / ((len(xx) - 1) * variance))
        if len(tx) >= 3 and np.ptp(tt) > 0:
            centered = tt - np.mean(tt)
            f["linear_slope_per_day"] = float(np.sum(centered * (xx - np.mean(xx))) / np.sum(centered ** 2))
    return f


def make_features(objects, measurements, min_epochs=5):
    groups = {k: v for k, v in measurements.groupby("object_id", sort=False)}
    rows, status, selections = [], [], []
    observed_bands = sorted(set(measurements.band))
    bands = [b for b in observed_bands if b.replace("_", "").isalnum()]
    for object_id in objects.object_id:
        row = {"object_id": object_id}
        frame = groups.get(object_id, measurements.iloc[:0])
        ready_bands, recommended_bands, usable_values, time_values, valid_flux = [], [], 0, 0, 0
        for band in bands:
            part = frame.loc[frame.band == band]
            # Distinct ZTF OIDs can use different field/reference zero points.
            # Pick one primary sequence globally within each object/band; keep
            # all other rows in the measurement table, never mix amplitudes.
            segment_column = next((c for c in ("ztf_oid", "segment_id", "ztf_object_id") if c in part and part[c].notna().any()), None)
            if segment_column and len(part):
                ss = part[segment_column].fillna("UNKNOWN").astype(str)
                score = part.assign(_segment=ss).groupby("_segment", sort=True).use_mag.sum()
                best = sorted(score.index, key=lambda k: (-int(score[k]), str(k)))[0]
                primary = part.loc[ss == best]
                selections.append({"object_id": object_id, "band": band, "primary_segment_column": segment_column,
                                   "primary_segment_id": best, "all_segments": len(score),
                                   "primary_valid_mag_rows": int(score[best]), "all_band_rows": len(part),
                                   "primary_rows": len(primary), "selection_rule": "maximum valid magnitude rows; string ID tie break"})
                part = primary
            for quantity, err in (("mag", "mag_err"), ("flux", "flux_err")):
                partv = part.loc[part["use_" + quantity]]
                if quantity == "flux" and len(partv):
                    # Raw flux scales may differ between files; do not pool them.
                    unit_columns = [c for c in ("flux_unit", "flux_scale_id", "measurement_source") if c in partv]
                    inconsistent = any(partv[c].fillna("UNKNOWN").astype(str).nunique() > 1 for c in unit_columns)
                    if inconsistent:
                        continue
                stats = describe_values(partv[quantity], partv[err], partv.time_mjd)
                for key, val in stats.items():
                    row[f"{band}_{quantity}_{key}"] = val
                if quantity == "mag":
                    usable_values += len(partv)
                    time_values += int(partv.time_valid.sum())
                    if stats.get("n_unique_times", 0) >= min_epochs and stats.get("time_span_days", 0) > 0 and band != "unknown":
                        ready_bands.append(band)
                    if stats.get("n_unique_times", 0) >= 20 and stats.get("time_span_days", 0) > 0 and band != "unknown":
                        recommended_bands.append(band)
                else:
                    valid_flux += len(partv)
        # This is an explicitly non-simultaneous color, never a paired color curve.
        if "g_mag_median" in row and "r_mag_median" in row:
            row["g_minus_r_median_noncontemporaneous"] = row["g_mag_median"] - row["r_mag_median"]
        reasons = []
        if not len(frame):
            reasons.append("NO_MATCHED_MEASUREMENTS")
        elif usable_values == 0:
            reasons.append("NO_VALID_MAGNITUDES")
        elif not time_values:
            reasons.append("TIME_UNKNOWN")
        elif not ready_bands:
            reasons.append(f"NO_BAND_WITH_{min_epochs}_UNIQUE_EPOCHS_AND_POSITIVE_SPAN")
        rows.append(row)
        status.append({"object_id": object_id, "measurement_rows": len(frame),
                       "valid_mag_rows": usable_values, "valid_flux_rows": valid_flux,
                       "valid_mag_rows_with_time": time_values,
                       "lightcurve_minimum_ready": bool(ready_bands),
                       "lightcurve_ready_bands": ";".join(ready_bands),
                       "lightcurve_20epoch_recommended": bool(recommended_bands),
                       "lightcurve_20epoch_bands": ";".join(recommended_bands),
                       "lightcurve_limit": ";".join(reasons),
                       "readiness_meaning": "Data-volume/time minimum only, not scientific label or calibration certification"})
    return pd.DataFrame(rows), pd.DataFrame(status), pd.DataFrame(selections)


def feature_registry(columns):
    context = ("_n", "_n_with_error", "_n_unique_times", "_time_span_days", "_cadence_median_days")
    definitions = {
        "median": "Median of valid values within primary OID/band",
        "mad": "Median absolute deviation from median; unscaled",
        "iqr": "75th minus 25th percentile",
        "std": "Sample standard deviation with ddof=1",
        "p95_p05": "95th minus 5th percentile; requires at least 5 values",
        "n": "Number of valid values in primary sequence",
        "n_with_error": "Number with positive finite reported uncertainty",
        "median_error": "Median positive finite reported measurement uncertainty",
        "weighted_mean": "Inverse-variance weighted mean",
        "chi2_constant_reduced": "Sum of squared normalized residuals from weighted mean divided by n_error-1",
        "excess_variance": "Sample variance minus mean reported error squared; signed, not clipped",
        "n_unique_times": "Distinct finite MJD values",
        "time_span_days": "Maximum minus minimum finite MJD",
        "cadence_median_days": "Median spacing of distinct sorted MJD",
        "eta": "Sum consecutive squared differences / ((n_time-1) sample variance), after median collapsing repeated epochs",
        "linear_slope_per_day": "Descriptive unweighted least-squares slope on distinct finite MJD; no predictive model fit",
    }
    entries = []
    for c in columns:
        if c == "object_id":
            continue
        contextual = any(c.endswith(s) for s in context)
        suffix = c.split("_mag_", 1)[-1] if "_mag_" in c else c.split("_flux_", 1)[-1]
        definition = definitions.get(suffix, "g-band median magnitude minus r-band median magnitude; noncontemporaneous")
        value_unit = "mag" if "_mag_" in c or "minus_r" in c else "native flux unit"
        unit = ("count" if suffix in ("n", "n_with_error", "n_unique_times") else
                "day" if suffix.endswith("_days") else
                "dimensionless" if suffix in ("eta", "chi2_constant_reduced") else
                value_unit + "/day" if suffix == "linear_slope_per_day" else
                value_unit + " squared" if suffix == "excess_variance" else value_unit)
        entries.append({"feature": c, "family": "observing_context" if contextual else "measurement_statistics",
                        "default_training_feature": not contextual,
                        "definition": definition, "unit": unit,
                        "missing_value": "blank/NaN; train-only imputation required",
                        "label_derived": False})
    return entries


def build(objects_path, measurements_path, outdir, min_epochs=5, static_path=None, match_arcsec=1.0):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    objects = read_table(objects_path)
    for required in ("object_id", "label"):
        if required not in objects:
            raise ValueError("objects missing " + required)
    objects["object_id"] = objects.object_id.astype(str)
    if objects.object_id.duplicated().any():
        raise ValueError("canonical object IDs are not unique")
    measurements = normalize_measurements(read_table(measurements_path), objects)
    features, statuses, selections = make_features(objects, measurements, min_epochs)
    # All external OIDs, including nonprimary sequences, couple split identities.
    if "ztf_oid" in measurements:
        oid_pairs = measurements[["object_id", "ztf_oid"]].dropna().drop_duplicates()
        oid_to_first = {}
        uf = UnionFind(len(objects))
        obpos = {v: i for i, v in enumerate(objects.object_id)}
        for oid, ztf_oid in oid_pairs.itertuples(index=False, name=None):
            if ztf_oid in oid_to_first:
                uf.union(obpos[oid], obpos[oid_to_first[ztf_oid]])
            else:
                oid_to_first[ztf_oid] = oid
        objects = objects.copy()
        objects["_measurement_oid_group_id"] = ["shared_oid_component_" + str(uf.find(i)) for i in range(len(objects))]
    splits, split_meta = assign_splits(objects, match_arcsec)
    statuses = statuses.merge(splits, on="object_id", how="left", validate="one_to_one")
    statuses["eligible_lightcurve_supervised"] = statuses.lightcurve_minimum_ready & ~statuses.identity_label_conflict & statuses.label.isin(KNOWN_LABELS)
    measurements.to_csv(out / "measurements_feature_validity.csv", index=False)
    features.to_csv(out / "features_lightcurve.csv", index=False)
    statuses.to_csv(out / "object_feature_status.csv", index=False)
    splits.to_csv(out / "splits.csv", index=False)
    selections.to_csv(out / "primary_sequences.csv", index=False)
    registry = feature_registry(features.columns)
    static_count = 0
    if static_path:
        static = read_table(static_path)
        if "object_id" not in static or static.object_id.duplicated().any():
            raise ValueError("static table requires unique object_id")
        forbidden = ("label", "class", "type", "source_id", "catalog", "object_id", "split", "period", "amplitude")
        columns = [c for c in static.columns if c != "object_id"]
        bad = [c for c in columns if any(token in c.lower() for token in forbidden) or c.lower() in ("ra", "ra_deg", "dec", "dec_deg", "l", "b")]
        if bad:
            raise ValueError("explicit static feature whitelist contains leakage/label/metadata candidates: " + repr(bad))
        for c in columns:
            static[c] = pd.to_numeric(static[c], errors="coerce")
        static = objects[["object_id"]].merge(static, on="object_id", how="left", validate="one_to_one")
        static.to_csv(out / "features_static.csv", index=False)
        static_count = int(static[columns].notna().any(axis=1).sum())
        registry.extend({"feature": c, "family": "static_photometry", "default_training_feature": True,
                         "missing_value": "blank/NaN; train-only imputation required", "label_derived": False} for c in columns)
    counts = statuses.groupby("label", dropna=False).agg(objects=("object_id", "size"),
              independent_identity_groups=("identity_group_id", "nunique"),
              with_valid_magnitudes=("valid_mag_rows", lambda x: int((x > 0).sum())),
              lightcurve_minimum_ready=("lightcurve_minimum_ready", "sum"),
              lightcurve_20epoch_recommended=("lightcurve_20epoch_recommended", "sum"),
              eligible_lightcurve_supervised=("eligible_lightcurve_supervised", "sum")).reset_index()
    independent_ready = statuses.loc[statuses.eligible_lightcurve_supervised].groupby("label").identity_group_id.nunique()
    counts["independent_eligible_lightcurve_objects"] = counts.label.map(independent_ready).fillna(0).astype(int)
    counts.to_csv(out / "class_feature_counts.csv", index=False)
    summary = {"objects": len(objects), "measurement_rows": len(measurements),
               "valid_magnitude_rows": int(measurements.use_mag.sum()), "valid_flux_rows": int(measurements.use_flux.sum()),
               "exact_duplicate_rows_excluded": int(measurements.duplicate_excluded.sum()),
               "minimum_unique_epochs_per_band": min_epochs, "static_feature_objects": static_count,
               "lightcurve_ready_objects": int(statuses.lightcurve_minimum_ready.sum()),
               "lightcurve_20epoch_recommended_objects": int(statuses.lightcurve_20epoch_recommended.sum()),
               "eligible_lightcurve_supervised_objects": int(statuses.eligible_lightcurve_supervised.sum()),
               "split": split_meta, "class_counts": counts.to_dict(orient="records"),
               "model_training_performed": False}
    (out / "FEATURE_BUILD_SUMMARY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "FEATURE_REGISTRY.json").write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "features_schema.json").write_text(json.dumps({"features": registry,
          "lightcurve_default_whitelist": [r["feature"] for r in registry if r["default_training_feature"] and r["family"] != "static_photometry"],
          "static_default_whitelist": [r["feature"] for r in registry if r["family"] == "static_photometry"],
          "never_predictors": ["object_id", "label", "label_source", "split", "identity_group_id", "ra_deg", "dec_deg", "ztf_oid", "field", "ccdid", "qid", "catalog_id", "source_catalog", "catalog_period", "catalog_type"],
          "preprocessing": "Imputation/scaling fitted on training split only; test sealed; no predictive model fitted in this build."},
          ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "FEATURES_README.txt").write_text(
        "No model was trained. Features contain only actual measurements; absent values remain NaN.\n"
        "MAG > 50, nonfinite values, nonpositive/missing magnitude errors, supplied invalid quality, CATFLAGS bit32768, and exact duplicates are excluded per method/value. "
        "Negative finite fluxes remain real values.\n"
        "No automatic zero point is added, no numeric FLAGS ordering is used, and CLASS_STAR is not a class label.\n"
        "Per band: median; unscaled MAD; IQR=q75-q25; sample standard deviation; p95-p05 (n>=5); "
        "inverse-variance weighted mean; reduced chi-square around weighted constant; signed sample variance minus mean(error^2); "
        "von Neumann eta; OLS descriptive slope per day. Time statistics use only real finite MJD, with duplicate epochs median-collapsed.\n"
        "g-r is difference of band medians and is explicitly noncontemporaneous. Missing uncertainty never becomes zero. "
        "Flux measurements with multiple source/unit/scale identifiers in a band are not pooled.\n"
        "Each object/band uses only the OID (or segment) with most valid magnitude points; ties use string ID order. Other OIDs remain in long table. "
        "No mixing across field/reference zero points. primary_sequences.csv records the choices.\n"
        "Lightcurve minimum-ready means at least the configured number of distinct real epochs in one known band, positive time span; "
        "it is a data sufficiency marker, not a precise-photometry or class truth certification.\n"
        "Train/validation/test are assigned once to identity groups. Closely separated objects are conservatively assigned to one split. "
        "Unknown/conflicting labels are excluded, not negative classes. Split IDs, class labels, coordinates, catalogue source, "
        "and observing counts/cadence are not default predictor columns. Keep test sealed; learn all imputation/scaling on train only.\n",
        encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--objects", required=True)
    parser.add_argument("--measurements", required=True)
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--static")
    parser.add_argument("--min-epochs", type=int, default=5)
    parser.add_argument("--match-arcsec", type=float, default=1.0)
    args = parser.parse_args()
    result = build(args.objects, args.measurements, args.outdir, args.min_epochs, args.static, args.match_arcsec)
    print(json.dumps(result, ensure_ascii=False, indent=2))
