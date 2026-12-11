"""Train two existing baseline recipes on dataset_v1's frozen split.

fit: train + validation only; test: evaluate the frozen winner once.
Never refit on validation or test. No cleaning, relabeling, splitting or search.
"""
from __future__ import annotations

import os
for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_key] = "4"

import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import platform
import shutil
import sys
import time
import warnings

import joblib
import numpy as np
import pandas as pd
import scipy
import sklearn
import threadpoolctl
from sklearn.dummy import DummyClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, balanced_accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
CLASSES = ["AGN", "STAR_FORMING_GALAXY", "VARIABLE"]
EXPECTED = {"train": 3984, "validation": 498, "test": 498}
BASELINE_SOURCE = PROJECT / "research/sci_s0_s1_supplement_20261015_9f97ac72/baseline_v2.py"


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def metrics(y, pred):
    return {
        "n_objects": len(y),
        "macro_f1": float(f1_score(y, pred, labels=CLASSES, average="macro", zero_division=0)),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)),
        "accuracy": float(accuracy_score(y, pred)),
        "class_order": CLASSES,
        "classification_report": classification_report(y, pred, labels=CLASSES, output_dict=True, zero_division=0),
        "confusion_matrix": confusion_matrix(y, pred, labels=CLASSES).tolist(),
    }


def export_metrics(directory, name, values):
    directory.mkdir(exist_ok=True)
    write_json(directory / f"{name}_metrics.json", values)
    pd.DataFrame(values["confusion_matrix"], index=CLASSES, columns=CLASSES).rename_axis("true_label").to_csv(
        directory / f"{name}_confusion_matrix.csv", encoding="utf-8")
    pd.DataFrame([
        {"class": label, **values["classification_report"][label]} for label in CLASSES
    ]).to_csv(directory / f"{name}_per_class.csv", index=False)


def prediction_table(model, x, y, ids):
    # Exactly one classifier probability pass, including on the held-out test set.
    prob = model.predict_proba(x)
    classes = np.asarray(model.classes_)
    pred = classes[prob.argmax(axis=1)]
    result = pd.DataFrame({"object_id": ids.to_numpy(), "true_label": np.asarray(y), "predicted_label": pred})
    result["confidence"] = prob.max(axis=1)
    for i, label in enumerate(classes):
        result[f"probability_{label}"] = prob[:, i]
    result["correct"] = result.true_label.eq(result.predicted_label)
    return pd.concat([result, x.reset_index(drop=True)], axis=1)


def record_errors(table, directory, stem):
    errors = table.loc[~table.correct].sort_values("confidence", ascending=False)
    errors.to_csv(directory / f"{stem}_misclassified.csv", index=False)
    examples = errors.groupby(["true_label", "predicted_label"], sort=True, group_keys=False).head(3)
    examples.to_csv(directory / f"{stem}_misclassified_examples.csv", index=False)


def fit(data_root):
    if (HERE / "selection.json").exists() or (HERE / "test_evaluation_lock.json").exists():
        raise RuntimeError("This run is already frozen. Do not overwrite it or tune using test results.")
    schema = read_json(data_root / "features_schema.json")
    features = schema["published_summary_default_whitelist"]
    assert len(features) == len(set(features)) == 11
    assert not set(features).intersection(schema["never_predictors"])
    assert all(entry["default_training_feature"] and not entry["label_derived"]
               for entry in schema["features"] if entry["feature"] in features)
    registry = pd.read_csv(data_root / "splits.csv", usecols=["object_id", "identity_group_id", "split"], dtype=str)
    assert registry.object_id.is_unique and len(registry) == 4980
    assert registry.split.value_counts().to_dict() == EXPECTED
    assert registry.groupby("identity_group_id").split.nunique().max() == 1
    loader = import_file("delivered_dataset_loader", data_root / "load_dataset.py")
    x_train, y_train, train_ids = loader.load_split("train", root=data_root)
    x_val, y_val, val_ids = loader.load_split("validation", root=data_root)
    for split, x, y, ids in (("train", x_train, y_train, train_ids), ("validation", x_val, y_val, val_ids)):
        assert len(x) == len(y) == len(ids) == EXPECTED[split]
        assert list(x.columns) == features and ids.is_unique
        assert set(ids) == set(registry.loc[registry.split.eq(split), "object_id"])
        assert sorted(y.unique()) == CLASSES
        assert np.isfinite(x.to_numpy()).all(), "Unexpected missing/invalid delivered data; no rows will be cleaned or dropped."
    assert not set(train_ids).intersection(val_ids)
    sys.path.insert(0, str(BASELINE_SOURCE.parent))
    existing = import_file("existing_baseline_factory", BASELINE_SOURCE)
    pipelines = {}
    for name, short in (("logistic_regression", "LR"), ("hist_gradient_boosting", "HGB")):
        steps = [("impute", SimpleImputer(strategy="median", add_indicator=True))]
        if short == "LR":
            steps.append(("scale", StandardScaler()))
        steps.append(("model", existing.build_model(short, sklearn.__version__)))
        pipelines[name] = Pipeline(steps)

    config = {
        "created_utc": now(), "data_root": str(data_root), "split_sizes": EXPECTED,
        "features": features, "classes": CLASSES, "fit_split": "train",
        "selection_rule": "Highest validation macro-F1, then balanced accuracy; exact tie favors logistic regression.",
        "post_selection_refit": False, "hyperparameter_search": False,
        "loader_reused": str(data_root / "load_dataset.py"), "model_factory_reused": str(BASELINE_SOURCE),
        "model_params": {name: p.named_steps["model"].get_params() for name, p in pipelines.items()},
        "preprocessing": {"imputer": "training-median, add_indicator=True (no indicators added because training has no missing values)",
                          "logistic_regression": "StandardScaler fitted on training only", "hist_gradient_boosting": "no scaling"},
        "thread_limit": 4, "device": "CPU", "gpu_used": False,
        "train_class_counts": {str(k): int(v) for k, v in y_train.value_counts().items()},
        "validation_class_counts": {str(k): int(v) for k, v in y_val.value_counts().items()},
        "test_model_inference_calls": 0,
    }
    write_json(HERE / "experiment_config.json", config)
    write_json(HERE / "feature_list.json", {
        "features": features, "classes": CLASSES, "view": schema["view"],
        "definitions": [v for v in schema["features"] if v["feature"] in features],
        "never_predictors": schema["never_predictors"],
        "other_columns_ignored": True, "source_schema": str(data_root / "features_schema.json"),
    })
    environment = {"python_executable": sys.executable, "python": platform.python_version(), "platform": platform.platform(),
                   "packages": {"numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__,
                                "scikit-learn": sklearn.__version__, "joblib": joblib.__version__, "threadpoolctl": threadpoolctl.__version__}}
    write_json(HERE / "environment.json", environment)
    (HERE / "requirements.txt").write_text("\n".join(f"{k}=={v}" for k, v in environment["packages"].items()) + "\n", encoding="utf-8")
    validation = HERE / "validation"
    validation.mkdir(exist_ok=True)
    all_metrics = {}
    fit_log = []
    with threadpoolctl.threadpool_limits(limits=4):
        dummy = DummyClassifier(strategy="most_frequent").fit(x_train, y_train)
        dummy_values = metrics(y_val, dummy.predict(x_val))
        export_metrics(validation, "majority", dummy_values)
        all_metrics["majority"] = dummy_values
        joblib.dump(dummy, HERE / "majority_model.joblib", compress=3)
        for name, pipeline in pipelines.items():
            start = time.perf_counter()
            with warnings.catch_warnings(record=True) as recorded:
                warnings.simplefilter("always")
                pipeline.fit(x_train, y_train)
            elapsed = time.perf_counter() - start
            warning_messages = [str(w.message) for w in recorded]
            if any(issubclass(w.category, ConvergenceWarning) for w in recorded):
                raise RuntimeError(f"{name} did not converge: {warning_messages}")
            table = prediction_table(pipeline, x_val, y_val, val_ids)
            values = metrics(y_val, table.predicted_label)
            values.update(fit_seconds=elapsed, warnings=warning_messages)
            all_metrics[name] = values
            export_metrics(validation, name, values)
            table.to_csv(validation / f"{name}_predictions.csv", index=False)
            record_errors(table, validation, name)
            model_path = HERE / f"{name}.joblib"
            joblib.dump(pipeline, model_path, compress=3)
            restored = joblib.load(model_path)
            restored_prob = restored.predict_proba(x_val)
            np.testing.assert_allclose(restored_prob, table[[f"probability_{c}" for c in CLASSES]].to_numpy(), rtol=0, atol=0)
            fit_log.append({"model": name, "fit_rows": len(x_train), "fit_seconds": elapsed,
                            "fit_split": "train", "serialization_exact_probability_match_on_validation": True,
                            "iterations": np.atleast_1d(pipeline.named_steps["model"].n_iter_).tolist(), "warnings": warning_messages})
            print(json.dumps({"model": name, "validation_macro_f1": values["macro_f1"],
                              "validation_balanced_accuracy": values["balanced_accuracy"], "fit_seconds": elapsed}), flush=True)
    names = list(pipelines)
    selected = max(names, key=lambda name: (all_metrics[name]["macro_f1"], all_metrics[name]["balanced_accuracy"], -names.index(name)))
    shutil.copyfile(HERE / f"{selected}.joblib", HERE / "selected_model.joblib")
    joblib.dump(pipelines[selected][:-1], HERE / "selected_preprocessor.joblib", compress=3)
    joblib.dump(pipelines[selected].named_steps["model"], HERE / "selected_estimator.joblib", compress=3)
    write_json(HERE / "validation_metrics.json", all_metrics)
    write_json(HERE / "fit_log.json", fit_log)
    write_json(HERE / "selection.json", {
        "selected_model": selected, "selected_utc": now(), "rule": config["selection_rule"],
        "selection_used_test": False, "fit_split": "train", "refitted_after_selection": False,
        "majority_class": str(dummy.classes_[np.argmax(dummy.class_prior_)]),
        "validation_macro_f1": all_metrics[selected]["macro_f1"],
        "validation_balanced_accuracy": all_metrics[selected]["balanced_accuracy"],
        "model_params": config["model_params"][selected],
    })
    # Unlabelled validation examples for inference verification; never use test for this.
    smoke = x_val.head(12).copy()
    smoke.insert(0, "object_id", val_ids.head(12).to_numpy())
    smoke.to_csv(HERE / "prediction_example_input.csv", index=False)
    print(f"Frozen selection: {selected}; test has not been evaluated.", flush=True)


def evaluate_test(data_root):
    selected = read_json(HERE / "selection.json")
    config = read_json(HERE / "experiment_config.json")
    assert str(data_root) == config["data_root"]
    lock = HERE / "test_evaluation_lock.json"
    # Exclusive creation prevents accidental repeated held-out evaluation.
    with lock.open("x", encoding="utf-8") as handle:
        json.dump({"state": "started", "started_utc": now(), "selected_model": selected["selected_model"]}, handle, indent=2)
    loader = import_file("delivered_dataset_loader_test", data_root / "load_dataset.py")
    x_test, hidden_y, test_ids = loader.load_split("test", root=data_root)
    assert hidden_y is None and len(x_test) == EXPECTED["test"]
    assert list(x_test.columns) == config["features"] and np.isfinite(x_test.to_numpy()).all()
    model = joblib.load(HERE / "selected_model.joblib")
    # First and only final test label use, after the selection file exists.
    labels = pd.read_csv(data_root / "objects.csv", usecols=["object_id", "label"], dtype=str).set_index("object_id")
    y_test = labels.loc[test_ids, "label"].to_numpy()
    test = HERE / "test"
    test.mkdir(exist_ok=True)
    with threadpoolctl.threadpool_limits(limits=4):
        table = prediction_table(model, x_test, y_test, test_ids)
    table.to_csv(test / "selected_predictions.csv", index=False)
    majority_pred = np.repeat(selected["majority_class"], len(y_test))
    values = {"selected_model": selected["selected_model"], "evaluated_utc": now(),
              "selected": metrics(y_test, table.predicted_label), "majority": metrics(y_test, majority_pred),
              "selected_model_test_inference_calls": 1, "test_evaluation_rounds": 1,
              "test_used_for_selection_or_fit": False, "post_test_tuning": False}
    for key in ("macro_f1", "balanced_accuracy", "accuracy"):
        values.setdefault("improvement_over_majority", {})[key + "_percentage_points"] = 100 * (values["selected"][key] - values["majority"][key])
    write_json(HERE / "test_metrics.json", values)
    export_metrics(test, "selected", values["selected"])
    export_metrics(test, "majority", values["majority"])
    record_errors(table, test, "selected")
    write_json(lock, {"state": "completed", "completed_utc": now(), "selected_model": selected["selected_model"],
                      "test_evaluation_rounds": 1, "selected_model_test_inference_calls": 1,
                      "predictions_saved": "test/selected_predictions.csv", "post_test_tuning": False})
    print(json.dumps({"selected_model": selected["selected_model"], "test": values["selected"],
                      "improvement_over_majority": values["improvement_over_majority"]}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["fit", "test"], default="fit")
    parser.add_argument("--data-root", type=Path, default=PROJECT / "dataset_v1")
    args = parser.parse_args()
    (fit if args.stage == "fit" else evaluate_test)(args.data_root.resolve())
