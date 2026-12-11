"""Read the current immutable dataset_v2 release. This module never trains.

Default reads include ACCEPTED train/validation objects only. Test access is
explicit via include_test=True; quarantine and pending labels remain excluded.
Native flux descriptors and published summaries are separate feature views.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if (ROOT / "_deps").is_dir():
    sys.path.insert(0, str(ROOT / "_deps"))

import pandas as pd

OBSERVED_FEATURES = ("p1_observed", "p2_observed")
PUBLISHED_FEATURES = (
    "pub_meanmag", "pub_medianmag", "pub_magrms", "pub_medianabsdev",
    "pub_medmagerr", "pub_chisq", "pub_minmag", "pub_maxmag",
    "pub_skewness", "pub_vonneumannratio", "pub_mag_range",
)
DEVELOPMENT_SPLITS = frozenset(("train", "validation"))


def _inside_root(relative):
    path = (ROOT / str(relative)).resolve()
    if path != ROOT and ROOT not in path.parents:
        raise ValueError("Release metadata points outside dataset_v2: " + str(relative))
    return path


def _context():
    pointer = ROOT / "CURRENT_RELEASE.json"
    if not pointer.exists():
        raise FileNotFoundError("dataset_v2 has no CURRENT_RELEASE.json yet; wait for a published local batch")
    current = json.loads(pointer.read_text(encoding="utf-8-sig"))
    release = _inside_root(current["release_path"])
    info = json.loads((release / "feature_snapshot.json").read_text(encoding="utf-8-sig"))
    snapshot = _inside_root(info["path"])
    return release, snapshot


def _read_csv(path, **kwargs):
    return pd.read_csv(path, dtype={"object_id": str, "ztf_oid": str}, low_memory=False, **kwargs)


def _test_split(value):
    # Supports both the inherited test set and explicitly named new-sky tests.
    return str(value) == "test" or str(value).startswith("test_")


def _requested_splits(split, include_test, available):
    if split is None:
        requested = set(DEVELOPMENT_SPLITS)
        if include_test:
            requested.update(s for s in available if _test_split(s))
    else:
        requested = {split} if isinstance(split, str) else set(split)
        requested = {"validation" if s in {"val", "valid"} else str(s) for s in requested}
    blocked = requested - DEVELOPMENT_SPLITS - {s for s in requested if _test_split(s)}
    if blocked:
        raise ValueError("Quarantine, pending, or unknown splits are not training views: " + ", ".join(sorted(blocked)))
    if any(_test_split(s) for s in requested) and not include_test:
        raise PermissionError("Test sets are sealed by default; set include_test=True for explicit test access")
    return requested


def _band(band):
    if band not in {"g", "r", "i"}:
        raise ValueError("band must be 'g', 'r', or 'i'; bands are never combined")
    return band


def _minimum(value):
    if isinstance(value, bool) or int(value) != value or value < 0:
        raise ValueError("min_points must be a nonnegative integer")
    return int(value)


def _select_objects(context, split=None, require_timeseries=False, min_points=0, band="r", include_test=False):
    release, snapshot = context
    band = _band(band)
    minimum = _minimum(min_points)
    objects = _read_csv(release / "objects.csv")
    required = {"object_id", "label", "label_status"}
    if not required.issubset(objects.columns):
        raise ValueError("objects.csv missing required fields: " + str(sorted(required - set(objects))))
    if objects.object_id.duplicated().any():
        raise ValueError("objects.csv must contain one canonical row per object_id")
    split_table = _read_csv(release / "splits.csv")[["object_id", "split"]]
    if split_table.object_id.duplicated().any():
        raise ValueError("splits.csv contains duplicate object_id values")
    if "split" in objects:
        check = objects[["object_id", "split"]].merge(split_table, on="object_id", how="left", suffixes=("", "_frozen"), validate="one_to_one")
        if (check.split.fillna("") != check.split_frozen.fillna("")).any():
            raise ValueError("objects.csv and frozen splits.csv disagree")
    else:
        objects = objects.merge(split_table, on="object_id", how="left", validate="one_to_one")
    allowed_splits = _requested_splits(split, include_test, set(objects.split.dropna().astype(str)))
    objects = objects.loc[objects.label_status.eq("ACCEPTED") & objects.split.isin(allowed_splits)].copy()
    primary = _read_csv(snapshot / "primary_features_by_band.csv")
    primary = primary.loc[primary.band.eq(band), ["object_id", "ztf_oid", "n_valid_times", "time_kind", "time_min", "time_max", "baseline_days"]].copy()
    if primary.object_id.duplicated().any():
        raise ValueError("Feature snapshot has duplicate primary segments for the requested band")
    primary = primary.rename(columns={"ztf_oid": "primary_series_oid", "n_valid_times": "band_valid_points",
        "time_kind": "band_time_kind", "time_min": "band_time_min", "time_max": "band_time_max", "baseline_days": "band_baseline_days"})
    # Prefixes avoid mistaking published nobs for locally acquired epoch counts.
    for col in primary.columns:
        if col != "object_id" and col in objects:
            objects = objects.drop(columns=[col])
    objects = objects.merge(primary, on="object_id", how="left", validate="one_to_one")
    objects["requested_band"] = band
    objects["band_valid_points"] = objects.band_valid_points.fillna(0).astype("int64")
    objects["has_valid_timeseries_in_band"] = objects.band_valid_points.gt(0)
    threshold = max(minimum, 1 if require_timeseries else 0)
    if threshold:
        objects = objects.loc[objects.band_valid_points.ge(threshold)].copy()
    objects.attrs.update(release=str(release), snapshot=str(snapshot), test_access_explicit=bool(include_test),
                         selection="ACCEPTED labels only; no quarantine; no band substitution")
    return objects.reset_index(drop=True)


def load_objects(split=None, require_timeseries=False, min_points=0, band="r", *, include_test=False):
    """Return accepted objects and actual coverage for one requested band.

    split=None means train+validation. require_timeseries=True requires at least
    one valid actual epoch; set min_points explicitly (for example 20) for a
    longer-sequence subset. g is never substituted for missing r.
    """
    return _select_objects(_context(), split, require_timeseries, min_points, band, include_test)


def load_features(view="observed_flux", band="r", split=None, min_points=None, *, include_test=False):
    """Return a numeric DataFrame indexed by object_id, without labels/IDs as X.

    observed_flux: two observed native-flux descriptors, default min_points=20.
    published_comparison: original eleven summary features, default min_points=0.
    Explicit min_points always refers to ACTUAL local epochs in that band, never
    to a publisher's nobs count. No imputation, scaling, or fitting is performed.
    """
    context = _context()
    release, snapshot = context
    _band(band)
    if view not in {"observed_flux", "published_comparison"}:
        raise ValueError("view must be 'observed_flux' or 'published_comparison'")
    minimum = (20 if view == "observed_flux" else 0) if min_points is None else _minimum(min_points)
    objects = _select_objects(context, split, view == "observed_flux", minimum, band, include_test)
    if view == "observed_flux":
        raw = _read_csv(snapshot / "primary_features_by_band.csv")
        features = list(OBSERVED_FEATURES)
    else:
        raw = _read_csv(release / "published_features.csv")
        features = list(PUBLISHED_FEATURES)
    if "band" not in raw:
        raise ValueError("Feature view lacks explicit band; refusing to infer r")
    raw = raw.loc[raw.band.eq(band) & raw.object_id.isin(objects.object_id)].copy()
    if raw.object_id.duplicated().any():
        raise ValueError("Feature view contains more than one primary row per object/band")
    missing = set(features) - set(raw)
    if missing:
        raise ValueError("Feature view missing fields: " + str(sorted(missing)))
    frame = raw.set_index("object_id")[features].apply(pd.to_numeric, errors="coerce")
    # Preserve selected object ordering without manufacturing absent rows.
    frame = frame.reindex([oid for oid in objects.object_id if oid in frame.index])
    frame.attrs.update(view=view, band=band, release=str(release), snapshot=str(snapshot), min_actual_points=minimum,
        feature_columns=features, includes_labels=False, includes_period_or_redshift=False,
        qualification=("Observed native-system distribution descriptors; not certified intrinsic P1/P2/P3"
                       if view == "observed_flux" else "Published summary comparison, not a complete local time series"))
    return frame


def iter_measurements(object_ids, band=None, valid_only=True, batch_size=65536, *, include_test=False):
    """Yield bounded pandas batches of actual canonical measurements.

    IDs must be accepted and in train/validation unless include_test=True.
    None selects all permitted objects. OIDs, source segments, and time_kind
    remain in each row; the loader never concatenates flux systems or bands.
    """
    if band is not None:
        _band(band)
    if isinstance(batch_size, bool) or int(batch_size) != batch_size or batch_size <= 0:
        raise ValueError("batch_size must be a positive integer")
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    context = _context()
    _, snapshot = context
    allowed = _select_objects(context, include_test=include_test)
    allowed_ids = set(allowed.object_id)
    requested = allowed_ids if object_ids is None else ({object_ids} if isinstance(object_ids, str) else {str(x) for x in object_ids})
    rejected = requested - allowed_ids
    if rejected:
        raise PermissionError("Requested IDs are unknown, pending/quarantined, or sealed test objects; no data returned: " + ", ".join(sorted(rejected)[:5]))
    if not requested:
        return
    values = pa.array(sorted(requested), type=pa.string())
    manifest = _read_csv(snapshot / "measurement_parts.csv")
    for part in manifest.part_path:
        path = (snapshot / part.replace("\\", "/")).resolve()
        if snapshot not in path.parents:
            raise ValueError("Measurement manifest path leaves its snapshot")
        for batch in pq.ParquetFile(path).iter_batches(batch_size=int(batch_size)):
            mask = pc.is_in(batch.column("object_id"), value_set=values)
            if band is not None:
                mask = pc.and_(mask, pc.equal(batch.column("band"), band))
            if valid_only:
                mask = pc.and_(mask, pc.fill_null(batch.column("use_flux_native"), False))
            selected = batch.filter(mask)
            if selected.num_rows:
                frame = selected.to_pandas()
                frame.attrs.update(release=str(context[0]), snapshot=str(snapshot), valid_only=bool(valid_only),
                                   time_instruction="Read time_value together with time_kind; preserve source_segment")
                yield frame


__all__ = ["load_objects", "load_features", "iter_measurements", "OBSERVED_FEATURES", "PUBLISHED_FEATURES"]
