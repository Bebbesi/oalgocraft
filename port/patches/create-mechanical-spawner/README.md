# create-mechanical-spawner (`create_mechanical_spawner`) — MC 26.4 Port

- **Source**: Decompiled `sources/create-mechanical-spawner/jars/create_mechanical_spawner-1.21.1-1.3.2-6.0.10.jar` with Vineflower (the `repo/` directory was on 1.20.1 with 28 classes; the JAR is the real 1.21.1 release with 43 classes)
- **Target**: MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` (`Create-Suite-26.4.jar`, includes `mechanicals 1.0.6+26.4`) / Java 25 (`--release 25`, bytecode major 69) / Vulkan
- **Output JAR**: `out/jars/create_mechanical_spawner-1.3.2-6.0.10-mc26.4.jar` (1,206,172 B)
- **SHA-256**: `193CC2306BDDE85AB70C77AD1C0EC88473F3E2E07EE6EF37FBAB2425E26157E3`
- **Verification**: `verify_jar.py` PASS (`45 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0: 45 changed classes, 0 new problems`)

## Key Changes
- Removed dropped `compat/kubejs/` (depends on trimmed `mechanicals.compat.kubejs`) and deleted `src/main/resources/kubejs.plugins.txt` to avoid KubeJS `ClassNotFoundException`.
- Removed unused empty `create_mechanical_spawner.mixins.json`, datagen-only `infrastructure/data/*`, and datagen-only `META-INF/accesstransformer.cfg`.
- Updated `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.10,)"`, `mechanicals="[1.0.0,)"`).
- Migrated imports: `ResourceLocation` -> `Identifier`, `ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`, `ModConfig.Type.SERVER` -> `SYNCED`, `@EventBusSubscriber(modid = ModConstants.MODID)`, `catnip` -> `catnip.api.*`, `ponder.api.*` -> `ponder.api.client.*`, `Outliner` -> `catnip.api.client.outliner.Outliner`, `CatnipStreamCodecBuilders` -> `catnip.api.data.codec.stream.CatnipStreamCodecBuilders`.
- `ModFluids`: migrated all 28 spawn fluids to `REGISTRATE.standardFluid(...)`.
- `ModBlocks`: stripped datagen `.blockstate/.loot/.recipe/.model/.addLayer`, fixed 4-arg `isViewBlocking`, replaced removed `Tags.{Blocks,Items}.GLASS_BLOCKS_COLORLESS` with `c:glass_blocks/colorless`.
- `ModBlockEntities` & `SpawnerRenderer`: replaced removed `QuarterShaftVisual::bottom` / `MechanicalPartials.SHAFT_QUARTER` with `SingleAxisRotatingVisual` + `AllPartialModels.SHAFT_HALF` and `com.simibubi.create.foundation.render.{CachedBuffers, MultiBufferSource, RenderTypes}`.
- `SpawnerBlockEntity` & `LootCollectorBlockEntity`: migrated to Transfer API (`ItemStacksResourceHandler`, `Capabilities.Item.BLOCK`, `Capabilities.Fluid.BLOCK`, `TransferHelper`), `SmartFluidTank.drain(int, false)`, `CreateLang.builder()...forGoggles(tooltip)`, `CompoundTag.getIntOr`, `level.getRandom()`.
- `SpawnerPointDisplay`: cleared static `entries`/`groupEntries` when `player == null || world == null` to prevent `ClientLevel` leaks.
- `LootCollectorBlock` & `LootCollectorItem`: MC 26.4 `EnchantmentHelper` lookup and `isPrimaryItemFor`/`supportsEnchantment`.
- `LivingEntityHelper`: MC 26.4 `EntitySpawnReason.SPAWNER`, `snapTo`, `EnvironmentAttributes.NATURAL_MOB_SPAWNS` via `applyModifier` (with `RANDOM_MONSTERS` fallback via `BuiltInRegistries.ENTITY_TYPE.getValue`), `ContextKeySet`.
- `SpawnerRecipe*` & `ModRecipes`: `new RecipeSerializer<>(CODEC, STREAM_CODEC)`, `SizedFluidIngredient.CODEC`, `serverLevel.recipeAccess()`, client holder cache (`cachedClientHolders`).
- `compat/jade`: inlined `ProgressProvider` (replaces removed `MechanicalProgressComponentProvider`/`IHavePercent`).
- `compat/jei`: migrated to `GuiGraphicsExtractor` (with `0xFF080808` alpha text!), `Matrix3x2fStack`, `RenderElement.submit`, `AllGuiTextures.JEI_DOWN_ARROW`; replaced raw `RenderSystem.runAsFancy` entity preview in `RenderHelper` with safe Vulkan no-op.
- Resources: created 34 `assets/create_mechanical_spawner/items/*.json`, flattened 38 recipes (including fluid `{"ingredient": ..., "amount": ...}`), updated 31 advancements `recipe_unlocked` to `"recipes": [...]`.

## Macro-Wave 1 RegistryDataLoader Fix (#722 -> v3)
- **Root cause (28 errors)**: `SpawnerRecipe.SpawnerRecipeParams()` initialized `this.fluidIngredient = new SizedFluidIngredient(FluidIngredient.of(FluidStack.EMPTY), 1000)` before `SpawnerRecipeSerializer` called `.require(input)`. NeoForge 26.4 rejects empty fluids with `UnsupportedOperationException: Fluid ingredients can't contain the empty fluid`.
- **Fix**: Initialize `this.fluidIngredient = null;` in `SpawnerRecipe.SpawnerRecipeParams()`.
- **Verify**: `verify_jar.py` 45 classes, max_major=69, errors=0, warnings=0, 0 new link problems.
