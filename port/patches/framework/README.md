# `framework` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `framework`
- **Version**: `0.14.6`
- **JAR**: `framework-neoforge-0.14.6+26.4.jar` (`482547` B, SHA-256 `AFD44C66EF1CA7EAC85597C23F9346EBF9DE2A827E58188778545579D43FF881`)
- **Owning Suite**: `RefurbishedFurniture-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Framework (`framework`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream:** `https://github.com/MrCrayfish/Framework` branch `multiloader/26.4.1` @ `fcf57e1` (`0.14.6`)
- **Aligned with:** `Bebbesi/oalgocraft` PR `#1048` (`port/patches/framework/`)
- **License:** LGPLv2.1
- **Build Target:** Minecraft `26.4` (`[26.4,26.5)`), NeoForge `26.4.0.32-beta` (`[26.4,)`), FML `13` (`[13,)`), Java `25` (`--release 25`, bytecode major `69`)
- **Output JAR:** `out/jars_r4/framework-neoforge-0.14.6+26.4.jar` (`482,547` B, `281` classes, `max_major=69`, SHA-256 `AFD44C66EF1CA7EAC85597C23F9346EBF9DE2A827E58188778545579D43FF881`)
- **Verification:** `verify_jar.py --skip-links`: `PASS (281 classes, max_major=69, errors=0, warnings=0)`; `0` OpenGL/GLFW/`GlStateManager` refs.

## Summary of Changes

1. `gradle.properties`: retargeted `minecraft_version=26.4`, `neo_form_version=26.4-1`, `neoforge_version=26.4.0.32-beta`, `neoforge_version_range=[26.4,)`, `neoforge_loader_version_range=[13,)`.
2. `settings.gradle`: commented out `fabric` subproject for NeoForge-only build.
3. `buildSrc/src/main/groovy/multiloader-common.gradle`: added `required { System.getenv("SIGNING_KEY") != null }` to `signing {}` so unsigned local builds succeed cleanly.
4. `neoforge/src/main/java/com/mrcrayfish/framework/platform/NeoForgeRegistrationHelper.java`: replaced `new MenuType<>((ExtendedMenuSupplier<T>) ..., FeatureFlags.DEFAULT_FLAGS)` with `IMenuTypeExtension.create(...)` per PR `#1048` / NeoForge `26.4.0.32-beta`.
5. `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: changed NeoForge dep to `${neoforge_version_range}` (`[26.4,)`) and MC dep to `[${minecraft_version},26.5)`.
6. `common/src/main/resources/framework.common.mixins.json`: bumped `compatibilityLevel` to `JAVA_25` and removed missing `refmap` key.
7. `common/src/main/resources/pack.mcmeta`: bumped to `pack_format=104`, `min_format=[104,0]`, `max_format=[104,0]`.
