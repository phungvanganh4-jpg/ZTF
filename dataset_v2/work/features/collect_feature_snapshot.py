"""Freeze completed v2 measurements/features into a readable incremental snapshot.

Reuses cached numerical results. Reads one bounded parquet/CSV batch at a time,
never concatenates the measurement library in memory, never changes inputs or
object/split files. HATS complete DR24 rows supersede API views of the same OID.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "_deps"))
sys.path.insert(0, str(HERE))
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from flux_features import choose_primary_segments, schema

STRING_COLS = ["object_id", "original_object_id", "ztf_oid", "band", "source_segment", "time_kind",
               "flux_unit", "flux_system", "flux_kind", "flux_invalid_reason", "source_file",
               "raw_input_file", "acquisition_kind", "measurement_kind"]
INTEGER_COLS = ["source_epoch_index", "source_row_group", "catflags", "fieldid", "rcid", "ccdid", "qid", "expid"]
FLOAT_COLS = ["time_value", "mjd", "hjd", "hmjd", "mag", "magerr", "clrcoeff", "magzp", "magzprms",
              "flux_native", "flux_error_formal_native", "flux_error_lower_from_mag_native", "flux_error_upper_from_mag_native"]
BOOLEAN_COLS = ["use_flux_native"]
PART_SCHEMA = pa.schema([(c, pa.string()) for c in STRING_COLS] + [(c, pa.int64()) for c in INTEGER_COLS]
                        + [(c, pa.float64()) for c in FLOAT_COLS] + [(c, pa.bool_()) for c in BOOLEAN_COLS])


def strings(frame, names, default=""):
    for name in names:
        if name in frame:
            return frame[name].fillna(default).astype(str)
    return pd.Series(default, index=frame.index)


def numbers(frame, names):
    for name in names:
        if name in frame:
            return pd.to_numeric(frame[name], errors="coerce")
    return pd.Series(np.nan, index=frame.index)


def read_features(path):
    return pd.read_csv(path, dtype={"object_id": str, "ztf_oid": str, "source_segment": str}, low_memory=False)


def collect_candidates(identity):
    frames = []
    for receipt_path in sorted((HERE / "hats_batches").glob("epochs_*.json")):
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt.get("status") != "COMPLETE":
            continue
        table = read_features(Path(receipt["features"]))
        table["source_object_id"] = table.object_id
        table["object_id"] = table.object_id.map(lambda x: identity.get(x, x))
        table["source_batch"] = receipt_path.stem
        table["input_path"] = receipt["input"]
        table["overlay_path"] = receipt["flux_overlay"]
        table["feature_cache_path"] = receipt["features"]
        table["complete_at_ns"] = receipt_path.stat().st_mtime_ns
        table["acquisition_kind"] = "HATS_FULL_DR24" if "epochs_batch_" in receipt_path.stem else "API_FULL_DR24"
        table["priority"] = np.where(table.acquisition_kind == "HATS_FULL_DR24", 3, 2)
        frames.append(table)
    v1 = HERE / "v1_reuse_flux" / "flux_features_by_segment.csv"
    if v1.exists():
        table = read_features(v1)
        table["source_object_id"] = table.object_id
        table["object_id"] = table.object_id.map(lambda x: identity.get(x, x))
        table["source_batch"] = "v1_reuse_flux"
        table["input_path"] = str(HERE / "v1_reuse_flux" / "flux_measurements.csv.gz")
        table["overlay_path"] = table.input_path
        table["feature_cache_path"] = str(v1)
        table["complete_at_ns"] = v1.stat().st_mtime_ns
        table["acquisition_kind"] = "API_V1_TIME_SUBSET"
        table["priority"] = 1
        frames.append(table)
    if not frames:
        raise RuntimeError("No completed numerical batch is available")
    return pd.concat(frames, ignore_index=True)


def choose_canonical(candidates):
    # Only one full-source representation is retained per OID. OID has a fixed
    # filter, field and quadrant, so this does not collapse separate fields.
    conflicts = candidates.groupby("ztf_oid").object_id.nunique()
    conflict_oids = set(conflicts[conflicts > 1].index)
    safe = candidates[~candidates.ztf_oid.isin(conflict_oids)].copy()
    ordered = safe.sort_values(["object_id", "ztf_oid", "priority", "n_rows", "complete_at_ns", "source_batch"],
                               ascending=[True, True, False, False, False, True], kind="stable")
    chosen = ordered.drop_duplicates(["object_id", "ztf_oid"]).copy()
    chosen["canonical_choice_reason"] = np.where(chosen.priority == 3,
        "HATS_COMPLETE_DR24_PREFERRED_NO_API_TIME_MIX", np.where(chosen.priority == 2,
        "API_COMPLETE_DR24_PREFERRED_TO_V1_TIME_SUBSET", "V1_ONLY_AVAILABLE_SEGMENT"))
    # Alternative records preserve every superseded source location for tracing.
    chosen_keys = set(zip(chosen.source_batch, chosen.source_object_id, chosen.ztf_oid))
    alternatives = candidates.copy()
    alternatives["canonical_selected"] = [
        (b, o, oid) in chosen_keys and oid not in conflict_oids
        for b, o, oid in zip(alternatives.source_batch, alternatives.source_object_id, alternatives.ztf_oid)]
    alternatives["exclusion_reason"] = np.where(alternatives.ztf_oid.isin(conflict_oids),
        "OID_OWNER_CONFLICT_PENDING_ROOT_IDENTITY_RESOLUTION", np.where(alternatives.canonical_selected, "", "SUPERSEDED_COMPLETE_SOURCE_VIEW"))
    return chosen, alternatives


def iter_source_chunks(selection, batch_size):
    input_path = Path(selection.input_path.iloc[0])
    if input_path.suffix == ".gz":
        for frame in pd.read_csv(input_path, chunksize=batch_size, low_memory=False,
                                 dtype={"object_id": str, "ztf_oid": str, "source_segment": str}):
            yield frame.reset_index(drop=True), frame.reset_index(drop=True)
        return
    source = pq.ParquetFile(input_path)
    overlay = pq.ParquetFile(Path(selection.overlay_path.iloc[0]))
    if source.metadata.num_rows != overlay.metadata.num_rows:
        raise ValueError("Raw/flux row count mismatch: " + str(input_path))
    for raw_batch, flux_batch in itertools.zip_longest(source.iter_batches(batch_size=batch_size), overlay.iter_batches(batch_size=batch_size)):
        if raw_batch is None or flux_batch is None or raw_batch.num_rows != flux_batch.num_rows:
            raise ValueError("Raw/flux iterator row alignment mismatch: " + str(input_path))
        raw, flux = raw_batch.to_pandas(), flux_batch.to_pandas()
        for column in ["object_id", "ztf_oid"]:
            if not strings(raw, [column]).equals(strings(flux, [column])):
                raise ValueError("Raw/flux identifier alignment mismatch: " + str(input_path))
        yield raw, flux


def canonical_frame(raw, flux, selection, offset):
    raw_ids = strings(raw, ["object_id"])
    oids = strings(raw, ["ztf_oid"])
    selected = {(r.source_object_id, str(r.ztf_oid)): r.object_id for r in selection.itertuples()}
    keys = list(zip(raw_ids, oids))
    keep = np.array([key in selected for key in keys], bool)
    if not keep.any():
        return pd.DataFrame(columns=PART_SCHEMA.names)
    result = pd.DataFrame(index=raw.index)
    result["object_id"] = [selected.get(k, "") for k in keys]
    result["original_object_id"] = raw_ids
    for c in ["ztf_oid", "band", "source_segment", "time_kind", "flux_unit", "flux_system", "flux_kind", "flux_invalid_reason"]:
        result[c] = strings(flux, [c])
    result["source_file"] = strings(raw, ["source_file", "source_url", "source_response_file"])
    result["raw_input_file"] = str(Path(selection.input_path.iloc[0]).relative_to(ROOT))
    result["acquisition_kind"] = str(selection.acquisition_kind.iloc[0])
    result["measurement_kind"] = "ZTF_NATIVE_PSF_MAG"
    index = numbers(raw, ["source_epoch_index"])
    if index.isna().all():
        index = pd.Series(np.arange(offset, offset + len(raw)), index=raw.index)
    result["source_epoch_index"] = index
    for c, aliases in {"source_row_group": ["source_row_group"], "catflags": ["catflags", "catflags_input", "raw_catflags"],
                       "fieldid": ["fieldid", "field", "raw_field"], "rcid": ["rcid"], "expid": ["expid", "raw_expid"]}.items():
        result[c] = numbers(raw, aliases)
    # API CCD/Q values may be hexadecimal in archived CSV; explicit int parsing.
    for c in ["ccdid", "qid"]:
        values = strings(raw, [c, "raw_" + c])
        result[c] = values.map(lambda x: int(x, 16) if x.lower().startswith("0x") else pd.to_numeric(x, errors="coerce"))
    known_rcid = result.rcid.notna()
    result.loc[known_rcid, "ccdid"] = (result.loc[known_rcid, "rcid"] // 4) + 1
    result.loc[known_rcid, "qid"] = (result.loc[known_rcid, "rcid"] % 4) + 1
    missing_rcid = result.rcid.isna() & result.ccdid.notna() & result.qid.notna()
    result.loc[missing_rcid, "rcid"] = (result.loc[missing_rcid, "ccdid"] - 1) * 4 + result.loc[missing_rcid, "qid"] - 1
    for c in FLOAT_COLS:
        if c.startswith("flux_") or c == "time_value":
            result[c] = numbers(flux, [c])
        else:
            aliases = {"mag": ["mag", "mag_input"], "magerr": ["magerr", "mag_err", "mag_error_input"],
                       "mjd": ["mjd", "raw_mjd", "time_mjd"], "hjd": ["hjd", "raw_hjd"]}.get(c, [c, "raw_" + c])
            result[c] = numbers(raw, aliases)
    result.loc[result.time_kind == "HMJD", "hmjd"] = result.loc[result.time_kind == "HMJD", "time_value"]
    result["use_flux_native"] = flux.use_flux_native.astype(bool)
    result = result.loc[keep].copy()
    for c in INTEGER_COLS:
        result[c] = pd.to_numeric(result[c], errors="coerce").astype("Int64")
    return result[PART_SCHEMA.names]


def materialize(chosen, output, batch_size):
    parts_dir = output / "measurements"
    parts_dir.mkdir()
    db = sqlite3.connect(output / "coverage_work.sqlite")
    db.execute("PRAGMA journal_mode=OFF")
    db.execute("CREATE TABLE times(object_id TEXT, band TEXT, time_kind TEXT, time_value REAL, PRIMARY KEY(object_id,band,time_kind,time_value)) WITHOUT ROWID")
    manifests, row_stats = [], {}
    for part_index, (source_batch, selection) in enumerate(chosen.groupby("source_batch", sort=True)):
        output_path = parts_dir / ("part_%05d.parquet" % part_index)
        partial = output_path.with_suffix(".partial")
        writer = pq.ParquetWriter(partial, PART_SCHEMA, compression="zstd")
        offset = rows = valid = removed = 0
        # A source file contains full OID rows. This key also prevents a duplicate
        # re-extracted source index inside that chosen representation counting twice.
        seen = set()
        try:
            for raw, flux in iter_source_chunks(selection, batch_size):
                frame = canonical_frame(raw, flux, selection, offset)
                offset += len(raw)
                if frame.empty:
                    continue
                key_columns = ["object_id", "ztf_oid", "source_segment", "time_kind", "source_epoch_index", "source_file"]
                keep = []
                for key in frame[key_columns].itertuples(index=False, name=None):
                    fresh = key not in seen
                    keep.append(fresh)
                    seen.add(key)
                removed += len(keep) - sum(keep)
                frame = frame.loc[keep]
                writer.write_table(pa.Table.from_pandas(frame, schema=PART_SCHEMA, preserve_index=False))
                rows += len(frame)
                use = frame.use_flux_native.to_numpy(bool)
                valid += int(use.sum())
                clean = frame.loc[use]
                db.executemany("INSERT OR IGNORE INTO times VALUES(?,?,?,?)",
                               clean[["object_id", "band", "time_kind", "time_value"]].itertuples(index=False, name=None))
                for object_id, group in frame.groupby("object_id", sort=False):
                    stat = row_stats.setdefault(object_id, {"actual_rows": 0, "actual_valid_measurements": 0})
                    stat["actual_rows"] += len(group)
                    stat["actual_valid_measurements"] += int(group.use_flux_native.sum())
            db.commit()
        finally:
            writer.close()
        os.replace(partial, output_path)
        manifests.append({"part_path": str(output_path.relative_to(output)), "source_batch": source_batch,
            "source_input_file": str(Path(selection.input_path.iloc[0]).relative_to(ROOT)),
            "flux_overlay_file": str(Path(selection.overlay_path.iloc[0]).relative_to(ROOT)),
            "acquisition_kind": selection.acquisition_kind.iloc[0], "objects": int(selection.object_id.nunique()),
            "segments": len(selection), "rows": rows, "valid_rows": valid, "duplicate_source_indices_removed": removed,
            "time_kinds": "|".join(sorted(selection.time_kind.unique()))})
        print(json.dumps({"part": part_index, "rows": rows, "valid_rows": valid, "source_batch": source_batch}), flush=True)
    grouped = pd.read_sql_query("SELECT object_id,band,time_kind,COUNT(*) AS distinct_valid_epochs,MIN(time_value) AS time_min,MAX(time_value) AS time_max FROM times GROUP BY object_id,band,time_kind", db)
    union = pd.read_sql_query("SELECT object_id,time_kind,COUNT(DISTINCT time_value) AS distinct_valid_epochs,MIN(time_value) AS time_min,MAX(time_value) AS time_max FROM times GROUP BY object_id,time_kind", db)
    db.close()
    return pd.DataFrame(manifests), row_stats, grouped, union


def coverage(chosen, primary, row_stats, grouped, union, all_objects):
    rows = []
    # Index the completed summaries once; metadata-only objects must not scan
    # every measured object/segment again when producing their zero coverage.
    by_object = {k: (len(g), tuple(sorted(set(g.band))))
                 for k, g in chosen.groupby("object_id", sort=False)}
    primary_r = {r.object_id: r for r in primary[primary.band == "r"].itertuples()}
    union_counts = {(r.object_id, r.time_kind): r.distinct_valid_epochs
                    for r in union.drop_duplicates(["object_id", "time_kind"], keep="first").itertuples()}
    union_kinds = {k: g.time_kind.unique() for k, g in union.groupby("object_id", sort=False)}
    for oid in sorted(set(all_objects) | set(by_object)):
        n_segments, bands = by_object.get(oid, (0, ()))
        stat = row_stats.get(oid, {"actual_rows": 0, "actual_valid_measurements": 0})
        r = {"object_id": oid, **stat, "n_source_segments": n_segments,
             "has_actual_valid_time_series": stat["actual_valid_measurements"] > 0,
             "bands_observed": "|".join(bands),
             "g_only": bool("g" in bands and "r" not in bands),
             "primary_r_oid": "", "n_valid_epochs_primary_r": 0, "primary_r_time_kind": "",
             "primary_r_time_min": np.nan, "primary_r_time_max": np.nan, "primary_r_baseline_days": np.nan}
        if oid in primary_r:
            q = primary_r[oid]
            r.update(primary_r_oid=str(q.ztf_oid), n_valid_epochs_primary_r=int(q.n_valid_times),
                     primary_r_time_kind=q.time_kind, primary_r_time_min=q.time_min,
                     primary_r_time_max=q.time_max, primary_r_baseline_days=q.baseline_days)
        for kind in ["HMJD", "MJD", "HJD", "JD"]:
            r["n_distinct_valid_epochs_" + kind.lower()] = int(union_counts.get((oid, kind), 0))
        kinds = union_kinds.get(oid, ())
        r["time_basis_status"] = "MIXED_TIME_BASES_REPORTED_SEPARATELY" if len(kinds) > 1 else (str(kinds[0]) if len(kinds) else "NO_VALID_TIME_SERIES")
        r["r_primary_ge5"] = r["n_valid_epochs_primary_r"] >= 5
        r["r_primary_ge20"] = r["n_valid_epochs_primary_r"] >= 20
        rows.append(r)
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--objects", type=Path)
    parser.add_argument("--identity-map", type=Path, help="object_id,canonical_object_id aliases supplied by root")
    parser.add_argument("--identity-exclusions", type=Path, help="Frozen object_id,ztf_oid association exclusions")
    parser.add_argument("--batch-size", type=int, default=65536)
    args = parser.parse_args()
    output = args.outdir.resolve()
    # Snapshots are immutable. A new path is required, never overwrite one.
    if output.exists() and any(output.iterdir()):
        raise FileExistsError("Use a new empty snapshot directory: " + str(output))
    output.mkdir(parents=True, exist_ok=True)
    identity = {}
    if args.identity_map:
        mapping = pd.read_csv(args.identity_map, dtype=str)
        identity = dict(zip(mapping.object_id, mapping.canonical_object_id))
    all_objects = []
    if args.objects:
        all_objects = pd.read_csv(args.objects, usecols=["object_id"], dtype=str).object_id.tolist()
    candidates = collect_candidates(identity)
    if args.identity_exclusions:
        excluded = pd.read_csv(args.identity_exclusions, dtype=str)
        excluded_keys = set(zip(excluded.object_id, excluded.ztf_oid))
        mask = pd.Series([(str(o),str(z)) in excluded_keys for o,z in zip(candidates.object_id,candidates.ztf_oid)],index=candidates.index)
        candidates.loc[mask].to_csv(output / "ambiguous_associations_excluded.csv.gz",index=False)
        candidates = candidates.loc[~mask].copy()
    if args.objects:
        registered = candidates.object_id.isin(all_objects)
        candidates.loc[~registered].to_csv(output / "awaiting_identity_registration.csv.gz", index=False)
        candidates = candidates.loc[registered].copy()
    chosen, alternatives = choose_canonical(candidates)
    alternatives.to_csv(output / "source_representation_choices.csv.gz", index=False)
    alternatives[alternatives.exclusion_reason == "OID_OWNER_CONFLICT_PENDING_ROOT_IDENTITY_RESOLUTION"].to_csv(output / "OID_OWNER_CONFLICTS.csv", index=False)
    chosen.to_csv(output / "features_by_segment.csv", index=False)
    primary = choose_primary_segments(chosen)
    primary.to_csv(output / "primary_features_by_band.csv", index=False)
    primary[primary.band == "r"].to_csv(output / "primary_r_features.csv", index=False)
    manifests, row_stats, grouped, union = materialize(chosen, output, args.batch_size)
    manifests.to_csv(output / "measurement_parts.csv", index=False)
    grouped.to_csv(output / "coverage_by_band_time_kind.csv", index=False)
    union.to_csv(output / "coverage_by_time_kind.csv", index=False)
    per_object = coverage(chosen, primary, row_stats, grouped, union, all_objects)
    per_object.to_csv(output / "measurement_coverage.csv", index=False)
    (output / "flux_feature_schema.json").write_text(json.dumps(schema(), ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "measurement_schema.json").write_text(json.dumps({
        "fields": [{"name": field.name, "type": str(field.type), "nullable": field.nullable} for field in PART_SCHEMA],
        "time": "time_value must be interpreted with time_kind; MJD/HMJD not combined",
        "flux": "native ZTF mag22.5 flux unit; not Jy; formal error only",
        "raw_input_paths_relative_to": "dataset_v2", "part_paths_relative_to": "this snapshot",
        "default_band": "r; no g fallback", "full_interface": str(HERE / "SNAPSHOT_INTERFACE.md")
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"snapshot": str(output), "candidate_segment_representations": len(candidates),
        "canonical_segments": len(chosen), "canonical_objects_with_measurements": int(chosen.object_id.nunique()),
        "objects_with_valid_measurements": int(per_object.has_actual_valid_time_series.sum()),
        "canonical_rows": int(manifests.rows.sum()), "canonical_valid_rows": int(manifests.valid_rows.sum()),
        "r_primary_ge5_objects": int(per_object.r_primary_ge5.sum()), "r_primary_ge20_objects": int(per_object.r_primary_ge20.sum()),
        "g_only_objects": int(per_object.g_only.sum()), "measurement_parts": len(manifests),
        "oid_owner_conflict_oids": int(alternatives.loc[alternatives.exclusion_reason == "OID_OWNER_CONFLICT_PENDING_ROOT_IDENTITY_RESOLUTION", "ztf_oid"].nunique()),
        "input_features_recomputed": False, "training": False}
    (output / "SNAPSHOT_SUMMARY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "README.txt").write_text(
        "Canonical snapshot of actual downloaded epochs. HATS complete OID rows take precedence over API; API full DR24 takes precedence over v1 time-limited records.\n"
        "All original representations remain referenced in source_representation_choices.csv.gz. No band, OID, flux system or MJD/HMJD concatenation is used for feature values.\n"
        "primary_r_features.csv has only r; g is never substituted. Coverage counts distinct times separately per time kind; it does not add MJD and HMJD counts as distinct observations.\n"
        "measurement_parts.csv lists consistent-schema parquet parts. Raw input and flux-overlay paths are relative to dataset_v2. Original API/HATS files retain additional raw fields.\n"
        "P1/P2 observed values are native-system distribution descriptors. Formal p1/p2/p3 retain qualification masks. No model fitting. coverage_work.sqlite is an internal streaming uniqueness index, not required by the loader.\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
