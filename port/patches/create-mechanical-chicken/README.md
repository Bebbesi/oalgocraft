# create-mechanical-chicken (`create_mechanical_chicken`) — MC 26.4 Port

- **Source**: `sources/create-mechanical-chicken/repo/src/main/java/` + `jars/create_mechanical_chicken-1.21.1-1.4.2-6.0.10.jar` resources
- **Target**: MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` (`Create-Suite-26.4.jar`, includes `mechanicals 1.0.6+26.4`) / Java 25 (`--release 25`, bytecode major 69) / Vulkan
- **Output JAR**: `out/jars/create_mechanical_chicken-1.4.2-6.0.10-mc26.4.jar` (204,687 B)
- **SHA-256**: `0D81C773CE310DE81B3C68AD69BB2D6A899247CEB6CA71F6E5C45E31A02C4880`
- **Verification**: `verify_jar.py` PASS (`30 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0: 30 changed classes, 0 new problems`)

## Key Changes
- Removed unused empty `create_mechanical_chicken.mixins.json`, datagen-only `infrastructure/data/*`, and datagen-only `META-INF/accesstransformer.cfg` (all resources bundled from upstream 1.21.1 JAR).
- Updated `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.10,)"`, `mechanicals="[1.0.0,)"`).
- Migrated imports: `ResourceLocation` -> `Identifier`, `ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`, `ModConfig.Type.SERVER` -> `SYNCED`, `@EventBusSubscriber(modid = ModConstants.MODID)` (removed `bus = Bus.MOD`), `catnip` -> `catnip.api.*`, `ponder.api.registration.*` -> `ponder.api.client.registration.*`, `ponder.foundation.PonderIndex` -> `ponder.api.client.PonderIndex`.
- `ModFluids`: migrated `chicken_nutrient` to `REGISTRATE.standardFluid(...)` (dropped removed `FluidType` / `MechanicalSolidRenderedPlaceableFluidType`).
- `MechanicalChickenBlockEntity`: migrated to NeoForge 26.4 Transfer API (`ItemStacksResourceHandler`, `Capabilities.Item.BLOCK`, `Capabilities.Fluid.BLOCK`, `TransferHelper.serializeNBT/deserializeNBT/insertItem`), `SizedFluidIngredient` + `FluidIngredient.of(HolderSet)`, `SmartFluidTank.drain(int, false)`, `CreateLang.builder()...forGoggles(tooltip)`, `BuiltInRegistries.FLUID.getValue(id)`.
- `MechanicalChickenRenderer`: switched to `com.simibubi.create.foundation.render.{CachedBuffers, CreateSuperByteBuffer, MultiBufferSource, RenderTypes}`.
- `MechanicalChickenVisual`: migrated from removed `mechanicals.foundation.visual.HalfShaftVisual` to `SingleAxisRotatingVisual` with `AllPartialModels.SHAFT_HALF`.
- `compat/jade`: inlined `ProgressProvider` (replaces removed `MechanicalProgressComponentProvider`/`IHavePercent`) using `CompoundTag.getIntOr`.
- `compat/jei`: migrated to `GuiGraphicsExtractor`, `Matrix3x2fStack`, `IRecipeType`, `RenderElement.submit(guiGraphics)`, `Math.clamp`, `SizedFluidIngredient.ingredient().fluids()`, `output.add(VanillaTypes.ITEM_STACK, ...)`.
- `ponders`: updated to `net.createmod.ponder.api.client.*` and `TransferHelper.setStackInSlot`.
- Resources: removed stray `assets/atlases/`, created 2 `assets/create_mechanical_chicken/items/*.json`, flattened 2 recipes (including fluid `{"ingredient": ..., "amount": ...}`), updated 1 advancement `recipe_unlocked` to `"recipes": [...]`.
