# `rice_delight` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `rice_delight`
- **Version**: `2.0.0-mc26.4`
- **JAR**: `rice_delight-2.0.0-mc26.4.jar` (`124004` B, SHA-256 `74343A6E42622ABECCED0504038E681E73E8A278DACC95A5BFA416D43D8BD818`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Rice Delight (`rice_delight`) 2.0.0 — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source**: CurseForge `1419951` file `8461978` (`rice_delight-2.0.0.jar`, 1.21.1 NeoForge)
- **Output JAR**: `out/jars_r4/rice_delight-2.0.0-mc26.4.jar` (123,470 B, 17 classes, `max_major=69`)
- **SHA-256**: `E0CA894BAFBF5110630F0B32FB1C91465B296B20DB5C8B5F2D20A8E64F04599F`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`), Native Vulkan
- **Verification**: `verify_jar.py --skip-links`: `PASS (17 classes, max_major=69, errors=0, warnings=0)`; `0` GL/GLFW/`GlStateManager`, `bad_png=0`, `non_mod4_atlas=0` (7 GUI HUD heart sprites are 9x9, not atlas-stitched), `oob_uv=0`, `bad_json=0`, `missing_item_defs=0`, `en_us.json` 79 keys / 0 missing.

## Changes
- **Java / API**: `ResourceLocation` -> `Identifier`; `BushBlock` -> `VegetationBlock`; `SoundType` -> `BlockSoundSets`; `UseAnim` -> `ItemUseAnimation`; `ModConfig.Type.COMMON` -> `LOCAL`; `Gui.HeartType` -> `Hud.HeartType`; `PlayerHeartTypeEvent` moved to `net.neoforged.neoforge.client.event`; `CoughingEffect.applyEffectTick` migrated to `(ServerLevel, LivingEntity, int)` with `hurtServer`; `ModDamageTypes` uses `lookupOrThrow`; `ModItems` migrated to `ITEMS.registerItem`, `BlockItem`, `Consumables` (`FAST`, `DRINK`, `coughingConsumable()` with `ApplyStatusEffectsConsumeEffect`), and `DataComponents.USE_REMAINDER` (`BOWL` / `GLASS_BOTTLE`); removed unused datagen class `ModLootTables`.
- **Metadata / Data / Assets**: Updated `META-INF/enumextensions.json` (`net/minecraft/client/gui/Hud$HeartType` + `Lnet/minecraft/resources/Identifier;`); `META-INF/neoforge.mods.toml` bumped (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`); `pack.mcmeta` `[104,0]..[129,0]`; flattened 47 recipes; moved `worldgen/configured_feature/` -> `worldgen/feature/` and converted legacy BlockStates; added 50 `assets/rice_delight/items/*.json` definitions.
