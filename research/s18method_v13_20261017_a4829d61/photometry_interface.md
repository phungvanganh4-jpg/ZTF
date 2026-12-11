# v1.3 photometry interface

Only `photometry.py` is implemented here. No actual science pixels were read or measured by this agent. NumPy and SciPy only; functions do not read/write files, change input arrays, select identities/groups, read original FITS, or run SExtractor. Coordinates are zero-based local cached-image pixel centres. FWHM is reused per-image **pixels**, not arcseconds.

## Coordinator entry points

```python
stamp = prepare_stamp(image, weight, background, seg, x, y, fwhm,
                      seg_id=known_own_label,
                      neighbors=[dict(x=..., y=..., label=..., id=...)])
a1 = aperture(stamp, local=False)
a2 = aperture(stamp, local=True)
model = build_epsf(training_stamps, training_ids, fwhm=fwhm)
p1 = psf_measure(stamp, model)
template = build_injection_template(heldout_stamps, heldout_ids,
                                   recovery_training_ids=model['training_ids'])
injected = inject_stamp(blank, template, actual_current_image_counts)
# Pass this SAME injected object to A1, A2 and the independently trained P1.
```

Every result contains `valid`, `reason`, `flux`, `sigma_formal`; negative flux is retained, nonpositive flux has `MAG_NOT_DEFINED`. Invalid measurements retain explicit reasons and support diagnostics. New instrumental magnitudes use `-2.5 log10(flux)` with **no added zero_mag**. Caller applies any known native MAG rules separately to their original method, as specified.

`prepare_stamp` copies only a local square reaching 6 FWHM plus a two-pixel margin. It returns data after GLOBAL, actual positive-weight/finite-pixel masks, own/foreign segmentation, fixed catalogue neighbour positions, and the 3–6 FWHM plane. At least100 source-free pixels and all four quadrants are required before and after at most two3σ clipping operations. Relative weights are normalized at their annulus median; residual robust scale provides the independent background-variance normalization. It does not assume an inverse-variance physical unit or a global gain.

GLOBAL missing makes A1 unavailable only; A2/P1 continue on raw cached pixels with `RAW_CACHE_PLUS_LOCAL_PLANE`, preventing a pure A1→A2 attribution. Residual-plane quadrant medians and mask counts are retained; large-scale applicability is certified by downstream real-check/injection transfer, not by an invented threshold here.

## Apertures, folds and units

A1/A2 use the identical 1.5 FWHM circle with fixed5×5 area integration. `growth_flux`, `growth_sigma_formal`, `growth_valid`, `growth_reason` and `growth_support` describe 2.5 FWHM. Only when both are valid and the main flux is positive is `growth_correction_ratio` returned. The coordinator estimates the common correction from the permitted training fold and propagates it in the prescribed joint bootstrap. It must not use the held-out group or20 checks. The module does not apply any correction itself.

Any bad/zero-weight/foreign-segment pixel in a circle makes its measurement invalid; it never scales remaining area to synthesize missing light. The1.5 aperture may remain valid when its growth aperture is not; a uniform correction from other permitted training stars can then be applied. Growth uncertainty is correlated with the1.5 aperture and is not a separate independent measurement to add in quadrature.

## ePSF

`build_epsf` accepts only the already eligible training controls for one image/fold. It uses at most30, at least15 usable isolated stars. It prioritizes high S/N and spatial dispersion within those fixed identities, never residual-based stability. The fixed2× representation fits **observed pixel-integrated responses** directly to effective-response grid samples; it does not evaluate an unintegrated analytic Gaussian or convolve the PSF by shifting/interpolating and stacking images. One linear reconstruction is one template construction, within the≤5 cap. The sparse linear solver's numerical iterations do not rebuild templates or refit stellar positions. Caller caps recovery templates at84 total and persists models/checkpoints.

`evaluate_psf(model, dx, dy)` returns the raw effective response for common-position profile likelihood. `psf_measure(stamp,model,offset=(dx,dy))` fits fixed positions only; the caller supplies a bounded externally determined position and owns leave-one-image estimation. Flux is normalized to the native pixel-centre support at2.5 FWHM for each subpixel phase, with no infinite-wing extrapolation. The aperture's fractional boundary and PSF's native-centre support are explicitly distinct finite estimators; all folds/windows use the same definition, and the required control-star bridge supplies inter-method/old-unit comparison.

P1 checks complete actual support. At most3 already identified neighbours are jointly fit at supplied catalogue positions. Foreign segmentation with unknown position or more than3 neighbours fails as `BLEND_UNRESOLVED...`. There is no residual source addition, centroid drift, positivity constraint or clipping of measured flux. Exact rank deficiency fails; condition number and amplitude covariance are retained for the coordinator's model/identity assessment.

## Error and injection outputs

Formal variance is independent background pixels plus the annular-plane estimation covariance where used. It excludes source Poisson, correlated/resampling noise, position, ePSF and all cross-image dependence. The coordinator must retain those gaps and avoid adding an empirical background width to the same formal background twice. PSF returns chi², null chi², degrees of freedom, covariance and model IDs; aperture returns separate pixel/plane variance terms.

Injection template construction receives one independent held-out group, at most30 supplied real stars, and refuses an explicit overlap with recovery training IDs. It combines actual native pixels in a single effective-response linear reconstruction, so independent stars denoise the artificial template without an extra broadening kernel; it clips template-negative noise and normalizes its finite support. It does not iteratively refine centroids or build another recovery model. It is not a production/recovery PSF and is not a new algorithm branch. Every injected native pixel sum is recorded. Measured science/blank flux is never clipped or smoothed.

`inject_stamp` makes one shallow metadata copy and two pixel copies; background/noise are unchanged because injected support is inside the background ring. Use the same object for all three methods, then discard it. For offset/position-error scenarios the coordinator must ensure total unique scenarios remains≤8064 and avoid introducing a grid. Paired injected-minus-blank estimates isolate response and are explicitly not the full random-noise width. Input old-AUTO anchors need the prescribed diagnostic current-count scaling and per-method unit bridge; the module intentionally does not assume these.
