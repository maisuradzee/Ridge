# RIDGE — Saburtalo WorldBuild და gameplay სისტემების შესრულების სტატუსი

**სამიზნე:** Unreal Engine 5.8 · Saburtalo, Tbilisi · PC first · 500 საერთო CCU  
**სტატუსი:** GIS პაკეტი და source/static CI დადასტურებულია; native UE 5.8 build/import/Editor და runtime acceptance ჯერ არ გაშვებულა. მიმდინარე შეზღუდვები და მომდევნო gate-ები ქვემოთაა ჩამოთვლილი.  
**პოლიტიკა:** Dedicated Server არის gameplay state-ის ავტორიტეტი; PostgreSQL არის durable state-ის ავტორიტეტი; client მხოლოდ input/request-ს აგზავნის.

## ბოლო გადამოწმება — 2026-12-27

- Branch: `codex/ridge-saburtalo-worldbuild`; PR #4-ის მიმდინარე branch state-ის გადამოწმება შესრულებულია 2026-12-27.
- PR #4 კვლავ **Draft / open** მდგომარეობაშია; არ არის merge.
- GIS package build [run 52066437052](https://github.com/maisuradzee/Ridge/actions/runs/52066437052): **46,075 unique OSM features**; Copernicus **GLO-90 DSM, 90 m**; 2017 × 2017 16-bit heightmap, 100% coverage; terrain import preflight **15/15 PASS**; package validation **PASS_WITH_WARNINGS, 0 errors**. Downloaded artifact ID `17958362427`; all 10 manifest file hashes and sizes verified.
- Import extent preflight არის **REVIEW_REQUIRED**: 5,687 წყაროს vertex AOI-ს გარეთაა, 1,744 vertex buffered world clip-ის გარეთაა, ხოლო 25 road/rail/waterway way კვეთს ან ეხება buffered world clip-ის კიდეს. ეს უნდა გადაიხედოს UE-ში, სანამ საზღვრის საბოლოო continuity ჩაითვლება.
- ბოლო Push CI [run 52066674778](https://github.com/maisuradzee/Ridge/actions/runs/52066674778) წარმატებულია: **56/56 static checks PASS; 119/119 Python tests PASS**. Static report ცალკე აჩვენებს 3 review item-ს: HLOD source compatibility, Landscape-ის რეალური Editor import და component layout-ის performance comparison.
- ეს შედეგები არ უდრის Unreal Engine build-ს. UE 5.8 Game/Editor/Dedicated Server UBT/UHT, Editor import, Landscape actor, collision, NavMesh, HLOD proxy generation, World Partition PIE და Dedicated Server runtime ამ commit-ზე ჯერ არ არის დადასტურებული.
- HLOD-ის დამატებითი ცნობილი საკითხი: გენერირებული წყაროები ამჟამად `UProceduralMeshComponent`-ია; standard Mesh Simplify source eligibility მოითხოვს native Editor-ში დადასტურებას ან static-mesh bake/custom builder-ს.
- Landscape heightmap მზადაა, მაგრამ actor ჯერ არ შექმნილა. Import settings-ში Epic-ის 2×2-sections/16×16-components ვარიანტი და 1×1/32×32 streaming ალტერნატივა უნდა A/B შემოწმდეს 256 m World Partition setup-ის მიმართ.

**შემდეგ ეტაპზე გადასვლის წინ აუცილებელი პირობა:** isolated Windows runner/workstation-ზე უნდა მივიღოთ UE 5.8 native build/import report, Landscape-ის რეალური import-ისა და orientation/transform-ის მტკიცებულება, collision/NavMesh/streaming smoke და HLOD-ის რეალური source/proxy validation. ამ ეტაპზე არცერთი მათგანი PASS-ად არ ჩაითვლება მხოლოდ Python/static CI-ის საფუძველზე.

## შესრულების რიგი

### A. GIS პაკეტი → UE 5.8 native build → Saburtalo import

| სამუშაო | კოდი/საფუძველი | დასრულების მტკიცებულება |
|---|---|---|
| Saburtalo GIS | OSM/Overpass ingest, EPSG:32638, attribution, DEM/DTM metadata, strict GeoJSON validator | generated package QA PASS |
| UE 5.8 targets | Game/Editor/Server target files და manual Windows build workflow | UBT + UHT სამი target-ისთვის |
| Saburtalo import | 256m World Partition mesh clipping, staged import, QA report, PlayerStart fallback | Editor-ის მიერ შენახული map და import report |

**მიმდინარე საზღვარი:** GIS პაკეტის უახლესი snapshot გენერირებულია და ხელმისაწვდომია GitHub Actions artifact-ში (run 52066437052, artifact ID `17958362427`); წყარო ფაილები branch-ში commit-ებული არ არის. დადასტურებული raster არის GLO-90 DSM და არა bare-earth DTM. Native UE 5.8 toolchain/Editor acceptance-ის შედეგი ჯერ არ არსებობს; შესაბამისად native build/import PASS-ად არ ფიქსირდება.

### B. Landscape → Collision/NavMesh → HLOD → World Partition streaming

| სამუშაო | არსებული საფუძველი | აუცილებელი runtime შემოწმება |
|---|---|---|
| Landscape | 16-bit heightmap tool; N vertices = N−1 intervals alignment; DSM/DTM metadata | UE Landscape import row-orientation, XY/Z transform და road/building alignment |
| Collision | Procedural mesh actor-ის surface-level collision policy | pawn/vehicle traces, edge seams, bridge/road collision და physics |
| NavMesh | navigation-affecting surfaces ცალკე არის განსაზღვრული | Recast bake, pedestrian route coverage, inaccessible cells და runtime rebuild |
| HLOD | simplified HLOD layer, source assignment და UE commandlet runner | რეალურად შექმნილი proxy assets, material/bridge continuity, draw calls |
| Streaming | 256m cell/tile authoring plan | PIE/packaged build traversal, load/unload transitions, memory/CPU spikes და HLOD swap |

HLOD source assignment ან static runner test არ ნიშნავს, რომ UE-მ proxy-ები შექმნა. ამ gate-ს მხოლოდ UE 5.8 commandlet log + generated HLOD assets + streaming ვიზუალური QA ხურავს.

### C. ქალაქის ვიზუალური ოპტიმიზაცია

პრიორიტეტი:
1. Static geometry batching და HLOD-ის რეალური proxy generation.
2. განმეორებადი ფანჯრები, ქუჩის ავეჯი, ხეები და ნიშნები — instancing/ISM-HISM; per-prop Actor-ების რაოდენობის შემცირება.
3. Material instance-ები და texture atlases facade-ისთვის.
4. 0–150m მაღალი დეტალი; 150–600m გამარტივებული ფასადი; 600m+ HLOD silhouette.
5. Dynamic lights, shadows, reflection და foliage density-ის budget-ები; profiling Windows Development build-ზე.
6. Collision simplification — gameplay-critical surfaces only; distant HLOD collision გამორთული.

## Gameplay-ის საერთო საფუძველი

### Player და Interaction

ამ commit-ში ემატება:
- URidgeInteractableInterface — საერთო BlueprintNativeEvent contract.
- ARidgeInteractableActor — replicated availability, query-only interaction bounds და server-only ReceiveInteraction.
- URidgeInteractionComponent — კლიენტზე target selection, Dedicated Server-ზე range + line-of-sight + permission re-check, cooldown.
- ARidgeCharacter-ის Interact input — კომპონენტს უკავშირდება.

ეს არის interaction dispatch foundation. კონკრეტული Blueprint child/actor-ები — door, job board, NPC, property entrance, vehicle door, shop — დამატებით უნდა შეიქმნას და backend domain action-ებს დაუკავშირდეს.

### Player persistence და multiplayer

არსებული Stage 5 საფუძველი მოიცავს:
- ARidgeCharacter movement replication-ს, server-owned sprint state/stamina-ს;
- ARidgePlayerState public ID replication-ს და verified backend identity-ს server-only შენახვას;
- ARidgeGameMode Dedicated Server registration/heartbeat-ს და PreLoginAsync join-ticket enforcement-ს;
- OIDC session gateway, one-time join ticket, per-instance server credentials;
- PostgreSQL shard/session registry და backend session lease lifecycle.

დასამტკიცებელია: UE 5.8 UBT/UHT, Dedicated Server, ორი-client PIE, reconnect, network encryption და cross-shard transfer. 500 API virtual-user smoke არ არის 500 Unreal connection.

## Domain gameplay — რას ვთვლით რეალურ იმპლემენტაციად

| სისტემა | ამჟამინდელი საფუძველი | შემდეგი runtime/backend მიწოდება |
|---|---|---|
| Economy | PostgreSQL double-entry ledger, wallet/job reward, idempotency; BotLab transfer/rollback model | server-validated purchase/trade endpoints, debit/credit transaction, audit, anti-replay |
| Jobs | delivery job accept/checkpoint/complete backend path; reward proof + transaction | job boards, templates, NPC assignment, cancellation/failure, broader job families |
| Property | BotLab-only ownership/tenant/access/lock scenarios | persisted property registry, purchase/rent/tenant/access transactions, server proximity |
| Vehicles | BotLab-only ownership/seat/enter/exit invariants | persisted garage/ownership, spawn registry, server physics/seat/driver authority, traffic |
| Inventory/crafting | BotLab-only capacity/transfer/consume/craft tests | persisted item stacks, weight/capacity, recipes/stations, trade transaction |
| NPC/AI | BotLab synthetic behavior/action catalog | UE AIController/Behavior Tree/EQS, perception, schedules, server AI budgets, persistence |
| Public transport | BotLab boarding/capacity contracts; OSM stops in GIS | route/timetable/schedule actors, tickets, seat/capacity authority |
| Business/economy world | BotLab covers wallet and service interactions; no full live ownership simulation | business ownership, stock, tax, payroll, supply, treasury and audit |
| Utilities/law/municipal | BotLab contract models; no full UE live simulation | network/service state, bills, taxation, public budget, permits, fines and appeals |

BotLab InteractionContractLab არის იზოლირებული synthetic QA world; ის არ უკავშირდება production DB-ს და არ ითვლება live property, vehicle ან economy implementation-ად.

## Acceptance gates — no false green

1. GIS-ready: package validator PASS ან reviewed PASS_WITH_WARNINGS; ODbL/DEM attribution თანდართულია.
2. Native-build-ready: UE 5.8 Game + Editor + Dedicated Server UBT/UHT PASS; per-target logs და JSON report შენახულია.
3. World-import-ready: Editor importer დასრულდა, map შეინახა, no out-of-tile geometry, PlayerStart და QA report ვალიდურია.
4. Terrain-ready: Landscape transform და raster row orientation ვიზუალურად დადასტურებულია.
5. Physics-ready: collision traces/vehicle routes/bridge seams და NavMesh coverage გაიარა.
6. HLOD-ready: SetupHLODs + BuildHLODs დასრულდა და proxy assets შეიქმნა; შემდეგ PIE/packaged transition QA.
7. Gameplay-ready: Player interaction server checks-ს გადის; unauthorized/out-of-range/replay requests უარყოფილია; durable changes transactionally ინახება.
8. Multiplayer-ready: two-client Dedicated Server smoke, reconnect, packet-loss scenarios; 25→50→100 measured per shard.
9. 500-CCU-ready: shard fleet-ზე 500 რეალური UE connection, soak/failover/transfer, CPU/RAM/tick/bandwidth profiling და zero duplicate durable rewards.

## ამ ცვლილების შემოწმება

GitHub Actions ამოწმებს Python GIS tests-ს და C++ interaction source contracts-ს. ეს CI არ ასრულებს Unreal Header Tool-ს, UBT-ს, Editor-ს, Landscape/HLOD/NavMesh bake-ს ან live network runtime-ს. RidgeInteractableActor-ის Blueprint events არის extension points და არა დასრულებული economy/property/vehicle backends.


## CI მტკიცებულება — 2026-12-02

Branch head-ის source/GIS preflight დასრულდა წარმატებით:
- Workflow: https://github.com/maisuradzee/Ridge/actions/runs/46837934546
- WorldBuild static validator: **51/51 PASS**
- WorldBuild Python test suite: **67/67 PASS**
- Interaction foundation-ის ახალი source-contract ტესტები: **6/6 PASS**
- JSON/project descriptor validation და Python/editor scripts syntax: PASS

ეს CI ადასტურებს Python/GIS tooling-ს, project metadata-ს და C++ interaction source contracts-ს. ის არ უშვებს UnrealBuildTool/UHT-ს და არ ასრულებს Editor import-ს, Landscape/HLOD/NavMesh bake-ს, PIE-ს ან Dedicated Server runtime-ს. შესაბამისად native/runtime gates ღიად რჩება.


## GIS-ის ავტომატური აგება — GitHub Actions

Workflow: `.github/workflows/ridge-saburtalo-gis-build.yml`

- PR #4-ის განახლებაზე GitHub runner იღებს ახალ Overpass snapshot-ს `--refresh` რეჟიმით.
- ამუშავებს მონაცემებს manifest-ის EPSG:32638 CRS-ით და ქმნის `saburtalo_world.geojson` პაკეტს.
- დამოუკიდებელი validator ამოწმებს GeoJSON geometry/coordinates, OSM identity, category contracts, elevation metadata და ODbL attribution-ს.
- არტეფაქტში ინახება raw Overpass JSON, დამუშავებული GeoJSON, preparation/validation ანგარიშები და SHA-256 manifest.
- workflow-ის შედეგი ავტომატურად აისახება PR-ის კომენტარში; ეს თავიდან გვაცილებს CI result-ის მხოლოდ source სტატიკურ PASS-ად არასწორად აღქმას.

### სიმაღლის წყაროს სწორი მონიშვნა

ამ ავტომატურ ნაბიჯში DEM/DTM GeoTIFF არ არის ჩაშენებული. ამიტომ GIS package ინარჩუნებს `surface_model_kind=not_available`-ს და QA გამოსცემს შესაბამის გაფრთხილებას. UE importer ამ მონაცემით ქმნის flat placeholder-ს; იგი Landscape-ready ან terrain-aligned რუკად არ ჩაითვლება.

Copernicus GLO-30 არის დაახლოებით 30m Digital Surface Model (DSM), რომელშიც შენობები/მცენარეულობაც შეიძლება აისახოს. თუ მისი გამოყენება გახდება შესაძლებელი, ორივე GIS preparation და heightmap build უნდა გაუშვა `DSM` label-ით. Bare-earth DTM-ის ნაცვლად მისი მითითება დაუშვებელია. საბოლოო გზების, building pads, stairs და retaining walls-ისთვის უპირატესობა ენიჭება შემოწმებულ DTM-ს ან city survey-ს.

### Windows UE 5.8 runner

რეალური native compile-ისთვის გამოიყენება იზოლირებული, შეზღუდული Windows VM runner `ridge-ue58` label-ით, UE 5.8, Visual Studio C++ x64 toolchain და machine-level `RIDGE_UE_ROOT`-ით. RIDGE repository საჯაროა; მუდმივი personal workstation runner-ად არ გამოიყენო. გამოიყენე disposable/isolated build VM და არ დაამატო production secrets. Build script Game + Editor + Dedicated Server UBT/UHT targets-ს აგებს, მაგრამ Editor import, Landscape, HLOD, NavMesh და runtime ტესტები ცალკე რჩება.

### GIS workflow acceptance

- [ ] Overpass response contains supported OSM elements and timestamp
- [ ] GeoJSON package validator = PASS or reviewed PASS_WITH_WARNINGS
- [ ] Raw and derived artifacts downloadable with SHA-256 hashes
- [ ] Elevation metadata remains explicit; no fake DTM/DSM labels
- [ ] UE 5.8 Game/Editor/Server UBT/UHT report PASS
- [ ] Editor import saves the World Partition map and QA report

## რეალური GIS პაკეტის პირველი წარმატებული აგება — 2026-12-02

GitHub Actions run **46845526749** (ridge-saburtalo-gis-package) წარმატებით:
- ჩამოტვირთა OpenStreetMap/Overpass snapshot timestamp-ით `2026-12-02T08:56:06Z`;
- შექმნა EPSG:32638 Saburtalo GeoJSON FeatureCollection;
- დაამუშავა **45,808 feature**, ყველა **45,808 უნიკალური OSM identity**-ით;
- independent validator: **PASS_WITH_WARNINGS**, **0 errors**;
- artifact ZIP digest: `f7418c269541eff9ffee8ff18f80eb9063e02ce4eb5011aed1d8cd14b8793a27`;
- workflow evidence: https://github.com/maisuradzee/Ridge/actions/runs/46845526749.

Category counts:
- buildings 15,035; roads 14,746; POIs 12,967;
- green 1,943; trees 803; rail 224; waterways 73; water polygons 17.

Source-quality notes:
- 1,807 mapped entrance nodes; 1,669 attached to building footprints; 138 unmatched.
- Only 82 buildings had explicit OSM heights; other heights are floor-count-derived or estimated.
- Only 159 roads had explicit width tags; other widths are lane-derived or class estimates.

**Terrain remains a separate blocked gate:** the OSM vector package has zero elevation samples and correctly records `surface_model_kind=not_available`. No Landscape-ready heightmap was produced. Supply a verified DSM/DTM GeoTIFF; prefer bare-earth DTM for final ground placement.

### Public OSM source policy

The GIS+DSM workflow is triggered by changes in `codex/ridge-saburtalo-worldbuild` under `.github/workflows/ridge-saburtalo-gis-build.yml` and `Tools/WorldBuild/**`, or by manual dispatch. It does not run a new city-wide fetch on every PR commit. A concurrency lock prevents overlapping GIS downloads. Public Overpass mirrors may still return 429/502/504; the workflow then uses a bounded 4×4 official OSM API bbox fallback, validates the derived package before accepting it, and falls back to the last QA-verified snapshot if the live fetch or validator fails.

The official OSM API tiled fallback has no single immutable timestamp across all 16 requests; reports therefore preserve the fetch mode and warn when a common OSM snapshot timestamp is unavailable. The most recent successful Overpass source did provide a timestamp. Each artifact stores raw OSM inputs and SHA-256 checksums.

## უახლესი GIS artifact და import extent preflight — 2026-12-02

- რეალური OSM GIS workflow run: 46845526749 — SUCCESS.
- ჩამოტვირთული artifact-ის SHA-256 GitHub digest-ს დაემთხვა; შიდა reproducibility manifest-ის ყველა hash დადასტურდა.
- GIS package: 45,808 features / 45,808 unique OSM identities; independent validation: PASS_WITH_WARNINGS / 0 errors.
- დამატებულია Tools/WorldBuild/analyze_saburtalo_import_extent.py და შესაბამისი regression tests.
- უახლესი WorldBuild CI run 46851512743: **52/52 static checks PASS**, **87/87 Python tests PASS**.
- Import extent preflight: REVIEW_REQUIRED — წყაროს გეომეტრია სცდება gameplay AOI-ს. სრული დეტალები და მომზადებული import payload აღწერილია docs/66_SABURTALO_WORLD_BUILD_GE.md-ში.

ეს შედეგი არ ცვლის native UE 5.8 build/import gate-ს. DEM/DTM ჯერ არ არის მიბმული; ამიტომ Landscape, collision/physics, NavMesh, HLOD proxy generation, World Partition streaming და dedicated server runtime კვლავ NOT_RUN.


## World-build bounded import increment — 2026-12-04

- Manifest policy: 512 m context buffer around the projected Saburtalo AOI.
- GIS builder: writes exact local projected clip bounds and buffer metadata while keeping original OSM source geometry intact.
- Package validator: rejects missing, malformed or manifest-mismatched clip metadata.
- Unreal importer: clips each generated 3D triangle to the world rectangle with Z interpolation, then applies existing 256 m World Partition tile splitting and actor-batch budgets.
- Import extent preflight: reports source vertices beyond the buffered boundary separately from the final mesh-clip metrics.
- Native UE acceptance workflow: rebuilds the derived package from the selected retained OSM artifact before native validation.

This reduces unbounded import growth from long OSM crossing ways. It does not replace visual review of transport continuity at the buffered edge, and it does not close terrain, native build, Landscape, physics, NavMesh, HLOD, streaming, multiplayer or 500-CCU acceptance gates.


## 2026-12-07 — OSM/DSM self-contained acceptance pipeline

- Native UE 5.8 acceptance არის manual `workflow_dispatch` მხოლოდ იზოლირებულ `ridge-ue58` Windows runner-ზე; ჩვეულებრივი commit-ები ძვირადღირებულ native build-ს ავტომატურად არ იწყებს.
- GIS input აღარ არის ცალკე workflow run ID-ზე დამოკიდებული: ცალკე GIS+DSM workflow Ubuntu runner-ზე ამზადებს პაკეტს, ხოლო native acceptance იმავე წყაროებს თვითონაც თავიდან აგებს.
- OSM ingest იყენებს Overpass mirrors-ს; მათი 502/504 შეფერხებისას fallback-ად იყენებს ოფიციალურ OSM API bbox endpoint-ის 4×4 tiled რეჟიმს, დუბლირებულ node/way ჩანაწერებს აერთიანებს და node reference-ებით აღადგენს way geometry-ს. Relation-only multipolygon assembly ამ fallback-ში ჯერ სრულად არ არის მხარდაჭერილი. Live fetch-ის ან package validator-ის მარცხისას გამოიყენება ბოლო QA-შემოწმებული OSM snapshot.
- Copernicus GLO-30 Public tile-ს აქვს GLO-90 fallback. წყაროს რეალური გარჩევადობა, tile ID, download URL, SHA-256, CRS, nodata და AOI coverage probe-ები ინახება sidecar JSON-ში.
- იმავე DSM-ით ხდება OSM feature elevation sampling და buffered 2017×2017 heightmap generation; terrain output grid არ ქმნის ახალ source resolution-ს.
- native artifact მოიცავს raw OSM, DSM GeoTIFF+metadata, generated GeoJSON, heightmap PNG+metadata, checksum manifest, package validator, import extent report, UBT/UHT logs, Editor import report და HLOD evidence-ს.

**სწორი acceptance მდგომარეობა:** heightmap-ის წარმატებული შექმნა არ ნიშნავს Landscape actor import-ს. Workflow ინარჩუნებს `HEIGHTMAP_READY_LANDSCAPE_IMPORT_NOT_RUN` status-ს მანამ, სანამ UE Editor-ში რეალური Landscape actor, row orientation, XY/Z transform, road/mesh alignment და collision არ იქნება დადასტურებული. შემდეგი ცალკე gate-ებია NavMesh bake, HLOD proxy assets, World Partition PIE streaming, two-client Dedicated Server და 500-CCU runtime load.

## 2026-12-07 — latest source/GIS and terrain preflight status

**Verified GIS artifact (run 47881921279):**
- OSM snapshot: `2026-12-07T17:42:01Z`; **45,823** processed features and **45,823** unique OSM identities.
- All **45,823** features have elevation samples from the same Copernicus **GLO-90 / WorldDEM-90 DSM** raster (90 m nominal resolution, EGM2008).
- The GLO-30 Public tile for this 1° cell returned HTTP 404; the workflow correctly recorded and used GLO-90 instead.
- Heightmap: **2017 × 2017**, 16-bit unsigned PNG, **100% valid sample coverage**, elevation range **410.508 m**, with the 512 m world-context buffer.
- GeoJSON validation: **PASS_WITH_WARNINGS**, **0 errors**. Import extent is **REVIEW_REQUIRED**: 5,673 of 240,402 source vertices lie beyond the authoring AOI, and 16 features exceed 2 km. These are transport/edge-continuity review inputs, not an assertion that the clipped Unreal mesh extends outside its configured world rectangle.
- The ZIP artifact and all 9 internal source/QA SHA-256 manifest entries were downloaded and verified.

**Terrain import preflight added to the current branch:**
- Verifies 16-bit greyscale image mode, exact dimensions, sample coverage and full unsigned height range.
- Recomputes projected AOI + 512 m clip bounds, world-origin-local bounds, X/Y scale, Z scale and actor Z.
- Checks pixel-centre/vertex alignment and north-to-south row metadata.
- Cross-checks DSM/DTM label, GLO-90/WorldDEM-90 product, resolution, vertical datum, attribution/disclaimer and source hash between sidecar, heightmap report and GeoJSON.
- Recalculates the actual GeoTIFF SHA-256 from the file bytes, rather than trusting the sidecar value alone.
- The preflight is wired into both the GIS+DSM workflow and the native UE 5.8 workflow.
- The native acceptance workflow remains manual and requires the isolated `ridge-ue58` Windows runner. No UBT/UHT, Editor import, Landscape actor, collision, NavMesh, HLOD proxy or multiplayer runtime PASS is claimed until this runner produces native evidence.

**Latest verified GIS + DSM build (2026-12-07):** GitHub Actions run `47885296190`, artifact ID `16087449301`, commit `079eca523cc4c0d28623fb7b6c68137063425990`.
- OSM source mode: `overpass`, timestamp `2026-12-07T17:59:21Z`; **45,823** processed features / **45,823** unique OSM identities.
- Elevation source: **Copernicus GLO-90 / WorldDEM-90 DSM**, **90 m** nominal source spacing, vertical datum EGM2008. GLO-30 Public tile for this 1° cell returned HTTP 404, so the documented fallback was used.
- All 45,823 features have DSM elevation samples from the same GeoTIFF used to produce the heightmap.
- Heightmap: **2017×2017**, 16-bit unsigned grayscale PNG, 4,068,289/4,068,289 valid samples (**100% coverage**), elevation range **410.508 m**.
- Terrain import preflight: **PASS 15/15**, **0 failed**. The actual GeoTIFF SHA-256 `e97ed35b1c879eb54a13810a6254a69d1b8969175db31fd16fdc29dc3c01a3f1` matches the sidecar, heightmap report and GeoJSON. Projected/local bounds, 512 m clip buffer, X/Y/Z scale, actor Z and pixel-centre/vertex alignment all passed.
- Package validator: **PASS_WITH_WARNINGS**, **0 errors**. The remaining warning is that DSM heights are surface elevations, not bare-earth ground truth.
- Import extent: **REVIEW_REQUIRED**. There are 5,673 source vertices outside the AOI, 1,739 outside the buffered world rectangle and 16 long features over 2 km. A separate buffered-edge analysis identifies **25** road/rail/waterway features touching or crossing the clip rectangle: **11 roads, 9 railways, 5 waterways** (10 north, 7 south, 8 west; none east). These are candidates for UE visual route-continuity review; they do not prove a broken route because the importer clips generated triangles to the world rectangle.
- All **10** files in the artifact's SHA-256 manifest were verified against the downloaded ZIP. Artifact URL: https://github.com/maisuradzee/Ridge/actions/runs/47885296190.

**Latest branch static CI:** push run `47885325753` and PR run `47885336147` on commit `a527276235ed1e99e92dc795c37c786549f0573c` — **56/56 static checks PASS; 118/118 Python tests PASS**.

**Still not accepted:** a generated heightmap is not a Landscape actor. The actual UE 5.8 Landscape import, row orientation in the Editor, road/terrain visual alignment, collision and physics, NavMesh bake, HLOD proxy assets, PIE streaming, two-client Dedicated Server and 500-CCU runtime tests still require the isolated Windows UE 5.8 runner. The current workflow must keep these as NOT_RUN until it produces native evidence.
## Saburtalo WorldBuild gate refresh — 2026-12-27

**Latest verified GIS artifact:** [Actions run 52067856322](https://github.com/maisuradzee/Ridge/actions/runs/52067856322), artifact ID `17959101991`, source commit `8138168d3dcaa8669d0a26d564442293e58356e6`. The ZIP was downloaded and all 10 SHA-256 manifest entries and byte sizes were independently checked.

- OSM snapshot: `2026-12-27T06:17:06Z`, `overpass`; **46,075** unique features (13,107 POIs, 803 trees, 14,854 roads, 73 waterways, 224 rail features, 18 water features, 15,053 buildings and 1,943 green-space features).
- Elevation: **Copernicus GLO-90 / WorldDEM-90 DSM**, 90 m nominal spacing, EGM2008. The expected Saburtalo GLO-30 key `Copernicus_DSM_COG_10_N41_00_E044_00_DEM` was not found in the public GLO-30 tile index on 2026-12-27, so GLO-90 is the verified available fallback. DSM samples are not bare-earth ground truth.
- Heightmap: **2017 × 2017**, 16-bit unsigned grayscale, **100%** sample coverage, elevations **389.500–800.009 m**; source GeoTIFF SHA-256 `e97ed35b1c879eb54a13810a6254a69d1b8969175db31fd16fdc29dc3c01a3f1`.
- Terrain import source preflight: **PASS 15/15**, 0 failures. Package validation: **PASS_WITH_WARNINGS**, 0 errors; the applicable warning is the DSM/bare-earth limitation.
- Import extent: **REVIEW_REQUIRED**. 5,687 source vertices lie outside the gameplay AOI; 16 features exceed 2 km; 25 road/rail/waterway features touch or cross the buffered clip boundary (11 roads, 9 rails, 5 waterways; 10 north, 7 south, 8 west). These are continuity review candidates, not proof of broken clipped geometry.
- Reporting accuracy fix: the world-build report no longer claims DEM samples are missing when `--dem` was supplied. DSM and DTM warnings are now input-dependent; three regression tests cover DSM, DTM and no-DEM cases.

**Latest branch static/CI evidence:** code/artifact source commit `8138168d3dcaa8669d0a26d564442293e58356e6`; current documentation HEAD `656b0360005a6e46bae04d47318c7e4486be4e6e`. Push run `52067980683` and PR run `52067984381` both **SUCCESS**. WorldBuild validator: **56/56 static checks PASS**; Python suite: **122/122 PASS**. Hosted Linux workflows were updated to Node 24 action releases; the successful run logs no longer report the earlier Node 20 deprecation warning.

**Native acceptance remains open:** no UE 5.8 UBT/UHT Game/Editor/Server build, World Partition procedural import, Landscape actor import, collision/physics, NavMesh, HLOD proxy, PIE streaming or multiplayer runtime PASS is claimed. The `ridge-ue58` isolated Windows runner has not produced a `workflow_dispatch` result for this head. PR #4 remains Draft/open/unmerged.
