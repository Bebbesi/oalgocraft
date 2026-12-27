# `tacz_eo` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `tacz_eo`
- **Version**: `1.5.1+26.4`
- **JAR**: `tacz_eo-1.5.1+26.4-neoforge-26.4.jar` (`141549` B, SHA-256 `3709CEEF6EA745339C539D4816E8D0ADDD302F2F1B9ABB46EC8E763C34B8226D`)
- **Owning Suite**: `TaCZ-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# tacz_eo (TaCZ Enchantments Overhaul) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Slug**: `tacz_eo`
- **Upstream repository**: https://github.com/Bawnorton/TaCZEnchantmentsOverhaul
- **Branch / commit**: `main` @ `c2b13e8` (`1.5.1`)
- **License**: MIT (declared on Modrinth `taczeo` and in upstream `stonecutter.properties.toml`). **Note**: The upstream GitHub repository has **no `LICENSE` file**; this is a license metadata note only.
- **Mod id / version**: `tacz_eo` / `1.5.1+26.4`
- **Dependencies**:
  - `neoforge` required `[26.4,)`
  - `minecraft` required `[26.4,26.5)`
  - `yet_another_config_lib_v3` required `[3.9.12,)` (MC 26.4 pack provides `3.9.12+26.4-neoforge` inside `SharedLibs-Suite-26.4.jar`)
  - `tacz` required `[1.2.0,)` (MC 26.4 pack provides `tacz-neoforge-26.4-1.2.0-hotfix2.jar`)
  - Build resolves compile-only pack dependency jars via `-PpackModsDir=<path>` or `OALGO_MODS_DIR` (no hardcoded local paths).
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25`, Vulkan native (0 OpenGL/GLFW/`GlStateManager`/Fabric API references).
- **Built jar**: `tacz_eo-1.5.1+26.4-neoforge-26.4.jar` (`141874` bytes, SHA-256 `8a4ba28ab550bc39bc0b569acb7627291cb9761280cd5f8962bb152a320f5f9d`, `35 classes, max major 69, 80 entries`).

## Changes

- **Build collapse (Stonecutter -> plain NeoForge MDG 2.0.150)**:
  - Replaced `stonecutter.gradle.kts`, `stonecutter.properties.toml`, `build.forge.gradle.kts`, `build.neoforge.gradle.kts`, and `settings.gradle.kts` with plain `build.gradle`, `settings.gradle`, and `gradle.properties` targeting MC `26.4` / NeoForge `26.4.0.32-beta` / Java `25`.
  - Updated Gradle wrapper properties to `9.9.4` (no changes to `gradle-wrapper.jar`).
  - Removed all `v1_20_1` packages, Forge `META-INF/mods.toml`, and `//?` Stonecutter directives (keeping the `neoforge` / `>=1.21.1` code paths).
  - Removed `fletching-table` plugin usage and listed all 9 common mixins (`tacz_eo.mixin.json`) and 9 client mixins (`tacz_eo.client.mixin.json`) explicitly with `compatibilityLevel: "JAVA_25"` and no `refmap`.
  - Removed unused `TACZEOMixinConfigPlugin` / `@IfModLoaded` / `Compat` / `ModQuery` after removing all optional compat mixins.
  - Updated `META-INF/neoforge.mods.toml` dependency ranges (`neoforge [26.4,)`, `minecraft [26.4,26.5)`, `yet_another_config_lib_v3 [3.9.12,)`, `tacz [1.2.0,)`).
  - Updated `pack.mcmeta` to `min_format: 104`, `max_format: 129` (covering MC 26.4 resource format `104.0` and data format `129.0`).
  - Moved the 7 pre-generated enchantment JSONs from `versions/1.21.1-neoforge/src/generated/resources/data/tacz_eo/enchantment/` to `src/main/resources/data/tacz_eo/enchantment/` and removed unused `TACZEODataGen.java`.
- **MC 26.4 / NeoForge 26.4 API migration**:
  - `ResourceLocation` -> `Identifier` (including Mixin descriptors in `ArmorIgnoreMixin` and `PiercingMixin`, and a custom `IdentifierSerializer` Gson type adapter in `TACZEOConfig` replacing `ResourceLocation.Serializer`).
  - `net.minecraft.Util` -> `net.minecraft.util.Util`; `ResourceKey.location()` -> `ResourceKey.identifier()`; `ModItems.MODERN_KINETIC_GUN.getKey()` -> `.key()`.
  - `Item.isEnchantable` / `IItemExtension.getEnchantmentValue` removed in 26.4: removed `ItemMixin` and replaced enchantability override in `AbstractGunItemMixin` with a `ModifyDefaultComponentsEvent` listener in `TACZEOWrapper` adding `DataComponents.ENCHANTABLE = new Enchantable(15)` to `ModItems.MODERN_KINETIC_GUN`. Kept `AbstractGunItemMixin.supportsEnchantment` (calling `super.supportsEnchantment`).
  - `ConditionalEffect.codec(EnchantmentValueEffect.CODEC)` updated to 1-arg 26.4 signature in `TACZEOEffectComponents`.
  - `ConditionalEffect.requirements()` now returns `Optional<Holder<LootItemCondition>>`; unwrapped via `.map(Holder::value)` in `ClientGunTooltipMixin` and `HeadShotModifierMixin`.
  - `HeadshotCondition` migrated from `LootItemConditionType` to `MapCodec<? extends LootItemCondition>` registered directly in `Registries.LOOT_CONDITION_TYPE`, using `context.getOptional(...)`, implementing `constantValue(...)` (returning `null` for runtime-dynamic headshot state) and `validate(...)`.
  - Migrated `data/tacz_eo/enchantment/bullseye.json` requirement dispatch key from `"condition": "tacz_eo:headshot"` to `"type": "tacz_eo:headshot"` per MC 26.4 `LootItemCondition.DIRECT_CODEC`.
  - `ItemStackMixin` updated to 5-argument `ItemStack.addToTooltip(..., TooltipDisplay, ...)` descriptor.
  - `GunTooltipLayout`: updated `FormattedText.getString(Integer.MAX_VALUE)` and `ClientTooltipComponent.getHeight(Font)`.
  - `TACZEOConfigScreenHandler`: `registryAccess.lookup(Registries.ENCHANTMENT)` typed as `Optional<Registry<Enchantment>>` and safe `getOrDefault(enchantmentId, List.of())` lookup for blacklist entries.
  - Added null/empty guards on `getOwner()` and `getWeaponItem()` in `EntityKineticBulletMixin` and `TargetBlockMixin`, and preserved `original.call(...)` on non-`ServerLevel` / empty weapon paths in `EntityKineticBulletMixin`.
  - Preserved all 7 core enchantments (`bullseye`, `deep_impact`, `firepower`, `precision`, `punch_through`, `capacity`, `bullet_retention`), refit property diagrams, gun tooltip layout, enchantment allowlist/blacklist, and YACL config screen.

## Deferred or Removed

- **Gun enchantment glint visual rendering (deferred)**: Removed `GunGlintRenderer`, `GunEnchantmentRendering`, `RenderTypeMixin`, `MeshBatchRendererMixin`, `BedrockModelMixin`, `DisplayGunMeshGroupMixin`, `ExternalGunItemVboRendererMixin`, and `GunItemRendererWrapperMixin`. Upstream relied on removed GL-era APIs (`RegisterShadersEvent`, `ShaderInstance`, `VertexBuffer`, `RenderSystem.setShader`), while TaCZ 26.4 renders guns via `SubmitNodeMultiBufferSource` / `RenderTypes.entityCutout` / `TaczRenderTypes.stencilGunBody` and MC 26.4 `RenderTypes` provides no `entityCutoutGlint` / `entityTranslucentGlint` matching `DefaultVertexFormat.ENTITY`. The `show_gun_enchantment_glint` config key is retained for schema compatibility and noted as deferred in its description and `en_us.json`. All enchantment mechanics, stats, tooltips, and anvil/table enchanting remain intact.
- **Deferred optional integrations** (not present in MC 26.4 pack):
  - `jacaranda` (`GlintsAccessor`, `ItemHookMixin`, `SpecialHookMixin`, `SpecialHookWrittenMixin`, `JacarandaCompat`, `JacarandaGunRenderer`)
  - `apotheosis` / `apotheosis_modern_ragnarok` / `apothic_enchanting` (`AdventureModuleClientMixin`, `ApotheosisModernRagnarokCompat`, `ApothicEnchantingCompat`)
  - `tacz_tweaks` (`BulletInteractionManagerMixin`)
  - `tacz_durability` (compileOnly upstream, no source mixins)
  - `gundb` (`ModernKineticGunItemMixinSquared` via MixinSquared; dropped since MixinSquared 26.4 / gundb compat is deferred)
  - `shotsfired` (1.20.1-only upstream mixin)
- **Datagen class**: Removed unused `TACZEODataGen.java`; the 7 enchantment JSONs are shipped directly in `src/main/resources/data/tacz_eo/enchantment/`.

## Build and Checks

- Build command: `python <tools>/gradle_gate.py -- .\gradlew.bat build --no-daemon -PpackModsDir=<mods_dir>` -> `BUILD SUCCESSFUL` (0 errors).
- `check_jar.py`:
  ```
  mod tacz_eo 1.5.1+26.4 | license MIT
    dep neoforge required [26.4,)
    dep minecraft required [26.4,26.5)
    dep yet_another_config_lib_v3 required [3.9.12,)
    dep tacz required [1.2.0,)
  35 classes, max major 69, 80 entries
  OK
  ```
- Static bytecode audit (`javap`): All 18 remaining mixin targets (9 common + 9 client), descriptors, fields, and invoked methods verified against `tacz-neoforge-26.4-1.2.0-hotfix2.jar`, patched MC `26.4`, and NeoForge `26.4.0.32-beta` universal jar.
- Patch verification: `git diff c2b13e8` saved to `changes.patch.txt` (UTF-8 no BOM, LF, no binaries, no local paths); `git apply --reverse --check` succeeded.

Not tested in game.
