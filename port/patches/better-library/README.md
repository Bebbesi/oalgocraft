# better-library

- **Upstream**: https://github.com/Reggarfgod/Better_Lib
- **Branch/Base**: `Multi-Ver` (commit `0390813 Add Minecraft 26.3 multi-loader support (Fabric, NeoForge, Forge)`, `26.3/neoforge` + `26.3/common`, 0 GL/LWJGL calls)
- **License**: `MIT` (verified locally)
- **Status**: `LIVE_VERIFIED` (`Done (1.119s)!` on isolated NeoForge `26.4.0.32-beta` server)
- **Additional MC 26.4 runtime fixes (2026-12-21):**
  - `WelcomePopupCommands.java`: migrated raw Brigadier `StringArgumentType.string()` -> MC 26.4 `net.minecraft.commands.arguments.StringArgument.string()` (fixes `UnsupportedOperationException: Invalid argument type: string()` in `SerializableArgument.castOrThrow` during `Commands.createVanilla`).
  - `26.3/neoforge/src/generated/resources/data/minecraft/tags/point_of_interest_type/acquirable_job_site.json`: marked example POIs `better_lib:andesite_worker` and `better_lib:ore_trader` as `"required": false` (fixes `TagLoader` missing reference errors).
  - `26.3/common/src/main/resources/better_lib.mixins.json`: removed unused `"refmap": "${mod_id}.refmap.json"` (silences missing refmap boot WARN; rebuilt jar `2,593,820 B`, SHA256 `08933df21975ca20531ea95a938f131225f0ce844866ccccd1a69c400addd3df`).

## Build
- Toolchain: JDK 25, Gradle `9.6.0`, `net.neoforged.moddev:2.0.150`, `neoforge:26.4.0.32-beta`
- Output JAR: `better_lib-neoforge-26.4-2.1.3.jar`
- OpenGL calls: `0`
- Patch: `port/patches/better-library/changes.patch.txt` (relative-path UTF-8 unified diff, 31 files changed against `0390813`)

## Patches applied (26.3 -> MC 26.4 / NeoForge 26.4)
- **Build & Gradle** (`gradle.properties`, `gradle/wrapper/gradle-wrapper.properties`, `settings.gradle`, `26.3/neoforge/build.gradle`): updated to MC `26.4` (`[26.4, 26.5)`), NeoForge `26.4.0.32-beta`, Gradle `9.6.0`, ModDevGradle `2.0.150`, Java 25, `archivesName = "${mod_id}-neoforge-26.4"`, and scoped `settings.gradle` to `26.3:neoforge`.
- **Datagen** (`Better_lib_neoforge.java`): migrated `GatherDataEvent` from `getGenerator()` / `getPackOutput()` / `getReloadableLookupProvider()` / `getWorldLookupProvider()` to `event.addProvider(...)` and `event.registries()`.
- **Rendering & GUI** (26 files in `26.3/common`):
  - `GuiGraphics` / `render(...)` -> `GuiGraphicsExtractor` / `extractRenderState(...)`.
  - `RenderPipelines` import updated to `net.minecraft.client.renderer.pipeline.RenderPipelines`.
  - `ModIconHelper.java`: migrated from `DynamicTexture` to `TextureProvider`.
  - `Mth.clamp(...)` -> `Math.clamp(...)`.
  - `AbstractWidget.visible` / `active` / `isHoveredOrFocused()` updated for MC 26.4 widget visibility and hover/focus APIs.
