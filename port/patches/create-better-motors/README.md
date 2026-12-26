# Create: Better Motors (`create_better_motors`) — MC 26.4 Port

- **Source:** Decompiled from upstream 1.21.1 JAR `sources/create-better-motors/jars/create_better_motors-4.1.0.jar` using Vineflower (per #312 / #313, replacing the stale 1.20.1 git repo).
- **Output JAR:** `i:\Desktop\oalgo 25.12.2026\out\jars\create_better_motors-4.1.0-mc26.4.jar`
- **Size:** `390,858` bytes
- **Classes:** `48` (`max_major=69`, compiled with `--release 25`)
- **SHA-256:** `9c900acd2f008c7581e82f6129cf6b03bef1da73abcfc6a2f20c39628b48f01c`
- **Target:** MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Create: Crafts & Additions (`Create-Suite-26.4.jar`) / `better_lib-neoforge-26.4-2.1.3.jar` / Java `25` / Vulkan

## Verification

```
[PASS] create_better_motors-4.1.0-mc26.4.jar: 48 classes, max_major=69, errors=0, warnings=0
[LINK] check_jar_links.py rc=0:
  48 changed classes, 0 new problems
SUMMARY: jars=1 errors=0 warnings=0
```

- GL/GLFW/GlStateManager/setShader/`dev.oalgocraft.port` hits: `0`
- Legacy plural/worldgen resource paths: `0`
- `assets/create_better_motors/items/*.json`: `44`
- `data/create_better_motors/worldgen/feature/`: `1`

## Summary of Changes

- Replaced stale 1.20.1 sources with Vineflower-decompiled `create_better_motors-4.1.0.jar` (45 Java files + resources; no `botarium` dependency needed).
- Added `compileOnly name: 'better_lib-neoforge-26.4-2.1.3'` in `build.gradle` and updated `gradle.properties` (`4.1.0-mc26.4`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge`, `minecraft`, `create`, `createaddition`, `better_lib`).
- Audited `create_better_motors.mixins.json` (`JAVA_25`, removed `refmap`): verified `ModularAccumulatorBlockEntityMixin` target `com.mrh0.createaddition.blocks.modular_accumulator.ModularAccumulatorBlockEntity.createEnergyStorage()Lcom/mrh0/createaddition/energy/InternalEnergyStorage;` matches live `Create-Suite-26.4.jar`.
- Migrated NeoForge 26.4 / MC 26.4 / Create 6.0.11 / Catnip / Ponder APIs (`Identifier`, `Capabilities.Energy.BLOCK`, `EnergyHandler` + `Transaction.openRoot()`, `ModConfig.Type.LOCAL`, `FMLEnvironment.getDist().isClient()`, `net.createmod.catnip.api.*`, `net.createmod.ponder.api.client.*`, `BlockStressValues.IMPACTS.register(...)`, `Optional`-returning `CompoundTag.get*Or(...)`, `DustParticleOptions(int, float)`, `Direction.getUnitVec3i()`, 3-arg `Block.shouldRenderFace`, `CreateLang.CreateLangBuilder`, `Math.clamp`, `isClientSide()`).
- Updated `AlternatorRenderer` to use `com.simibubi.create.foundation.render.CachedBuffers`, `MultiBufferSource`, and `RenderTypes.solidMovingBlock()` (Vulkan-safe).
- Removed obsolete `CBMStress` (replaced by `BlockStressValues.IMPACTS.register`), removed dead datagen `.recipe(...)`/`.blockstate(...)` calls from `CBMBlocks`, cleaned `CBMBlockEntityTypes` generic lambdas, and dropped removed `Block.appendHoverText` overrides containing client-only `Screen.hasShiftDown()`.
- Removed `BaseConfigScreen` optional extension point from `CBMClient` (not present in Catnip 26.4) while preserving `PonderIndex.addPlugin(new PonderPlugin())`.
- Normalized resources:
  - `pack.mcmeta` set to `min_format: [104, 0]`, `max_format: [129, 0]`.
  - Renamed `data/create_better_motors/advancements` -> `advancement`, `data/create/tags/blocks` -> `block`, `data/create/tags/items` -> `item`.
  - Updated 2 `minecraft:recipe_unlocked` advancement triggers to `"recipes": [...]` arrays.
  - Flattened 38 vanilla & Create recipe JSON files (`{"item":...}`/`{"tag":...}` -> flat strings / `#tags`).
  - Generated 44 `assets/create_better_motors/items/*.json` item definitions.
  - Migrated `data/create_better_motors/worldgen/configured_feature/deepslate_reggarfonite_ore.json` -> `worldgen/feature/deepslate_reggarfonite_ore.json` and flattened legacy BlockState `{"Name": ...}` to plain string.

## Caveats

- `Block.appendHoverText` overrides on motor/alternator/heavy connector blocks were removed because `Block.appendHoverText` was removed in MC 26.4 and referenced client-only `Screen.hasShiftDown()`; goggle tooltips (`addToGoggleTooltip`) remain intact.
- `CBMClient` drops the optional `IConfigScreenFactory` / `BaseConfigScreen` registration because `net.createmod.catnip.config.ui.BaseConfigScreen` is absent in Catnip 26.4; Ponder registration remains active.
- `Create_better_motors` uses `ModConfig.Type.LOCAL` (matching NeoForge 26.4 `ModConfig.Type`).
