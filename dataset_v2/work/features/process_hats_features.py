"""Incrementally derive actual epoch features from completed HATS/API batches.

Acquisition atomically renames completed files; never read .tmp/.partial files.
No input modifications, downloading, fitting, or label/outcome based selection.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "_deps"))
import numpy as np
import pandas as pd
from flux_features import prepare_epochs, summarize_epochs, schema


def atomic_csv(table, path):
    partial = path.with_name(path.name + ".partial")
    table.to_csv(partial, index=False)
    os.replace(partial, path)


def process_file(path, output):
    receipt_path = output / (path.stem + ".json")
    if receipt_path.exists():
        old = json.loads(receipt_path.read_text(encoding="utf-8"))
        if old.get("input_bytes") == path.stat().st_size and old.get("status") == "COMPLETE":
            return old
    start = time.monotonic()
    raw = pd.read_parquet(path)
    epoch = prepare_epochs(raw)
    features = summarize_epochs(epoch)
    features["science_eligible"] = features.p1.notna() & features.p2.notna() & features.p3.notna()
    features["source_epoch_file"] = str(path.relative_to(ROOT))
    features_path = output / (path.stem + "_features.csv")
    atomic_csv(features, features_path)
    # Save a narrow flux overlay, preserving raw data in the original parquet.
    # Join keys preserve the acquisition's object/segment/time/epoch index.
    identifiers = [c for c in ["object_id", "ztf_oid", "band", "source_segment", "source_epoch_index",
                               "source_row_group", "time_value", "time_kind"] if c in epoch]
    derived = ["flux_native", "flux_error_formal_native", "flux_error_lower_from_mag_native",
               "flux_error_upper_from_mag_native", "flux_unit", "flux_system", "flux_kind",
               "use_flux_native", "flux_invalid_reason"]
    overlay_path = output / (path.stem + "_flux.parquet")
    partial = overlay_path.with_name(overlay_path.name + ".partial")
    epoch[identifiers + derived].to_parquet(partial, compression="zstd", index=False)
    os.replace(partial, overlay_path)
    receipt = {"status": "COMPLETE", "input": str(path), "input_bytes": path.stat().st_size,
               "objects": int(epoch.object_id.nunique()), "rows": len(epoch),
               "valid_rows": int(epoch.use_flux_native.sum()), "segments": len(features),
               "p1_observed_segments": int(features.p1_observed.notna().sum()),
               "p2_observed_segments": int(features.p2_observed.notna().sum()),
               "p3_available_segments": int(features.p3.notna().sum()),
               "features": str(features_path), "flux_overlay": str(overlay_path),
               "seconds": round(time.monotonic() - start, 3)}
    partial = receipt_path.with_name(receipt_path.name + ".partial")
    partial.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(partial, receipt_path)
    print(json.dumps(receipt, ensure_ascii=False), flush=True)
    return receipt


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--watch-seconds", type=int, default=0)
    p.add_argument("--poll-seconds", type=int, default=10)
    p.add_argument("--outdir", type=Path, default=HERE / "hats_batches")
    args = p.parse_args()
    output = args.outdir
    output.mkdir(parents=True, exist_ok=True)
    (output / "flux_feature_schema.json").write_text(json.dumps(schema(), ensure_ascii=False, indent=2), encoding="utf-8")
    end = time.monotonic() + args.watch_seconds
    failures = set()
    processed = set()
    while True:
        inputs = list((ROOT / "cache" / "hats").glob("epochs_batch_*.parquet"))
        inputs += list((ROOT / "cache" / "api").glob("epochs_api_batch_*.parquet"))
        for path in sorted(inputs):
            if path.name.endswith(".tmp.parquet") or ".partial" in path.name:
                continue
            if path in failures or path in processed:
                continue
            try:
                process_file(path, output)
                processed.add(path)
            except Exception as exc:
                failures.add(path)
                rec = {"input": str(path), "status": "ERROR", "reason": repr(exc)}
                with (output / "errors.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
                print(json.dumps(rec, ensure_ascii=False), flush=True)
        if time.monotonic() >= end or (HERE / "STOP_FEATURES").exists():
            break
        time.sleep(args.poll_seconds)


if __name__ == "__main__":
    main()
