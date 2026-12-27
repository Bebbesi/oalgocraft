# `refurbished_furniture` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `refurbished_furniture`
- **Version**: `1.0.27`
- **JAR**: `refurbished_furniture-neoforge-1.0.27+26.4.jar` (`6293071` B, SHA-256 `B197158BFCEDC7A8DCAA0CBC77B8948120AED2F8A64573401921D0C56F56376E`)
- **Owning Suite**: `RefurbishedFurniture-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# MrCrayfish's Furniture Mod: Refurbished (`refurbished_furniture`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream:** `https://github.com/MrCrayfish/MrCrayfishFurnitureMod-Refurbished` branch `26.4.1` @ `1585717` (`1.0.27`)
- **License:** MIT
- **Build Target:** Minecraft `26.4` (`[26.4,26.5)`), NeoForge `26.4.0.32-beta` (`[26.4,)`), FML `13` (`[13,)`), Java `25` (`--release 25`, bytecode major `69`), local `framework-neoforge-0.14.6+26.4.jar`, JEI `32.4.0.8` (optional `[32.4.0,)`)
- **Output JAR:** `out/jars_r4/refurbished_furniture-neoforge-1.0.27+26.4.jar` (`4,314,859` B, `590` classes, `max_major=69`, SHA-256 `2EFCF91634C68B594ECF8801BD20765D91BCB91F9359290D2BA26EFD4E6CBB07`)
- **Verification:** `verify_jar.py --skip-links`: `PASS (590 classes, max_major=69, errors=0, warnings=0)`; `0` OpenGL/GLFW/`GlStateManager` refs; `bad_png=0, non_mod4=0, bad_mcmeta=0, oob_uv=0`.

## Summary of Changes

1. `gradle.properties`: retargeted `minecraft_version=26.4`, `neo_form_version=26.4-1`, `neoforge_version=26.4.0.32-beta`, `neoforge_version_range=[26.4,)`, `neoforge_loader_version_range=[13,)`, `jei_minecraft_version=26.4`, `jei_version=32.4.0.8`.
2. `settings.gradle`: commented out `fabric` subproject for NeoForge-only build.
3. `buildSrc/src/main/groovy/multiloader-common.gradle`: added `mavenLocal()` to consume our locally built `framework-common`/`framework-neoforge` `0.14.6+26.4`, disabled unauthenticated GitHub Packages repo, and added `required { System.getenv("SIGNING_KEY") != null }` to `signing {}`.
4. `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: updated Minecraft range to `[${minecraft_version},26.5)` and optional JEI range to `[32.4.0,)` matching live `JEI-Suite-26.4.jar` (`32.4.0.8`).
5. `common/src/main/resources/refurbished_furniture.common.mixins.json` & `neoforge/src/main/resources/refurbished_furniture.neoforge.mixins.json`: bumped `compatibilityLevel` to `JAVA_25` and removed missing `refmap` key.
6. `common/src/main/resources/pack.mcmeta`: bumped to `pack_format=104`, `min_format=[104,0]`, `max_format=[104,0]`.
