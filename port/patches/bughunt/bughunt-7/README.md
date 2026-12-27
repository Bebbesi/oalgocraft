# bughunt-7 Patch Summary (Biomes-R5-Suite-26.4.jar)

**Host:** `<worker-host>` (`javac 25.0.5.1 --release 25`, OW2 ASM 9.11, Python 3.14.6)  
**Target Suite:** `out/suites/Biomes-R5-Suite-26.4.jar`  
**Manifest:** `out/patches/bughunt/bughunt-7/patch_manifest.json`  
**Totals:** `4` target JARs patched — **`106` replaced/added entries** (`73` `.class`, `31` `.json`/`.mcmeta`, `2` `.png`), **`3` deleted entries**.

---

## 1. `medieval_buildings-neoforge-26.4-26.4-1.1.0.jar` (`2` `.json`)
- **`worldgen/structure/ship.json`**: Raised `max_distance_from_center` from `32` to `48` so `ship.nbt` (`size=[13, 35, 39]`) fits cleanly inside the jigsaw bounding box while staying well under MC 26.4's `128` limit (`48 + 12 = 60 <= 128`). Audited all 4 other structures (`fort`, `house_1`, `house_2`, `tower`) — all within `JigsawStructure.verifyRange` bounds.
- **`loot_table/chests/ship_chests.json`**: Fixed copy-pasted `"type": "minecraft:archaeology"` -> `"minecraft:chest"` and `"random_sequence": "minecraft:archaeology/desert_well"` -> `"medieval_buildings:chests/ship_chests"` while preserving MC 26.4 `"modifier": {"type": "minecraft:set_stew_effect", ...}`.

## 2. `galosphere-neoforge-26.4-26.4-1.4.2.jar` (`22` `.class`, `5` `.json`, `1` `.png`, `2` deletes)
- **`PreservedTransformRecipe`**: Added `isSpecial() -> true` (fixes `RecipeManager` ignoring it with empty ingredients warning), populated `baseIngredient()` with `Items.SHULKER_BOX` + `Items.DYED_SHULKER_BOX.asList()` + `SILVER_INGOT` (enables all 17 Shulker Boxes in Smithing Table base slot), and added `equals`/`hashCode`.
- **`InventoryMixin`**: Fixed `@Redirect` on `ItemStack.isEmpty()` in `dropAll()` to return `instance.isEmpty() || instance.has(PRESERVED)` (previously dropped `ItemStack.EMPTY` on every empty inventory slot upon death).
- **`MobEvents`**:
  - `onBlockBreak`: Preserved Shulker Boxes now call `stack.applyComponents(shulkerBoxBlockEntity.collectComponents())` + `clearContent()` + server-side guard (previously **permanently deleted all items inside**!).
  - `onBlockPlaced`: Checks both mainhand and offhand for Preserved Shulker Boxes.
  - `onPlayerClone`: Guarded with `event.isWasDeath()` and `!GameRules.KEEP_INVENTORY` (fixes End-portal / `keepInventory` item duplication!).
  - `onLivingDamage`: Fixed inverted `4 * (originalAmount / illagerReduction)` formula (which previously **multiplied** illager damage up to 2x!) to proportional `Math.clamp(1.0F - illagerReduction * 0.046875F, 0.25F, 1.0F)`, and clamped horse armor reduction at `>= 0.0F`.
  - `onLivingUpdate`: Fixed `UUID != UUID` reference comparison (was spamming `SendPerspectivePacket` + sound 20x/sec) to `.equals()`, eliminated `Optional` chain, and replaced `Math.sqrt(Math.pow(...))` with `dx*dx + dz*dz < 12100.0D`.
  - `onTeleportEvent`: Replaced 35,937 `BlockPos` + `ArrayList` + `sort` allocations per Ender Pearl throw with a single `MutableBlockPos` nearest-anchor scan.
- **`SpectreBottleItem`**: Read `BOTTLE_ENTITY_DATA` BEFORE `stack.shrink(1)` (fixes survival mode losing entity data), restored custom name & NBT onto spawned `Spectre`, and played bottle empty sound + `GameEvent` consistently.
- **`SilverBomb`**: Removed dead per-tick `new CompatUtil()`, hoisted `ExplosionDamageCalculator` to `private static final`, guarded unbreakable blocks (`destroyTime >= 0.0F && destroyTime < 3.0F`), guarded `!this.isRemoved()` in `onHitEntity`, and used symmetric bounce math.
- **`CombustionTableMenu`**: Cleared stale result slot when bomb slot is empty or modifier cap `> 3` (fixes dupe exploit) and fixed shifted `quickMoveStack` inventory slot ranges (`5..32` / `32..41`).
- **`Spectre` / `SpectatorVision` / `EntityMixin` / `SpectreOverlay` / `ClientEventsHandler` / `ClientEvents`**: Cached parsed manipulator `UUID`, fixed `SpectatorVision.getMainArm()` returning `null` -> `HumanoidArm.RIGHT`, isolated `Minecraft.getInstance()` calls behind `FMLEnvironment.getDist().isClient()` in `ClientEventsHandler`, removed duplicate `GLOW_FLARE_SPREAD` sound, removed per-frame `Optional` in `SpectreOverlay`, and migrated Spectre vision shader to native MC 26.4 Vulkan `assets/galosphere/post_effect/spectre.json` (deleting legacy `assets/galosphere/shaders/post/spectre.json`).
- **`MiscEvents` / `ClientLevelMixin` / `GildedBeadsRenderer`**: Read real `ServerLevel.getWeatherData()` rain time in `onWorldTick` throttled every 16 ticks overworld-only with zero list allocation; early-out + `MutableBlockPos` in `ClientLevelMixin.G$playSound`; eliminated 2x `new Matrix4f()`/frame in `GildedBeadsRenderer`.
- **Assets/Data**: Removed overlapping `alive=true,bulb=false` variant from `lichen_cordyceps.json`; added `entity.spectre.bottle.empty`/`.fill` to `sounds.json`; fixed cross-atlas `chandelier` block model + copied `textures/block/chandelier.png`; deleted redundant `assets/minecraft/atlases/blocks.json` (fixes duplicate `gilded_beads` sprite warning); added `data/c/tags/worldgen/biome/is_cave.json`.

## 3. `darkerdepths-neoforge-26.4-2.1.6.jar` (`30` `.class`, `18` `.json`, `1` `.png`, `1` delete)
- **Cave Biomes & Worldgen Restored (MC 26.4 + Biolith)**:
  - Re-enabled Biolith cave biome & surface-rule injection in `DarkerDepths.commonSetup` via `DDBiolithIntegration` + MC 26.4 native `MaterialRules` (`DDSurfaceRules` + config-safe `ClimateParamsUtil`).
  - Ported `HugeGlowshroomFeature` to MC 26.4 codec-dispatched `Feature` (`DDFeatures.HUGE_GLOWSHROOM`) with deterministic `RandomSource` (replacing `Math.random()`), restoring `GlowshroomBlock.performBonemeal` AND natural giant glowshrooms.
  - Restored MC 26.4 native JSONs for all 3 cave biomes (`glowshroom_forest`, `molten_cavern`, `sandy_catacombs`), 7 features (`huge_glowshroom`, `huge_glowshroom_planted`, `magma_disk`, `crystal_husk_ore`, `magma_ore`, `duskrock_ore`, `molten_spring`), 6 placed features, and `data/c/tags/worldgen/biome/is_cave.json`.
- **`ScorcherEntity`**: Restored `@Override protected Brain<?> makeBrain(Brain.Packed)` (fixes 100% brain-dead Scorcher AI!) and replaced server-side client class call `ScorcherFlashModifier.isFlashed()` with per-entity server `flashCooldown` (fixes dedicated-server `NoClassDefFoundError` and multiplayer flashing).
- **`TombBlock`**: Replaced dead un-overridden `onRemove` with MC 26.4 `@Override protected void affectNeighborsAfterRemoval(...)` so breaking a Tomb cleanly removes all 6 multiblock parts (while MC 26.4 `BlockEntity.preRemoveSideEffects` drops stored loot).
- **`BlockItemWithHoverText`**: Migrated dead 4-arg 1.21.1 `appendHoverText` + `if (false)` to MC 26.4 5-arg `appendHoverText(..., TooltipFlag)` using `flag.hasShiftDown()`.
- **`PetrifiedBoatEntity` / `PetrifiedChestBoatEntity`**: Passed `() -> DDItems.PETRIFIED_CHEST_BOAT.get()` to `super(...)` so breaking a Petrified Chest Boat drops a Chest Boat instead of a normal Boat.
- **`BlockLightEngineMixin` / `DynamicLightHandler`**: Added `LIGHT_SOURCES.isEmpty()` fast-path before `BlockPos.of(sectionPos)` + single map lookup; cleared stale lights on world exit and switched from 128³ `getEntitiesOfClass` AABB tree scan per tick to direct `entitiesForRendering()` iteration.
- **`RotatedPillarBlockMixin`**: Added `!level.isClientSide()` guard and `c:stripped_logs` / `c:stripped_woods` conversion to `STRIPPED_PETRIFIED_LOG` / `STRIPPED_PETRIFIED_WOOD`.
- **`VoidSoulJarBlock`**: Removed copy-pasted dead `PARANOIA_ALTAR` server ticker.
- **`DDNetwork` / `SendDeathAnchorPacket` / `DDClientPacketHandler` / `ClientDeathAnchorAnimationOverlay`**: Isolated all client calls into `DDClientPacketHandler` guarded by `FMLEnvironment.getDist().isClient()` (deleting stale `SendDeathAnchorPacket$1.class`); fixed overlay starting frame (`0`) and world-exit reset.
- **`FogManager` / `BiomeFogModifier` / `EffectFogModifier` / `ScorcherFlashModifier`**: Passed real `event.getPartialTick()` and restored all 3 MC 26.4 fog modifiers (`DDConfig.CONFIG_SPEC.isLoaded()` guard, biome fog blending, Paranoia darkening/FOV/torch multiplier, Scorcher blinding flash).
- **Assets**: Copied `textures/item/armor/glowshroom_cap.png` -> `textures/block/glowshroom_cap_model.png` and fixed `models/block/glowshroom_cap.json` missing texture path and `#missing` stem faces.

## 4. `enderscape-neoforge-26.4-3.0.7.jar` (`21` `.class`, `6` `.json`/`.mcmeta`)
- **Enderscape × Nullscape × BetterEndIsland End-Gen Compat**:
  - Added conditional built-in datapack `resourcepacks/nullscape_compat/` (`EnderscapePacks.NULLSCAPE_COMPAT`), auto-enabled at `Pack.Position.TOP` in `Enderscape.registerBuiltInPacks` when `ModList.get().isLoaded("nullscape") && config.defaultDataPackNewTerrain` (`WorldDimensionsMixin$Entry` automatically marks `enderscape:*` packs as `Lifecycle.stable()`).
  - Wires `noise_router.vegetation` to MC 26.4 `minecraft:noise` (`minecraft:vegetation`) with zero terrain change, keeps central `minecraft:the_end` untouched for YUNG's Better End Island and all 7 Enderscape biomes intact, and cleanly integrates all 4 Nullscape biomes (`crystal_peaks`, `shadowlands`, `infestation`, `void_barrens`) via non-overlapping humidity slices.
- **Vulkan Pipeline Safety & Per-Frame Allocation Fixes**:
  - `EnderscapeRenderPipelines.NEBULAE_PIPELINE`: Added `RenderPipelines.GLOBALS_SNIPPET` and removed incompatible `.withDepthStencilState(...)` on `RenderPassLayouts.COLOR_ONLY` (prevents Vulkan RenderPass depth-attachment mismatch crash in The End).
  - `SkyRendererMixin` / `EnderscapeSkybox` / `FogRendererMixin`: Reused `PoseStack` field and null-guarded `close()` in `SkyRendererMixin`; removed dead RenderTarget view queries and reused scratch JOML objects in `EnderscapeSkybox` (~15 fewer allocations/frame); eliminated 3x `Vector3f` allocations/frame in `FogRendererMixin.computeFogColor`.
- **`FueledToolHud`**: Added null sprite / `maxFuel <= 0` guards, culled transparent outline/invalid/cost overlay blits (`<= 0.01F`), and reset all `previous*Alpha` fields in `reset()`.
- **Magnia Hot-Path Optimizations**: Singleton `DEFAULT_BEHAVIOR` + `ConcurrentHashMap` resolved class cache + zero-alloc `shouldApply` in `MagniaInteractionBehavior`; unpowered early-out + zero-normalize repulse in `MagniaSproutBlockEntity`; cached `Direction[]` + `MutableBlockPos` in `MagniaUtil`.
- **`VoidLachrymaFluid`**: Restored NeoForge 26.4 native fluid physics via `@Override public boolean move(LivingEntity, Vec3, double)` delegating to `handleEntityTravelInFluid(...)` and `.itemMovementMultiplier(0.98)`.
- **Leaks, `/reload` & Crafting**: Added `StructureMusicManager.onServerStopping()` cleanup, disconnected-player packet guards, and zero-alloc `level.players()` loop; wired `OnDatapackSyncEvent` in `EnderscapeIntegration`/`EnderscapeNeoForge` to refresh `RustleItemConversionManager` and `VoidLachrymaItemConversionManager` on `/reload`; tightened `MirrorDyingRecipe.matches()` to reject unrelated extra items.
- **Assets**: Fixed cross-atlas `"particle": "enderscape:item/bulb_lantern"` -> `"enderscape:block/bulb_lantern"` in `bulb_lantern.json` and `bulb_lantern_hanging.json`.

---

## Verification
- `javac --release 25` (`25.0.5.1`): `73/73` compiled cleanly.
- `javap -v`: `73/73` `major version: 69` (`<= 69`), `0` GL/GLFW/`GlStateManager`/`blaze3d/opengl` references.
- OW2 ASM 9.11 `CheckClassAdapter.verify` + `java -Xverify:all`: `73/73` ASM PASS, `66/66` non-mixin JVM `-Xverify:all` load+reflect PASS, `0` errors.
- `json.load`: `31/31` `.json`/`.mcmeta` PASS; PNG magic header `2/2` PASS.
- Spliced `toolchain/verify_jar.py --skip-links`: `4/4` PASS (`max_major=69`, `errors=0`, `warnings=0`).
