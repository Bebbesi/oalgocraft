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

---

## K30 Port: `immersivecooking` (`ImmersiveEngineering-Suite-26.4.jar`) — Port Notes

- **Mod:** Immersive Cooking & Farming (`immersivecooking`, MPL-2.0, upstream `akkiserver-dev/Immersive-Cooking` branch `1.21.1` release `0.2.0-beta-10` commit `d84d0cb`, superseding `0.2.0-beta-1` with ICFluid NPE fix, #3/#4/#7 fixes, and Slicer multiblock; excludes WIP Tunnel Oven).
- **Target:** Minecraft 26.4 / NeoForge `26.4.0.32-beta` / Eclipse Temurin Java 25 (`--release 25`, class major `69`, native Vulkan, `0` legacy OpenGL).
- **Compiled & Verified Against:** `ImmersiveEngineering-Suite-26.4.jar` (`immersiveengineering 12.4.3-194` + `DualCodecs 0.1.2-mc26.4`), `FarmersDelight-Suite-26.4.jar` (`farmersdelight 1.3.0`), `LetsDo-Suite-26.4.jar` (`vinery 1.5.6`, `farm_and_charm 1.1.31`), `JEI-Suite-26.4.jar` (`jei 32.4.0.8`), and `SharedLibs-Suite-26.4.jar`.

### Key Porting Changes
1. **MC 26.4 Core & Registries:** Migrated `ResourceLocation` -> `Identifier`, `ResourceKey.create` / `RecipeHolder.id().identifier()`, `BlockBehaviour.Properties.setId(...)` / `Item.Properties.setId(...)`, `CompoundTag` `*Or` / `getCompoundOrEmpty`, `Level.getRandom()`, `Math.clamp`, `Slot.Section.CONTAINER`, and `BuiltInRegistries.*.getValue(...)`.
2. **IE 26.4 Compat Transfer & Multiblocks:** Wired `IECapabilities` and `blusunrize.immersiveengineering.api.compat.transfer.*` (`IItemHandler`, `IItemHandlerModifiable`, `ItemStackHandler`, `RangedWrapper`, `IFluidHandler`, `FluidTank`, `FluidUtil`, `FluidBucketWrapper`, `SlotItemHandler`, `EnergyStorage`), `IMultiblockComponent.CapabilityRegistrar`, `IERecipeSerializer.toVanilla()`, and `BlockNbtCompat.getBurnTime`. Fixed `CookpotRecipeSerializer` / `FoodFermenterRecipeSerializer` `time`/`energy` swap, nullable optional `fluid` codec, dynamic `Supplier<IItemHandler>` output cache, and `FoodFermenterLogic` container check.
3. **MC 26.4 Fluids & Client Rendering (Vulkan-clean):** Removed deprecated `FluidType` and common->client imports in `ICFluids`; migrated `ICFluid` / `ICFluidBlock` to MC 26.4 `FlowingFluid` / `Fluid.Properties` + `RegisterFluidModelsEvent` with `FluidTintSource` tinting. Migrated `ClientSetup` to `RegisterEvent` (`ClientRegistries.MENU_SCREEN`, `ClientRegistries.BLOCK_ENTITY_RENDERER`), `RecipesReceivedEvent`, and `ModelEvent.ModifyBakingResult` (`SlicerModel` over `CompositeBakedModel<BlockStateModel>`). Ported `SlicerRenderer` and `ICBasicClientProperties` to `SubmitNodeCollector` + `IEBlockEntityRenderer.renderItem`, and `CookpotScreen` to `GuiGraphicsExtractor` + `GuiPipeline.TEXTURED`.
4. **Compat & Datapack Sync:** Ported `FarmersDelight` (Cookpot + Slicer knife/cutting board converters), `Farm & Charm` (CookingPot/Roaster/Stove converters), `Vinery` (juices/wines/crops), and `JEI 32.4` (`IRecipeHolderType`, `GuiGraphicsExtractor`, `JEIHelper.getFluids`, `addCraftingStation`, explicit background draw). Added `OnDatapackSyncEvent.sendRecipes` for multiplayer recipe sync. Omitted unused `brewinandchewin` compat (not in pack) for zero dangling external class links.
5. **Resources & Recipes:** Updated `pack.mcmeta` (`min_format: 104, max_format: 129`) and `META-INF/neoforge.mods.toml` (`farmersdelight [1.2,)`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`). Generated MC 26.4 `assets/immersivecooking/items/*.json` for all 14 items (4 multiblocks + 10 buckets) and migrated all 65 recipe JSONs (`bottling_machine`, `cloche`, `crusher`, `squeezer`, `food_fermenter`) to MC 26.4 flat-string ingredients and `SizedFluidIngredient` `"ingredient"` format.
6. **Suite Fusion Note (Suite Fusion):** Dry-run `merge_mod_jars.py` against `ImmersiveEngineering-Suite-26.4.jar` passes cleanly (`0` split packages, `0` warnings, `assets/minecraft/atlases/blocks.json` merged automatically). Note that `assets/immersiveengineering/manual/autoload.json` collides with IE Suite's file (first-wins keeps IE Suite's manual); optionally merge the `immersivecooking:cooking` block into IE Suite's `autoload.json` during fusion if IE manual autoload entries for Immersive Cooking are desired.
### Live-QA Source Patches (MC 26.4 Runtime Compatibility)

During isolated MC 26.4 dedicated-server live QA, two startup/datapack-reload issues in `immersivecooking` were resolved directly in the compiled port source (verified by `port/tools/patch_k30_runtime_26_4.py`):

1. **Lazy `ItemStackTemplate` codecs (`uk.akkiserver.immersivecooking.common.codec.ICDualCodecs`):**
   - Replaced eager `ItemStack.CODEC` evaluation during recipe serializer static initialization with lazy `ItemStackTemplate`-backed codecs (`LAZY_RESULT_CODEC` and `LAZY_OPTIONAL_CONTAINER_CODEC`, encoding empty stacks via `Either.right(Map.of())` and non-empty stacks via `Either.left(ItemStackTemplate.fromNonEmptyStack(stack))`).
   - Prevents premature item-holder resolution errors while registries are still bootstrapping.
2. **Deferred cross-mod recipe conversion flush (`uk.akkiserver.immersivecooking.common.crafting.RecipeReloadListener` & `ImmersiveCooking`):**
   - Added `RecipeReloadListener.flushPending()` to defer cross-mod recipe conversions (Farmer's Delight, Farm & Charm, Vinery) until the server recipe map and tag holders are fully bound.
   - Wired `NeoForge.EVENT_BUS.addListener(ServerStartedEvent.class, e -> RecipeReloadListener.flushPending())` in `ImmersiveCooking.<init>(IEventBus, ModContainer)`.
