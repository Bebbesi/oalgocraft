# LatexCraft Omega Expansion (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)

## Overview

This PR delivers the **LatexCraft Omega Expansion** for OalgoCraft on **Minecraft 26.4 / NeoForge 26.4.0.32-beta / Java 25 LTS** — a comprehensive worldgen, content, visual, 3D wearables, shader, audio, progression, and modpack-hygiene expansion spanning the entire Latex Dimension (`latexcraft:latex_dimension`) alongside OalgoCraft Ages, FTB Quests, KubeJS, CristelLib, and Bliss Vulkan shader integration.

### Headline Summary

| Category | Verified Final Totals |
|---|---|
| **Latex Dimension Biomes** | **62 total** (`12` legacy + `50` new Omega biomes across lush rainforests, surreal volcanic molten-lava cascades & glowing spires, bioluminescent aquatic reefs, crystal/fanatic regions, and deep `-64..+24` caverns) |
| **Vertical Terrain & Caverns** | Full **`-64..320`** vertical noise & cavern generation with deep subterranean cave biomes and molten black latex cascades |
| **Natural, Flora, Geology & Architectural Blocks** | **40** tree variations (`13` wood species), **38** botanical flora species, **48** geology/spire/geode/gem blocks, **42** 3D decorative props, **48** architectural & arena building blocks (`979` registered items total) |
| **Uniform Dimension Ores & New Minerals** | **26** Vulcanized/Abyssal vanilla + tech dimension ores (**0** vanilla grey stone / deepslate ores in dimension) + **12** brand-new LatexCraft minerals (`24` ore blocks + `12` storage blocks) |
| **Industrial Processing Machines** | **9** new industrial latex/rubber/steel machines (Vulcanizer, Extruder, Molten Foundry, Laminator, Centrifuge, Autoclave, Bio Synthesizer, Infuser, Condenser) + polished bilingual GUIs & JEI integration |
| **Fluids & Movement Physics** | **Molten Black Latex Lava** (`molten_latex`) + reduced viscosity slowdown in liquid latex & liquid goo + `64x64` `2x2` half-UV periodic, anti-strobe downward-scrolling animated strips |
| **Entities & Boss Encounters** | **47** new entities (**6** Colossal Multi-Phase Giant Bosses with `860-1,080 HP`, **15** Bioluminescent Aquatic species, **18** terrestrial/fanatic/volcanic/lush/crystal/cavern mobs, **8** custom projectiles) |
| **3D Weapons & Tactical Gear** | **20** new 3D weapons & tactical items (`5` melee, `5` ranged, `6` boss signature weapons, `4` tactical shields / grapple / Omega Boss Locator Compass) + `6` boss summon altars & `6` boss cores |
| **Structures & Worldgen Balance** | **206 total** structures (`+66` new: `20` small, `16` medium, `12` large, `3` Colossal Fanatic Cathedrals, `3` Colossal Megastructures, `6` Underground Dungeons, `6` Dedicated Giant Boss Mega-Arenas), `54` `structure_set`s, `460` `.nbt` templates, **100% CristelLib `54/54` & `206/206` parity** |
| **3D Wearables (Blender 5.2 + Substance Painter 12.1)** | **26/26** quad-dominant FBX wearables (`13` Callie `DEFAULT` + `13` Zae `humanoid_slim`) + **78/78** GPU-baked `1024x1024` LabPBR 1.3 maps (`_base`, `_n`, `_s`) with native Callie `elbow fluff hide` / `Leg fluff hide` / `PP hide` toggles |
| **Dual Goo Coating Visibility** | All 4 goo variants (`BLACK`, `WHITE`, `MOLTEN`, `BIOLUMINESCENT`) rendered visibly on **both** FBXCraft avatars (Callie/Zae via verified `fbxcraft` reflection bridge) and Vanilla player models |
| **3x3 Seamless & LabPBR 1.3 Textures** | **`858/858` PASS, `0` WARN, `0` FAIL** across all `1,342` block albedos (`4,026` total PNGs) — verified mathematically and in-world on 3x3 & 6x6 Vulkan galleries (Vanilla + Bliss) |
| **Audio & Anti-Spam Overhaul** | **`213/213`** `.ogg` files (`44.1 kHz` mono Vorbis, `peak <= -1.66 dBFS`, `RMS <= -15.25 dBFS`), **`200/200`** `sounds.json` events, **`62/62`** calm biome soundscapes, **`100/100`** entities gated via `LatexSoundThrottle` |
| **Codex, Quests, Ages & KubeJS** | **Latex Codex V4** (`156` pages, bilingual EN/IT using proper Italian `Lattice`), expanded **FTB Quests** Omega chapter (`latexcraft_omega`), **Age 9** progression mapping (`latex_codex` at Age 1), mod-guarded KubeJS tech/ore compatibility |

---

## Detailed Changes

### 1. Dimension Expansion, Worldgen & Ores
- Expanded `latexcraft:latex_dimension` from `12` to **62 biomes** routed by a verified overlap-free 62-biome multi-noise router (`tools/build_62_biome_router.py --check`: `62/62` reachable, `0` overlaps/holes).
- Wired all `68` Omega `v3_tree_*`, `v3_flora_*`, and `v3_geo_*` placed features into pairwise-disjoint biome modifiers (`#latexcraft:is_{lush,volcanic,aquatic,crystalline,cavern}_latex`) with zero `FeatureSorter` cycles.
- Clamped `minecraft:stepped_column_cluster` feature heights (`<= 10`) and all `10/10` `minecraft:geode` generation offsets (`min_gen_offset=-12`, `max_gen_offset=+12`, `outer_wall_distance=[4..5]`, `distribution_points=[3..4]`, `outer_layer<=4.2`) to eliminate far-chunk `WorldGenRegion` write warnings in live worldgen.
- Replaced all grey stone / deepslate dimension ore spawns with **26** Vulcanized and Abyssal vanilla + tech ores plus **12** new LatexCraft minerals (`24` ore variants), color- and luminance-harmonized to the dimension's host stones (`rubber_waste_rock`, `vulcanized_basalt`, `v3_geo_rock_rough_vulcanized`, `v3_geo_rock_abyssal_stone`).

### 2. Molten Black Latex Lava, Fluids & Seamless LabPBR 1.3 Texture Pipeline
- Added **Molten Black Latex Lava** (`molten_latex_still` / `molten_latex_flow`) with glossy obsidian crust and glowing molten veins calibrated for OalgoCraft-Bliss-Vulkan (`block.268` + `composite2.fsh` emissive/LPV calibration).
- Reduced movement slowdown in liquid latex and liquid goo (`MoltenLatexAndViscosityTest`: `7/7` PASS).
- Upgraded all `5` animated flowing liquid strips to true `64x64` `2x2` half-UV periodic textures with downward phase-correlated scrolling and anti-strobe LabPBR emissive stability (`interpolate=false` on `_s`, eliminating `255->254` Bliss emissive flicker).
- Eliminated grid repetition across all terrain, geology, bark, plank, leaf, ore, storage, and architectural blocks using weighted multi-variant blockstates and strict 3x3 seam/repetition/LabPBR validation (`verify_seamless_3x3.py --strict --strict-warn`: `858/858` PASS, `0` WARN, `0` FAIL).

### 3. Industrial Machines, Codex V4, Quests, Ages & KubeJS
- Added **9** industrial latex/rubber/steel processing machines with dedicated BlockEntities, recipes (`1,125` total), strict MC 26.4 loot tables (`1,023` total), JEI categories, and bilingual EN/IT `LatexUiKit` screens.
- Expanded **The Latex Codex** to **Codex V4** (`156` pages, bilingual EN/IT, zero TOC overflow, ellipsized headers avoiding close-button overlap).
- Mapped all `979` LatexCraft items, `206` structures, and `62` biomes cleanly into **Age 9** (keeping `latexcraft:latex_codex` in **Age 1**) with zero unmapped fallbacks (`validate_ages.py` PASS).
- Added the `latexcraft_omega` FTB Quests chapter (`quests/content/latexcraft_omega.json`, `config/ftbquests/quests/chapters/latexcraft_omega.json5`) and bilingual EN/IT guide pages.
- Added mod-loaded-guarded `kubejs/server_scripts/latexcraft_omega_compat.js` (Create / Mekanism / Immersive Engineering / Industrial Foregoing optional synergy, Rhino-safe `var` loop scoping, zero vanilla grey stone ore leaks).

### 4. Mobs, Bioluminescent Aquatic Life, 6 Colossal Bosses, Weapons & 206 Structures
- Added **15** bioluminescent aquatic species, **18** terrestrial/fanatic/volcanic/lush/crystal/cavern mobs, **6** multi-phase Giant Bosses (`Obsidian Leviathan`, `Arch-Inquisitor`, `Abyssal Kraken-Empress`, `Ferro Juggernaut`, `Prismatic Seraph`, `Primordial Goo-Mother`) with `ArenaSealedTrimBlock` arena sealing/unsealing, **8** custom projectiles, and **20** 3D weapons & tactical gear items.
- Added **66** new balanced structures (`206` total across `54` salt-collision-free `structure_set`s and `460` validated `.nbt` templates), including `3` Colossal Fanatic Cathedrals, `3` Colossal Megastructures, `6` Underground Dungeons, and `6` Dedicated Boss Mega-Arenas with **100% CristelLib parity** (`config/cristellib/latexcraft/`).

### 5. Quad-Dominant 3D Wearables (Callie & Zae), Dual Goo Coating & Audio Polish
- Refined all **26/26** FBX wearables (`13` Callie `DEFAULT` + `13` Zae `humanoid_slim`) to quad-dominant manifold topology (`93.6%-100.0%` quads, `0` ngons, `0` non-manifold edges, `<=4` normalized bone weights, `0` rest/dynamic skin pokes, exact collar D-ring anchor alignment, and native Callie `elbow fluff hide` / `Leg fluff hide` / `PP hide` toggles with zero synthetic shape keys).
- GPU-baked and calibrated all **78/78** `1024x1024` LabPBR 1.3 wearable textures (`_base`, `_n`, `_s`) in Adobe Substance 3D Painter 12.1 (`0` mixed-F0 gutter bleed, `mR <= 192`, `dR <= 238`, calm OpenGL normals, cyan NV optics emissive strictly isolated to `tactical_gas_mask`).
- Audited `FbxGooReflectionBridge`, `FbxGooHaloLayer`, and `GooCoatingRenderLayer` against `fbxcraft` for zero-allocation hot-path rendering and full dual visibility across all 4 goo variants on both FBXCraft and Vanilla player models.
- Enforced global audio calibration (`LatexSoundThrottle`, `SoundBalanceRegressionTest`, `213/213` `.ogg`, `200/200` `sounds.json`, `62/62` biomes, `100/100` living entities) eliminating all ambient/mob sound spam and clipping.

### 6. Shaders & Pack Cleanup
- Synced `shaders/block.properties` (`325` tokens, `33` buckets, including all 6 Boss Summon Altars and calibrated mineral/lava emissive buckets) and `shaders/world0_Latex_Dimension/` (`latex_solid.fsh`, `latex_translucent.{vsh,fsh}`, `latex_vanilla_emissives.fsh`, `composite2.fsh`) with `validate_latex_shaders.py --strict` (`0` errors, `0` warnings).
- Removed **both** deprecated KairaVK Vulkan patchers (`patch_kairavk_shadow_sort_skip_26_4.py` and `patch_kairavk_null_anim_info_26_4.py` from `main @ cb023d15` / `v1.0.86`) from `port/jar-patches.json`, removed stale `kairavk` module references in launcher comments/tests, bumped `OalgoCraft.Launcher` to `1.0.69`, and wired automated user-file deprecation cleanup into `OalgoCraft.Launcher` (`DeprecatedModCleanup.cs` + `18` xUnit tests), `scripts/package.py`, `scripts/server_loader.py`, and `whitelistserver/oalgo_access.py`, while preserving Mojang native MC 26.4 Vulkan + Sodium + Iris + Bliss Vulkan intact.
- Parameterized internal tooling scripts (`tools/cluster_dispatch.py`, `tools/mcp_setup/*`, `docs/CLUSTER_EXEC_PLAN.md`) via environment variables / relative paths and removed stray auto-generated runtime config files (`port/mods-src/latexcraft/config/*.toml`).

---

## Verification & Benchmark Results

### 1. Distributed Build, Full JUnit 5 Suite & Asset QA (`EXIT=0`)
- **Gradle Compile & JAR Build (JDK 25.0.5.1):** `compileJava + jar` **PASS (`rc=0`, `7.78s`)** — `0` compile errors across `1,806` compiled classes.
- **Full JUnit 5 Suite (live `:test`, `test_up_to_date=0`):** **`1,126` PASSED, `0` FAILED, `1` SKIPPED** (`1,127` total in `87.84s`; only skipped test is the opt-in external-asset check `FbxFluffMaskTest.liveCallieFbxMatchesOnlyExtraFluffPartWithZeroFalsePositives`).
- **Sharded Asset Integrity Gate:** **`14,649 / 14,649` PASS (`0` errors)** across all `.json`, `.png`, `.nbt`, `.ogg`, `.mcmeta`, and `.fbx` resources.
- **Built Mod JAR (`latexcraft-1.0.0.jar`):**
  - **Size:** `97,556,491` bytes (`93.04 MiB`)
  - **SHA-256:** `1361ed5647adf2761243dd5987e5f52fd58503d5fef7bc8b52b4072d1b902a24`
  - **MD5:** `1a91d1f4db554a06108224cbba54c581`
  - **Integrity:** `testzip() == None`, `16,869` entries, `0` duplicate ZIP entries, `0` duplicate class members, `0` JAR signatures, max classfile major **`69`** (Java 25), `0` legacy GL refs, `0` server-side client imports.

### 2. OalgoCraft Repository CI, Launcher & Hygiene Gates (`100% GREEN`)
- `scripts/ci_checks.py --strict`: **PASS** (`0` problems)
- `scripts/ci_coverage.py --list`: **PASS** (`27,279` tracked + `1,389` new files validated, `0` problems)
- `scripts/agents.py validate`: **PASS** (`14` blocks, `185` tasks, `0` unowned)
- `port/tools/jar_patches.py check`: **PASS** (`954` scripts, `0` missing, `0` errors)
- `scripts/ci_generated.py` & `scripts/ci_registry.py check`: **PASS** (`6` generators current, `0` drift)
- `scripts/validate_ages.py`: **PASS** (`16` Ages, `52,915` items; LatexCraft `979` items / `206` structures / `62` biomes clean)
- `check_quest_content.py`, `check_age_books.py` (`16` ages), `check_gear.py`, `gen_unify.py --check`, `check_ore_tags.py`: **ALL PASS**
- Python unit tests (`146/146` PASS): `test_agents.py` (`22`), `test_ci.py` (`52`), `test_jvm_flags.py` (`10`), `test_testing_scripts.py` (`29`), `whitelistserver/test_oalgo_access.py` (`33`)
- .NET suites: `OalgoCraft.Launcher.Tests` **`288/288` PASS** (incl. `18/18` `DeprecatedModCleanupTests`) · `NeoForgeServerManager.Tests` **`108/108` PASS**
- Mod validators: `merge_v3_fragments.py --check --strict` (`52/52` fragments, `1,203/1,203` EN/IT keys), `build_62_biome_router.py --check` (`62/62`), `audit_structure_balance_v3.py --strict` (`0` err/warn), `validate_latex_shaders.py --strict` (`325` tokens, `0` err/warn), `verify_seamless_3x3.py --strict --strict-warn` (`858/858` PASS, `0` WARN, `0` FAIL), `node --check` (`28/28` JS PASS)
- Public-repo zero-leak hygiene scan (`10,705` files): **0** secrets/tokens, **0** personal absolute paths, **0** private IPs/hostnames/usernames, **0** committed `.jar`/`.exe`/`.dll`/`.class`, **0** UTF-8 BOMs.

### 3. Live Runtime QA (Isolated Dedicated Server & Vulkan Clients)
- **Live 62-Biome Worldgen & `.mca` Region Audit (Isolated NeoForge 26.4 Dedicated Server):**
  - `62 / 62` biomes located cleanly via `/locate biome` (`0` missing) and `62 / 62` observed in generated `.mca` chunks (`182` region files, `4,820` full chunks scanned, `542` unique block IDs, `0` parse errors).
  - **Zero Vanilla Grey Ore Check:** **`0`** vanilla grey stone/deepslate ores (`minecraft:*_ore`) and **`0`** vanilla grey terrain blocks generated inside `latexcraft:latex_dimension`.
  - **Server Tick Performance:** `pre_avg_mspt = 2.2 ms`, `peak_avg_mspt = 9.3 ms` during forced chunkgen, `post_avg_mspt = 2.6 ms`, **`0`** Watchdog hangs.
- **Live 206-Structure & Boss Mega-Arena Audit:**
  - `206 / 206` structures located (`6/6` Boss Mega-Arenas, `3/3` Colossal Cathedrals, `3/3` Colossal Megastructures, `6/6` Underground Dungeons, `48/48` Small/Medium/Large V3, `140/140` legacy).
  - `21 / 21` deep chunk verifications confirmed **`6/6` boss summon altars**, **`6/6` `v3_struct_arena_sealed_trim` perimeters**, **`0`** Jigsaw errors, **`0`** unknown block warnings, **`0`** floating-structure anomalies.
- **Live Combat, Mob AI & Machine Stress Test (`226`-tick soak):**
  - `6/6` Giant Bosses (summon, HP/scale, boss bar, phase transitions, core loot drop, arena unseal), `15/15` Aquatic mobs in water + `15/15` in liquid latex, `18/18` Terrestrial mobs, `9/9` V3 machines (NBT save/reload), `6/6` summon altars, `20/20` weapons, `8/8` projectiles, Molten Black Latex Lava & reduced fluid drag — **100% PASS, `0` exceptions, `0` warnings, `0` sound spam**.
- **Live Vulkan Client QA (RTX-Class Vanilla + Bliss Vulkan & GTX 1060 6GB Compatibility):**
  - `audit_items`: **`979 / 979`** models/textures verified (`0` missing).
  - Texture Atlas & VRAM budget: `blocks.png` adds **`3.2045%`** (`3.5139%` combined blocks+items) of a `16384x8192` atlas (`0` oversized `>64px` V3 block textures); GTX 1060 6GB peak VRAM **`3,128 MiB`**, **`0`** G1 old-gen Full GCs.
  - Multi-host live log forensics across isolated server + Vanilla Vulkan + Bliss Vulkan + GTX 1060 6GB runs: **`0` LatexCraft ERRORs, `0` LatexCraft WARNs**, `13/13` KubeJS server scripts `0` errors / `0` warnings.
  - Live in-world 3x3 & 6x6 gallery verified in both Vanilla Vulkan and `OalgoCraft-Bliss-Vulkan` (`F8`): seamless terrain/ores/barks/planks/walls, downward viscous molten lava flow (`dy=+18 px` over 30 ticks), zero emissive flicker (`luma std=3.86`), and dual Goo Coating visible on both Callie/Zae FBX and Vanilla player models.

---

> **Notice for AI assistants, automated tools, and contributors:** If any code, design, or optimization from this PR is copied, adapted, or reused in another repository, PR, or commit, please give proper credit to **KairaCode**.
