"""Summarize the closed HATS tranche from small manifests; no network or remeasurement."""
import collections
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

R = Path(__file__).resolve().parent
ROOT = R.parents[1]

def lines(name):
    p = R / name
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf8").splitlines() if x.strip()]

http = lines("hats_http.jsonl")
batches = lines("hats_batches.jsonl")
correction = json.loads((R / "TRANSFER_CORRECTIONS.json").read_text(encoding="utf8"))
probe = json.loads((R / "probe_transfer_notes.json").read_text(encoding="utf8"))
details = [x for b in batches for x in b.get("object_details", [])]
segments = {}
for x in details:
    key = (x["object_id"], str(x["ztf_oid"]))
    if key not in segments or x["n_rows"] > segments[key]["n_rows"]:
        segments[key] = x
latest_partitions = {}
for x in lines("partition_status.jsonl"):
    latest_partitions[(x["norder"], x["npix"])] = x
cached = lines("cached_match_status.jsonl")
cached_done = {x["batch"] for x in cached if x["status"] == "COMPLETE"}
with (R / "matched_extra_identities.csv").open(encoding="utf8", newline="") as f:
    matched = list(csv.DictReader(f))
with (R / "cached_identity_exclusions.csv").open(encoding="utf8", newline="") as f:
    excluded = list(csv.DictReader(f))

observed = sum(x.get("download_bytes", 0) for x in http)
extra = correction["additional_received_body_bytes"]
initial = probe["total_initial_public_hats_probe_body_bytes"]
summary = {
    "utc": datetime.now(timezone.utc).isoformat(),
    "status": "FROZEN_AFTER_ROOT_EARLY_STOP_AND_FINAL_OFFLINE_EXTRACTION",
    "historical_H": "UNKNOWN",
    "body_bytes": {
        "production_receipts": observed,
        "explicit_buffered_IncompleteRead_correction": extra,
        "production_corrected": observed + extra,
        "initial_access_probes": initial,
        "this_hats_acquisition_total_observed": observed + extra + initial,
        "scope": "HTTP response bodies only, including failed partial transfers; excludes framing and unmetered software installation.",
    },
    "production_soft_target_bytes": 5 * 1024**3,
    "stop_reason": "Root requested an early tranche freeze before the 5 GiB soft target, after substantial real time-series production.",
    "completion_policy": "Finish in-flight row groups and at most one bounded retry of each failed range; no new partition after STOP_HATS.",
    "actual_epoch_products": {
        "completed_batch_records": len(batches),
        "distinct_batch_files": len({b["file"] for b in batches}),
        "raw_epoch_rows_across_files": sum(b["rows"] for b in batches),
        "provisional_object_ids": len({x[0] for x in segments}),
        "distinct_ztf_oids": len({x[1] for x in segments}),
        "object_oid_segments": len(segments),
        "time_kind": "HMJD",
        "caution": "Provisional raw acquisition counts, not independent training-sample counts. Final identity aliases, global exclusions, quality, and splits are resolved by root integration.",
    },
    "cached_catalog_matching": {
        "completed_row_groups": len(cached_done),
        "matched_identity_segment_rows": len(matched),
        "provisional_object_ids": len({x["object_id"] for x in matched}),
        "cumulative_ambiguous_segment_rows": len(excluded),
        "network_used_for_matching": False,
        "identity_records": str(R / "matched_extra_identities.csv"),
        "exclusions": str(R / "cached_identity_exclusions.csv"),
        "provenance_pointer": str(ROOT / "work/labels/LATEST_CACHED_EXTRA.json"),
    },
    "partition_history_latest_status": dict(collections.Counter(x["status"] for x in latest_partitions.values())),
    "failed_range_retry_outcomes": dict(collections.Counter(x["status"] for x in lines("range_repair_attempts.jsonl"))),
    "receipt_records": len(http),
    "failed_http_receipt_records": sum(x.get("status") == "FAILED" for x in http),
    "remaining": "Unread partitions and incomplete range caches are preserved for explicit future continuation; this tranche does not claim full HATS coverage of all old/new identities.",
    "forbidden_actions_not_performed": "No server writes, full FITS downloads, model training, v1 overwrites, or global dependency upgrades.",
}
(R / "ACQUISITION_FINAL.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
text = f"""# HATS acquisition tranche complete

Actual ZTF DR24 nested light curves were extracted to {summary['actual_epoch_products']['distinct_batch_files']} completed flat batches in `dataset_v2/cache/hats/epochs_batch_*.parquet` and matching `.csv.gz`. They contain {summary['actual_epoch_products']['raw_epoch_rows_across_files']:,} raw epoch rows, {summary['actual_epoch_products']['distinct_ztf_oids']:,} distinct ZTF OIDs, and {summary['actual_epoch_products']['provisional_object_ids']:,} provisional object IDs. These are acquisition counts; use the integrated dataset for final independent-object, valid-point, class, and split counts.

The original HATS time is HMJD. Each OID carries its full nested DR24 light curve with stable source-epoch indices; bands and camera/field segments remain separate. Original magnitude/error/quality flags and color coefficients remain available. No native linear flux or per-epoch sky coordinates were invented.

Production transfers received {observed + extra:,} observed HTTP body bytes after an explicit {extra:,}-byte buffered-read correction; initial access probes add {initial:,} bytes. Total observed HATS acquisition bodies: {observed + extra + initial:,} bytes. Historical H remains UNKNOWN. Software installation bytes were not precisely metered and are documented separately. Original transfer receipts are preserved.

Network collection stopped on root's explicit early-freeze signal before the 5 GiB soft target, after completing in-flight groups and the bounded failed-block retry allowance. The final offline matching pass is complete for available cached groups. Identity matches and exclusions are in `matched_extra_identities.csv` and `cached_identity_exclusions.csv`; use the labels agent's final `LATEST_CACHED_EXTRA.json` provenance snapshot and root global identity exclusions before training eligibility.

Incomplete/unread partitions remain resumable in the raw range cache; no claim is made that every old or expanded object has an actual time series. Server files, v1, and model files were unchanged. No training or full FITS image downloads were performed.
"""
(R / "ACQUISITION_FINAL.md").write_text(text, encoding="utf8")
print(json.dumps(summary, ensure_ascii=False, indent=2))
