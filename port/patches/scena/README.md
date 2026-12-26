# Scena: MC 26.4 port

- **Slug:** `scena`
- **Upstream repository:** `https://github.com/Communi-Suggestu/Scena`
- **Branch / commit:** `version/26.4` @ `7c44f8315b5ca2a7ab5537bdd8afe42d054690b0`
- **Licence (LICENSE file at that commit):** MIT (MIT License, Copyright (c) 2022 Communi Suggestu)
- **Mod id / version:** `scena` / `26.4.0.1`
- **Dependencies:** `saeculariacaudices` `[26.4,26.5)` (built from `port/saecularia-caudices-26-4`, bundled as Jar-in-Jar inside `scena`, which is itself bundled as Jar-in-Jar inside `chiselsandbits`)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Placitum `0.0.97`, Java 25
- **Built jar:** `scena-neoforge-26.4.0.1.jar`

## Changes

- Backported from MC `26.4.1` / NeoForge `[26.4.1.0-beta, 26.5)` to MC `26.4` / NeoForge `26.4.0.32-beta` (upstream published no `26.4.0.*` release on `ldtteam.jfrog.io`, jumping from `26.3.0.*` to `26.4.1.*`).
- `gradle.properties`: set `minecraft.version=26.4`, `common.neoform.version=26.4-1`, `neoforge.version=26.4.0.32-beta`, `local.version=26.4.0.1`, and `communi.suggestu.saecularia.caudices.version=26.4.0.1`. (Upstream `fabric.*` properties are unused for the NeoForge build and left unchanged.)
- `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: set dependency ranges explicitly to `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, and `saeculariacaudices` `[26.4,26.5)`.
- `settings.gradle`: commented out `modernFabric(':fabric')` because only NeoForge is built and `:fabric` attempted to resolve `com.communi-suggestu.saecularia-caudices:fabric:26.4.0.1`.
- No Java source changes were required.

## Removed or degraded

- None beyond upstream `version/26.4` (upstream already excludes `com/communi/suggestu/scena/mixin/terrain/**Mixin.java` in `neoforge/build.gradle` with `"client": []` in `scena.terrain.mixins.json`, and keeps NeoForge `FluidType` extension fallbacks noted for 26.4.1).
- Unchanged upstream access transformer warnings reported by `neoFormTransformSource` (stale entries in `common/forge.accesstransformer.cfg` lines 2, 3, 7, 8, 9, 10, 13 and `common/accesstransformer.cfg` lines 1, 6; build succeeded without touching them).

## Build and checks

- `:core:build :core:publishToMavenLocal :neoforge:build :neoforge:publishToMavenLocal --no-daemon`: `BUILD SUCCESSFUL in 5m 31s` (`:core:test` and `:neoforge:test` passed).
- `check_jar.py`: `OK` (`mod scena 26.4.0.1 | license MIT`, `dep neoforge None [26.4,)`, `dep minecraft None [26.4,26.5)`, `dep saeculariacaudices None [26.4,26.5)`, `78 classes, max major 69, 128 entries`).
- Nested Jar-in-Jar scan: `META-INF/jarjar/neoforge-26.4.0.1.jar` (`saeculariacaudices` `26.4.0.1`, `[26.4,26.5)` / `[26.4,)`, 2 classes, 0 GL/GLFW/GlStateManager/Fabric refs) and `META-INF/jarjar/scena-core-26.4.0.1.jar` (199 classes, 0 GL/GLFW/GlStateManager/Fabric refs).
- Static check of the 4 method-targeting mixins (`AbstractClientPlayer.getFieldOfViewModifier`, `IBlockExtension.getModelData`, `LevelChunk.<init>`, `Player.isScoping`) against patched MC `26.4` / NeoForge `26.4.0.32-beta` sources: all match.
- Not tested in game.
