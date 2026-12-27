# `spartan_weaponry_unofficial-1.0.9-26.4` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `spartan_weaponry_unofficial-1.0.9-26.4`
- **Version**: `26.4`
- **JAR**: `spartan_weaponry_unofficial-1.0.9-26.4.jar` (`3500642` B, SHA-256 `93772579F1E46938E5FD155D7C4EE036A4FD563ABD68169ACFE09C86256546DA`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# spartan-weaponry-unofficial (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Slug:** `spartan-weaponry-unofficial`
- **Upstream repository:** `https://github.com/Mai-xiyu/SpartanWeaponry-NeoForge`
- **Branch / commit:** `26.1` @ `99fff04b` (`Prepare 1.0.9 release for Minecraft 26.1.2`)
- **Official 26.4 release:** None (Modrinth latest is `26.1.2-1.0.9`).
- **License:** `Apache-2.0` (verified from upstream `LICENSE`; `neoforge.mods.toml` lists `Apache License v2.0`).
- **Mod id / version:** `spartan_weaponry_unofficial` / `1.0.9`
- **Target:** Minecraft `26.4` (`[26.4,26.5)`), NeoForge `26.4.0.32-beta` (`[26.4,)`), ModDevGradle `2.0.150`, Java `25`, Vulkan-native (0 OpenGL / GLFW / `GlStateManager` / Fabric API references).
- **Dependencies:**
  - Required: `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`
  - Optional: `spartanshieldsunofficial` `[1.0.0,)`, `curios` `[15.0.0,)` (compiled against `18.0.0-beta.2+26.4`), `jei` `[29.54.0,)` (compiled against `32.4.0.8`), `shouldersurfing` `[26.4-5.4.0,)` (compiled against `26.4-5.4.0+neoforge`)
- **Built jar:** `spartan_weaponry_unofficial-1.0.9-26.4.jar` (`3500618` bytes, SHA-256 `4bb0a9d7424a628d04afd3f791e97efb7dc40924a3397b57a5ea0db014c02bb6`)
- **Patch:** `changes.patch.txt` (`101` files changed, `+931/-1219`, `426553` bytes, UTF-8 no BOM, LF, `git apply --reverse --check` exit `0`).

## Changes

- **Build & metadata:** Upgraded ModDevGradle `2.0.141` -> `2.0.150`, Minecraft `26.1.2` -> `26.4`, NeoForge `26.1.2.122` -> `26.4.0.32-beta`, `neoforge.mods.toml` ranges to `type="required"` with `[26.4,26.5)` / `[26.4,)`, `jei` `32.4.0.8`, `curios` `18.0.0-beta.2+26.4`, `shouldersurfing` `26.4-5.4.0+neoforge`, `pack.mcmeta` `pack_format: 104, min_format: 104, max_format: 129`.
- **Vulkan / input / GUI migration:**
  - Replaced `org.lwjgl.glfw.GLFW` in `KeyBinds` and `ClientEventHandler` with `InputConstants` (`Type.KEYBOARD`, `KEY_I`, `PRESS`); updated `InputHelper.isShiftDown` for `InputConstants.isKeyDown(int)`.
  - Migrated HUD/GUI classes from `RenderPipelines` / `RegisterGuiLayersEvent` / `RenderGuiLayerEvent` / `GuiLayer` / `VanillaGuiLayers` to `GuiPipeline` / `RegisterHudLayersEvent` / `RenderHudLayerEvent` / `HudLayer` / `VanillaHudLayers`; added 1-arg `HudLayer` overloads; migrated `mc.screen` -> `mc.gui.screen()`, `mc.options.hideGui` -> `mc.gui.hud.isHidden()`, `ToggleImageButton`, `QuiverBaseScreen`, `ClientOilCoatingTooltip`.
  - Migrated client registrations (`EntityRenderers`, `BlockEntityRenderers`, `MenuScreens`, `ParticleProviders`, `ItemTintSource`, `RangeSelectItemModelProperty`) to `DependentDeferredRegister` and `ClientRegistries`.
  - Migrated `PoseStack.mulPose(Quaternionf)` -> `rotate(...)`, `submitModel` overload, and `CurioRenderer` crouching transform (removed Curios 18 helpers `translateIfSneaking` / `rotateIfSneaking`).
- **Gameplay & NeoForge 26.4 APIs:**
  - Replaced removed `net.neoforged.neoforge.items` (`IItemHandler`, `ItemStackHandler`, `SlotItemHandler`) with standalone `IQuiverItemHandler` / `QuiverItemStackHandler` (preserving NBT `"Items"`/`"Size"` schema) and `SlotFiltered` backed by `Slot.Section.CONTAINER`. Added `Slot.Section` to `QuiverBaseMenu`.
  - Replaced removed `IBrewingRecipe` / `RegisterBrewingRecipesEvent` with `PotionBrewEvent.Pre` handler in `ModOilRecipes` plus `BrewingStandBlockEntityMixin` (`isBrewable` / `canPlaceItem`) so weapon oil brewing stays functional.
  - Migrated custom registries (`WeaponTraits`, `OilEffects`) from `makeRegistry` to `NewRegistryEvent` + `RegistryBuilder`.
  - Migrated `ModConfig.Type.COMMON` -> `ModConfig.Type.LOCAL`; `ModCommands` from removed `ArgumentTypeInfos`/`SingletonArgumentInfo` to `IdentifierArgument` with custom suggestion providers; `OilParser`/`PotionParser` off removed `SharedSuggestionProvider.suggestResource`.
  - Updated `QuiverArrowItem`/`QuiverBoltItem` to `IMenuProviderExtension#writeClientSideData` + `openMenu(MenuProvider)`; `IItemExtension#damageItem` `Consumer<ItemStack>`; `LivingEntity.swing(..., SwingAnimation.DEFAULT, true)`; `LivingEntity.knockback(..., source, damage)`; `Entity.setInvulnerableTime`; `Entity == other`; `EntityTypes.*`; `BlockSoundSet` / `state.getSounds(level)`; `PushReaction.POPPED`; `Inventory.placeItemBackInInventory(..., Prediction.PREDICTED)`; `EventHooks.onArrowLoose` 4-arg; `ItemAbilities.AXE_DIG` + `SWORD_SWEEP`; `PotionOilEffect` instantaneous spelling; `ModCreativeTabs` `.key()`; `ClientEventHandler` `URI.create(...)` and `!FMLEnvironment.isProduction()`; `WeaponTrait` `Language.getInstance().has(...)`; `SpartanGameTests` `!problems.hasAnyProblems()`.
  - Migrated `LootModifier` / `DecapitateLootModifier` / `ConfigLootCondition` / `WeaponTradeFunction` / `VillagerTrades` / `CommonEventHandler` loot pool injection, `BrewOilTrigger`, and all `data/*` + `DataGenEventHandler` classes (`GatherDataRegistryEntriesEvent`, `SingleRegistryBootstrap`, `TagsProvider`, `LootTableSubProvider.Context`, `floats`/`ints.UniformGenerator`, `ModItemTagsProvider` `ResourceKey`).
  - Replaced `net.minecraft.util.Mth.clamp` with `Math.clamp` and updated `advancements.criterion` imports to `advancements.predicates`/`advancements.triggers`.
- **JSON strictness:** Stripped `//` comments from 7 `assets/spartan_weaponry_unofficial/lang/*.json` files (`en_us`, `es_es`, `es_mx`, `fr_fr`, `pt_br`, `ru_ru`, `zh_cn`) so every JSON in the JAR parses strictly.
- **Mixin audit:** Verified all 13 mixin targets (`AbstractArrow`, `AbstractSkeleton`, `LivingEntity`, `Zombie`, `Piglin`, `PiglinBrute`, `WitherSkeleton`, `BrewingStandBlockEntity`, `Player#createAttackSource`, `AbstractArrow#onHitEntity` `damageSources().arrow`) against patched MC 26.4 bytecode via `javap`.

## Removed or degraded

- No core gameplay features removed or gutted.
- `WeaponArchetype.BATTLEAXE` uses `Set.of(ItemAbilities.AXE_DIG, ItemAbilities.SWORD_SWEEP)` because `ItemAbilities.DEFAULT_AXE_ACTIONS` was removed in NeoForge 26.4.
- `ModOilRecipes.onPotionBrewPre` handles oil brewing via `PotionBrewEvent.Pre` + `BrewingStandBlockEntityMixin`; ingredient remainders are not separately handled (none of the built-in oil ingredients have remainders).
- Legacy `src/main/resources/data/spartan_weaponry_unofficial/recipes/compat/` 1.20.1 files (already unused on 26.1.2) are left untouched; all 4,741 generated 26.x data/client JSONs in `src/generated/` remain intact (`recipe/`, `loot_table/`, `advancement/`, `damage_type/`, `villager_trade/`, `tags/`, `items/`).
- `ItemProperties` overrides were already replaced upstream by data-driven item models in 26.1.2.

## Build and checks

Built with `gradlew.bat jar --no-daemon` via `gradle_gate.py` (`BUILD SUCCESSFUL`, 1 `[removal]` deprecation warning on `Advancement.Builder#parent(Identifier)` in `ConditionalShapelessRecipeBuilder`).

`check_jar.py`:
```
mod spartan_weaponry_unofficial 1.0.9 | license Apache License v2.0
  dep neoforge required [26.4,)
  dep minecraft required [26.4,26.5)
  dep spartanshieldsunofficial optional [1.0.0,)
  dep curios optional [15.0.0,)
  dep jei optional [29.54.0,)
  dep shouldersurfing optional [26.4-5.4.0,)
325 classes, max major 69, 5941 entries
OK
```

Not tested in game.

- **Round 5 fixes:**
  - Dropped legacy unused 1.20.1 `data/spartan_weaponry_unofficial/recipes/compat/` plural folder from packaged JAR (15 zip entries).
  - Migrated all 504 `data/spartan_weaponry_unofficial/advancement/recipes/**/*.json` criteria from `"recipe"` to `"recipes": [...]` (MC 26.4).
  - Migrated all 13 loot tables under `data/spartan_weaponry_unofficial/loot_table/` to MC 26.4 schema (integer `rolls`/`min`/`max`, `modifier`/`type` replacing `functions`/`function`).
- `verify_jar.py --skip-links`: `[PASS] 325 classes, max_major=69, errors=0, warnings=0`. Static: `bad_png=0 non_mod4=1 [mob_effect/ender_disruption.png 18x18 vanilla effect icon] oob_uv=0 gl_hits=0 bad_json=0 loot_bad=0 adv_old_recipe=0`.
