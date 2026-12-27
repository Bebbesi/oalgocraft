# `twigs` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `twigs`
- **Version**: `3.1.0`
- **JAR**: `twigs-neoforge-26.4-3.1.0.jar` (`2763802` B, SHA-256 `277150FD11F036B0B4BDAF0B4741B1B6A6CE93D477F13DB46CDB39A50C4F1515`)
- **Owning Suite**: `Decor-Furniture-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Twigs (`twigs`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/N1nn1/twigs` (branch `main` @ `0021082`)
- **License:** `All Rights Reserved` — **private local/LAN co-op use only; patch documentation only (no redistributed assets or JARs).**
- **Mod ID & Version:** `twigs` `3.1.0`
- **Declared Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)`
- **Target Stack:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Gradle `9.9.4`, ModDevGradle `2.0.150`, Java `25` (`--release 25`, bytecode major `69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`/`net/fabricmc`)
- **Built Artifact:** `twigs-neoforge-26.4-3.1.0.jar` (`2,771,395` B, `61` classes, `max_major=69`, `SHA-256: 045C8CC5763C3955516F51D2C546F4DFEF239BA99F3B9BE29070DA2527845C78`)
- **Verification:**
  - `verify_jar.py --skip-links`: `PASS` (`61` classes, `max_major=69`, `errors=0`, `warnings=0`)
  - Static audit: `gl=0`, `fab=0`, `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `bad_mcmeta=0`, `boms=0`, `leg_loot=0`, `leg_rec=0`, `leg_adv=0`, `legacy_dirs=[]`
  - Language & item defs: `260` `assets/twigs/items/*.json`, `271` `en_us.json` keys (`0` missing)
  - Tested in game: **No** (static bytecode, manifest, schema, and asset verification only).

## Summary of Changes
- **Build & metadata:** Replaced Fabric Loom with `net.neoforged.moddev` `2.0.150` / Gradle `9.9.4` / Java `25` (`--release 25`), added `META-INF/neoforge.mods.toml` and `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`), excluded `com/ninni/twigs/data/**`, `.cache/**`, and `fabric.mod.json`.
- **Entrypoint & client:** Ported `Twigs` (`@Mod`, `RegisterEvent` across all 11 registries, `BuildCreativeModeTabContentsEvent`) and `TwigsClient` (`@EventBusSubscriber(Dist.CLIENT)` registering `PARTICLE_PROVIDER` and `ENTITY_RENDERER` via `ClientRegistries`).
- **Registries & blocks/items/entities:**
  - Converted `TwigsSoundEvents` to `ResourceKey<BlockSoundSet>` + 20 `data/twigs/block_sound_set/*.json` definitions.
  - Converted `TwigsBlocks` and `TwigsItems` to delayed `RegisterEvent` registration with `.setId(ResourceKey)` and `.useBlockDescriptionPrefix()`, migrated `SoundType` -> `BlockSoundSets`, `PushReaction.NORMAL`/`PUSH_ONLY`/`DESTROY` -> `PUSH_PULL`/`PUSH`/`POPPED`, `WeatheringCopperCollection`, `ColorCollection`, and removed `FabricBlockSettings`/`FabricItemSettings`.
  - Converted `TwigsBlockEntityType` (`Set.of`), `TwigsEntityTypes` (`ResourceKey` build), `TwigsParticleTypes`, `TwigsFeatures` (`FEATURE_TYPE` `MapCodec`), `TwigsStructureTypes`, `TwigsStructurePieceTypes`, `TwigsCreativeModeTab`.
  - Removed duplicate `builder.add(WATERLOGGED);` from `AzaleaFlowersBlock.createBlockStateDefinition` (MC 26.4 `MultifaceBlock` already adds `WATERLOGGED`; live QA fix `#1282`, compiled remotely on `qa-host-a` via `C:\jdk-25\bin\javac.exe --release 25`).
  - Removed obsolete `simpleCodec`/`propertiesCodec`/`codec()` across 16 block classes, updated `Fluids.WATER.getSource()`, `PathBlock`, `ItemTags.SHOVELS`, `SoundEvents.ROOTED_DIRT`, `EntityType.builtInRegistryHolder().is(...)`, `ItemParticleOption(..., itemStack.getItem())`, `EntityTypes.PIGLIN`/`PIGLIN_BRUTE`, `NoiseColumn` package, and `IntProviders.CODEC`.
  - Removed obsolete Fabric-only classes (`AzaleaFlowerPatchConfig`, `NoiseStripConfig`, `FeatureContextAccessor`, `BlockStateBaseMixin`, `LootItemAccessor`, `TwigsConfiguredFeatures`, `TwigsPlacedFeatures`, `TwigsBiomeModifier`, `TwigsLootTableAdditions`).
- **Resources & data migration:**
  - Renamed all plural data folders to singular (`recipe`, `loot_table`, `advancement`, `structure`, `tags/{block,item,entity_type}`).
  - Migrated `551` recipes (flat string ingredients, `{id, count}` result), `259` loot tables (`condition`+`type`, `modifier`+`type`, `copy_components`, integer `rolls`), and `529` advancements (`recipes: [...]`).
  - Generated `260` `assets/twigs/items/*.json` (including `bronzed_seashell` using `minecraft:condition` / `minecraft:using_item` -> `twigs:item/playing_bronzed_seashell`).
  - Migrated `worldgen/configured_feature` -> flat MC 26.4 `worldgen/feature`, added `9` NeoForge `biome_modifier` JSONs, and added `data/neoforge/data_maps/item/compostables.json` for `twigs:bamboo_leaves` (`0.3`).
