# caelus (Caelus API) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `TheIllusiveC4/Caelus` (`1.21.4` @ `2486919`, license: `LGPL-3.0-or-later`)
- **Artifact:** `caelus-neoforge-8.0.1+26.4.jar` (`com.illusivesoulworks.caelus:caelus-neoforge:8.0.1+26.4`)
- **Verification:** `testzip()==None`, 14 classes, max class major `69` (Java 25), `0` GL/GLFW/`GlStateManager` refs
- **Patch diff:** `changes.patch.txt`

## Summary of 26.4 Changes
- **Build & Toolchain:**
  - Migrated `neoforge/build.gradle` from `net.neoforged.gradle.userdev` to `net.neoforged.moddev:2.0.150` targeting NeoForge `26.4.0.32-beta`, Minecraft `26.4`, and Java `25`.
  - Updated `gradle-wrapper.properties` to Gradle `9.2.0` and `foojay-resolver-convention` to `1.0.0`; updated `gradle.properties` (`version=8.0.1+26.4`, `minecraft_version_range=[26.4, 26.5)`, `neoforge_version_range=[26.4,)`).
- **26.4 API & Mixin Updates:**
  - Replaced `ResourceLocation` with `Identifier` in `CaelusApiImpl` and `CPacketFlight`, and `net.minecraft.Util` with `net.minecraft.util.Util` in `MixinHooks` and `MixinLivingEntity`.
  - Updated `RenderCapeEvent`, `ClientMixinHooks`, and `MixinCapeLayer` from `PlayerRenderState` / `MultiBufferSource` / `CapeLayer.render(...)` to `AvatarRenderState` / `SubmitNodeCollector` / `CapeLayer.submit(...)`.
  - Updated `GlidingDamageEvent` and `MixinHooks` from `Consumer<Item>` to `Consumer<ItemStack>` for `ItemStack.hurtAndBreak(...)` (keeping `addGliderLegacy` for `Consumer<Item>` compatibility).
  - Updated `MixinLivingEntity` to target `canGlide(Z)Z` at `LivingEntity.getAttributeValue(Holder)` and updated `caelus.mixins.json` `compatibilityLevel` to `JAVA_25`.
