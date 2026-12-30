# Category JAR Merger & `v5` 30-Suite Addon-to-Parent Fusion Benchmark (MC 26.4 / `v1.0.22`)

**Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Portable Temurin JDK 25 LTS (`25.0.5.1+2-LTS`)
**Tools:**
- **Production `v5` 30-Suite Fusion (`#369`):** [port/tools/fuse_v5_suites_26_4.py](tools/fuse_v5_suites_26_4.py) (Python stdlib only, deterministic & idempotent)
- **Original Category Merger Prototype:** [port/tools/merge_mod_jars.py](tools/merge_mod_jars.py) (Python stdlib only)
**Output directories (git-ignored, never committed):** `_build/merged-suites-v5/`, `_build/port-26-merged/`

---

## 1. Production `v5` 30-Suite Addon-to-Parent Fusion (`v1.0.22`, PRs `#369`, `#370`, `#374`, `#385`)

Building on the initial 7-to-2 category merger prototype in Section 3, OalgoCraft `v1.0.22` scales JAR fusion across the entire modpack via `port/tools/fuse_v5_suites_26_4.py`:

| Metric | Pre-Fusion (`v1.0.21`) | **`v5` Fused (`v1.0.22`)** | Delta |
|---|---:|---:|---:|
| **Client JARs (R2 & `mods/`)** | `207` | **`130`** (`128` fused/standalone + `iris` + `oalgocraft-client`) | **`-77` JARs (`-37.2%`)** |
| **Dedicated Server JARs** | `202` | **`120`** (`119` shared + server-only `gpucraft-2.0.5.jar`) | **`-82` JARs (`-40.6%`)** |
| **Client-Only JARs Stripped from Server** | mixed | **`11` JARs** (`9` in client modlist + `iris` + `oalgocraft-client`) / **`33` mod IDs** excluded (`0` client leaks) | **100% side-clean** |
| **Active Mod IDs (Client / Server)** | `539` client | **`539` client / `506` server** (`0` missing, `0` duplicate mod IDs) | **100% preserved** |
| **Fused Suite Count** | `v4` baseline | **`30` deterministic suites** (`T1` / `T2` / `T3` + `T2-KFF`) | `fuse_v5 --check rc=0` |

### Key Safety Invariants Enforced by `fuse_v5_suites_26_4.py`

1. **Strict Client/Server Side Separation:** Never fuses client-only mods into shared suites. All 11 strictly client-only JARs — 6 client-only suites (`ClientQoL-Suite`, `TR7ZW-Suite`, `Sodium-Suite`, `FancyMenu-Suite`, `ETF-EMF-Suite`, `AmbientSounds-Suite`) plus 5 client-only standalone JARs (`moreculling`, `InventoryProfilesNext`, `libIPN`, `iris`, `oalgocraft-client`), totaling `33` client-only mod IDs — are excluded from the dedicated server modlist (`CLIENT_IN_LIVE=False`).
2. **Automatic `@EventBusSubscriber` Scoping:** Pure-stdlib JVMS classfile rewriter automatically scopes unscoped `@EventBusSubscriber` annotations inside multi-mod suites so listeners never fire `N` times per bundle.
3. **Complete NeoForge 26.4 Metadata Preservation:**
   - Merges all `[[mods]]`, `[[mixins]]`, `[[accessTransformers]]`, `[[dependencies.*]]`, and `[modproperties.*]` in `META-INF/neoforge.mods.toml`.
   - Enforces strict `modLoader` equality (`kotlinforforge` mods stay isolated in `KotlinAddons-Suite-26.4.jar`, never mixed with `javafml`).
   - Promotes manifest-only `MixinConfigs` into `[[mixins]]` and strips `Automatic-Module-Name` and JAR signatures (`.SF`/`.RSA`/`.DSA`/`.EC`).
   - Concatenates default `META-INF/accesstransformer.cfg` AND preserves non-default AT `.cfg` paths (e.g., `lodestone`'s 5 AT files in `Malum-Suite-26.4.jar`).
4. **Jar-in-Jar (`META-INF/jarjar/`) Refresh & Deduplication:** Deduplicates nested jars by Maven coordinate (`ZIP_STORED`), refreshes stale nested `Registrate` inside `Create-Suite` and `FarmersDelight-Suite`, drops stale nested `flywheel` when fusing patched standalone `flywheel`, and embeds `mezz_config` inside `JEI-Suite`.
5. **Collision-Safe Resource & Metadata Merging:** Union-merges colliding tags, atlases, `data_maps`, `META-INF/enumextensions.json`, `META-INF/services/*`, `kubejs.plugins.txt`, and MC 26.4 `pack.mcmeta` (`PackFormat` ranges, overlays, filter, fusion). Renames colliding root icons/logos and rewrites `[[mods]].logoFile`.
6. **Hard-Fail Verification:** Fails immediately on non-identical `.class` collisions, split packages, duplicate `modId`, duplicate mixin config filenames, or unhandled resource collisions.

### Full `v5` 30-Suite Impact (Combined with Wave 2 Optimizations & `#361` JVM Flags)

| Target | Pre-Fusion (`207`/`202` JARs) | **`v1.0.22` (`130`/`120` Fused JARs)** |
|---|---|---|
| **RTX 5090 Client (SP, `-Xmx12G`)** | Title `139.1s`, Playable `278.8s`, RSS `15,363 MB`, Live Heap `7,700 MB` | Title **`79.9s`** warm (**-42.6%**), Playable **`173.3–188.8s`** (**-32% to -38%**), RSS **`14,227 MB`** (**-1.14 GB**), Live Heap **`6,477–6,718 MB`** |
| **RTX 5080 Client (SP, `720p`, `-Xmx12G`)** | Title `161.8s`, Playable `318.9s`, `64–65 fps`, Private `18,734 MiB` | Title **`128.2s`** (**-20.8%**), Playable **`256.1s`** (**-19.7%**), **`96–106 fps`** (**+50–63%**), Private **`17,621 MiB`** (**-1.09 GiB**) |
| **GTX 1060 6 GB Laptop (MP, `-Xmx8G`)** | Title `263.8s`, Playable `379.2s`, Private `13,511 MiB`, VRAM `2,243 MiB` | Title **`240.5s`** (**-8.8%**), Playable **`365.9s`**, Private **`12,704 MiB`** (**-807 MiB**), VRAM **`2,137 MiB`** (**-106 MiB**) |
| **Dedicated Server (`view-distance=32`, 36 dims)** | `202` JARs, `200` WARNs, idle GC thrash & `1.8–4.3 GiB/s` churn | **`120` JARs**, **`Done (9.876s)!`** (`58.1s` wall), **`20.000 TPS`** (`1.886 ms/t` OW), **`21` WARNs** (**-89.5%**), **`0` ERROR/FATAL**, RSS **`7,622.9 MB`** |

---

## 2. Why `ZIP_DEFLATED` Remains the Default Compression Policy

- Across both the original prototype (`Section 3`) and full `v5` production builds, **`ZIP_DEFLATED` (level 6)** for `.class` and resource entries (with **`ZIP_STORED`** strictly preserved for nested `META-INF/jarjar/*.jar` archives) outperforms `--store-classes` (`ZIP_STORED` `.class` files):
  - `--store-classes` inflated Mekanism bundle size by **+65.9%** (`16.8 MB -> 28.5 MB`) and increased server RSS by `~157 MB` due to larger memory-mapped JAR pages without beating `ZIP_DEFLATED` boot times on NVMe SSDs.
  - Note: For the offline archive `OalgoCraft-v1.0.22-v5-all.zip`, outer mod `.jar` entries are stored (`ZIP_STORED`) inside the outer ZIP so inner deflated JARs are not double-compressed.

---

## 3. Historical Prototype Benchmark (`merge_mod_jars.py`, 7 Jars -> 2 Bundles)

The controlled isolated-server A/B benchmark below established the architectural justification for scaling to `v5` 30-suite fusion (executed in `_build/port-26-runtime/server-jarmerge/` with 2 interleaved runs per configuration on NeoForge `26.4.0.32-beta` / Temurin JDK 25):

### Prototype Bundles Built (`_build/port-26-merged/`)

| Bundle | Input Jars | Mod IDs | Split Pkgs | Services / AT / JSON Merged | Input Bytes | Output Bytes | Delta | SHA-256 (first 12) |
|---|---|---|---:|---|---:|---:|---:|---|
| `Mekanism-Bundle-26.4.jar` | 4 (`Mekanism`, `Additions`, `Generators`, `Tools`) | `mekanism`, `mekanismadditions`, `mekanismgenerators`, `mekanismtools` | 0 | 17 / 138 / 49 | 17,184,972 | 16,813,789 | -2.2% | `b6c9da0ed614` |
| `Mekanism-Bundle-26.4-stored.jar` | 4 (same, `--store-classes`) | same 4 | 0 | 17 / 138 / 49 | 17,184,972 | 28,510,422 | +65.9% | `816de8ad801d` |
| `Moogs-Bundle-26.4.jar` | 3 (`StructureLib`, `EndStructures`, `VoyagerStructures`) | `moogs_structures`, `mes`, `mvs` | 0 | 3 / 1 / 0 | 6,902,836 | 6,962,834 | +0.9% | `278cf2cd3897` |
| `Moogs-Bundle-26.4-stored.jar` | 3 (same, `--store-classes`) | same 3 | 0 | 3 / 1 / 0 | 6,902,836 | 7,669,912 | +11.1% | `c79baa5ec611` |
| `Xaero-Bundle-26.4.jar` | 2 (`xaerominimap`, `xaeroworldmap`) | `xaerominimap`, `xaeroworldmap` | 0 | 2 / 0 / 0 (1 jarjar dedup) | 3,642,285 | 3,132,010 | **-14.0%** | `b3ad48888489` |

### Controlled A/B Server Results (`separate` vs `merged_deflated` vs `merged_stored`)

| Config | Run | Mod Jars | EarlyService Jars | Total Jar MB | `rc` | Wall-to-`Done` (s) | MC `Done` (s) | RSS (MB) | Peak RSS (MB) | Private (MB) | Missing `modId`s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `separate` | 1 | 7 | 74 | 22.97 | 0 | 55.433 | 1.996 | 1570.7 | 1577.9 | 1853.0 | `[]` |
| `separate` | 2 | 7 | 74 | 22.97 | 0 | 33.201 | 1.674 | 1256.5 | 1260.6 | 1530.3 | `[]` |
| **`separate` avg** | — | **7** | **74** | **22.97** | **0** | **44.317** | **1.835** | **1413.6** | **1419.3** | **1691.7** | **`[]`** |
| `merged_deflated` | 1 | 2 | 69 | 22.68 | 0 | 30.600 | 1.030 | 1220.6 | 1221.6 | 1486.4 | `[]` |
| `merged_deflated` | 2 | 2 | 69 | 22.68 | 0 | 42.961 | 0.878 | 1144.0 | 1166.5 | 1405.9 | `[]` |
| **`merged_deflated` avg** | — | **2** | **69** | **22.68** | **0** | **36.781** | **0.954** | **1182.3** | **1194.1** | **1446.2** | **`[]`** |
| `merged_stored` | 1 | 2 | 69 | 34.50 | 0 | 33.008 | 1.100 | 1305.2 | 1313.8 | 1571.9 | `[]` |
| `merged_stored` | 2\* | 2 | 69 | 34.50 | 0 | 85.581\* | 2.589\* | 1373.2 | 1373.2 | 1649.2 | `[]` |
| **`merged_stored` avg** | — | **2** | **69** | **34.50** | **0** | **59.295\*** | **1.845\*** | **1339.2** | **1343.5** | **1610.6** | **`[]`** |

*\*Run 2 of `merged_stored` overlapped with concurrent Gradle builds on the test host; Run 1 (`33.008 s` wall / `1.100 s` MC) represents normal load.*

- **Isolated 7->2 gains (`merged_deflated` vs `separate`):**
  - `EarlyServiceDiscovery` jars scanned: `74 -> 69` (**-6.8%**)
  - MC internal `Done (...)!` time: `1.835s -> 0.954s` (**-48.0%**)
  - RSS at `Done`: `1,413.6 MB -> 1,182.3 MB` (**-231.3 MB / -16.4%**)
  - Private committed memory: `1,691.7 MB -> 1,446.2 MB` (**-245.5 MB / -14.5%**)

---

## 4. Structural Benefits & Fusion Policy

1. **Shared JPMS Module & `SecureJar` Reduction:** Fewer jars mean fewer `ZipFile` central-directory indexes, fewer JPMS `ModuleLayer` descriptors, and smaller FML discovery / resource-pack index graphs.
2. **Cross-Mod JIT Inlining:** Companion addons living in the same JPMS module and `ClassLoader` avoid cross-module visibility boundaries in HotSpot C2 on hot tick loops.
3. **NeoForge 26.4 `Mod List:` Display Quirk:** FML's console `Mod List:` table prints one row per `ModFile` (`SecureJar`), showing only the primary `modId` of each fused suite even though every `[[mods]]` entry inside the bundle is registered and active (`539/539` client mod IDs verified).
4. **Fusion Policy:**
   - **Fuse:** Same-author suites, parent+companion addons, and clean same-loader families with 0 split packages and matching client/server side.
   - **Do NOT fuse:** Unrelated mods with high crash-blame ambiguity, mods with split packages, mixed `javafml` + `kotlinforforge` loaders, or client-only mods into shared server suites.

---

## 5. `s70` Groups A–J Fusion & Nested JiJ Deduplication (`v1.0.73` Baseline)

- **Tool:** [port/tools/fuse_s70_suites_26_4.py](tools/fuse_s70_suites_26_4.py) (`--check` / `--apply --input-dir <dir> --output-dir <dir> --plan port/s70-fusion-suites.json`)
- **Suite Definitions:** [port/s70-fusion-suites.json](s70-fusion-suites.json) (portable plan schema `s70-fusion-plan-v1`, 14 fusion groups + 8 nested JiJ dedup rules)
- **Pool Reduction (measured on immutable `v1.0.73` 159-JAR baseline; `141` `v1.0.72` + `18` new standalone perf JARs):**
  - Client/R2 JARs: **`159 -> 124`** (**`-35` JARs**, `-22.0%`; `49` inputs -> `14` fused suites + `35` standalone [`17` prior incl. `Jade` so `mods[0] == "jade"` + `18` new `v1.0.73` perf JARs] + `75` untouched suites; `107` shared + `17` client-only)
  - Dedicated Server JARs: **`142 -> 108`** (incl. server-only `gpucraft`, `0` client-only leaks across all `17` client-only JARs incl. the `6` new `v1.0.73` prefixes `gnetum`, `ixeris`, `rsls`, `rrls`, `sodium_leaf_culling`, `sodium_options_api`)
  - Unique `[[mods]]` parity: **`664 / 664`** exact `modId` + resolved version parity (`646` `v1.0.72` + `18` `v1.0.73`, `0` duplicates, `0` silent drops)
  - Nested JiJ deduplication: **`8 / 8` duplicate coordinates** (prior `v1.0.72` set), **`13` redundant entries dropped**, **`1,981,815 B` (`1.89 MiB`)** raw JiJ reclaimed (keeps `Create-Suite`'s patched `Registrate`, shared `conditional-mixin-neoforge:0.6.4`, shared non-Potato `antlr4-runtime:4.13.1`, `mixinextras-neoforge:0.5.5`, `commonmark:0.33.0`, `sable-companion:1.6.0`, `jankson:1.2.3`, `json5-java:3.0.0`; leaves `kotlinforforge`, `CrashAssistant`, and the `3` new `v1.0.73` JiJ version overlaps [`gson` `0.2.1`/`0.3.1`, `json` `0.2.1`/`0.3.1`, `snakeyaml` `2.5`/`2.7`] untouched until ABI-verified)
- **Key Edge Cases Handled Deterministically:**
  - Per-JAR `${file.jarVersion}` resolution (`Jade` -> `26.4.1+neoforge`, `eidolon_repraised` -> `0.5.0.9`, `mts` -> `0.0NONE` matching NeoForge runtime).
  - Per-`modId` `META-INF/enumextensions.json` splitting in `Magic-Suite` (`goety` / `eidolon_repraised`) and `TechPower-Suite` (`nuclearcraftneohaul` / `avaritia`).
  - Protobuf `META-INF/org.anti_ad.mc_neoforge-26.4.kotlin_module` merging in client-only `InventoryProfilesNext-Suite` (`20 + 30 = 50` unique `PackageParts`).
  - Union-merging `kubejs.classfilter.txt` (`FTB-Suite`), `kubejs.plugins.txt` (`TechPower-Suite`), tags, atlases, `data_maps`, `META-INF/services/*`, and `META-INF/accesstransformer.cfg`.
  - Automatic `@EventBusSubscriber` `modid=` scoping (`16` bare classes across Groups B2, F, G, H, I1).
  - `Multi-Release: true` + `META-INF/forgix/` preservation in `DistantHorizons-Suite` (keeps `DistantHorizons` Potato Mode prefix); `InventoryProfilesNext-Suite` keeps both `CLIENT_ONLY_PREFIXES` and `ExcludedModPrefixes` matches.
  - Strict size guards (`<=150 MiB` default; `Create-Suite-26.4.jar` parent `>150 MiB` capped `<=180 MiB`, `161.81 MiB` pre-VRAM-cap).

For full `v1.0.22` performance data, see [documentation/PERFORMANCE.md](../documentation/PERFORMANCE.md).
