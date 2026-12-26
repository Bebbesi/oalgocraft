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
