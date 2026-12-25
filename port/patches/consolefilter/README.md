# Console Filter — MC 26.4 Port

- **Slug:** `consolefilter`
- **Upstream repo:** `https://github.com/MattCzyr/ConsoleFilter`
- **Branch / Commit:** `neoforge-26.1` @ `06fe433ccf`
- **License:** CC BY-NC-SA 4.0 (`LICENSE.md` at that commit). Modified source may be shared for non-commercial use, with attribution, under the same licence; this patch is therefore CC BY-NC-SA 4.0 too.
- **Mod id / version:** `consolefilter` `26.4-4.0.0-neoforge`
- **Dependencies:** minecraft `[26.4,26.5)`, neoforge `[26.4,)`
- **Outcome:** Built. Not tested in game.
- **Built jar:** `consolefilter-26.4-4.0.0-neoforge.jar` (9,271 bytes)
- **Build environment:** Temurin JDK 25, Gradle wrapper, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`
- **Result:** `BUILD SUCCESSFUL`. `check_jar.py`: OK (7 classes, class major 69, no OpenGL/GLFW/`GlStateManager`/Fabric references). The mod has no mixins and no tests.
- **Summary of changes:**
  1. `build.gradle`: ModDevGradle `2.0.141` -> `2.0.150`.
  2. `gradle.properties`: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, version prefix and dependency range for 26.4.
  3. `neoforge.mods.toml`: neoforge range `[26.4,)`.
  4. `ConsoleFilter.java`: `ModConfig.Type.COMMON` -> `ModConfig.Type.LOCAL` (the config type was renamed in FancyModLoader 13).

## Removed or degraded

- No feature removed. NeoForge derives the default config file name from the config type, so an existing `consolefilter-common.toml` is not read; copy its content to the new file.
