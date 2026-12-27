# `berries_and_cherries` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `berries_and_cherries`
- **Version**: `1.1`
- **JAR**: `berries_and_cherries-1.1-mc26.4.jar` (`1110100` B, SHA-256 `E79EFC2985B6BC5D82DEEB30B5E60E856F8BEBF7FB9647024AFDD3E8C9016ACE`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Berries And Cherries (`berries_and_cherries`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Output JAR**: `out/jars_r4/berries_and_cherries-1.1-mc26.4.jar` (`1,096,027` B, `318` classes, `--release 25`, bytecode major `69`)
- **Upstream source**: exact 1.21.1 NeoForge `berries_and_cherries-1.1-neoforge-1.21.1.jar` (Modrinth `fltEIOux`)
- **Suite target**: `FarmersDelight-Suite-26.4.jar`
- **Verify**: `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` OpenGL/GLFW/`GlStateManager`, `0` non-mod4 PNGs, `0` OOB UVs.

## Key Changes
1. **Metadata & Data Packs**: Updated `neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), `pack.mcmeta` (`104`/`129`), `mixins.berries_and_cherries.json` (`JAVA_25`), renamed plural data folders (`recipes/` -> `recipe/`, `tags/blocks/` -> `tags/block/`, `tags/items/` -> `tags/item/`, `worldgen/configured_feature/` -> `worldgen/feature/`), fixed 7 worldgen BlockState schemas, generated missing `items/*.json`.
2. **UI / Vulkan / Screen Port**:
   - `BerryPressGUIScreen`: ported to `AbstractContainerScreen` (`super(..., 176, 166)`), `extractBackground(GuiGraphicsExtractor)`, `extractLabels(GuiGraphicsExtractor)`, `keyPressed(KeyEvent)`, `GuiGraphicsExtractor.blit(GuiPipeline.TEXTURED, ...)` — completely removed `RenderSystem.setShaderColor/enableBlend/defaultBlendFunc/disableBlend`.
   - `BerriesAndCherriesModScreens`: registered screen via `RegisterEvent` on `ClientRegistries.MENU_SCREEN` with explicit `ResourceKey`.
3. **Transfer / BlockEntity / Menu / Procedure Optimization**:
   - `BerriesAndCherriesModBlockEntities`: `@EventBusSubscriber(modid = "berries_and_cherries")`, `new BlockEntityType<>(...)`, registered `Capabilities.Item.BLOCK` with `VanillaContainerWrapper.of(blockEntity)`.
   - `BerryPressBlockEntity`: `ValueInput`/`ValueOutput`, `ContainerHelper.loadAllItems`/`saveAllItems`, `getUpdateTag(HolderGetter.Provider)`, `writeClientSideData(...)`, typed `craftingProgress`/`craftingTime` fields (eliminated per-tick `getPersistentData()` churn).
   - `BerryPressGUIMenu`: vanilla `Container` + 5-arg `Slot(..., Slot.Section.*)`, `placeItemBackInInventory(..., Prediction.SERVER_ONLY)`, `player.drop(..., Prediction.SERVER_ONLY)`.
   - `BerryPressUpdateTickProcedure` (876 lines -> 84 lines): direct `BerryPressBlockEntity` container logic, zero `IItemHandler` / `getPersistentData()` / anonymous-class allocations per tick.
   - `PROGRESSBARDISPLAY0..9Procedure`: direct `BerryPressBlockEntity` field lookup.
   - `BerryPressBlock`: `affectNeighborsAfterRemoval`, `getAnalogOutputSignal(..., Direction)`, `player.openMenu(provider)`.
4. **MC 26.4 Bulk Migrations**:
   - Scoped all `@EventBusSubscriber` annotations with `modid = "berries_and_cherries"` and removed `Bus.MOD`.
   - Injected explicit `.setId(ResourceKey)` into all blocks, items, and `BlockItem` wrappers.
   - `IronknifeItem`: `ToolMaterial` + `properties.sword(...)` + `getCraftingRemainder(ItemInstance)`.
   - Jam items: `getCraftingRemainder(ItemInstance)` + `InteractionResult use(...)`.
   - All bushes/trees/jars/procedures: `noCollision()`, `entityInside(..., InsideBlockEffectApplier, boolean)`, `onDestroyedByPlayer(..., ItemStack, boolean, FluidState)`, `neighborChanged(..., Orientation, ...)`, `getStructureTemplateManager().get(id).orElse(null)`, `level.getRandom()`, `ItemUseAnimation`, `MobEffects.SPEED`, `PushReaction.POPPED`, `npc.villager.Villager`, `sendSystemMessage`, safe `EnumProperty<Direction>` casts.
   - Removed unused `BerriesAndCherriesModVariables` legacy SavedData networking and obsolete 1.21.1 `jei_recipes` classes (Berry Press executes in `BerryPressUpdateTickProcedure`).

## Round 37/38 RegistryDataLoader Fixes
- `data/berries_and_cherries/worldgen/feature/green_grape_spawn.json`: clamped `minecraft:offset` `y` trapezoid from `min: -24, max: 24` to `min: -16, max: 16`.
- `verify_jar.py --skip-links`: `errors=0 warnings=0`. Final JAR: `1110045` B, SHA-256 `379F4A22377647BDFB40B7D6F5CB6FFA2E2B95A106C54BA8C067AFED133FCD9B`.
