# create-meta-logistics (MC 26.4 / NeoForge 26.4.0.32-beta / Kotlin 2.4.21 / Vulkan)

- **Artifact**: `out/jars/createmetalogistics-0.4.7a-mc26.4.jar` (825,925 bytes)
- **SHA-256**: `9BB8F4E8FA61DECAB375277CF125FAED3C7445FFFE85B25C3453B4E8E98627CA`
- **Mod ID**: `createmetalogistics` (bundles ported `create_factory_abstractions` `1.4.8-mc26.4` in `META-INF/jarjar/` as `ZIP_STORED` with `metadata.json`)
- **Bytecode**: Kotlin 2.4.21 / `JvmTarget.JVM_25` (class major `69`), 288 `createmetalogistics` classes + 90 `create_factory_abstractions` classes
- **Verification**: `verify_jar.py` **PASS** (`errors=0, warnings=0, check_jar_links.py rc=0: 378 changed classes, 0 new problems`)

## Key Changes — `create_factory_abstractions` (`work/create-kotlin-meta-logistics/cfa/`)
1. Decompiled nested `META-INF/jarjar/create_factory_abstractions-1.21.1-1.4.8.jar` with Vineflower (90 pure Java classes).
2. `Identifier`, `ResourceKey.identifier()`, `net.createmod.catnip.api.*`, `net.createmod.catnip.api.lang.LangBuilder`, `com.simibubi.create.foundation.render.MultiBufferSource`.
3. Transfer API (`CreateItemStackHandler`, `TransferHelper`, `ResourceHandler<ItemResource>`, `Capabilities.Item.BLOCK`).
4. `ItemKeyGuiHandler` & `SlotAmountRenderer`: `GuiGraphicsExtractor`, `Matrix3x2fStack`, `GuiPipeline.TEXTURED`, `0xFFFFFFFF` opaque text alpha, zero `RenderSystem.enableBlend/disableBlend`, `Minecraft.getInstance().gui.screen()`.
5. NBT/Serialization/Recipes: `ItemStack.OPTIONAL_CODEC`, `getIntOr`/`getStringOr`/`getCompoundOrEmpty`/`getListOrEmpty`, `recipe.placementInfo().ingredients()`, `recipe.display()`.

## Key Changes — `createmetalogistics` (`work/create-kotlin-meta-logistics/`)
1. Dropped optional compat for mods absent in MC 26.4 (`integration/emi/`, `CreateAdditionalLogisticsRegex.kt`, `mixin/compat/ProductionOrderManagerMixin.java`, `mixin/compat/BuiltInPackagerAttachedHandlerMixin.java`, obsolete `datagen/` classes except `ModCustomDeployingRecipes.kt`).
2. `LogisticsMod.kt`: `ModConfig.Type.SERVER` -> `SYNCED`; `RegisterMenuScreensEvent` -> `DependentDeferredRegister.createMenuScreens`; `ChunkLoader.register(modEventBus)`.
3. `ModBlocks.kt` / `ModItems.kt` / `ModBlockEntities.kt`: `registerBlock`/`registerItem` passing pre-keyed `props` (`.setId()` guaranteed!), `BlockSoundSets`, 4-arg `isViewBlocking`, `BlockEntityType(constructor, block)`, 5-arg `appendHoverText`.
4. `ChunkLoader.kt`: `DeferredRegister<TicketType>` (`Registries.TICKET_TYPE`, `TicketType(timeout, flags)`), `addTicketWithRadius`, clears `resetEmptyTimeTasksInLevels` on `ServerStoppedEvent` (prevents `ServerLevel` leak!).
5. `SimpleConnectedBlockItem.kt`, `StationChunkLoaderBlockItem.kt`, `ExpansionModuleBlockItem.kt`: `TypedEntityData.of(beType, tag)` via `blockEntityType()`, `InteractionResult.SUCCESS`/`SUCCESS_SERVER`, `player.sendOverlayMessage`, `blockEntityType.isValid`.
6. Screens/Menus/JEI (`cml-screens`): `ExtendedMenuSupplier`, `RegistryFriendlyByteBuf`, `ResourceHandlerSlot(be.inventory, be.inventory::set, ...)` + `Slot.Section`, `ContainerInput`, `ClientPacketDistributor.sendToServer`, `GuiGraphicsExtractor` + `GuiPipeline.TEXTURED` + `0xFF` alpha text colors, `CycleButton.builder`, `extractBackground`/`extractContents`/`extractRenderState`, `KeyEvent`/`InputConstants.KEY_*`, `TicketItemDecorator` (`extractMainDecorations`, 2D `Matrix3x2fStack`, `graphics.item`, zero GL/Lighting/BakedModel), `CreateJEI.getTypedRecipes`.
7. Content/Recipes (`cml-content`): `CreateItemStackHandler`, `Capabilities.Item.BLOCK`, `IMenuProviderExtension#writeClientSideData` on all 5 MenuProvider BEs, `ValueInput`/`ValueOutput` + `CompoundTag.get*Or`, `preRemoveSideEffects`, `affectNeighborsAfterRemoval`, `PresetCustomDeployerRecipe` (1-arg `assemble`, `PlacementInfo.NOT_PLACEABLE`), `RecipeSerializer(CODEC, STREAM_CODEC)` record, `Util.backgroundExecutor().execute`, `CreateLang.builder().forGoggles`.
8. Mixins (`createmetalogistics.mixins.json`, `JAVA_25`, no refmap): `GlobalStationMixin` (`getListOrEmpty`, `BlockPos.CODEC`, `ChunkPos.containing`, exact descriptors), `PackagerBlockEntityMixin` (`ResourceHandler<ItemResource>` HEAD inject), `LogisticallyLinkedBehaviourMixin` (verified descriptors).
9. Resources: extracted `assets/` + `data/` from original JAR, generated 8 `assets/createmetalogistics/items/*.json`, flattened all 11 recipe JSONs, fixed all 9 `minecraft:recipe_unlocked` `"recipes"` arrays, migrated all 6 `loot_table/blocks/*.json` to MC 26.4 `condition` schema, updated `neoforge.mods.toml` (`kotlinforforge`, `loaderVersion="[6,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`) & `pack.mcmeta` (`[104,0]..[129,0]`).

## Caveats
- `EDIT_TICKET_ADDRESS` deployer transform returns the original address unchanged because optional `createadditionallogistics` is not installed in MC 26.4.
- `ProductionOrderManagerMixin` (`createfactorycontroller`) and `integration/emi/` dropped because those optional mods are not installed in MC 26.4.
- `ManifestItem.nbtSize` measures serialized `FriendlyByteBuf.readableBytes()` instead of removed `NbtAccounterAccessor`.
