"""Independent real IRSA DR24 summary view. No network, pixel reads, or fit.

Published summary values are never mixed with locally recomputed lightcurve
statistics. Counts refer to catalogue detections, not locally downloaded epochs.
"""
from __future__ import annotations
import argparse
import json
import math
import sqlite3
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from build_features import UnionFind, assign_splits

CLASSES = {"AGN", "STAR_FORMING_GALAXY", "VARIABLE"}
MAG_COLUMNS = ["meanmag", "medianmag", "weightedmeanmag", "minmag", "maxmag",
               "percentiles_05", "percentiles_10", "percentiles_25", "percentiles_75", "percentiles_90", "percentiles_95"]
NONNEGATIVE = {"magrms", "medianabsdev", "weightedmagrms", "chisq", "vonneumannratio", "stetsonk"}
COUNT_COLUMNS = ["nobs", "nobsrel", "ngoodobs", "ngoodobsrel"]
SUMMARY_COLUMNS = ["meanmag", "medianmag", "magrms", "medianabsdev", "medmagerr", "chisq", "weightedmeanmag", "weightedmagrms",
                   "minmag", "maxmag", "percentiles_05", "percentiles_10", "percentiles_25", "percentiles_75", "percentiles_90",
                   "percentiles_95", "skewness", "smallkurtosis", "vonneumannratio", "stetsonj", "stetsonk", "lineartrend", "maxslope"]
SENTINELS = {-999., -9999., -99999., -999999., -9999999., -99999999.}


def number(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def strread(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def sep_arcsec(ra, dec, ra0, dec0):
    a, d, b, e = map(math.radians, (ra, dec, ra0, dec0))
    z = math.sin((d-e)/2)**2 + math.cos(d)*math.cos(e)*math.sin((a-b)/2)**2
    return math.degrees(2*math.asin(math.sqrt(min(1., max(0., z))))) * 3600


def unit_positions(ra, dec):
    a, d = np.radians(np.asarray(ra, float)), np.radians(np.asarray(dec, float))
    return np.column_stack((np.cos(a)*np.cos(d), np.sin(a)*np.cos(d), np.sin(d)))


def cleaned_summary(row):
    values, reasons = {}, {}
    for col in COUNT_COLUMNS + SUMMARY_COLUMNS:
        raw = row.get(col, "")
        v = number(raw)
        reason = ""
        if v is None:
            reason = "NONFINITE_OR_MISSING"
        elif v in SENTINELS or abs(v) >= 1e20:
            reason = "OBVIOUS_SENTINEL"
        elif col in MAG_COLUMNS and v > 50:
            reason = "MAG_GT50_INCLUDING99"
        elif col == "medmagerr" and v <= 0:
            reason = "NONPOSITIVE_UNCERTAINTY"
        elif col in NONNEGATIVE and v < 0:
            reason = "NEGATIVE_DISPERSION_OR_NONNEGATIVE_STATISTIC"
        elif col in COUNT_COLUMNS and (v < 0 or v != int(v)):
            reason = "INVALID_NONNEGATIVE_INTEGER_COUNT"
        values[col] = np.nan if reason else v
        reasons[col] = reason
    # Published quantiles must be internally ordered. Missing/inconsistent values
    # remain missing; we do not sort the values or manufacture replacement data.
    order = ["percentiles_05", "percentiles_10", "percentiles_25", "percentiles_75", "percentiles_90", "percentiles_95"]
    present = [(c, values[c]) for c in order if np.isfinite(values[c])]
    bad = set()
    for (ca, va), (cb, vb) in zip(present[:-1], present[1:]):
        if va > vb + 1e-6:
            bad.update((ca, cb))
    # The retrieved DR24 rows can contain descending purported percentile values.
    # In that case none of that percentile sequence is interpreted; independent
    # median/mean fields remain usable and are not "repaired" using these fields.
    if bad:
        bad = set(order)
    for col in bad:
        values[col] = np.nan
        reasons[col] = "INCONSISTENT_QUANTILE_ORDER"
    if (np.isfinite(values["minmag"]) and np.isfinite(values["maxmag"]) and values["minmag"] > values["maxmag"]):
        for col in ("minmag", "maxmag"):
            values[col] = np.nan
            reasons[col] = "MIN_EXCEEDS_MAX"
    return values, reasons


def load_labels(database, ids, excluded):
    con = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    labels, rejected = {}, []
    for offset in range(0, len(ids), 800):
        chunk = ids[offset:offset+800]
        query = "SELECT * FROM objects WHERE object_rowid IN (" + ",".join("?" for _ in chunk) + ")"
        for row in con.execute(query, chunk):
            row = dict(row)
            ident = int(row["object_rowid"])
            if ident in excluded:
                rejected.append({"object_rowid": ident, "reason": "ASSOCIATION_EXCLUSION", "detail": json.dumps(excluded[ident], ensure_ascii=False)})
            elif row["label"] not in CLASSES or row["id_label_conflict"] or row["spatial_label_conflict"]:
                rejected.append({"object_rowid": ident, "reason": "UNKNOWN_OR_CONFLICTING_LABEL"})
            else:
                labels[ident] = row
    return con, labels, rejected


def build(args):
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    raw = strread(args.summary)
    selected = strread(args.metadata)
    if "oid" not in raw or "oid" not in selected:
        raise ValueError("Both actual summary response and frozen match metadata require string oid")
    if "object_rowid" not in selected:
        selected["object_rowid"] = selected["target_id"]
    raw["_source_row"] = np.arange(1, len(raw)+1)
    labeldir = Path(args.labels).parent
    exclusion_file = Path(args.exclusions) if args.exclusions else labeldir / "association_exclusions.csv"
    excluded = defaultdict(list)
    if exclusion_file.is_file():
        for row in strread(exclusion_file).to_dict("records"):
            excluded[int(row["object_rowid"])].append(row)
    ids = sorted({int(v) for v in selected.object_rowid if str(v).isdigit()})
    con, labels, rejected = load_labels(args.labels, ids, excluded)
    # Repeated identical responses are harmless; conflicting values for an OID
    # are not resolved by choosing whichever response happened to arrive first.
    available = {}
    duplicate_rows = 0
    for oid, group in raw.groupby("oid", sort=False):
        compare = [c for c in COUNT_COLUMNS+SUMMARY_COLUMNS+["ra", "dec", "fid", "filtercode"] if c in group]
        if len(group[compare].drop_duplicates()) > 1:
            rejected.append({"ztf_oid": oid, "reason": "CONFLICTING_SUMMARY_RESPONSES"})
            continue
        duplicate_rows += len(group)-1
        row = group.iloc[0].to_dict()
        values, reasons = cleaned_summary(row)
        if not any(np.isfinite(values[c]) for c in SUMMARY_COLUMNS):
            rejected.append({"ztf_oid": oid, "reason": "NO_FINITE_VALID_SUMMARY_VALUE"})
            continue
        available[oid] = {"raw": row, "values": values, "reasons": reasons}
    # Only real returned OIDs with valid fixed associations are materialized.
    associations = []
    for row in selected.to_dict("records"):
        oid = str(row["oid"])
        ident = int(row["object_rowid"])
        if ident not in labels or oid not in available:
            continue
        ll = labels[ident]
        rr = available[oid]["raw"]
        coordinate = [number(rr.get(c, row.get(c))) for c in ("ra", "dec")]
        if any(v is None for v in coordinate):
            rejected.append({"object_rowid": ident, "ztf_oid": oid, "reason": "SUMMARY_COORDINATE_MISSING"})
            continue
        actual_sep = sep_arcsec(*coordinate, float(ll["ra_deg"]), float(ll["dec_deg"]))
        if actual_sep > 1.0:
            rejected.append({"object_rowid": ident, "ztf_oid": oid, "reason": "SUMMARY_POSITION_OUTSIDE_1ARCSEC", "sep_arcsec": actual_sep})
            continue
        band = {"zr": "r", "r": "r", "zg": "g", "g": "g", "zi": "i", "i": "i"}.get(rr.get("filtercode", row.get("filtercode", "")))
        if band != "r":
            rejected.append({"object_rowid": ident, "ztf_oid": oid, "reason": "NOT_R_BAND_SUMMARY_VIEW"})
            continue
        associations.append({"object_rowid": ident, "oid": oid, "band": band, "sep_arcsec": actual_sep,
                             "ztf_ra_deg": coordinate[0], "ztf_dec_deg": coordinate[1]})
    if not associations:
        raise ValueError("No valid actual published summary remains after fixed label/association checks")
    active_ids = sorted({a["object_rowid"] for a in associations})
    index = {v: i for i, v in enumerate(active_ids)}
    uf = UnionFind(len(active_ids))
    group_seen, oid_seen = {}, {}
    for ident in active_ids:
        group = str(labels[ident]["spatial_group_id"])
        if group in group_seen:
            uf.union(index[ident], index[group_seen[group]])
        else:
            group_seen[group] = ident
    edge_file = labeldir / "association_identity_edges.csv"
    identity_edges_used = 0
    if edge_file.is_file():
        for edge in strread(edge_file).to_dict("records"):
            aa, bb = int(edge["target_id_a"]), int(edge["target_id_b"])
            if aa in index and bb in index:
                uf.union(index[aa], index[bb])
                identity_edges_used += 1
    for a in associations:
        if a["oid"] in oid_seen:
            uf.union(index[a["object_rowid"]], index[oid_seen[a["oid"]]])
        else:
            oid_seen[a["oid"]] = a["object_rowid"]
    unit = unit_positions([labels[i]["ra_deg"] for i in active_ids], [labels[i]["dec_deg"] for i in active_ids])
    radius = 2*math.sin(math.radians(1/3600)/2)
    coordinate_pairs = cKDTree(unit).query_pairs(radius, output_type="ndarray")
    for a, b in coordinate_pairs:
        uf.union(int(a), int(b))
    # Also protect against two catalog labels linked to adjacent ZTF positions.
    assocunit = unit_positions([a["ztf_ra_deg"] for a in associations], [a["ztf_dec_deg"] for a in associations])
    ztf_pairs = cKDTree(assocunit).query_pairs(radius, output_type="ndarray")
    for aa, bb in ztf_pairs:
        uf.union(index[associations[int(aa)]["object_rowid"]], index[associations[int(bb)]["object_rowid"]])
    members = defaultdict(list)
    for ident in active_ids:
        members[uf.find(index[ident])].append(ident)
    canonical, conflicts = {}, set()
    for ii in members.values():
        labs = {labels[i]["label"] for i in ii}
        if len(labs) != 1:
            conflicts.update(ii)
            rejected.append({"object_rowids": ";".join(map(str, ii)), "reason": "IDENTITY_GROUP_LABEL_CONFLICT", "labels": ";".join(sorted(labs))})
        else:
            for i in ii:
                canonical[i] = "obj_" + str(min(ii)).zfill(10)
    byobject = defaultdict(list)
    for a in associations:
        if a["object_rowid"] in canonical:
            byobject[canonical[a["object_rowid"]]].append(a)
    object_rows, feature_rows, label_rows, status_rows, observable_rows = [], [], [], [], []
    source_definitions = {}
    schema_metadata = labeldir / "irsa_tap_ztf_columns_metadata.csv"
    if schema_metadata.is_file():
        source_definitions = {r["column_name"]: r["description"] for r in strread(schema_metadata).to_dict("records")}
    default_names = [c for c in SUMMARY_COLUMNS if c not in ("lineartrend", "maxslope")]
    feature_names = ["pub_r_"+c for c in default_names] + ["pub_r_iqr", "pub_r_p95_p05", "pub_r_mag_range"]
    for object_id, aa in sorted(byobject.items()):
        ii = sorted({a["object_rowid"] for a in aa})
        # Select only among actual returned sequences; no per-feature OID mixing.
        def score(a):
            val = available[a["oid"]]["values"]
            n = val["ngoodobsrel"]
            return (-(n if np.isfinite(n) else -1), a["sep_arcsec"], a["oid"])
        primary = sorted(aa, key=score)[0]
        oid = primary["oid"]
        datum = available[oid]
        val, reasons = datum["values"], datum["reasons"]
        representative = labels[min(ii)]
        ft = {"object_id": object_id}
        ft.update({"pub_r_"+c: val[c] for c in default_names})
        for name, high, low in (("iqr", "percentiles_75", "percentiles_25"), ("p95_p05", "percentiles_95", "percentiles_05"), ("mag_range", "maxmag", "minmag")):
            diff = val[high]-val[low]
            ft["pub_r_"+name] = diff if np.isfinite(diff) and diff >= 0 else np.nan
        core = np.isfinite(val["medianmag"]) and np.isfinite(val["medmagerr"]) and np.isfinite(val["magrms"])
        n = val["ngoodobsrel"]
        eligible5 = bool(core and np.isfinite(n) and n >= 5)
        recommended20 = bool(core and np.isfinite(n) and n >= 20)
        limit = []
        if not core:
            limit.append("CORE_MEDIAN_UNCERTAINTY_OR_RMS_INVALID")
        if not np.isfinite(n):
            limit.append("RELEASE_GOOD_OBSERVATION_COUNT_UNKNOWN")
        elif n < 20:
            limit.append("RELEASE_GOOD_OBSERVATIONS_LT20")
        object_rows.append({"object_id": object_id, "label": representative["label"], "subclass": representative["subclass"],
            "ra_deg": representative["ra_deg"], "dec_deg": representative["dec_deg"], "coord_epoch": representative["coord_epoch"],
            "identity_group_id": object_id, "spatial_group_id": representative["spatial_group_id"],
            "member_object_rowids": ";".join(map(str, ii)), "member_object_keys": ";".join(labels[i]["object_key"] for i in ii),
            "primary_ztf_oid": oid, "ztf_oid": oid, "all_summary_oids": ";".join(sorted({a["oid"] for a in aa})),
            "n_summary_oids": len({a["oid"] for a in aa}), "band": "r", "match_sep_arcsec": primary["sep_arcsec"],
            "label_source": ";".join(sorted({labels[i]["catalog"] for i in ii})),
            "measurement_kind": "PUBLISHED_LIGHTCURVE_SUMMARY", "summary_source_table": "ztf_objects_dr24",
            "summary_source_file": str(Path(args.summary).resolve()), "summary_source_row": datum["raw"]["_source_row"],
            "published_nobs": val["nobs"], "published_nobsrel": val["nobsrel"], "published_ngoodobsrel": n,
            "local_epoch_count_claimed": False, "summary_recomputed_from_local_epochs": False})
        feature_rows.append(ft)
        status_rows.append({"object_id": object_id, "label": representative["label"], "primary_ztf_oid": oid,
                           "summary_values_valid": sum(np.isfinite(v) for k,v in ft.items() if k != "object_id"),
                           "published_ngoodobsrel": n, "published_summary_5obs_eligible": eligible5,
                           "published_summary_20obs_recommended": recommended20,
                           "summary_limit": ";".join(limit), "local_lightcurve_complete": False,
                           "counts_meaning": "Published release detections not associated with bad pixels; not downloaded local epochs"})
        seenrecords = set()
        for ident in ii:
            for record in con.execute("SELECT * FROM label_records WHERE object_key=?", (labels[ident]["object_key"],)):
                rr = dict(record)
                if rr["record_id"] in seenrecords:
                    continue
                seenrecords.add(rr["record_id"])
                label_rows.append({"object_id": object_id, "adopted_label": representative["label"], "member_object_rowid": ident, **rr})
        for a in sorted(aa, key=lambda a:(a["oid"], a["object_rowid"])):
            data = available[a["oid"]]
            observable_rows.append({"object_id": object_id, "member_object_rowid": a["object_rowid"], "ztf_oid": a["oid"],
                "is_primary": a["oid"] == oid, "band": "r", "match_sep_arcsec": a["sep_arcsec"],
                "measurement_kind": "published_lightcurve_summary", "source_table": "ztf_objects_dr24",
                "raw_summary_json": json.dumps(data["raw"], ensure_ascii=False),
                **{"clean_"+c: data["values"][c] for c in COUNT_COLUMNS+SUMMARY_COLUMNS},
                "invalid_fields_json": json.dumps({k:v for k,v in data["reasons"].items() if v}, ensure_ascii=False)})
    con.close()
    objects, features, statuses = pd.DataFrame(object_rows), pd.DataFrame(feature_rows), pd.DataFrame(status_rows)
    if objects.empty:
        raise ValueError("No nonconflicting independently identified summary object remains")
    splits, splitmeta = assign_splits(objects)
    statuses = statuses.merge(splits[["object_id", "split", "identity_label_conflict"]], on="object_id", validate="one_to_one")
    statuses.loc[statuses.identity_label_conflict, ["published_summary_5obs_eligible", "published_summary_20obs_recommended"]] = False
    counts = statuses.groupby("label").agg(independent_objects=("object_id", "nunique"),
        published_summary_5obs_eligible=("published_summary_5obs_eligible", "sum"),
        published_summary_20obs_recommended=("published_summary_20obs_recommended", "sum")).reset_index()
    objects.to_csv(out/"objects.csv", index=False)
    pd.DataFrame(label_rows).to_csv(out/"labels.csv", index=False)
    features.to_csv(out/"features.csv", index=False)
    statuses.to_csv(out/"object_feature_status.csv", index=False)
    splits.to_csv(out/"splits.csv", index=False)
    counts.to_csv(out/"class_counts.csv", index=False)
    pd.DataFrame(observable_rows).drop_duplicates(["object_id", "ztf_oid"]).to_csv(out/"published_summary_observables.csv.gz", index=False, compression="gzip")
    pd.DataFrame(rejected).to_csv(out/"exclusions.csv", index=False)
    actual_whitelist = [c for c in feature_names if features[c].notna().any()]
    entries = []
    for c in default_names:
        entries.append({"feature": "pub_r_"+c, "source_column": c, "source_table": "ztf_objects_dr24",
                        "definition": source_definitions.get(c, "As published; no local redefinition"),
                        "unit": "mag" if c in MAG_COLUMNS or c in ("magrms", "medianabsdev", "medmagerr", "weightedmagrms") else "as published statistic",
                        "default_training_feature": "pub_r_"+c in actual_whitelist, "label_derived": False,
                        "measurement_kind": "published_lightcurve_summary", "recomputed_locally": False})
    for name, definition in (("iqr", "Published percentiles_75 minus percentiles_25"), ("p95_p05", "Published percentiles_95 minus percentiles_05"), ("mag_range", "Published maxmag minus minmag")):
        entries.append({"feature": "pub_r_"+name, "source_table": "ztf_objects_dr24", "definition": definition, "unit": "mag",
                        "default_training_feature": "pub_r_"+name in actual_whitelist, "label_derived": False, "measurement_kind": "difference_of_published_summary_values", "recomputed_from_epochs": False})
    schema = {"view": "IRSA_DR24_PUBLISHED_R_LIGHTCURVE_SUMMARY", "default_whitelist": actual_whitelist,
              "published_summary_default_whitelist": actual_whitelist, "features": entries,
              "never_predictors": ["object_id", "label", "label_source", "catalog", "subclass", "ra_deg", "dec_deg", "ztf_oid", "field", "ccdid", "qid", "split", "identity_group_id", "catalog_period", "nobs", "nobsrel", "ngoodobsrel"],
              "excluded_default_fields": {"lineartrend": "Published slope time units unavailable in downloaded schema", "maxslope": "Published slope time units unavailable in downloaded schema"},
              "missing_policy": "Invalid/nonfinite/sentinel values remain blank; learn imputation/scaling on training only",
              "summary_scope": "Definitions refer to catalogue nobs. NOT the MJD58849-59945 local epoch subset; NOT recomputed using local catflags filter.",
              "validation_scope": "Published ngoodobsrel>=20 is a catalogue count gate, not certification that each statistic only used clean local epochs."}
    for name in ("feature_schema.json", "features_schema.json"):
        (out/name).write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"actual_response_rows": len(raw), "actual_unique_response_oids": raw.oid.nunique(),
               "identical_duplicate_response_rows": duplicate_rows, "available_valid_summary_oids": len(available),
               "accepted_association_rows": len(associations), "independent_objects": len(objects),
               "class_counts": counts.to_dict("records"), "feature_columns": len(feature_names), "default_feature_columns": len(actual_whitelist),
               "invalid_feature_cells": int(features[feature_names].isna().sum().sum()),
               "all_missing_features": [c for c in feature_names if features[c].isna().all()],
               "conflicting_identity_member_rows_excluded": len(conflicts), "association_identity_edges_used": identity_edges_used,
               "coordinate_pairs_1arcsec": len(coordinate_pairs), "ztf_position_pairs_1arcsec": len(ztf_pairs),
               "split": splitmeta, "splits_counts": statuses.groupby(["label", "split"]).size().rename("n").reset_index().to_dict("records"),
               "training_performed": False, "local_lightcurve_rows_fabricated": 0,
               "core_requirement": "Valid published medianmag, positive medmagerr and nonnegative magrms; recommended published ngoodobsrel>=20",
               "limits": "Real published summary view only; no full epoch series claimed. Invalid fields are masked individually. Test remains sealed."}
    (out/"SUMMARY_BUILD_REPORT.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", required=True)
    ap.add_argument("--metadata", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--exclusions")
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    print(json.dumps(build(args), ensure_ascii=False, indent=2))
