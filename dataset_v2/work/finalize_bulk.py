"""Write compact final acquisition outcomes from completed receipts, without HTTP."""
from collections import Counter
from datetime import datetime, timezone
import json
import re

import api_bulk as bulk

pd = bulk.pd
requests = bulk.records(bulk.W / "requests.jsonl")
details = bulk.records(bulk.W / "objects.jsonl")
by_oid = {}
for row in details:
    oid = str(row["ztf_oid"])
    previous = by_oid.get(oid)
    # Preserve successful data if another historical failed attempt exists.
    if previous is None or row["status"] == "COMPLETE" or previous["status"] != "COMPLETE":
        by_oid[oid] = dict(row)

done_objects, done_oids = bulk.completed()
original = pd.read_csv(bulk.R.parent / "dataset_v1/objects.csv", dtype={"object_id": str, "primary_ztf_oid": str})
label_by_object = dict(zip(original.object_id, original.label))
for row in by_oid.values():
    row["label"] = label_by_object[row["object_id"]]
    row["covered_by_any_successful_local_source"] = row["object_id"] in done_objects or row["ztf_oid"] in done_oids
outcomes = pd.DataFrame(by_oid.values()).sort_values(["label", "object_id"])
outcomes.to_csv(bulk.W / "FINAL_OBJECT_OUTCOMES.csv", index=False)
success = outcomes.loc[outcomes.status.eq("COMPLETE")]
success.to_csv(bulk.W / "FINAL_SUCCESSES.csv", index=False)
outcomes.loc[~outcomes.status.eq("COMPLETE")].to_csv(bulk.W / "FINAL_FAILED_OR_NO_ROWS.csv", index=False)
missing = original.loc[~original.object_id.isin(done_objects) & ~original.primary_ztf_oid.isin(done_oids)]
missing[["object_id", "label", "primary_ztf_oid"]].to_csv(bulk.W / "ORIGINAL_V1_NO_LOCAL_SERIES_BY_RECEIPTS.csv", index=False)

sky_work = bulk.R / "work/api_sky_bulk_retry"
sky_requests = bulk.records(sky_work / "requests.jsonl")
sky_objects = bulk.records(sky_work / "objects.jsonl")
if sky_objects:
    pd.DataFrame(sky_objects).to_csv(sky_work / "FINAL_OBJECT_OUTCOMES.csv", index=False)

partial_hints = []
for source, recs in [("api_bulk", requests), ("api_sky_bulk_retry", sky_requests)]:
    for rec in recs:
        sizes = [int(x) for x in re.findall(r"IncompleteRead\((\d+) bytes read", rec.get("error", ""))]
        if sizes:
            partial_hints.append({"source": source, "batch": rec["batch"],
                                  "exception_partial_bytes": max(sizes),
                                  "already_retained_stream_bytes": rec["download_bytes"]})

summary = {
    "utc": datetime.now(timezone.utc).isoformat(),
    "primary_scope": "original dataset_v1 4980 objects; existing completed series reused",
    "bulk_requests": len(requests), "bulk_successful_requests": sum(r["status"] == "COMPLETE" for r in requests),
    "bulk_failed_request_attempts": sum(r["status"] == "FAILED" for r in requests),
    "bulk_independent_returned_objects": len(success),
    "bulk_classes": dict(Counter(success.label)),
    "bulk_rows": int(success.rows.sum()), "bulk_basic_valid_rows": int(success.valid_rows.fillna(0).sum()),
    "bulk_final_non_success_statuses": dict(Counter(outcomes.loc[~outcomes.status.eq("COMPLETE"), "status"])),
    "bulk_final_non_success_objects": outcomes.loc[~outcomes.status.eq("COMPLETE"),
        ["object_id", "ztf_oid", "status", "covered_by_any_successful_local_source"]].to_dict("records"),
    "original_v1_missing_any_successful_local_series_by_id_or_primary_oid_receipts": len(missing),
    "sky_retry_objects_returned": len({r["object_id"] for r in sky_objects if r["status"] == "COMPLETE"}),
    "bulk_retained_response_bytes": sum(r["download_bytes"] for r in requests),
    "sky_retry_retained_response_bytes": sum(r["download_bytes"] for r in sky_requests),
    "incomplete_read_additional_partial_byte_hints": partial_hints,
    "download_accounting_limit": "Receipt bytes count retained HTTP payload; an IncompleteRead exception can expose additional unretained bytes. These hints are separate, not silently erased. TLS/headers are not counted. Historical H remains UNKNOWN.",
    "scientific_count_limit": "These are acquisition outcomes. Final canonical identity, duplicate removal, valid time points and train/test eligibility are counted by the final release snapshot.",
    "training": False,
}
(bulk.W / "FINAL_SUMMARY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=True))
