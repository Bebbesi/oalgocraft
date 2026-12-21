# placebo (Placebo)

- **Upstream**: https://github.com/Shadows-of-Fire/Placebo (branch `26.1`, commit `b317b9b806d4340986fa5444383e20a7144c1974`)
- **Base**: `10.0.3` (upstream `26.1` branch)
- **License**: `MIT`
- **Status**: `PASS` (`BUILD SUCCESSFUL`, GL scan `0/0/0/0/0 GL11=0`, `VerifyJars: classes=181 methods=1639 fail=0`, isolated NF `26.4.0.32-beta` server boot: `Done (0.651s)!`, 0 errors)
- **Built jar**: `Placebo-26.4-10.0.3.jar` (`SHA256: e0912fc6542850de8b00afc502f1d3a0102927bff09659666a1806f06b56bf6e`)
- **Toolchain**: JDK 25, Gradle `9.4.1`, ModDevGradle `2.0.150`, NeoForge `26.4.0.32-beta`
- **Diff patch**: [changes.patch.txt](changes.patch.txt) (UTF-8 no BOM, LF, relative paths)

## Patches applied (26.1.2 -> MC 26.4 / NeoForge 26.4)
- `build.gradle`, `gradle.properties`: upgraded ModDevGradle `2.0.141` -> `2.0.150`, `mcVersion=26.4`, `forgeVersion=26.4.0.32-beta`, disabled unused dev-time `jeiVersion`/`jadeVersion` properties.
- `patreon/TrailsManager.java`, `patreon/WingsManager.java`: replaced `org.lwjgl.glfw.GLFW.GLFW_KEY_KP_{8,9}` with `InputConstants.KEY_NUMPAD{8,9}` (removes all LWJGL GLFW bytecode references).
- `patreon/PatreonPreview.java`, `patreon/PatreonUtils.java`, `patreon/wings/Wing.java`: updated `mc.gui.setTitle/setSubtitle/setTimes` -> `mc.gui.hud.*`, `ParticleTypes.ITEM_SNOWBALL` -> `ParticleTypes.SNOWFLAKE`, `PoseStack.mulPose(Axis.YN.rotationDegrees(90))` -> `PoseStack.rotateDegrees(Axis.YN, 90)`, and 7-arg `SubmitNodeCollector.submitModel(...)`.
- `menu/MenuUtil.java`, `menu/SimplerMenuProvider.java`, `menu/PlaceboContainerMenu.java`, `menu/FilteredSlot.java`, `menu/LockedSlot.java`: migrated `IContainerFactory` -> `ExtendedMenuSupplier` / `IMenuTypeExtension.create`, moved `BlockPos` sync to `SimplerMenuProvider.writeClientSideData`, added `Slot.Section` to `Slot`/`ResourceHandlerSlot` constructors, added `Prediction.SERVER_ONLY` to `Player.drop` and `Inventory.placeItemBackInInventory`.
- `systems/mixes/JsonMix.java`, `systems/mixes/MixRegistry.java`, `PlaceboClient.java`: replaced removed `PotionBrewing.Mix` with local `JsonMix.Mix` record and made `MixRegistry.applyMixes()` a safe no-op (MC 26.4 replaced `PotionBrewing` with data-driven `BrewingRecipe`).
- `registry/DeferredHelper.java`: updated `CriterionTrigger` package (`net.minecraft.advancements.triggers`), `ExtendedMenuSupplier`, `Holder.unwrapKey()`, non-generic `Feature` and `MapCodec<T>` `StructureProcessor` registry helpers, and reflective `MappedRegistry.unfreeze(boolean)` call.
- `util/DrawsOnLeft.java`, `util/Offset.java`, `screen/TickableTextList.java`, `commands/SerializeLootTableCommand.java`: updated `GuiGraphicsExtractor.tooltip(..., 0)`, `SuggestLiteralString.suggestLiteral(...)`, removed deprecated `MultiBufferSource` `render` overload, migrated `Commands.LEVEL_GAMEMASTERS` -> `CommandPermissionLevels.LEVEL_GAMEMASTERS`, `ResourceOrIdArgument.lootTable` -> `LootTableArgument.lootTable(LootContextParamSets.ALL_PARAMS)`, and `ctx.getSource().getServer().registryAccess()`.
- `datagen/DataGenBuilder.java`, `datagen/LegacyRecipeProvider.java`, `util/data/DynamicRegistryProvider.java`, `mixin/DatagenModLoaderMixin.java`: updated to MC 26.4 `SingleRegistryBootstrap`, `DatapackBuiltinEntriesProvider.forWorldLayer`, `GatherDataEvent` `PackGatherer` API, `RecipeProvider(BootstrapContext, BootstrapContext)`, and updated `DatagenModLoader.begin` parameter order.
