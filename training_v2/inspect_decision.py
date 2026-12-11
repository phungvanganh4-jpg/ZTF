"""Export exact numeric HGB rules and trace one object's decision, without fitting.

Default input is a saved validation prediction table. No test data is accessed.
Stored sklearn leaf values already include the learning-rate shrinkage.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
GROUPS = ("all_published", "paired_p1p2", "paired_published")


def explain(group, object_id, input_path=None):
    folder = ROOT / group
    input_path = Path(input_path) if input_path else folder / "validation/hist_gradient_boosting_predictions.csv"
    metadata = json.loads((folder / "feature_list.json").read_text(encoding="utf-8"))
    pipeline = joblib.load(folder / "selected_model.joblib")
    estimator = pipeline.named_steps["model"]
    if not hasattr(estimator, "_predictors"):
        raise ValueError("This inspector is for the saved HGB models only.")
    frame = pd.read_csv(input_path, dtype={"object_id": str})
    row = frame.loc[frame.object_id.eq(object_id)]
    if len(row) != 1:
        raise ValueError(f"Expected exactly one row for {object_id}, found {len(row)}")
    x = row.loc[:, metadata["features"]].apply(pd.to_numeric, errors="raise")
    if np.isinf(x.to_numpy()).any():
        raise ValueError("Infinite features are not accepted.")
    prepared = np.asarray(pipeline[:-1].transform(x), dtype=float)[0]
    names = list(pipeline[:-1].get_feature_names_out())
    classes = list(estimator.classes_)
    baseline = estimator._baseline_prediction[0].copy()
    scores = baseline.copy()
    rules, trace, contributions, first_round_paths = [], [], [], {}
    for iteration, predictors in enumerate(estimator._predictors, start=1):
        for class_index, tree in enumerate(predictors):
            label = classes[class_index]
            nodes = tree.nodes
            if nodes["is_categorical"].any():
                raise ValueError("This inspector handles numeric trees only.")
            for node_index, node in enumerate(nodes):
                leaf = bool(node["is_leaf"])
                rules.append({"iteration": iteration, "class": label, "node": node_index, "is_leaf": leaf,
                              "feature": None if leaf else names[int(node["feature_idx"])],
                              "threshold": None if leaf else float(node["num_threshold"]),
                              "left_if_le": None if leaf else int(node["left"]),
                              "right_if_gt": None if leaf else int(node["right"]),
                              "missing_go_to_left": None if leaf else bool(node["missing_go_to_left"]),
                              "leaf_score": float(node["value"]) if leaf else None,
                              "training_rows_in_node": int(node["count"])})
            node_index, path = 0, []
            while True:
                node = nodes[node_index]
                common = {"iteration": iteration, "class": label, "node": node_index}
                if node["is_leaf"]:
                    leaf_score = float(node["value"])
                    record = {**common, "kind": "leaf", "leaf_score": leaf_score}
                    trace.append(record)
                    path.append(record)
                    scores[class_index] += leaf_score
                    contributions.append({**common, "leaf_score": leaf_score,
                                          "class_score_after_this_round": float(scores[class_index])})
                    break
                feature_index = int(node["feature_idx"])
                value, threshold = float(prepared[feature_index]), float(node["num_threshold"])
                left = bool(node["missing_go_to_left"]) if np.isnan(value) else value <= threshold
                next_node = int(node["left"] if left else node["right"])
                record = {**common, "kind": "split", "feature": names[feature_index], "value": value,
                          "threshold": threshold, "comparison": "<=" if left else ">", "next_node": next_node}
                trace.append(record)
                path.append(record)
                node_index = next_node
            if iteration == 1:
                first_round_paths[label] = path
    exponents = np.exp(scores - scores.max())
    probabilities = exponents / exponents.sum()
    probability_columns = [f"probability_{label}" for label in classes]
    cached_difference = None
    if all(column in row.columns for column in probability_columns):
        cached = row[probability_columns].iloc[0].to_numpy(dtype=float)
        cached_difference = float(np.abs(probabilities - cached).max())
        np.testing.assert_allclose(probabilities, cached, atol=1e-12, rtol=0)
    output = ROOT / "decision_details" / group
    output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rules).to_csv(output / "all_tree_rules.csv", index=False)
    pd.DataFrame(trace).to_csv(output / f"{object_id}_decision_path.csv", index=False)
    pd.DataFrame(contributions).to_csv(output / f"{object_id}_leaf_contributions.csv", index=False)
    details = {
        "group": group, "object_id": object_id, "input_file": str(input_path),
        "input_features": {key: (None if pd.isna(value) else float(value)) for key, value in x.iloc[0].items()},
        "preprocessed_features": dict(zip(names, prepared.tolist())),
        "classes": classes, "rounds": len(estimator._predictors),
        "trees_per_round": len(estimator._predictors[0]), "total_trees": len(contributions),
        "stored_leaf_scores_include_learning_rate": True,
        "baseline_scores": dict(zip(classes, baseline.tolist())),
        "sum_of_leaf_scores": dict(zip(classes, (scores - baseline).tolist())),
        "final_raw_scores": dict(zip(classes, scores.tolist())),
        "probabilities": dict(zip(classes, probabilities.tolist())),
        "predicted_label": classes[int(probabilities.argmax())],
        "first_round_paths": first_round_paths,
        "max_difference_from_saved_validation_probabilities": cached_difference,
        "model_fit_calls": 0, "test_inference_calls": 0,
        "note": "Exact model traversal, not a physical variability criterion or a causal feature attribution.",
    }
    (output / f"{object_id}_decision.json").write_text(json.dumps(details, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(json.dumps({key: details[key] for key in ("group", "object_id", "baseline_scores", "sum_of_leaf_scores", "final_raw_scores", "probabilities", "predicted_label", "first_round_paths", "max_difference_from_saved_validation_probabilities")}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=GROUPS, default="all_published")
    parser.add_argument("--object-id", required=True)
    parser.add_argument("--input", type=Path)
    args = parser.parse_args()
    explain(args.group, args.object_id, args.input)
