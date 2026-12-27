# `spartantoolkit` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `spartantoolkit`
- **Version**: `26.4-1.6.1-unofficial`
- **JAR**: `spartantoolkit-26.4-1.6.1-unofficial.jar` (`81677` B, SHA-256 `4A2B8E1576A3B37F71519508E2657D3EAF529B3A3E074BD117FF59200DA92F10`)
- **Owning Suite**: `Combat-Weapons-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Spartan Weaponry Addon Toolkit (`spartantoolkit`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Original Upstream:** `https://github.com/KreloX/SpartanToolkit` (1.6.1, Forge 1.20.1; no official MC 26.4 release on Modrinth/CurseForge)
- **Port Base Commit:** `https://github.com/AEBT8527/spartan-toolkit-neoforge-1.21.1` branch `neoforge-1.21.1` @ `8f3245a7c09b480fa06ee0dd95370ef54090dccb`
- **License:** MIT License (verified in both upstream `LICENSE.txt` and Modrinth `spartan-weaponry-addon-toolkit`)
- **Build Target:** Minecraft `26.4` (`[26.4,26.5)`), NeoForge `26.4.0.32-beta` (`[26.4,)`), FML `[5,)`, ModDevGradle `2.0.150`, Java `25`
- **Dependency:** `spartan_weaponry_unofficial` required `[1.0.9,)` (compiled against `spartan_weaponry_unofficial-1.0.9-26.4.jar` placed in `libs/`)
- **Output JAR:** `spartantoolkit-26.4-1.6.1-unofficial.jar` (`81677` bytes, SHA-256 `4a2b8e1576a3b37f71519508e2657d3eaf529b3a3e074bd117ff59200da92f10`)
- **Testing Status:** Not tested in game.

## Build & `check_jar.py` Verification

```text
mod spartantoolkit 26.4-1.6.1-unofficial | license MIT License
  dep neoforge required [26.4,)
  dep minecraft required [26.4,26.5)
  dep spartan_weaponry_unofficial required [1.0.9,)
25 classes, max major 69, 36 entries
OK
```

- Zero OpenGL, GLFW, `GlStateManager`, or Fabric API references.
- Patch verified with `git apply --reverse --check` (`exit 0`).

## Summary of Changes

1. **Build & metadata (`build.gradle`, `gradle.properties`, `neoforge.mods.toml`, `pack.mcmeta`, `spartantoolkit.mixins.json`)**
   - Bumped ModDevGradle `2.0.141` -> `2.0.150`, Java toolchain/release `21` -> `25`, MC `26.4` (`[26.4,26.5)`), NeoForge `26.4.0.32-beta` (`[26.4,)`), loader `[5,)`, version `26.4-1.6.1-unofficial`.
   - Switched `compileOnly` dependency to `fileTree(dir: 'libs', include: '*.jar')` (no hardcoded JAR name or local path).
   - Updated required `spartan_weaponry_unofficial` range from `[1.2.0,)` to `[1.0.9,)` to match the MC 26.4 port version.
   - Updated `pack.mcmeta` to `pack_format: 104`, `min_format: 104`, `max_format: 129`.
   - Updated `spartantoolkit.mixins.json` to `compatibilityLevel: JAVA_25`, removed legacy `refmap`, and removed `ExistingFileHelperMixin`.

2. **Core API & datagen migration (MC 26.4 / NeoForge 26.4)**
   - `SpartanToolkit.java`: removed duplicate `LivingIncomingDamageEvent` import.
   - `BetterWeaponTrait.java`: `InteractionResultHolder<ItemStack>` -> `InteractionResult`.
   - `SpartanMaterial.java`: `ResourceLocation` -> `Identifier`, `Tier` -> `ToolMaterial`.
   - `WeaponAttributeProvider.java`: `ResourceLocation` -> `Identifier`, removed obsolete `ExistingFileHelper`.
   - `WeaponType.java`: `ResourceLocation` -> `Identifier`; updated `poleRecipe` to `ShapedRecipeBuilder.shaped(BuiltInRegistries.ITEM, ...)` + `RecipeProviderHelper.hasItem(...)` (preserving the recursion workaround for `recipeGlaive` / `recipeQuarterstaff`).
   - `SpartanAddon.java`:
     - `ModifyDefaultComponentsEvent` updated to the 3-arg initializer `(builder, registries, item)`.
     - `DeferredRegister.create(Registries.ITEM, modid)`.
     - `advancements.triggers.{Criterion, InventoryChangeTrigger.TriggerInstance}` and `advancements.predicates.{DataComponentMatchers, ItemPredicate, MinMaxBounds}`.
     - `TagAppender<T>` (1 type parameter) using `ResourceKey` via `Holder.Reference#key()`.
     - Split `GatherDataEvent` into `GatherDataEvent.Client` (`LanguageProvider(packOutput, "en_us")`, `ModelProvider(packOutput)`), `GatherDataEvent.Server` (`ModWeaponTraitTagsProvider`, `BlockTagsProvider`, `ItemTagsProvider`, `WeaponAttributeProvider` via `event.registries()`), and `GatherDataRegistryEntriesEvent` (`RecipeProvider.asBootstrap(...)`).
     - `ResourceKey#location()` -> `ResourceKey#identifier()`.
   - Removed `ExistingFileHelperMixin.java` (`ExistingFileHelper` was removed in NeoForge 1.21.4+/26.x).

3. **Bytecode-verified Mixin updates (all 9 active mixins checked via `javap -p -c` against `spartan_weaponry_unofficial-1.0.9-26.4.jar` and MC 26.4)**
   - `I18nMixin`: retargeted from removed `I18n.exists(String)` to `ClientLanguage#has(String)` (matching `WeaponTrait.addTooltip`'s `Language.getInstance().has(...)` call).
   - `CommonEventHandlerMixin`: fixed target `Optional#isPresent()` redirect in `onLivingHurt` from `ordinal = 1` (which hit `oilHandler.getPotion().isPresent()`) to `ordinal = 2` (target's `trait.getMeleeCallback().isPresent()`).
   - `WeaponMaterialMixin`:
     - Changed `reload()` redirect from removed `Stream#filter` to `WeaponTrait#isActionTrait()Z` returning `false`.
     - Updated synthetic lambda target from `lambda$addTraitsToTooltip$1` to `lambda$addTraitsToTooltip$0` after inspecting the compiled `BootstrapMethods` table.
   - `HeavyCrossbowItemMixin`: retargeted `spawnProjectile` redirect to the 8-arg `(ItemStack, ItemStack, Level, Player, boolean, float, float, int)V` overload where `Optional#ifPresent` lives; added `remap = false` and explicit descriptor on 4-arg `appendHoverText`; updated `inventoryTick` override to `(ItemStack, ServerLevel, Entity, EquipmentSlot)`.
   - `LongbowItemMixin`: added `remap = false` and explicit descriptor on 4-arg `appendHoverText`; updated `inventoryTick` override to `(ItemStack, ServerLevel, Entity, EquipmentSlot)`.
   - `SwordBaseItemMixin`: changed superclass from removed `SwordItem` to `Item`; added explicit descriptors and `remap = false` on custom `inventoryTick`, `appendHoverText`, and `onCraftedBy` overloads.
   - `ThrowingWeaponItemMixin`: added explicit descriptors and `remap = false` on custom `inventoryTick`, `onCraftedBy`, and `getMaxChargeTicks(ItemStack, RegistryAccess)`.
   - `WeaponActionDispatcherMixin` & `WeaponTraitMixin`: all 7 dispatcher methods and `WeaponTrait#addTooltip` 4-arg descriptor verified unchanged.

## Lost / Deferred Features

None. Existing upstream deprecation warning on `WeaponTrait#isAction` in `BetterWeaponTrait.java:50` is retained intentionally to avoid recursion with `isActionTrait()`.

## Notes

- Compiled against `spartan_weaponry_unofficial-1.0.9-26.4.jar` (built via `gradle_gate.py`).
- All runtime Mixin targets were verified statically via `javap -p -c`; the mod has **not** been launched or tested in game.

- `verify_jar.py --skip-links`: `[PASS] 25 classes, max_major=69, errors=0, warnings=0`. Static: `bad_png=0 non_mod4=0 oob_uv=0 gl_hits=0 bad_json=0 loot_bad=0 adv_old_recipe=0`.
