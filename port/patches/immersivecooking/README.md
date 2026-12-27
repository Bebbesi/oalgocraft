# `immersive_cooking` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `immersive_cooking`
- **Version**: `2.1.0`
- **JAR**: `immersive_cooking-2.1.0-mc26.4.jar` (`1532919` B, SHA-256 `84F0D1B524A1ACDEAFFD0F0D89EBC837F75CAEDBCF99293012B57C23933B9EED`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Immersive Cooking (`immersive_cooking`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Output JAR**: `out/jars_r4/immersive_cooking-2.1.0-mc26.4.jar` (`1,530,967` B, `25` classes, `--release 25`, bytecode major `69`)
- **Upstream source**: GitHub `Immersive-Geology-Team/Immersive-Cooking` branch `1.21.1` (incl. `src/generated/resources`)
- **Suite target**: `FarmersDelight-Suite-26.4.jar`
- **Verify**: `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` OpenGL/GLFW/`GlStateManager`, `0` non-mod4 PNGs, `0` OOB UVs.

## Key Changes
1. **Metadata & Data Packs**: Expanded unexpanded `${mod_id}`/`${mod_version}` placeholders in `neoforge.mods.toml` (`modId="immersive_cooking"`, `version="2.1.0"`, `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), `pack.mcmeta` (`104`/`129`), added `META-INF/MANIFEST.MF`, migrated 233 `minecraft:recipe_unlocked` advancements (`recipe` -> `recipes` array), flattened recipes, generated missing `assets/immersive_cooking/items/*.json`.
2. **MC 26.4 APIs**:
   - `ImmersiveCooking`: `FMLEnvironment.dist` -> `FMLEnvironment.getDist()`.
   - `ModRenderHandler`: removed obsolete `BlockColor`/`ItemColor`/`ItemBlockRenderTypes`/`RenderType` (MC 26.4 Vulkan assigns `ChunkSectionLayer` automatically; previous handler returned constant `0xffffff` white tint).
   - `ItemFood`: migrated `CriteriaTriggers` package (`advancements.triggers.CriteriaTriggers`), `DataComponents.FOOD`, `getCraftingRemainder()` returning `ItemStackTemplate`, `Player.drop(..., Prediction.SERVER_ONLY)`, `level.isClientSide()`.
   - `FoodStuff`: migrated `MobEffects.CONFUSION` -> `MobEffects.NAUSEA`, `Consumables.defaultFood()` + `ApplyStatusEffectsConsumeEffect`, explicit `.setId(ResourceKey)` on all food items.
   - `BlockRegistry`: explicit `.setId(ResourceKey)` on all blocks/items inside lazy registration lambdas (fixed `manualBlockRegistration` to use a fresh `Supplier<BlockBehaviour.Properties>` so block and slab never share mutated properties).
   - Dropped 7 datagen-only classes in `crimson_twilight/immersive_cooking/data/`.
