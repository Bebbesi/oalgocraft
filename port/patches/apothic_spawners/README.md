# Apothic Spawners — MC 26.4 / NeoForge 26.4.0.32-beta Port Notes

- **Mod ID:** `apothic_spawners` (`2.0.1+26.4`, MIT License, author: `Shadows_of_Fire`)
- **Upstream Base:** Official Modrinth / GitHub `Shadows-of-Fire/Apothic-Spawners` `26.1` branch (`ApothicSpawners-26.1.2-2.0.1`, direct upstream successor of KTA `1.21.1-1.4.0` preserving all 16 `SpawnerStats`, 32 spawner modifier recipes, 15 advancements, `apothic_spawners:capturing` enchantment, unstable spawner detonation, and JEI + Jade compat).
- **Target Suite:** `Placebo-Suite-26.4.jar` (`placebo 10.0.3`, `javafml`, shared client+server).
- **Artifact:** `apothic_spawners-26.4.jar` (`159,008` B | `43` classes | `max_major=69` / `JAVA_25` | `SHA-256: f2a716838ec177615f8ac2c74c152fc81a95d1bf5a2a75e5b3af8c28ccd329ba` | `MD5: b2f3df1cc2def1244d6b26388340a6f0`).

## MC 26.1.2 -> MC 26.4 / NeoForge 26.4.0.32-beta Changes

1. **Registry & Entity Constants:**
   - `BlockEntityType.MOB_SPAWNER` -> `BlockEntityTypes.MOB_SPAWNER` (`ApothicSpawners.java`).
   - `EntityType.PIG` -> `EntityTypes.PIG` (`ApothSpawnerItem.java`).
   - Added `public-f net.minecraft.world.level.block.entity.BlockEntityType factory` to `META-INF/accesstransformer.cfg` and assigned `BlockEntityTypes.MOB_SPAWNER.factory = ApothSpawnerTile::new` directly (zero reflection / zero Java 25 JEP 500 final-field-mutation warnings).
2. **Block, Item, Spawner, and LevelReader APIs:**
   - `ApothSpawnerBlock.playerDestroy` updated to MC 26.4 signature `(ServerLevel, ServerPlayer, ...)`.
   - `ApothSpawnerItem.getCreatorModId(ItemStack)` updated to NeoForge 26.4 `IItemExtension` signature; delegated `Minecraft.getInstance().hasShiftDown()` through `ASClient.hasShiftDown()` + null-guarded `context.registries()` so `ApothSpawnerItem` has zero `net/minecraft/client/*` references on dedicated servers.
   - `ApothSpawnerTile.SpawnerLogicExt`: added MC 26.4 `setEntityData(TypedEntityData<EntityType<?>>, Level, RandomSource, BlockPos)` override matching `setEntityId` so OP spawn eggs with custom NBT also reset `spawnPotentials` and trigger `delay(...)`.
   - `LyingLevel`: replaced removed `getBiomeManager()` / `getUncachedNoiseBiome(int, int, int)` with MC 26.4 `LevelReader.getUncachedBiome(int, int, int)`.
   - `ASEvents`: replaced removed `SpawnEggItem.getType(ItemStack)` with null-guarded `TypedEntityData.getType(ItemStack)`.
3. **Advancements & Datagen APIs:**
   - `ModifierTrigger`: updated imports to `net.minecraft.advancements.triggers.SimpleCriterionTrigger` and `net.minecraft.advancements.predicates.MinMaxBounds.Ints`; updated `TriggerInstance.player` to `Optional<Holder<LootItemCondition>>` using `LootItemCondition.CODEC`.
   - `ASLootProvider` & `ASRecipeProvider` & `ApothicSpawners.data`: updated to MC 26.4 `LootTableProvider` / `LootTableSubProvider` / `ContextIntProviders.between(48, 64)` and `Placebo 10.0.3` `LegacyRecipeProvider` + `RecipeProvider.asBootstrap(...)`.
4. **JEI & Vulkan GUI Rendering:**
   - `SpawnerCategory`: replaced removed `RenderPipelines.GUI_TEXTURED` with MC 26.4 native Vulkan `GuiPipeline.TEXTURED` (zero OpenGL / `GlStateManager`).
   - `SpawnerJEIPlugin`: null-guarded `Minecraft.getInstance().level` during `registerRecipes`.
5. **Mixins (ZERO `@Overwrite`, ZERO inline Mixin instance fields):**
   - `BlocksMixin`: ported from MC 26.1.2 `Blocks.<clinit>` string-slice `@ModifyArg` to MC 26.4 `@ModifyVariable` on `Blocks.register(ResourceKey, Function, BlockBehaviour.Properties)` (matching MC 26.4 `BlockItemIds.SPAWNER` registration flow and mirroring `ItemsMixin`).
   - Split `ItemStackMixin` cleanly into `ItemStackMixin` (`ItemStack.addDetailsToTooltipComponents`, `@WrapOperation`, `require = 1`) and `VanillaDataComponentTooltipsMixin` (`VanillaDataComponentTooltips.lambda$collectVanillaAppenders$1`, `@WrapOperation`, `require = 1`).
   - Removed nonexistent `refmap` reference from `apothic_spawners.mixins.json`; `compatibilityLevel = "JAVA_25"`.
6. **Metadata, AT, & Datapack Packaging:**
   - Added missing `[[accessTransformers]] file = "META-INF/accesstransformer.cfg"` in `META-INF/neoforge.mods.toml` and aligned ranges (`minecraft [26.4,26.5)`, `neoforge [26.4.0,)`, `placebo [10.0.1,)`).
   - Fixed `data/apothic_spawners/loot_table/gameplay/unstable_spawner.json` uniform rolls `48.0`/`64.0` -> integer `48`/`64` for MC 26.4 `ints.UniformGenerator`.
   - Fixed upstream `assets/apothic_spawners/lang/ko_kr` -> `ko_kr.json` (valid Korean JSON).
   - Stripped unused `.cache/*` datagen artifacts and empty `META-INF/coremods.json`.

## Verification

- `verify_patched_jar.py` (strict): **PASS** (`43` classes, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`).
- `javap -v -p`: **43/43 PASS** (`0` Mixin `<init>` `putfield`, `0` `net/minecraft/client/*` refs in common/server classes).
- Temurin 25 `java -Xverify:all -XX:AOTMode=off` against MC 26.4 / NeoForge `26.4.0.32-beta` + `Placebo-Suite-26.4.jar` + `JEI-Suite-26.4.jar` + `Jade-mc26.4-NeoForge-26.4.1.jar`:
  - **43/43** full classlink & member signature resolution PASS (`314` methods, `42` ctors, `103` fields, `0` errors).
  - **38/38** dedicated-server isolation PASS (`net.minecraft.client.*` explicitly blocked).
  - **1,339/1,339** bytecode constant-pool field/method/interface refs resolved (`0` broken).
  - **15/15** AccessTransformer targets and **4/4** Mixin target methods verified on MC 26.4 / NeoForge `26.4.0.32-beta`.
  - Live runtime & codec checks PASS: `ASEvents.<clinit>` (`LivingEntity#dropFromLootTable` MethodHandle), `ASConfig.ConfigPayload` roundtrip, `16/16` `SpawnerStats`, `32/32` recipe `stat_changes` decoded via `StatModifier.CODEC`, `8/8` advancement `MinMaxBounds.Ints`, `7/7` lang JSONs, integer rolls on `unstable_spawner.json`.
- Dry-run `merge_mod_jars.py --strict-collisions` atop `Placebo-Suite-26.4.jar`: **PASS** (`4` mods: `apothic_spawners`, `fastfurnace`, `fastsuite`, `placebo`; `0` split packages, `0` class/resource collisions, `0` warnings, `31` AT rules; fused output PASS on `verify_patched_jar.py`).
