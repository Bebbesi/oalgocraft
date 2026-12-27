# create-mechanical-botany — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source Slug**: `create-mechanical-botany`
- **Mod ID**: `mechanical_botany`
- **Display Name**: `Create: Mechanical Botany`
- **Output JAR**: `mechanical_botany-1.1.3-mc26.4.jar`
- **Size**: `777,508` bytes
- **Classes**: `59` (max bytecode major `69`, Java 25 `--release 25`)
- **SHA-256**: `6B66417E3EE4384EE78F07B881822DC4E47A966F50195DC74FFEE6154F6C047F`
- **Verification**: `verify_jar.py` PASS (`errors=0, warnings=0, 59 changed classes, 0 new link problems`)

## Key Changes
- Fixed real metadata in `gradle.properties` and `META-INF/neoforge.mods.toml`: `modId="mechanical_botany"`, `version="1.1.3-mc26.4"`, `displayName="Create: Mechanical Botany"`, dependencies `neoforge` `[26.4.0-beta,)`, `minecraft` `[26.4,26.5)`, `create` `[6.0.0,)`, optional `jei`. Kept empty `mechanical_botany.mixins.json` (`JAVA_25`).
- Migrated Create/Catnip/Ponder packages: `FontHelper` -> `net.createmod.catnip.api.client.lang.FontHelper`, `VecHelper` -> `net.createmod.catnip.api.math.VecHelper`, `Pointing` -> `net.createmod.catnip.api.math.Pointing`, `ElementLink`/`EntityElement` -> `net.createmod.ponder.api.client.element.*`, `CachedBuffers` -> `com.simibubi.create.foundation.render.CachedBuffers`, `SuperByteBuffer` -> `CreateSuperByteBuffer`.
- Removed removed `ItemBlockRenderTypes.setRenderLayer` / `RenderType.cutout()` calls from `CreateMechanicalBotany.ClientModEvents`; removed `@EventBusSubscriber.Bus.MOD` from `CreateMechanicalBotany` and `ModConfigs`.
- Removed `org.jetbrains.annotations` / `javax.annotation` / stray `ca.weblite.objc.Proxy` imports.
- Removed datagen `.blockstate(...)` calls in `ModBlocks` (generated blockstates/models already bundled).
- Migrated `ModFluids` & `BloodFluid` off removed `FluidType`, `AllFluids.TintedFluidType`, and `BaseFlowingFluid.{Source,Flowing}` onto MC 26.4 / Registrate 1.6.0 `FluidEntry<BaseFlowingFluid>` with `.model(...)` textures and `VirtualFluid` (`BloodFluid(Fluid.Properties, Supplier<? extends LiquidBlock>)`). Updated `ModCreativeModeTabs` to `getBucket().ifPresent(output::accept)`.
- Migrated `CompostBlock` from `FarmBlock` to `FarmlandBlock(Blocks.DIRT, properties)` with updated `updateShape(...)` and `fallOn(..., double)` signatures and removed `simpleCodec`/`CODEC`.
- Migrated `CompostingRecipe`, `InsolatingRecipe`, and `ModRecipeTypes` to `RecipeInput`, `RecipeSerializer` record (`StandardProcessingRecipe.Serializer.toVanilla()` and `ProcessingRecipe.codec/streamCodec`), `ServerLevel.recipeAccess()`, and `SizedFluidIngredient.ingredient().fluids()`.
- Migrated `MechanicalComposterBlock`, `MechanicalComposterBlockEntity`, `MechanicalInsolatorBlock`, `MechanicalInsolatorBlockEntity`, and `ComposterPonderScenes` to NeoForge 26.4 Transfer API (`Capabilities.Item.BLOCK`, `Capabilities.Fluid.BLOCK`, `CreateCombinedInvWrapper` with `isValid`/`insert`/`extract` overrides, `ItemUtil.insertItemReturnRemaining`, `Transaction.openRoot()`, `SingleRecipeInput`, `Prediction.SERVER_ONLY`, `entityInside`/`stepOn`, `InteractionResult.TRY_WITH_EMPTY_HAND`, `level.getRandom()`, `Math.clamp`, `FMLLoader.getCurrent().isProduction()`, `stack.getItem().getDescriptionId()`, `ItemParticleOption(..., stack.getItem())`, `Optional` NBT getters).
- Updated `MechanicalComposterRenderer` and `MechanicalInsolatorRenderer` to `RenderTypes.solidMovingBlock()`.
- Updated JEI compat (`CreateMechanicalBotanyJEI`, `CreateMechanicalBotanyRecipeCategory`, `CompostingCategory`, `InsolatingCategory`, `AnimatedMechanicalComposter`, `AnimatedMechanicalInsolator`) for `GuiGraphicsExtractor` (`text` with `0xFFFFFFFF` alpha, `Matrix3x2fStack` `pushMatrix`/`popMatrix`/`translate`, `.render(graphics, 0, 0)`), `RecipeMap.byType(...)`, `addRichTooltipCallback(...)`, and `SizedFluidIngredient.ingredient().fluids()`.
- Zero OpenGL/GLFW/GlStateManager calls, zero `dev/oalgocraft/port`, zero `ClientLevel` leaks.
