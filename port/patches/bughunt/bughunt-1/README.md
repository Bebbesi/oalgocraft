# bughunt-1 — Create Simulated (`1.3.2`) End Render Crash Fix & Full Vulkan Render Pass / Shader Audit

## Target Artifact
- **Target JAR:** `out/jars/create-aeronautics-bundled-26.4-1.3.2.jar` -> JiJ `META-INF/jarjar/dev.simulated_team.simulated.simulated-neoforge-26.4-1.3.2.jar` (also mirrored at `work/aero-deps/simulated-neoforge-26.4-1.3.2.jar`)
- **Staging Dir:** `out/patches/bughunt/bughunt-1/simulated-neoforge-26.4-1.3.2/`
- **Also Audited Clean (`0` shaders, `0` GL/Vulkan passes):**
  - `out/jars/create_simulated_additions-0.2.3.jar`
  - `out/jars/create_simulated_thrusters-26.4-1.0.1.jar`
  - `out/jars/sim_copycats-1.3.2.jar`
  - `offroad-neoforge-26.4-1.3.2.jar` (inside `create-aeronautics-bundled-26.4-1.3.2.jar`)

---

## Root Causes Found & Fixed

### 1. [CRASH — #1805] Entering The End (`simulated:native/end_sea_shadow.vsh` `FileNotFoundException`)
- **Files:** `dev/simulated_team/simulated/content/end_sea/EndSeaShadowRenderer.class`
- **Root Cause:** `EndSeaShadowRenderer.renderShadowMap` constructed `new GpuShaderSource(Minecraft.getInstance().getResourceManager())`, which sets `programFolder = null`. When `EndSeaShadowPass.<init>:40` compiles `simulated:pipeline/end_sea_shadow` (`simulated:native/end_sea_shadow`), `GpuShaderSource.rawShader()` calls `NativePipelineBridge.shaderFile(id, stage)` -> `simulated:native/end_sea_shadow.vsh` (`assets/simulated/native/end_sea_shadow.vsh`, nonexistent) instead of `assets/simulated/shaders/native/end_sea_shadow.vsh`, throwing `IllegalStateException: GPU pipeline compilation failed` on entering `minecraft:the_end` or `aether:the_aether`.
- **Fix:** Pass `"shaders", "shaders/include", Map.of()` to the 4-arg `GpuShaderSource` constructor (matching Veil's own `GpuFullscreenPass` and `NativeDynamicCoverage`), with failure cleanup so `shadowSources` cannot leak.

### 2. [CRASH — Immediate 2nd Crash in The End] `NativeEndSeaPass` Shader Loading & Format Subpass
- **Files:** `dev/simulated_team/simulated/client/render/NativeEndSeaPass.class`
- **Root Cause:** `NativeEndSeaPass.<init>` ALSO used 1-arg `new GpuShaderSource(ResourceManager)` (`programFolder = null`), which immediately throws `Cannot load GPU shader resource simulated:native/end_sea_spread.vsh` in `EndSeaShadowRenderer.renderShadowMap:104` right after `EndSeaShadowPass` succeeds (and identically crashes `layers()` and `cracks()`). Additionally, `createWorld(GpuFormat format, boolean crack)` keyed pipelines by `format` while compiling against hardcoded `RGBA8_UNORM` subpass layout.
- **Fix:** Use `new GpuShaderSource(Minecraft.getInstance().getResourceManager(), "shaders", "shaders/include", Map.of())` and compile `createWorld(...)` against `RenderPassLayout.simple("simulated:end_sea", format, 1, GpuFormat.D32_FLOAT).subpass(0)`.

### 3. [CRASH — Plunger Launcher Rope Rendering] Undeclared `SimulatedBlockLighting` UBO in `rope.vsh`
- **Files:** `assets/simulated/shaders/native/rope.vsh`
- **Root Cause:** `rope.vsh` declared `layout(std140) uniform SimulatedBlockLighting { float VeilBlockFaceBrightness[6]; };`. No `SimulatedBlockLighting` UBO is registered in `SimRenderTypes.rope()`'s `BindGroupLayout` or `NativePipelineBridge`, causing MC 26.4 `PipelineBuilder.generateBackendCreateInfo` to throw `ShaderCompileException` on first render of a `LaunchedPlungerEntity` rope. Veil's `NativeShaderDefaultsProcessor` only rewrites top-level loose `uniform float VeilBlockFaceBrightness[6];` into runtime-bound `VeilStandardDefaults`.
- **Fix:** Replace the custom UBO block with `uniform float VeilBlockFaceBrightness[6];`, verified via Veil's `NativeShaderDefaultsProcessor` + `NativeGlslTreeWriter` + LWJGL Vulkan `shaderc` (`viewBlocks=[VeilStandardDefaults]`, SPIR-V `status=0`).

### 4. [CRITICAL RENDER BUG] End Sea Shadow Map UV `RG16_SINT` Signed-Short Overflow
- **Files:** `dev/simulated_team/simulated/content/end_sea/EndSeaRenderer.class`, `assets/simulated/shaders/native/end_sea_layers.vsh`
- **Root Cause:** `DefaultVertexFormat.POSITION_COLOR_TEX_LIGHTMAP` stores `UV2` as `GpuFormat.RG16_SINT` (`-32768..32767`). `EndSeaRenderer` wrote `setUv2(65535, 65535)`, wrapping `(short) 65535` to `-1`; `end_sea_layers.vsh` then evaluated `vec2(UV2) / 65535.0` as `-0.00001526` instead of `1.0`, clamping all 48 End Sea layers to shadow texel `(0, 0)`.
- **Fix:** Encode `[0, 1]` using `Short.MAX_VALUE` (`32767`) in `EndSeaRenderer` and divide by `32767.0` in `end_sea_layers.vsh`.

### 5. [SHADER INTERFACE CONSISTENCY] `end_sea_layers.fsh` UBO & `end_sea_shadow.vsh` Attribute Locations
- **Files:** `assets/simulated/shaders/native/end_sea_layers.fsh`, `assets/simulated/shaders/native/end_sea_shadow.vsh`
- **Fixes:**
  - `end_sea_layers.fsh`: added `OriginOffsetX` and `OriginOffsetZ` to `EndSeaLayerParams` so `.fsh` matches `.vsh` and `NativeEndSeaLayers.LAYOUT` (5 floats).
  - `end_sea_shadow.vsh`: aligned input locations to `DefaultVertexFormat.POSITION_TEX_COLOR` (`loc 0: Position`, `loc 1: UV0`, `loc 2: Color`).

### 6. [MC 26.4 VULKAN OPTIMIZATION] Skip Per-Frame Command Submission Outside End/Aether
- **Files:** `dev/simulated_team/simulated/client/render/NativeEndSeaLayers.class`
- **Root Cause:** `NativeEndSeaLayers.prepare(LevelRenderState)` ran on every frame in Overworld and Nether (`EndSeaPhysicsData.of(level) == null`), creating and submitting a Vulkan `CommandEncoder` UBO upload on every frame even though End Sea never renders there.
- **Fix:** Early-return when `EndSeaPhysicsData.of(level) == null` before allocating `params` or creating a `CommandEncoder`; clear `skyView = null` in `close()`.

### 7. [BROKEN FEATURE / VULKAN FBO & DEPTH] Contraption Diagram & Sticky Note Post-Pass
- **Files:** `dev/simulated_team/simulated/client/render/NativeDiagramPass.class` (new), `dev/simulated_team/simulated/util/SimpleSubLevelGroupRenderer.class` (+ `$Resources.class`), `dev/simulated_team/simulated/content/entities/diagram/screen/DiagramScreen.class` (+ `$GreebleRenderable.class`)
- **Root Causes:**
  - `SimpleSubLevelGroupRenderer.renderGroup` never cleared `target` color/depth before calling `NativeFeatureScene.render` (which preserves attachments), leaving uninitialized/ghosting Vulkan attachments.
  - `DiagramScreen.draw` passed already-reversed-Z `renderProjMatrix` into `SimpleSubLevelGroupRenderer.renderChain`, whose `translation(0, 0, .5f).scale(1, -1, -.5f)` remap expected OpenGL `[-1, +1]` (`projMatrix`), inverting depth.
  - `DiagramScreen.draw` left the `simulated:native/diagram` post-pass stubbed out while `DiagramStickyNote` still blitted uninitialized `finalFbo`, and `DiagramScreen.renderFBO` still flipped V (`1.0f, 0.0f`) from OpenGL bottom-left convention on Vulkan top-left textures.
- **Fix:** Clear `target` color `(0,0,0,0)` + reversed-Z depth `0.0` in `SimpleSubLevelGroupRenderer`; pass `projMatrix` and execute `NativeDiagramPass.render(fbo, finalFbo, ...)` (using `simulated:native/diagram`, `GpuShaderSource(..., "shaders", "shaders/include", Map.of())`, linear-clamped palette + linear-repeated dither, color-only subpass matching `finalFbo`); render `this.finalFbo` in `DiagramScreen` with Vulkan top-left V `(0.0f, 1.0f)`.

### 8. [GPU LIFECYCLE / RESOURCE RELOAD] Dispose Static Vulkan Owners on `F3+T` Reload
- **Files:** `dev/simulated_team/simulated/neoforge/events/SimNeoForgeClientEvents.class` (+ `$ModBusEvents.class`, `$ModBusEvents$1.class`)
- **Fix:** Register `simulated:native_render_resources` `ResourceManagerReloadListener` in `AddClientReloadListenersEvent` to cleanly close `EndSeaShadowRenderer`, `NativeEndSeaLayers`, `SimpleSubLevelGroupRenderer`, and `NativeDiagramPass` on the render thread during resource reloads.

---

## Cross-Mod Note for Coordinator (Read-Only Finding — Not Patched in This Slice)
While auditing `Veil 4.4.1` (`sable-neoforge-26.4-2.0.7.jar` -> `META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar`) and `Sable 2.0.7`, we also observed the same 1-arg `new GpuShaderSource(ResourceManager)` (`programFolder = null`) pattern in:
- `veil`: `foundry.veil.api.client.render.gpu.NativeFeatureScene.<init>` (affects Contraption Diagram terrain/feature rendering via `SimpleSubLevelGroupRenderer`)
- `sable`: `dev.ryanhcode.sable.render.sky_light_shadow.SableSkyLightShadows` and `WaterOcclusionRenderer` (`sable:core/sky_shadow`, `sable:core/water_mask`)
Defaulting `GpuShaderSource(ResourceManager)` in Veil to `"shaders"` (instead of `null`) would fix all three upstream callers at once. This slice strictly only patches `simulated-neoforge-26.4-1.3.2.jar`.
