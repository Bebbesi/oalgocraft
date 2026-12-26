# Saecularia Caudices: MC 26.4 port

- **Slug:** `saecularia-caudices`
- **Upstream repository:** `https://github.com/Communi-Suggestu/Saecularia-Caudices`
- **Branch / commit:** `version/26.4` @ `223c342334d495fa0aefe6a58e0d146fb4682423`
- **Licence (LICENSE file at that commit):** MIT (`LICENSE` file is MIT License, Copyright (c) 2022 Communi Suggestu; `neoforge/src/main/resources/META-INF/neoforge.mods.toml` states `license="GLGPLv3"`, left unchanged)
- **Mod id / version:** `saeculariacaudices` / `26.4.0.1`
- **Dependencies:** none (bundled as Jar-in-Jar inside `scena` and transitively inside `chiselsandbits`)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Placitum `0.0.97` / Tableau `0.0.90` (NeoForm `26.4-1`), Java 25
- **Built jar:** `saecularia-caudices-neoforge-26.4.0.1.jar`

## Changes

- Backported from MC `26.4.1` / NeoForge `[26.4.1.0-beta, 26.5)` to MC `26.4` / NeoForge `26.4.0.32-beta` (upstream published no `26.4.0.*` release on `ldtteam.jfrog.io`, jumping from `26.3.0.*` to `26.4.1.*`).
- `gradle.properties`: set `minecraft.version=26.4`, `common.neoform.version=26.4-1`, `neoforge.version=26.4.0.32-beta`, and `local.version=26.4.0.1`. (Upstream `fabric.*` properties are unused for the NeoForge build and left unchanged.)
- `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: set dependency ranges explicitly to `minecraft` `[26.4,26.5)` and `neoforge` `[26.4,)` (replaces Placitum placeholders that expanded to `[26.4]` and `[26.4.0.32-beta,)`).
- No Java source changes were required; both mixins (`CloneStackEventHandlerMixin` and `StructureTemplateMixin`) compiled cleanly against MC `26.4` / NeoForge `26.4.0.32-beta`.

## Removed or degraded

None.

## Build and checks

- `:core:build :core:publishToMavenLocal :neoforge:build :neoforge:publishToMavenLocal --no-daemon`: `BUILD SUCCESSFUL in 6m 20s` (project has no test sources).
- `check_jar.py`: `OK` (`mod saeculariacaudices 26.4.0.1 | license GLGPLv3`, `dep minecraft None [26.4,26.5)`, `dep neoforge None [26.4,)`, `2 classes, max major 69, 16 entries`). Nested jar-in-jar `META-INF/jarjar/saecularia-caudices-core-26.4.0.1.jar` present.
- Static mixin check against patched MC `26.4` / NeoForge `26.4.0.32-beta` sources:
  - `CloneStackEventHandlerMixin`: `ServerGamePacketListenerImpl.handlePickItemFromBlock` invokes `BlockState.getCloneItemStack(BlockPos, LevelReader, boolean, Player)` (`IBlockStateExtension`).
  - `StructureTemplateMixin`: `StructureTemplate.placeInWorld` invokes `BlockEntity.loadWithComponents(ValueInput)` with locals `BlockPos blockPos` and `BlockState state`.
- Not tested in game.
