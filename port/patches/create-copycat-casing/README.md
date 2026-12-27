# create-copycat-casing (MC 26.4 Port)

- **Mod ID**: `createcopycatcasing`
- **Version**: `0.7.1-mc26.4`
- **Target Stack**: Minecraft 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 (`Create-Suite-26.4.jar`) / Java 25 (`--release 25`, bytecode major 69) / Vulkan
- **Verification**: `verify_jar.py` PASS (26 classes, max_major=69, errors=0, warnings=0, `check_jar_links.py` 0 new problems)

## Key Porting Changes
- Removed obsolete `datagen/*` classes and optional `bits_n_bobs` compat (`compat/bnb/*`, `mixin/compat/bnb/CogwheelMaterialRendererMixin`) since `bits_n_bobs` is not present on the compile classpath (`createcopycatcasing.mixins.json` updated to `JAVA_25` with empty `client` array).
- Updated `pack.mcmeta` (`min_format: 104, max_format: 129`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.8,)"`).
- Flattened both `create:item_application` recipes (`copycat_casing_from_log.json`, `copycat_casing_from_wood.json`) to MC 26.4 flat string ingredients.
- Added `assets/createcopycatcasing/items/*.json` for all 3 block items (`copycat_casing`, `copycat_encased_cogwheel`, `copycat_encased_large_cogwheel`).
- `CopycatEncasedModel.java`: migrated from legacy `BakedModel`/`int[]` vertices to MC 26.4 immutable `BakedQuad` record (`position(i)`, `packedUV(i)`, `UVPair.pack`/`unpackU`/`unpackV`, `MaterialInfo`), `BlockStateModel`/`BlockStateModelPart`, `CopycatModel.getModelOf(...)`, `net.minecraft.client.renderer.block.BlockAndTintGetter`, `net.neoforged.neoforge.model.data.ModelData`.
- `CopycatAppearanceGetter.java`: replaced `getShade` with `cardinalLighting()` and `getMinBuildHeight()` with `getMinY()`.
- `CopycatColors.java`: removed obsolete `RegisterColorHandlersEvent.Block` handler stub (caveat: material biome/tint coloring requires MC 26.4 `BlockTintSources`).
- `CopycatMaterial.java`: `ItemStack.CODEC` with `NbtOps.INSTANCE`, `NbtUtils.readBlockState(BuiltInRegistries.BLOCK, ...)`, `getCompoundOrEmpty`, `typeHolder()`.
- `ICopycatEncasedBlock.java` & encased blocks: `ItemInteractionResult` -> `InteractionResult`, `onRemove` -> `affectNeighborsAfterRemoval`, `getCloneItemStack(LevelReader, BlockPos, BlockState, boolean)`, `material.getSounds(level).placeSound()`, `Block.popResource(...)` fallback on wrench return, removed obsolete `getLightBlock(BlockState)` overrides and `@Override` on `getAppearance`.
- `BlockRegistry.java` & `CCCBuilderTransformers.java`: `SoundType` -> `BlockSoundSets`, 4-arg `isViewBlocking((s, l, pos, aabb) -> false)`, removed obsolete `addLayer`/datagen calls.
- `CCCStress.java` / `CreateCopycatCasing.java` / `ponder/*`: `ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`, `catnip.api.*`, `ponder.api.client.*`, `ResourceLocation` -> `Identifier`.
