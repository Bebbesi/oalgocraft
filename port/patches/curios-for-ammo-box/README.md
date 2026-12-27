# `curios_for_ammo_box-26.4-1.2.3` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `curios_for_ammo_box-26.4-1.2.3`
- **Version**: `26.4`
- **JAR**: `curios_for_ammo_box-26.4-1.2.3.jar` (`33990` B, SHA-256 `C9DEDBD30174823322CA1DE67E2A566470AC4A4470710B2AD123E1A6A69C132E`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# curios-for-ammo-box — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/nanaios-minecraft-mods/curios_for_ammo_box.git` (`1.21.1` @ `1ac25f4`, license: `GPL-3.0-only`)
- **Artifact:** `curios_for_ammo_box-26.4-1.2.3.jar` (`modId`: `curios_for_ammo_box`, `version`: `1.2.3`)
- **Built jar:** `35982` bytes, `13` classes, `48` entries, max major `69`, SHA-256 `7f5335b86de8fc4e18c34bd2b337014a779755ee74fc287827a65969b47943f2`
- **Verification:** `verify_jar.py --skip-links` -> `PASS, errors=0, warnings=0, max_major=69`
- **Static checks:** `bad_png=0, non_mod4=0, oob_uv=0, gl_hits=0` (`org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, `blaze3d/opengl/`)
- **Patch diff:** `changes.patch.txt` (UTF-8 no BOM, LF)

## Summary of 26.4 Changes
- Built against `net.neoforged.moddev` `2.0.150`, NeoForge `26.4.0.32-beta`, Gradle `9.4.1`, Java `25`, `tacz-neoforge-26.4-1.2.0-hotfix2.jar`, and `Curios-Suite-26.4.jar` (`curios` `[18.0.0-alpha,)`).
- Replaced hardcoded local dependency paths in `build.gradle` with `-PpackModsDir` / `OALGO_MODS_DIR` (`compileOnly`, fallback `libs/`).
- Bumped `gradle-wrapper.properties` to `gradle-9.4.1-bin.zip`.
- Removed stale `"refmap": "curiosable_ammo_box.refmap.json"` from `curios_for_ammo_box.mixins.json` (NeoForge 26.4 uses Mojang mappings directly).
- Updated `pack.mcmeta` from legacy `pack_format: 15` to `min_format: 104, max_format: 129`.
- Updated `CuriosForAmmoBox.java` from `ModConfig.Type.COMMON` to `ModConfig.Type.LOCAL`.
- Updated `CuriosForAmmoBoxEventHandler.java` from `ResourceLocation` to `Identifier` and `Level#isClientSide()`.
- Migrated `ItemHandlerWithCurios`, `InventoryWithCurios`, `EmptyCuriosItemHandler`, and `MixinCombinedInvWrapper` from `IItemHandler` / `PlayerInvWrapper` / `CombinedInvWrapper` to NeoForge 26.4 `ResourceHandler<ItemResource>` / `PlayerInventoryWrapper` / `VanillaContainerWrapper`.
- Updated TaCZ mixin targets (`MixinAbstractGunItem`, `MixinGunAmmoUnloadHelper`, `MixinGunAnimationStateContext`, `MixinModernKineticGunScriptAPI`) to `ResourceHandler<ItemResource>` and 26.4 lambda signatures (`lambda$canReload$0`, `lambda$hasInventoryAmmo$0`, `lambda$hasAmmoToConsume$1`, `lambda$hasAmmoToConsume$0`), and set `compatibilityLevel` to `JAVA_25` in `curios_for_ammo_box.mixins.json`.

Not tested in game.
