# MPA-JHU emission-line labels and BPT inputs

Source: SDSS MPA-JHU analysis of DR8-era galaxy spectra, distributed through the DR17 Catalog Archive Server. Downloaded 2026-10-17 UTC.

This is a thin, full-row SQL export of the joined galSpecInfo, galSpecExtra and galSpecLine tables plus SpecObjAll identifiers, sky coordinates, redshift and sciencePrimary. Every join is on specObjID. No BPT, reliability, signal-to-noise, primary-spectrum, redshift or other science selection was applied. Multiple spectra may belong to the same photometric object; specObjID identifies spectra, bestObjID identifies the associated best photometric object. Keep identifiers as integers or strings, never floating point.

The compressed CSV includes specObjID, bestObjID, RA and DEC in degrees, z, sciencePrimary, reliable, bptclass, and flux plus flux uncertainty for H-alpha, H-beta, [O III] 5007 and [N II] 6584. Flux units are 10^-17 erg cm^-2 s^-1. Preserve source sentinel values; these are not missing-value-cleaned measurements. RELIABLE=0 means the parameters are not considered reliable. sciencePrimary is provided to allow later duplicate-spectrum choices.

Original BPT class meanings from the SDSS galSpecExtra data model:
- -1: Unclassifiable
- 1: Star-forming
- 2: Low-S/N star-forming
- 3: Composite
- 4: AGN (excluding LINERs)
- 5: Low-S/N LINER

Do not equate all galaxies with star-forming galaxies. Class 1 is the catalog's star-forming category; class 2 is separately marked low signal-to-noise. The full classes and quality flags are retained so the eventual science sample can be chosen explicitly. The labels are the published MPA-JHU classifications, not classifications recomputed by this download.

The SDSS DR17 documentation says these legacy measurements are supplied for comparison, were computed for the older DR7/DR8 galaxy spectra, and were not run on BOSS spectra. This is not a complete DR17 galaxy classification catalog.

Sources:
- https://www.sdss4.org/dr17/spectro/galaxy_mpajhu/
- https://data.sdss.org/datamodel/files/SPECTRO_REDUX/galSpecExtra.html
- https://data.sdss.org/datamodel/files/SPECTRO_REDUX/galSpecLine.html
- https://skyserver.sdss.org/dr17/SkyServerWS/SearchTools/SqlSearch

Validation: validation.json records downloaded row count versus a separate COUNT_BIG join query, class/quality counts, sorted unique spectrum IDs and coordinate ranges. The export uses 50,000-row keyset pages to avoid silent service row limits. download.py preserves the exact query. These are lightweight structural checks, not an audit of the published science classifications.

## Export size and packaging
The complete export contains 1,460,548 spectra with unique specObjID values. It is delivered in eight independent ZIP parts, each containing a headered CSV and this documentation. Concatenate CSV data rows (keeping the header once) to reconstruct the whole export. No overlaps or science-based selections separate the parts; boundaries follow ascending specObjID. Repeated bestObjID values can occur because distinct spectra may observe the same object.

Whole-export BPT counts: -1 = 859,112; 1 = 215,212; 2 = 229,651; 3 = 52,001; 4 = 27,036; 5 = 77,536. RELIABLE counts: 1 = 925,940; 0 = 534,608. These counts refer to spectra, not unique galaxies.
