# Java 25 + Minecraft 26.4 + RenderPearl Optimization Checklist

Actionable checklist for every Create / Create: Aeronautics / Simulated addon ported to **NeoForge 26.4.0.32-beta / Minecraft 26.4 / Java 25**.

---

## 1. RenderPearl / Native Vulkan Hygiene (Mandatory)

- **Zero `org.lwjgl.opengl` imports or calls**: No `GL11`/`GL13`/`GL14`/`GL15`/`GL20`/`GL30`/`GL45`, no `GlStateManager`, no raw OpenGL texture/FBO/VAO binds. Every class file in the staged JAR is bytecode-scanned for `org/lwjgl/opengl/`.
- **Batched `SubmitNodeCollector` + `RenderState` rendering**:
  - Extract block-entity/entity/GUI draw state into immutable or primitive-backed `RenderState` objects (`record` or pre-allocated state fields) during extract; submit geometry via `SubmitNodeCollector` rather than issuing immediate-mode draws or mutating global state.
  - Reuse Flywheel visuals (`AbstractBlockEntityVisual` / instancing) for repeating animated parts (shafts, cogs, propellers, gauges) instead of per-frame BER submissions.
  - For GUI 3D/custom geometry, implement `PictureInPictureRenderState` (or Catnip's PiP render states) and **always return non-null `bounds()`** transformed through `Matrix3x2f pose` — `GuiRenderState.findAppropriateNode` silently drops elements with `null` bounds.
- **SPIR-V / RenderPearl-valid shaders**:
  - `#version 330` GLSL shaders only; no deprecated `attribute`/`varying`/`texture2D`/`gl_FragColor`.
  - No custom per-`RenderType` uniform uploads — MC 26.4 pipelines bind engine-filled uniform buffers. Pass dynamic per-instance values via vertex attributes or shader defines baked per variant (see `aeronautics:shaders/core/burner_flame.fsh`).
  - Avoid dynamic non-constant array indexing, uninitialized locals, and implicit `int`/`float` mismatches (validate modified shaders with `D:\Anti\tools\glslang`).
  - Avoid duplicate buffer allocations inside `render()`/`submit()`; pass `PoseStack` cleanly with matched `pushPose()`/`popPose()`.

---

## 2. Zero Per-Tick & Per-Frame Heap Churn

- **Mutable positions in loops**:
  - Replace repeated `pos.offset(dx, dy, dz)` / `pos.relative(dir)` / `new BlockPos(...)` inside `tick()`, neighbor scans, oxygen flood-fills, wire/pipe BFS, and structure checks with a single `BlockPos.MutableBlockPos` (calling `.set(...)` / `.setWithOffset(...)` / `.move(dir)`). Only call `.immutable()` when storing into a persistent map/set.
- **Cached `VoxelShape` & `AABB`**:
  - Precompute static `VoxelShape`s and `AABB`s in `static final` constants or per-`Direction` / per-state `EnumMap` / array lookup tables (never call `Block.box(...)` or `Shapes.or(...)` inside `getShape()`/`getCollisionShape()`).
- **Primitive collections (FastUtil)**:
  - Use `LongOpenHashSet`, `Long2ObjectOpenHashMap`, `Long2IntOpenHashMap`, `Long2FloatOpenHashMap`, `IntArrayList`, `DoubleArrayList` instead of `HashSet<BlockPos>`, `HashMap<BlockPos, ...>`, `ArrayList<Integer>`, or `Map<Long, ...>`.
  - Key block positions by `BlockPos.asLong(x, y, z)` in graph/network caches (electrical nets, heat nets, oxygen rooms, fluid/pipe networks) to eliminate boxing and `BlockPos` GC pressure.
  - For circuit/physics matrix solvers (`electroenergetics`, `aeroworks`, `morepropulsion`): use flat `double[]` / `int[]` arrays and reuse scratch buffers across ticks instead of allocating `double[][]` or boxed `List<Double>` per solve step.
- **No Streams / lambdas / temporary collections in hot paths**:
  - Replace `.stream().filter(...).map(...).toList()` in `tick()`, `serverTick()`, `render()`, `submit()`, `extractRenderState()`, and quad emission (`Copycats+`) with indexed `for` loops.
  - Avoid `Enum.values()` allocations inside hot loops — cache `private static final Direction[] DIRECTIONS = Direction.values();` (or reuse `Iterate.directions` from Catnip).
  - Avoid `String.format(...)`, string concatenation, or `Identifier.parse(...)` inside tick/render paths — cache `Identifier` constants in `static final` fields.
  - Pre-size collections (`new ArrayList<>(expected)`, `HashMap.newHashMap(expected)`) when size is known.

---

## 3. Java 25 Language & Runtime Improvements

- **Compact `record`s** for immutable DTOs, network payloads, render states, recipe inputs/outputs, and cache keys (zero boilerplate, predictable `equals`/`hashCode`, easier JIT scalar replacement).
- **Pattern matching & switch expressions** for `instanceof`, `Direction`, enum dispatch, and sealed-hierarchy state handling (eliminates redundant casts and jump-table clutter).
- **`Math.clamp(value, min, max)`** (Java 21+) instead of nested `Math.max(min, Math.min(max, value))`.
- **Immutable lookup tables**: `List.of(...)`, `Set.of(...)`, `Map.of(...)` / `Map.copyOf(...)`, and `EnumMap` / `EnumSet` for fixed config, tag, and block-state mappings.
- **`StringBuilder`** (pre-sized) for dynamic tooltip/debug formatting instead of `+=` in loops.
- **Avoid redundant reflection & synchronization**:
  - Cache `MethodHandle` / `Field` lookups in `static final` (never `Class.forName` / `getDeclaredField` per tick).
  - Prefer `BlockCapabilityCache` (NeoForge) instead of querying `level.getCapability(...)` every tick for adjacent blocks.
  - Replace coarse `synchronized` blocks on single-threaded tick paths with plain fields or lock-free structures when cross-thread access actually exists.
- **Zero deprecated boxing / unnecessary `Optional`**:
  - Use `Optional.isPresent()` only at API boundaries; avoid allocating `Optional.of(...)` inside hot loops.
  - Replace `new Integer(...)` / `Double.valueOf(...)` chains with primitive locals.

---

## 4. Metadata, Mixin, Resource & Data Hygiene

- **`META-INF/neoforge.mods.toml`**:
  - `modLoader = "javafml"` (never `lowcodefml`).
  - `iconFile = "icon.png"` (never deprecated `logoFile`).
  - Accurate NeoForge/MC 26.4 version ranges and unique `modId`.
  - No `license` / missing-field warnings; optional compat deps marked `type = "optional"`.
- **Mixin JSON (`*.mixins.json`)**:
  - `"compatibilityLevel": "JAVA_25"`.
  - Client-only mixins (anything touching `net.minecraft.client.*`, `com.mojang.blaze3d.*`, renderers, screens, fonts, sounds) **strictly in `"client"`**, never `"mixins"`.
  - Remove unused `"refmap"` entries (NeoForge 26.4 / ModDevGradle runs un-refmapped).
  - Zero `@Inject`/`@Redirect` descriptor mismatches against MC 26.4 patched bytecode.
- **Assets & Data**:
  - Every custom block/item model that breaks/emits particles defines a valid `"particle"` texture key (prevents missing-particle spam).
  - Zero duplicate sprite entries in atlases or redundant PNGs under `textures/block` / `textures/item`.
  - Valid UTF-8 JSON for all `assets/` and `data/` files (MC 26.4 loot-table, recipe, worldgen, and `pack.mcmeta` schemas — never serialize JSON via PowerShell 5.1 `ConvertTo-Json`).
  - Use `DataComponents.COOKING_FUEL` (or NeoForge 26.4 data maps) and `DataComponents.CONSUMABLE` + `FoodProperties` instead of removed 1.21.1 hooks.

---

## 5. Per-Addon Audit Protocol (`@perf-optimizer`)

When a porting worker hands off a staged JAR (`D:\Anti\archives\aeronautics-26.4-addons-staging\<slug>.jar`):
1. Run static JAR audit (bytecode `org/lwjgl/opengl/`, Java class major version `<= 69`, `neoforge.mods.toml`, mixin JSONs, JSON validity, model `"particle"` keys, duplicate sprites).
2. Inspect hot-path source files (`*BlockEntity*`, `*Tick*`, `*Renderer*`, `*Visual*`, `*Model*`, `*Solver*`, `*Network*`, `*Oxygen*`, `*Mixin*`) under `D:\Anti\projects\aeronautics-26.4\addons\<slug>\`.
3. Apply safe, high-impact, behavior-preserving Java 25 / MC 26.4 optimizations (skip unnecessary churn on already-clean or pure-data mods).
4. Rebuild (`EXIT=0`) with the standard Java 25 / `D:\Anti\tmp\local-maven` / `--no-daemon` env, replace the staged JAR, record findings in `OPTIMIZATION_REPORT.md`, and hand off to `@verifier` and `@bundler`.
