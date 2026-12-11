"""Quantify the existing r>=20 training/validation parent cohort; no fitting."""
import sys
sys.dont_write_bytecode = True
import json
from pathlib import Path
import numpy as np
import pandas as pd

out = Path(__file__).resolve().parent
project = out.parent
cfg = json.loads((project / "training_v2/experiment_config.json").read_text(encoding="utf-8"))
path = Path(cfg["release"]) / "objects.csv"
registry = pd.read_csv(path, usecols=["object_id", "split"], dtype=str)
keep = registry.split.isin(["train", "validation"])
skip = (np.flatnonzero(~keep.to_numpy()) + 1).tolist()
meta = pd.read_csv(path, usecols=["object_id", "split", "label", "subclass", "label_status", "n_valid_epochs_primary_r"],
                   dtype={"object_id": str}, skiprows=skip, low_memory=False)
assert meta.split.isin(["train", "validation"]).all()
parent = meta.loc[meta.label_status.eq("ACCEPTED") & meta.n_valid_epochs_primary_r.ge(20)].copy()
old = pd.read_csv(project / "dataset_v1/splits.csv", usecols=["object_id", "split"], dtype=str)
old_ids = set(old.loc[old.split.isin(["train", "validation"]), "object_id"])
paired_ids = set()
for name in ("training", "validation"):
    paired_ids.update(pd.read_csv(project / "training_v2/paired_p1p2" / f"{name}_objects.csv", usecols=["object_id"], dtype=str).object_id)
parent["origin_group"] = np.where(parent.object_id.isin(old_ids), "legacy", "added")
parent["in_paired_experiment"] = parent.object_id.isin(paired_ids)
result = parent.groupby(["split", "origin_group", "label", "subclass"], dropna=False).agg(
    parent_r_ge20=("object_id", "size"), paired_objects=("in_paired_experiment", "sum")).reset_index()
result["outside_pair"] = result.parent_r_ge20 - result.paired_objects
result.to_csv(out / "timeseries_pairing_coverage.csv", index=False)
print(result.to_string(index=False))
print("Parent split counts:", parent.split.value_counts().to_dict())
