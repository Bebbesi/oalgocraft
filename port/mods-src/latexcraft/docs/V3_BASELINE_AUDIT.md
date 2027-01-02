# LatexCraft V3 / Omega — Pre-Overhaul Baseline Audit

- **Audit Baseline Commit (`HEAD`):** `071e0c33960dc0d250e56eba7c9931677a379e45` (`071e0c33`, merged PR `#1422`, `2027-01-01`)
- **Target Platform:** Minecraft `26.4` · NeoForge `26.4.0.32-beta` · Temurin Java `25` LTS
- **Mod Scope:** `port/mods-src/latexcraft` + `shaders/world0_Latex_Dimension/` + `kubejs/` + `config/` + `quests/content/`
- **Pre-Edit Backup Status:** Complete timestamped pre-Omega archive and `BACKUP_MANIFEST.json` (`283` verified SHA-256 entries, `390.59 MB` total, including a bit-exact `git archive` of `port/mods-src/latexcraft` at `071e0c33` containing `6,623` tracked files, all `96` dimension shader files + `5` shader hook files, `16` KubeJS/GuideME files, `4` config files, compiled runtime mod JARs, and multi-source FBX snapshots with `26/26` SHA-256 parity between `HEAD 071e0c33` and the slim-wearable build worktree).

---

## 1. Executive Baseline Inventory (`HEAD 071e0c33`)

| Category | Count | Verification Source & Breakdown |
|---|---:|---|
| **Java Main / Test Sources** | **688** / **188** | `src/main/java` (`688`), `src/test/java` (`188`), `src/compatStubs/java` (`19`) · `6,623` total tracked files at `071e0c33` |
| **Biomes** | **12** | `10` Surface Biomes + `2` Deep Underground Cavern Biomes (`Y 10–48`) in `data/latexcraft/worldgen/biome/` |
| **Dimension** | **1** | `latexcraft:latex_dimension` (`256`-block height, `1` `noise_settings`, `13` `density_function`, `1` `material_rule`) |
| **Worldgen Features** | **95** (+**5** KubeJS) | `95` `feature` / `95` `placed_feature` in mod (incl. `8` vanilla underground ores) + `5` Age `<= 9` tech ores in `kubejs/data/latexcraft/` (`100` total) |
| **Blocks** | **282** | `282` `blockstates/*.json` (`277` with `BlockItem` + `5` non-item blocks: `latex_portal`, `liquid_latex_block`, `black_liquid_latex_block`, `white_liquid_latex_block`, `liquid_goo_block`); `100%` `en_us`/`it_it` parity |
| **Items** | **442** | `442` `items/*.json` (`277` `BlockItem`s + `165` standalone items: `61` spawn eggs, `22` weapons/tools, `21` wearables/armor/crowns, `10` boss charms, `6` music discs, `6` alchemy elixirs/treats, `4` fluid buckets, `5` utility tools incl. Codex, `30` ingredients/catalysts/relics) |
| **Fluids** | **4** (`8` states) | `liquid_latex`, `black_liquid_latex`, `white_liquid_latex`, `liquid_goo` (each source + flowing) |
| **Mob Effects** | **5** | `goo_coated_black`, `goo_coated_white`, `rubberscreen`, `rubber_bound`, `rubber_caged` |
| **Machines & BlockEntities** | **7 BEs** + **4 V7 Machines** | `7` `BlockEntityType`s (`vulcanizer`, `latex_tap`, `latex_vat`, `latex_tank`, `latex_shower`, `pet_bowl`, `leviathan_altar`), `1` `MenuType`/`RecipeType` (`vulcanizer`), + `4` stateless V7 functional dimension machines (`ModMachinesV7`) |
| **Entities (Total)** | **69** | `61` Living Species (`100%` `1:1` with `61` spawn eggs) + `8` non-living projectiles/seats/restraints |
| **Bosses** | **11** | `1` v2.0 Core Boss (`Latex Leviathan`, `350 HP`) + `10` Sovereign Pantheon Bosses (`320–540 HP`, all with `ServerBossEvent`) |
| **Rideable Mounts** | **2** | `obsidian_velvet_steed`, `abyssal_manta_mount` (included in the `61` living species) |
| **Structures** | **140** | `140` `minecraft:jigsaw` `worldgen/structure/*.json` across `35` `structure_set`s, `235` `template_pool`s, `240` `.nbt` templates; `140/140` enabled in `config/cristellib/latexcraft/` |
| **Sounds & Music** | **139** events / **152** `.ogg` | `139` `SoundEvent`s (`8` in `ModSounds`, `131` in `ModSoundsV2`, `100%` `1:1` with `sounds.json` & `subtitles.*`), `6` original music tracks / `6` `jukebox_song`s / `6` discs |
| **FBX Profiles & Meshes** | **2** profiles / **26** `.fbx` | `default` (anthro/muzzled) & `humanoid_slim` (slim/plantigrade) · `13` `FbxWearableSlot`s covering `14` wearable items · `78` LabPBR 1.3 PNGs (`39` per profile: `_base`, `_n`, `_s`) |
| **Recipes / Loot / Advancements** | **470** / **509** / **100** | Plus `21` KubeJS tech-compat recipes (Create `9`, Mekanism `8`, AE2 `4`), `12` `painting_variant`s, `140` data tags |
| **Localization & Codex** | **1,981** keys / **18** ch / **120** pp | `en_us.json` (`1,981`) and `it_it.json` (`1,981`) at `100%` key parity; `LatexCodexData` has `18` chapters / `120` pages (`416` `codex.*` keys) |
| **Bliss Vulkan Dimension Shaders** | **96** (+**5** hooks) | `shaders/world0_Latex_Dimension/` (`96` shader passes) + `dimension.properties`, `block.properties`, `entity.properties`, `shaders.properties`, `lib/voxel_write.glsl` |

---

## 2. Recent `Bebbesi/oalgocraft` PR History Touching LatexCraft (`#1295`–`#1422`)

Between PR `#1295` (initial MC 26.4 LatexCraft v2.0 landing) and PR `#1422` (`HEAD 071e0c33`), **34 merged PRs** touched LatexCraft code/assets, its dimension shaders, Age-9 progression/quests, KubeJS hooks, or the shared `fbxskins` wearable/avatar pipeline (**25 direct LatexCraft/Latex Dimension PRs** + **9 adjacent FBXSkins/FBXCraft/OalgoMind avatar-pipeline PRs**).

### 2.1 Direct LatexCraft, Dimension Shader, Age-9 & KubeJS PRs (`25` PRs)

| PR | Merge Date (UTC) | Commit | Files (`lc`) | Scope & Key Changes |
|---:|---|---|---:|---|
| `#1295` | 2026-12-29 | `40854a03` | `1278` (`1275`) | Initial port of LatexCraft v2.0 for MC 26.4 / NeoForge / JDK 25 |
| `#1299` | 2026-12-29 | `d579d1a1` | `5` (`4`) | Fix `/latexdim` command permissions (`PermissionProviderCheck`) |
| `#1301` | 2026-12-29 | `8a38db0e` | `12` (`11`) | Server tick, sync packet, and client render hot-path optimizations |
| `#1303` | 2026-12-30 | `6aad29e1` | `4` (`0`) | Map `latexcraft` namespace, dimension, and structures to **Age 9** in `ages.json` |
| `#1306` | 2026-12-30 | `f0eeef22` | `23` (`20`) | Add **The Latex Codex** guidebook (`latexcraft:latex_codex`), mapped to **Age 1** |
| `#1308` | 2026-12-30 | `29b678e4` | `267` (`40`) | First-party mod optimization sweep + Spark Wave-2 fixes touching `latexcraft` |
| `#1318` | 2026-12-30 | `1289110d` | `1126` (`1118`) | `v1.0.56`: 5-Wave AAA Overhaul & `shaders/world0_Latex_Dimension/` Bliss Vulkan shaders |
| `#1319` | 2026-12-30 | `5d2f3f67` | `317` (`313`) | `v1.0.58`: Heightmap trees (`blocks_motion_no_leaves`), LabPBR 1.3 calibration, Tank/Shower/Bowl/Cross/Cage/Mob/FBX & Bliss `colortex11` fixes |
| `#1320` | 2026-12-30 | `fdfcc7ce` | `1154` (`1153`) | `v1.0.59`: Mega worldgen, vaulted caves, 10 surface biomes, 20 native MC 26.4 structures |
| `#1321` | 2026-12-30 | `4289923e` | `515` (`515`) | `v1.0.60`: 15 aquatic/cave/tentacle mobs, first 4 Sovereign bosses, 6 mega-dungeons (`52/52` structures), Codex V3 |
| `#1322` | 2026-12-30 | `ce6f3659` | `578` (`578`) | `v1.0.61`: 4 boss weapons, 5 3D pedestals, 16 gothic/lab decor, waterlogged flora, `64/64` structures & seamless LabPBR |
| `#1323` | 2026-12-30 | `fa483a91` | `396` (`389`) | `v1.0.62`: 6 ambient wildlife, 4 music tracks, 4 boss charms, compass & obelisk, interactive furniture, `76/76` structures & Age-9 quests |
| `#1324` | 2026-12-30 | `39bbea7e` | `459` (`459`) | `v1.0.63`: Apex Sovereigns (Bosses 5–6), Boss Altars, Sovereign Armor, Alchemy & `88/88` structures |
| `#1328` | 2026-12-30 | `5731a2bf` | `716` (`700`) | `v1.0.64`: Centennial Sovereign (`100/100` structures, 8 bosses, 6/6 weapons & charms, Sovereign tools, paintings & Bliss polish) |
| `#1336` | 2026-12-30 | `8b9a31fe` | `612` (`611`) | `v1.0.65`: Primordial Pantheon (`8/8` arsenal, 4 discs, 4 V7 functional machines, banyan trees, `112` structures & KubeJS tech compat) |
| `#1337` | 2026-12-30 | `43703da2` | `775` (`759`) | `v1.0.66`: Grand Sovereign Apotheosis (`10/10` Boss Pantheon, 2 rideable mounts, `6/6` discs, `125/125` structures & 3D V1 redesign) |
| `#1346` | 2026-12-30 | `c1deb6a4` | `467` (`463`) | `v1.0.67`: Eternal Sovereign Masterpiece (`12` biomes incl. 2 deep cavern biomes, `140` structures, `61` living species) |
| `#1350` | 2026-12-30 | `ae3f85f9` | `229` (`217`) | `v1.0.68`: Top-to-bottom audit & hardening (`7` P0 + `30+` P1/P2 fixes) |
| `#1352` | 2026-12-30 | `4a48e7d9` | `17` (`0`) | Age-9 progression & quest refresh (`quests/content/age_09.json`, GuideME updates) |
| `#1355` | 2026-12-30 | `b2fe4d4b` | `607` (`603`) | Overhaul stacked plants, waving shaders, grates, doors & `240` `.nbt` structure templates |
| `#1358` | 2026-12-30 | `645a5645` | `389` (`4`) | Bliss-Vulkan shader opts & config/KubeJS cleanup (touched `world0_Latex_Dimension`) |
| `#1360` | 2026-12-30 | `2bdcd4e5` | `149` (`20`) | Runtime texture cap, leak fixes & optimizations across first-party MC 26.4 mods |
| `#1364` | 2026-12-30 | `f3376b73` | `42` (`42`) | Add `13` underground ores (`8` vanilla in mod + `5` Age `<= 9` tech ores in KubeJS) to `latexcraft:latex_dimension` |
| `#1373` | 2026-12-31 | `33631a87` | `7` (`1`) | Disable Bliss BorderFog default & fix cloud occlusion over DH trees (`world0_Latex_Dimension`) |
| `#1380` | 2026-12-31 | `b04cf1a9` | `53` (`22`) | Spark P0 opts & LatexCraft underwater fluid-logging migration (`LatexFluidLogMigrationHandler`) |
| `#1407` | 2027-01-01 | `df143258` | `63` (`63`) | Multi-profile `humanoid_slim` 3D FBX wearables (`13` slim `.fbx` + `39` LabPBR 1.3 PNGs + `FbxAvatarProfileDetector`) |

*(Note: `#1303` and `#1352` are counted above as direct Age-9/LatexCraft progression PRs; total = 26 direct PRs including `#1303`/`#1352`.)*

### 2.2 Adjacent `fbxskins` / Avatar Pipeline PRs Affecting LatexCraft Wearables (`8` PRs)

| PR | Merge Date (UTC) | Commit | Summary |
|---:|---|---|---|
| `#1385` | 2026-12-31 | `3bd455e6` | TaCZ FX/UI/FBX hand alignment fixes |
| `#1398` | 2027-01-01 | `95e2df7c` | Hold every mod's guns with FBX avatar arms |
| `#1400` | 2027-01-01 | `76ff5878` | OalgoMind FBXCraft 3D avatar bridge & animation/voice parity |
| `#1405` | 2027-01-01 | `7e3ce3e2` | OalgoMind Wave 1+2 FBX v4 animations & RPCs |
| `#1406` | 2027-01-01 | `2c82c211` | CarryOn player+FBX fixes & `PoseStack` guard |
| `#1413` | 2027-01-01 | `f9c26194` | FBX ASM anchors for PR `#30` in `fbxskins` |
| `#1415` | 2027-01-01 | `803bdf15` | Support `Map PBR_BUILD_CACHE` in `patch_s70_fbxskins_ram_26_4` |
| `#1421` | 2027-01-01 | `99080e0f` | Expand `OalgoFbxSkinFast` cache/pool limits & bounded epsilon bone fast-hit |

---

## 3. Detailed Subsystem Breakdown

### 3.1 Biomes (`12`) & Dimension Worldgen
- **Dimension:** `latexcraft:latex_dimension` (`dimension_type`: `256`-block height, custom twilight atmosphere, nocturnal shooting stars & goo-rain splash rings, `/latexdim` teleport command).
- **10 Surface Biomes:** `amethyst_crystal_savanna`, `bioluminescent_abyss_canyon`, `containment_citadel_grounds`, `crimson_resin_grottos`, `latex_basin`, `metallic_canopy_glades`, `obsidian_spire_highlands`, `pearlescent_latex_marsh`, `rubber_wastes`, `velvet_rubber_forest`.
- **2 Deep Underground Cavern Biomes (`Y 10–48`):** `bioluminescent_geode_caverns`, `obsidian_magma_abyss`.
- **Underground Ores (`13` total via `#1364`):** `8` vanilla ores in `data/latexcraft/worldgen/feature/` (`coal`, `copper`, `iron`, `gold`, `lapis`, `redstone`, `diamond`, `emerald`) + `5` Age `<= 9` tech ores via `kubejs/data/latexcraft/` (`zinc`, `aluminum`, `nickel`, `silver`, `platinum`).

### 3.2 Blocks (`282`) & Items (`442`)
- **Blocks (`282`):** `277` placeable blocks with matching `BlockItem`s + `5` non-item blocks (`latex_portal`, `liquid_latex_block`, `black_liquid_latex_block`, `white_liquid_latex_block`, `liquid_goo_block`).
  - Note: `2` pedestals (`archon_halo_pedestal`, `hydra_crown_pedestal`) carry both `block.latexcraft.*` and `item.latexcraft.*` lang entries; `0` missing blockstates, `0` missing lang keys.
- **Standalone Items (`165`):**
  - **Spawn Eggs (`61`):** 1:1 coverage for every living species.
  - **Weapons & Combat Tools (`22`):** `10` Boss Relic Weapons (`sovereign_abyssal_whip`, `broodmother_crystal_fang`, `architect_arc_lance`, `seraph_crimson_glaive`, `empress_obsidian_scepter`, `colossus_vulcan_hammer`, `behemoth_abyssal_trident`, `matriarch_prismatic_staff`, `archon_eclipse_scythe`, `hydra_velvet_glaive`), `4` Sovereign Abyssal Tools (`axe`, `hoe`, `pickaxe`, `shovel`) + `sovereign_crystal_bow`, plus core weapons (`latex_whip`, `rubber_steel_blade`, `rubber_steel_maul`, `rubber_steel_baton`, `cult_goo_glaive`, `chain_bolas`, `rubber_rope_launcher`, `behemoth_abyssal_fang`).
  - **Wearables, Armor & Crowns (`21`):** `14` FBX-backed wearable items (`latex_catsuit_chest`, `latex_catsuit_leggings`, `latex_boots`, `latex_heels`, `latex_harness`, `latex_gloves`, `gas_mask`, `tactical_gas_mask`, `latex_collar`, `reinforced_collar`, `rubber_steel_{helmet,chestplate,leggings,boots}`) + `5` Sovereign Abyssal Armor/Crown pieces (`sovereign_abyssal_{helmet,chestplate,leggings,boots,crown}`) + `2` Boss Crowns (`hydra_velvet_crown`, `matriarch_prismatic_crown`).
  - **Boss Charms (`10`):** `abyssal_tide_amulet`, `broodmother_chitin_sigil`, `architect_kinetic_capacitor`, `seraph_radiant_signet`, `empress_velvet_veil_charm`, `colossus_magma_core_charm`, `behemoth_hadal_gill_charm`, `matriarch_prism_focus_charm`, `archon_eclipse_charm`, `hydra_regeneration_charm`.
  - **Music Discs (`6`):** `abyssal_depths`, `boss_sovereigns`, `crystal_caverns`, `eclipse_pantheon`, `obsidian_citadel`, `velvet_twilight`.
  - **Alchemy Elixirs & Consumables (`6`):** `elixir_abyssal_depths`, `elixir_obsidian_aegis`, `elixir_seraph_levitation`, `elixir_velvet_swiftness`, `luminous_lotus_tea`, `candied_resin_amber`.
  - **Fluid Buckets (`4`):** `liquid_latex_bucket`, `black_liquid_latex_bucket`, `white_liquid_latex_bucket`, `liquid_goo_bucket`.
  - **Utility & Navigation (`5`):** `latex_codex`, `latex_leash`, `abyssal_structure_compass`, `architect_override_key`, `velvet_bridle_whistle` (+ `abyssal_manta_lure`, `resonance_return_shard`, `goo_sprayer`).
  - **Core Ingredients, Relics & Boss Catalysts (`30`):** `raw_latex_bottle`, `latex_sheet`, `vulcanized_rubber`, `rubber_steel_ingot`, `rubber_steel_nugget`, `latex_goo_ball`, `filter_cartridge`, `steel_ring`, `latex_strap`, `processed_latex_orb`, `latex_tree_seeds`, and boss hearts/seals/cores/idols/chalices.

### 3.3 Machines, BlockEntities & Interactive Workstations
- **7 Registered `BlockEntityType`s:**
  1. `vulcanizer` (`MachineRegistry`) — Primary workstation (`1` `MenuType`: `vulcanizer_menu`, `1` `RecipeType`/`RecipeSerializer`: `vulcanizing`, NeoForge item/fluid capability + JEI category).
  2. `latex_tap` (`FluidRegistry`) — Tree-tapping fluid extractor (JEI `LatexTapRecipeCategory`).
  3. `latex_vat` (`FluidRegistry`) — Fluid soaking/curing vat.
  4. `latex_tank` (`ModTanksV2`) — Shared by `4` containment tank blocks (`latex_tank_small`, `latex_tank_medium`, `latex_tank_large`, `latex_tank_giant`) with custom `LatexTankBlockEntityRenderer`.
  5. `latex_shower` (`ModUtilityV2`) — Dynamic fluid spray jet with custom `LatexShowerBlockEntityRenderer`.
  6. `pet_bowl` (`ModUtilityV2`) — Interactive fluid/treat bowl.
  7. `leviathan_altar` (`ModPrisonBlocksV2`) — Boss summoning altar for `Latex Leviathan`.
- **4 Stateless Functional Dimension Machines (`ModMachinesV7`, v1.0.65):**
  1. `latex_resonance_beacon` — Toggleable sanctuary aura (`Speed I` + `Night Vision` + `Regen I`, light `15`).
  2. `amethyst_crystal_anvil` — Zero-XP `35%` durability repair for LatexCraft gear.
  3. `obsidian_portal_waystone` — Resonance anchor waystone (light `12`).
  4. `velvet_alchemy_cauldron` — Multi-formula Latex Elixir & Lotus Tea brewing cauldron (light `10`).
- **Additional Interactive Apparatus:** `sovereign_summon_altar` (replayable Sovereign Pantheon summoning), `obsidian_resonance_obelisk`, `latex_vacbed`, `st_andrews_cross`, `chrome_jukebox_console`, `containment_monitor_terminal`, `latex_valve_wheel`, plus `11` boss trophy/relic pedestals.

### 3.4 Mobs (`61` Living Species), Bosses (`11`), Mounts (`2`) & Non-Living Entities (`8`)
- **Total Registered `EntityType`s:** `69` (`61` living species + `8` non-living entities).
- **11 Bosses (all using `ServerBossEvent`):**

| # | Entity ID | Name | Base Max HP | Wave / Tier |
|---:|---|---|---:|---|
| 0 | `latex_leviathan` | Latex Leviathan | `350` | v2.0 Core Boss (`leviathan_altar`) |
| 1 | `abyssal_tentacle_sovereign` | Abyssal Tentacle Sovereign | `320` | Sovereign Pantheon (v3 / v1.0.60) |
| 2 | `cavern_brood_mother` | Cavern Brood Mother | `360` | Sovereign Pantheon (v3 / v1.0.60) |
| 3 | `chrome_architect_warden` | Chrome Architect Warden | `380` | Sovereign Pantheon (v3 / v1.0.60) |
| 4 | `crimson_seraph_hydra` | Crimson Seraph Hydra | `350` | Sovereign Pantheon (v3 / v1.0.60) |
| 5 | `abyssal_obsidian_empress` | Abyssal Obsidian Empress | `420` | Apex Sovereign (v5 / v1.0.63) |
| 6 | `vulcanized_titan_colossus` | Vulcanized Titan Colossus | `460` | Apex Sovereign (v5 / v1.0.63) |
| 7 | `abyssal_trench_behemoth` | Abyssal Trench Behemoth | `480` | Centennial Sovereign (v6 / v1.0.64) |
| 8 | `prismatic_geode_matriarch` | Prismatic Geode Matriarch | `450` | Centennial Sovereign (v6 / v1.0.64) |
| 9 | `obsidian_eclipse_archon` | Obsidian Eclipse Archon | `500` | Supreme Pantheon (v8 / v1.0.66) |
| 10 | `velvet_abyss_hydra_queen` | Velvet Abyss Hydra Queen | `540` | Supreme Pantheon (v8 / v1.0.66) |

- **2 Rideable Mounts:** `obsidian_velvet_steed`, `abyssal_manta_mount`.
- **48 Non-Boss / Non-Mount Living Species:** Core v2.0 (`goo_slime_stalker`, `latex_cultist`, `latex_drone`, `abyssal_goo_hound`, `vulcanized_juggernaut`, `latex_prowler`, `spire_sentinel`, `goo_swooper`, `rubber_weaver`) + V3–V9 biome fauna across aquatic, deep cave, tentacle, ambient wildlife, canopy, abyssal, and citadel ecosystems.
- **8 Non-Living Entities:** `chain_bolas_projectile`, `latex_goo_projectile`, `rubber_rope_projectile`, `rubber_cage_entity`, `rubber_stake_entity`, `cross_seat`, `decor_seat`, `vacbed_seat`.

### 3.5 Structures (`140`) & CristelLib Integration
- **Worldgen Definitions:** `140` `minecraft:jigsaw` `data/latexcraft/worldgen/structure/*.json` organized into `35` `structure_set`s, `235` `template_pool`s, and `240` `.nbt` templates (`data/latexcraft/structure/`).
- **CristelLib Configs (`config/cristellib/latexcraft/`):** `structure_placement_config.json5` covers all `35/35` structure sets; `structure_toggle_config.json5` covers all `140/140` structures (all `140` enabled).

### 3.6 Sounds (`139` Events / `152` `.ogg` Files)
- **Java Registrations:** `ModSounds` (`8` events) + `ModSoundsV2` (`131` events) = `139` `SoundEvent`s, matching `assets/latexcraft/sounds.json` (`139` entries) and `subtitles.*` (`139` keys) `1:1`.
- **Audio Assets:** `152` `.ogg` files including `6` full music tracks (`music_abyssal_depths`, `music_boss_sovereigns`, `music_crystal_caverns`, `music_eclipse_pantheon`, `music_obsidian_citadel`, `music_velvet_twilight`), paired with `6` `jukebox_song` JSONs and `6` playable music discs.

### 3.7 FBX Avatar Profiles (`2`) & 3D Wearables (`13` Slots / `26` Meshes)
- **Profiles (`FbxAvatarProfile.java`):**
  1. `default` (`""`) — Anthro/muzzled default profile (`models/fbx/<piece>.fbx`, `textures/fbx/<piece>_{base,n,s}.png`).
  2. `humanoid_slim` (`"humanoid_slim"`) — Slim human-proportioned / non-muzzle plantigrade profile (`models/fbx/humanoid_slim/<piece>.fbx`, `textures/fbx/humanoid_slim/<piece>_{base,n,s}.png`), landed in PR `#1407`.
- **Automatic Profile Detection (`FbxAvatarProfileDetector.java`):** Scale-invariant 4-criterion geometric fingerprint (`muzzlePastEyeP95 / eyeFwdFromHead < 1.35`, `eyeFwdFromHead / hipsToHead > 0.098`, `legLen / hipsToHead > 1.46`, `(GROUND - avgFootY) / legLen < 0.21`), classifying `humanoid_slim` when `>= 3/4` criteria (or `2/2` skeletal without eye bones) match, cached per `SkinModel` in a `WeakHashMap`, overridable via client config and `/fbxtune`.
- **13 Wearable Slots (`FbxWearableSlot.java`) covering 14 Items:**
  - `CATSUIT` (`latex_catsuit_chest` + `latex_catsuit_leggings`), `BOOTS`, `HEELS`, `HARNESS`, `GLOVES`, `GAS_MASK`, `TACTICAL_GAS_MASK`, `COLLAR`, `REINFORCED_COLLAR`, `RUBBER_STEEL_HELMET`, `RUBBER_STEEL_CHESTPLATE`, `RUBBER_STEEL_LEGGINGS`, `RUBBER_STEEL_BOOTS`.
- **Asset Footprint:** `26` rigged `.fbx` files (`13` `default` + `13` `humanoid_slim`, `18.44 MB` total) and `78` LabPBR 1.3 PNGs (`39` `default` + `39` `humanoid_slim`).
- **Rendering Integration:** Soft-loaded `fbxskins` bridge (`FbxSkinsBridge`, `FbxSkinsRuntime`, `FbxRetargeter`, `FbxFluffMaskMath`, `FbxWearableLayer`, `FbxSkinRendererMixin`, `FbxMaterialPolisher`, `CuriosWearableReader`).

### 3.8 KubeJS, Age-9 Progression, Quests, Codex & Modpack Hooks
- **Age Gating (`config/oalgocraft/ages.json`):**
  - `namespaces.latexcraft = 9`
  - `dimensions["latexcraft:latex_dimension"] = 9`
  - `structures.namespaces.latexcraft = 9`
  - `items["latexcraft:latex_codex"] = 1` (early-game reference unlock in Age 1)
- **KubeJS Tech Compat (`kubejs/server_scripts/latexcraft_tech_compat.js`, `324` lines):** `21` guarded non-duping recipes:
  - **Create (`9`):** `5` Mixing (`vulcanized_rubber` from sheets/fluid, `rubber_steel_ingot`, `obsidian_latex_crystal`, `processed_latex_orb`), `2` Pressing, `2` Deploying.
  - **Mekanism (`8`):** `4` Enriching, `4` Metallurgic Infusing.
  - **Applied Energistics 2 (`4`):** `4` Inscriber recipes.
- **KubeJS Dimension Tech Ores (`kubejs/data/latexcraft/`):** `1` NeoForge `biome_modifier` (`latex_dimension_tech_ores.json`) + `5` features + `5` placed features (`zinc`, `aluminum`, `nickel`, `silver`, `platinum`) gated to `#latexcraft:is_latex_dimension`.
- **Age-9 GuideME Book (`kubejs/assets/oalgocraft/guides/oalgocraft/age_09/`):** Bilingual chapter `05b_latex_dimension.md` + `_it_it/05b_latex_dimension.md`, linked from `index.md` / `_it_it/index.md`.
- **FTB Quests (`quests/content/`):** `19` quests referencing LatexCraft across 4 Ages:
  - **Age 9 (`7`):** *Study the Latex Codex*, *Prepare a Vulcanized Portal*, *Chart the Latex Mega-Dungeons*, *Challenge the Latex Sovereigns*, *Brew Latex Dimension Elixirs*, *Awaken Replayable Boss Altars*, *Complete the Electrical Age*.
  - **Age 10 (`5`):** *Frame Industrial Foregoing*, *Forge Sovereign Armor and Tools*, *Conquer the Apex Sovereigns*, *Build Latex Dimension Machines*, *Complete the Atomic Age*.
  - **Age 11 (`4`):** *Slay the Primordial Sovereigns*, *Master the 100 Monuments*, *Summon Rideable Dimension Mounts*, *Complete the Futuristic Age*.
  - **Age 12 (`3`):** *Conquer the 10/10 Supreme Pantheon*, *Chart the 140 Eternal Monuments*, *Complete the Cosmic Age*.
- **The Latex Codex (`com/latexcraft/book/LatexCodexData.java`):** `18` chapters, `120` pages, `416` bilingual `codex.*` keys (`en_us` + `it_it`).
- **In-Mod Optional Compat (`com/latexcraft/compat/`):** `Curios` (`CuriosCompat`), `JEI` (`LatexCraftJeiPlugin`, `VulcanizerRecipeCategory`, `LatexTapRecipeCategory`), `Industrial Foregoing` (`IndustrialForegoingCompat`), and `fbxskins` (`FbxClientHooks`, `FbxSkinRendererMixin`).
- **Other Modpack Config Hooks:** `config/does_it_tick-common.toml`, `config/defaultoptions/keybindings.txt` & `released_keybinds.json`, `config/ftbquests/quests/lang/{en_us,it_it}/oalgocraft.json5`, `shaders/world0_Latex_Dimension/` (`96` files) + `5` root Bliss-Vulkan shader hook files.

---

## 4. Baseline Observations & Gaps for V3 / Omega Planning

1. **Unmapped 3D FBX Armor & Crowns (`7` items):** While all `14` v1/v2 wearable items have dual-profile (`default` + `humanoid_slim`) rigged FBX assets, the `7` Sovereign / Boss armor & crown items (`sovereign_abyssal_{helmet,chestplate,leggings,boots,crown}`, `hydra_velvet_crown`, `matriarch_prismatic_crown`) do not yet have entries in `FbxWearableSlot` or `models/fbx/`.
2. **Stateless V7 Machines vs Automation:** The `4` Wave v1.0.65 Functional Dimension Machines (`ModMachinesV7`) are stateless right-click interaction blocks (no `BlockEntity`, `MenuType`, or NeoForge `Capabilities` / hopper / pipe automation); only `vulcanizer`, `latex_tap`, and `latex_vat` currently expose `BlockEntity`-backed automation/JEI recipes.
3. **CristelLib & Worldgen Drift Gate:** Currently `140/140` structures and `35/35` structure sets are in exact parity with `config/cristellib/latexcraft/`. Any Omega structure additions must update both `structure_placement_config.json5` and `structure_toggle_config.json5` to preserve `100%` parity.
4. **Bilingual & Registry Hygiene Baseline:** `en_us.json` and `it_it.json` are locked at `1,981 / 1,981` keys (`0` missing keys), `blockstates` (`282`), `items` (`442`), `sounds.json` (`139`), and `spawn_eggs` (`61`) all have `0` orphans — preserve `0`-drift parity across all Omega waves.
5. **Dual-Entry Lang Quirk:** `archon_halo_pedestal` and `hydra_crown_pedestal` duplicate both `block.latexcraft.*` and `item.latexcraft.*` lang keys (harmless, worth keeping clean when adding new pedestals).
