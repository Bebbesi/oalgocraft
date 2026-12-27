# `vanilladelight-neoforge-26.4-1.21.1-1.0.7` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `vanilladelight-neoforge-26.4-1.21.1-1.0.7`
- **Version**: `26.4`
- **JAR**: `vanilladelight-neoforge-26.4-1.21.1-1.0.7.jar` (`1983186` B, SHA-256 `D206BF284B91A365D6EB0B9661BC71410ABEC471CAE8BA8E0CF9C140BAC15075`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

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

## Round 5 Build & Audit Verification
- **Staged JAR:** `out/jars_r5/vanilladelight-neoforge-26.4-1.21.1-1.0.7.jar` (`1985832` B, `178` classes, `max_major=69`, SHA-256 `ef881fdfbf7ca15e2f9d7d6dfbdcd28c97f3163602b061921c39658c038b0eac`)
- **Static checks:** `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` GL/GLFW/`GlStateManager`, `bad_png=0, non_mod4_atlas=0, oob_uv=0, bad_json=0, plural_tags=0, bad_recipe_unlocked=0, missing_item_defs=0, missing_en_us=0` (`en_us` keys: `191`).
- **Round 5 fixes applied:** Removed stale refmap; added pack.mcmeta (104/129); added 17 dyed cooking pot en_us.json keys.
- **Live QA Mixin fix (`#1158`/`#1159`):** Removed obsolete `PlayerMixin` from `vanilladelight.mixins.json` (`Player` has 0 calls to `AbstractContainerMenu.stillValid(Player)` in MC 26.4; `ServerPlayerMixin` already wraps `stillValid`/`broadcastChanges`/`removed`). Updated JAR: `1982325` B, `178` classes, `max_major=69`, SHA-256 `90e20a8312eeda4b33c9e4885e64f87649726f2d9397f6795b0695ecc4641728`.
- **Live QA fix (`#1270`):** Added `.setId(...)` to all 44 block registrations in `ModBlocks.java` and all 91 item registrations in `ModItems.java` (compiled on `qa-host-a` with JDK 25 `--release 25`). Updated JAR: `1982630` B, `178` classes, `max_major=69`, SHA-256 `8385bb8ccd8cfb544b93dfd01f073205932a91d7e68d5a39f83effc616190ba5`.
