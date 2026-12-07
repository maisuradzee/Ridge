# RIDGE — Saburtalo WorldBuild და gameplay სისტემების შესრულების სტატუსი

**სამიზნე:** Unreal Engine 5.8 · Saburtalo, Tbilisi · PC first · 500 საერთო CCU  
**სტატუსი:** source/GIS pipeline გაფართოებულია; native UE/runtime gate გაშვებულია ავტომატური acceptance workflow-ით და მოლოდინშია რეალური Windows runner-ის შედეგი.  
**პოლიტიკა:** Dedicated Server არის gameplay state-ის ავტორიტეტი; PostgreSQL არის durable state-ის ავტორიტეტი; client მხოლოდ input/request-ს აგზავნის.

## შესრულების რიგი

### A. GIS პაკეტი → UE 5.8 native build → Saburtalo import

| სამუშაო | კოდი/საფუძველი | დასრულების მტკიცებულება |
|---|---|---|
| Saburtalo GIS | OSM/Overpass ingest, EPSG:32638, attribution, DEM/DTM metadata, strict GeoJSON validator | generated package QA PASS |
| UE 5.8 targets | Game/Editor/Server target files და manual Windows build workflow | UBT + UHT სამი target-ისთვის |
| Saburtalo import | 256m World Partition mesh clipping, staged import, QA report, PlayerStart fallback | Editor-ის მიერ შენახული map და import report |

**მიმდინარე საზღვარი:** GIS პაკეტის რეალური GeoJSON/DEM ფაილები რეპოზიტორიაში ჩადებული არ არის. მათი გენერაცია მოითხოვს GIS fetch-სა და ადგილობრივ DEM/DTM raster-ს. ამ სამუშაო სივრცეში Windows UE 5.8 toolchain და Editor არ არის ხელმისაწვდომი; შესაბამისად native build/import შედეგი PASS-ად არ ფიქსირდება.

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

### Public Overpass service policy

The GIS workflow is now **manual-dispatch only**. It must not fetch a new city-wide snapshot on every PR commit, because public Overpass instances have finite capacity and may return 429/502/504 during high load. The successful snapshot and artifact remain available until **2027-01-01**. New snapshots should be requested only when needed, and at most one fetch should be active at a time.

A subsequent retry on 2026-12-02 received 504/504/502 from the three public mirrors. This is a service availability result, not a GeoJSON validation failure; it does not invalidate the earlier successful artifact.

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

- ახალი native acceptance workflow push-ზე იწყება მხოლოდ `codex/ridge-saburtalo-worldbuild` branch-ზე და თანმიმდევრულად ამოწმებს ერთ მიმდინარე run-ს.
- GIS input აღარ არის ცალკე workflow run ID-ზე დამოკიდებული: self-hosted UE 5.8 Windows runner იღებს OSM-სა და Copernicus DSM-ს თავად.
- OSM ingest იყენებს Overpass mirrors-ს; მათი 502/504 შეფერხებისას fallback-ად იყენებს ოფიციალურ OSM API bbox endpoint-ს და node reference-ებით აღადგენს way geometry-ს. API fallback-ზე relation-only multipolygon geometry სრულად არ აიწყობა და ეს QA limitation-ად რჩება.
- Copernicus GLO-30 Public tile-ს აქვს GLO-90 fallback. წყაროს რეალური გარჩევადობა, tile ID, download URL, SHA-256, CRS, nodata და AOI coverage probe-ები ინახება sidecar JSON-ში.
- იმავე DSM-ით ხდება OSM feature elevation sampling და buffered 2017×2017 heightmap generation; terrain output grid არ ქმნის ახალ source resolution-ს.
- native artifact მოიცავს raw OSM, DSM GeoTIFF+metadata, generated GeoJSON, heightmap PNG+metadata, checksum manifest, package validator, import extent report, UBT/UHT logs, Editor import report და HLOD evidence-ს.

**სწორი acceptance მდგომარეობა:** heightmap-ის წარმატებული შექმნა არ ნიშნავს Landscape actor import-ს. Workflow ინარჩუნებს `HEIGHTMAP_READY_LANDSCAPE_IMPORT_NOT_RUN` status-ს მანამ, სანამ UE Editor-ში რეალური Landscape actor, row orientation, XY/Z transform, road/mesh alignment და collision არ იქნება დადასტურებული. შემდეგი ცალკე gate-ებია NavMesh bake, HLOD proxy assets, World Partition PIE streaming, two-client Dedicated Server და 500-CCU runtime load.
