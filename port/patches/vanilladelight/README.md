# vanilladelight — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port Patch

## License Scope
Full MIT License (`LICENSE`). Code, data, and generated `items/*.json` definitions are included in this patch.

## Build & Target
- Minecraft `26.4` (native Vulkan renderer, Java `25`, class major `<= 69`)
- NeoForge `26.4.0.32-beta` (`net.neoforged.moddev` `2.0.150`, Gradle `9.9.4`)
- Pack suite dependencies: `farmersdelight` (`[1.3.0,)` from `FarmersDelight-Suite-26.4.jar`), optional `jei` (`JEI-Suite-26.4.jar`)
- Built jar verified structurally: `vanilladelight-neoforge-26.4-1.21.1-1.0.7.jar` (`178` classes, max major `69`, `1154` entries, no OpenGL/GLFW/GlStateManager/Fabric references).
- Build parameters: pass `-PpackModsDir=<pack_mods_dir>` (or env `OALGO_MODS_DIR`).
- **Not tested in game.**

## Summary of Changes
- Upgraded Gradle/ModDevGradle to `9.9.4` / `2.0.150`, Java `25`, `neoforge.mods.toml` for MC `26.4` / NF `26.4.0.32-beta`.
- Ported inventory & behavior layer (`BehaviorBlockEntity`, `BehaviorBuilder`, `BehaviorInteractionHandler`, `BehaviorInteractions`, `JsonModularBehavior`, `CommonCuttingBoardBlockEntity`, `CommonStoveBlockEntity`) from removed `net.neoforged.neoforge.items.*` to NeoForge 26.4 Transfer API (`ResourceHandler<ItemResource>`, `ItemStacksResourceHandler`, `VanillaContainerWrapper`, `PlayerInventoryWrapper`, `ItemUtil`, `Transaction`, `VDTransferHelper`).
- Ported the 4 modular dynamic block models (`DynamicModularCabinetBakedModel`, `DynamicPatternedCabinetBakedModel`, `DynamicModularCuttingBoardBakedModel`, `DynamicModularStoveBakedModel`) and `EmptyBakedModel` from removed `IDynamicBakedModel`/`IUnbakedGeometry`/`IGeometryLoader`/`ItemOverrides` to `DynamicBlockStateModel` + `BlockStateModelPart` (`VDModelPart`), loaded via `ModelEvent.ModifyBakingResult` in `FurnitureClientEvents`.
- Added `VDQuadHelper` and updated `CabinetQuadBuilder`, `CuttingBoardQuadBuilder`, and `FurnitureQuadBuilder` for the MC 26.4 `BakedQuad` record (`BakedQuad.MaterialInfo`, `BakedNormals`, `BakedColors`, `UVPair.pack`, `ChunkSectionLayer`).
- Ported `CommonCuttingBoardRenderer` and `CommonStoveRenderer` to `BlockEntityRenderer<T, S>` + `SubmitNodeCollector` + `ItemModelResolver` / `ItemStackRenderState`.
- Migrated block entity renderers and particle providers (`ModularFlameParticle` -> `SingleQuadParticle`) to `DependentDeferredRegister`.
- Migrated `BlockEntity` persistence and networking to `ValueInput`/`ValueOutput`, `CompoundTag` Optionals (`getStringOr`, `getIntOr`, `getBooleanOr`, `getCompoundOrEmpty`, `keySet`, `getListOrEmpty`), `TypedEntityData`, and `ComponentSerialization.CODEC`.
- Ported `ModularCuttingBoardRecipe` (`CraftingRecipe`, `RecipeSerializer` record, `ShapedRecipe.MAP_CODEC`/`STREAM_CODEC`) and JEI `ICraftingCategoryExtension.getIngredients` (`List<SlotDisplay>`).
- Migrated `ModBlockEntityTypes` to `new BlockEntityType<>(...)`, `ModConfig.Type` to `LOCAL`/`SYNCED`, `ItemInteractionResult` to `InteractionResult`, `DataComponents.DYE`, `DataComponents.COOKING_FUEL`, `DataComponents.COMPOSTABLE`, `DataComponents.USE_REMAINDER`, `BlockSoundSets`, `SoundEvents`, `AddServerReloadListenersEvent`, `SimpleJsonResourceReloadListener<JsonElement>` (`ExtraCodecs.JSON`, `FileToIdConverter`), `ToolMaterial`, `sendOverlayMessage`, and removed obsolete `EventBusSubscriber.Bus` / `Block.CODEC` / `onRemove` / `appendHoverText` overrides.
- Migrated data via `migrate_data_26_4.py` (`loot_tables=40, recipes=56`) and generated `107` MC 26.4 `assets/vanilladelight/items/*.json` definitions.

## Known Caveats & Deferred Features
- **Not tested in game.**
- `FoodValues` `.fast()` and `.effect(...)` calls were removed because MC 26.4 moved them from `FoodProperties.Builder` to `DataComponents.CONSUMABLE`; food items currently keep nutrition and saturation only (effects/fast eating need a follow-up `CONSUMABLE` component pass).
- `ModelSwap` and `CookingPotRenderer` dyed cooking pot replacement are stubbed/deferred so FarmersDelight's default cooking pot model remains intact.
- `DynamicFurnitureBakedModel` (used only by optional external furniture addon JSONs) and animated overlay quads in `FurnitureBlockEntityRenderer` are stubbed.
- `DefaultMaterialResolver` leaves block-color tinting untinted (`-1`) because `BlockColors.getColor` was replaced by `BlockTintSource` in MC 26.4.
- `BehaviorInteractions` compostable chance falls back to `1.0f` when `DataComponents.COMPOSTABLE` is present rather than evaluating `ResolvableInt`.
- `BehaviorInteractionHandler` marks the virtual block changed immediately on positive `insert`/`extract` instead of waiting for transaction commit (`TransactionContext.addCloseCallback` is absent).
- `CookedRedMushroomItem` removes `MobEffects.WITHER` without firing removed `EventHooks.onEffectRemoved(..., EffectCures.MILK)`.
- `FurnitureInteractionEvents`/`FurnitureInteractionHandler` match `ItemTags.AXES` instead of removed `ItemAbilities.AXE_WAX_OFF`/`AXE_SCRAPE`.
- `FurnitureRendererCompatibility` no longer triggers `LevelRenderer.allChanged()` (removed in MC 26.4).
- `SweetFishSoupItem` uses `SoundEvents.GENERIC_EAT` in place of removed `SoundEvents.CAT_PURR`.
- `CommonCuttingBoard` and `ModularFurnitureBlock`/`ModularStoveBlock` dropped removed `Block.onRemove` overrides (item drops on break should be verified at runtime).
- `ModItems.COPPER_KNIFE` uses `ToolMaterial.IRON` durability `250` with `KnifeItem.createAttributes(ToolMaterial.IRON, 0.5F, -2.0F)`.
- Binary `gradle/wrapper/gradle-wrapper.jar` is omitted from this text patch; use Gradle `9.9.4` locally when rebuilding from source.
