# `hearthandharvest` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `hearthandharvest`
- **Version**: `26.4-1.5.0`
- **JAR**: `hearthandharvest-neoforge-26.4-26.4-1.5.0.jar` (`3600088` B, SHA-256 `5A098F5FAD80AB786CEC0AEE7F80CA50E1691C3F1E1C57E2F817D02F8CB840C6`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Hearth and Harvest - Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `hearthandharvest`
- **Version**: `26.4-1.5.0`
- **Upstream**: `https://github.com/AlabasterLeking/Hearth-And-Harvest` (`NeoForge-1.21.1`)
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `<= 69`)
- **Staged JAR**: `out/jars_r5/hearthandharvest-neoforge-26.4-26.4-1.5.0.jar` (`3,603,158` bytes, `380` classes, `max_major=69`, `0` GL/GLFW/`GlStateManager`)
- **SHA-256**: `401f2df00d95033284338e33917f93b422b557a842108d0a07b92d7b0929ea4d`

## Summary of Changes
1. **Build & Toolchain**:
   - Upgraded to Gradle `9.9.4`, `net.neoforged.moddev` `2.0.150`, Java `25` (`--release 25`), NeoForge `26.4.0.32-beta`, and live MC 26.4 `compileOnly` dependencies (`FarmersDelight`, `JEI`, `Jade`, `Moonlight`/`Supplementaries`).
   - Excluded unused 1.21.1 datagen (`data/**`), obsolete legacy `BakedModel`/BEWLR/recipe-book UI helpers, and optional unported compat (`ThirstWasTakenCompat`, `everycompat/**`).
2. **NeoForge 26.4 Transfer API & Capabilities**:
   - Added `HHItemHandler` (`ItemStacksResourceHandler`), `HHSlotItemHandler` (`ResourceHandlerSlot` with `Slot.Section.CONTAINER`), `HHRecipeWrapper` (`RecipeInput`), and `HHFluidTank` (`FluidStacksResourceHandler`).
   - Migrated `CapabilityRegistration`, `HHFluidHandling`, `BottleFluidHandler`, `EmptyBottleFluidHandler`, `WateringCanFluidHandler`, `WineBottleFluidHandler` (`ItemAccessResourceHandler<FluidResource>`), and `CaskItemHandler`/`KegItemHandler`/`SprinklerItemHandler`.
3. **Registries, Content & BlockEntities**:
   - Explicit `.setId(ResourceKey)` on all 212 `HHModBlocks` (including `CornStalkBlock(ResourceKey<Block>)`) and all 334 `HHModItems`, plus `.mapColor(MapColor.PLANT)` on `PEANUT_CROP`/`COTTON_CROP`; `BlockSoundSets`, `Blocks.WOOL.white()`, `Blocks.CARPET.white()`, `PushReaction.POPPED`, `Item.Properties.spawns(...)`, `StandingAndWallBlockItem`, `BoatItem`, `BlockEntityType`, `EntityTypes`, `BlockEntityTypes`, `HHModFluids`/`HHFluidType` (`BaseFlowingFluid`), `HHModAttachments` (`MapCodec`), `HHModDataComponents` (`ByteBufCodecs.registry`).
   - Migrated all 13 BlockEntities, entities (`CrowEntity`, `ManurePile`, `ThrownTool`, `ThrownItemProjectile`, `ThrownHorseshoe`), and `StructurePiece`s to MC 26.4 `ValueInput`/`ValueOutput` and `hurtServer`.
   - Migrated all 6 recipes (`CaskRecipe`, `KegRecipe`, `StompingBasinRecipe`, `SaltingRecipe`, `ShapelessRemainderRecipe`, `BottleCrateRecipe`) to MC 26.4 `Recipe` / `RecipeSerializer` records and `serverLevel.recipeAccess()`.
   - Migrated all `BlockBehaviour` overrides (`affectNeighborsAfterRemoval`, 4-arg `getAnalogOutputSignal`, 5-arg `getCloneItemStack`, 6-arg `entityInside`, `BonemealSource`, `playerDestroy`), `Item` overrides (`appendHoverText`, `getCraftingRemainder`, `inventoryTick`, `releaseUsing`, `DataComponents.FOOD`), and `FoodProperties` (3-arg record).
4. **Client, Native Vulkan & Mixins**:
   - Migrated `ClientEventHandler` (`RegisterEvent` + `ClientRegistries.*`, `ClientPacketDistributor`), `HHKeyBindings` (`InputConstants.Type.KEYBOARD`, `KeyMapping.Category.GAMEPLAY`), `HHRecipeBookScreen`/`CaskGUI`/`KegGUI` (`GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `0xFF404040` text alpha, `getRawHoveredSlot()`), `CaskMenu`/`KegMenu`, all 3 particles (`SingleQuadParticle`), all 5 `EntityRenderer`s + `EntityModel`s (`EntityRenderState`, `SubmitNodeCollector`, `PoseStack.rotate`), and all 10 `BlockEntityRenderer`s.
   - Verified `0` GL/GLFW/`GlStateManager` references across all 380 compiled classes.
   - Updated `hearthandharvest.mixins.json` & `hearthandharvest.moonlight.mixins.json` (`JAVA_25`), retargeted `HarvestFarmlandMixin` (`npc/villager/Villager`), `HorseHurtMixin` (`hurtServer`), and `VillagerPickUpMixin` (`wantsToPickUp(ServerLevel, ItemStack)`), and cleaned `META-INF/enumextensions.json` (removed obsolete `RecipeBookCategories` and `Boat$Type` entries).
5. **Resources & Data**:
   - `pack.mcmeta` (`min_format: 104, max_format: 129`), `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`).
   - Migrated 60 loot tables (`function`/`functions` -> `modifier`/`modifiers`, integer `rolls`), 108 recipes (flat string ingredients), advancements (`"recipes": [...]`), and generated 113 missing `assets/hearthandharvest/items/*.json` definitions (`334/334` item coverage).

## Verification
- `verify_jar.py --skip-links`: `PASS` (`380` classes, `max_major=69`, `errors=0`, `warnings=0`).
- Static JAR audit: `gl_hits=0`, `bad_json=0`, `bad_png=0`, `non_mod4_block=0`, `oob_uv=0`, `item_defs=334/334`, `en_us_keys=1013` (`empty=0`), `adv_old=0`, `loot_old=0`, `worldgen_old=0`, `plural_tags=0`.

## Round 36/37 RegistryDataLoader Fixes
- `TrellisPlant.java`, `TrellisBlock.java:415`, `TrellisPlantInfo.java:67`: switched `shearDrop` from `ItemStack` (`Item.CODEC_WITH_BOUND_COMPONENTS`, which throws `Item ... does not have components yet` during `RegistryDataLoader`) to `ItemStackTemplate` (`ItemStackTemplate.CODEC` / `drop.create()`), compiled remotely on `qa-host-a` via `C:\jdk-25\bin\javac.exe --release 25` (zero `javax/` leaks).
- `trellis_plant/glow_berry.json`: converted mixed item+tag `planting_item` to `neoforge:ingredient_type: "neoforge:compound"` with `children: ["minecraft:glow_berries", "#c:seeds/glow_berry"]`.
- Migrated 49 JSONs (`38` worldgen features, `10` trellis plants, `1` `crow.json` biome modifier) to MC 26.4 schemas.
- `verify_jar.py --skip-links`: `errors=0 warnings=0`.
- Final JAR: `hearthandharvest-neoforge-26.4-26.4-1.5.0.jar` (`3600991` bytes, SHA-256 `A5FF2F0044590E6996C6DE0C809CAAD5E1DEFEC2462BA2D18B73C5D9D292AC3E`).
- Round 37/38: `trellis_plant/glow_berry.json` changed `planting_item` to `"minecraft:glow_berries"` (`c:seeds/glow_berry` does not exist in any of the 29 suites; matches the 9 passing `trellis_plant` files). Synced `work/r5-delight/hearthandharvest/{src/main/resources,build/resources/main}/...`. Final JAR: `3600937` B, SHA-256 `F6CAA0E08CFEF6972C53F3F3332F2C53C45F7CA1BFBAB0AA341052C84C206112`.

## Stage-2 RegistryDataLoader Fixes (r39 -> r40)
- `BottleCrateRecipe`, `CaskRecipe`, `KegRecipe`, `ShapelessRemainderRecipe`, `StompingBasinRecipe`: switched `ItemStack.CODEC`/`FluidStack.CODEC` -> `ItemStackTemplate.CODEC`/`FluidStackTemplate.CODEC` (+ `ExtraCodecs.optionalEmptyMap`) with lazy materialization — clears `createfood:hearthandharvest/*` and `hearthandharvest` recipe component errors.
- Compiled remotely on `qa-host-a` (`C:\jdk-25\bin\javac.exe --release 25`, 11 classes, 0 errors, 0 stub leaks); `TrellisPlant` `ItemStackTemplate` intact.
- JSONs migrated: `62` loot tables (`rolls`/`count` uniform, `modifiers`->`modifier`, `air`->`empty`), `9` advancements (`location`/`entity`/`player` arrays + `palm_half_cabinet` `neoforge:registered`), `74` recipes.
- Final JAR: `hearthandharvest-neoforge-26.4-26.4-1.5.0.jar` (`3601089` B, SHA-256 `9FAB34FE01D5415827D85A799B9482C8D44768873A316009B54EBA56E4B264CB`, `verify_jar.py --skip-links`: `errors=0 warnings=0`).
