# industrial-foregoing-souls (26.1.2 -> 26.4 NeoForge, Java 25)

- **Mod ID**: `industrialforegoingsouls`
- **Version**: `1.10.7`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/industrial-foregoing-souls/repo` (`branch 26.1@fd62607`)
- **Output JAR**: `out/jars/industrial-foregoing-souls-26.4-1.10.7.jar`
- **Dependencies**: `titanium >= 4.0.19`, `industrialforegoing >= 26.4-3.7` (in `Titanium-Suite-26.4.jar`)
- **Self-check**: `PASS` — 29 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- `SculkSoulTankScreenAddon`: `RenderPipelines.GUI_TEXTURED` -> `GuiPipeline.TEXTURED`; guarded `Minecraft.getInstance().level != null` against disconnect/UI-close NPE.
- `SoulLaserBaseBlockEntity`: `EntityType.WARDEN` -> `EntityTypes.WARDEN`.
- `SoulPipeBlock` & `SoulSurgeBlock`: `Fluids.WATER.getSource(false)` -> `Fluids.WATER.getSource()`.
- `SoulCapabilities`: removed obsolete unused `net.neoforged.neoforge.energy.IEnergyStorage` import.
- Removed 5 obsolete 26.1.2 datagen-only classes under `data/` and left `addDataProvider` as a no-op (all pre-generated assets/data from `src/generated/resources` are bundled directly).
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `titanium [4.0.19,)`, `industrialforegoing [26.4-3.7,)`) and `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
- Fixed all 4 advancement JSONs under `src/generated/resources/data/industrialforegoingsouls/advancement/` (`minecraft:recipe_unlocked` `"recipe": "..."` -> `"recipes": ["..."]` per MC 26.4 schema).

## Java 25 Optimizations
- `SculkSoulTankScreenAddon`: cached `DecimalFormat`, `SOUL_TANK_TEXTURE`, and all 11 `sculk_soul_0..10.png` `Identifier`s as `static final`; made `GuiParticle` `static final`.
- `SoulLaserBaseBlockEntity`: cached `DecimalFormat` and per-BE `AABB wardenScanBox` (removed `Shapes.box(...).move(...).bounds()` allocations on every `clientTick` and `onWork`).
- `SoulSurgeBlockEntity`: computed `targetPos` once per tick instead of 5+ calls; replaced `Shapes.box(...).move(...).bounds()` with `new AABB(targetPos)`.
- `SoulSurgeBlock`: replaced static `Stream.of(...).reduce(...).get()` chains with `Shapes.or(...)`; removed unused `SHAPE_CACHE`/`COLL_SHAPE_CACHE`; removed `!Boolean.valueOf(...)` boxing in `getStateForPlacement`.
