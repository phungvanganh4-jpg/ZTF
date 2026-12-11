"""Official repeat-ID LC API supplement for missing legacy dataset_v1 objects.

Five-object real probe precedes twenty-ID batches. Successful data are atomic,
all OIDs keep their own epoch indices, and failures do not retry indefinitely.
"""
from __future__ import annotations

import argparse
import concurrent.futures
from datetime import datetime, timezone
import gzip
import io
import json
import os
from pathlib import Path
import sys
import threading
import time

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "_deps"))
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests

URL = "https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves"
DOC = "https://irsa.ipac.caltech.edu/docs/program_interface/ztf_lightcurve_api.html"
W = R / "work" / "api_bulk"
C = R / "cache" / "api"
RAW = C / "raw_bulk"
for path in [W, C, RAW]:
    path.mkdir(parents=True, exist_ok=True)
STOP = W / "STOP_API_BULK"
MAX_RESPONSE = 64 * 1024**2
TIMEOUT = 120
LOCK = threading.Lock()


def records(path):
    if not path.exists():
        return []
    data = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                data.append(json.loads(line))
            except json.JSONDecodeError:
                # Other acquisitions may currently be appending one last line.
                continue
    return data


def append(path, rec):
    with LOCK:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")


def completed():
    object_ids, oids = set(), set()
    old = pd.read_csv(R.parent / "dataset_v1" / "lightcurve_subset" / "objects.csv", usecols=["object_id"], dtype=str)
    object_ids.update(old.object_id)
    for log in [R / "work/api/requests.jsonl", R / "work/api_sky/requests.jsonl", W / "objects.jsonl"]:
        for record in records(log):
            if record.get("status") == "COMPLETE":
                object_ids.add(str(record["object_id"]))
                oids.add(str(record["ztf_oid"]))
    for record in records(R / "work/acquisition/hats_batches.jsonl"):
        if record.get("status") != "COMPLETE":
            continue
        for item in record.get("object_details", []):
            object_ids.add(str(item["object_id"]))
            oids.add(str(item["ztf_oid"]))
    return object_ids, oids


def queue():
    objects = pd.read_csv(R.parent / "dataset_v1" / "objects.csv", dtype={"object_id": str, "primary_ztf_oid": str})
    if len(objects) != 4980:
        raise ValueError("Expected the frozen 4980-object v1 primary table; do not expand this queue")
    done_ids, done_oids = completed()
    # Every OID is attempted at most once by this bulk route. Previous single-ID
    # failures may enter once; they are not silently labelled as successful.
    own_attempted = {str(oid) for rec in records(W / "started.jsonl") for oid in rec.get("requested_oids", [])}
    objects = objects.loc[~objects.object_id.isin(done_ids) & ~objects.primary_ztf_oid.isin(done_oids | own_attempted)].copy()
    objects = objects.drop_duplicates("primary_ztf_oid").sample(frac=1, random_state=20261017)
    grouped = [g.to_dict("records") for _, g in objects.groupby("label", sort=True)]
    return [group[i] for i in range(max(map(len, grouped), default=0)) for group in grouped if i < len(group)]


def transient_retry_queue():
    """One additional bulk attempt for actual transient failures, not all errors."""
    prior = records(W / "requests.jsonl")
    starts = records(W / "started.jsonl")
    retried = {str(oid) for rec in starts if rec.get("retry_generation", 0) >= 1
               for oid in rec.get("requested_oids", [])}
    eligible = {}
    for rec in prior:
        if rec.get("status") != "FAILED" or rec.get("retry_generation", 0) >= 1:
            continue
        error = str(rec.get("error", "")).lower()
        transient = rec.get("http_status") in [408, 425, 429, 500, 502, 503, 504] or any(
            token in error for token in ["proxyerror", "connectionerror", "timeout", "connectionreseterror",
                                          "remotedisconnected", "chunkedencodingerror"])
        if transient:
            for oid in rec.get("requested_oids", []):
                eligible.setdefault(str(oid), []).append(rec["batch"])
    done_ids, done_oids = completed()
    objects = pd.read_csv(R.parent / "dataset_v1" / "objects.csv", dtype={"object_id": str, "primary_ztf_oid": str})
    if len(objects) != 4980:
        raise ValueError("Retry queue must use the original frozen 4980 objects")
    objects = objects.loc[objects.primary_ztf_oid.isin(eligible) & ~objects.primary_ztf_oid.isin(done_oids | retried)
                          & ~objects.object_id.isin(done_ids)].drop_duplicates("primary_ztf_oid")
    result = objects.to_dict("records")
    for obj in result:
        obj["retry_of"] = eligible[str(obj["primary_ztf_oid"])]
    return result


def save_raw(data, name):
    path = RAW / (name + ".csv.gz")
    partial = path.with_name(path.name + ".partial")
    with gzip.open(partial, "wb") as handle:
        handle.write(data)
    os.replace(partial, path)
    return path


def fetch_batch(objects, index, probe=False, retry_generation=0):
    start = time.monotonic()
    name = "bulk_%06d" % index
    oids = [str(obj["primary_ztf_oid"]) for obj in objects]
    owners = {str(obj["primary_ztf_oid"]): obj for obj in objects}
    params = [("ID", oid) for oid in oids] + [("COLLECTION", "ztf_dr24"), ("FORMAT", "CSV")]
    url = requests.Request("GET", URL, params=params).prepare().url
    rec = {"batch": name, "batch_index": index, "kind": "OFFICIAL_LC_API_REPEAT_ID",
           "probe": probe, "utc": datetime.now(timezone.utc).isoformat(), "status": "STARTED",
           "requested_oids": oids, "object_ids": [obj["object_id"] for obj in objects],
           "request_params_repeated": params, "url": url, "official_api_documentation": DOC,
           "timeout_seconds": TIMEOUT, "response_limit_bytes": MAX_RESPONSE, "download_bytes": 0}
    rec["retry_generation"] = retry_generation
    if retry_generation:
        rec["retry_of"] = {str(obj["primary_ztf_oid"]): obj.get("retry_of", []) for obj in objects}
    append(W / "started.jsonl", rec)
    data = bytearray()
    details = []
    try:
        # Connect and first-read ceilings sum to 120 s. A separate elapsed guard
        # is checked during streaming. Public CSV bodies normally arrive in one
        # brief transfer; no open-ended body retries or per-OID query fallback.
        with requests.get(URL, params=params, headers={"Accept-Encoding": "identity"},
                          stream=True, timeout=(10, 110)) as response:
            rec["http_status"] = response.status_code
            declared = response.headers.get("Content-Length")
            if declared and int(declared) > MAX_RESPONSE:
                raise ValueError("DECLARED_RESPONSE_EXCEEDS_64MIB")
            for block in response.iter_content(65536):
                if block:
                    data.extend(block)
                if len(data) >= MAX_RESPONSE:
                    raise ValueError("RESPONSE_REACHES_64MIB_HARD_STOP")
                if time.monotonic() - start > TIMEOUT:
                    raise TimeoutError("BATCH_WALL_TIME_EXCEEDS_120S")
            if response.status_code != 200:
                raise ValueError("HTTP_%d:%s" % (response.status_code, data[:300].decode("utf-8", "replace")))
        raw_path = save_raw(data, name)
        rec["raw_file"] = str(raw_path.relative_to(R))
        df = pd.read_csv(io.BytesIO(data), dtype={"oid": str})
        required = {"oid", "mag", "magerr", "mjd", "catflags"}
        if not required.issubset(df):
            raise ValueError("EXPECTED_API_COLUMNS_MISSING:" + ",".join(sorted(required - set(df))))
        unexpected = sorted(set(df.oid.dropna().astype(str)) - set(oids))
        if unexpected:
            raise ValueError("UNREQUESTED_OIDS_RETURNED:" + ",".join(unexpected[:10]))
        frames = []
        for oid in oids:
            part = df.loc[df.oid.eq(oid)].copy()
            obj = owners[oid]
            detail = {"object_id": obj["object_id"], "ztf_oid": oid, "label": obj["label"],
                      "batch": name, "rows": len(part), "status": "NO_ROWS", "source_url": url,
                      "raw_file": str(raw_path.relative_to(R)), "time_kind": "MJD", "retry_generation": retry_generation}
            if len(part):
                part["object_id"] = obj["object_id"]
                part["ztf_oid"] = oid
                if "filtercode" in part:
                    part["band"] = part.filtercode.astype(str).str.replace("^z", "", regex=True)
                elif "filterid" in part:
                    part["band"] = part.filterid.map({1: "g", 2: "r", 3: "i"})
                else:
                    raise ValueError("BAND_COLUMN_MISSING_FOR_OID:" + oid)
                part["time_value"] = pd.to_numeric(part.mjd, errors="coerce")
                part["time_kind"] = "MJD"
                part["source_segment"] = "ZTF_DR24_API:" + oid
                part["source_file"] = url
                part["source_epoch_index"] = np.arange(len(part), dtype=np.int64)
                part["measurement_kind"] = "ZTF_NATIVE_PSF_MAG"
                for col in ["mag", "magerr", "catflags"]:
                    part[col] = pd.to_numeric(part[col], errors="coerce")
                known_flags = np.isfinite(part.catflags) & part.catflags.ge(0) & part.catflags.le(65535) & part.catflags.eq(np.floor(part.catflags))
                flag_int = part.catflags.where(known_flags, 32768).astype("int64")
                part["basic_valid"] = (np.isfinite(part.mag) & part.mag.le(50) & np.isfinite(part.magerr) & part.magerr.gt(0)
                    & np.isfinite(part.time_value) & known_flags & ((flag_int & 32768) == 0) & part.band.isin(["g", "r", "i"]))
                part["catflags_zero"] = part.catflags.eq(0)
                detail.update(status="COMPLETE", valid_rows=int(part.basic_valid.sum()),
                    distinct_valid_epochs=int(part.loc[part.basic_valid, "time_value"].nunique()),
                    bands=sorted(part.band.unique().tolist()), epoch_index_min=0, epoch_index_max=len(part)-1)
                frames.append(part)
            details.append(detail)
        path = C / ("epochs_api_batch_" + name + ".parquet")
        if frames:
            output = pd.concat(frames, ignore_index=True)
            if path.exists():
                raise FileExistsError("Completed batch already exists; refusing overwrite: " + str(path))
            partial = path.with_suffix(".tmp")
            pq.write_table(pa.Table.from_pandas(output, preserve_index=False), partial, compression="zstd")
            os.replace(partial, path)
            batch_rec = {"batch": name, "file": str(path.relative_to(R)), "objects": int(output.object_id.nunique()),
                "rows": len(output), "valid_rows": int(output.basic_valid.sum()), "time_kind": "MJD",
                "requested_objects": len(objects), "object_details": details, "utc": datetime.now(timezone.utc).isoformat()}
            append(W / "batches.jsonl", batch_rec)
            rec.update(status="COMPLETE", file=str(path.relative_to(R)), objects_received=len(frames),
                       rows=len(output), valid_rows=int(output.basic_valid.sum()))
        else:
            rec.update(status="NO_ROWS", objects_received=0, rows=0, valid_rows=0)
        for detail in details:
            append(W / "objects.jsonl", detail)
    except Exception as exc:
        rec.update(status="FAILED", error=repr(exc))
        if data and "raw_file" not in rec:
            rec["raw_file"] = str(save_raw(data, name + "_failure").relative_to(R))
        for obj in objects:
            append(W / "objects.jsonl", {"object_id": obj["object_id"], "ztf_oid": str(obj["primary_ztf_oid"]),
                "batch": name, "status": "FAILED", "error": repr(exc), "rows": 0, "retry_generation": retry_generation})
    finally:
        rec.update(download_bytes=len(data), elapsed_s=time.monotonic() - start)
        append(W / "requests.jsonl", rec)
        print(json.dumps({k: rec.get(k) for k in ["batch", "status", "objects_received", "rows", "valid_rows", "download_bytes", "elapsed_s", "error"]}), flush=True)
    return rec


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("--workers", type=int, default=4, choices=[1, 2, 3, 4])
    parser.add_argument("--max-batches", type=int, default=10000)
    parser.add_argument("--wall-seconds", type=int, default=7200)
    parser.add_argument("--retry-transient-only", action="store_true")
    args = parser.parse_args()
    items = transient_retry_queue() if args.retry_transient_only else queue()
    queue_name = "RETRY_QUEUE.json" if args.retry_transient_only else "QUEUE.json"
    (W / queue_name).write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.retry_transient_only:
        (W / "PROBE_PLAN.json").write_text(json.dumps({"objects": items[:5], "count": min(5, len(items)), "no_request_yet": True}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("BULK_QUEUE", len(items), "legacy_missing_only", flush=True)
    if args.prepare_only or not items:
        return
    if STOP.exists():
        print("STOP_API_BULK_PRESENT_NO_REQUEST", flush=True)
        return
    prior = records(W / "requests.jsonl")
    starts = records(W / "started.jsonl")
    next_index = max([r["batch_index"] for r in starts], default=-1) + 1
    proof = [r for r in prior if r.get("probe") and r.get("status") == "COMPLETE" and r.get("objects_received", 0) > 1]
    if not proof:
        probe = fetch_batch(items[:5], next_index, probe=True)
        items = items[5:]
        next_index += 1
        if probe.get("status") != "COMPLETE" or probe.get("objects_received", 0) < 2:
            print("PROBE_FAILED_NO_AUTOMATIC_SCALE_UP", flush=True)
            return
    if args.probe_only:
        return
    deadline = time.monotonic() + args.wall_seconds
    active = {}
    launched = 0
    position = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        while not STOP.exists() and time.monotonic() < deadline:
            while len(active) < args.workers and position < len(items) and launched < args.max_batches:
                done_ids, done_oids = completed()
                group = []
                while position < len(items) and len(group) < 20:
                    obj = items[position]; position += 1
                    if obj["object_id"] not in done_ids and str(obj["primary_ztf_oid"]) not in done_oids:
                        group.append(obj)
                if not group:
                    break
                future = pool.submit(fetch_batch, group, next_index, retry_generation=int(args.retry_transient_only))
                active[future] = next_index
                launched += 1; next_index += 1
            if not active:
                break
            done, _ = concurrent.futures.wait(active, timeout=10, return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                active.pop(future)
                future.result()
        # A gentle stop allows each in-flight request to save its exact receipt.
        for future in active:
            future.result()
    all_requests = records(W / "requests.jsonl")
    all_objects = records(W / "objects.jsonl")
    summary = {"requests": len(all_requests), "successful_batches": sum(r["status"] == "COMPLETE" for r in all_requests),
        "successful_objects": len({r["object_id"] for r in all_objects if r["status"] == "COMPLETE"}),
        "download_bytes": sum(r["download_bytes"] for r in all_requests), "stopped": STOP.exists(),
        "retry_mode": args.retry_transient_only, "training": False}
    (W / "RUN_SUMMARY.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("BULK_FINISHED", json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
