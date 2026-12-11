"""Load the delivered tabular view. Does not fit, train, or inspect test labels."""
from pathlib import Path
import json
import pandas as pd


def load_split(split="train", root=None):
    """Return X, y, object IDs for train/validation; test returns y=None."""
    if split not in {"train", "validation", "test"}:
        raise ValueError("split must be train, validation, or test")
    root = Path(root) if root else Path(__file__).resolve().parent
    schema = json.loads((root / "features_schema.json").read_text(encoding="utf-8"))
    columns = schema["published_summary_default_whitelist"]
    splits = pd.read_csv(root / "splits.csv", dtype={"object_id": str})
    features = pd.read_csv(root / "features.csv", dtype={"object_id": str})
    status = pd.read_csv(root / "object_feature_status.csv", dtype={"object_id": str})
    eligible = status.loc[status.published_summary_20obs_recommended.astype(str).str.lower().eq("true"), ["object_id"]]
    part = (splits.loc[splits.split.eq(split), ["object_id"]]
            .merge(eligible, on="object_id", validate="one_to_one")
            .merge(features[["object_id"] + columns], on="object_id", validate="one_to_one"))
    target = None
    if split != "test":
        labels = pd.read_csv(root / "objects.csv", usecols=["object_id", "label"], dtype=str)
        part = part.merge(labels, on="object_id", validate="one_to_one")
        target = part["label"].copy()
    return part[columns].copy(), target, part["object_id"].copy()


if __name__ == "__main__":
    for name in ("train", "validation"):
        x, y, ids = load_split(name)
        print(name, "objects=", len(ids), "features=", len(x.columns), "classes=", y.value_counts().to_dict())
    print("No training performed. Test labels remain unused.")
