# TechOptimizer (MC 26.4 / NeoForge)

Client-side visual optimization mod for modded Minecraft 26.4 (NeoForge, Java 25, Vulkan-native rendering pipeline).

## Safety Guarantee: `LOGIC TICK != VISUAL UPDATE`

TechOptimizer is **strictly client-side and purely visual**:
- Never modifies server-side BlockEntity ticks, inventories, energy/fluid/item transfer, crafting progress, or simulation state.
- Never cancels or alters `BlockEntityTicker` execution.
- Only throttles/culls **client-side visual render-state extraction** (`BlockEntityRenderDispatcher.tryExtractRenderState`), **animation partial-tick progression**, and **non-essential machine particles** (`ParticleEngine.createParticle`).
- Dedicated servers disable all visual subsystems automatically.

## Architecture

TechOptimizer is organized into 11 cooperating client subsystems coordinated by `TechOptimizerCore` and `TechOptimizerClient`:

1. **`TechOptimizerCore`** (`com.techoptimizer.TechOptimizerCore`): `@Mod("techoptimizer")` entry point and `IManagerRegistry` implementation.
2. **`TechOptimizerClient`** (`com.techoptimizer.TechOptimizerClient`): Client orchestrator implementing `IRenderOptimizer` and handling `ClientTickEvent.Post`, `RegisterHudLayersEvent`, `RegisterClientCommandsEvent`, and world/disconnect cleanup.
3. **`ConfigManager`** (`com.techoptimizer.config.ConfigManager`): `ModConfig.Type.CLIENT` specification for presets, LOD distances/intervals, occlusion culling, animation throttling, and machine/mod filters.
4. **`ModDetectionManager`** (`com.techoptimizer.detection.ModDetectionManager`): Classifies BlockEntities using 14 built-in `TechModAdapter` implementations (`create`, `mekanism`, `ae2`, `refinedstorage`, `thermal`, `immersiveengineering`, `industrialforegoing`, `gtceu`, `modern_industrialization`, `powah`, `enderio`, `pneumaticcraft`, `fluxnetworks`, `rftoolsbase`) plus heuristic fallback.
5. **`BlockEntityTracker`** (`com.techoptimizer.tracking.BlockEntityTracker`): Chunk-indexed spatial registry of tracked tech machines with amortized tick budgeting.
6. **`LODManager`** (`com.techoptimizer.lod.LODManager`): Distance-based `LodLevel` resolution (`LOD0`–`LOD3`, `SUSPENDED`) with hysteresis to prevent LOD flickering.
7. **`AdaptiveUpdateManager`** (`com.techoptimizer.update.AdaptiveUpdateManager`): Deterministic position-hashed phase-staggered visual update scheduling.
8. **`OcclusionCullingManager`** (`com.techoptimizer.culling.OcclusionCullingManager`): Frustum + 6-neighbor/raycast-lite occlusion culling with TTL cache and chunk-section invalidation.
9. **`AnimationManager`** (`com.techoptimizer.animation.AnimationManager`): Frame-rate-independent `partialTick` interpolation and smooth resync when machines return to `LOD0`/`LOD1`.
10. **`RenderingCompatibility`** (`com.techoptimizer.compat.RenderingCompatibility`): Detects Vulkan/Sodium/Embeddium/Oculus/Iris/Flywheel/VulkanMod and applies safe conservative frustum / instancing bypass rules. Zero direct OpenGL calls anywhere in the mod.
11. **`PerformanceMonitor` & `DebugOverlay`** (`com.techoptimizer.perf.PerformanceMonitor`, `com.techoptimizer.ui.DebugOverlay`): Zero-allocation-per-frame rolling telemetry and MC 26.4 `HudLayer` / `GuiGraphicsExtractor` debug overlay.

## Commands (`/techoptimizer`)

- `/techoptimizer` or `/techoptimizer stats` — Show live optimization statistics (frame time, FPS, detected/rendered/culled machines, LOD distribution, saved updates, animations suspended, particles avoided, estimated render time saved).
- `/techoptimizer debug <on|off|toggle>` — Toggle the in-game Debug HUD overlay.
- `/techoptimizer mode <performance|balanced|quality>` — Switch optimization preset live.
- `/techoptimizer reload` — Clear all caches and reload mod detection / compatibility state.
- `/techoptimizer inspect` — Inspect the tech machine you are currently looking at (ID, adapter/mod, category, distance, LOD tier, update interval, frustum/occlusion/filter flags).

## Configuration (`techoptimizer-client.toml`)

- **Presets**: `PERFORMANCE` (0.65x distance, 2.0x intervals), `BALANCED` (1.0x), `QUALITY` (1.5x distance, 0.5x intervals).
- **Feature Toggles**: `enableAdaptiveUpdates`, `enableLod`, `enableOcclusionCulling`, `enableAnimationOptimization`, `debugMode`.
- **LOD Distances**: `lod0MaxDistance` (16), `lod1MaxDistance` (32), `lod2MaxDistance` (64), `lod3MaxDistance` (128).
- **Update Intervals**: `lod0IntervalTicks` (1), `lod1IntervalTicks` (2), `lod2IntervalTicks` (5), `lod3IntervalTicks` (15), `suspendedIntervalTicks` (40).
- **Filters**: `machineWhitelist`, `machineBlacklist`, `excludedMods`.

## Building & Testing

```powershell
$env:JAVA_HOME = '<path-to-jdk-25>'
# gradle-wrapper.jar is gitignored (*.jar); use Gradle 9.4.1+ on PATH (or generate wrapper locally)
gradle :jar :test --no-daemon --console=plain
```
