# bughunt-18 Patch Bundle (Create-C1-Addons Part 2 + Create-Kotlin-C1 + AE2-C1-Addons + Create Base `#1774`)

- **Host:** `<worker-host>` (`<local-path>` Temurin 25.0.5.1, `--release 25`, remote scratch `<local-qa-sandbox>` cleaned)
- **Scope Audited:** 95 mod JARs + `appliedtacz` (`AE2-Suite-26.4.jar`) + Create base BEs (`Create-Suite-26.4.jar`) — **8,004 classes scanned** (`major=69`, `0` GL/GLFW/`GlStateManager`)
- **Staged Output:** **28 target JARs patched** (`127` replace: `122` `.class` + `5` `.json`; `1` delete)
- **Manifest:** `out/patches/bughunt/bughunt-18/patch_manifest.json` (`SHA-256: E66056BD396056E5D3898617DD97C5E7E4CF473C458338EF5D2C038FDEE78534`)

## Summary of Fixes & Java 25 Optimizations

### 1. Null-Level BE `setRemoved()` Failures (`#1774` — fixes ~815 / 975 probe failures!)
- **`Create-Suite-26.4.jar`** (`4` `.class`): Added `this.level != null` guards in `KineticBlockEntity.remove()` (~785 failures), `SmartFluidTankBehaviour.unload()` (14), `MechanicalBearingBlockEntity.remove()` (6), and `LinearActuatorBlockEntity.remove()` (4).
- **`bits_n_bobs-26.4-2.3.5.jar`** (`1` `.class`): Added `this.level != null` guard in `FlywheelBearingBlockEntity.remove()`.
- **`er2create-1.0.4-mc26.4.jar`** (`3` `.class`): Overrode `setRemoved()` in `EnergizerDisplaySourceEntity`, `ReactorDisplaySourceEntity`, and `TurbineDisplaySourceEntity` to safely set `this.remove = true` and return when `level == null` (fixes 5 ZeroCore `getCurrentWorld` NPEs).

### 2. Live Startup Crash, Vulkan Crash & Broken Models/Sprites/Fluids
- **`fluidlogistics-1.3.3-mc26.4.jar`** (`5` `.class`):
  - **Fatal JEI async startup crash:** Replaced `IRecipeHolderType.create(...)` with `mezz.jei.api.recipe.RecipeType.createRecipeHolderType(...)` in `FluidLogisticsJEI` for `create:mystery_conversion` and 5 basin types (matches Create's `RecipeTypeDataMap` keys).
  - **O(25,826) -> O(1) recipe scan:** Rewrote `FillingRecipeTransfer.findRecipe()` to use `recipeMap().byType(AllRecipeTypes.FILLING.getType())`.
  - **StreamCodec safety:** Switched `FluidSchematicPlacePacket`, `MechanicalFluidGunPackets$SprayParticlePacket`, and `FaucetDripParticlePacket` to `OPTIONAL_STREAM_CODEC`.
- **`pantographsandwires-0.2.3-C6-mc26.4.jar`** (`1` `.class`): Added `.setLineWidth(1.0F)` to both vertices in `ClientUtils.renderDebugLine()` (fixes Vulkan `RenderTypes.linesTranslucent()` missing vertex element crash).
- **`create_security-2.01-mc26.4.jar`** (`3` `.class`, `2` `.json`): Fixed 18 cyclic block model warnings by pointing `card_reader.json` & `card_reader_on.json` to `create_security:custom/card_reader` with `#1`/`particle` textures; guarded `ReaderBE.tick()` to server-only; fixed Netty `Unpooled.buffer()` leak & non-optional `ItemStack.STREAM_CODEC` in `SmartEncryptedInventory$SyncedEncryptedStackHandler`.
- **`solarpunk-2.2.1-mc26.4.jar`** (`4` `.class`): Added `@SubscribeEvent onRegisterFluidModels(RegisterFluidModelsEvent)` in `ModClientEvents` registering `FluidModel.Unbaked` with original textures and tint colors for all 10 fluids (`molten_salt`, `biofuel`, `fertilizer`, `rich_fertilizer`, `steam`, `deuterium`, `hydrogen`, `oxygen`, `hemp_seed_oil`, `algae_culture`).
- **`createatomic-1.3.2-mc26.4.jar`** (`1` `.json`): Removed erroneous `"parent": "minecraft:block/cube_all"` from `models/block/turbine/block.json` (fixes unresolved `#all` warnings).
- **`appliedcreate-1.1.8-mc26.4.jar`** (`1` `.class`, `1` `.json`, `1` delete): Fixed `p2p_tunnel_stress.json` parent `ae2:part/p2p/p2p_tunnel_base` -> `ae2:part/p2p_tunnel_base`; switched `StressKeyRenderHandler.extract()` from `AtlasIds.BLOCKS` to `AtlasIds.ITEMS` and deleted duplicate `assets/minecraft/atlases/blocks.json`.
- **`ae2extras-26.4-1.0.0.jar`** (`1` `.class`): Redirected 8 removed `ae2:block/drive/cells/*` cell model paths in `AE2ExtrasStorageCellModels` to `ae2:block/drive_cell`.
- **`rechiseledae-26.4-1.0.1.jar`** (`1` `.json`): Removed duplicate `rechiseledae:item/chiseling_pattern` entry from `assets/minecraft/atlases/blocks.json`.

### 3. MC 26.4 Invisible GUI/EditBox Text (`alpha == 0`) & SDL3 Mouse Button Bugs
- **`createfactorycontroller-1.3.0-mc26.4.jar`** (`41` `.class`):
  - Fixed `alpha == 0` invisible GUI & EditBox text across 8 screens/widgets (`ArithmeticTubeSettingsScreen`, `BlueprintFormScreen`, `BlueprintLibraryScreen`, `ControllerSettingScreen`, `NetworkSettingsScreen`, `ControllerNameBar`, `ControllerAddressEditBox`, `FactoryControllerScreen`).
  - Fixed **SDL3 mouse-button bug** (`event.button() - 1` mapped SDL3 `RIGHT=3 -> 2` and `MIDDLE=2 -> 1`, breaking all right-clicks!) across `InteractiveAreaWidget`, `ArithmeticTubeSettingsScreen`, and `BlueprintFormScreen`.
  - Added `level.isLoaded(pos)` guard in `ControllerAccessor.getBlockEntity()` (protecting all 21 C2S packets) and switched `RequestStockPacket` to `ItemStack.OPTIONAL_STREAM_CODEC`.
- **`create_mobile_packages-0.7.8-mc26.4.jar`** (`6` `.class`): Fixed `alpha == 0` text in `MobilePackagerScreen`, `PortableStockTickerScreen` (`searchBox`/`addressBox`), and `NetworkSettingsScreen` (`nameBox`); switched `OpenEditMenuPacket` to `OPTIONAL_STREAM_CODEC`; added distance + `isLoaded()` guards before `getBlockEntity()` in `ToggleBeeReturnModePacket` & `ToggleFilterModePacket`.

### 4. Network Safety, Memory Leaks, Tick Perf & Mixin Cleanups
- **`realism-0.7.1-mc26.4.jar`** (`5` `.class`): Fixed Netty direct-memory ByteBuf leak (`try/finally message.release()`), added length bounds check (`0..1_048_576`) in `RNetworkingImpl$NeoForgePacket`, and null-checked packet reader lookup in `RNetworking.handleInternal()`.
- **`createmetalogistics-0.4.7a-mc26.4.jar`** (`6` `.class`): Added `level.isLoaded(packet.blockPos)` guards to all 6 Kotlin payload handlers + replaced uncaught `IllegalStateException` crash in `PartialTicketItemEntryEditPacket` with safe return.
- **`AE2-Suite-26.4.jar` (`appliedtacz`)** (`2` `.class`): Converted static strong `RecipeManager` reference in `WorkbenchUpgradeRecipeEvents` to `WeakReference<RecipeManager>` (fixes cross-reload leak) and bounds-checked `SyncIngredientCountsPacket.decode()` (`0..4096`).
- **`aipatternforge-26.4-1.3.3.jar`** (`2` `.class`): Added bounds checks (`0..100_000` / `0..1024`) in `SyncRecipesPayload.read()`.
- **`appliedsoul-26.4-build.1.jar`** (`4` `.class`): Eliminated 25-chunk BE `BlockPos` copy + double lookup + permanent 5-tick `URGENT` polling in `SoulCollectorLogic` (zero-alloc direct `chunk.getBlockEntities().values()` + `SLOWER` when idle); eliminated per-tick `List.copyOf` allocations & redundant `SIMULATE+MODULATE` in `SoulBroadcastLogic`.
- **`appliedsticks-26.4-3.0.0.jar`** (`4` `.class`): Replaced per-tick full ME network dump `getAvailableStacks()` in `HandlerAE2.countItems()` with O(1) `extract(SIMULATE)`; fixed `ServerPlayer` leak (`WeakHashMap`) + cached `TagKey` in `ServerEvents`; eliminated per-frame `PreviewRender` allocation when not holding stick in `ClientEvents`.
- **`create_mechanical_spawner-1.3.2-6.0.10-mc26.4.jar`** (`1` `.class`): Unified `ModRecipes.SPAWNER_TYPE` with `SpawnerRecipe.Type.INSTANCE` and replaced O(25,826) `getRecipes().stream()` in `findSpawner()` with O(1) `recipeMap().byType(...)`.
- **`createpackage-1.0.0-mc26.4.jar`** (`4` `.class`): Replaced O(25,826) `getRecipes()` scan in `MachinePlanFactory.findPressurizingRecipe()` with O(1) `recipeMap().byType(...)`.
- **`applied_extended_crafting-26.4-1.2.0.jar`** (`1` `.class`): Eliminated 343-block/tick idle alternator scan in `EnderCrafterPatternProviderBlockEntity.serverTick()`, cached 20-tick scan while processing, and added `level.isLoaded()` guard.
- **`ae2growthtiers-26.4-2.3.0.jar`** (`7` `.class`): Added `serverLevel.isLoaded()` neighbor chunk guards in `GrowthAcceleratorTiers$TieredBE`.
- **`ae2things-1.4.2-mc26.4.jar`** (`1` `.class`): Removed `(short)` overflow cast on `storedItems` in `DISKCellInventory.persist()`.
- **`applied-generators-26.4-0.3.4.jar`** (`4` `.class`): Added `level.isLoaded()` neighbor guards in `FluxCellBaseBlockEntity` & `IEnergyExtractor`; stopped offline per-tick `saveChanges()` spam in `SmelterBlockEntity`.
- **`applied_ammo_box-1.2.5-mc26.4.jar`** (`1` `.class`): Guarded `WirelessAmmoBoxItem.inventoryTick()` against mutating DataComponents every tick when unpowered and already cleared.
- **`create_mixed_casing-1.1.1-mc26.4.jar`** (`1` `.class`) & **`create-more-girder-26.4-2.3.0.jar`** (`3` `.class`): Resolved `@Unique` field collision (`createCasing$newCasing` -> `private createMixedCasing$newCasing`) and `@Accessor` collision (`getCurve` -> `cmg$getCurve`).

## Verification
- `javac --release 25` (`0` errors across all 17 recompiled groups) + OW2 ASM 9.11 (`COMPUTE_MAXS`, explicit frames, `0` errors)
- `javap -v`: **122/122 `.class` PASS** (`max_major=69`, `0` GL/GLFW/`GlStateManager`)
- OW2 ASM 9.11 `CheckClassAdapter`: **122/122 PASS**
- `java -Xverify:all`: **122/122 PASS** (`optionalLinkNote=0`, `verifyFail=0`)
- 1:1 inner-class parity check vs original JARs: **100% exact match**
- `json.load`: **5/5 staged JSONs + `patch_manifest.json` PASS**
