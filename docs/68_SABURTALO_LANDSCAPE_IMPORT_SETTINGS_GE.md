# RIDGE — Saburtalo Landscape import settings (UE 5.8)

**Source:** latest verified GIS + DSM artifact, GitHub Actions run 52066437052 (2026-12-27), artifact ID `17958362427`.  
**Target map:** `/Game/Maps/Saburtalo_Blockout/SB_Blockout_01`  
**Heightmap:** `RIDGE_GIS/Data/WorldBuild/generated/saburtalo_height_2017.png`  
**Source raster:** `RIDGE_GIS/Data/WorldBuild/raw/saburtalo_copernicus_dem.tif`

This is an Editor import card based on the machine-generated heightmap report. It does not claim a Landscape actor already exists or has been imported.

## 1. Verified source data

| Property | Value |
|---|---:|
| Heightmap size | 2017 × 2017 vertices |
| PNG format | 16-bit unsigned grayscale |
| Source | Copernicus GLO-90 / WorldDEM-90 |
| Surface model | DSM (not bare-earth DTM) |
| Nominal source spacing | 90 m |
| Vertical datum | EGM2008 (EPSG:3855) |
| Source elevation min / max | 389.500 m / 800.009 m |
| Elevation range | 410.508 m |
| Heightmap sample coverage | 100% |
| World-context buffer | 512 m |
| Clip rectangle | Projected AOI + 512 m on each side |

The heightmap is a resampled 2017×2017 import grid. It does not turn a 90 m source DSM into 3.2 m survey data. Buildings, vegetation and infrastructure may affect this DSM.

## 2. Landscape Mode settings

In Unreal Editor 5.8, open the target map and switch to **Landscape Mode → Manage → Import from File**. Select the exact 16-bit PNG above. The Epic Landscape workflow supports importing a previously created heightmap from file; import dimensions are read from the image and scale/section/component settings determine the Landscape layout. Refer to the Epic UE 5.8 Creating Landscapes documentation and its Landscape Import panel.

Epic's Landscape Technical Guide lists this as the component-efficient 2017 × 2017 layout:

| Editor field | Recommended starting value |
|---|---:|
| Section Size | 63 × 63 Quads |
| Sections per Component | 2 × 2 |
| Number of Components | 16 × 16 |
| Overall Resolution | 2017 × 2017 |
| Enable Edit Layers | Enabled |
| Import from File | Exact `saburtalo_height_2017.png` |
| Landscape actor label | `SB_Landscape_01` |

The arithmetic is exact: 16 components × 2 sections × 63 quads = 2016 intervals = 2017 vertices per axis. Each component spans about 408.011 m in X and 411.902 m in Y at the reported scale. Epic's guide lists 256 total components for this heightmap size and section layout. See [Epic — Landscape Technical Guide](https://dev.epicgames.com/documentation/unreal-engine/landscape-technical-guide-in-unreal-engine).

**RIDGE streaming check:** the current manifest keeps procedural world geometry in 256 m authoring tiles, while the HLOD layer uses a 512 m cell. A 2 × 2 Landscape component is larger than one 256 m tile. During the native Editor pass, inspect Landscape streaming-proxy placement, World Partition grid behaviour, memory and build time before accepting this layout.

Keep this alternative available for an A/B comparison if the 2 × 2 layout streams poorly against the current World Partition setup:

| Alternative Editor field | Value |
|---|---:|
| Section Size | 63 × 63 Quads |
| Sections per Component | 1 × 1 |
| Number of Components | 32 × 32 |
| Component span | about 204.005 m × 205.951 m |

The 1 × 1 layout creates four times as many components (1024 rather than 256), but each component is smaller than the current 256 m authoring tile. Do not choose between the layouts from static documentation alone: record Editor import time, Landscape component count, memory, streaming-proxy layout and PIE traversal results.

## 3. Transform — use the exact report values

Set the Landscape transform from `saburtalo_height_2017.json`:

| Transform | Value |
|---|---:|
| Location X | **−326514.900 cm** |
| Location Y | **−329468.200 cm** |
| Location Z | **59475.467 cm** |
| Rotation X / Y / Z | **0° / 0° / 0°** |
| Scale X | **323.8181 cm** |
| Scale Y | **326.9063 cm** |
| Scale Z | **80.1774** |

Location X/Y are the southwest (minimum X/Y) Landscape vertex bounds relative to the manifest's GIS world origin. The report's `landscape_corner_coordinates_local_cm` and `landscape_vertex_bounds_local_m` are the placement authority if the heightmap is regenerated.

The 16-bit height encoding is centered on 32768. The reported Z scale and actor Z preserve the original elevation range of 389.500–800.009 m.

## 4. Orientation and visual acceptance

The heightmap metadata states:
- first PNG row = **north**;
- last PNG row = **south**;
- pixel centres match Landscape vertices;
- sample grid uses N vertices and N−1 intervals.

Do not assume that the Editor's **Flip Y Axis** option should be enabled. Import with the default orientation, compare at least three known north/south/east/west GIS anchors, road centre-lines and slope breaks, then change Flip Y only if the visible terrain is inverted. Save the map only after this orientation check passes.

## 5. Required native acceptance evidence

After the import, save the map and attach the following evidence to the native acceptance run:
1. Landscape actor exists with the expected 2017×2017 resolution; record whether the 16×16 (2×2 sections) baseline or the 32×32 (1×1 section) streaming alternative was selected.
2. Actor transform matches this card and the generated heightmap report.
3. North/south row orientation is confirmed against GIS coordinates.
4. Landscape bounds coincide with the GIS world clip bounds; no half-pixel XY shift is visible.
5. Road, rail and waterway mesh heights are visually inspected for major seams or DSM roof/vegetation artifacts.
6. Collision traces, pawn/vehicle traversal and NavMesh coverage pass in PIE.
7. World Partition streaming and HLOD transitions pass after the Landscape exists; HLOD acceptance must also confirm that the generated source component type is consumed by the selected builder.

**Do not mark Landscape, collision, NavMesh, HLOD, streaming or multiplayer as PASS from this import card alone.** The 15/15 terrain import preflight validates the source image, transforms and same-raster SHA-256; it does not create the actor or run the UE Editor.

## 6. Provenance

- GIS + DSM workflow run: https://github.com/maisuradzee/Ridge/actions/runs/52066437052
- Copernicus product: GLO-90 / WorldDEM-90 DSM, 90 m nominal resolution.
- Source GeoTIFF SHA-256: `e97ed35b1c879eb54a13810a6254a69d1b8969175db31fd16fdc29dc3c01a3f1`
- Terrain import preflight: `PASS`, 15 checks, 0 failures.
- Import extent preflight: `REVIEW_REQUIRED` (5,687 source vertices outside AOI; 1,744 outside buffered clip; 25 transport ways intersect/touch buffered edge); the separate report lists 25 transport ways touching/crossing the buffered world boundary and must be reviewed in UE.
