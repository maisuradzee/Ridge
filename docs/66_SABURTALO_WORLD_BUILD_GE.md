# RIDGE — საბურთალოს 3D სამყაროს მშენებლობა (UE 5.8)

## მიზანი

პირველი რეალური playable area არის საბურთალოს დაახლოებით 5.5 × 5.5 კმ authoring extent. ეს არის თამაშის სამუშაო არეალი და არა მუნიციპალიტეტის ოფიციალური ადმინისტრაციული საზღვარი. საწყისი მიზანია გეოგრაფიულად სწორად განლაგებული ქუჩების ქსელი, შენობების footprint/massing, გამწვანება, სატრანსპორტო კვანძები და რელიეფის საბაზისო ფორმა. ვიზუალური blockout არ ნიშნავს, რომ ყველა შენობის ინტერიერი უკვე შექმნილია.

## არქიტექტურა

- **Source GIS:** OpenStreetMap vector data (Overpass), projected to EPSG:32638 (WGS 84 / UTM zone 38N).
- **Broad elevation surface:** the native acceptance workflow automatically downloads the public Copernicus GLO-30 tile covering Saburtalo and records its checksum. If GLO-30 Public is unavailable, it explicitly falls back to GLO-90 and records the coarser 90 m source resolution. Both are DSM products, not bare-earth terrain; buildings, infrastructure and vegetation can influence elevations. Final playable roadbeds and building pads require a survey-grade DTM or equivalent ground survey.
- **Unreal:** UE 5.8 World Partition map, 1 Unreal unit = 1 cm; local axes X=east, Y=north, Z=up.
- **Import:** editor-only Python script. Python is an authoring pipeline and is not used as runtime gameplay code.
- **Gameplay:** map geometry is presentation/physical-world foundation; ownership, jobs, traffic AI, NPC authority, property, economy and multiplayer state continue to remain server-authoritative.

## Data and quality rules

1. OSM road centerlines and building footprints are positioned from source coordinates, not from manually guessed screen positions.
2. Explicit OSM building height wins. building:levels is converted using the manifest fallback; otherwise a conservative estimated height is stored with height_source=estimated.
3. A greybox building is only an exterior massing proxy. It must not be used as evidence of an interior, legal floor count, structural state or property ownership.
4. Every gameplay-enterable building must have traversable data for every represented floor. High-value buildings receive authored interiors, stairs, lifts, doors, room functions and accessibility checks.
5. DEM GLO-30 is suitable for broad terrain form, not curb/doorstep precision. Road crowns, retaining walls, stairs, ramps and building pads need finer city survey data or hand-authored correction.
6. No Google/other commercial raster tiles are downloaded or baked into the world by this pipeline.
7. Imported OSM content must retain source IDs and the visible OpenStreetMap/ODbL attribution. OSM data is ODbL-1.0; review redistribution obligations before shipping a derived database.

## Local build steps

From the repository root on a workstation with Python 3.11+:

~~~powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r Tools\WorldBuild\requirements.txt
py Tools\WorldBuild\prepare_saburtalo_world.py --dem "D:\GIS\Copernicus\saburtalo_dem.tif" --elevation-model DSM
~~~

The first command downloads only the bounded vector features needed for the initial slice and stores a raw cache. Subsequent runs reuse the cache unless --refresh is passed. The processed GeoJSON contains original WGS84 geometry plus local metre coordinates relative to the manifest origin. When --dem is supplied, the pipeline samples **surface elevation** at each feature vertex and stores the profile for buildings, roads, parks and POIs. The model type is explicit in the data package: use DSM for Copernicus GLO-30, or pass --elevation-model DTM only when the supplied raster is a verified bare-earth DTM. These samples are visual placement estimates, not surveyed ground truth when the source is DSM. The same DEM must be used for heightmap preparation so the world geometry aligns with the Landscape. Without --dem, the importer uses a flat zero-height placeholder; do not treat it as terrain-aligned.

Before opening Unreal, validate the generated package:

~~~powershell
py Tools\WorldBuild\validate_world_package.py --package "RIDGE_GIS\Data\WorldBuild\generated\saburtalo_world.geojson"
~~~

The validator fails on malformed footprints, duplicate/missing OSM identities, unsupported categories, misaligned elevation samples, broken DSM/DTM labels, missing attribution, or a package that does not match the Saburtalo manifest. It reports warnings separately for DSM-only terrain, missing DEM samples, absent OSM snapshot timestamps and features extending beyond the AOI allowance. Continue to the Editor only when the report status is PASS or PASS_WITH_WARNINGS and review every warning.

For a manual terrain rebuild, the downloader selects the correct 1° Copernicus tile, checks that the full AOI is covered and that five interior probes contain valid elevation samples, then records the exact resolution, source URL and SHA-256. The native workflow runs:
py Tools\WorldBuild\download_saburtalo_dem.py --output RIDGE_GIS\Data\WorldBuild\raw\saburtalo_copernicus_dem.tif
py Tools\WorldBuild\prepare_saburtalo_world.py --refresh --dem RIDGE_GIS\Data\WorldBuild\raw\saburtalo_copernicus_dem.tif --elevation-model DSM
py Tools\WorldBuild\build_saburtalo_heightmap.py --dem RIDGE_GIS\Data\WorldBuild\raw\saburtalo_copernicus_dem.tif --surface-model-kind DSM
~~~

The report gives the height range, Landscape XY vertex bounds in metres relative to the manifest world origin, all four XY corners in centimetres, horizontal vertex spacing, actor Z and Z scale. Sampling uses a half-pixel-expanded raster envelope so the **centre of the first/last heightmap pixels coincides with the first/last Landscape vertex**; this avoids the half-pixel shift caused by treating N samples as N intervals. The report labels the PNG's first row as north and last row as south; verify UE 5.8 Landscape import row orientation before final placement. The importer uses OSM building massing as a proxy and must not infer legal building height or interior floor access from that proxy. Copernicus GLO-30 has roughly 30 m source spacing and is a DSM, so it includes above-ground structures and vegetation. A 2017 × 2017 output is a resampled import grid, not a 1 m terrain survey. The generated report includes the required adapted-data source notice and downstream-user disclaimer. For a verified DTM, set --surface-model-kind DTM. In UE Landscape Import, use the generated 2017 × 2017 16-bit PNG, apply the reported XY/Z scales and actor Z, and place the Landscape using `landscape_vertex_bounds_local_m` relative to the GIS world origin. A 30 m source DEM remains 30 m source information even when resampled for Landscape import.

## Unreal Editor import

1. Open RIDGE.uproject in Unreal Engine 5.8. PythonScriptPlugin is enabled in the project descriptor; restart the editor if prompted.
2. Run Content/Python/ridge_import_saburtalo.py from **Tools → Execute Python Script**.
3. After the C++ Game and Editor targets compile and the `RidgeWorldMeshActor` class is available, the importer creates/loads /Game/Maps/Saburtalo_Blockout/SB_Blockout_01 as a World Partition map. It builds 256 m tile-local procedural mesh chunks for building footprints/extrusions, façade windows and selected balconies, terrain-draped roads, sidewalks, rail, green/water polygons, trees and POI anchors. Before actor creation, every generated triangle is clipped against the actual 256 m World Partition grid (including vertical walls and railings); the importer rejects any chunk whose local XY vertices exceed its cell bounds. The QA report records source/output triangle counts, cross-cell splits, dropped degenerates and emitted tile count. It creates starter surface materials, a basic sky/sun/fog setup and a PlayerStart if none exists. Each import generation is tagged with a build ID: the new generation is staged and saved first, then actors from earlier generations are retired and the map is saved again. If geometry creation or the staging save fails, the previous imported world remains in place; if the final cleanup save fails, both tagged generations remain recoverable and the importer can reconcile them on a subsequent run.
4. Inspect the generated QA report at RIDGE_GIS/Data/QA/ridge_saburtalo_worldbuild_report.json.

The first pass is an editable procedural-mesh greybox with generated base materials and selected street/façade detail. DSM building pads are estimated from nearby road-surface samples (or a low-confidence height-subtraction fallback) so rooftop samples are not blindly treated as ground; these estimates are clearly tagged and are not survey truth. Building shells also receive a ground-floor doorway opening (mapped from an OSM entrance when available, otherwise explicitly counted as a generated proxy), per-floor interior floorplates and a U-shaped two-flight stair core with intermediate and top landings where the full geometry fits inside the actual polygon footprint. Incomplete floorplate or stair coverage is reported per building rather than represented as complete access. This is a traversable interior blockout, not a finished interior: room partitions, apartments, furniture, utilities, lifts, fire egress, door assets, accessible routes and verified real entrance locations still require dedicated authoring and QA. Terrain Landscape import remains a separate explicit Editor operation; use the exact report transform and the same raster used for GIS sampling. No successful UE 5.8 C++/UHT build, Editor import, NavMesh bake or runtime session is claimed until performed on the target Windows workstation. Mesh actor budgets and surface collision/navigation policy are validated by source/static tests only; actual cook time, actor counts and navigation-build cost must be measured in the target Editor.

## Art direction and player experience

The target is not a generic glass-city asset pack. Saburtalo must retain its real urban rhythm: Soviet residential slabs and courtyards, newer towers, campuses and clinics, broad avenue corridors, dense local services, stepped terrain and recognizable hillside connections. At street level, the importer already adds initial curbside/sidewalk surfaces, mapped trees, bus-stop shelters and benches, windows, selected balconies, streetlights, building entry canopies and POI anchors. Later art passes still need exact Georgian signage, address plaques, roof equipment, utility infrastructure, manholes, bins, traffic signs, parking bays, night-light fixtures, material wear, rain response and authored civic landmarks.

LOD policy:
- 0–150 m: authored façade, entrance, collision and interior detail where gameplay requires it.
- 150–600 m: simplified façade and collision, with façade atlases/instancing.
- 600 m+: HLOD silhouette, terrain/road coherence, no expensive small props.

For the 500-player target, do not replicate static street/building geometry per player. World Partition and HLOD handle static world streaming; server-authoritative gameplay actors and dynamic NPC/vehicle populations use separate relevance and replication budgets.

## Current limits and acceptance gates

- GIS fetch and projection can be validated locally with the generated report.
- A real Copernicus DEM/DTM GeoTIFF has not been included in Git; it must be supplied to both GIS elevation sampling and the terrain step. Copernicus GLO-30 is DSM; for accurate ground placement, supply a bare-earth DTM and declare DTM explicitly.
- The procedural importer, geometry helpers and C++ actor source have passed syntax/static checks and Python geometry regression tests only. Stair placement is conservatively checked against concave footprints; small/incompatible buildings are explicitly counted as lacking generated stairs instead of receiving out-of-footprint geometry. UE 5.8 UBT/UHT compilation, Editor execution, Landscape import, materials, NavMesh, collision, lighting, two-client PIE and Dedicated Server have not been run by this pipeline session.
- Before calling the map playable: run UE 5.8 Game + Editor + Server build, inspect terrain alignment, build NavMesh, test vehicle/pedestrian routes, verify accessible floors, then perform two-client PIE and streaming/performance profiling.

## Attribution

Vector base data: © OpenStreetMap contributors, available under the Open Database License (ODbL) 1.0 — https://www.openstreetmap.org/copyright.

Terrain data: Copernicus DEM GLO-30. For adapted GLO-30 data, include the report's "produced using Copernicus WorldDEM-30 ..." notice and the subsequent-user disclaimer. A DTM from another provider must retain that provider's own attribution and licence. Review the relevant terms before release.


## World Partition HLOD — distant city representation

The editor importer creates/updates /Game/WorldPartition/HLODLayers/HLOD_Saburtalo_Simplified after GIS package validation and before map mutation. The layer uses MeshSimplify, a 512 m HLOD cell and a 768 m loading range. Its far proxies are configured without collision, distance-field generation or ray tracing; gameplay collision remains on the source actors.

Exterior surfaces (building_shell, roads, bridges, bridge piers, sidewalks, rail, green surfaces, water and mapped tree geometry) are marked as HLOD source components and assigned to the layer. Interior floorplates/stairs and small detail surfaces are excluded so distant building proxies remain exterior massing rather than carrying interior gameplay geometry. The HLOD batching policy is None.

**Known native compatibility gate:** the current `ARidgeWorldMeshActor` owns a `UProceduralMeshComponent`; it does not currently emit a `UStaticMeshComponent` for each generated batch. Epic's standard World Partition HLOD guidance lists a visible, non-movable Static Mesh Component as a requirement for generated proxy sources. Therefore, setting the HLOD Layer and auto-LOD flags is only source-intent wiring; it is **not proof** that the stock Mesh Simplify builder will consume these procedural components. Before accepting HLOD, either bake the generated exterior batches to persistent static-mesh assets/components or implement a compatible custom HLOD builder, then prove that real proxy assets were generated and inspect them in the Editor/PIE. Reference: [Epic — World Partition HLOD](https://dev.epicgames.com/documentation/unreal-engine/world-partition-hierarchical-level-of-detail-in-unreal-engine).

The UE 5.8 C++ API reinforces why this remains a native gate: Epic documents that the base `UHLODBuilder::ComputeHLODHash` implementation can hash only static-mesh components. A custom builder can override the build/hash path for its own supported component types, but the existing RIDGE importer does not yet supply that implementation. The Mesh Simplify builder's actual handling of RIDGE's `UProceduralMeshComponent` must therefore be verified on the target UE 5.8 installation before enabling the HLOD workflow. References: [Epic — UHLODBuilder::ComputeHLODHash (UE 5.8)](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Engine/UHLODBuilder/ComputeHLODHash?application_version=5.8), [Epic — UHLODBuilder (UE 5.8)](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Engine/UHLODBuilder?application_version=5.8).

After running the importer and saving the map, run the two-stage commandlet from a Windows PowerShell session with UE 5.8 installed:

~~~powershell
.\Tools\WorldBuild\Build-SaburtaloHLODs.ps1 -EngineRoot "C:\Program Files\Epic Games\UE_5.8"
~~~

The RIDGE project descriptor explicitly enables the WorldPartitionHLODUtilities plugin for the Editor target only; it is not added as a runtime Game/Server dependency. The script verifies Unreal Engine 5.8 from Engine/Build/Build.version and checks that both the saved SB_Blockout_01.umap and HLOD Layer asset exist before launching. It first runs -SetupHLODs, then -BuildHLODs, stores separate logs in Saved/Logs/RIDGE_HLOD, and stops on any non-zero exit code. Do not run it until the importer has created the HLOD Layer asset and the world map has been saved.

HLOD readiness is split into separate gates:
1. Source assignment — the importer sets the actor/component flags and HLOD Layer asset reference.
2. Proxy generation — the UE 5.8 commandlet must complete both stages.
3. Visual/runtime QA — inspect HLOD proxies for missing materials, silhouette gaps, broken bridges/roads and pop-in; then test streaming transitions in PIE and a packaged build.

The automated GitHub checks validate source wiring and the commandlet runner only. They do not generate HLOD proxy assets, verify the HLOD builder's support for the generated ProceduralMesh components, measure draw calls, or confirm streaming transitions. Keep the WorldBuild PR in Draft until these UE 5.8 checks pass.

## GIS artifact-ის დამოუკიდებელი შემოწმება და import extent — 2026-12-02

GIS workflow run 46845526749-ის არტეფაქტი ცალკე ჩამოიტვირთა და შემოწმდა:
- არტეფაქტის ZIP SHA-256 ემთხვევა GitHub-ის გამოქვეყნებულ digest-ს: f7418c269541eff9ffee8ff18f80eb9063e02ce4eb5011aed1d8cd14b8793a27.
- ZIP-ის შიგნით არსებული ოთხი მონაცემთა/QA ფაილის SHA-256 ყველა ემთხვევა საკუთარ reproducibility manifest-ს.
- GeoJSON: **45,808 features**, **45,808 უნიკალური OSM identity**, **240,339 local geometry vertices**.
- დამოუკიდებელი package validator: **PASS_WITH_WARNINGS**, **0 errors**. ერთადერთი ვალიდატორის გაფრთხილება: elevation sample-ები არ არის.
- კატეგორიები: 15,035 შენობა; 14,746 გზა; 12,967 POI; 1,943 green area; 803 ხე; 224 rail; 73 waterway; 17 water polygon.
- შენობების height წყარო: 82 პირდაპირი OSM height, 4,792 level-based estimate, 10,161 generic estimate. გზების width: 159 explicit OSM width, 1,635 lane-based estimate, 12,952 highway-class estimate.
- 1,807 mapped entrance node-იდან 1,669 შენობას მიება, 138 unmatched დარჩა.

### AOI extent-ის აღმოჩენა

Manifest-ის AOI EPSG:32638-ზე დაახლოებით X **−2,753.1…+2,751.0 მ**, Y **−2,782.7…+2,783.7 მ** ადგილობრივ ფარგლებშია. მიღებული OSM geometries კი X **−8,937.5…+9,134.7 მ**, Y **−5,317.8…+6,602.8 მ**-მდე ვრცელდება. ეს გამოწვეულია Overpass-ის მიერ AOI-ს გადამკვეთი OSM way-ების სრული გეომეტრიის დაბრუნებით; მათ შორის არის რამდენიმე კილომეტრიანი road/rail/waterway.

Feature-centre-ის შეფასებით:
- 484 tile-იანი 256 მ AOI grid;
- 534 occupied feature-centroid tile;
- მათგან 57 tile key AOI grid-ის გარეთ;
- 294 feature center AOI-ს გარეთ;
- 5,671/240,339 geometry vertex (2.36%) AOI-ს გარეთ;
- 16 feature-ს 2 კმ-ზე მეტი bounding-box span აქვს.

ეს რიცხვები **არ არის** importer-ის რეალური triangle-tile count; ისინი წყაროს გეომეტრიის წინასწარი სივრცითი შეფასებაა. Importer 256 მ უჯრედებში სამკუთხედებს ჭრის, მაგრამ წყაროს ხაზებს authoring AOI-ს საზღვარზე არ ჭრის. შესაბამისად რუკის რეალური bounds შეიძლება 5.5 კმ AOI-ზე მეტი იყოს. საბოლოო World Partition streaming/performance QA-მ ეს გარე კორიდორები ცალკე უნდა შეაფასოს. შემდეგი სწორი გაუმჯობესებაა AOI+buffer clipping policy-ის განხილვა, ისე რომ გზების უწყვეტობა და მნიშვნელოვანი სატრანსპორტო კავშირები არ დაიკარგოს.

### Import extent preflight-ის ავტომატიზაცია

დაემატა Tools/WorldBuild/analyze_saburtalo_import_extent.py. ის ქმნის ridge_saburtalo_import_extent_preflight.json-ს, რომელშიც ინახება local bounds, AOI spillover, feature centroid tiles, გრძელი crossing features, height/width წყაროები და warnings. GIS build workflow და Windows UE 5.8 acceptance workflow ამ ანგარიშს აწარმოებენ/ატვირთავენ. REVIEW_REQUIRED არ ნიშნავს GIS package validation failure-ს; ის აღნიშნავს გეოგრაფიულ გადახრას, რომელიც map/streaming acceptance-მდე უნდა გადაიხედოს.

**Terrain status კვლავ NOT_READY:** 0 elevation-sampled feature, ამიტომ მიმდინარე package ქმნის flat-Z greybox-ს და Landscape import ვერ ჩაითვლება შესრულებულად.


## Buffered world clipping — 2026-12-04

The manifest now defines a **512 m projected context buffer** around the Saburtalo authoring rectangle. The GIS package builder projects all four AOI corners to EPSG:32638 relative to the declared world origin and stores the resulting world_clip_bounds_local_m rectangle plus world_clip_buffer_m in package metadata.

The source GeoJSON keeps complete OSM way geometry and original OSM identities for attribution and later analysis. During Unreal import, each generated 3D triangle is clipped to the buffered rectangle before it is split into the 256 m World Partition cells. New cut-edge vertices receive linearly interpolated Z values. This also applies to vertical walls, bridge railings and other 3D surfaces; fully outside triangles are discarded. The import QA report records input/output/clipped/dropped triangle counts and the final clip bounds.

The buffer is a world-authoring boundary, not a claim that every road continues beyond it or that the adjoining world is playable. Check the resulting edge for interrupted arterial roads, rail and waterways. The buffer can be widened in the manifest when an adjoining district or transport corridor is explicitly brought into scope.

The UE 5.8 acceptance workflow rebuilds the derived GeoJSON from the retained OSM cache before validation, so older GIS artifacts receive the current clip metadata without fetching another Overpass snapshot.

**Next native acceptance order:** UE 5.8 Game/Editor/Server UBT/UHT → transactional Editor import into SB_Blockout_01 → verify resulting mesh bounds against the clip rectangle → import the matching DTM/DSM Landscape → validate collision and NavMesh → run HLOD setup/build → inspect World Partition streaming transitions and boundary continuity in PIE.

**Verification boundary:** Python tests and static checks cover the clipping mathematics, height interpolation, bounds validation and importer wiring. UE 5.8 Game/Editor/Server UBT/UHT, native import, Landscape, collision, NavMesh, HLOD proxy generation and visual streaming still require the isolated Windows UE 5.8 runner and Editor acceptance. No native gate is passed until machine-generated evidence is attached.


## End-to-end source preparation — 2026-12-07

The UE 5.8 native acceptance workflow now builds its own GIS and elevation inputs and no longer requires an operator-supplied GIS workflow run ID:

1. Try the Copernicus GLO-30 Public tile for the Saburtalo 1° cell, then fall back to GLO-90 if the tile is unpublished or fails coverage validation. On 2026-12-27, the expected GLO-30 tile key `Copernicus_DSM_COG_10_N41_00_E044_00_DEM` was absent from the current public `tileList.txt`; the observed HTTP 404 is therefore consistent with unpublished public coverage, not evidence of a malformed download URL. The workflow records the selected product, exact source resolution and SHA-256 in its sidecar manifest.
2. Validate the GeoTIFF CRS, dimensions, complete projected AOI coverage and five valid elevation probes (the four inset AOI corners and centre). A tile with incomplete bounds or nodata probes is rejected before GIS sampling.
3. Fetch OSM geometry with Overpass. When the public Overpass mirrors fail, fall back to the official OSM API in a 4×4 grid of bounded bbox requests. Merge duplicate nodes/ways by OSM identity and highest version, then reconstruct ways only when all referenced node coordinates are present. Incomplete ways are counted and excluded. Relation-only multipolygon assembly remains a known gap in this fallback. Tagged OSM nodes are classified as point features (POI/tree), never as road/rail/waterway LineStrings.
4. Build the GeoJSON from that OSM snapshot while sampling the same Copernicus raster onto feature vertices as DSM, then validate the package and import extent.
5. Build a 2017 × 2017 16-bit heightmap over the same projected AOI plus the configured 512 m context buffer. Its report records source resolution, coverage, vertical range and Landscape transform. The output grid is resampled; it does not create finer source terrain information.
6. Build Game, Editor and Dedicated Server targets on the isolated UE 5.8 Windows runner, import the Saburtalo procedural greybox into `SB_Blockout_01`, and optionally build HLOD proxies. The run archives OSM, DSM, GeoJSON, heightmap, SHA-256 provenance, UBT/UHT logs and Editor import evidence.

**Landscape actor status:** generating the 16-bit heightmap is not the same as creating/importing a UE Landscape actor. The native acceptance report therefore keeps `HEIGHTMAP_READY_LANDSCAPE_IMPORT_NOT_RUN` explicit. Landscape actor import, row orientation, XY/Z transform, collision, NavMesh bake, PIE streaming and live networking require separate UE Editor acceptance evidence.

**Data source:** Copernicus DEM GLO-30 Public and GLO-90 are hosted as public AWS S3 datasets. GLO-30 Public availability is limited by unpublished country tiles; both products use a 1° tile index with `10` for GLO-30 and `30` for GLO-90 in the filename convention. `【turn474911search0】【turn474911search2】` The source is a Digital Surface Model rather than a bare-earth DTM. `【turn474911search8】`

**OSM source:** the official map API accepts a `bbox=left,bottom,right,top` request and includes referenced nodes for ways crossing the box, which enables reconstruction of complete way geometry in the fallback path. `【turn163114search0】` Public Overpass mirrors can return 502/504 during high load, which is why the new fallback is used. `【turn163114search3】`

## Terrain import preflight — 2026-12-07

Before the GIS workflow uploads its artifact, `Tools/WorldBuild/validate_saburtalo_terrain.py` validates the generated Landscape source package:

- PNG must be a 16-bit unsigned grayscale heightmap with the exact 2017×2017 dimensions, full unsigned range and complete sample coverage.
- Heightmap report bounds are recalculated from the manifest AOI + 512 m buffer and checked against the local GIS world origin.
- X/Y scale, Z scale and Landscape actor Z are recalculated from vertex bounds and elevation range; pixel-centre alignment, N vertices/N−1 intervals and north/south row metadata are required.
- The DSM/DTM label, Copernicus product, source resolution, vertical datum, attribution and disclaimer must agree across the DEM sidecar, heightmap report and GeoJSON package.
- The preflight computes SHA-256 from the actual GeoTIFF bytes and compares it to the sidecar, heightmap report and GeoJSON provenance. A mismatched raster is rejected.

This is an import-source contract, not evidence that a Landscape actor has been created. The native UE 5.8 Editor must still import the PNG, verify row orientation/transform against the roads and procedural mesh, then save and visually inspect the actor before the Landscape gate can pass.


## Buffered-edge route continuity diagnostics — 2026-12-07

`Tools/WorldBuild/analyze_saburtalo_import_extent.py` now also identifies road, rail and waterway source ways whose segments intersect the configured AOI+512 m world-clip rectangle. It uses a Liang–Barsky segment/rectangle intersection test and reports:
- unique OSM identity and category for each transport way touching/crossing the buffered boundary;
- which of the west/east/south/north edges it intersects;
- per-edge and per-category counts;
- source vertices outside the clip bounds for that feature.

These are **source geometry candidates for visual continuity review**, not proof that the generated clipped mesh is disconnected. The UE importer clips generated triangles to the same rectangle with interpolated Z before 256 m World Partition tile splitting. A real acceptance still requires inspecting the clipped road/rail/waterway endpoints in UE 5.8 PIE and checking whether adjacent playable world sectors are intended to connect. The preflight never treats a line that is wholly outside the buffer as an edge connection.

## 2026-12-27 — verified elevation availability and Editor boundary

- The current public Copernicus GLO-30 tile index does not list `Copernicus_DSM_COG_10_N41_00_E044_00_DEM` for Saburtalo. The working source is therefore **GLO-90 / WorldDEM-90 DSM at 90 m nominal spacing**. Do not repeatedly treat a GLO-30 HTTP 404 as a downloader defect unless the public tile index changes. Public index: https://copernicus-dem-30m.s3.amazonaws.com/tileList.txt.
- The GLO-90 heightmap remains a broad surface model. Resampling it to 2017×2017 does not create 30 m or survey-grade detail. Final roads, stairs, ramps, retaining walls and building pads still need a verified bare-earth DTM or surveyed correction.
- The UE 5.8 C++ Editor API documents `FLandscapeImportHelper` in the LandscapeEditor module (https://dev.epicgames.com/documentation/unreal-engine/API/Editor/LandscapeEditor/FLandscapeImportHelper?application_version=5.8). A scripted Landscape actor creation/import path is not currently validated in this project. Keep the first actor creation in **Landscape Mode → Manage → Import from File**, then use automation for subsequent checks only after a real actor exists. Do not mark the Landscape gate PASS from the generated PNG or the source preflight.
- HLOD sources remain `UProceduralMeshComponent`. Epic documents the stock HLOD hash path for static-mesh components; the current importer therefore keeps native HLOD building opt-in until a static-mesh bake or custom builder is implemented and proven in UE 5.8.
