"""Three fixed-parameter baseline experiments, reusing v1 utilities and v2 loader.

One cached CSV read/alignment pass; explicit train and validation selection.
Fit every group, freeze all choices, then evaluate each held-out split once.
"""
from __future__ import annotations

import os
for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_key] = "4"

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import time
import warnings

sys.dont_write_bytecode = True
import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
V1 = PROJECT / "training_baselines_20261017"
DATA = PROJECT / "dataset_v2"
GROUPS = ("all_published", "paired_p1p2", "paired_published")


def module_from_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prior = module_from_file("v1_training_helpers", V1 / "train_baselines.py")
loader = module_from_file("v2_loader", DATA / "loader.py")
CLASSES = prior.CLASSES
write_json = prior.write_json
read_json = prior.read_json
metrics = prior.metrics


def now():
    return datetime.now(timezone.utc).isoformat()


def make_loader_read_once():
    """Freeze the release pointer and cache immutable CSVs in this process only."""
    context = loader._context()
    original_read = loader._read_csv
    cache, reads = {}, []

    def read_once(path, **kwargs):
        key = (str(Path(path).resolve()), tuple(sorted(kwargs.items())))
        if key not in cache:
            cache[key] = original_read(path, **kwargs)
            reads.append({"path": key[0], "rows": len(cache[key])})
        return cache[key].copy()

    loader._context = lambda: context
    loader._read_csv = read_once
    return context, reads


def load_explicit_split(split, include_test=False):
    # No load_objects/load_features call in this experiment uses split=None.
    objects = loader.load_objects(split=split, require_timeseries=False, min_points=0,
                                  band="r", include_test=include_test).set_index("object_id", verify_integrity=True)
    published = loader.load_features(view="published_comparison", split=split, min_points=0,
                                     band="r", include_test=include_test)
    observed = loader.load_features(view="observed_flux", split=split, min_points=20,
                                    band="r", include_test=include_test)
    available = {}
    for name, frame, expected in (("published", published, loader.PUBLISHED_FEATURES),
                                  ("observed", observed, loader.OBSERVED_FEATURES)):
        assert frame.index.is_unique and list(frame.columns) == list(expected)
        assert frame.index.isin(objects.index).all()
        assert not np.isinf(frame.to_numpy()).any(), "Unexpected infinity; no new cleaning is performed."
        # Availability, not outlier/label filtering: a wholly absent view cannot be a sample.
        present = frame.notna().any(axis=1)
        available[name] = frame.loc[present].copy()
    published, observed = available["published"], available["observed"]
    pair_ids = observed.index.intersection(published.index, sort=False)
    frames = {"all_published": published, "paired_p1p2": observed.loc[pair_ids].copy(),
              "paired_published": published.loc[pair_ids].copy()}
    parts, counts = {}, {}
    for group, x in frames.items():
        # Deliberately align targets by identity, never by row position or loader order.
        y = objects["label"].reindex(x.index).copy()
        assert y.index.equals(x.index) and not y.isna().any()
        assert set(y).issubset(CLASSES) and objects.loc[x.index, "split"].eq(split).all()
        parts[group] = (x, y)
        counts[group] = {"objects": len(x), "class_counts": {c: int(y.eq(c).sum()) for c in CLASSES},
                         "features": list(x.columns), "missing_cells": int(x.isna().sum().sum()),
                         "rows_with_missing": int(x.isna().any(axis=1).sum())}
    assert parts["paired_p1p2"][0].index.equals(parts["paired_published"][0].index)
    assert parts["paired_p1p2"][1].equals(parts["paired_published"][1])
    counts["availability"] = {"accepted_objects": len(objects), "published_r_objects": len(published),
                              "observed_r_ge20_objects": len(observed), "paired_objects": len(pair_ids),
                              "observed_without_published_r": len(observed.index.difference(published.index)),
                              "same_pair_object_order_and_labels": True}
    return parts, counts


def table_for(model, x, y):
    return prior.prediction_table(model, x, y, pd.Series(x.index.to_numpy(), name="object_id"))


def save_outputs(table, directory, stem, values):
    prior.export_metrics(directory, stem, values)
    table.to_csv(directory / f"{stem}_predictions.csv", index=False)
    prior.record_errors(table, directory, stem)


def train_group(group, train, validation, original_config):
    directory = HERE / group
    directory.mkdir(exist_ok=True)
    x_train, y_train = train
    x_val, y_val = validation
    assert set(y_train) == set(CLASSES) and not set(x_train.index).intersection(x_val.index)
    assert not x_train.isna().all().any(), "Cannot fit an entirely absent input feature."
    features = list(x_train.columns)
    write_json(directory / "feature_list.json", {
        "group": group, "features": features, "classes": CLASSES, "band": "r",
        "view": "observed_flux" if group == "paired_p1p2" else "published_comparison",
        "qualification": "p1_observed/p2_observed are descriptive, not physically certified P1/P2; no P3" if group == "paired_p1p2" else "Published single-band summary statistics",
        "ignored_columns": "All input columns outside this whitelist, including IDs/labels/catalogs/counts/period/redshift/coordinates",
    })
    pd.DataFrame({"object_id": x_train.index, "label": y_train.to_numpy(), "split": "train"}).to_csv(directory / "training_objects.csv", index=False)
    pd.DataFrame({"object_id": x_val.index, "label": y_val.to_numpy(), "split": "validation"}).to_csv(directory / "validation_objects.csv", index=False)
    models = {
        "logistic_regression": LogisticRegression(**original_config["model_params"]["logistic_regression"]),
        "hist_gradient_boosting": HistGradientBoostingClassifier(**original_config["model_params"]["hist_gradient_boosting"]),
    }
    dummy = DummyClassifier(strategy="most_frequent").fit(x_train, y_train)
    all_metrics = {"majority": metrics(y_val, dummy.predict(x_val))}
    val_dir = directory / "validation"
    prior.export_metrics(val_dir, "majority", all_metrics["majority"])
    majority_class = str(dummy.classes_[np.argmax(dummy.class_prior_)])
    fitted, fit_log = {}, []
    for name, estimator in models.items():
        steps = [("impute", SimpleImputer(strategy="median", add_indicator=True))]
        if name == "logistic_regression":
            steps.append(("scale", StandardScaler()))
        steps.append(("model", estimator))
        pipeline = Pipeline(steps)
        start = time.perf_counter()
        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always")
            pipeline.fit(x_train, y_train)
        elapsed = time.perf_counter() - start
        warning_text = [str(w.message) for w in recorded]
        table = table_for(pipeline, x_val, y_val)
        values = metrics(y_val, table.predicted_label)
        values.update(fit_seconds=elapsed, warnings=warning_text)
        all_metrics[name] = values
        save_outputs(table, val_dir, name, values)
        joblib.dump(pipeline, directory / f"{name}.joblib", compress=3)
        fitted[name] = pipeline
        fit_log.append({"model": name, "fit_rows": len(x_train), "fit_split": "train", "fit_seconds": elapsed,
                        "iterations": np.atleast_1d(estimator.n_iter_).tolist(), "warnings": warning_text,
                        "input_features": len(features), "transformed_features": len(pipeline[:-1].get_feature_names_out())})
        print(json.dumps({"group": group, "model": name, "train_objects": len(x_train), "validation_objects": len(x_val),
                          "validation_macro_f1": values["macro_f1"], "validation_balanced_accuracy": values["balanced_accuracy"],
                          "fit_seconds": elapsed, "warnings": warning_text}), flush=True)
    order = list(fitted)
    winner = max(order, key=lambda n: (all_metrics[n]["macro_f1"], all_metrics[n]["balanced_accuracy"], -order.index(n)))
    pipeline = fitted[winner]
    shutil.copyfile(directory / f"{winner}.joblib", directory / "selected_model.joblib")
    joblib.dump(pipeline[:-1], directory / "selected_preprocessor.joblib", compress=3)
    joblib.dump(pipeline.named_steps["model"], directory / "selected_estimator.joblib", compress=3)
    write_json(directory / "validation_metrics.json", all_metrics)
    write_json(directory / "fit_log.json", fit_log)
    selection = {"group": group, "model": winner, "selected_utc": now(), "fit_split": "train", "fit_objects": len(x_train),
                 "validation_objects": len(x_val), "validation_macro_f1": all_metrics[winner]["macro_f1"],
                 "validation_balanced_accuracy": all_metrics[winner]["balanced_accuracy"], "majority_class": majority_class,
                 "rule": "validation macro-F1, then balanced accuracy, exact tie favors LR", "test_used": False,
                 "refit_after_selection": False, "model_params": pipeline.named_steps["model"].get_params()}
    write_json(directory / "selection.json", selection)
    example = x_val.head(12).copy()
    example.reset_index().to_csv(directory / "prediction_example_input.csv", index=False)
    return selection, all_metrics


def evaluate_heldout(selections, development_ids, counts, reads):
    ledger_path = HERE / "heldout_evaluation.json"
    ledger = {"state": "started", "started_utc": now(), "post_test_tuning": False, "calls": []}
    with ledger_path.open("x", encoding="utf-8") as handle:
        json.dump(ledger, handle, indent=2)
    old_predictions = pd.read_csv(V1 / "test/selected_predictions.csv", dtype={"object_id": str},
                                  usecols=["object_id", "true_label", "predicted_label"]).set_index("object_id", verify_integrity=True)
    selected_models = {g: joblib.load(HERE / g / "selected_model.joblib") for g in GROUPS}
    results = {}
    for split in ("test", "test_new_sky"):
        parts, split_counts = load_explicit_split(split, include_test=True)
        counts[split] = split_counts
        results[split] = {}
        for group in GROUPS:
            x, y = parts[group]
            assert not set(x.index).intersection(development_ids)
            if split == "test" and group == "all_published":
                assert set(x.index) == set(old_predictions.index) and len(x) == 498, "The v1 comparison requires the same 498 test objects."
            with threadpool_limits(limits=4):
                table = table_for(selected_models[group], x, y)
            ledger["calls"].append({"group": group, "split": split, "model": selections[group]["model"],
                                    "objects": len(x), "predict_proba_calls": 1, "completed_utc": now()})
            write_json(ledger_path, ledger)
            current = metrics(y, table.predicted_label)
            majority = metrics(y, np.repeat(selections[group]["majority_class"], len(y)))
            directory = HERE / group / split
            save_outputs(table, directory, "selected", current)
            prior.export_metrics(directory, "majority", majority)
            entry = {"model": selections[group]["model"], "selected": current, "majority": majority,
                     "improvement_over_majority_macro_f1_pp": 100 * (current["macro_f1"] - majority["macro_f1"])}
            if split == "test":
                old = old_predictions.loc[x.index]
                np.testing.assert_array_equal(old.true_label.to_numpy(), y.to_numpy())
                baseline = metrics(y, old.predicted_label)
                old_correct = old.predicted_label.to_numpy() == y.to_numpy()
                new_correct = table.predicted_label.to_numpy() == y.to_numpy()
                entry["v1_same_objects"] = {
                    "source": str(V1 / "test/selected_predictions.csv"), "model_reinferred": False,
                    "exact_same_ids_and_labels": True, "metrics": baseline,
                    "macro_f1_difference_pp": 100 * (current["macro_f1"] - baseline["macro_f1"]),
                    "v2_correct_v1_wrong": int((new_correct & ~old_correct).sum()),
                    "v1_correct_v2_wrong": int((old_correct & ~new_correct).sum()),
                }
                pd.DataFrame({"object_id": x.index, "true_label": y.to_numpy(),
                              "v1_predicted_label": old.predicted_label.to_numpy(),
                              "v2_predicted_label": table.predicted_label.to_numpy(),
                              "v1_correct": old_correct, "v2_correct": new_correct}).to_csv(directory / "v1_matched_comparison.csv", index=False)
            results[split][group] = entry
            print(json.dumps({"group": group, "split": split, "model": selections[group]["model"], "objects": len(y),
                              "macro_f1": current["macro_f1"], "balanced_accuracy": current["balanced_accuracy"],
                              "recall": {c: current["classification_report"][c]["recall"] for c in CLASSES}}), flush=True)
    write_json(HERE / "heldout_metrics.json", results)
    write_json(HERE / "cohort_counts.json", counts)
    write_json(HERE / "read_log.json", {"raw_csv_files": reads, "each_raw_csv_read_count": 1,
                                        "raw_epoch_parquet_read": False, "full_hashes_computed": False})
    ledger.update(state="completed", completed_utc=now(),
                  selected_model_test_calls=len(ledger["calls"]),
                  note="Each of 3 validation-selected models evaluated once on each of 2 held-out splits; v1 reused cached predictions.")
    write_json(ledger_path, ledger)


def main():
    if (HERE / "frozen_selections.json").exists() or (HERE / "heldout_evaluation.json").exists():
        raise RuntimeError("This v2 run is already frozen; refusing to repeat fitting or held-out evaluation.")
    original_config = read_json(V1 / "experiment_config.json")
    context, reads = make_loader_read_once()
    train, train_counts = load_explicit_split("train")
    validation, val_counts = load_explicit_split("validation")
    for group in GROUPS:
        assert not train[group][0].index.intersection(validation[group][0].index).size
    development_ids = set(train["all_published"][0].index) | set(validation["all_published"][0].index)
    counts = {"train": train_counts, "validation": val_counts}
    config = {"created_utc": now(), "data_root": str(DATA), "release": str(context[0]), "feature_snapshot": str(context[1]),
              "groups": list(GROUPS), "band": "r", "observed_min_actual_points": 20,
              "paired_cohort": "intersection of observed r>=20 and published r rows, identical by object_id in every split",
              "target_alignment": "objects.set_index('object_id').label.reindex(X.index)",
              "p3_used_or_filled": False, "new_cleaning_or_relabeling_or_splitting": False,
              "fixed_model_params_from": str(V1 / "experiment_config.json"), "model_params": original_config["model_params"],
              "preprocessing": "training-only median imputer; training-only StandardScaler for LR; no HGB scaling",
              "selection": "separate per-group validation macro-F1, balanced accuracy tie-break; no refit",
              "device": "CPU", "threads": 4, "hyperparameter_search": False,
              "python": sys.executable, "sklearn": sklearn.__version__, "v1_artifacts_modified": False}
    write_json(HERE / "experiment_config.json", config)
    write_json(HERE / "cohort_counts.json", counts)
    write_json(HERE / "alignment.json", {"development_alignment_passes": 1, "labels_aligned_by_object_id": True,
                                         "paired_objects_and_order_identical": True, "explicit_split_calls_only": True,
                                         "raw_csv_files_read_once": reads.copy()})
    print(json.dumps({"aligned_development_cohorts": counts}), flush=True)
    selections, validation_metrics = {}, {}
    with threadpool_limits(limits=4):
        for group in GROUPS:
            selections[group], validation_metrics[group] = train_group(group, train[group], validation[group], original_config)
    write_json(HERE / "frozen_selections.json", {"frozen_utc": now(), "test_not_yet_selected": True, "groups": selections})
    write_json(HERE / "validation_metrics.json", validation_metrics)
    shutil.copyfile(V1 / "requirements.txt", HERE / "requirements.txt")
    print("All three choices frozen. Beginning one evaluation per selected model and held-out split.", flush=True)
    evaluate_heldout(selections, development_ids, counts, reads)


if __name__ == "__main__":
    main()
