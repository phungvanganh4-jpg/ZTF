"""Read-only diagnosis of frozen models using TRAIN and VALIDATION only.

All created files stay beside this script. No classifier/preprocessor is fitted.
No held-out features, predictions or metrics are selected. Source files are read-only.
"""
from __future__ import annotations

import os
for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "4"
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
import sys
sys.dont_write_bytecode = True
import itertools
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, spearmanr
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, roc_auc_score
from threadpoolctl import threadpool_limits

OUT = Path(__file__).resolve().parent
PROJECT = OUT.parent
V2 = PROJECT / "training_v2"
V1 = PROJECT / "training_baselines_20261017"
CLASSES = ["AGN", "STAR_FORMING_GALAXY", "VARIABLE"]
GROUPS = ["all_published", "paired_p1p2", "paired_published"]
MAG_LABELS = ["r<17", "17<=r<18", "18<=r<19", "19<=r<20", "r>=20"]
READS = []


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(name, data):
    (OUT / name).write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def csv(path, **kwargs):
    assert "test" not in path.parts and "test_new_sky" not in path.parts
    READS.append(str(path))
    return pd.read_csv(path, **kwargs)


def selected_rows(path, ids, columns):
    # Scan identifiers only first; skip non-development rows when reading values.
    row_ids = csv(path, usecols=["object_id"], dtype=str).object_id
    skip = (np.flatnonzero(~row_ids.isin(ids).to_numpy()) + 1).tolist()
    result = csv(path, usecols=columns, dtype={"object_id": str}, skiprows=skip, low_memory=False)
    assert result.object_id.isin(ids).all()
    return result


def score(frame):
    y, pred = frame.label, frame.predicted_label
    all_classes = set(y) == set(CLASSES)
    result = {"n": len(frame), "accuracy": accuracy_score(y, pred),
              "macro_f1": f1_score(y, pred, labels=CLASSES, average="macro", zero_division=0) if all_classes else np.nan,
              "balanced_accuracy": balanced_accuracy_score(y, pred) if all_classes else np.nan,
              "small_n_lt20": len(frame) < 20}
    for label in CLASSES:
        take = y.eq(label)
        result[f"n_{label}"] = int(take.sum())
        result[f"recall_{label}"] = float(pred.loc[take].eq(label).mean()) if take.any() else np.nan
        result[f"predicted_{label}"] = int(pred.eq(label).sum())
    return result


def stratify(model, split, frame):
    rows = [{"model": model, "split": split, "stratification": "overall", **score(frame)}]
    axes = [["origin_group"], ["label", "subclass"], ["brightness_bin"],
            ["origin_group", "label"], ["origin_group", "label", "subclass"],
            ["label", "brightness_bin"], ["origin_group", "brightness_bin"],
            ["origin_group", "label", "subclass", "brightness_bin"]]
    for columns in axes:
        for values, part in frame.groupby(columns, observed=True, dropna=False, sort=True):
            values = values if isinstance(values, tuple) else (values,)
            rows.append({"model": model, "split": split, "stratification": "+".join(columns),
                         **dict(zip(columns, map(str, values))), **score(part)})
    return rows


def summarize_distributions(frame, cohort):
    features = [c for c in frame if c.startswith("pub_") or c in (
        "p1_observed", "p2_observed", "median_magnitude", "median_magnitude_error", "n_valid_times", "baseline_days")]
    rows = []
    for keys in (["split", "origin_group", "label"], ["split", "label", "subclass"],
                 ["split", "origin_group", "label", "brightness_bin"]):
        for values, part in frame.groupby(keys, observed=True, dropna=False):
            for feature in features:
                values_feature = part[feature].dropna()
                if not len(values_feature):
                    continue
                q = values_feature.quantile([.1, .25, .5, .75, .9])
                rows.append({"cohort": cohort, "stratification": "+".join(keys), **dict(zip(keys, map(str, values))),
                             "feature": feature, "n": len(values_feature), "p10": q.loc[.1], "q25": q.loc[.25],
                             "median": q.loc[.5], "q75": q.loc[.75], "p90": q.loc[.9]})
    return rows


def diagnose_feature_behavior(data, paired, columns, models, model_frames):
    shifts, auc_rows, correlation_rows, permutation_rows = [], [], [], []
    for cohort, frame, features in (("all_published", data, columns["all_published"]),
                                    ("paired", paired, columns["all_published"] + columns["paired_p1p2"])):
        for split in ("train", "validation"):
            for label in CLASSES:
                selected = frame.loc[frame.split.eq(split) & frame.label.eq(label)]
                for feature in features:
                    old = selected.loc[selected.origin_group.eq("legacy"), feature].dropna()
                    new = selected.loc[selected.origin_group.eq("added"), feature].dropna()
                    if len(old) and len(new):
                        shifts.append({"cohort": cohort, "split": split, "label": label, "feature": feature,
                                       "legacy_n": len(old), "added_n": len(new), "legacy_median": old.median(),
                                       "added_median": new.median(), "ks_statistic": ks_2samp(old, new, method="asymp").statistic})
        for label_a, label_b in itertools.combinations(CLASSES, 2):
            training_pair = frame.loc[frame.split.eq("train") & frame.label.isin([label_a, label_b])]
            for feature in features:
                reference = training_pair.dropna(subset=[feature])
                orientation = 1 if roc_auc_score(reference.label.eq(label_b), reference[feature]) >= .5 else -1
                for split in ("train", "validation"):
                    available = frame.loc[frame.split.eq(split) & frame.label.isin([label_a, label_b])]
                    subsets = [("all", available)] + [(f"origin:{o}", available.loc[available.origin_group.eq(o)]) for o in ("legacy", "added")]
                    subsets += [(f"brightness:{b}", available.loc[available.brightness_bin.eq(b)]) for b in MAG_LABELS]
                    for name, part in subsets:
                        part = part.dropna(subset=[feature])
                        n_a, n_b = int(part.label.eq(label_a).sum()), int(part.label.eq(label_b).sum())
                        auc = roc_auc_score(part.label.eq(label_b), orientation * part[feature]) if min(n_a, n_b) >= 5 else np.nan
                        auc_rows.append({"cohort": cohort, "split": split, "stratum": name, "label_a": label_a, "label_b": label_b,
                                         "feature": feature, "orientation_from_training": orientation, "n_a": n_a, "n_b": n_b,
                                         "rank_auc": auc, "small_class_n_lt20": min(n_a, n_b) < 20})
    pairs = [("p1_observed", "p2_observed"), ("p1_observed", "median_magnitude_error"),
             ("p2_observed", "median_magnitude_error"), ("p1_observed", "pub_medianmag"),
             ("p2_observed", "pub_medianmag"), ("pub_medianmag", "median_magnitude_error")]
    for split in ("train", "validation"):
        for origin in ("all", "legacy", "added"):
            for label in ["all"] + CLASSES:
                part = paired.loc[paired.split.eq(split)]
                if origin != "all":
                    part = part.loc[part.origin_group.eq(origin)]
                if label != "all":
                    part = part.loc[part.label.eq(label)]
                for a, b in pairs:
                    complete = part[[a, b]].dropna()
                    value = spearmanr(complete[a], complete[b]).statistic if len(complete) >= 5 else np.nan
                    correlation_rows.append({"split": split, "origin_group": origin, "label": label,
                                             "feature_a": a, "feature_b": b, "n": len(complete), "spearman_rho": value})
    with threadpool_limits(limits=4):
        for group in GROUPS:
            frame = model_frames[(group, "validation")]
            x, y = frame[columns[group]], frame.label
            baseline = f1_score(y, frame.predicted_label, labels=CLASSES, average="macro")
            blocks = [(feature, [feature]) for feature in columns[group]]
            if group == "paired_p1p2":
                blocks.append(("P1_P2_joint", columns[group]))
            else:
                blocks.append(("magnitude_levels_and_extrema_joint", ["pub_meanmag", "pub_medianmag", "pub_minmag", "pub_maxmag"]))
            for name, block in blocks:
                deltas = []
                for repeat in range(3):
                    order = np.random.default_rng(20261017 + repeat).permutation(len(x))
                    altered = x.copy()
                    altered.loc[:, block] = x.iloc[order][block].to_numpy()
                    prob = models[group].predict_proba(altered)
                    pred = models[group].classes_[prob.argmax(axis=1)]
                    deltas.append(baseline - f1_score(y, pred, labels=CLASSES, average="macro"))
                permutation_rows.append({"model": group, "feature_or_block": name, "n_validation": len(x),
                                         "baseline_macro_f1": baseline, "drop_mean": np.mean(deltas),
                                         "drop_min": min(deltas), "drop_max": max(deltas), "repeats": 3})
    pd.DataFrame(shifts).to_csv(OUT / "legacy_added_feature_shift.csv", index=False)
    pd.DataFrame(auc_rows).to_csv(OUT / "pairwise_feature_auc.csv", index=False)
    pd.DataFrame(correlation_rows).to_csv(OUT / "p12_correlations.csv", index=False)
    pd.DataFrame(permutation_rows).to_csv(OUT / "validation_permutation_importance.csv", index=False)
    print("P1/P2 training correlations:", flush=True)
    correlations = pd.DataFrame(correlation_rows)
    print(correlations.loc[correlations.split.eq("train") & correlations.origin_group.eq("all")].to_string(index=False), flush=True)
    print("Permutation diagnostics (validation only; descriptive, not causal):", flush=True)
    print(pd.DataFrame(permutation_rows).sort_values(["model", "drop_mean"], ascending=[True, False]).to_string(index=False), flush=True)


def main():
    cfg = load_json(V2 / "experiment_config.json")
    release, snapshot = Path(cfg["release"]), Path(cfg["feature_snapshot"])
    columns = {g: load_json(V2 / g / "feature_list.json")["features"] for g in GROUPS}
    members = {}
    for group in ("all_published", "paired_p1p2"):
        members[group] = pd.concat([csv(V2 / group / f"{s}_objects.csv", dtype=str)
                                   for s in ("training", "validation")], ignore_index=True).set_index("object_id")
        assert members[group].index.is_unique and set(members[group].split) == {"train", "validation"}
    members["paired_published"] = members["paired_p1p2"]
    ids = set(members["all_published"].index)
    meta_cols = ["object_id", "label", "split", "subclass", "label_redshift", "label_status", "is_legacy_primary"]
    meta = selected_rows(release / "objects.csv", ids, meta_cols).set_index("object_id")
    assert meta.index.is_unique and set(meta.index) == ids and meta.split.isin(["train", "validation"]).all()
    assert meta.label_status.eq("ACCEPTED").all()
    legacy_registry = csv(PROJECT / "dataset_v1/splits.csv", usecols=["object_id", "split"], dtype=str)
    legacy_ids = set(legacy_registry.loc[legacy_registry.split.isin(["train", "validation"]), "object_id"])
    meta["origin_group"] = np.where(meta.index.isin(legacy_ids), "legacy", "added")
    meta["subclass"] = meta.subclass.fillna("UNSPECIFIED").astype(str)
    pub = selected_rows(release / "published_features.csv", ids, ["object_id", "band"] + columns["all_published"])
    pub = pub.loc[pub.band.eq("r")].set_index("object_id").drop(columns="band")
    assert pub.index.is_unique and set(pub.index) == ids
    pcols = ["object_id", "band", "p1_observed", "p2_observed", "median_magnitude", "median_magnitude_error", "n_valid_times", "baseline_days"]
    obs = selected_rows(snapshot / "primary_features_by_band.csv", set(members["paired_p1p2"].index), pcols)
    obs = obs.loc[obs.band.eq("r")].set_index("object_id").drop(columns="band")
    assert obs.index.is_unique and obs.n_valid_times.ge(20).all()
    assert set(obs.index) == set(members["paired_p1p2"].index)
    data = meta.join(pub, validate="one_to_one").join(obs, validate="one_to_one")
    data["brightness_bin"] = pd.cut(data.pub_medianmag, [-np.inf, 17, 18, 19, 20, np.inf],
                                    right=False, labels=MAG_LABELS).astype(str)
    paired = data.loc[members["paired_p1p2"].index].copy()
    for group in GROUPS:
        expected = members[group]
        assert data.loc[expected.index, "label"].equals(expected.label)
        assert data.loc[expected.index, "split"].equals(expected.split)
        assert np.isfinite(data.loc[expected.index, columns[group]].to_numpy()).all()
    counts = []
    for cohort, frame in (("all_published", data), ("paired", paired)):
        for keys in (["split", "origin_group"], ["split", "origin_group", "label", "subclass"],
                     ["split", "origin_group", "label", "brightness_bin"]):
            count = frame.groupby(keys, observed=True, dropna=False).size().rename("n").reset_index()
            count.insert(0, "cohort", cohort)
            count.insert(1, "stratification", "+".join(keys))
            counts.append(count)
    pd.concat(counts, ignore_index=True).to_csv(OUT / "cohort_composition.csv", index=False)
    print("Aligned train/validation only. Legacy/new counts:", flush=True)
    print(pd.concat(counts, ignore_index=True).query("stratification == 'split+origin_group'").to_string(index=False), flush=True)
    pd.DataFrame(summarize_distributions(data, "all_published") + summarize_distributions(paired, "paired")).to_csv(
        OUT / "feature_distributions.csv", index=False)

    model_frames, models, metrics_rows = {}, {}, []
    with threadpool_limits(limits=4):
        for group in GROUPS:
            model = joblib.load(V2 / group / "selected_model.joblib")
            models[group] = model
            cohort = data.loc[members[group].index]
            for split in ("train", "validation"):
                part = cohort.loc[cohort.split.eq(split)].copy()
                if split == "train":
                    prob = model.predict_proba(part[columns[group]])
                    part["predicted_label"] = model.classes_[prob.argmax(axis=1)]
                else:
                    cached = csv(V2 / group / "validation/hist_gradient_boosting_predictions.csv", dtype={"object_id": str}).set_index("object_id")
                    assert set(cached.index) == set(part.index)
                    np.testing.assert_array_equal(cached.loc[part.index, "true_label"], part.label)
                    part["predicted_label"] = cached.loc[part.index, "predicted_label"]
                model_frames[(group, split)] = part
                metrics_rows.extend(stratify(group, split, part))
        # Frozen v1 model is evaluated on the SAME v2 validation objects only.
        v1_model = joblib.load(V1 / "selected_model.joblib")
        v1_features = load_json(V1 / "feature_list.json")["features"]
        val = data.loc[data.split.eq("validation")].copy()
        old_x = val[columns["all_published"]].copy()
        old_x.columns = v1_features
        prob = v1_model.predict_proba(old_x)
        val["predicted_label"] = v1_model.classes_[prob.argmax(axis=1)]
        model_frames[("v1_frozen", "validation")] = val
        metrics_rows.extend(stratify("v1_frozen", "validation", val))
    stats = pd.DataFrame(metrics_rows)
    stats.to_csv(OUT / "stratified_model_performance.csv", index=False)
    print("Frozen-model performance by legacy/new:", flush=True)
    print(stats.loc[stats.stratification.isin(["overall", "origin_group"]),
                    ["model", "split", "stratification", "origin_group", "n", "macro_f1", "balanced_accuracy"]].to_string(index=False), flush=True)
    val_export = data.loc[data.split.eq("validation")].copy()
    for model in GROUPS + ["v1_frozen"]:
        val_export[f"prediction_{model}"] = model_frames[(model, "validation")].predicted_label.reindex(val_export.index)
    val_export.to_csv(OUT / "validation_diagnostics.csv", index_label="object_id")
    diagnose_feature_behavior(data, paired, columns, models, model_frames)
    save_json("scope.json", {"source_release": str(release), "selected_splits": ["train", "validation"],
                            "classifier_fit_calls": 0, "preprocessor_fit_calls": 0, "test_inference_calls": 0,
                            "test_features_or_labels_selected": False, "source_files_modified": False,
                            "brightness_bins_fixed_before_analysis": MAG_LABELS,
                            "small_strata_rule": "All counts retained; n<20 explicitly flagged, descriptive only.",
                            "files_read": sorted(set(READS)), "outputs_directory": str(OUT)})
    print("Diagnostic analysis completed; no fits or held-out evaluation.", flush=True)


if __name__ == "__main__":
    main()
