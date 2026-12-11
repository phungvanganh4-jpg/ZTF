These are the actual preparation scripts, not a new training framework.
No model was fitted in this task.

For training input, use ../load_dataset.py. It requires only pandas and the delivered CSV/JSON files.

build_features.py recomputes the local epoch features from delivered objects and measurements:
  python build_features.py --objects ../lightcurve_subset/objects.csv --measurements ../measurements.csv.gz --outdir NEW_FEATURE_OUTPUT
Its independently generated splits are temporary. Use the delivered authoritative splits.csv/all_view_splits.csv;
do not replace them with a fresh split when combining views.

normalize_public.py and build_published_summary.py reproduce upstream preparation using the local work/
response receipts, label_catalog.sqlite cache and original vizier/ catalogues. Those large working inputs
remain on the original machine and are intentionally not duplicated into the compact training ZIP.
Delivered labels.csv preserves the adopted catalogue IDs, rules and source-row evidence.
provenance/IRSA_PUBLISHED_SUMMARY_RAW.csv and published_summary_observables.csv.gz preserve actual summary values.

server_cache_match.py was run only in the recorded new server directory against existing packed caches.
Do not rerun server acquisition or old single-source experiments just to train from this delivery.
