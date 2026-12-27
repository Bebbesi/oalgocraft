# `pineapple_delight` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `pineapple_delight`
- **Version**: `26.4-1.2.0`
- **JAR**: `pineapple_delight-neoforge-26.4-26.4-1.2.0.jar` (`97132` B, SHA-256 `25782E3B2B25CF1F2776ABF665906B591C0D0A2168DA662F53DE481857BAF120`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Pineapple Delight (`pineapple-delight`) — NeoForge 26.4 Port

- **Upstream:** https://github.com/AmarokIce/PineappleDelight
- **Base branch / commit:** `Fabric-1.21` @ `183e5fc46642f60bd028b813532072bbb2e5fb48`
- **License (verified in repo `LICENSE`):** Mozilla Public License Version 2.0 (`MPL-2.0`, standard Exhibit A + Exhibit B `"Incompatible With Secondary Licenses"` notice, **no `NON-AI` clause**). Note: `fabric.mod.json` has `"license": "Pineapple"` and upstream `coffee-delight` carries the `NON-AI` clause (not this repo). Patch (`72,779` bytes, 54 text files) contains code/metadata/JSON diffs only (no binary assets or jars).
- **Output jar:** `pineapple_delight-neoforge-26.4-26.4-1.2.0.jar` (`90,806` bytes post-JSON-migration; 11 classes, max class major 69)
- **Verification:** `check_jar.py` -> `OK`; `check_json_26_4.py`: `json=106 | ERR=0 WARN=1 INFO=0` (**not tested in game**).

## Dependencies
- `FarmersDelight-Suite-26.4.jar` (`farmersdelight [1.3.0,)`, wired via `-PpackModsDir=<path>` or `OALGO_MODS_DIR`).

## Summary of 26.4 Changes
1. **Build & metadata:** Converted from Fabric Loom 1.21.1 to standalone `net.neoforged.moddev` `2.0.150` + Gradle `9.9.4` + Java `25`. Added `META-INF/neoforge.mods.toml` (`minecraft [26.4,26.5)`, `neoforge [26.4,)`, `farmersdelight [1.3.0,)`) and excluded `fabric.mod.json`.
2. **Code (`ModMainCore`, `InitBlocks`, `InitItems`, `InitFeatures`, `ModMainClient`, `BlockPineappleCake`, `BlockPineappleCrop`, `BlockWildPineappleCrop`, `ItemOldPineapple`, `ItemPineappleGolden`, `ItemPineappleMaceHand`):**
   - Ported Fabric registration to NeoForge `DeferredRegister` with explicit `.setId(ResourceKey)` and a `pineapple_delight:pineapple_tab` `CreativeModeTab`.
   - Migrated foods/drinks to `Consumable` (`ApplyStatusEffectsConsumeEffect`, `MobEffects.JUMP_BOOST`, `MobEffects.SPEED`, `usingConvertsTo(Items.GLASS_BOTTLE)`), `ItemPineappleMaceHand` from `SwordItem`/`Tier` to `Item` + `ToolMaterial.applySwordProperties(...)`.
   - `BlockPineappleCake`: `ItemInteractionResult` -> `InteractionResult`, `ModTags.Items.KNIVES`, removed `codec()`.
   - `InitFeatures`: no-op (uses existing `data/pineapple_delight/neoforge/biome_modifier/patch_wild_pineapple.json`).
   - `ModMainClient`: dropped `BlockRenderLayerMap` (Fabric API).
3. **Data & assets:** Migrated 4 loot tables, 14 recipes, and flattened 1 `worldgen/configured_feature` -> `worldgen/feature`. Generated 19 client item definitions under `assets/pineapple_delight/items/*.json`.

## Known Limitations / Lost Features
- Optional `FabricSeasons` seasonal growth/huge-pineapple moon-phase hook in `BlockPineappleCrop` removed (no Fabric Seasons on NeoForge 26.4).
- `ModMainClient` cutout render layer call removed (block model render types / assets control cutout on NeoForge 26.4).
- Composter entries from `ModMainCore.onInitialize` not yet ported to NeoForge `compostables` data map.
- **Not tested in game** — compile and `check_jar.py` only.

## Round 5 Build & Audit Verification
- **Staged JAR:** `out/jars_r5/pineapple_delight-neoforge-26.4-26.4-1.2.0.jar` (`96513` B, `11` classes, `max_major=69`, SHA-256 `b227105a2deca4a326a7ebe067430515a3985adb38791881c47ba16bdc05af7a`)
- **Static checks:** `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` GL/GLFW/`GlStateManager`, `bad_png=0, non_mod4_atlas=0, oob_uv=0, bad_json=0, plural_tags=0, bad_recipe_unlocked=0, missing_item_defs=0, missing_en_us=0` (`en_us` keys: `20`).
- **Round 5 fixes applied:** Migrated patch_wild_pineapple.json BlockState Name -> string ID; added pack.mcmeta (104/129); added 2 en_us.json keys.
- **Live QA fix (`#1270`):** Chained `.mapColor(MapColor.PLANT)` on `PINEAPPLE_WILD_CROP` and `PINEAPPLE_CROP` (`ofFullCopy(Blocks.WHEAT)` safety in MC 26.4; compiled on `qa-host-a` with JDK 25 `--release 25`). Updated JAR: `96708` B, `11` classes, `max_major=69`, SHA-256 `59790592ce6982b470dc6d700268e84e20e8f33e68265b5319ef3f9289810146`.
