"""Repair the saved v1.3 profile sampling and audit existing LOO solutions.

This module does not build PSFs, read original FITS, reselect stars, run new
injections, or remeasure photometry.  It uses coordinator's existing likelihood
and cached target scenes.  The caller owns persistence and any target-only
remeasurement indicated by ``changed_windows``.
"""

import copy

import numpy as np
from scipy.ndimage import binary_erosion, label
from scipy.optimize import minimize


def _finite_pair(value):
    try:
        a = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    return a if a.shape == (2,) and np.all(np.isfinite(a)) else None


def _centroid_summary(entries):
    """Keep every attempted centroid, including failed/boundary estimates."""
    entries = list(entries)
    counts = dict(n_attempted=len(entries), n_success=0, n_missing=0,
                  n_optimizer_failed=0, n_boundary_censored=0,
                  n_nonfinite=0, n_unsuccessful=0)
    radii_all, radii_success, vectors_all = [], [], []
    for item in entries:
        c = item.get("centroid")
        if not isinstance(c, dict):
            counts["n_missing"] += 1
            counts["n_unsuccessful"] += 1
            continue
        success = bool(c.get("success", False))
        boundary = bool(c.get("boundary", False))
        optimizer_success = c.get("optimizer_success")
        if success:
            counts["n_success"] += 1
        else:
            counts["n_unsuccessful"] += 1
        if optimizer_success is False:
            counts["n_optimizer_failed"] += 1
        if boundary:
            counts["n_boundary_censored"] += 1
        p = _finite_pair([c.get("dx"), c.get("dy")])
        if p is None:
            counts["n_nonfinite"] += 1
            continue
        r = float(np.linalg.norm(p))
        radii_all.append(r)
        vectors_all.append(p.tolist())
        if success:
            radii_success.append(r)
    counts.update(
        bounded_observed_radial_p95_pix=float(np.percentile(radii_all, 95)) if radii_all else None,
        success_only_radial_p95_pix_descriptive=float(np.percentile(radii_success, 95)) if radii_success else None,
        observed_offset_median_pix=np.median(vectors_all, axis=0).tolist() if vectors_all else None,
        percentile_scope="DESCRIPTIVE_BOUNDED_OPTIMIZER_OUTPUT;NOT_AN_UNCENSORED_COVERAGE_OR_TOTAL_ERROR_CERTIFICATE",
        failures_retained=True,
    )
    return counts


def finalize_position(position, coordinator):
    """Return ``(updated_position, changed_windows)`` without writing it.

    The original 25 grid coordinates are retained on each axis, with only the
    corresponding coordinate of the already fitted best point inserted.  This
    fixes an empty confidence set caused by a narrow minimum lying between
    coarse grid samples.  It is not a new location/parameter search grid.

    Each saved leave-one-image point is the start for one repeat of the same
    bounded local objective with the original numerical tolerances.  Changes
    >0.001 arcsec are reported for target-only remeasurement.  Below that
    coordinator-authorized numerical tolerance the actual measured coordinate
    remains in ``loo``; the refined coordinate is preserved separately.
    """
    out = copy.deepcopy(position)
    coordinator.check("position finalization start")
    out["profile_before_sampling_repair"] = {
        k: copy.deepcopy(position.get(k))
        for k in ["profile_components_95", "profile_unique", "status",
                  "profile_95_touches_search_boundary", "likelihood_axis_arcsec",
                  "likelihood_delta_chi2", "loo_status"]
    }
    scenes, scene_failures, scales = {}, {}, {}
    for v in range(21):
        path = "models/window%02d.pkl.gz" % v
        if not (coordinator.P / path).exists():
            scene_failures[str(v)] = "EXISTING_TARGET_MODEL_CACHE_MISSING"
            continue
        try:
            c = coordinator.getpickle(path)
            model = c["models"]["ALL"]
            if not model.get("valid", False):
                scene_failures[str(v)] = "EXISTING_PSF_UNAVAILABLE:" + model.get("reason", "UNKNOWN")
                continue
            scene = coordinator.positional_scene(c["target_seed_stamp"], model,
                                                 c["pixel_scale"], c["wcs"])
            if scene is None:
                scene_failures[str(v)] = "EXISTING_POSITION_SCENE_UNAVAILABLE"
                continue
            scenes[v] = scene
            scales[v] = float(c["pixel_scale"])
        except Exception as exc:
            scene_failures[str(v)] = type(exc).__name__ + ":" + str(exc)
    best = _finite_pair(position.get("common_offset_arcsec"))
    if best is None or not scenes:
        out.update(status="FORCED_AT_CANDIDATE_POSITION", profile_unique=False,
                   local_identity_status="UNSUPPORTED_INPUT_FOR_PROFILE_FINALIZATION",
                   finalization_reason="NO_FINITE_EXISTING_BEST_POINT_OR_NO_CACHED_SCENES",
                   profile_finalize_scene_failures=scene_failures, changed_windows=[])
        out.setdefault("position_bias_validated", False)
        coordinator.check("position finalization no usable existing scene")
        return coordinator.clean(out), []

    radius = float(position.get("search_radius_arcsec", 1.5))
    # Keep the exact authorized search radius and objective, including penalty.
    if radius != 1.5:
        raise ValueError("saved search radius differs from fixed v1.3 1.5 arcsec")

    def objective(p, exclude=None):
        p = np.asarray(p, dtype=float)
        r = float(np.linalg.norm(p))
        if not np.all(np.isfinite(p)):
            return np.inf
        if r > radius:
            return 1e9 + 1e6 * (r - radius) ** 2
        return float(sum(coordinator.scene_likelihood(sc, p)
                         for v, sc in scenes.items() if v != exclude))

    old_axis = np.asarray(position.get("likelihood_axis_arcsec", []), dtype=float)
    if old_axis.ndim != 1 or len(old_axis) != 25 or not np.all(np.isfinite(old_axis)):
        raise ValueError("expected the existing 25-point position axis; refusing to invent a replacement grid")
    axis_x = np.unique(np.r_[old_axis, best[0]])
    axis_y = np.unique(np.r_[old_axis, best[1]])
    surface = np.empty((len(axis_y), len(axis_x)), dtype=float)
    for iy, y in enumerate(axis_y):
        for ix, x in enumerate(axis_x):
            surface[iy, ix] = objective([x, y])
        if iy % 8 == 0:
            coordinator.check("position finalization existing profile row %d" % iy)
    f0 = objective(best)
    xx, yy = np.meshgrid(axis_x, axis_y)
    allowed = np.hypot(xx, yy) <= radius
    delta = surface - f0
    support = allowed & np.isfinite(delta) & (delta <= 5.991)
    _, ncomponent = label(support)  # Same four-neighbour topology as before.
    # Boundary nodes are inside the allowed circle but touch an outside node
    # or the finite axis edge.  No new scientific radius/tolerance is added.
    boundary_nodes = allowed & ~binary_erosion(allowed, structure=np.ones((3, 3), bool), border_value=0)
    touches = bool(np.any(support & boundary_nodes))
    ibest_x = int(np.flatnonzero(axis_x == best[0])[0])
    ibest_y = int(np.flatnonzero(axis_y == best[1])[0])
    best_inserted_in_support = bool(support[ibest_y, ibest_x])
    grid_min = float(np.min(surface[allowed & np.isfinite(surface)]))
    # The tolerance is the existing optimizer's fatol, not a scientific cut.
    minimum_consistent = bool(grid_min >= f0 - 1e-4)
    covariance = np.asarray(position.get("common_formal_covariance_arcsec2", [[np.nan] * 2] * 2), dtype=float)
    covariance_usable = bool(covariance.shape == (2, 2) and np.all(np.isfinite(covariance)))
    if covariance_usable:
        covariance_usable = bool(np.all(np.linalg.eigvalsh(covariance) > 0))
    profile_unique = bool(position.get("common_fit_success", False)
                          and np.linalg.norm(best) < radius and minimum_consistent
                          and best_inserted_in_support and ncomponent == 1
                          and not touches and covariance_usable)
    reasons = []
    if not bool(position.get("common_fit_success", False)):
        reasons.append("SAVED_COMMON_OPTIMIZER_NOT_SUCCESSFUL")
    if not minimum_consistent:
        reasons.append("LOWER_VALUE_IN_SAME_REPAIRED_PROFILE_MAP")
    if ncomponent != 1:
        reasons.append("PROFILE_95_COMPONENT_COUNT_%d" % ncomponent)
    if touches:
        reasons.append("PROFILE_95_SEARCH_BOUNDARY_UNCONSTRAINED")
    if not covariance_usable:
        reasons.append("SAVED_LOCAL_CURVATURE_UNUSABLE")
    if not best_inserted_in_support:
        reasons.append("EXACT_BEST_NOT_IN_ITS_OWN_95_SUPPORT")
    out.update(
        likelihood_axis_x_arcsec=axis_x,
        likelihood_axis_y_arcsec=axis_y,
        likelihood_delta_chi2=delta,
        likelihood_surface_chi2=surface,
        likelihood_axis_arcsec=None,  # two distinct, explicitly named axes now
        likelihood_common_chi2=f0,
        profile_components_95=int(ncomponent),
        profile_95_touches_search_boundary=touches,
        profile_unique=profile_unique,
        profile_exact_best_sample_index_yx=[ibest_y, ibest_x],
        profile_exact_best_is_supported=best_inserted_in_support,
        profile_grid_minimum_consistent_with_saved_optimum=minimum_consistent,
        profile_finalize_scene_failures=scene_failures,
        used_windows=sorted(scenes),
        status="UNIQUE_LOCAL_PROFILE_POSITION;EMPIRICAL_ERROR_SEPARATE" if profile_unique else "FORCED_AT_CANDIDATE_POSITION",
        local_identity_status="LOCAL_PROFILE_SUPPORTED_PENDING_WINDOW_PIXEL_AND_NEIGHBOR_SUPPORT" if profile_unique else "LOCAL_PROFILE_UNSUPPORTED",
        profile_finalization_reasons=reasons or ["EXACT_EXISTING_OPTIMUM_ADDED_TO_EXISTING_GRID;ONE_INTERIOR_SUPPORTED_COMPONENT"],
        profile_sampling_repair=dict(
            type="INSERT_SAVED_BEST_COORDINATE_ON_EACH_EXISTING_AXIS",
            old_shape=[25, 25], new_shape=list(surface.shape),
            original_grid_retained=True, new_common_position_search=False,
            confidence_delta_chi2_unchanged=5.991,
            interpretation="Empty coarse-grid support was a discretization artifact if the inserted exact optimum restores support; not evidence of multiple astrophysical sources",
        ),
    )

    changed, loo_audit, loo_new, loo_status = [], {}, {}, {}
    saved_loo = position.get("loo", {})
    for v in range(21):
        old = _finite_pair(saved_loo.get(str(v)))
        if old is None:
            old = best.copy()
        if v not in scenes:
            refined = best.copy()
            good = bool(profile_unique)
            result = dict(success=good, optimizer_success=None, boundary=False,
                          nfev=0, nit=0, reason="COMMON_POSITION_FROM_OTHER_AVAILABLE_IMAGES")
            status = "COMMON_FROM_OTHER_IMAGES" if good else "COMMON_POSITION_UNSUPPORTED"
        elif len(scenes) < 2:
            refined = np.zeros(2)
            good = False
            result = dict(success=False, optimizer_success=False, boundary=False,
                          nfev=0, nit=0, reason="NO_OTHER_IMAGE_FOR_LEAVE_ONE_OUT_POSITION")
            status = "LOO_FAILED_FALLBACK_CANDIDATE_CONDITIONAL"
        else:
            try:
                fit = minimize(lambda pp: objective(pp, v), old, method="Nelder-Mead",
                               options={"maxiter": 100, "xatol": 1e-4, "fatol": 1e-4})
                candidate = np.asarray(fit.x, dtype=float)
                # Preserve the original numerical boundary guard exactly.
                boundary = bool(np.linalg.norm(candidate) >= 1.49)
                good = bool(fit.success and np.all(np.isfinite(candidate)) and not boundary)
                refined = candidate if good else np.zeros(2)
                result = dict(success=good, optimizer_success=bool(fit.success),
                              optimizer_message=str(fit.message), boundary=boundary,
                              optimized_offset_arcsec=candidate,
                              objective_chi2=float(fit.fun), nfev=int(fit.nfev), nit=int(fit.nit),
                              reason="SAME_BOUNDED_LOO_OBJECTIVE_RECHECK" if good else "FAILED_OR_BOUNDARY_CONDITIONAL_CANDIDATE_FALLBACK")
                status = "LOO_OPTIMIZER_SUCCESS" if good else "LOO_FAILED_FALLBACK_CANDIDATE_CONDITIONAL"
            except Exception as exc:
                good = False
                refined = np.zeros(2)
                result = dict(success=False, optimizer_success=False, boundary=None,
                              nfev=None, nit=None, reason=type(exc).__name__ + ":" + str(exc))
                status = "LOO_FAILED_FALLBACK_CANDIDATE_CONDITIONAL"
        delta_position = float(np.linalg.norm(refined - old))
        needs_remeasure = bool(delta_position > 1e-3)
        # Existing numerical fluxes remain attached to their actual positions.
        # Larger changes are adopted only with the explicit caller action.
        adopted = refined if needs_remeasure else old
        if needs_remeasure:
            changed.append(v)
        loo_new[str(v)] = adopted.tolist()
        loo_status[str(v)] = status
        result.update(previous_measured_offset_arcsec=old, refined_usable_offset_arcsec=refined,
                      adopted_offset_arcsec=adopted, shift_delta_arcsec=delta_position,
                      target_remeasurement_required=needs_remeasure,
                      numerical_remeasurement_tolerance_arcsec=1e-3)
        loo_audit[str(v)] = result
        coordinator.check("position finalization LOO status %d" % v)
    out.update(loo=loo_new, loo_status=loo_status, loo_finalization_audit=loo_audit,
               changed_windows=changed, target_remeasurement_required=bool(changed),
               loo_n_success=sum(bool(r["success"]) for r in loo_audit.values()),
               loo_n_failed_or_unsupported=sum(not bool(r["success"]) for r in loo_audit.values()))

    empirical = {}
    for v in range(21):
        path = "state/window%02d_measured.pkl.gz" % v
        if not (coordinator.P / path).exists():
            empirical[str(v)] = {"status": "EXISTING_EMPIRICAL_MEASUREMENT_MISSING"}
            continue
        d = coordinator.getpickle(path)
        evidence = d.get("position_evidence", {})
        injections = evidence.get("injection_centroids", [])
        checks = evidence.get("real_check_centroids", [])
        matched_central = [q for q in injections if q.get("level") == 1 and q.get("supports_target_conditions", False)]
        empirical[str(v)] = dict(
            status="EXISTING_EMPIRICAL_RESULTS_REUSED_NO_NEW_SCENES",
            injections_all=_centroid_summary(injections),
            injections_matched_central=_centroid_summary(matched_central),
            real_checks=_centroid_summary(checks),
            existing_position_bias_status=evidence.get("position_bias_status"),
            individual_profile=copy.deepcopy(position.get("individual", {}).get(str(v))),
        )
    out.update(
        empirical_position_finalization=empirical,
        position_response_certification="INDEPENDENT_OF_PROFILE_SAMPLING_REPAIR;USE_EXISTING_OFFSET_RESPONSE_AND_JOINT_STATISTICS",
        static_position_limit="Individual fits and empirical centroid distributions are marginal diagnostics. Shared exposure/registration dependence remains unknown. No independent-epoch motion or global coverage claim is made.",
        identity_scope="Local common-position candidate association only; each window still requires its actual pixel and resolvable-neighbor support. This is not external object classification, CAL_PASS, TRANSFER_PASS or L1.",
        finalization_version="S18-METHOD-v1.3-EXISTING-PROFILE-SAMPLING-AND-LOO-NUMERICAL-REPAIR",
        finalization_new_psf_templates=0,
        finalization_new_injection_scenes=0,
        finalization_control_or_injection_remeasurements=0,
    )
    out.setdefault("position_bias_validated", False)
    coordinator.check("position finalization complete")
    return coordinator.clean(out), changed
