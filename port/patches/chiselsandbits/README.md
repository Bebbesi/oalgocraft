# Chisels & Bits: MC 26.4 port

- **Slug:** `chiselsandbits`
- **Upstream repository:** `https://github.com/ChiselsAndBits/Chisels-and-Bits`
- **Branch / commit:** `version/26.4` @ `d68d2e87ab9eda755da4ae87df86afa12d9b791b`
- **Upstream release note:** An official NeoForge `26.4.1` release exists on CurseForge (`chisels-and-bits-neoforge-26.4.1.1.jar`, `https://www.curseforge.com/minecraft/mc-mods/chisels-bits/files/10583560`, uploaded 2026-12-24), but it targets MC `26.4.1` / NeoForge `[26.4.1.0-beta,26.5)` and bundles `scena` `26.4.1.1` + `saeculariacaudices` `26.4.1.2` (`minecraft [26.4.1]`), so it cannot load unmodified on MC `26.4` / NeoForge `26.4.0.32-beta`.
- **Licence (LICENSE file at that commit):** MIT (The MIT License, Copyright (c) 2015 AlgorithmX2)
- **Mod id / version:** `chiselsandbits` / `26.4.0.1`
- **Dependencies:** `scena` `[26.4,26.5)` (built from `port/scena-26-4`, PR #1024; bundles `saeculariacaudices` `26.4.0.1` from `port/saecularia-caudices-26-4`, PR #1022). Both `scena` and `saeculariacaudices` are bundled via Jar-in-Jar inside the built JAR.
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Placitum `0.0.97` / Tableau `0.0.114`, Java 25
- **Built jar:** `chisels-and-bits-neoforge-26.4.0.1.jar` (`1998700` bytes, SHA-256 `824b874388c571a899772de500c414f117e84b060b0bf1ee6893bbf7548990ee`)

## Changes

- Backported from MC `26.4.1` / NeoForge `[26.4.1.0-beta,26.5)` to MC `26.4` / NeoForge `26.4.0.32-beta` (all rendering is already Vulkan-native via MC 26.4 `RenderPipeline` / `OitStage` snippets).
- `gradle.properties`: set `minecraft.version=26.4`, `common.neoform.version=26.4-1`, `neoforge.version=26.4.0.32-beta`, `local.version=26.4.0.1`, `communi.suggestu.saecularia.caudices.version=26.4.0.1`, and `communi.suggestu.scena.version=26.4.0.1`. (Upstream `fabric.*`, `curse.*`, and `wiki.*` properties are unused for the NeoForge build and left unchanged.)
- `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: set dependency ranges explicitly to `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, and `scena` `[26.4,26.5)`.
- `settings.gradle`: commented out `modernFabric(':fabric')` and `devOnlyPlugin(':wiki')` for the NeoForge-only build.
- No Java source changes were required; all 3 modules (`api`, `core`, `neoforge`) and javadocs compiled cleanly against MC `26.4` / NeoForge `26.4.0.32-beta`.

## Removed or degraded

- None beyond upstream `version/26.4`.
- Unchanged upstream metadata/warnings noted honestly:
  - `core/src/main/resources/pack.mcmeta` and `neoforge/src/main/resources/pack.mcmeta` retain upstream `"pack_format": 8` (left unchanged to match upstream).
  - `neoFormTransformSource` printed 2 unchanged upstream access transformer warnings in `common/accesstransformer.cfg` (line 8: `PalettedContainer$Data` record class widened without constructor AT; line 46: `CreativeModeTab.<init>` signature not found).
- Tests (`:neoforge:test` / `runGameTestServer`) were not run; only `:api:assemble :core:assemble :neoforge:assemble` was executed.

## Build and checks

- `:api:assemble :core:assemble :neoforge:assemble --no-daemon`: `BUILD SUCCESSFUL in 6m 38s`.
- `check_jar.py`: `OK` (`mod chiselsandbits 26.4.0.1 | license MIT`, `dep neoforge None [26.4,)`, `dep minecraft None [26.4,26.5)`, `dep scena None [26.4,26.5)`, `49 classes, max major 69, 80 entries`).
- Recursive Jar-in-Jar scan across outer + all 6 nested JARs (1,038 classes total): 0 `org/lwjgl/opengl`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/` references, and zero leftover `26.4.1` dependency ranges:
  - `chiselsandbits` `26.4.0.1` (`49` classes): `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `scena [26.4,26.5)`
  - `chisels-and-bits-api-26.4.0.1.jar` (`241` classes), `chisels-and-bits-core-26.4.0.1.jar` (`468` classes)
  - `scena` `26.4.0.1` (`78` classes): `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `saeculariacaudices [26.4,26.5)` + `scena-core-26.4.0.1.jar` (`199` classes)
  - `saeculariacaudices` `26.4.0.1` (`2` classes): `minecraft [26.4,26.5)`, `neoforge [26.4,)` + `saecularia-caudices-core-26.4.0.1.jar` (`1` class)
- Static mixin check against patched MC `26.4` sources: `CreativeModeTab.hasAnyItems()`, `ItemStackRenderState.layers`, and `ItemStackRenderState.LayerRenderState.quads` all match.
- Sampled generated data JSONs (`data/chiselsandbits/recipe/*.json`, `tags/item/`, `tags/block/`): already in MC 26.4 singular format with string ingredients and `result.id`.
- Not tested in game.
