"""S18-METHOD-v1.3 finite-support, fixed-position pixel measurements.

Only NumPy/SciPy are required.  Coordinates are zero-based pixel centres.
No input image is modified; no source selection, grouping, star rejection by
calibration residual, catalogue detection, original-image read or I/O occurs
here.  The coordinator owns all scientific sample and resource limits.

The ePSF is constructed from observed *pixel-integrated* stellar responses,
registered on a fixed two-times sampled grid.  It is not a Gaussian evaluated
at pixel centres.  All amplitudes are signed.  Formal uncertainties include
independent background pixels and (where used) the annular plane estimate;
they do not certify correlated noise, source Poisson noise, model uncertainty
or inter-image covariance.
"""

import math

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import lsmr


VERSION = "S18-METHOD-v1.3-photometry-1"
_AREA_SUBPIXELS = 5
_SUPPORT_FACTOR = 2.5
_ANNULUS_IN = 3.0
_ANNULUS_OUT = 6.0


def _mad(values):
    a = np.asarray(values, dtype=float)
    a = a[np.isfinite(a)]
    if not len(a):
        return np.nan
    return float(1.4826 * np.median(np.abs(a - np.median(a))))


def _failed(reason, **extra):
    out = dict(valid=False, reason=reason, flux=None, sigma_formal=None,
               magnitude=None, magnitude_status="MAG_NOT_DEFINED")
    out.update(extra)
    return out


def circular_weights(dx, dy, radius, subpixels=_AREA_SUBPIXELS):
    """Area fractions for a circle, using the fixed 5 x 5 subpixel rule."""
    if int(subpixels) != _AREA_SUBPIXELS:
        raise ValueError("v1.3 implementation freezes subpixel integration at 5 x 5")
    dx, dy = np.broadcast_arrays(np.asarray(dx, float), np.asarray(dy, float))
    w = np.zeros(dx.shape, dtype=float)
    steps = (np.arange(_AREA_SUBPIXELS) + 0.5) / _AREA_SUBPIXELS - 0.5
    for oy in steps:
        for ox in steps:
            w += ((dx + ox) ** 2 + (dy + oy) ** 2 <= float(radius) ** 2)
    return w / (_AREA_SUBPIXELS ** 2)


def _quadrants(dx, dy, mask):
    return [int(np.count_nonzero(mask & (dx >= 0) & (dy >= 0))),
            int(np.count_nonzero(mask & (dx < 0) & (dy >= 0))),
            int(np.count_nonzero(mask & (dx < 0) & (dy < 0))),
            int(np.count_nonzero(mask & (dx >= 0) & (dy < 0)))]


def _plane_fit(data, dx, dy, weight, available):
    """One plane, at most two 3-sigma clipping operations; no order search."""
    r = np.hypot(dx, dy)
    annulus = available.copy()
    q = _quadrants(dx, dy, annulus)
    result = dict(valid=False, reason="BACKGROUND_SUPPORT_INSUFFICIENT",
                  n_initial=int(annulus.sum()), n_used=0, n_clipped=0,
                  quadrants=q, coefficients=None, covariance=None,
                  sigma=None, clipping_iterations=0)
    if annulus.sum() < 100 or min(q) == 0:
        return result
    wm = float(np.median(weight[annulus]))
    if not np.isfinite(wm) or wm <= 0:
        result["reason"] = "BACKGROUND_WEIGHT_INVALID"
        return result
    rel_weight = weight / wm
    keep = annulus.copy()
    X = np.stack([np.ones(data.shape), dx, dy], axis=-1)
    coef = covbase = sigma = None
    for iteration in range(3):  # initial fit + at most two fixed clips
        q = _quadrants(dx, dy, keep)
        if keep.sum() < 100 or min(q) == 0:
            result.update(reason="BACKGROUND_SUPPORT_AFTER_CLIP_INSUFFICIENT",
                          n_used=int(keep.sum()), quadrants=q)
            return result
        design = X[keep]
        rw = rel_weight[keep]
        root = np.sqrt(rw)
        try:
            coef, _, rank, _ = np.linalg.lstsq(design * root[:, None],
                                              data[keep] * root, rcond=None)
            if rank != 3:
                result["reason"] = "BACKGROUND_PLANE_RANK_DEFICIENT"
                return result
            residual = data - np.einsum("...k,k->...", X, coef)
            sigma = _mad(residual[keep] * root)
            if not np.isfinite(sigma) or sigma <= 0:
                result["reason"] = "BACKGROUND_NOISE_NOT_ESTIMABLE"
                return result
            covbase = np.linalg.inv(design.T @ (rw[:, None] * design))
        except (np.linalg.LinAlgError, ValueError, FloatingPointError):
            result["reason"] = "BACKGROUND_PLANE_NUMERICAL_FAILURE"
            return result
        if iteration == 2:
            break
        clip = np.abs(residual) * np.sqrt(np.maximum(rel_weight, 0)) <= 3.0 * sigma
        updated = keep & clip
        if np.array_equal(updated, keep):
            break
        keep = updated
        result["clipping_iterations"] += 1
    qmed = []
    for sx, sy in [(1, 1), (-1, 1), (-1, -1), (1, -1)]:
        qm = keep & ((dx >= 0) if sx > 0 else (dx < 0)) & ((dy >= 0) if sy > 0 else (dy < 0))
        qmed.append(float(np.median(residual[qm])) if qm.any() else None)
    result.update(valid=True, reason="OK", n_used=int(keep.sum()),
                  n_clipped=int(annulus.sum() - keep.sum()), quadrants=_quadrants(dx, dy, keep),
                  coefficients=coef, covariance=covbase * sigma ** 2,
                  sigma=float(sigma), weight_normalization=wm,
                  mask=keep, plane=np.einsum("...k,k->...", X, coef),
                  quadrant_residual_medians=qmed,
                  residual_mad=float(_mad(residual[keep])),
                  structure_certification="DEFERRED_TO_REAL_CHECKS_AND_INJECTION_TRANSFER")
    return result


def prepare_stamp(image, weight, background, seg, x, y, fwhm, seg_id=0,
                  neighbors=None):
    """Extract the finite local scene and estimate its one permitted plane.

    ``neighbors`` contains already identified catalogue positions in this input
    image's coordinates: dictionaries {x,y,label[,id]}.  Segmentation-only
    neighbours without such positions remain unresolved; their position is not
    invented from residuals.  The caller must pass the source's known segment
    label (or zero if it has none).  A1 fails if GLOBAL is unavailable, while
    A2/P1 may use the same plane directly on cached original pixels.
    """
    im = np.asarray(image)
    if im.ndim != 2 or not (np.isfinite(x) and np.isfinite(y) and np.isfinite(fwhm)) or fwhm <= 0:
        raise ValueError("image must be 2-D and x/y/FWHM finite, FWHM > 0")
    if weight is None:
        raise ValueError("actual positive finite weight support is required")
    for value, name in [(weight, "weight"), (background, "background"), (seg, "seg")]:
        if value is not None and np.shape(value) != im.shape:
            raise ValueError(name + " must have the same shape as image")
    radius = int(math.ceil(_ANNULUS_OUT * fwhm)) + 2
    x0 = max(0, int(math.floor(x)) - radius)
    x1 = min(im.shape[1], int(math.floor(x)) + radius + 2)
    y0 = max(0, int(math.floor(y)) - radius)
    y1 = min(im.shape[0], int(math.floor(y)) + radius + 2)
    if x0 >= x1 or y0 >= y1:
        raise ValueError("source is outside the input image")
    sl = (slice(y0, y1), slice(x0, x1))
    raw = np.asarray(im[sl], dtype=float).copy()
    w = np.asarray(np.asarray(weight)[sl], dtype=float).copy()
    labels = np.zeros(raw.shape, dtype=np.int64) if seg is None else np.asarray(np.asarray(seg)[sl], dtype=np.int64).copy()
    global_background = None if background is None else np.asarray(np.asarray(background)[sl], dtype=float).copy()
    data = raw.copy() if global_background is None else raw - global_background
    yy, xx = np.indices(raw.shape, dtype=float)
    dx, dy = xx + x0 - float(x), yy + y0 - float(y)
    valid = np.isfinite(raw) & np.isfinite(data) & np.isfinite(w) & (w > 0)
    foreign = (labels != 0) & (labels != int(seg_id))
    r = np.hypot(dx, dy)
    source_free = valid & ~foreign & (labels == 0)
    # The source's own segmentation footprint is also excluded from the ring.
    annulus = source_free & (r >= _ANNULUS_IN * fwhm) & (r <= _ANNULUS_OUT * fwhm)
    plane = _plane_fit(data, dx, dy, w, annulus)
    variance = np.full(raw.shape, np.nan)
    if plane["valid"]:
        variance[valid] = plane["sigma"] ** 2 * plane["weight_normalization"] / w[valid]
    known = []
    for item in neighbors or []:
        nx, ny = float(item["x"]), float(item["y"])
        label = int(item.get("label", item.get("seg_id", 0)))
        if label == int(seg_id) and seg_id != 0:
            continue
        if np.isfinite(nx) and np.isfinite(ny):
            known.append(dict(x=nx, y=ny, dx=nx - float(x), dy=ny - float(y),
                              label=label, id=item.get("id", label)))
    return dict(version=VERSION, data=data, raw=raw, weight=w,
                global_background=global_background, labels=labels, seg_id=int(seg_id),
                dx=dx, dy=dy, x=float(x), y=float(y), x0=x0, y0=y0,
                original_shape=tuple(im.shape), fwhm=float(fwhm), valid=valid,
                foreign=foreign, source_free=source_free, variance=variance,
                local_background=plane, neighbor_positions=known,
                background_path="GLOBAL_PLUS_LOCAL_RESIDUAL" if background is not None else "RAW_CACHE_PLUS_LOCAL_PLANE",
                formal_error_scope="ANNULUS_NORMALIZED_INDEPENDENT_BACKGROUND_PLUS_PLANE_ESTIMATION;SOURCE_POISSON_AND_CORRELATION_UNKNOWN")


def _support(stamp, radius, area=True):
    fractions = circular_weights(stamp["dx"], stamp["dy"], radius) if area else (np.hypot(stamp["dx"], stamp["dy"]) <= radius).astype(float)
    pix = fractions > 0
    ny, nx = stamp["original_shape"]
    edge = (stamp["x"] - radius < -0.5 or stamp["x"] + radius > nx - 0.5 or
            stamp["y"] - radius < -0.5 or stamp["y"] + radius > ny - 0.5)
    return fractions, pix, edge


def _integrate(stamp, radius, local):
    fractions, pix, edge = _support(stamp, radius, area=True)
    invalid = pix & ~stamp["valid"]
    contaminated = pix & stamp["foreign"]
    support = dict(radius_pix=float(radius), subpixels=5,
                   n_pixels=int(pix.sum()), area_pixels=float(fractions.sum()),
                   invalid_pixels=int(invalid.sum()), foreign_segment_pixels=int(contaminated.sum()),
                   edge_truncated=bool(edge), valid_area_fraction=float(fractions[stamp["valid"]].sum() / max(fractions.sum(), 1e-30)))
    if edge or invalid.any():
        return _failed("APERTURE_INCOMPLETE_WEIGHT_OR_PIXEL_SUPPORT", support=support)
    if contaminated.any():
        return _failed("APERTURE_NEIGHBOR_CONTAMINATION", support=support)
    if not stamp["local_background"]["valid"]:
        return _failed(stamp["local_background"]["reason"], support=support)
    if not local and stamp["global_background"] is None:
        return _failed("GLOBAL_BACKGROUND_CACHE_MISSING", support=support)
    plane = stamp["local_background"]
    signal = stamp["data"] - plane["plane"] if local else stamp["data"]
    flux = float(np.sum(fractions[pix] * signal[pix]))
    pixel_var = float(np.sum(fractions[pix] ** 2 * stamp["variance"][pix]))
    plane_var = 0.0
    if local:
        response = np.array([np.sum(fractions[pix]),
                             np.sum(fractions[pix] * stamp["dx"][pix]),
                             np.sum(fractions[pix] * stamp["dy"][pix])])
        plane_var = float(response @ plane["covariance"] @ response)
    sigma = math.sqrt(max(0.0, pixel_var + plane_var))
    if not np.isfinite(flux) or not np.isfinite(sigma) or sigma <= 0:
        return _failed("NONFINITE_FLUX_OR_FORMAL_ERROR", support=support)
    mag = float(-2.5 * math.log10(flux)) if flux > 0 else None
    if mag is not None and mag > 50:
        return _failed("MAG_GT_50_NEW_METHOD", measured_flux=flux, measured_sigma_formal=sigma,
                       measured_magnitude=mag, support=support)
    return dict(valid=True, reason="OK", flux=flux, sigma_formal=sigma,
                magnitude=mag, magnitude_status="DEFINED_INSTRUMENTAL_NO_ZEROPOINT" if mag is not None else "MAG_NOT_DEFINED",
                snr_formal=float(flux / sigma), variance_pixel_independent=pixel_var,
                variance_plane_estimation=plane_var, support=support,
                background_at_position=float(plane["coefficients"][0]),
                background_subtracted_integral=float(np.sum(fractions[pix] * plane["plane"][pix])) if local else 0.0,
                background_path=stamp["background_path"] if local else "GLOBAL_ONLY",
                formal_error_scope=stamp["formal_error_scope"])


def aperture(stamp, local=False, radius_factor=1.5):
    """A1 or A2, with raw 2.5 FWHM curve-of-growth result alongside it.

    This does NOT estimate/apply the per-fold aperture correction: the caller
    uses its training controls only, and must propagate its uncertainty.
    """
    if float(radius_factor) != 1.5:
        raise ValueError("v1.3 science aperture is fixed at 1.5 FWHM")
    out = _integrate(stamp, 1.5 * stamp["fwhm"], bool(local))
    growth = _integrate(stamp, 2.5 * stamp["fwhm"], bool(local))
    out.update(method="A2" if local else "A1", growth_flux=growth.get("flux"),
               growth_sigma_formal=growth.get("sigma_formal"), growth_valid=growth["valid"],
               growth_reason=growth["reason"], growth_support=growth.get("support"),
               growth_correction_ratio=(growth["flux"] / out["flux"])
               if growth["valid"] and out["valid"] and out["flux"] > 0 else None,
               aperture_correction_status="NOT_APPLIED_REQUIRES_TRAINING_FOLD",
               flux_unit="COUNTS_IN_1.5_FWHM_FRACTIONAL_APERTURE")
    return out


def _template_candidate(stamp, oversample, halfsize):
    """Register one real, isolated star.  Never smooth its science pixels."""
    if not stamp["local_background"]["valid"]:
        return None, "LOCAL_BACKGROUND_UNAVAILABLE"
    radius = _SUPPORT_FACTOR * stamp["fwhm"]
    _, support, edge = _support(stamp, radius, area=False)
    if edge or np.any(support & ~stamp["valid"]):
        return None, "TEMPLATE_PIXEL_SUPPORT_INVALID"
    if np.any(support & stamp["foreign"]):
        return None, "TEMPLATE_NOT_ISOLATED"
    signal = stamp["data"] - stamp["local_background"]["plane"]
    flux = float(np.sum(signal[support]))
    if not np.isfinite(flux) or flux <= 0:
        return None, "TEMPLATE_NONPOSITIVE_FLUX"
    coord = np.arange(-halfsize, halfsize + 1, dtype=float) / oversample
    gy, gx = np.meshgrid(coord, coord, indexing="ij")
    xx = gx + stamp["x"] - stamp["x0"]
    yy = gy + stamp["y"] - stamp["y0"]
    # Linear interpolation of measured pixel-integrated responses, not
    # interpolation of an analytical point-sampled intensity profile.
    grid = map_coordinates(signal / flux, [yy, xx], order=1, mode="constant", cval=np.nan, prefilter=False)
    valid_grid = map_coordinates((stamp["valid"] & ~stamp["foreign"]).astype(float), [yy, xx], order=1,
                                 mode="constant", cval=0.0, prefilter=False) >= 1.0 - 1e-12
    used = np.hypot(gx, gy) <= radius + 1.0
    grid[~used] = 0.0
    grid[used & ~valid_grid] = np.nan
    if np.any(~np.isfinite(grid[used])):
        return None, "TEMPLATE_INTERPOLATION_SUPPORT_INVALID"
    return grid, "OK"


def _linear_effective_grid(stamps, halfsize):
    """One finite linear reconstruction from original pixel responses.

    Registration by interpolating then stacking native images would convolve
    the effective PSF with an extra interpolation kernel.  Instead each real
    native pixel constrains the four neighbouring 2x-grid effective-response
    samples.  Numerical LSMR iterations solve this ONE template construction;
    they do not remeasure centroids, amplitudes, stars, or rebuild templates.
    Multiple independent stars provide the denoising.  No analytic PSF, extra
    smoothing bandwidth, regularization grid or residual rejection is used.
    """
    side = 2 * halfsize + 1
    rows, cols, coefficients, values = [], [], [], []
    rowoffset = 0
    for stamp in stamps:
        radius = 2.5 * stamp["fwhm"]
        support = np.hypot(stamp["dx"], stamp["dy"]) <= radius
        signal = stamp["data"] - stamp["local_background"]["plane"]
        normalization = float(np.sum(signal[support]))
        if normalization <= 0 or not np.isfinite(normalization):
            return None, dict(reason="PSF_NORMALIZATION_INVALID")
        px = stamp["dx"][support] * 2 + halfsize
        py = stamp["dy"][support] * 2 + halfsize
        ix, iy = np.floor(px).astype(int), np.floor(py).astype(int)
        fx, fy = px - ix, py - iy
        variance = stamp["variance"][support]
        rootweight = normalization / np.sqrt(variance)
        observed = signal[support] / normalization
        rr = np.arange(len(observed)) + rowoffset
        for sx, sy, area in [(0, 0, (1-fx)*(1-fy)), (1, 0, fx*(1-fy)),
                             (0, 1, (1-fx)*fy), (1, 1, fx*fy)]:
            cc = (iy + sy) * side + ix + sx
            rows.extend(rr.tolist())
            cols.extend(cc.tolist())
            coefficients.extend((area * rootweight).tolist())
        values.extend((observed * rootweight).tolist())
        rowoffset += len(observed)
    matrix = coo_matrix((coefficients, (rows, cols)), shape=(rowoffset, side * side)).tocsr()
    active = np.asarray(matrix.power(2).sum(axis=0)).ravel() > 0
    matrix = matrix[:, active]
    solved = lsmr(matrix, np.asarray(values), atol=1e-6, btol=1e-6,
                  conlim=1e12, maxiter=1000)
    if solved[1] not in (1, 2, 4, 5):
        return None, dict(reason="PSF_LINEAR_RECONSTRUCTION_NOT_CONVERGED",
                          linear_solver_stop=int(solved[1]), linear_solver_iterations=int(solved[2]),
                          linear_solver_condition=float(solved[6]))
    flat = np.zeros(side * side, dtype=float)
    flat[active] = solved[0]
    return flat.reshape(side, side), dict(reason="OK", linear_solver_stop=int(solved[1]),
                                         linear_solver_iterations=int(solved[2]),
                                         linear_solver_condition=float(solved[6]),
                                         native_pixel_constraints=rowoffset,
                                         effective_grid_parameters=int(active.sum()))


def _select_spatially(stamps, ids, max_stars):
    """Deterministic high-S/N shortlist, then spatial dispersion within it.

    It never introduces an identity or changes a fold.  Supplied stamps are
    already the permitted training set.  The first is highest-S/N; additional
    stars maximize separation times a bounded S/N priority.
    """
    scored = []
    for stamp, ident in zip(stamps, ids):
        ap = _integrate(stamp, 2.5 * stamp["fwhm"], True)
        if ap["valid"] and ap["flux"] > 0:
            scored.append((ap["flux"] / ap["sigma_formal"], stamp, ident))
    scored.sort(key=lambda q: (-q[0], str(q[2])))
    if len(scored) <= max_stars:
        return scored
    # All eligible fixed candidates are considered; no residual-based pruning.
    chosen = [scored.pop(0)]
    snr_top = max(chosen[0][0], 1e-30)
    while scored and len(chosen) < max_stars:
        scores = []
        for snr, stamp, ident in scored:
            minsep = min(math.hypot(stamp["x"] - q[1]["x"], stamp["y"] - q[1]["y"]) for q in chosen)
            scores.append(minsep * min(1.0, max(0.0, snr / snr_top)))
        chosen.append(scored.pop(int(np.argmax(scores))))
    return chosen


def build_epsf(stamps, ids, fwhm=None, max_stars=30, max_iter=5):
    """Construct one empirical effective PSF from >=15, <=30 real stars.

    The caller supplies one allowed training fold/all-candidate set.  One
    linear effective-response reconstruction uses real native pixels without
    extra registration-kernel broadening (1 construction pass, within5).
    """
    stamps, ids = list(stamps), list(ids)
    if len(stamps) != len(ids):
        raise ValueError("stamps and ids must have the same length")
    if max_stars > 30 or max_stars < 15 or max_iter > 5 or max_iter < 1:
        raise ValueError("v1.3 template requires 15..30 stars and 1..5 construction passes")
    if not stamps:
        return dict(valid=False, reason="PSF_TRAINING_STARS_LT15", n_stars=0)
    fwhm = float(fwhm if fwhm is not None else np.median([s["fwhm"] for s in stamps]))
    if any(abs(s["fwhm"] - fwhm) > 1e-7 for s in stamps):
        return dict(valid=False, reason="PSF_REQUIRES_SINGLE_IMAGE_SEEING")
    selected = _select_spatially(stamps, ids, int(max_stars))
    halfsize = int(math.ceil(2 * (_SUPPORT_FACTOR * fwhm + 1.0)))
    arrays, used_ids, used_stamps, rejected = [], [], [], []
    for _, stamp, ident in selected:
        arr, reason = _template_candidate(stamp, 2, halfsize)
        if arr is None:
            rejected.append(dict(id=ident, reason=reason))
        else:
            arrays.append(arr)
            used_ids.append(ident)
            used_stamps.append(stamp)
    if len(arrays) < 15:
        return dict(valid=False, reason="PSF_TRAINING_STARS_LT15", n_stars=len(arrays),
                    training_ids=used_ids, rejected=rejected)
    grid, solver = _linear_effective_grid(used_stamps, halfsize)
    if grid is None:
        return dict(valid=False, n_stars=len(used_ids), training_ids=used_ids, **solver)
    iterations = 1
    coord = np.arange(-halfsize, halfsize + 1) / 2.0
    gy, gx = np.meshgrid(coord, coord, indexing="ij")
    support = np.hypot(gx, gy) <= _SUPPORT_FACTOR * fwhm
    norm = float(np.sum(grid[support]) / 4.0)
    if not np.isfinite(norm) or norm <= 0:
        return dict(valid=False, reason="PSF_NORMALIZATION_INVALID", n_stars=len(arrays))
    grid = grid / norm
    return dict(valid=True, reason="OK", grid=grid, oversampling=2,
                grid_halfsize=halfsize, grid_origin=(-halfsize / 2.0, -halfsize / 2.0),
                fwhm=fwhm, support_radius=_SUPPORT_FACTOR * fwhm,
                n_stars=len(arrays), training_ids=used_ids, rejected=rejected,
                construction_iterations=iterations,
                normalization="FINITE_2.5_FWHM_PIXEL_EFFECTIVE_RESPONSE;NATIVE_PHASE_SUM_RENORMALIZED_IN_MEASUREMENT",
                flux_unit="COUNTS_IN_2.5_FWHM_NATIVE_PIXEL_CENTRE_SUPPORT",
                outside_support_correction="NONE;NO_TOTAL_INFINITE_WING_FLUX_CLAIM",
                model_uncertainty="NOT_INCLUDED_IN_FORMAL_ERROR;USE_FIXED_LEAVE_GROUP_TEMPLATE_DIFFERENCES",
                empirical_pixel_integrated=True, linear_reconstruction=solver)


def evaluate_psf(model, dx, dy):
    """Evaluate the empirical pixel-integrated response at fixed offsets.

    The raw effective response is returned.  Measurement/injection normalizes
    its finite native pixel support explicitly, including subpixel phase.
    """
    if not model.get("valid", False):
        raise ValueError("cannot evaluate an unavailable ePSF")
    dx, dy = np.broadcast_arrays(np.asarray(dx, float), np.asarray(dy, float))
    s = int(model["oversampling"])
    h = int(model["grid_halfsize"])
    return map_coordinates(np.asarray(model["grid"], float),
                           [dy * s + h, dx * s + h], order=1,
                           mode="constant", cval=0.0, prefilter=False)


def _normalized_response(model, dx, dy):
    radius = float(model["support_radius"])
    mask = np.hypot(dx, dy) <= radius
    response = evaluate_psf(model, dx, dy)
    response[~mask] = 0.0
    norm = float(np.sum(response))
    if not np.isfinite(norm) or norm <= 0:
        return None
    return response / norm


def psf_measure(stamp, model, offset=(0.0, 0.0)):
    """Fixed-position signed linear PSF flux, at most 3 known neighbours.

    ``offset`` is externally prescribed (dx,dy), useful for the coordinator's
    bounded joint-position likelihood; no position optimization is done here.
    The background plane is estimated in the prescribed annulus, not refitted
    arbitrarily with the weak source.  Its covariance propagates linearly.
    """
    if not model or not model.get("valid", False):
        return _failed("PSF_UNAVAILABLE" if not model else model.get("reason", "PSF_UNAVAILABLE"), method="P1")
    plane = stamp["local_background"]
    if not plane["valid"]:
        return _failed(plane["reason"], method="P1")
    ox, oy = float(offset[0]), float(offset[1])
    dx, dy = stamp["dx"] - ox, stamp["dy"] - oy
    radius = float(model["support_radius"])
    support = np.hypot(dx, dy) <= radius
    ny, nx = stamp["original_shape"]
    edge = (stamp["x"] + ox - radius < -0.5 or stamp["x"] + ox + radius > nx - 0.5 or
            stamp["y"] + oy - radius < -0.5 or stamp["y"] + oy + radius > ny - 0.5)
    if edge or np.any(support & ~stamp["valid"]):
        return _failed("PSF_INCOMPLETE_WEIGHT_OR_PIXEL_SUPPORT", method="P1",
                       invalid_pixels=int(np.count_nonzero(support & ~stamp["valid"])), edge_truncated=bool(edge))
    foreign_labels = set(int(v) for v in np.unique(stamp["labels"][support & stamp["foreign"]]) if v != 0)
    known = []
    for n in stamp["neighbor_positions"]:
        if n["label"] in foreign_labels or math.hypot(n["dx"] - ox, n["dy"] - oy) <= radius:
            known.append(n)
    known_labels = {n["label"] for n in known if n["label"] != 0}
    if foreign_labels - known_labels:
        return _failed("BLEND_UNRESOLVED_NEIGHBOR_POSITION_UNKNOWN", method="P1",
                       unresolved_labels=sorted(foreign_labels - known_labels))
    if len(known) > 3:
        return _failed("BLEND_UNRESOLVED_MORE_THAN_3_NEIGHBORS", method="P1", n_neighbors=len(known))
    primary = _normalized_response(model, dx, dy)
    if primary is None:
        return _failed("PSF_NATIVE_PHASE_NORMALIZATION_INVALID", method="P1")
    columns = [primary[support]]
    # Normalize each neighbour over its own complete support.  The complete
    # stamp extends to 6 FWHM, so neighbours within primary support fit here.
    for n in known:
        nr = _normalized_response(model, stamp["dx"] - n["dx"], stamp["dy"] - n["dy"])
        if nr is None:
            return _failed("NEIGHBOR_PSF_NORMALIZATION_INVALID", method="P1")
        columns.append(nr[support])
    design = np.column_stack(columns)
    signal = stamp["data"][support] - plane["plane"][support]
    var = stamp["variance"][support]
    if np.any(~np.isfinite(var)) or np.any(var <= 0):
        return _failed("PSF_FORMAL_VARIANCE_INVALID", method="P1")
    w = 1.0 / var
    normal = design.T @ (w[:, None] * design)
    try:
        root = np.sqrt(w)
        beta, _, rank, singular = np.linalg.lstsq(design * root[:, None], signal * root, rcond=None)
        if rank != design.shape[1]:
            return _failed("BLEND_UNRESOLVED_RANK_DEFICIENT", method="P1")
        inv = np.linalg.inv(normal)
    except (ValueError, np.linalg.LinAlgError, FloatingPointError):
        return _failed("PSF_LINEAR_SOLVE_FAILED", method="P1")
    # Source-flux response to background-plane coefficients, correlated
    # within this stamp but independent from central science pixels here.
    B = np.column_stack([np.ones(support.sum()), stamp["dx"][support], stamp["dy"][support]])
    estimator = inv @ (design.T * w[None, :])
    bg_response = estimator @ B
    plane_cov = bg_response @ plane["covariance"] @ bg_response.T
    variance = float(inv[0, 0] + plane_cov[0, 0])
    flux = float(beta[0])
    sigma = math.sqrt(max(0.0, variance))
    if not np.isfinite(flux) or not np.isfinite(sigma) or sigma <= 0:
        return _failed("NONFINITE_FLUX_OR_FORMAL_ERROR", method="P1")
    mag = float(-2.5 * math.log10(flux)) if flux > 0 else None
    if mag is not None and mag > 50:
        return _failed("MAG_GT_50_NEW_METHOD", method="P1", measured_flux=flux,
                       measured_sigma_formal=sigma, measured_magnitude=mag)
    residual = signal - design @ beta
    dof = max(1, len(signal) - len(beta))
    return dict(valid=True, reason="OK", method="P1", flux=flux, sigma_formal=sigma,
                magnitude=mag, magnitude_status="DEFINED_INSTRUMENTAL_NO_ZEROPOINT" if mag is not None else "MAG_NOT_DEFINED",
                snr_formal=float(flux / sigma), variance_pixel_independent=float(inv[0, 0]),
                variance_plane_estimation=float(plane_cov[0, 0]),
                chi2=float(np.sum(w * residual ** 2)), dof=dof,
                reduced_chi2=float(np.sum(w * residual ** 2) / dof),
                chi2_null=float(np.sum(w * signal ** 2)),
                n_pixels=int(support.sum()), n_neighbors=len(known),
                neighbor_ids=[n["id"] for n in known], neighbor_fluxes=[float(v) for v in beta[1:]],
                amplitude_covariance=inv + plane_cov,
                normal_condition=float(np.linalg.cond(normal)),
                background_at_position=float(plane["coefficients"][0]),
                background_path=stamp["background_path"],
                formal_error_scope=stamp["formal_error_scope"],
                flux_unit=model["flux_unit"], model_training_ids=model["training_ids"],
                position_dx=ox, position_dy=oy)


def build_injection_template(stamps, ids, fwhm=None, recovery_training_ids=None):
    """One denoised real held-out-star template, never the recovery ePSF.

    The caller supplies one independently held-out star group and records the
    group.  It is not one of the <=84 recovery PSF templates.  Real-star native
    responses are jointly reconstructed on the fixed2x effective grid;
    independent-star averaging denoises them without convolving/broadening
    the stellar core.  There is no iterative PSF reconstruction/centroid
    fitting.  All supplied usable isolated stars (at most30) contribute,
    without residual-based trimming.  The resulting artificial template is
    nonnegative and normalized on the same2.5 FWHM support.
    """
    stamps, ids = list(stamps), list(ids)
    if len(stamps) != len(ids) or len(ids) > 30:
        raise ValueError("injection template needs matching <=30 real held-out stars")
    if set(map(str, ids)) & set(map(str, recovery_training_ids or [])):
        return dict(valid=False, reason="INJECTION_RECOVERY_STAR_GROUPS_OVERLAP")
    if not stamps:
        return dict(valid=False, reason="NO_HELD_OUT_REAL_INJECTION_TEMPLATE")
    fwhm = float(fwhm if fwhm is not None else np.median([s["fwhm"] for s in stamps]))
    halfsize = int(math.ceil(2 * (_SUPPORT_FACTOR * fwhm + 1.0)))
    arrays, used_ids, used_stamps, rejected = [], [], [], []
    for stamp, ident in zip(stamps, ids):
        arr, reason = _template_candidate(stamp, 2, halfsize)
        if arr is not None:
            arrays.append(arr)
            used_ids.append(ident)
            used_stamps.append(stamp)
        else:
            rejected.append(dict(id=ident, reason=reason))
    if not arrays:
        return dict(valid=False, reason="NO_USABLE_HELD_OUT_REAL_INJECTION_TEMPLATE", rejected=rejected)
    grid, solver = _linear_effective_grid(used_stamps, halfsize)
    if grid is None:
        return dict(valid=False, reason="INJECTION_TEMPLATE_LINEAR_RECONSTRUCTION_UNAVAILABLE",
                    solver=solver, training_ids=used_ids)
    coord = np.arange(-halfsize, halfsize + 1) / 2.0
    gy, gx = np.meshgrid(coord, coord, indexing="ij")
    support = np.hypot(gx, gy) <= _SUPPORT_FACTOR * fwhm
    # Denoised negative template fluctuations are excluded, not negatives in
    # any observed/forced flux.  This physical injection shape is explicit.
    grid = np.maximum(grid, 0.0)
    norm = float(np.sum(grid[support]) / 4.0)
    if not np.isfinite(norm) or norm <= 0:
        return dict(valid=False, reason="INJECTION_TEMPLATE_NORMALIZATION_INVALID")
    grid /= norm
    return dict(valid=True, reason="OK", grid=grid, oversampling=2, grid_halfsize=halfsize,
                fwhm=fwhm, support_radius=_SUPPORT_FACTOR * fwhm,
                training_ids=used_ids, rejected=rejected, n_stars=len(used_ids),
                template_kind="ARTIFICIAL_INJECTION_ONLY_FROM_INDEPENDENT_HELD_OUT_REAL_STARS",
                denoising="INDEPENDENT_REAL_STAR_WEIGHTED_PIXEL_RECONSTRUCTION;NONNEGATIVE_TEMPLATE;NO_CORE_BROADENING_KERNEL",
                linear_reconstruction=solver, construction_iterations=1,
                normalization="FINITE_2.5_FWHM_NATIVE_PIXEL_SUM_EXACTLY_ONE_AT_INJECTION_PHASE",
                flux_unit="EXPLICIT_PIXEL_SUM_COUNTS", empirical_pixel_integrated=True)


def inject_stamp(stamp, template, flux, dx=0.0, dy=0.0):
    """Create one pixel copy for ALL three recoveries of this exact scenario.

    The annular background/noise is unchanged because the injection has fixed
    finite support inside 2.5 FWHM.  Offset is applied to the injected source,
    not the prescribed measurement position.  Record returned pixel sum as
    the known input, not an assumed old/new photometric unit equivalence.
    """
    if not template or not template.get("valid", False):
        raise ValueError("independent real injection template unavailable")
    if not np.isfinite(flux) or flux < 0:
        raise ValueError("injection input flux must be finite and nonnegative")
    response = _normalized_response(template, stamp["dx"] - float(dx), stamp["dy"] - float(dy))
    if response is None:
        raise ValueError("injection support cannot be normalized")
    use = response != 0
    if np.any(use & ~stamp["valid"]) or np.any(use & stamp["foreign"]):
        raise ValueError("injection lacks valid empty-pixel support")
    added = float(flux) * response
    out = stamp.copy()
    out["data"] = stamp["data"].copy() + added
    out["raw"] = stamp["raw"].copy() + added
    out["injection"] = dict(kind="ARTIFICIAL_ON_REAL_BLANK_BACKGROUND",
                            requested_flux=float(flux), actual_pixel_sum=float(added.sum()),
                            injected_dx=float(dx), injected_dy=float(dy),
                            template_training_ids=list(template["training_ids"]),
                            paired_blank_covariance="SHARED_BACKGROUND;PAIRED_DIFFERENCE_IS_NOT_TOTAL_NOISE")
    return out
