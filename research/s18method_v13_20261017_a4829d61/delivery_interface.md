# S18-METHOD-v1.3 delivery interface

`delivery_v13.build_delivery(run_root, package=True, qa_dir=None)` reads completed numerical products and writes plots, a concise Chinese `RESULT.md`, figure provenance/QA notes and one compact ZIP. It does not select methods, recompute calibration, alter flags, infer time, or fit science models. CLI: `python delivery_v13.py RUN_ROOT [--no-package] [--qa-dir DIR]`.

All input files are under `RUN_ROOT/products/`. Only the main runner writes numerical products. This generator owns its four figure stems, `RESULT.md`, `FIGURE_NOTES.md`, `DELIVERY_MANIFEST.json`, and `FIGURE_QA.json`. It owns no science CSV or `RESULT.json`.

Required products:

- `SOURCE18_METHOD_COMPARISON.csv`: exactly 84 distinct `(window_var, method)` slots, methods A0/A1/A2/P1 and windows 0–20. An unsuccessful slot still exists with null values and an explanation.
- `SOURCE18_FINAL.csv`: exactly 21 windows, all using `RESULT.json.selected_method`.
- `METHOD_WINDOW_METRICS.csv`: method/window, `n_controls`, `scatter_mag`, `SE_z`, `oof_bias_95_upper`, `transfer_bound_95`, `CAL_STATUS`, `failure_reasons`.
- `CONTROL_CHECK_MEASUREMENTS.csv`: `object_id`, `role`, `fold`, `model_fold`, `window_var`, `method`, `flux_corrected`, `reference_flux_corrected`, `unclipped_oof_residual_mag`, `eligible_for_role`, `local_background`. Optional `log_auto_area_ratio`, `auto_area_ratio`, `a_auto_pix`, `b_auto_pix`, `reference_a_auto_pix`, `reference_b_auto_pix` supply old geometry provenance. Repeated training predictions are not plotted as independent observations; the held-out row has `model_fold == fold` (or explicit `is_oof`).
- `NOISE_TRANSFER.csv`: method/window and available actual estimates. Accepted optional fields: `sigma_background_empirical`, `injection_bias_mag`, `injection_bound_95_mag`, `injection_bias_fraction`, `n_injections`, `n_blank_positions`, `n_checks_actual`, `check_bias_mag`, `check_bound_95_mag`, `position_systematic_bound_flux`, `model_systematic_bound_flux`. Missing values remain visibly unavailable; no injection result is fabricated from another column.
- `METHOD_PAIRED_COMPARISON.csv`: optional precomputed within-identity comparisons. Accepted labels `comparison` or `method_pair`; preferred `delta_scatter_mag` and `n_common`, alongside window ID.
- `POSITION_SOLUTION.json`, `CALIBRATION_COVARIANCE*`, the resource ledger and provenance records produced by the runner.
- `RESULT.json`: authoritative `selected_method`, `execution_status`, `endpoint`, `next20_decision`, `calibration_pass_nonreference`, `numerical_recovery_count`, `measurable_count`, `identity_supported_count`, `threshold_17_of_21`, `key_failure_reasons`. Optional `selection_reason`, `detected_count`, `l1_count`, `resource_ledger`, `checks_17_window_count`, `transfer_status` improve the one-page explanation. Counts missing from JSON are counted only from explicit CSV flags, not inferred scientific success.

Target table fields: `F_raw`, `sigma_formal`, `f_cal`, `f_cal_diagnostic`, `sigma_background_empirical`, `sigma_calibration`, `position_systematic_bound_flux`, `model_systematic_bound_flux`, `CAL_STATUS`, `TARGET_TRANSFER_STATUS`, `IDENTITY_STATUS`, `TIME_STATUS`, `numerical_recovery`, `measurement_valid`. Target conditional values are preserved irrespective of sign. Error bars never pretend to be total errors: the primary sequence shows formal errors in the **raw method units**, and a separate calibrated/diagnostic panel shows values without invented total error bars.

Figures are Python/Matplotlib, four fixed outputs, all vector PDF/SVG plus PNG preview. No connected line across window IDs. All real points and supplied uncertainty components remain traceable to input CSVs. Injection results have their own figure, explicitly marked artificial. This is a report figure contract, not a journal submission claim.

`qa_dir` may point to the existing nature-figure `scripts` directory or a read-only copy containing `audit_panel_alignment.py`, `audit_pdf_text.py`, `audit_figure_collisions.py` and `validate_figure.py`. No dependency is installed. Available audits run on final outputs; unavailable audits are explicitly recorded `NOT_AUDITABLE`, never called passed. A panel geometry failure blocks export. There is also a native final-render bounds check. Publication QA cannot authorize a download: H remains UNKNOWN and package creation remains server-local.

The package contains compact products, code/spec provenance and figure exports; no FITS, pixel caches, credentials or unrelated files. It enforces the 50 MiB compressed upper bound and does not download. Incomplete input rows are reported as execution incompleteness, never converted into scientific failure. No hashes are computed.
