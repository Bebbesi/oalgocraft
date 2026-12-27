# bughunt-11 — FarmersDelight-Suite Core (`brewinandchewin`, `hearthandharvest`, `extradelight`)

Deep bug hunt, root-cause fixes, JEI 26.4 compatibility restoration, and MC 26.4 / Java 25 BE tick optimizations compiled on `<worker-host>` (`<local-path>` 25.0.5.1, `--release 25`, `max_major=69`, `0` GL).

**Manifest:** `out/patches/bughunt/bughunt-11/patch_manifest.json`  
**Total Staged:** `133` `.class` files replaced, `1` obsolete inner `.class` deleted across `3` JARs (`FarmersDelight-Suite-26.4.jar`).

---

## 1. `brewinandchewin-neoforge-26.4-26.4-4.5.0.jar` (`40` `.class` replace, `1` delete)
- **`BnCFluidItemDisplays` / `FluidItemComponentRemapper` / `TagReference` lazy decode edge cases:**
  - Replaced `HashMap` `CACHE` cleared on async reload worker thread with bounded `ConcurrentHashMap`; cleared `FLUID_TYPE_TO_ITEM_MAP` on `apply()`; fixed `Loader.getId()`.
  - Decoded `dataComponentRemapper` with `RegistryOps.create(JsonOps.INSTANCE, lookup)` and prevented transient `lookup == null` failures from permanently poisoning `resolved = true`.
  - Prevented failed `optional: true` displays from shadowing valid tag/bucket fallbacks; returned defensive `.copy()` from `getStack()`; removed per-frame `Stream` allocation; hardened `prepare()` against invalid fluid IDs / malformed JSON.
  - Fixed `FluidItemComponentRemapper` backwards `ListTag` bounds check (`<` -> guaranteed IOOBE), wrong loop index (`i` vs `j`), throwaway `itemTag.copy()` mutation, `==` string comparison, and `encode` map nesting.
  - Fixed `TagReference.createFromString` broken JS-delimited regex `"/\\[[0-9]+]/"` and `Integer.getInteger(...)` NPE -> `Integer.parseInt(...)`.
- **`CheeseAgingRecipe` null safety & JEI Cheese output:**
  - Replaced `getSerializer() -> null` and `getType() -> null` with real non-null static `SERIALIZER` (`MapCodec` + `StreamCodec`) and `TYPE` plus `Items.AIR` guards.
  - Fixed `CheeseRecipeCategory.setRecipe` calling Farmer's Delight `RecipeUtils.getResultItem(recipe)` (always returns `ItemStack.EMPTY` for `CheeseAgingRecipe` in MC 26.4) -> `recipe.getResultItem(null)`.
- **JEI Compat & Dedicated-Server Recipe Sync:**
  - Added `event.sendRecipes(FERMENTING, KEG_POURING)` in `BnCCommonEvents` (`OnDatapackSyncEvent`) + guarded singleplayer-only sync packet; added `RecipesReceivedEvent` client cache (`BnCJEIRecipes`, `FermentingRecipeCategory`, `FermentingTransfer`).
  - Fixed `BnCNeoForgeStreamCodecs.FLUID_STACK_WRAPPER` to use `FluidStack.OPTIONAL_STREAM_CODEC` and preserve `DataComponentPatch`.
  - Replaced broken anonymous `IClickableIngredient` (`JEIPlugin$1$1.class` in `entries_delete`) with JEI 26.4 `ingredientManager.createClickableIngredient(...)` and correct screen-space tank bounds; guarded empty `fluidIngredient` in `FermentingRecipeCategory`, null `requiredFluidStack` in `FermentingTransfer`, and null `pouringUnit` in `KegFermentingPouringRecipe`.
- **BE Tick Perf:**
  - Fixed `KegBlockEntity.getMatchingRecipe()` returning early before `checkNewRecipe = false;` (eliminated 20x/s full recipe scans while fermenting).
  - Replaced 15-tick `sendBlockUpdated` spam with transition-only sync (also fixes stuck client fermentation bubbles); staggered 125-block temperature scans by `pos.asLong()` with `state.isAir()` skip; replaced per-tick `setChanged()` in `KegBlockEntity` & `AgingCaskBlockEntity` with `level.blockEntityChanged(pos)`; fixed `KegMenu.isFermenting()` & `SimpleContainerData` size mismatch (4 vs 3).

## 2. `hearthandharvest-neoforge-26.4-26.4-1.5.0.jar` (`29` `.class` replace, `0` delete)
- **BE Tick Perf & Correctness:**
  - `KegBlockEntity`: eliminated unconditional per-tick `setChanged()`, per-tick full recipe scans, and per-tick `List.of`/`new int[]` allocations even when idle (`recipeDirty`/`containerDirty` flags, static slot arrays, `level.blockEntityChanged(pos)`).
  - `CaskBlockEntity`: reused `HHRecipeWrapper`, added `recipeDirty` negative-miss cache, replaced per-tick `setChanged()` with `level.blockEntityChanged(pos)`, added null-safe `level` in `assembleResult` & `instanceof CaskRecipe` guard.
  - `KegBlock` & `CaskBlock`: returned `null` ticker on client (`isClientSide()`).
  - `StompingBasinBlockEntity`: replaced stale `WeakReference<RecipeManager>` (stale across `/reload`) with `volatile WeakReference<RecipeMap>`, reused `HHRecipeWrapper`, added empty-basin fast exit.
  - `SprinklerBlockEntity`: skipped `15x5x15 = 1,125`-block `waterArea()` scan when tank is empty, skipped `state.isAir()`, and checked `level.isRaining()` before `level.isRainingAt(...)`.
- **Recipes & JEI Compat:**
  - `KegRecipe.placementInfo()` -> `PlacementInfo.NOT_PLACEABLE` (eliminates 16 server startup recipe warnings on fluid-only wine recipes).
  - Wired `OnDatapackSyncEvent.sendRecipes` (`HearthAndHarvest`) + `RecipesReceivedEvent` (`HearthAndHarvestClient`) + real `RecipeMap` queries in `HHRecipes` (previously returned `List.of()` for all 3 categories).
  - Fixed `AgingRecipeCategory` calling FD `RecipeUtils.getResultItem(recipe)` (always `ItemStack.EMPTY`) -> `recipe.getOutput()`.
  - Fixed `JEIPlugin` `CaskMenu` recipe transfer handler out-of-bounds crash (`0, 6, 9, 36` -> `0, 4, 8, 36`) and `StompingRecipeCategory` `cornerOverlay` double-offset coordinates.

## 3. `extradelight-neoforge-26.4-26.4-2.7.2.jar` (`64` `.class` replace, `0` delete)
- **Live Crash Fixes:**
  - `MeltingPotBlockEntity`: `recipeholder.value().result.copy()` (lazy null NPE) -> `recipeholder.value().getResultFluid().copy()`; checked `BUCKET_SLOT_OUT` fit before draining fluid & shrinking `GLASS_BOTTLE`.
  - `DryingRackBlockEntity`: `r.get().value().result` (lazy null NPE) -> `r.get().value().getResultResolved().copy()`; prevented `simulate=true` insertion from mutating rack state; fixed `== ItemStack.EMPTY` checks and NBT array length bounds.
  - `WildCornFeature` & `CornBottom`: passed `CORN_BOTTOM.defaultBlockState()` instead of Air/Snow state into `canSurvive()`; guarded `CornProperties.DIMENSION` with `hasProperty(...)`.
  - `OvenRecipe.Serializer`: switched `container` codec from `ItemStack.STREAM_CODEC` -> `ItemStack.OPTIONAL_STREAM_CODEC`.
  - `DynamicItemInterpreter`: guarded `d == null || d.graphics().isEmpty()` before `.getFirst()`.
- **BE Tick Perf & Network Spam:**
  - Eliminated unconditional 20x/s `updateInventory()` full NBT `sendBlockUpdated` spam on idle/active `ChillerBlockEntity`, `VatBlockEntity`, and `MeltingPotBlockEntity` (added dirty-cached recipe lookup, transition/throttled sync, `level.blockEntityChanged`).
  - `OvenBlockEntity`: honored `checkNewRecipe`, checked `isHeated && hasInput()` before recipe scan, removed unconditional `didInventoryChange = true`, added component checks.
  - `DryingRackBlockEntity`: stopped infinite `cookingProgress[i]++` and `setChanged()` on finished slots; moved particles to client tick.
  - `EvaporatorBlockEntity`: added empty-tank fast exit, cached biome temp (64-tick stagger), recipe dirty cache, removed duplicate `sendBlockUpdated`, hardened `Identifier.tryParse` in `readNBT`.
  - `OvenRecipe` / `ChillerRecipe` / `VatRecipe`: added cheap fluid/container/count pre-checks before `ArrayList`/`RecipeMatcher`.
  - `MortarBlockEntity` & `JuicerBlockEntity`: fixed server particles (`ServerLevel.sendParticles`), batched fluid fills respecting tank capacity without silent fluid loss, and added `level != null` guards across `MixingBowl`, `Funnel` (+ client tick guard), and `Keg`.
- **JEI Compat:**
  - Wired `OnDatapackSyncEvent.sendRecipes` (all 14 types) + `RecipesReceivedEvent` + `EDRecipeHelper` client cache (all 14 JEI categories previously showed 0 recipes).
  - Added missing `background.draw(guiGraphics)` across all 13 categories that omitted it; hoisted `DecimalFormat` to `ThreadLocal` in `VatRecipeCategory`; removed unused `RenderSystem` imports.
  - Fixed all 4 `JEIPlugin` recipe transfer handler slot indices (`Oven 0,9,11,36`, `Vat 0,6,11,36`, `Chiller 0,4,10,36`, `MixingBowl 0,9,14,36`) and switched container slots to `CRAFTING_STATION`.

---

## Verification
- `javac --release 25` on `<worker-host>` (`<local-path>` 25.0.5.1): `67/67` `.java` -> `133/133` `.class`, `rc=0`.
- `javap -v` on `133/133` `.class`: `max_major=69`, `0` GL/GLFW/`GlStateManager` references.
- `java -Xverify:all` on `<worker-host>` against full MC 26.4 + NeoForge + JEI + FD classpath:
  - `brewinandchewin`: `VERIFIED_CLASSES=40 FAILED=0` + `UNIT_TESTS=PASS` (`TagReference` live parsing + `CheeseAgingRecipe.TYPE`/`SERIALIZER` non-null).
  - `hearthandharvest`: `VERIFIED_CLASSES=29 FAILED=0`.
  - `extradelight`: `VERIFIED_CLASSES=64 FAILED=0`.
- `toolchain/verify_jar.py --skip-links` on temporary scratch-spliced copies:
  - `brewinandchewin-neoforge-26.4-26.4-4.5.0.jar`: `273 classes, max_major=69, errors=0, warnings=0`
  - `hearthandharvest-neoforge-26.4-26.4-1.5.0.jar`: `379 classes, max_major=69, errors=0, warnings=0`
  - `extradelight-neoforge-26.4-26.4-2.7.2.jar`: `557 classes, max_major=69, errors=0, warnings=0`
- `json.load` on `patch_manifest.json`: `PASS` (`SHA-256: A722E78D48381C0F8D7FD8FB55D39476E519424264080D3BD025E55F28F326E7`).
- Remote scratch `<local-qa-sandbox>` on `<worker-host>` cleaned up; zero live JARs/suites/work trees modified.
