# `mexicansdelight-2.0.0-mc26.4` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `mexicansdelight-2.0.0-mc26.4`
- **Version**: `26.4`
- **JAR**: `mexicansdelight-2.0.0-mc26.4.jar` (`86967` B, SHA-256 `35B8027F66364F1CCC7BE2F4F45DF4D8FE4D47D2E0072A1BC3E49205255673BF`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Mexican's Delight (`mexicansdelight`) 2.0.0 — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source**: Modrinth `mexicansdelight-2.0.0.jar` (1.21.1 NeoForge)
- **Output JAR**: `out/jars_r4/mexicansdelight-2.0.0-mc26.4.jar` (86,936 B, 10 classes, `max_major=69`)
- **SHA-256**: `1F74502213AF0CA93A36914A9AB585BC9F1C057EDF52DE830DEFC8FA71C5B1BD`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`), Native Vulkan
- **Verification**: `verify_jar.py --skip-links`: `PASS (10 classes, max_major=69, errors=0, warnings=0)`; `0` GL/GLFW/`GlStateManager`, `bad_png=0`, `non_mod4_atlas=0`, `oob_uv=0`, `bad_json=0`, `missing_item_defs=0`, `en_us.json` 22 keys / 0 missing.

## Changes
- **Java / API**: `ResourceLocation` -> `Identifier`; `BushBlock` -> `VegetationBlock`; `FarmBlock` -> `FarmlandBlock`; `SoundType` -> `BlockSoundSets`; `PushReaction.DESTROY` -> `PushReaction.POPPED`; `ModConfig.Type.COMMON` -> `LOCAL`; removed `simpleCodec`/`codec()` overrides; `BonemealableBlock` updated with `BonemealSource`; `updateShape` migrated to 8-arg `ScheduledTickAccess`; `getCloneItemStack` updated with `boolean includeData`; `BLOCKS.registerBlock` supplier lambda; `ITEMS.registerItem` + `BlockItem` (replacing `ItemNameBlockItem`) + `DataComponents.USE_REMAINDER` (`ItemStackTemplate`) + `Consumables.defaultFood().consumeSeconds(...)`; `MasaRecipe` migrated to 0-arg `CustomRecipe` with `MapCodec.unit`/`StreamCodec.unit` record `RecipeSerializer`; `ModCreativeTabContents` uses `BuiltInRegistries.ITEM.getValue(...)` with empty-target guard.
- **Metadata / Data / Assets**: `META-INF/neoforge.mods.toml` bumped (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), removed unused empty `mexicansdelight.mixins.json`; `pack.mcmeta` `[104,0]..[129,0]`; flattened 16 recipes; moved `worldgen/configured_feature/` -> `worldgen/feature/` and converted legacy BlockState `{Name, Properties}`; added 16 `assets/mexicansdelight/items/*.json` definitions.
