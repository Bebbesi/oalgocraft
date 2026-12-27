# Create: Filters Anywhere — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `createfiltersanywhere`
- **Version**: `2.8.0-mc26.4`
- **Display Name**: `Create: Filters Anywhere`
- **Author**: `iwolfking`
- **License**: `GNU AGPL 3.0`
- **Dependencies**: `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.7,)` (optional)
- **Bytecode**: Java 25 (`--release 25`, class major `69`), 61 classes (55 java files)
- **Verification**: `verify_jar.py` PASS (`0 errors, 0 warnings, 0 new link problems`)

## Ecosystem Audit Against `C:\oalgo_v3_test\game\mods\`
- **Kept (10 mixin configs)**: `createfiltersanywhere.ae2.mixins.json`, `ars_nouveau`, `create`, `mixins` (vanilla Allay), `modularrouters`, `oritech`, `pipez`, `refinedstorage`, `sophisticatedcore`, `toms_storage`.
- **Dropped (missing mods / not on compile suite)**:
  - `laserio`: removed `createfiltersanywhere.laserio.mixins.json` and `mixin/compat/laserio/MixinBaseCardCache.java`.
  - `railcraft`: removed `createfiltersanywhere.railcraft.mixins.json` and `mixin/compat/railcraft/MixinContainerTools.java`.
  - `apotheosis`: removed `api/util/apotheosis/` and `attributes/impl/apotheosis/` and registration block in `CreateFiltersAnywhere.java`.
  - `ftbfiltersystem` (`SmartFilter` absent in `FTB-Suite-26.4.jar`): removed `FFSFilterHandler.java` and `FilterType.FTB`.
  - `enderio` (not in `compile_and_pack.py` `SUITE_JARS` / requested ecosystem list): removed `EnderIOFilterHandler.java`, `compat/enderio/EnderIOCapabilitiesRegistry.java`, and `FilterType.ENDERIO`.
  - Obsolete `datagen/` removed (`assets/createfiltersanywhere/lang/en_us.json` is already bundled).

## Key Migration Changes
1. **Metadata (`gradle.properties`, `META-INF/neoforge.mods.toml`)**:
   - Restored real `mod_id=createfiltersanywhere`, `mod_version=2.8.0-mc26.4`, `mod_name=Create: Filters Anywhere`, author `iwolfking`, license `GNU AGPL 3.0`, and optional `create [6.0.7,)` dependency.
   - Removed dropped `laserio` and `railcraft` `[[mixins]]` entries.
2. **NeoForge 26.4 Transfer API & Registries**:
   - `EnergyAttributeHelper`: migrated to `Capabilities.Energy.ITEM` + `EnergyHandler` + `ItemAccess.forStack(stack)` with `stack == null || stack.isEmpty()` empty guard (prevents `IllegalArgumentException`).
   - `HasDataComponentAttribute` & `IsItemAttribute`: replaced `Registry.get(id)` with `.getOptional(id).orElse(null)` and `item.getDescription()` with `item.getName(item.getDefaultInstance())`.
3. **Old-World Memory-Leak Fix**:
   - `CFATests`: converted static `Level level` field to `WeakReference<Level>` and cleared it on `LevelEvent.Unload` and `ServerStoppedEvent`.
4. **Mixin Audit & Fixes (all targets verified via `javap` against live suite JARs & MC 26.4)**:
   - `MixinAttributeFilterItem` & `MixinListFilterItem`: `Screen.hasControlDown()` -> `Minecraft.getInstance().hasControlDown()`; `MixinListFilterItem` targets `CreateItemStackHandler.getStackInSlot(I)`.
   - `MixinClientFilterItem`: updated `FilterItem.appendHoverText` signature to `(ItemStack, TooltipContext, TooltipDisplay, Consumer<Component>, TooltipFlag)` and `Minecraft.getInstance().hasControlDown()`.
   - `MixinAttributeFilterScreen`: `InputConstants.isKeyDown(InputConstants.KEY_DELETE)`, `ClientPacketDistributor.sendToServer(...)`, and `this.getRawHoveredSlot()`.
   - `MixinItemFilterBlockEntity` (Oritech): updated target class to `ItemFilterBlockEntity$DelegatingFilterInventory` and method descriptor to `canInsert(ItemResource, int)` with verified `@Local` ordinals.
   - `MixinSophItemMatcher` (SophisticatedCore): updated `FilterLogic.stackMatchesFilter` target descriptor to `(ItemStack, Item, int, boolean, DataComponentMap)Z`.
   - Verified `MixinFuzzyPriorityList`, `MixinPrecisePriorityList`, `MixinStorageExportStrategy`, `MixinFilterSet`, `MixinBulkItemMatcher`, `MixinContainerModule` (`ModuleMenu.isItemOKForFilter`), `MixinItemStackHashingStrategy`, `MixinSimpleItemMatcher`, `ItemPipeTypeMixin`, `MixinFilter`, `MixinSimpleItemFilter`, `MixinAllayEntity`, `MixinFilterMenu`, `MixinFilterScreen`, `MixinFilterScreenPacket`, `MixinListFilterItemStack`.
   - All mixin configs use `compatibilityLevel: "JAVA_25"`, zero interface targets, client mixins under `"client"`.

## Caveats
- EnderIO compat classes were dropped because `EnderIO-Suite-26.4.jar` is not part of the shared `compile_and_pack.py` suite classpath; all other live ecosystem integrations remain active.
- `Config.LASERIO_COMPAT` field remains defined in `Config.java` (harmless unused config key) to avoid breaking existing server config schemas.
