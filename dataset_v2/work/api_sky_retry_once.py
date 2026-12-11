"""One bounded retry of frozen sky-queue transient failures; no new selection."""
import json
from pathlib import Path

import api_bulk as bulk

source_work = bulk.R / "work/api_sky"
retry_work = bulk.R / "work/api_sky_bulk_retry"
retry_work.mkdir(exist_ok=True)
original_bulk_work = bulk.W
bulk.W = retry_work
bulk.STOP = retry_work / "STOP_API_SKY_BULK_RETRY"

if bulk.STOP.exists():
    raise SystemExit("STOP marker present")

requests = bulk.records(source_work / "requests.jsonl")
queue = json.loads((source_work / "QUEUE.json").read_text(encoding="utf-8"))
lookup = {str(item["primary_ztf_oid"]): item for item in queue}
done_objects, done_oids = bulk.completed()
for rec in bulk.records(original_bulk_work / "objects.jsonl"):
    if rec.get("status") == "COMPLETE":
        done_objects.add(str(rec["object_id"]))
        done_oids.add(str(rec["ztf_oid"]))
attempted = {str(oid) for rec in bulk.records(retry_work / "started.jsonl") for oid in rec["requested_oids"]}
candidates = {}
for rec in requests:
    if rec.get("status") != "FAILED":
        continue
    error = str(rec.get("error", "")).lower()
    transient = rec.get("http_status") in [408, 425, 429, 500, 502, 503, 504] or any(
        token in error for token in ["proxyerror", "connectionerror", "timeout", "connectionreseterror",
                                     "remotedisconnected", "chunkedencodingerror"])
    oid = str(rec["ztf_oid"])
    if not transient or oid in done_oids | attempted or str(rec["object_id"]) in done_objects:
        continue
    item = dict(lookup[oid])
    item["retry_of"] = ["work/api_sky/requests.jsonl:ztf_oid=" + oid]
    candidates[oid] = item

items = list(candidates.values())
(retry_work / "RETRY_QUEUE.json").write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
print("FROZEN_SKY_TRANSIENT_RETRY_OBJECTS", len(items), flush=True)
if len(items) > 20:
    raise SystemExit("Unexpected retry queue expansion: authorized small frozen queue has <=20 failures")
if items:
    # Separate million-index namespace avoids the active primary bulk process's
    # reserved monotonically increasing indices. Logs are also process-isolated.
    rec = bulk.fetch_batch(items, 1_000_000, retry_generation=1)
    (retry_work / "RUN_SUMMARY.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
