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
- **Built jar:** `spartan_weaponry_unofficial-1.0.9-26.4.jar` (`3502563` bytes, SHA-256 `0E913FAB093EFB6C03FCF7D5BB9E477FF6054C0B4D1EE8F89F8E394D166B5842`)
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
