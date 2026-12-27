# bughunt-16 — Sable + Veil 4.4.1 (`glsl-processor` 0.2.3), Create Aeronautics Bundle & Aero-Sable-Addons-Suite

- **Manifest:** `out/patches/bughunt/bughunt-16/patch_manifest.json`
- **Host / Toolchain:** `<worker-host>` (`<local-path>` Temurin `25.0.5.1`, `javac --release 25`, `max_major=69`, `0` GL/GLFW/`GlStateManager`)
- **Totals:** `64` verified `.class` files (`4` Sable + `10` Veil + `30` `glsl-processor` + `3` Aeronautics + `5` Offroad + `3` Simulated + `8` Create Flight Control + `1` Create Radar), `2` model `.json` fixes, `2` invalid-asset-path deletes. Zero collisions with `bughunt-1`, `bughunt-20`, `bughunt-22`, `bughunt-23`, `bughunt-25`.

## Summary of Root-Cause Fixes & Java 25 Optimizations

1. **Veil 4.4.1 + embedded `glsl-processor` 0.2.3 (inside `sable-neoforge-26.4-2.0.7.jar` -> `META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar`):**
   - **Unary `++`/`--` semicolon drop (`#1145` root fix for ALL shaders):** Fixed `NativeGlslNodeWriter.visitUnary` omitting `addIndent()` and `;
` when `!forceInline` (fixes Distant Horizons `ssao/blaze/frag.fsh` `sampleCount++;` and every shader with statement-level `++`/`--`).
   - **GLSL AST & parser/writer parity:** Fixed `do { ... } while (cond);` rewritten as `while(...)`, `in`/`out` interface blocks emitting illegal `out struct`/`in struct`, anonymous `struct null {`, `for` comma declarations & empty clauses, `visitArraySuffix`/`Layout` missing `trimSemicolon()`, multi-dim arrays (`[16][16]` — fixes Iris `spd.glsl`), unsigned/octal literal overflow, inline assignment & postfix unary precedence, void `return;`, top-level `GlslPrecisionNode` `AssertionError`, null-body/null-return/null-case/null-increment NPEs, `GlslIfNode.setSecond()` copy-paste bug, `GlslLexer` bounds & 7 keyword typos, `GlslNumberConstantParser` EOF bounds, `GlslTokenReader` `#marker` trailing-space corruption, and synced `GlslTreeStringWriter`/`GlslNodeStringWriter`. Hoisted `NativeShaderIncludes` `Set.of(...)` allocations.
   - **`GpuShaderSource(ResourceManager)` default folder (`#1828`/`#1826`):** Changed 1-arg constructor `programFolder` from `null` to `"shaders"` (preserving fallback to `NativePipelineBridge.shaderFile`), fixing `NativeFeatureScene` (Contraption Diagram), `SableSkyLightShadows` (`sable:core/sky_shadow`), `WaterOcclusionRenderer` (`sable:core/water_mask`), and all 1-arg callers; also avoided `addMacros` `StringBuilder` allocation when `macros.isEmpty()` and `#version` is present.
2. **Sable 2.0.7 (`sable-neoforge-26.4-2.0.7.jar`):**
   - `ServerSubLevel`: cached `RigidBodyHandle` + scratch `Vector3d`/`Pose3d`, replaced O(N*G) nested `LiftProviderGroup` scan with O(1) `Object2ObjectOpenHashMap`.
   - `SubLevelPhysicsSystem`: reused cached `RigidBodyHandle` & `tempDifference`, guarded `queuedWakeUps`, skipped `BlockPos` alloc when `subLevel == null`, fast-returned empty `wakeUpObjectsAt`.
   - `MergedMassTracker`: scratch math reuse + early-return fast-path when `contraptions.isEmpty()` and `selfTracker` unchanged.
   - `FloatingBlockController`: gated `dragGroup`/recorded force allocations behind `isTrackingIndividualQueuedForces()`, 3-arg gravity, `applyLift` denominator `NaN` guard.
3. **Create Aeronautics Bundle (`create-aeronautics-bundled-26.4-1.3.2.jar` JiJ sub-JARs, staged via `jij_entry` matching `bughunt-1`):**
   - `aeronautics`: dimension-keyed `LevititeCrystallizerManager.queuedTickers` + empty fast-path + `clearLevel`; `LevititeBlendTicker` null-context & `tryParse`; `ServerBalloon` `capacity<=0`/`totalTargetVolume==0`/`capacity<=1` `NaN` guards, `matricesDirty` cache, lambda-free heater loop, instance scratch vectors.
   - `offroad`: `@EventBusSubscriber(modid = Offroad.MOD_ID)` on `NeoForgeOffroadConfigService`; `WheelMountBlockEntity` empty fast-path, `invNormalMass`/`effectiveStrength` `NaN` guard, scratch `Vector3d` reuse.
   - `simulated` (disjoint non-render physics only): `SpringBlockEntity` null-level `remove()` guard + eliminated 18/substep `Vector3d` allocs & mutable static scratch; `EndSeaPhysics` hoisted `WORLD_BOUNDS`, null-checked physics handle, 3-arg gravity.
4. **Aero-Sable-Addons-Suite (`out/suites/Aero-Sable-Addons-Suite-26.4.jar`):**
   - `create_flight_control`: direct typed `SubLevel`/`Pose3dc`/`Quaterniondc`/`Sable.HELPER` fast-paths in `AttitudeTargetUtil` (disjoint from `bughunt-20` & `bughunt-25`).
   - `create_radar`: `WeaponGroupCoordinator` empty-groups early-return before 2x `HashSet` alloc; fixed `spotlight.json` missing `spotlight_light` -> `headlight_on`; deleted invalid 0-byte `assets/create_radar/Notice.txt`.
   - `create_aeronautics_toolgun`: fixed `portable_structure_container_full.json` missing texture -> `portable_structure_container`.
   - `aeroworks`: deleted stray non-namespaced `assets/LICENSE`.

## Verification
- `javac --release 25` (`64/64` classes), `javap -v` (`64/64` `major=69`, `0` GL/GLFW/`GlStateManager`), `javap -p -s` (`0` dropped non-private API signatures), `java -Xverify:all` (`64/64 PASS`).
- `GlslAuditHarnessV2` (`30/30` synthetic torture tests + `7/7` EOF + `setSecond` + `236/236` parseable real modpack shaders out of `255`, `write_fail=0`, `roundtrip_fail=0`, 100% idempotent).
- Live `GpuShaderSource(ResourceManager)` test (`8/8 PASS`) + `LevititeCrystallizerManager` empty fast-path (`PASS`).
- `json.load` (`PASS` on all staged JSONs + manifest); `toolchain/verify_jar.py --skip-links` (`PASS` on all scratch-spliced JARs, `0` errors); global 25-agent manifest collision check (`0` collisions).
