# Create 6.0.11, Aeronautics 1.3.3, Sable 2.0.7 & 43 Unified Addons (MC 26.4 / NeoForge 26.4 / Java 25)

> **Draft PR note:** This PR tracks metadata, manifests, porting/optimization guides, and audit reports only — **no `.jar` binaries are committed** (per `.gitignore`). Distribute the companion CRC-verified archive `create-aeronautics-addons-26.4-jars.zip` separately and review integration against the existing `Create-Suite-26.4.jar` before merging.

## Companion JAR Archive

- **Archive:** `create-aeronautics-addons-26.4-jars.zip` (`102,580,126` B / `97.83 MiB`)
- **Archive SHA-256:** `101dfe37afb926c6cb525467164895a3fb024435829e94594f47e45d0a21cbf8`
- **Verification:** `tar.exe -tf` + Python `ZipFile.testzip() is None` (`7` entries: `5` JARs under `mods/`, `UNIFIED_ADDONS_MANIFEST.md`, `SHA256SUMS.txt`).

| JAR (`mods/`) | Version | Size (B) | SHA-256 | Notes |
|---|---|---:|---|---|
| `create-26.4-6.0.11.jar` | `6.0.11` | `19,144,608` | `2f473a4f292d7e2f8be44025ba43271194957e20e3f3ff52f992284f524ae8f9` | Core + nested `Registrate`, `Flywheel`, `Ponder`, `Catnip`; includes `ToolboxInventory` null-level guard & `AllIconsClient` server-safety split |
| `create-aeronautics-bundled-26.4-1.3.3.jar` | `1.3.3` | `33,181,543` | `06fa541baa79edd8e42a9788b2ed08a41b7c2077f72afbc76a6f4505551f866d` | Nests `aeronautics`, `simulated`, `offroad` `1.3.3` (upstream `1.3.2..1.3.3` backport; 16 envelope dyeing recipes + packet validation + Honey Glue `ignoreExplosion` + radial wrench blacklist) |
| `sable-neoforge-26.4-2.0.7.jar` | `2.0.7` | `13,018,743` | `893dafcb4785ba307fa087e2fe4d3540763cab77b4db9f563a8f1db01dbbd17c` | Core + nested `Veil 4.4.1`, `sable-companion 1.6.0`; fixes dedicated-server `LocalPlayer` crash in `EntityMixin` and moves 8 client-only Create handler mixins to `"client"` |
| `imguimc-neoforge-26.4-2.0.5.jar` | `2.0.5` | `10,674,972` | `97b6898b6120e9ba53bcdab0559f7c5894f71e771d78411c5423725378073789` | Companion ImGuiMC library |
| `create-addons-unified-26.4.jar` | `26.4` | `34,059,451` | `e2751b7d9d4a72f49e2f31d427472f6447476a5ba2332c158700a725404526af` | JarInJar bundle of **43/43** ported, Java 25-optimized Create / Aeronautics / Sable addons (zero Fabric, zero `org.lwjgl.opengl`) |

## End-to-End Verification (58/58 Mods)

- **Static / pre-flight audit (`43` staging JARs):** `TOTAL: jars=43 errors=0 warns=0` (zero `org/lwjgl/opengl`, zero `org/lwjgl/glfw`, zero legacy `loot` `conditions`/`functions`/`set_nbt`, zero legacy `minecraft:chain`/`grass` NBT, zero missing `.ogg` sounds, zero bad files).
- **Dedicated server (`D:\Anti\tmp\mc264-addons-server`):** `Done` in `13.8s`, `EXIT=0`, `58/58` mods loaded, live `createaddition:biomass_pellet` (`6400t`) & `biomass_pellet_block` (`57600t`) `COOKING_FUEL` furnace burn PASS, `createnewbeg:chests/schematics` PASS, migrated templates & loot tables PASS.
- **Standalone native Vulkan client (`NVIDIA GeForce RTX 3070 Ti`, `100%` mods from `mods/*.jar`):** Joined singleplayer world in `23.8s`, stable `20s+`, `EXIT=0`, `MaterialBaker|ModelManager=0`, `ModelDiscovery=0`, missing `.ogg`=0, addon asset/model/sound warnings=0, 0 crashes/disconnects/shader errors.

## Included Documentation

- [`UNIFIED_ADDONS_MANIFEST.md`](UNIFIED_ADDONS_MANIFEST.md) — full manifest of all 43 bundled addons, modIds, versions, SHA-256s, and excluded compat mods.
- [`create-aeronautics-addons/ADDON_CATALOG.md`](create-aeronautics-addons/ADDON_CATALOG.md) & [`ADDON_CATALOG.json`](create-aeronautics-addons/ADDON_CATALOG.json) — 463/463 modlist triage.
- [`create-aeronautics-addons/COMPAT_REPORT.md`](create-aeronautics-addons/COMPAT_REPORT.md) — cross-mod compat dispositions.
- [`create-aeronautics-addons/OPTIMIZATION_REPORT.md`](create-aeronautics-addons/OPTIMIZATION_REPORT.md) & [`JAVA25_MC264_OPTIMIZATIONS.md`](create-aeronautics-addons/JAVA25_MC264_OPTIMIZATIONS.md) — Java 25 / RenderPearl optimizations applied.
- [`create-aeronautics-addons/PORTING_GUIDE_26_4.md`](create-aeronautics-addons/PORTING_GUIDE_26_4.md) & [`TEMPLATE_BUILD_26_4.gradle`](create-aeronautics-addons/TEMPLATE_BUILD_26_4.gradle) — reproducible MC 26.4 / MDG 2.0.150 / Java 25 porting guide.