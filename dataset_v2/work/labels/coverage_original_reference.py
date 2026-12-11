import numpy as np
import pandas as pd

def coverage(chosen, primary, row_stats, grouped, union, all_objects):
    rows = []
    by_object = {k: g for k, g in chosen.groupby("object_id", sort=False)}
    primary_r = {r.object_id: r for r in primary[primary.band == "r"].itertuples()}
    for oid in sorted(set(all_objects) | set(by_object)):
        segments = by_object.get(oid, chosen.iloc[:0])
        stat = row_stats.get(oid, {"actual_rows": 0, "actual_valid_measurements": 0})
        r = {"object_id": oid, **stat, "n_source_segments": len(segments),
             "has_actual_valid_time_series": stat["actual_valid_measurements"] > 0,
             "bands_observed": "|".join(sorted(set(segments.band))),
             "g_only": bool("g" in set(segments.band) and "r" not in set(segments.band)),
             "primary_r_oid": "", "n_valid_epochs_primary_r": 0, "primary_r_time_kind": "",
             "primary_r_time_min": np.nan, "primary_r_time_max": np.nan, "primary_r_baseline_days": np.nan}
        if oid in primary_r:
            q = primary_r[oid]
            r.update(primary_r_oid=str(q.ztf_oid), n_valid_epochs_primary_r=int(q.n_valid_times),
                     primary_r_time_kind=q.time_kind, primary_r_time_min=q.time_min,
                     primary_r_time_max=q.time_max, primary_r_baseline_days=q.baseline_days)
        for kind in ["HMJD", "MJD", "HJD", "JD"]:
            u = union[(union.object_id == oid) & (union.time_kind == kind)]
            r["n_distinct_valid_epochs_" + kind.lower()] = int(u.distinct_valid_epochs.iloc[0]) if len(u) else 0
        kinds = union[union.object_id == oid].time_kind.unique()
        r["time_basis_status"] = "MIXED_TIME_BASES_REPORTED_SEPARATELY" if len(kinds) > 1 else (str(kinds[0]) if len(kinds) else "NO_VALID_TIME_SERIES")
        r["r_primary_ge5"] = r["n_valid_epochs_primary_r"] >= 5
        r["r_primary_ge20"] = r["n_valid_epochs_primary_r"] >= 20
        rows.append(r)
    return pd.DataFrame(rows)
