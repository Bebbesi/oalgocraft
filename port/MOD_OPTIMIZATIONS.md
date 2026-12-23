# Mod Optimizations & Wave 2 / Zero-Warn Engineering Log (MC 26.4 / `v1.0.22`)

**Platform:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Eclipse Temurin JDK 25 LTS (`25.0.5.1+2-LTS`) / ASM `ClassWriter.COMPUTE_MAXS` + explicit `FrameNode`s only.

This document tracks both the **Wave 2 Deep Java Optimizations & Zero-Warn Blitz (`v1.0.22`, PRs `#341`–`#389`)** and the earlier **Wave 4–5 port optimizations & bytecode audits**.

---

## 1. Wave 2 Deep Java Optimizations (`v1.0.22`, PRs `#341`–`#379`)

All optimizations below were validated on real JDK 25 (`-Xverify:all`), multi-rig client tests (RTX 5090, RTX 5080, RTX 3070 8 GB, GTX 1060 6 GB), and live dedicated server runs (`120` fused JARs, `20.000 TPS`, `0` ERROR/FATAL).

### 1.1 `oalgocraft-core` & `oalgocraft-client` Mixin Optimizations (`#347`, `#354`, `#356`, `#359`, `#373`, `#375`)
- **6 MC 26.4 RAM & Boot Mixins (`#354`, `oalgocraft-core`):**
  - Whole-object `BlockStateBase$Cache` deduplication: **`2,073,328 / 2,117,896` (`97.9%`)** deduplicated live.
  - `BakedQuad` + `Vector3f` vertex deduplication: `BakedQuad` heap `624.9 MB -> 383.5 MB` (`-241.4 MB`), `Vector3f` `131.4 MB -> 54.7 MB` (`-76.7 MB`).
  - Canonical `Identifier`, `Climate.Parameter`, and `AttributeSupplier` interning (`136,547` IDs interned).
  - Lazy/Soft `DataFixerUpper` initialization (`85–211 ms` on demand instead of eager boot bloat).
  - Post-boot Mixin `ClassInfo.cache` cleanup (`-860` server / `-1,311` client stale entries pruned) and auto-streaming OGG sounds `>= 256 KiB`.
- **Atlas Mipmap & VRAM Caps (`#356`, `#373`, `kubejs/assets/` + `oalgocraft-client`):**
  - Downscaled oversized non-atlas assets (`-340 MiB`) and added `SpriteLoaderMixin` / `StitcherMixin` so `blocks.png` stays at crisp `8192x8192x2` (`mip=2` restored, `0` WARNs) while `items.png` (`4096x4096x0`), `particles.png` (`4096x1024x0`), `gui.png` (`2048x2048x0`), `brandonscore:gui` (`512x512x0`), and `fallingleaves` (`64x32x0`) shrink `2x–4x` without padding bloat.
- **Title Screen, Creative Tabs & Integrated-Server Release (`#347`, `#359`, `#375`):**
  - `TitleScreenMixin` releases title-screen textures on `removed()` (`#359`).
  - `CreativeModeTabsMixin` / `CreativeTabEvents` eliminates 4x redundant Creative tab rebuilds on world entry (`Unified 38 Creative tab families` executes **1x**, saving `~9–12s`, `#375`).
  - Stopped integrated-server references are released cleanly on world leave (`#347`).

### 1.2 Server Tick, Eden Churn & Native-Thread Elimination (`#360`, `#361`, `#364`, `#366`, `#371`)
- **`VS2` `OalgoKrunchIdleSkip` (`#366`):**
  - Root-caused `1.8–4.3 GiB/s` idle server Eden churn to `KrunchJni64.dll` spawning `44,511` `KrunchWorkerThread`s per 20 seconds even on ship-free dimensions.
  - Skips `simulateMultipleWorlds` when a dimension has no ships: **`44,511 -> 0` JNI threads/20s**, **`-97%` idle server Eden churn**, and **`-61% to -63%` client allocation rate** (`3,784 -> 1,405 MB/s`).
- **`crimson_curse` Zero-NBT Player Tracking (`#364`):**
  - Eliminated `72.6%` active-player allocations caused by per-tick `ServerRecipeBook.pack()` NBT reads by migrating to scoreboard criteria (`CC_Player_Death`, `CC_Player_Health`, `CC_Damage_Taken`), 6 MC 26.4 predicates, and idle short-circuiting in `tick.mcfunction`.
- **`DistantHorizons` & `SeedGen` CPU / Churn (`#360`, `#371`, `#383`, `#389`):**
  - Fixed `DistantHorizons` `ChunkUpdateQueueManager` busy-spin (`37.9%` idle server CPU).
  - Reduced `SeedGen` modded feature paints by **`-80.2%`** (`17,334 -> 3,437`), widened `TreeGrower`, and resolved MP `WORLD_REGISTRIES` loading (`0` `RegistryDataLoader` errors).
- **JVM G1GC / Netty / Thread Pool Caps (`#361`):**
  - Replaced `MaxHeapFreeRatio=30` (which trapped live Old-Gen at `69.4%` above `IHOP=45`/`35`) with `MaxHeapFreeRatio=55` + `IHOP=50` + `+G1UseAdaptiveIHOP` + `G1ReservePercent=12` + `16M` regions + Netty 4 arena/recycler caps + `-XX:AOTMode=off` + `dragonlib` `thread_count=2` + `valkyrienskies-core-server` `physicsThreads=0` / `terrainBakingThreads=4`.

### 1.3 Mod-Specific Memory, Bake & Startup Patchers (`#341`, `#345`, `#355`, `#357`, `#359`, `#362`, `#363`, `#367`, `#377`, `#379`)
- **SuperMartijn642 Fusion & ETF/EMF (`#362`, `#382`):**
  - Cut Fusion `MutableQuadImpl` heap `93.3 MB -> 43.5 MB` (`~475 MB` bake savings), added O(1) ETF/EMF resource indexing, and rewrote `OalgoFusionBakeCache` to use a separate lock-free per-`ModelBaker` `ConcurrentHashMap` (`get -> bake -> putIfAbsent`), eliminating the re-entrant `ModelBaker.compute()` AB-BA deadlock at 100% Mojang bar.
- **JEI Startup Speed & Memory (`#367`, `#377`, `#380`):**
  - Replaced O(N^2) `AnyHolderSet.get(int)` calls in `IngredientHelper.oalgo$filterSinglePass` with a single-pass `HolderSet.iterator()` (`1,883x` faster on 25k items) and optimized `AnvilRecipeMaker` (`isEnchantable()` + single `setChanged()`), cutting `Starting JEI` by **`-39.1%`** (`54.69s -> 33.32s` on 4C/8T i7-7700K).
- **Create Suite (`#363`, `#379`, `#386`):**
  - `Create` JEI plugin O(N^2) -> O(N) (`12.62s -> 3.57s–4.03s`, **`3.5x` faster**), `RuntimeDataGenerator` cached, 4 missing sounds fixed, and `BakedModelWrapperWithData` fixed so standalone shafts and cogwheels render properly in both real and virtual (`Flywheel`/`Catnip`) levels (`#379`).
- **FerriteCore, VS2 & Lazy Animation Libraries (`#355`, `#357`):**
  - FerriteCore post-bake `ModelBakery` pruning, lazy `AttributeInstance` maps, face-slice dedup (`#357`).
  - `VS2` `OalgoCompactBlockStateMap` + `VsiBlockState` interning (`51.1 MB -> <29 MB`) + lazy-load `TaCZ`, `GeckoLib`, `AzureLib` (`~430–475 MB` client RAM saved, `#355`).
- **Worldgen Deadlock & Client Level Leak Fixes (`#341`, `#345`):**
  - Fixed `ImmersiveEngineering` blockstate loot condition chunk-loading deadlock during worldgen (`#341`).
  - Fixed `ClientLevel` retention leaks on disconnect across 5 mods: `IronsSpellbooks`, `AlexsCaves`, `NTGL`, `Immersive Vehicles`, and `VS2` (`#345`).
- **Moonlight / Balm / Ars Nouveau Startup (`#359`):**
  - Trimmed cold startup reflection and registration overhead across `Moonlight`, `Balm`, and `Ars Nouveau`.

### 1.4 Zero-Warn Blitz (`#380`–`#389`)
Reduced live dedicated server logs from **`200` -> `21` WARN (`-89.5%`)** with **`0` ERROR / `0` FATAL**, and eliminated major client warning/error storms:
- `#380`: JEI `AnvilRecipeMaker` speed & slow-plugin timer elimination.
- `#381`: `Supplementaries` `antique_ink` attachment serializer & Road Sign BE `DH-World Gen` error fix + `config/Hexerei-client.toml` sync.
- `#382`: Lock-free `OalgoFusionBakeCache` + `rechiseled` stairs & `connectedglass` missing variant fixes.
- `#383` & `#389`: `DistantHorizons` EventBus NPE + `SeedGen` MP `WORLD_REGISTRIES` (`0` `the_bumblezone:bz_noise_settings` errors).
- `#384`: Synced 23 MC 26.4 TOML config schemas (`0` `ConfigTracker` client auto-correct WARNs).
- `#385`: Fixed MC 26.4 `pack.mcmeta` `PackFormat` ranges, `Easy Mob Farm` debug log level `ALL`, and 17 stale Mixin refmaps.
- `#386`: Eliminated `DragonLib/CRN` async timeout error, trimmed `create:jei_plugin` below 5s, downgraded benign `biolith`/`DraconicEvolution`/`TerraBlender` startup noise.
- `#387`: Fixed `macabre:deleted_mod_element` renderer, AE2 `ScreenStyleMixin` overwrite conflict, `minecraft:builtin/entity`, and `Sophisticated` shape extraction WARNs.
- `#388`: Upgraded legacy structure `.nbt` schemas across 23,996 verified `.nbt` files (`Blueprint`, `StructureTemplate`, `DecoratedPotBlockEntity`, `caelus:fall_flying`, `minecraft:generic.*`).

---

## 2. Historical Wave 4–5 Port Rebuilds & Bytecode Audits

All Wave 4–5 rebuilds were executed with portable Temurin JDK 25 (`25.0.5.1+2-LTS`), Gradle `9.9.4`, ModDevGradle `2.0.150`, and NeoForge `26.4.0.32-beta`.

### 2.1 `torchmaster` — `torchdump` Dimension Identifier Fix (**FIXED & REBUILT**)
- **Issue:** `CommandTorchmaster.SubCommands.DUMP_TORCHES` logged `level.dimension().registry()`, which printed `minecraft:dimension` instead of the actual dimension ID.
- **Fix:** Replaced with `level.dimension().identifier()`.
- **Patch:** [changes.patch.txt](patches/torchmaster/changes.patch.txt) and [README.md](patches/torchmaster/README.md).

### 2.2 `cerbons-api` — `openExtendedMenu` Extra-Data Writer (**FIXED & REBUILT**)
- **Issue:** `NeoForgeMenuTypeHelper.openExtendedMenu(...)` called `serverPlayer.openMenu(menuProvider)` and silently dropped `extraDataForge` because NeoForge 26.4 removed the 2-arg `openMenu(MenuProvider, Consumer<RegistryFriendlyByteBuf>)` overload.
- **Fix:** Wrapped `menuProvider` in a delegating `MenuProvider` overriding `IMenuProviderExtension#writeClientSideData(...)` to invoke `menuProvider.writeClientSideData(...)` followed by `extraDataForge.accept(buffer)`.
- **Patch:** [changes.patch.txt](patches/cerbons-api/changes.patch.txt) and [README.md](patches/cerbons-api/README.md).

### 2.3 `atlas-lib` — `RenderingUtils.drawText` Audit (**DOCUMENTED — READ-ONLY**)
- `Font.drawInBatch` and `Font.DisplayMode` were removed in MC 26.4. `Font.prepareText(...)` returns a `Font.PreparedText` that draws via `PreparedText.visit(Font.GlyphVisitor)` or `GuiGraphicsExtractor.text` / `SubmitNodeCollector.submitText`. Downstream callers must migrate to those APIs rather than invoking the legacy `PoseStack`-only signature.

### 2.4 `noisiumforked` — `@Overwrite` Removal & Refactor (**OPTIMIZED & REBUILT**)
- Removed redundant `ChainedBlockSourceMixin` `@Overwrite` (`SequenceRule.compile` already iterates `RuleEvaluator[]` identically).
- Replaced `@Overwrite` annotations in `NoiseChunkGeneratorMixin` and `LithiumNoiseChunkGeneratorMixin` with two targeted `@Redirect`s (`LevelChunkSection.setBlockState` -> `getAndSetUnchecked`, and `LevelChunkSection.release` -> `recalcBlockCounts(); release();`), preserving full speedup with full cross-mod compatibility.
- **Patch:** [changes.patch.txt](patches/noisiumforked/changes.patch.txt) and [README.md](patches/noisiumforked/README.md).

### 2.5 Java 25 & Vulkan Hot-Path Audit
- **Direct OpenGL (`org/lwjgl/opengl/`), OpenGLES (`org/lwjgl/opengles/`), GLFW (`org/lwjgl/glfw/`), `GlStateManager`, `blaze3d/opengl/`:** **0 hits** across all 23 ported jars (including nested `META-INF/jars/`).
- **`RenderSystem`-only references (2 classes):** `Mekanism` `LaserFeatureRenderer.class` and `AE2` `SpatialStorageSkyRenderer.class`. All other ported jars (`oalgocraft-core`, `oalgocraft-client`, `rhino`, `torchmaster`, `CerbonsAPI`, `noisium`) are **100% clean**.
- **`oalgocraft-client` & `oalgocraft-core` hot paths:** Zero streams, explicit boxing, `String.format`, or `Optional.of` on tick/render hot paths.

For end-to-end hardware benchmarks and JVM flag profiles, see [documentation/PERFORMANCE.md](../documentation/PERFORMANCE.md).
