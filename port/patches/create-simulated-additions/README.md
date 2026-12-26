# create-simulated-additions (MC 26.4 Port)

- **Output JAR**: `out/jars/create_simulated_additions-0.2.3.jar`
- **Size**: `699,417` bytes
- **Classes**: `68` (`max_major=69`, `--release 25`)
- **SHA-256**: `79345E98976A4517D2B418D04CE93683193E856E7E1733733B4BCD743C81FD19`

## Summary of Changes
- Ported from MC 1.21.1 / NeoForge 21.1.190 (MCreator decompile) to MC 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 / Java 25 (major 69).
- Fixed `neoforge.mods.toml` typo `modId="create_"` -> `modId="create"` (`type="required"`), updated versions (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), added `pack.mcmeta` (`[104,0]..[129,0]`).
- Updated `create_simulated_additions.mixins.json`: `compatibilityLevel="JAVA_25"`, moved `CreativeModeInventoryScreenBannerMixin` and `AbstractContainerScreenAccessorMixin` into `"client"`. Audited all 3 mixin targets via `javap`.
- Migrated `CreativeModeInventoryScreenBannerMixin` to `extractRenderState(GuiGraphicsExtractor)` (1-arg MC 26.4 signature) using `GuiGraphicsExtractor.blit(Identifier, ...)`, `enableScissor`/`disableScissor`, `text(...)` with explicit `0xFF` alpha colors, and `mc.mouseHandler.getScaledXPos/YPos(window)`. Zero GL/RenderSystem.
- Migrated `AdditionsIcons` to `GuiGraphicsExtractor`, `com.simibubi.create.foundation.render.MultiBufferSource`, `RenderTypes.text`, and `getId()`.
- Migrated `McreateClientHandler` to `DependentDeferredRegister.createBlockEntityRenderers(...)` and `McreateClientRenderer`/`McreateGeneratorClientRenderer` to `CreateSuperByteBuffer`, `com.simibubi.create.foundation.render.CachedBuffers`, and `net.createmod.catnip.api.client.animation.AnimationTickHolder`.
- Added `.setId(...)` ResourceKeys to all 4 blocks and items, migrated `BlockEntityType` constructor, `Capabilities.Item.BLOCK` + `WorldlyContainerWrapper`, `ContainerHelper` `TagValueOutput`/`TagValueInput`, `Function<BlockState, VoxelShape>` shapes, `affectNeighborsAfterRemoval`, `EnumProperty<Direction>`, `BlockSoundSets`, `.isClientSide()`, `CompoundTag` `*Or` getters, `ItemStackTemplate.create()`, and `DataComponents.COOKING_FUEL`-based `getFuelBurnTime(...)`.
- Replaced legacy `IItemHandler`/`IItemHandlerModifiable` lookups in 5 procedures with direct `net.minecraft.world.Container` access.
- Flattened 4/4 recipes to MC 26.4 string ingredients and generated 4 `assets/create_simulated_additions/items/*.json` definitions.

## Verification
- `verify_jar.py`: 0 errors, 0 warnings, 0 GL/GLFW/GlStateManager calls, 0 non-sable/veil/aeronautics/simulated/offroad link errors.
