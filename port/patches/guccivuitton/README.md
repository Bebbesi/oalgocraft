# guccivuitton ([TACZ] Gucci & Vuitton Attachments)

Private LAN server use, patch only: do not redistribute the modified jar or its assets.

- **Slug:** `guccivuitton`
- **Upstream repository:** https://github.com/LesRaisins-Studios/Gucci-Vuitton-Attachments
- **Branch / commit:** `1.20.1` @ `bc25bb7c4b38b559f16959686782ed84458627f6` (multi-project repo containing `neoforge-1.21.1`)
- **Licence:** `All Rights Reserved` (as declared in `gradle.properties` and Modrinth; upstream repository has no `LICENSE` file).
- **Mod id / version:** `guccivuitton` / `0.3.0`
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `tacz` `[1.2.0,)`.
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java `25`.
- **Built jar:** `guccivuitton-neoforge-26.4-0.3.0.jar` (1 class, max major 69, 549 entries, SHA-256 `27f7b28baa0be5529595af1013eaffa1ad178e0734f4c6371e55c0e7b78da7d1`).

## Changes

- Upgraded Gradle wrapper to `9.4.1` and limited `settings.gradle` / root `build.gradle` `collectJars` to `:neoforge-1.21.1` (dropping `forge-1.20.1`, whose ForgeGradle `6.0.54` plugin does not support Gradle 9).
- Upgraded `neoforge-1.21.1/build.gradle` to ModDevGradle `2.0.150`, Java toolchain/release `25`, and replaced the 1.21.1 CurseMaven TaCZ dependency with configurable `-PtaczJar` / `TACZ_JAR` (fallback `libs/`).
- Updated `neoforge-1.21.1/gradle.properties` to `minecraft_version=26.4`, `minecraft_version_range=[26.4,26.5)`, `neo_version=26.4.0.32-beta`, `platform_version_range=[26.4,)`, `loader_version_range=[1,)`, and `tacz_version_range=[1.2.0,)`.
- Updated `neoforge-1.21.1/src/main/resources/pack.mcmeta` to `min_format: 104, max_format: 129`.
- Migrated all 50 `tacz:gun_smith_table_crafting` recipe JSONs under `neoforge-1.21.1/src/main/resources/` from object-style `{"tag": "..."}` ingredients to MC 26.4 string-style `"#..."` ingredients (matching TaCZ 26.4 `GunSmithTableIngredient.CODEC` -> `Ingredient.CODEC`).
- Stripped `//` comment lines from 14 attachment display JSONs under `common/src/main/resources/` so every JSON file in the built jar passes strict JSON parsing (`check_jar.py`). Note: `changes.patch.txt` contains only text diffs (build scripts, `pack.mcmeta`, recipe format edits, and comment removals); no binary assets, textures, models, or sounds are included.
- Verified `AttachmentMod.java` calls `com.tacz.guns.api.resource.ResourceManager.registerExportResource(Class<?>, String)`, which matches TaCZ 26.4 bytecode identically.

## Removed or degraded

- The legacy `forge-1.20.1` subproject is excluded from `settings.gradle` so Gradle `9.4.1` can configure `:neoforge-1.21.1`.
- No attachment definitions, textures, models, sounds, or recipes were removed.

## Build and checks

- Gradle build (`gradlew :neoforge-1.21.1:build --no-daemon` via `gradle_gate.py`): `BUILD SUCCESSFUL` (exit 0).
- `check_jar.py`: `OK` (1 class, max major 69, 549 entries, 0 OpenGL/GLFW/GlStateManager/Fabric API references, all JSONs valid strict JSON, `neoforge.mods.toml` expanded cleanly).
- All patch files are UTF-8 without BOM and LF line endings, with no binaries or local paths.

Not tested in game.
