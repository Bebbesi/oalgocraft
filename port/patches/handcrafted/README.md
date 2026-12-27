# `handcrafted` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `handcrafted`
- **Version**: `4.0.3`
- **JAR**: `handcrafted-neoforge-26.4-4.0.3.jar` (`7007646` B, SHA-256 `56FFE6DD9489EC22030EF0BDECAD2B86AEA1568A457AE248A59523CE9CC48532`)
- **Owning Suite**: `Decor-Furniture-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Handcrafted — Minecraft 26.4 Port (Code & Data Only)

- **Upstream repository:** `https://github.com/terrarium-earth/Handcrafted`
- **Base branch / commit:** `1.21.x` @ `8d21d1665916850c3fa3bdaf1370c50ec2ca7035`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, `net.neoforged.moddev` `2.0.150`, Java `25`, native Vulkan renderer
- **Artifact built locally:** `handcrafted-neoforge-26.4-4.0.3.jar` (`7,006,989` B, `80` classes, `max_major=69`, `SHA-256: 02AE681F7AFB43240E4E66CE8622087A4C1FFE03EC4EE3C5F0EDC27A87586BA6`, `verify_jar.py --skip-links` -> `PASS, errors=0, warnings=0`)
- **License note:** Terrarium License v1 licenses code, build scripts, and `.../resources/data/...` under MIT, while all non-code assets (`assets/`, textures, generated item definitions under `assets/handcrafted/items/*.json`) remain All Rights Reserved. This PR contains **code and data changes only** (zero assets).
- **Runtime status:** **Not tested in game.**

## Dependencies (compile/runtime)
- `resourcefullib` (`>= 3.0.0`, supplied in pack by `AdAstra-Suite-26.4.jar`)
- `yabn:1.0.3`, `bytecodecs:1.0.2`
- `JEI-Suite-26.4.jar` (optional compile-time)

## Summary of Changes
- **Build & metadata:** Replaced Architectury/Loom Gradle scripts with a single NeoForge `moddev` `2.0.150` build targeting Java 25 / MC `26.4`, including `common/src/main/generated/resources` (excluding `.cache/**` and `fabric.mod.json`). Updated `META-INF/neoforge.mods.toml` ranges (`minecraft [26.4,26.5)`, `neoforge [26.4,)`, `loaderVersion [1,)`) and injected `IEventBus` in `HandcraftedNeoForge` using `FMLEnvironment.getDist().isClient()`.
- **Client renderers:** Migrated entity/block-entity renderer registration to `DependentDeferredRegister` (`DeferredHolder.create(...)`) in `HandcraftedClientNeoForge`; converted `ClientPlatformUtilsImpl.registerRenderer` to a no-op; ported `CrockeryRenderer` (`BlockEntityRenderer<CrockeryBlockEntity, State>`, `ItemModelResolver`, `SubmitNodeCollector`) and `FancyPaintingRenderer` (`EntityRenderer<FancyPainting, PaintingRenderState>`, `RenderTypes`, `SubmitNodeCollector`).
- **Entities & block entities:**
  - `FancyPainting`: migrated to `net.minecraft.world.entity.decoration.painting.Painting`, `setDirectionRaw`, `ValueInput`/`ValueOutput`, `spawnAtLocation(ServerLevel, ...)`, and `setCustomVariant(...)` via `applyImplicitComponent(DataComponents.PAINTING_VARIANT, ...)`.
  - `CustomPaintingItem`: updated to `EntityTypes.PAINTING`, `TypedEntityData<EntityType<?>>`, `lookupOrThrow`, `InteractionResult.SUCCESS`, and `setCustomVariant`.
  - `Seat`: added `hurtServer`, migrated `makeBoundingBox(Vec3)`, `Math.clamp`, and `ValueInput`/`ValueOutput`; removed removed `@MethodsReturnNonnullByDefault`.
  - `ContainerBlockEntity`: migrated to `ValueInput`/`ValueOutput`, 2-arg `ContainerHelper.saveAllItems`/`loadAllItems`, and `ContainerUser.getLivingEntity()`.
  - `CrockeryBlockEntity`: migrated to `ValueInput`/`ValueOutput`, `HolderGetter.Provider`, and added `preRemoveSideEffects` to drop stored crockery when broken.
  - `OvenBlockEntity`: updated `getBurnDuration(ServerLevel, ItemStack)`.
- **Blocks, registries & utilities:**
  - Removed removed `simpleCodec` / `RecordCodecBuilder` `CODEC` fields and `codec()` overrides across 21 block classes.
  - Migrated `updateShape` to the 8-arg signature (`LevelReader`, `ScheduledTickAccess`, `RandomSource`) across 12 blocks and `onRemove` to `affectNeighborsAfterRemoval` across 11 blocks.
  - Updated `getAnalogOutputSignal` to 4-arg, `Fluids.WATER.getSource()`, `InteractionResult.CONSUME`, `BuiltInRegistries.ITEM.getValue`, `Blocks.WOOL.white()`, `Blocks.BED.white()`, `BlockSoundSets`, and `SoundEvents.{WOOL,WOOD,STONE}.{place,break}Sound()`.
  - Updated `ModBlocks`, `ModItems` (`.setId(...)` / `.useBlockDescriptionPrefix()`), `ModBlockEntityTypes` (`new BlockEntityType<>(factory, Set.of(...))`), `ModEntityTypes` (`ResourceKey` build), and `ModSoundEvents` (`Identifier`).
  - Updated `HammerItem`, `TooltipItem`, `TooltipBlockItem` to MC 26.4 `Item.appendHoverText(..., TooltipDisplay, Consumer<Component>, TooltipFlag)` and `TooltipUtils` to `Minecraft.getInstance().hasShiftDown()`.
- **Data migration:** Migrated 267 loot tables and 317 recipes under `data/` to MC `26.4` schema via `migrate_data_26_4.py`.
- **Local-only asset generation (excluded from PR):** Generated 285 `assets/handcrafted/items/*.json` files from existing item models for the local JAR build.

- **Live QA fix (`#1288`):** Added missing `.setId(ResourceKey.create(Registries.BLOCK, Identifier.fromNamespaceAndPath(Handcrafted.MOD_ID, ...)))` to all `62` entries in `ModBlocks.java` (`23` `PILLAR_TRIMS`, `23` `CORNER_TRIMS`, `16` `POTS`), verified `0` remaining missing `.setId(...)` across all `handcrafted` Java files, and compiled `ModBlocks.java` remotely on `qa-host-a` (`C:\jdk-25\bin\javac.exe --release 25`).

## Known Caveats / Not Verified
- Not launched or tested in game.
- Block-level `appendHoverText` overrides lost their `@Override` because `Block.appendHoverText` was removed in MC 26.4; item tooltips on `HammerItem`, `TooltipItem`, and `TooltipBlockItem` use the new `Item.appendHoverText` signature, while tooltips defined only on `Block` subclasses are not displayed unless also registered via an `Item` subclass or `ItemTooltipEvent`.
