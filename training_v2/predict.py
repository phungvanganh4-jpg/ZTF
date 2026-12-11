"""Predict with a saved v2 baseline pipeline; preprocessing is never refitted.

CLI: python predict.py --group all_published --input features.csv --output predictions.csv
API: predictions = load_and_predict(frame_or_csv_path, group="paired_p1p2")
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits


ARTIFACT_DIR = Path(__file__).resolve().parent
GROUPS = ("all_published", "paired_p1p2", "paired_published")


def load_and_predict(
    input_data: pd.DataFrame | str | Path,
    model_path: str | Path | None = None,
    feature_list_path: str | Path | None = None,
    *,
    group: str = "all_published",
) -> pd.DataFrame:
    """Return labels and probabilities, preserving row order and optional object_id.

    Extra input columns are ignored. Missing feature values remain NaN for the
    fitted pipeline. The joblib file must be a trusted sklearn classifier pipeline.
    Both path overrides are independent of the selected group's default paths.
    """
    if group not in GROUPS:
        raise ValueError(f"Unknown group '{group}'; choose from {', '.join(GROUPS)}")
    group_dir = ARTIFACT_DIR / group
    model_path = Path(model_path) if model_path is not None else group_dir / "selected_model.joblib"
    feature_list_path = (
        Path(feature_list_path) if feature_list_path is not None else group_dir / "feature_list.json"
    )
    metadata = json.loads(feature_list_path.read_text(encoding="utf-8-sig"))
    features = metadata.get("features")
    classes = metadata.get("classes")
    for name, values in (("features", features), ("classes", classes)):
        if (
            not isinstance(values, list)
            or not values
            or not all(isinstance(value, str) and value for value in values)
            or len(set(values)) != len(values)
        ):
            raise ValueError(f"feature_list.json '{name}' must be a nonempty list of unique strings")

    frame = (
        input_data.copy()
        if isinstance(input_data, pd.DataFrame)
        else pd.read_csv(input_data, dtype={"object_id": "string"})
    )
    if frame.empty:
        raise ValueError("Input contains no rows")
    if not frame.columns.is_unique:
        raise ValueError("Input column names must be unique")
    missing = [feature for feature in features if feature not in frame.columns]
    if missing:
        raise ValueError(f"Missing required feature columns: {', '.join(missing)}")

    # Selection happens before conversion: identifiers, labels and source fields
    # cannot enter the fitted pipeline through additional CSV columns.
    selected = frame.loc[:, features].copy()
    for feature in features:
        try:
            selected[feature] = pd.to_numeric(selected[feature], errors="raise")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Feature '{feature}' contains a nonnumeric value: {exc}") from exc
    values = selected.to_numpy(dtype=np.float64, na_value=np.nan)
    infinite = np.argwhere(np.isinf(values))
    if infinite.size:
        examples = ", ".join(f"row {row}, {features[column]}" for row, column in infinite[:5])
        raise ValueError(f"Infinite feature values are not allowed (0-based input positions): {examples}")
    selected = pd.DataFrame(values, columns=features)

    model = joblib.load(model_path)
    if hasattr(model, "feature_names_in_") and list(model.feature_names_in_) != features:
        raise ValueError("Saved model feature names/order do not match feature_list.json")
    model_classes = [str(value) for value in model.classes_]
    if len(model_classes) != len(classes) or set(model_classes) != set(classes):
        raise ValueError("Saved model classes do not match feature_list.json")
    with threadpool_limits(limits=4):
        probabilities = np.asarray(model.predict_proba(selected))
    if probabilities.shape != (len(frame), len(model_classes)):
        raise ValueError("Saved model returned an unexpected probability shape")
    predicted_columns = probabilities.argmax(axis=1)
    predicted = np.asarray(model_classes)[predicted_columns]

    if "object_id" in frame.columns:
        output = frame.loc[:, ["object_id"]].reset_index(drop=True)
    else:
        output = pd.DataFrame({"input_row": np.arange(len(frame))})
    output["predicted_label"] = predicted
    for label in classes:
        output[f"probability_{label}"] = probabilities[:, model_classes.index(label)]
    output["confidence"] = probabilities[np.arange(len(frame)), predicted_columns]
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=GROUPS, default="all_published", help="Saved v2 experiment group")
    parser.add_argument("--input", required=True, type=Path, help="CSV containing the required feature columns")
    parser.add_argument("--output", required=True, type=Path, help="Destination predictions CSV")
    parser.add_argument("--model", type=Path, default=None, help="Override the group's selected_model.joblib")
    parser.add_argument("--feature-list", type=Path, default=None, help="Override the group's feature_list.json")
    args = parser.parse_args()
    try:
        same_path = args.input.resolve() == args.output.resolve()
        same_file = args.input.exists() and args.output.exists() and args.input.samefile(args.output)
        if same_path or same_file:
            raise ValueError("Output must not overwrite the input CSV")
        predictions = load_and_predict(args.input, args.model, args.feature_list, group=args.group)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        predictions.to_csv(args.output, index=False, encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(f"Saved {len(predictions)} predictions to {args.output.resolve()}")


if __name__ == "__main__":
    main()
