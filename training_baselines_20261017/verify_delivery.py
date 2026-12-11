"""Focused delivery checks using 12 validation examples and training statistics.

Does not train any estimator or load held-out labels or prediction files.
Run with the same Python environment used to train the saved pipelines.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import joblib
import numpy as np
import pandas as pd
import sklearn
from threadpoolctl import threadpool_limits

from predict import load_and_predict


HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "dataset_v1"


def compare(actual, expected, probability_columns):
    np.testing.assert_array_equal(actual.predicted_label, expected.predicted_label)
    difference = np.abs(actual[probability_columns].to_numpy() - expected[probability_columns].to_numpy())
    np.testing.assert_allclose(actual[probability_columns], expected[probability_columns], rtol=0, atol=1e-14)
    np.testing.assert_allclose(actual.confidence, expected.confidence, rtol=0, atol=1e-14)
    return {"labels_identical": True, "max_probability_absolute_difference": float(difference.max())}


def reject(frame, model_path, expected_message):
    try:
        load_and_predict(frame, model_path)
    except ValueError as exc:
        assert expected_message in str(exc), str(exc)
        return {"rejected": True, "message": str(exc)}
    raise AssertionError(f"Expected input rejection: {expected_message}")


def cli(input_path, output_path, model_path=None):
    command = [sys.executable, "-B", str(HERE / "predict.py"), "--input", str(input_path), "--output", str(output_path)]
    if model_path is not None:
        command += ["--model", str(model_path)]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


def verify(report):
    metadata = json.loads((HERE / "feature_list.json").read_text(encoding="utf-8"))
    features, classes = metadata["features"], metadata["classes"]
    probability_columns = [f"probability_{label}" for label in classes]
    selection = json.loads((HERE / "selection.json").read_text(encoding="utf-8"))
    input_path = HERE / "prediction_example_input.csv"
    example = pd.read_csv(input_path, dtype={"object_id": str})
    assert len(example) == 12 and list(example.columns) == ["object_id"] + features
    registry = pd.read_csv(DATA / "splits.csv", usecols=["object_id", "split"], dtype=str)
    assert registry.set_index("object_id").loc[example.object_id, "split"].eq("validation").all()
    report["validation_example"] = {"rows": len(example), "object_ids": example.object_id.tolist(), "all_ids_in_frozen_validation_split": True}
    report["models"] = {}

    with tempfile.TemporaryDirectory(prefix="baseline_delivery_", dir=HERE) as temporary:
        temp = Path(temporary).resolve()
        temp.relative_to(HERE.resolve())  # Confirm the automatic cleanup stays inside this artifact directory.
        for name in ("logistic_regression", "hist_gradient_boosting"):
            model_path = HERE / f"{name}.joblib"
            recorded = pd.read_csv(HERE / "validation" / f"{name}_predictions.csv", dtype={"object_id": str})
            expected = recorded.set_index("object_id").loc[example.object_id].reset_index()
            output_path = temp / f"{name}.csv"
            process = cli(input_path, output_path, model_path)
            assert process.returncode == 0, process.stderr
            actual = pd.read_csv(output_path, dtype={"object_id": str})
            np.testing.assert_array_equal(actual.object_id, example.object_id)
            evidence = {"cli_vs_saved_validation": compare(actual, expected, probability_columns)}
            baseline = load_and_predict(example, model_path)
            evidence["api_vs_cli"] = compare(baseline, actual, probability_columns)

            extras = example.copy()
            extras["object_id"] = [f"changed_id_{row}" for row in range(len(extras))]
            extras["label"] = "__ignored_label__"
            extras["catalog"] = "__ignored_catalog__"
            additional = load_and_predict(extras, model_path)
            np.testing.assert_array_equal(additional.object_id, extras.object_id)
            evidence["id_label_catalog_do_not_affect_predictions"] = compare(additional, baseline, probability_columns)
            reordered = load_and_predict(extras.loc[:, list(reversed(extras.columns))], model_path)
            evidence["input_column_order_does_not_affect_predictions"] = compare(reordered, baseline, probability_columns)
            evidence["missing_feature"] = reject(example.drop(columns=features[0]), model_path, "Missing required feature columns")
            invalid = example.copy()
            invalid[features[0]] = invalid[features[0]].astype(object)
            invalid.loc[0, features[0]] = "not_numeric"
            evidence["nonnumeric_feature"] = reject(invalid, model_path, "contains a nonnumeric value")
            infinite = example.copy()
            infinite.loc[0, features[0]] = np.inf
            evidence["infinite_feature"] = reject(infinite, model_path, "Infinite feature values are not allowed")

            missing_value = example.copy()
            missing_value.loc[0, features[0]] = np.nan
            with_nan = load_and_predict(missing_value, model_path)
            assert len(with_nan) == len(example) and np.isfinite(with_nan[probability_columns]).all().all()
            np.testing.assert_allclose(with_nan[probability_columns].sum(axis=1), 1.0, rtol=0, atol=1e-14)
            evidence["nan_supported"] = {"rows": len(with_nan), "all_probabilities_finite": True}
            without_id = load_and_predict(example.drop(columns="object_id"), model_path)
            assert "object_id" not in without_id and without_id.input_row.tolist() == list(range(len(example)))
            evidence["input_row_without_id"] = compare(without_id, baseline, probability_columns)
            report["models"][name] = evidence

        default_output = HERE / "prediction_example_output.csv"
        process = cli(input_path, default_output)
        assert process.returncode == 0, process.stderr
        saved_default = pd.read_csv(default_output, dtype={"object_id": str})
        chosen = load_and_predict(example, HERE / f"{selection['selected_model']}.joblib")
        report["default_cli_selected_model"] = compare(saved_default, chosen, probability_columns)
        report["default_cli_selected_model"]["output_file"] = str(default_output)

        overwrite_input = temp / "overwrite_check.csv"
        original_bytes = input_path.read_bytes()
        overwrite_input.write_bytes(original_bytes)
        process = cli(overwrite_input, overwrite_input)
        assert process.returncode != 0 and "must not overwrite the input CSV" in process.stderr
        assert overwrite_input.read_bytes() == original_bytes
        report["input_overwrite_rejected"] = {"exit_code": process.returncode, "input_bytes_unchanged": True, "message": process.stderr.strip()}

    selected_pipeline = joblib.load(HERE / "selected_model.joblib")
    preprocessor = joblib.load(HERE / "selected_preprocessor.joblib")
    estimator = joblib.load(HERE / "selected_estimator.joblib")
    x_example = example.loc[:, features]
    with threadpool_limits(limits=4):
        complete_probabilities = selected_pipeline.predict_proba(x_example)
        component_probabilities = estimator.predict_proba(preprocessor.transform(x_example))
    np.testing.assert_array_equal(selected_pipeline.classes_, estimator.classes_)
    np.testing.assert_array_equal(complete_probabilities, component_probabilities)
    report["separate_preprocessor_estimator_match_pipeline"] = {"exact_probability_match": True, "rows": len(example)}

    # Read only IDs first, then skip every non-training CSV row when loading values.
    # No objects.csv or held-out feature values are needed for these checks.
    train_ids = set(registry.loc[registry.split.eq("train"), "object_id"])
    feature_ids = pd.read_csv(DATA / "features.csv", usecols=["object_id"], dtype=str).object_id
    keep = feature_ids.isin(train_ids)
    assert int(keep.sum()) == len(train_ids) == 3984
    skipped_rows = (np.flatnonzero(~keep.to_numpy()) + 1).tolist()
    training = pd.read_csv(DATA / "features.csv", usecols=features, skiprows=skipped_rows).loc[:, features]
    assert len(training) == 3984
    medians = training.median().to_numpy()
    report["training_only_preprocessing"] = {"rows": len(training), "features": features, "training_medians": medians.tolist(), "models": {}}
    for name in ("logistic_regression", "hist_gradient_boosting"):
        pipeline = joblib.load(HERE / f"{name}.joblib")
        imputer = pipeline.named_steps["impute"]
        np.testing.assert_array_equal(imputer.statistics_, medians)
        report["training_only_preprocessing"]["models"][name] = {"imputer_medians_exactly_match_training": True, "saved_imputer_statistics": imputer.statistics_.tolist()}
        if name == "logistic_regression":
            scaler = pipeline.named_steps["scale"]
            expected_mean = imputer.transform(training).mean(axis=0)
            np.testing.assert_allclose(scaler.mean_, expected_mean, rtol=1e-13, atol=1e-12)
            assert np.all(np.asarray(scaler.n_samples_seen_) == 3984)
            report["training_only_preprocessing"]["logistic_regression_scaler"] = {
                "n_samples_seen": np.asarray(scaler.n_samples_seen_).tolist(),
                "saved_mean": scaler.mean_.tolist(), "training_imputed_mean": expected_mean.tolist(),
                "max_mean_absolute_difference": float(np.abs(scaler.mean_ - expected_mean).max()),
                "means_match_training": True,
            }


if __name__ == "__main__":
    report = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "python_executable": sys.executable, "scikit_learn": sklearn.__version__,
        "scope": "12 frozen validation examples, saved validation predictions, and training feature statistics",
        "test_labels_or_feature_values_selected": False, "test_inference_calls": 0, "model_fit_calls": 0,
        "passed": False,
    }
    try:
        verify(report)
        report["passed"] = True
    except Exception as exc:
        report["failure"] = repr(exc)
        raise
    finally:
        report["finished_utc"] = datetime.now(timezone.utc).isoformat()
        (HERE / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Delivery verification passed; evidence saved in verification.json")
