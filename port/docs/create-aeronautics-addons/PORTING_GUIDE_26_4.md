# Minecraft 26.4 / NeoForge 26.4 / Java 25 Addon Porting Guide

Shared interface & verified porting reference for all **Create 6.0.11**, **Sable 2.0.7**, and **Create: Aeronautics 1.3.2** addon ports.

- **Gradle template:** [`TEMPLATE_BUILD_26_4.gradle`](file:///D:/Anti/projects/aeronautics-26.4/addons/TEMPLATE_BUILD_26_4.gradle)
- **Optimization checklist:** [`JAVA25_MC264_OPTIMIZATIONS.md`](file:///D:/Anti/projects/aeronautics-26.4/addons/JAVA25_MC264_OPTIMIZATIONS.md)
- **Local Maven repo:** `D:\Anti\tmp\local-maven` (`file:///D:/Anti/tmp/local-maven`)
- **Addon staging output dir:** `D:\Anti\archives\aeronautics-26.4-addons-staging\<addon-slug>.jar`
- **Core runtime JARs:** `D:\Anti\archives\aeronautics-26.4-jars\`
  - `create-26.4-6.0.11.jar` (nests `Registrate`, `Flywheel`, `Ponder`, `Catnip`)
  - `sable-neoforge-26.4-2.0.7.jar` (nests `Veil`, `sable-companion`)
  - `create-aeronautics-bundled-26.4-1.3.3.jar` (nests `aeronautics`, `simulated`, `offroad`; updated from `1.3.2` with verified upstream `1.3.3` backport)
  - `imguimc-neoforge-26.4-2.0.5.jar`

---

## 1. Mandatory Environment & Storage Rules (Zero `C:` Writes)

Shell is **Windows PowerShell 5.1** (never use `&&` or `||`; use `;` and check `$LASTEXITCODE`).

```powershell
$env:JAVA_HOME = 'D:\Anti\tools\jdk25'
$env:PATH = "D:\Anti\tools\git\cmd;$env:JAVA_HOME\bin;$env:PATH"
$env:GRADLE_USER_HOME = 'D:\Anti\tmp\gradle-home'

.\gradlew.bat --no-daemon "-Dmaven.repo.local=D:/Anti/tmp/local-maven" clean build
```

- Always put addon repos under `D:\Anti\projects\aeronautics-26.4\addons\<slug>\`.
- Never edit core repos (`Create`, `Simulated-Project`, `sable`, etc.) or `D:\Anti\tmp\mc264-server`.
- Never use `ConvertTo-Json` in PowerShell 5.1 for MC JSON migration (it unwraps 1-element arrays — use Python `D:\Anti\tools\python` or Java).
- Copy each verified built NeoForge JAR to:
  `D:\Anti\archives\aeronautics-26.4-addons-staging\<addon-slug>.jar`

---

## 2. Exact Toolchain & Maven GAV Coordinates (`D:\Anti\tmp\local-maven`)

| Component | Version / Value |
|---|---|
| Java Toolchain | **Java 25** (`D:\Anti\tools\jdk25`, class major `<= 69`) |
| ModDevGradle | **`2.0.150`** (`id 'net.neoforged.moddev' version '2.0.150'`) |
| Gradle Wrapper | `9.4.1` / `9.5.1` (`Create` uses `9.5.1`, `Simulated-Project` uses `9.4.1`) |
| NeoForge | **`26.4.0.32-beta`** (`loaderVersion = "[4,)"` or `"[0,)"`, `modLoader = "javafml"`) |
| NeoForm | **`26.4-1`** (MC 26.4 ships unobfuscated; no Parchment mappings yet) |
| Minecraft | **`26.4`** (`minecraft_version_range = "[26.4,)"`) |

> **Java 21 fallback fix:** ModDevGradle may request Java 21 for `NeoFormRuntimeTask` on MC 26.4. Always include:
> ```groovy
> tasks.withType(net.neoforged.nfrtgradle.NeoFormRuntimeTask).configureEach {
>     javaExecutable.set(javaToolchains.launcherFor(java.toolchain).map { it.executablePath.asFile.absolutePath })
> }
> ```

### Core Maven Coordinates in `D:\Anti\tmp\local-maven`

| Library / Mod | Maven GAV | Gradle Scope Rule |
|---|---|---|
| **Create** | `com.simibubi.create:create-26.4:6.0.11` | `implementation(...) { transitive = false }` |
| **Flywheel API** | `dev.engine-room.flywheel:flywheel-neoforge-api-26.4:1.0.6` | `compileOnly` (nested in Create JAR) |
| **Flywheel** | `dev.engine-room.flywheel:flywheel-neoforge-26.4:1.0.6` | `compileOnly` (nested in Create JAR) |
| **Ponder** | `net.createmod.ponder:ponder-neoforge:1.0.99999+mc26.4` | `compileOnly` (nested in Create JAR) |
| **Catnip** | `net.createmod.catnip:catnip-neoforge:1.0.99999+mc26.4` | `compileOnly` (nested in Create JAR; split from Ponder in 26.x) |
| **Registrate** | `com.tterrag.registrate:Registrate:MC26.4-1.6.0+nknown` | `compileOnly` (nested in Create JAR) |
| **Sable** | `dev.ryanhcode.sable:sable-neoforge-26.4:2.0.7` | `compileOnly(...) { transitive = false }` |
| **Sable Common** | `dev.ryanhcode.sable:sable-common-26.4:2.0.7` | `compileOnly` (if needed) |
| **Sable Rapier** | `dev.ryanhcode.sable:sable-sable_rapier-26.4:2.0.7` | `compileOnly` (if needed) |
| **Sable Companion** | `dev.ryanhcode.sable-companion:sable-companion-common-26.4:1.6.0` | `compileOnly` (nested in Sable JAR) |
| **Veil NeoForge** | `foundry.veil:veil-neoforge-26.4:4.4.1` | `compileOnly(...) { transitive = false }` (nested in Sable JAR) |
| **Veil Common** | `foundry.veil:veil-common-26.4:4.4.1` | `compileOnly(...) { transitive = false }` |
| **ImGuiMC NeoForge** | `foundry.imguimc:imguimc-neoforge-26.4:2.0.5` | `compileOnly(...) { transitive = false }` |
| **ImGuiMC Common** | `foundry.imguimc:imguimc-common-26.4:2.0.5` | `compileOnly(...) { transitive = false }` |
| **Aeronautics** | `dev.eriksonn.aeronautics:aeronautics-neoforge-26.4:1.3.3` *(also `1.3.2`)* | `compileOnly(...) { transitive = false }` |
| **Simulated** | `dev.simulated_team.simulated:simulated-neoforge-26.4:1.3.3` *(also `1.3.2`)* | `compileOnly(...) { transitive = false }` |
| **Offroad** | `dev.ryanhcode.offroad:offroad-neoforge-26.4:1.3.3` *(also `1.3.2`)* | `compileOnly(...) { transitive = false }` |

*(Helper transitive libs also cached in `local-maven`: `gg.moonflower:molang-compiler:3.1.1.19`, `io.github.ocelot:glsl-processor:0.2.3`.)*

> **Critical JarInJar Rule:** Do **NOT** place `Registrate`, `Flywheel`, `Ponder`, `Catnip`, `Veil`, `sable-companion`, `aeronautics`, `simulated`, or `offroad` on your addon's `runtimeClasspath` or inside your addon's `jarJar`. FML rejects duplicate modules exporting the same packages!

### Addon Mod IDs in `neoforge.mods.toml`
- Core mod IDs present at runtime: `create`, `flywheel`, `ponder`, `sable`, `veil`, `simulated`, `aeronautics`, `offroad`, `imguimc` (note: `Registrate` is a library without a `neoforge.mods.toml`).

---

## 3. Verified MC 26.4 / NeoForge 26.4 API Porting Cheatsheet

Every pattern below is verified directly against our working `Create 6.0.11`, `Sable 2.0.7`, and `Simulated-Project 1.3.2` 26.4 repositories.

### 3.1 `ResourceLocation` -> `Identifier`
- `net.minecraft.resources.ResourceLocation` is replaced by `net.minecraft.resources.Identifier`.
- Example: `public static final Identifier ID = Create.asResource("chromatic_compound");`

### 3.2 Rendering: `RenderState` + `SubmitNodeCollector` + Native Vulkan `RenderPearl`
- **ZERO `org.lwjgl.opengl` imports or bytecode references.** (Verified: 0 hits across `Create`, `Sable`, `Aeronautics`, and `Simulated`.)
- RenderPearl APIs live under `com.mojang.renderpearl.api.*` (e.g., `GpuFormat`, `GpuBuffer`, `FilterMode`).
- BlockEntity & entity renderers split into **extract** (reads level/BE into a plain `RenderState`) and **submit** (draws via `SubmitNodeCollector` without touching live level/BE state).
- Create's `SmartBlockEntityRenderer<BE, S>`:
  - Implement `createRenderState()`
  - Override `extractSafe(BE be, S state, float pt, Vec3 cameraPosition)` — populate `SuperByteBufferRenderState` via `CachedBufferer...extractRenderState()`
  - Override `submitSafe(S state, PoseStack ms, SubmitNodeCollector queue, CameraRenderState camera)` — submit via `state.buffer.submit(ms, RenderTypes.solidMovingBlock(), queue)`
- Contraption actors use `extractInContraption(MovementContext, VirtualRenderWorld, ContraptionMatrices, List<ActorGeometry>)`.
- `PictureInPictureRenderState` implementations must return non-null `bounds()`.
- Shaders: `#version 330` (SPIR-V compatible via RenderPearl); no raw GL calls or `GlStateManager`.

### 3.3 Client Registries via `RegisterEvent`
- Client-side registries live under `net.minecraft.client.core.registries.ClientRegistries` (e.g., `ITEM_TINT_SOURCE_TYPE`).
- Register them inside `RegisterEvent`:
  ```java
  event.register(
      net.minecraft.client.core.registries.ClientRegistries.ITEM_TINT_SOURCE_TYPE,
      helper -> helper.register(ID, MAP_CODEC)
  );
  ```

### 3.4 Commands, Suggestions & Custom Arguments
- `StringArgumentType` / `FloatArgumentType` -> MC's `net.minecraft.commands.arguments.StringArgument` / `FloatArgument` (and `SerializableArgument`).
- Permission checks:
  ```java
  .requires(Commands.hasPermission(
      new net.minecraft.server.permissions.PermissionCheck.Require(
          net.minecraft.server.permissions.Permissions.COMMANDS_GAMEMASTER)))
  ```
- Dynamic server-only suggestions:
  ```java
  .suggests(SuggestionProviders.serverOnly((server, ctx, builder) -> getSuggestions(builder)))
  ```
- Literal string suggestions (works cleanly across client/server sync):
  ```java
  .suggests(SuggestLiteralString.suggestLiteral(new String[] { "OPTION_A", "OPTION_B" }))
  ```
- Custom command arguments implement `SerializableArgument.ContextFree<T>` (or `SerializableArgument<T>`), using a singleton `INSTANCE` and `SerializableArgument.singletonType(INSTANCE)` (or `StreamCodec.unit(INSTANCE)`):
  ```java
  public class Vec3ArgumentAbsolute implements SerializableArgument.ContextFree<Vec3> {
      public static final Vec3ArgumentAbsolute INSTANCE = new Vec3ArgumentAbsolute();
      public static final SerializableArgument.Type<Vec3ArgumentAbsolute> TYPE =
          SerializableArgument.singletonType(INSTANCE);

      @Override
      public SerializableArgument.Type<Vec3ArgumentAbsolute> type() {
          return TYPE;
      }
  }
  ```
  Register into `SerializableArgumentTypes.bootstrap(WritableRegistry<SerializableArgument.Type<?>>)` (see `sable/.../ArgumentTypeInfosMixin.java`).

### 3.5 Furnace / Fuel Checks: `DataComponents.COOKING_FUEL`
- Legacy burn-time hooks are replaced with `DataComponents.COOKING_FUEL`:
  ```java
  boolean isFuel = stack.has(net.minecraft.core.component.DataComponents.COOKING_FUEL);
  ```
  (See `Create/.../BlazeBurnerBlockEntity.java` and `Train.java` — fallback check is `stack.has(DataComponents.COOKING_FUEL)`.)
- Food items use `DataComponents.CONSUMABLE` alongside `FoodProperties`.

### 3.6 MC 26.4 Loot-Table JSON Schema
Notice the breaking schema changes (use Python/Java — **not** PS 5.1 `ConvertTo-Json`):
1. **`"conditions": [...]` array is replaced by singular `"condition"`** (either a single object or a string predicate ID like `"minecraft:tool/can_silk_touch"`).
2. Inside condition objects, **`"condition"` key is renamed to `"type"`**!
3. Multiple conditions wrap in **`{"type": "minecraft:all_of", "terms": [...]}`**.
4. `"block_state_property"` -> **`"type": "minecraft:match_block"`** with `"blocks": "modid:block"` and `"state": {...}`.
5. `"inverted"` uses **`"type": "minecraft:inverted"`** with `"term": ...`.

Verified example (`create/loot_table/blocks/blaze_burner.json`):
```json
{
  "type": "minecraft:block",
  "pools": [
    {
      "entries": [
        {
          "type": "minecraft:item",
          "name": "create:empty_blaze_burner",
          "condition": {
            "type": "minecraft:all_of",
            "terms": [
              { "type": "minecraft:survives_explosion" },
              {
                "type": "minecraft:match_block",
                "blocks": "create:blaze_burner",
                "state": { "blaze": "none" }
              }
            ]
          }
        }
      ],
      "rolls": 1
    }
  ],
  "random_sequence": "create:blocks/blaze_burner"
}
```

### 3.7 MC 26.4 Recipe JSON Schema
- Shaped/shapeless recipe ingredient keys are **plain strings** (`"create:shaft"` for items, `"#c:plates/iron"` for tags) instead of `{"item": ...}` / `{"tag": ...}` objects.
- `"result"` uses `{"id": "modid:item", "count": 1}` (omit `count` when 1).

Verified example (`aeronautics/recipe/adjustable_burner.json`):
```json
{
  "type": "minecraft:crafting_shaped",
  "key": {
    "A": "create:andesite_alloy",
    "C": "#aeronautics:burner_fire",
    "R": "#c:dusts/redstone",
    "S": "#c:plates/iron"
  },
  "pattern": [
    "S S",
    "SCS",
    "ARA"
  ],
  "result": {
    "id": "aeronautics:adjustable_burner"
  }
}
```

### 3.8 `META-INF/neoforge.mods.toml` & Mixin Hygiene
- **Use `iconFile = "icon.png"`** (NEVER legacy `logoFile`).
- **Use `modLoader = "javafml"`** (NEVER `lowcodefml`, even for data/structure JARs).
- Declare `[[mixins]] config = "<modid>.mixins.json"` explicitly in `neoforge.mods.toml`.
- In `<modid>.mixins.json`:
  - `"compatibilityLevel": "JAVA_25"`
  - **Do NOT declare an unused `"refmap"`** (MC 26.4 is unobfuscated).
  - Put ALL client-only mixins (rendering, HUD, `Minecraft`, `LevelRenderer`, screens, particles, accessors to client classes) strictly inside `"client": [...]`, never in `"mixins": [...]`.
  - Keep `"injectors": { "defaultRequire": 1 }` so broken targets fail loudly in verification.
- Optional third-party compat dependencies must use `type = "optional"` and guard code/recipes (`neoforge:mod_loaded` in JSON, `ModList.get().isLoaded(...)` in Java).
- Every custom block model must include a valid `"particle"` texture key and avoid duplicate sprites.

---

## 4. Java 25 & Hot-Path Optimization Guidelines

Also follow [`JAVA25_MC264_OPTIMIZATIONS.md`](file:///D:/Anti/projects/aeronautics-26.4/addons/JAVA25_MC264_OPTIMIZATIONS.md) and run `D:\Anti\scripts\perf_audit_addon.py` before handing off:

- **Zero hot-path allocations** in `tick()`, `render()`, `extractSafe()`, and `submitSafe()`:
  - Reuse `BlockPos.MutableBlockPos` instead of allocating `pos.relative(...)` / `pos.offset(...)` inside loops.
  - Cache `Direction.values()` as a `private static final Direction[] DIRECTIONS = Direction.values();` array.
  - Avoid Java `Stream`s, lambda captures, and boxed collections inside per-tick / per-frame code.
- **FastUtil primitive collections** (`Int2ObjectOpenHashMap`, `Long2ObjectOpenHashMap`, `LongOpenHashSet`, `Object2IntOpenHashMap`) for block-pos keyed maps, wire/circuit solvers, oxygen flood-fills, and fluid/network graphs.
- **Cached `VoxelShape`s & `AABB`s**: precompute as `static final` constants or state-indexed lookup tables (never call `Block.box(...)` dynamically per query).
- **Use `Math.clamp(val, min, max)`** instead of nested `Math.min`/`Math.max`.
- **Use Java 25 modern syntax**: compact `record`s for immutable render states / network keys / cache keys, exhaustive `switch` expressions, pattern matching `instanceof`, immutable `Map.of` / `Set.of` / pre-sized collections, and `BlockCapabilityCache` instead of repeated capability lookups.

---

## 5. Upstream Core Release Audit (Snapshot: 2026-12-27)

- **Create**: Ported **`6.0.11`** (`vibeported-mc/Create` HEAD `0b45612`, 2026-09-22). Official upstream `Creators-of-Create/Create` latest is `mc1.21.1-6.0.10` (2026-04-21). -> **Up to date / ahead.**
- **Sable**: Ported **`2.0.7`** (`ryanhcode/sable` HEAD `b3ce94b`, 2026-12-20). Official upstream latest is `mc1.21.1-2.0.7-neoforge`. -> **Up to date.**
- **Create: Aeronautics (`Simulated-Project`)**: **Backported to `1.3.3`!** Applied binary-compatible upstream `1.3.2..1.3.3` (`b9cb3a8..900122e`) fixes onto 26.4 `Simulated-Project` (16 MC 26.4 envelope dyeing recipes + advancements, `AeroClient.enableHotAirRendering`, `LevititeShaderManager` angular velocity frame transform, `music.adrift` -> `music.windstream`, radial wrench blacklist, `SteeringWheelBlockEntity` serialization cleanup + `Math.clamp`, `SwivelBearingBlockEntity` null-safe reload persistence, `HoneyGlueEntity.ignoreExplosion`, `steering_wheel` removed from `safe_nbt.json`, server-side packet `isWithinBlockInteractionRange(pos, 4)` / `isLoaded` / `validateWorthyness` checks; Iris-only workarounds skipped). Verified by `@verifier` (`Done` in 19.3s, `EXIT=0`, 3,180 advancements loaded = +16 exact, 0 new warnings). Both `1.3.2` and `1.3.3` remain in `local-maven`; superseded `1.3.2` bundled JAR removed from `aeronautics-26.4-jars\`.
