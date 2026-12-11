"""Carry authoritative summary splits into the local epoch subset, without fit.

New LC-only identities receive stable hash-based 80/10/10 assignment. Existing
summary assignments never change. Actual cross-view identity conflicts fail
explicitly instead of silently placing one object into two partitions.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from build_features import UnionFind


def tokens(value):
    s = str(value).strip()
    if s in ("", "nan", "None", "UNKNOWN"):
        return []
    if s.startswith("["):
        try:
            return [str(v) for v in json.loads(s)]
        except Exception:
            pass
    return [v.strip() for v in s.replace("|", ";").replace(",", ";").split(";") if v.strip()]


def reconcile(summary_objects, summary_splits, lc_objects, lc_features, lc_status, outdir, coadd_objects=None):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    so = pd.read_csv(summary_objects, dtype=str, keep_default_na=False)
    ss = pd.read_csv(summary_splits, dtype=str, keep_default_na=False)
    lo = pd.read_csv(lc_objects, dtype=str, keep_default_na=False)
    rows = [("summary", r) for r in so.to_dict("records")] + [("local_epochs", r) for r in lo.to_dict("records")]
    co = pd.read_csv(coadd_objects, dtype=str, keep_default_na=False) if coadd_objects else pd.DataFrame()
    rows += [("existing_coadd", r) for r in co.to_dict("records")]
    uf = UnionFind(len(rows))
    seen = {}
    for i, (view, row) in enumerate(rows):
        keys = [("object", row["object_id"])]
        for c in ("spatial_group_id", "catalog_spatial_group_id"):
            if row.get(c, ""):
                keys += [("spatial", row[c])]
        for c in ("ztf_oids", "all_summary_oids", "primary_ztf_oid", "ztf_oid"):
            keys += [("ztf", v) for v in tokens(row.get(c, ""))]
        for c in ("catalog_object_rowids", "member_object_rowids"):
            keys += [("catalog_row", v) for v in tokens(row.get(c, ""))]
        for c in ("catalog_object_keys", "member_object_keys"):
            keys += [("catalog_key", v) for v in tokens(row.get(c, ""))]
        for key in keys:
            if key in seen:
                uf.union(i, seen[key])
            else:
                seen[key] = i
    ra = np.asarray([float(r["ra_deg"]) for _,r in rows])
    dec = np.asarray([float(r["dec_deg"]) for _,r in rows])
    a, d = np.radians(ra), np.radians(dec)
    unit = np.column_stack((np.cos(a)*np.cos(d), np.sin(a)*np.cos(d), np.sin(d)))
    close = cKDTree(unit).query_pairs(2*math.sin(math.radians(1/3600)/2), output_type="ndarray")
    for i, j in close:
        uf.union(int(i), int(j))
    groups = defaultdict(list)
    for i in range(len(rows)):
        groups[uf.find(i)].append(i)
    split_lookup = {r["object_id"]: r for r in ss.to_dict("records")}
    assignments, errors = [], []
    for indices in groups.values():
        roots = [rows[i][1]["object_id"] for i in indices if rows[i][0] == "summary"]
        supplemental = [(rows[i][0],rows[i][1]) for i in indices if rows[i][0] != "summary"]
        local = [r for view,r in supplemental if view == "local_epochs"]
        labels = {rows[i][1]["label"] for i in indices}
        known_splits = {split_lookup[r]["split"] for r in roots}
        if len(labels) > 1 or len(known_splits) > 1:
            errors.append({"summary_objects": roots, "supplemental_objects": [{"view":v,"object_id":r["object_id"]} for v,r in supplemental],
                           "labels": sorted(labels), "known_splits": sorted(known_splits),
                           "reason": "CROSS_VIEW_IDENTITY_LABEL_OR_SPLIT_CONFLICT"})
            continue
        if roots:
            authority = min(roots)
            chosen = split_lookup[authority]
            split = chosen["split"]
            group_id = chosen["identity_group_id"]
            rule = "INHERIT_FROZEN_SUMMARY_IDENTITY_SPLIT"
        else:
            spatial_keys = [r.get("spatial_group_id",r.get("catalog_spatial_group_id","")) for _,r in supplemental]
            spatial_keys = [x for x in spatial_keys if x]
            authority = "spatial_"+min(spatial_keys) if spatial_keys else min(r["object_id"] for _,r in supplemental)
            digest = hashlib.blake2s(("dataset-v1-20261017|supplemental-only|"+authority).encode(), digest_size=16).hexdigest()
            score = int(digest[:16],16)/2**64
            split = "train" if score < .8 else ("validation" if score < .9 else "test")
            group_id = "grp_supp_" + hashlib.blake2s(authority.encode(), digest_size=10).hexdigest()
            rule = "STABLE_80_10_10_HASH_NEW_IDENTITY_ONLY"
        for view,r in supplemental:
            assignments.append({"object_id": r["object_id"], "identity_group_id": group_id, "label": r["label"],
                "split": split, "identity_label_conflict": False, "test_sealed": split == "test",
                "in_published_summary_view": bool(roots), "summary_authority_object_id": authority if roots else "",
                "assignment_rule": rule, "view": view, "current_training_input_allowed": view != "existing_coadd"})
    if errors:
        (out/"CROSS_VIEW_CONFLICTS.json").write_text(json.dumps(errors,ensure_ascii=False,indent=2), encoding="utf-8")
        raise ValueError("Cross-view identity conflict; see CROSS_VIEW_CONFLICTS.json. No inconsistent split exported.")
    all_mapping = pd.DataFrame(assignments)
    raw_status = pd.read_csv(lc_status, dtype={"object_id":str})
    eligible_lookup = dict(zip(raw_status.object_id,raw_status.eligible_lightcurve_supervised.astype(str).str.lower().eq("true")))
    is_lc = all_mapping["view"].eq("local_epochs")
    all_mapping.loc[is_lc,"current_training_input_allowed"] = all_mapping.loc[is_lc,"object_id"].map(eligible_lookup).fillna(False)
    mapping = all_mapping.loc[is_lc].copy()
    coadd_mapping = all_mapping.loc[all_mapping["view"].eq("existing_coadd")].copy()
    mapping.to_csv(out/"splits.csv", index=False)
    coadd_mapping.to_csv(out/"coadd_splits.csv", index=False)
    if len(co):
        co.merge(coadd_mapping[["object_id","identity_group_id","split","in_published_summary_view","current_training_input_allowed"]],on="object_id",validate="one_to_one").to_csv(out/"coadd_objects_with_registry.csv.gz",index=False,compression="gzip")
    # The local status file carries its old preview split. Replace, don't add a
    # second differently named split column which a future reader could confuse.
    status = raw_status
    status = status.drop(columns=[c for c in ("split", "identity_group_id", "identity_label_conflict", "test_sealed", "label") if c in status])
    status = status.merge(mapping, on="object_id", validate="one_to_one")
    status.to_csv(out/"object_feature_status.csv", index=False)
    # Keep the shared canonical assignment attached to the local object table.
    cleanobjects = lo.drop(columns=[c for c in ("identity_group_id", "split") if c in lo]).merge(mapping[["object_id","identity_group_id","split","in_published_summary_view"]],on="object_id",validate="one_to_one")
    cleanobjects.to_csv(out/"objects.csv", index=False)
    union = pd.concat([ss.assign(view="published_summary",current_training_input_allowed=True), all_mapping],ignore_index=True)
    if int(union.groupby("object_id").split.nunique().max()) > 1:
        raise AssertionError("Same object ID crosses split")
    if int(union.groupby("identity_group_id").split.nunique().max()) > 1:
        raise AssertionError("Same identity group crosses split")
    union.to_csv(out/"view_assignments.csv",index=False)
    aggregate = union.groupby(["object_id","identity_group_id","split","label"],dropna=False).agg(
        views=("view",lambda x:";".join(sorted(set(x)))),current_training_input_allowed=("current_training_input_allowed","max")).reset_index()
    aggregate["test_sealed"] = aggregate.split.eq("test")
    aggregate.to_csv(out/"all_view_splits.csv",index=False)
    summary = {"local_objects":len(mapping),"shared_summary_identity":int(mapping.in_published_summary_view.sum()),
               "new_local_only_identity_objects":int((~mapping.in_published_summary_view).sum()),
               "coadd_objects":len(coadd_mapping),"coadd_shared_summary_identity":int(coadd_mapping.in_published_summary_view.sum()),
               "global_registry_object_ids":len(aggregate),"global_registry_identity_groups":int(aggregate.identity_group_id.nunique()),
               "same_object_cross_split":0,"same_identity_cross_split":0,"summary_assignments_changed":0,
               "local_split_counts":mapping.groupby(["label","split"]).size().rename("n").reset_index().to_dict("records"),
               "new_local_only_split_counts":mapping.loc[~mapping.in_published_summary_view].groupby(["label","split"]).size().rename("n").reset_index().to_dict("records"),
               "model_training_performed":False}
    (out/"CROSS_VIEW_SPLIT_SUMMARY.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    return summary


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--summary-objects",required=True);p.add_argument("--summary-splits",required=True)
    p.add_argument("--lc-objects",required=True);p.add_argument("--lc-features",required=True);p.add_argument("--lc-status",required=True)
    p.add_argument("--outdir",required=True)
    p.add_argument("--coadd-objects")
    a=p.parse_args()
    print(json.dumps(reconcile(a.summary_objects,a.summary_splits,a.lc_objects,a.lc_features,a.lc_status,a.outdir,a.coadd_objects),ensure_ascii=False,indent=2))
