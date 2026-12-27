# RIDGE — Saburtalo elevation-source research and licensing gate

Research date: 2026-12-27
Target: Saburtalo WorldBuild, Unreal Engine 5.8
Status: Research complete; no replacement elevation raster is accepted until coverage, vertical datum, accuracy, and commercial-use rights are verified.

## 1. Current accepted baseline

The current reproducible package uses Copernicus GLO-90 / WorldDEM-90 DSM at 90 m nominal source spacing. The GLO-30 Public tile attempted by the pipeline was unavailable for the relevant cell, so the downloader selected GLO-90. This is an honest fallback and remains suitable for regional blockout, broad slope context, and early GIS integration.

It is not a bare-earth DTM. It can include buildings and vegetation, and resampling it to a 2017 × 2017 Landscape grid does not create 3.2 m source detail. Do not use this raster as final surveyed road crowns, curb ramps, stairs, building pads, or foundation levels.

Copernicus references:
- https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM
- https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM.html

The Copernicus documentation describes GLO-30 and GLO-90 as DSM products. Its Sentinel Hub documentation also notes that missing GLO-30 Public tiles may be returned from GLO-90 in the homogeneous COPERNICUS_30 instance. Preserve the exact selected dataset and resolution in all generated sidecars.

## 2. Official Georgian aerial-survey elevation candidate

The National Spatial Data Infrastructure of Georgia publishes “Digital Elevation Model DEM of the Relief 2016–2017” (norv_2016_17), described by the National Geoportal as created by processing aerial-survey materials. The responsible metadata contact is the LEPL National Agency of Public Registry.

Official catalogue record: https://nsdi.gov.ge/en/catalog/norv_2016_17
National Geoportal: https://nsdi.gov.ge/en/geoportal

Independent technical catalogue research reports that the NAPR elevation model is published in WGS 84 / UTM zone 38N with Baltic 1977 heights (EPSG:5705), and that the terrain-model record carries a non-commercial restriction. The official catalogue exposes separate Metadata, Resource, Distribution, and Restrictions sections; the exact licence and downloadable coverage must be read from that record before use.

Reference for the CRS, vertical datum and reported licence: https://www.technicalgis.com/data-sources/georgia/

Decision: treat the NAPR DEM as a high-priority accuracy/comparison candidate, not as an approved game asset. RIDGE may be commercially distributed. Do not incorporate or redistribute this dataset in the commercial game unless NAPR confirms in writing that the required commercial use, derivative heightmap creation, and redistribution are licensed. A non-commercial licence is not sufficient.

The same portal lists 2016–2017 aerial orthophotography at 20 cm and later orthophoto updates. Orthophotos can help inspect building footprints and road geometry, but they are imagery, not elevation. Their licence must be checked independently; do not assume the imagery is commercially reusable.

## 3. Other global candidates

| Candidate | Nominal spacing | Model / role | Gate before adoption |
|---|---:|---|---|
| ALOS World 3D (AW3D30) | ~30 m | Global DSM candidate from JAXA | Obtain Saburtalo tile; verify license, vertical datum, voids, and alignment against GLO-90 |
| SRTM 1 arc-second / NASADEM | ~30 m | Global radar-derived elevation candidate | Obtain exact tile; verify urban artefacts, voids, vertical reference, and terms |
| Copernicus GLO-30 | ~30 m | Global DSM where public tile exists | Re-test exact cell against current official catalogue; do not assume global public availability |

OpenTopography's catalogue lists AW3D30 as an approximately 30 m JAXA DSM and provides global DEM access options: https://portal.opentopography.org/dataCatalog

The elevation project documents GLO-30, AW3D30, SRTM1 and Mapzen global 30 m sources, but it is a download convenience layer, not a substitute for checking the upstream source licence and metadata: https://elevation.bopen.eu/en/stable/quickstart.html

These 30 m global products are still too coarse to prove curb-, stair-, or building-pad-level ground truth. A 30 m DSM is an improvement over GLO-90 for broad terrain shape, not a survey-grade city surface.

## 4. Vertical datum and CRS control

The current RIDGE raster provenance is EGM2008 (EPSG:3855) in the projected Saburtalo package. The Georgian NAPR aerial-survey elevation candidate is reported in Baltic 1977 normal heights (EPSG:5705).

Do not combine their Z values by simply adding a constant offset or relabelling the datum. Any comparison or fusion must use a documented geoid/quasigeoid transformation and retain source horizontal CRS and transformation pipeline; source vertical CRS and transformation grid/operation; source acquisition date and model type (DSM or DTM); original source checksum and transformed output checksum; vertical uncertainty and no-data mask.

NAPR coordinate-transformation service: https://geotransform.napr.gov.ge/

## 5. Recommended elevation acceptance strategy

1. Keep GLO-90 as the reproducible blockout baseline. It is already packaged, checksummed, and accepted by the 15-check terrain source preflight.
2. Request NAPR metadata and commercial-use clarification. Ask specifically for Saburtalo coverage, pixel spacing, vertical accuracy, DSM/DTM classification, no-data/quality masks, vertical datum, acquisition date, download/service format, and commercial derivative/redistribution rights.
3. In parallel, evaluate AW3D30 and SRTM1 as globally accessible comparison sources. Download the exact AOI, validate CRS and vertical datum, compare hillshade and sampled elevations to the current GLO-90, and record all differences. Do not silently replace the current source.
4. Prefer a licensed bare-earth DTM or classified LiDAR ground surface for final terrain, road profiles, foundations and pedestrian access. If no suitable open/commercially licensed local DTM exists, commission a survey for the gameplay AOI or author local corrections from verified survey control.
5. Keep buildings, roads, sidewalks, bridge decks, rails and water surfaces as separate authored geometry. A single coarse DSM should never be used as the final height source for all of them.

Suggested source acceptance thresholds must be chosen after the intended game scale and survey source are known; do not invent an accuracy claim from pixel spacing alone.

## 6. Unreal Engine 5.8 Landscape gate

Epic's documented workflow imports a 16-bit grayscale PNG by opening Landscape Mode and selecting Import from File. This creates the Landscape actor; generating the PNG and validating its transform does not.

UE 5.8 import documentation: https://dev.epicgames.com/documentation/unreal-engine/importing-and-exporting-landscape-heightmaps-in-unreal-engine?application_version=5.8
Landscape technical guide: https://dev.epicgames.com/documentation/unreal-engine/landscape-technical-guide-in-unreal-engine?application_version=5.8

The current RIDGE 2017 × 2017 heightmap remains a valid source candidate. Import it once in the UE 5.8 Editor using the settings in docs/68_SABURTALO_LANDSCAPE_IMPORT_SETTINGS_GE.md. Compare the documented 16 × 16 component / 2 × 2 sections layout with the 32 × 32 / 1 × 1 alternative by recording Editor import time, memory, component count and World Partition streaming behaviour.

The current public UE 5.8 Python route used by the importer creates procedural WorldBuild geometry; it does not create a native Landscape actor. Do not add a guessed Python Landscape creation call. The manual Editor import is a deliberate acceptance gate unless a tested C++ Editor utility or supported engine API is implemented.

## 7. Release-blocking evidence still required

- Native UE 5.8 Game, Editor and Dedicated Server UBT/UHT build logs.
- Saved World Partition map and machine-generated importer report.
- Native Landscape actor with verified resolution, transform, bounds and north/south orientation.
- Terrain/road/rail seams inspected against known GIS anchors.
- Collision traces, pawn/vehicle traversal and NavMesh bake in PIE.
- Actual HLOD proxy output and visual transition review; Layer assignment or commandlet completion alone is insufficient. Current source batches use UProceduralMeshComponent, so stock Mesh Simplify compatibility remains unverified.
- World Partition PIE/packaged streaming and two-client Dedicated Server runtime evidence.
- A separate, measured real Unreal-client load test before any 500-CCU claim.

The manual native workflow requires an isolated Windows self-hosted Actions runner labelled ridge-ue58, UE 5.8 installed and RIDGE_UE_ROOT configured, plus Visual Studio C++ build tools. A successful source/GIS CI run is not a substitute for these gates.