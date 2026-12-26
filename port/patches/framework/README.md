# Framework (`framework`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream:** `https://github.com/MrCrayfish/Framework` branch `multiloader/26.4` @ `4d6d625acccd39c30cd55814f37900ecd51bad80` (`0.14.6`)
- **License:** GNU Lesser General Public License v2.1 (`LGPLv2.1`, verified in upstream `LICENSE`)
- **Build Target:** Minecraft `26.4` (`[26.4,26.5)`), NeoForge `26.4.0.32-beta` (`[26.4,)`), ModDevGradle `2.0.150`, Java `25`
- **Purpose:** Runtime prerequisite library required by `goblin-traders` (draft PR #1043)
- **Output JAR:** `framework-neoforge-0.14.6+26.4.jar` (`484075` bytes, SHA-256 `7A9336F664077D84799E28F60445155598716C25182E8733114AC49055990CF5`)
- **Testing Status:** Not tested in game.

## Build & `check_jar.py` Verification

```text
mod framework 0.14.6 | license LGPLv2.1
  dep neoforge required [26.4,)
  dep minecraft required [26.4,26.5)
281 classes, max major 69, 374 entries
OK
```

- Zero OpenGL, GLFW, `GlStateManager`, or Fabric API references.
- Patch verified with `git apply --reverse --check` (`exit 0`).

## Summary of Changes

1. `gradle.properties`: bumped `neoforge_version` from `26.4.0.4-beta` to `26.4.0.32-beta`.
2. `neoforge/src/main/java/com/mrcrayfish/framework/platform/NeoForgeRegistrationHelper.java`: replaced removed `IContainerFactory` / `new MenuType<>(..., FeatureFlags.DEFAULT_FLAGS)` with `IMenuTypeExtension.create(...)` for NeoForge `26.4.0.32-beta`.
3. `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: changed NeoForge dependency range from `[${neoforge_version},)` (`[26.4.0.32-beta,)`) to `${neoforge_version_range}` (`[26.4,)`) and Minecraft range from `[${minecraft_version},)` to `[${minecraft_version},26.5)`.
4. `settings.gradle`: commented out `fabric` subproject and included `neoforge` unconditionally for NeoForge-only builds.

## Static Verification Notes

- All 4 client mixins (`AbstractSelectionListMixin`, `ClientConfigurationPacketListenerImplMixin`, `EditBoxMixin`, `MinecraftMixin`) were verified statically via `javap -p -c` against MC `26.4` bytecode (`getFirstEntryY`, `repositionEntries`, `handleConfigurationFinished`, `EditBox#updateTextPosition`/`textY`/`font`, and `Minecraft#disconnect(Screen, boolean, boolean)` calling `dropAllTasks()`).
- Two upstream AT entries (`BlockModelWrapper#detectRenderType` and `Screen$DeferredTooltipRendering`/`deferredTooltipRendering`) are absent in MC `26.4` and unreferenced in Framework's source; left unchanged from upstream.
- Upstream `pack.mcmeta` (`pack_format: 32`), `framework.common.mixins.json` (`JAVA_21`, no refmap generated), and `loaderVersion = "[2,)"` are left unchanged from upstream.

## Lost / Deferred Features

None.

## Notes

- Built via `gradle_gate.py` (`./gradlew :neoforge:jar --no-daemon`).
- **Not tested in game.**
