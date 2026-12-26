# Neruina: MC 26.4 port

- **Slug:** `neruina`
- **Upstream repository:** `https://github.com/Bawnorton/Neruina`
- **Branch / commit:** `stonecutter` @ `61c3f8f4c3dbdfc7e74a5809aa6b426c12e96ae0`
- **Licence (`LICENSE` file at that commit):** MIT (`Copyright (c) 2023-Present Bawnorton`)
- **Mod id / version:** `neruina` / `3.3.5`
- **Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `configurable [3.5.1,)`
  - Built against upstream Maven `com.bawnorton.configurable:configurable-neoforge:3.5.3+26.3` (API and annotation processor unchanged for 26.4).
  - Runtime requires the MC 26.4 port of `configurable` (`configurable-3.5.3+26.4-neoforge.jar`, PR #964), because upstream `3.5.3+26.3` declares `minecraft` `[26.1, 26.4)`.
- **Official release check:** Latest Modrinth and CurseForge releases are `3.3.5` for MC `26.3`; no official NeoForge `26.4` release exists at the time of this port.
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `neruina-3.3.5+26.4-neoforge.jar` (1,805,745 bytes; 78 classes, max class major 69, 129 entries; JiJs `github-api-2.0-rc.6`, `httpclient-4.5`, `httpcore-4.4`)

## Changes

1. `versions.json`, `stonecutter.properties.toml`: added a new `26.4-neoforge` variant targeting NeoForge `26.4.0.32-beta` with `neoforge_minecraft_dependency="[26.4,26.5)"` and `neoforge_dependency="[26.4,)"`; existing variants are unchanged.
2. `stonecutter.gradle.kts`: pinned `net.neoforged.moddev` to `2.0.150`.
3. `buildSrc/src/main/kotlin/neruina.common.gradle.kts`, `src/main/resources/META-INF/neoforge.mods.toml`: wired `neoforge_dependency` and `neoforge_minecraft_dependency` (with fallback defaults preserving existing versions).
4. `src/main/java/com/bawnorton/neruina/mixin/CommandManagerMixin.java`: guarded for `>=26.4`. MC 26.4 removed the `Commands.dispatcher` field and replaced it with `SuggestionBox`/`ParseBox` built inside `Commands.<init>(Consumer)`. The 26.4 branch injects before `CommandDispatcher.setConsumer(ResultConsumer)` and captures `@Local CommandDispatcher<CommandSourceStack> dispatcher` to keep `/neruina` command registration working.
5. `src/main/java/com/bawnorton/neruina/data/NeruinaDataGen.java`: guarded for `>=26.4` to use `gen.getVanillaPack(true).addProvider(mainPack -> new PackMetadataGenerator(mainPack)...)` matching the MC 26.4 `DataGenerator` API.

## Removed or degraded

None. All crash-handler, ticking catcher, errorable, blacklist, persistence, command, and auto-report features are preserved unchanged.

## Build and checks

- Built with Temurin JDK 25, Gradle wrapper `9.6.0`, Stonecutter `0.9.2`, `JDK_JAVA_OPTIONS=-XX:+IgnoreUnrecognizedVMOptions` (upstream run config passes `-XX:+AllowEnhancedClassRedefinition`):
  - `:26.4-neoforge:jar :26.4-neoforge:sourcesJar`: `BUILD SUCCESSFUL` (KSP/Fletching Table generated `neruina.mixins.json` and Configurable generated the config loader for `neruina`).
  - `:26.4-neoforge:runData` (part of `build`): failed only because upstream Maven `com.bawnorton.configurable:configurable-neoforge:3.5.3+26.3` restricts `minecraft` to `[26.1, 26.4)` during FML startup. Consequently `pack.mcmeta` is not bundled in the built jar; MC 26.4's `version.json` declares `data_major: 129`, `resource_major: 104`.
- `check_jar.py`: `OK` (`78 classes, max major 69, 129 entries`, 0 OpenGL/GLFW/`GlStateManager`/Fabric API references, all 18 mixin classes present, valid JSON/TOML, no unexpanded `${}`).
- Static Mixin verification (`javap -p -s -c` against patched MC `26.4` / NeoForge `26.4.0.32-beta` bytecode): verified all 18 mixins in `neruina.mixins.json` (14 runtime + 4 `@DevOnly` test mixins):
  - `CommandManagerMixin`: fixed for removed `Commands.dispatcher` field (injects at `CommandDispatcher.setConsumer` in `Commands.<init>`).
  - `CrashReportCategoryMixin`: `stackTrace` field OK.
  - `MinecraftServerMixin`: `runServer` -> `buildServerStatus()ServerStatus`, `stopServer` OK.
  - `PlayerListMixin`: `placeNewPlayer` OK.
  - `accessor.LevelChunkAccessor`: `removeBlockEntityTicker` OK.
  - `catchers.InventoryMixin`: `items`, `tick` -> `ItemStack.inventoryTick(Level,Entity,EquipmentSlot)` (slot index at local int ordinal 0), `load` OK.
  - `catchers.LevelChunkMixin` & `BoundTickingBlockEntityMixin`: `getBlockEntity`, `removeBlockEntity`, `tick` -> `BlockEntityTicker.tick` OK.
  - `catchers.LevelMixin`: `shouldTickDeath`, `guardEntityTick` -> `Consumer.accept` OK.
  - `catchers.ServerGamePacketListenerImplMixin`: `tickPlayer` -> `ServerPlayer.doTick()` OK.
  - `catchers.ServerLevelMixin`: `updatePOIOnBlockStateChange`, `tickChunk` -> `BlockState.randomTick`, `tick` OK.
  - `errorable.BlockEntityMixin`: `saveAdditional(ValueOutput)`, `loadAdditional(ValueInput)` OK.
  - `errorable.EntityMixin`: `level`, `saveWithoutId` -> `addAdditionalSaveData(ValueOutput)`, `load` -> `setAirSupply(I)`, `isInvulnerableToBase(DamageSource)` OK.
  - `errorable.ItemStackMixin`: `components`, private `<init>(Holder,int,PatchedDataComponentMap)` (delegated by 3 public constructors) OK.
  - `test.*` (`@DevOnly`): `CampfireBlockEntity.cookTick`, `CompassItem.inventoryTick`, `FarmlandBlock.randomTick`, `Zombie.tick` OK.
- `data/neruina/neruina/auto_report.json` and `data/neruina/storage/a.json` are custom mod data files requiring no MC 26.4 migration.
- Not tested in game.
