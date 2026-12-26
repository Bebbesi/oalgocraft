# BBL Rooms (Roomopolis): MC 26.4 port

- **Slug:** `roomopolis`
- **Upstream repository:** `https://github.com/benbenlaw/Roomopolis`
- **Branch / commit:** `26.1.2` @ `5fe84fdd266be1393a0d36bdea90a805c1a0192b`
- **Licence (LICENSE file at that commit):** MIT (Copyright (c) 2025 benbenlaw)
- **Mod id / version:** `rooms` / `4.2.0`
- **Dependencies:** `minecraft` `[26.4,26.5)`, `neoforge` `[26.4,)`; optional `ae2` `[0,)`, `refinedstorage` `[0,)`, JEI (`32.5.0.16`)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `rooms-26.4-4.2.0.jar` (`474914` bytes, SHA-256 `31cfeb450923fea28a13f86791914c22d7885aa5b025428a98fdb466e24e901f`)

## Changes

- **Build configuration:** Updated `build.gradle` and `gradle.properties` to Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, JEI `32.5.0.16`, and ranges `[26.4,26.5)` / `[26.4,)`. Dropped unused `connectivity`/`cupboard` `runtimeOnly` and unused `guideme` deps; AE2 and Refined Storage optional integrations remain intact and compile via `compileOnly` against local 26.4 jars placed in `libs/` (or passed via `-Plocal_mods_dir=<dir>`).
- **Resources / metadata:** Updated `pack.mcmeta` to `min_format: 104`, `max_format: 129`; bumped `rooms.mixins.json` `compatibilityLevel` to `JAVA_25`. Fixed `CustomTemplateStore.delete` path from `"structures"` to singular `"structure"`. Existing data/asset layouts (`data/rooms/structure/*.nbt`, `data/rooms/tags/block/*.json`, `assets/rooms/items/placer.json`) already match 26.4.
- **Vulkan / rendering pipeline (0 OpenGL/GLFW/GlStateManager/Fabric refs):**
  - Replaced `org.lwjgl.glfw.GLFW` constants and `InputConstants.Type.KEYSYM` in `PlacerKeys` with `InputConstants.KEY_*` and `InputConstants.Type.KEYBOARD`; replaced GLFW key checks in `CreateTemplateScreen` and `PaletteScreen` with `KeyEvent.isConfirmation()` / `isEscape()`.
  - Migrated `SelectionBoxRenderer` and `PlacerPreviewRenderer` from `RenderLevelStageEvent` + `MultiBufferSource` + `ShapeRenderer` to `SubmitCustomGeometryEvent` + `SubmitNodeCollector.submitShapeOutline` / `submitCustomGeometry` (with `ARGB.multiply` tinting and `GhostQuad` batching), preserving `GhostBlockEntityRenderer` ordering.
  - Migrated `GuiRenderer` to the zero-arg `PictureInPictureRenderer<GuiStructureRenderState>` 26.4 API (`renderToTexture(state, poseStack, submitNodeCollector)` with `PoseStack.rotateDegrees` and `solidMovingBlock` / `cutoutMovingBlock` / `translucentMovingBlock` quad submission, plus `mc.gameRenderer.lighting()`).
  - Updated `PlacerScreen`, `TemplateScreen`, and `PaletteScreen` to submit previews via `GuiGraphicsExtractor.submitPictureInPictureRenderState(...)` instead of manually calling `renderer.prepare(...)`.
  - Updated `GhostSubmitCollector` to implement the 26.4 `OrderedSubmitNodeCollector` contract (`UvMapping`, `ItemQuads`, `submitTextBackground`, `submitCrumblingOverlay`, `submitMovingBlock`, `submitBreakingBlockModel`, `submitShapeOutline`, `submitQuadParticleGroup`, `submitGizmoPrimitives`).
  - Updated `GhostBlockEntityRenderer.renderGhost` to call the 5-arg `tryExtractRenderState(..., false, null)`.
- **GUI / HUD / client APIs:**
  - Migrated `ClientEvents` and `PlacerHud` from `RegisterGuiLayersEvent` / `VanillaGuiLayers` to `RegisterHudLayersEvent` / `VanillaHudLayers` and `HudLayer` (`(GuiGraphicsExtractor)`).
  - Updated `mc.screen` -> `mc.gui.screen()`, `mc.setScreen(...)` -> `mc.gui.setScreen(...)`, and `mc.options.hideGui` -> `mc.gui.hud.isHidden()`.
  - Updated `Screen` overrides (`extractBackground`, `extractRenderState`) to drop `(mouseX, mouseY, delta)` parameters, read `graphics.mouseX()` / `graphics.mouseY()`, and use `graphics.extractWithoutMouse(...)` behind modal popups; replaced `nameBox.visible` with `setVisible(...)` and `Mth.clamp` with `Math.clamp`.
- **World / structure / networking / datagen APIs:**
  - `getStructureManager()` -> `getStructureTemplateManager()` in `UpdateKeyCache`, `PlacerItem`, and `CustomTemplateStore`; `CustomTemplateStore.create` uses `StructureTemplate.createFromWorld(...)` + `manager.store(...)`.
  - `KeepBlocksProcessor` now implements the `StructureProcessor` interface with `processBlock(...)` and `NopProcessor.MAP_CODEC`.
  - `FakeForwardingServerLevel` implements `getUncachedBiome(int, int, int)` (removing removed `getBiomeManager` / `getNoiseBiome` / `getUncachedNoiseBiome`).
  - `TemplateDefinition` passes `NbtAccounter::unlimitedHeap` to `ByteBufCodecs.fromCodec`.
  - `PlaceTemplatePacket` replaces `clickedPos().getCenter()` with `Vec3.atCenterOf(packet.clickedPos())`.
  - `RoomsDataGenerators` uses `event.addProvider(RoomsModelProvider::new)` and `RoomsModelProvider` calls `super(output)`.

## Removed or degraded

- None of the mod's gameplay features, UI screens, custom templates, palettes, or AE2 / Refined Storage supply integrations were removed.
- Removed unused `connectivity`, `cupboard`, and `guideme` dependencies from `build.gradle` (none are imported in Java sources).
- `GuiGraphicsExtractorAccessor` mixin remains registered (its target field `GuiGraphicsExtractor.guiRenderState` still exists in 26.4), though it is no longer called now that screens use `submitPictureInPictureRenderState`.

## Build and checks

- `build`: successful (`gradle_gate.py -- gradlew.bat build --no-daemon`; the project has no tests).
- `check_jar.py`: OK (`122 classes, max major 69, 207 entries`; `neoforge [26.4,)`, `minecraft [26.4,26.5)`, optional `ae2 [0,)` and `refinedstorage [0,)`; 0 OpenGL/GLFW/`GlStateManager`/Fabric refs).
- Static audit: all 8 AE2 API classes and all 11 Refined Storage API classes referenced by `AE2Supply` / `RSSupply` verified present in the 26.4 suite jars; `GuiGraphicsExtractor.guiRenderState` field and both AT targets (`StructureTemplate.palettes`, `Connection.channel`) verified in MC 26.4 source.
- `git apply --reverse --check` on `changes.patch.txt`: OK.
- Not tested in game.
