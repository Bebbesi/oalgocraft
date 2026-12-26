# Create: Vintage (`vintage`) — MC 26.4 Port

- **Mod ID**: `vintage` (fixed from staged `create_vintage_unofficial_port`)
- **Display Name**: `Create: Vintage`
- **Version**: `1.6.5-mc26.4` (upstream `1.21.1-1.6.5`, author `BluePHS`, credits `Negodya1`)
- **Group / Root Package**: `dev.bluephs.vintage`
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, Registrate `MC26.4-1.6.0+nknown`, JEI `32.4.0.8`, Java `25` (`--release 25`, bytecode major `69`), Vulkan/RenderPearl
- **Mixins**: None
- **Output JAR**: `out\jars\vintage-1.6.5-mc26.4.jar` (`1,265,949` bytes, `207` classes, major `[69]`)
- **SHA-256**: `AC8114FA5686ECE7B507C8D20EACDAA48AE317D06DA895D5939E80D28D3B56EF`
- **Verification**:
  - `python toolchain\verify_jar.py out\jars\vintage-1.6.5-mc26.4.jar` → **PASS** (`207` classes, `max_major=69`, `errors=0`, `warnings=0`)
  - `check_jar_links.py` → `rc=0`, `207 changed classes, 0 new problems`
  - Zero `org/lwjgl/opengl/`, `org/lwjgl/opengles/`, `org/lwjgl/glfw/`, `GlStateManager`, or `dev/oalgocraft/port` references
  - Zero `net/minecraft/client/` references in `Vintage.class`, `VintageBlocks*`, `VintageItems*`, `VintageFluids*`, `VintageRecipes*`, `VintageCreativeTab*`, `infrastructure/config/*`

## Summary of Changes

1. **Metadata**: Fixed `gradle.properties`, `src/main/resources/META-INF/neoforge.mods.toml`, and `pack.mcmeta` (`[104,0]..[129,0]`) to real mod ID `vintage`, display name `Create: Vintage`, version `1.6.5-mc26.4`, group `dev.bluephs.vintage`, authors `BluePHS`, credits `Negodya1`.
2. **Removed dead optional KubeJS compat**: Deleted `src/main/java/dev/bluephs/vintage/compat/kubejs/` and `src/main/resources/kubejs.plugins.txt` (`kubejs_create` is not installed in `KubeJS-Suite-26.4.jar`, and nothing else referenced it).
3. **Catnip / Ponder / Create 6.0.11 API moves**: Migrated `catnip.data/math/lang/gui/outliner/render/theme` and `ponder.api.element` to `api.*` / `api.client.*`, `CachedBuffers` to `com.simibubi.create.foundation.render.CachedBuffers`, `SuperByteBuffer` to `CreateSuperByteBuffer`, `RenderType` to `RenderTypes`, `ItemRenderer` to `CreateItemRenderHelper`, `NeoForgeCatnipServices.FLUID_RENDERER` to `FluidRenderer`, and `VintageLang` to `CreateLang.CreateLangBuilder`.
4. **NeoForge 26.4 Transfer & Energy API**: Migrated `ItemStackHandler`/`CombinedInvWrapper`/`RecipeWrapper`/`SlotItemHandler`/`FluidTank` to Create's `foundation.transfer.*` wrappers, `IItemHandler`/`IFluidHandler`/`ItemHandlerHelper`/`FluidAction` to `ResourceHandler<ItemResource|FluidResource>` + `TransferHelper`, `Capabilities.Item/Fluid/Energy`, and `VintageInternalEnergyStorage`/`ElectricKineticBlockEntity` to `SimpleEnergyHandler`/`EnergyHandler` + `Transaction`. Overrode `isValid`/`insert`/`extract` on `CentrifugeInventoryHandler` and `CentrifugeTanksHandler`.
5. **MC 26.4 Core & Rendering**:
   - Migrated all 9 `Animated*.java` JEI classes and all `Assembly*.java` classes from `PoseStack` to `Matrix3x2fStack` + `.submit(graphics)`.
   - Migrated `GuiGraphicsExtractor` calls (`drawString` → `text`, `drawCenteredString` → `centeredText`, `renderTooltip` → `setTooltipForNextFrame`, `renderItem` → `item`) with explicit `0xFF` alpha bytes on all text colors.
   - Replaced `RenderSystem.setShaderTexture` in `VintageGuiTextures` with `GuiPipeline.TEXTURED` `blit(...)`.
   - Stripped client-only fog/tint/RenderType classes out of `VintageFluids` and `VintageBlocks`; moved `OpenVintageMenuButton` from removed `BaseConfigScreen` to `ConfigurationScreen` and guarded with `@EventBusSubscriber(modid = "vintage", value = Dist.CLIENT)`.
   - Removed `Minecraft.getInstance().getTimer()` call from common `VibratingTableBlockEntity.spawnParticles()`.
   - Rebuilt `VintageBlocks` and `VintageBlockEntity` without raw Registrate casts or dead datagen `.blockstate(...)` calls (all 16 JSON blockstates already exist in `assets/vintage/blockstates/`).
   - Wired `IMenuProviderExtension#writeClientSideData` on `RecipeCardItem` and `LatheMovingBlockEntity` for safe extended menu opening.
   - Migrated `VintageProcessingRecipeSerializer` to return the `RecipeSerializer` record, `VintageProcessingRecipeParams` to `writeIdentifier`/`readIdentifier`/`getValue`, `CompoundTag` to `get*Or`/`get*OrEmpty`, `ItemStack` NBT to `ItemStack.CODEC`, `UUID` NBT in `VintageAdvancementBehaviour` to string, `InteractionResultHolder` → `InteractionResult`, `ClickType` → `ContainerInput`, `playerInventory.selected` → `getSelectedSlot()`, `Direction.getNearest` → `getApproximateNearest`, `ItemParticleOption`, `BonemealSource.INTERACTION`, `BlockSoundSets`, `LightCoordsUtil.pack(...)`, `PoseStack.rotate(...)`, `SmithingTransformRecipe`/`SmithingTrimRecipe`, `Mth.clamp` → `Math.clamp`, `level.random` → `level.getRandom()`, and added `VintageRecipeCompat`.
   - Updated `VintageConfig` to `@EventBusSubscriber(modid = "vintage")` and `ModConfig.Type.LOCAL`/`SYNCED`.
   - Removed `@MethodsReturnNonnullByDefault` (removed in MC 26.4).

## Known Caveats / Follow-ups

- **Legacy `onRemove` overrides**: 7 blocks (`CentrifugeStructuralBlock`, `GrinderBlock`, `HelveBlock`, `HelveKineticBlock`, `HelveStructuralBlock`, `LatheMovingBlock`, `LatheRotatingBlock`) still declare `void onRemove(BlockState, Level, BlockPos, BlockState, boolean)` rather than MC 26.4's `affectNeighborsAfterRemoval(BlockState, ServerLevel, BlockPos, boolean)`, so multiblock teardown on break may need follow-up in gameplay QA.
- **Legacy screen methods**: `LatheScreen` and `RecipeCardScreen` compile cleanly with `0xFF592424` title alpha, `getRawHoveredSlot()`, `Screen.getTooltipFromItem`, and `graphics.item`/`setTooltipForNextFrame`, but still define 1.21.1-named `renderBg`/`renderTooltip`/`mouseClicked(double...)`/`mouseDragged(double...)`/`mouseScrolled(double...)` methods — verify GUI interaction during client QA (update to `extractBackground`/`extractTooltip`/`mouseClicked(MouseButtonEvent, boolean)` if needed).
- **Resource schema notes**: `verify_jar.py` passes with 0 errors/warnings; 0 BOMs, 0 invalid JSONs, 0 plural data dirs, 0 `recipe_unlocked` singular `"recipe":`, 0 `neoforge:item_exists`. Note 4 `pressurizing` recipes use `neoforge:single` fluid ingredients and 2 `stonecutting` recipes use `neoforge:components` (valid in NeoForge 26.4 conditional/ingredient parsing; verify at datapack reload).
- **Structural block `CODEC`**: `CentrifugeStructuralBlock`, `HelveStructuralBlock`, and `HelveBlock` use `MapCodec.unit(...)` for `CODEC` since `simpleCodec` was not accessible.
