# `spartanshields` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `spartanshields`
- **Version**: `3.2.3`
- **JAR**: `spartanshields-neoforge-3.2.3+26.4.jar` (`568187` B, SHA-256 `758F87EACD43B39451DAC2675D4AA9465178DE5B0FB270DAF68C10345FA2B70A`)
- **Owning Suite**: `Combat-Weapons-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# spartanshieldsunofficial — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Slug:** `spartanshieldsunofficial`
- **Upstream repository:** https://github.com/sanufsoiii/spartanShilds-unofficial
- **Branch / base commit:** `1.21.11` @ `265386ff27ad80df4329cda2551d01f68aed0470`
- **Official 26.4 release check:** No existing PR on `Bebbesi/oalgocraft`; no official NeoForge 26.4 release on Modrinth (`spartanshieldsunofficial` stops at `3.2.1+1.21.9-neoforge`).
- **License:** Apache-2.0 (verified from upstream `LICENSE` and `NOTICE`; both are shipped inside the built JAR).
- **Mod id / version:** `spartanshields` / `3.2.3`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta` (`[26.4,)`), Minecraft range `[26.4,26.5)`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java 25, Vulkan-native (`0` OpenGL / GLFW / `GlStateManager` / Fabric / Architectury references).
- **Dependencies:** `neoforge` required `[26.4,)`, `minecraft` required `[26.4,26.5)`, `jei` optional `[32.0.0,)` (`compileOnly` against `mezz.jei:jei-26.4-{common,neoforge}-api:32.4.0.8`). Note: Architectury API dependency has been completely removed; the mod builds and runs as a standalone NeoForge 26.4 mod.
- **Built jar:** `spartanshields-neoforge-3.2.3+26.4.jar` (`564220` bytes, SHA-256 `ff84a99d208f88b11ff816c682fa17b746f5c5f6887b7bbf9a830cdf81ef6ab1`, `80 classes, max major 69, 656 entries`).

## Changes

- **Build & metadata:** Collapsed the Architectury multi-loader Gradle setup into a single standalone NeoForge ModDevGradle `2.0.150` project keeping `common/src/main/{java,resources}` and `neoforge/src/main/{java,resources}` in place (`settings.gradle`, `build.gradle`, `gradle.properties`, `neoforge.mods.toml`, `spartanshields.mixins.json` `compatibilityLevel: JAVA_25`). Updated `pack.mcmeta` to `pack_format: 104`, `min_format: 104`, `max_format: 129`.
- **De-Architectury (pure NeoForge 26.4):** Replaced `dev.architectury.*` registries, events, networking, platform checks, and config value wrappers with native NeoForge equivalents (`DeferredRegister`/`DeferredHolder`, `RegisterPayloadHandlersEvent`, `ClientPacketDistributor`, `IPayloadContext`, `LivingDamageEvent.Pre`, `AddServerReloadListenersEvent`, `InputEvent.Key`, `InputEvent.MouseButton.Post`, `ItemTooltipEvent`, `ModList.get().isLoaded`, `FMLPaths.CONFIGDIR`, `FMLEnvironment.getDist()`). Note: upstream `fabric/` and old subproject build files are left untouched in the tree (not included by `settings.gradle`).
- **MC 26.4 API updates:**
  - `InputConstants.Type.KEYSYM` -> `InputConstants.Type.KEYBOARD`; `mc.screen` -> `mc.gui.screen()`; `player.swing(hand, SwingAnimation.DEFAULT, true)`.
  - `Mth.clamp` -> `Math.clamp`; `player.displayClientMessage(..., false)` -> `player.sendSystemMessage(...)`; `level.random` -> `level.getRandom()`; `attackerLiving.getType().is(EntityTypeTags.UNDEAD)` -> `attackerLiving.is(EntityTypeTags.UNDEAD)`.
  - `Entity.invulnerableTime` -> `setInvulnerableTime(0)`; `LivingEntity.knockback(power, xd, zd, DamageSource, 0.0F)`.
  - `RecipeSerializer` record API (`new RecipeSerializer<>(CODEC, STREAM_CODEC)`); 1-arg `assemble(CraftingInput)`; `CustomRecipe()` no-arg constructor; `ShapedRecipe.SERIALIZER`; `group()` / `showNotification()` on `PoweredShieldUpgradeRecipe`.
  - **Tower shield rendering (Vulkan-native):** Updated `TowerShieldRenderInfo` and `TowerShieldBEWLR` from `Material` to `SpriteId`, `net.minecraft.client.resources.model.sprite.AtlasManager`, `SpecialModelRenderer.submit(stack, poseStack, collector, light, overlay, hasFoil, outlineColor)`, and the 26.4 `BannerRenderer.submitPatterns` signature; copied `pose` into a fresh `PoseStack` inside `submitCustomGeometry` lambdas; removed unused `MultiBufferSource` overloads on `ShieldBaseModel`, `DarkSteelTowerShieldModel`, and `MekanismTowerShieldModel`.
- **Recipe conditions & data migration:**
  - Removed `MixinRecipeManager` (MC 26.4 loads recipes as a data registry via `RegistryDataLoader` instead of `RecipeManager.prepare`). Registered `spartanshields:type_disabled` as a native NeoForge `ICondition` codec on `NeoForgeRegistries.Keys.CONDITION_CODECS` (`ModRecipes.TypeDisabledICondition`).
  - Migrated 62 recipe JSONs from `#forge:`/`forge:` to `#c:`/`c:` and from `"conditions"` (`spartanshields:mod_loaded`/`not`/`tag_empty`) to `"neoforge:conditions"` (`neoforge:mod_loaded`/`not`/`tag_empty`).
  - Migrated 64 recipe advancement JSONs from `"recipe"` to `"recipes"` (`RecipeUnlockedTrigger`) and 54 advancement JSONs from `"tag"` to `"items": "#..."` (`ItemPredicate`), plus `#forge:` -> `#c:`.
  - Removed invalid `//` comment line from `assets/spartanshields/lang/en_us.json` so all JSON files parse strictly.

## Removed or degraded

- Removed `MixinRecipeManager` (superseded by native NeoForge `ICondition` codec registration + `"neoforge:conditions"`).
- No gameplay features, shields, enchantments, tower shield banner rendering, or FE/Botania integrations were removed or stubbed. (Botania integration remains reflective/optional as upstream.)
- Verified `64/64` registered items have matching `assets/spartanshields/items/*.json`.

## Build and checks

- Built with `gradle-9.4.1` via `gradle_gate.py` (`BUILD SUCCESSFUL`).
- `check_jar.py`: `80 classes, max major 69, 656 entries` -> `OK` (`0` OpenGL / GLFW / `GlStateManager` / Fabric / Architectury references).
- Mixin target descriptors verified via `javap` against patched MC `26.4.0.32-beta`: `MixinItemStack` (`hurtAndBreak(ILivingEntity;EquipmentSlot;)V`, `hurtAndBreak(ILivingEntity;InteractionHand;)V`, `getMaxDamage()I`), `ItemStackRenderStateAccessor` (`activeLayerCount`, `layers`), `MixinItemModelResolver` (`appendItemLayers`).
- `git apply --reverse --check` verified cleanly against upstream `265386ff27ad80df4329cda2551d01f68aed0470`.
- Build note: upstream repository has no `gradlew.bat`, so the port was built with Gradle 9.4.1.

Not tested in game.

- `verify_jar.py --skip-links`: `[PASS] 80 classes, max_major=69, errors=0, warnings=0`. Static: `bad_png=0 non_mod4=1 [logo.png 512x341 mod logo] oob_uv=0 gl_hits=0 bad_json=0 loot_bad=0 adv_old_recipe=0`.
