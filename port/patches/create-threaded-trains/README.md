# Create: Threaded Trains (`createthreadedtrains`) — MC 26.4 NeoForge Port

- **Modrinth slug:** `create-threaded-trains`
- **Mod ID:** `createthreadedtrains`
- **License:** GPL-3.0-or-later
- **Upstream repository:** `https://github.com/MisterJulsen/Create-Threaded-Trains`
- **Upstream base commit:** `47760ed` (`1.21.1` branch)
- **Target version:** `1.0.0-26.4` for Minecraft `26.4` / NeoForge `26.4.0.32-beta` / JDK 25

## Summary of Changes

- Replaced Architectury Loom multi-module build with a clean single-project NeoForge ModDevGradle `2.0.150` / Gradle `9.9.3` / JDK 25 build combining `common/src/main/*` and `neoforge/src/main/*` (Create 26.4 resolved via `OALGO_PORT_JARS` env var).
- Updated `gradle.properties`, `neoforge.mods.toml` (`neoforge [26.4.0.32-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.0,)`), `pack.mcmeta`, and `createthreadedtrains.mixins.json` (`JAVA_25`).
- Removed Fabric intermediary `@PlatformOnly` mixin duplicates from `CarriageMixin`, `CommonEventsMixin`, and `TrainMixin`.
- Updated `TrainMixin.redirectTrainExplosionForge` return type from `Explosion` to `void` to match MC 26.4 `Level.explode(Entity, double, double, double, float, ExplosionInteraction)V` (verified via `javap -c` against `create-26.4-6.0.11.jar`).
- Marked `WorkerThread` as a daemon thread (`worker.setDaemon(true)`) and added null-guards in `CreateThreadedTrains.stop()`/`preTick()` to guarantee zero zombie JVM hangs on `/stop`.

## Verification

- Bytecode scan: `0/0/0/0/0 GL11=0` (zero OpenGL/GLFW/GlStateManager/blaze3d.opengl references).
- ASM `VerifyJars`: `8` classes, `34` methods, `fail=0`, `testzip=None`, `sigs=0`.
- All 5 mixins (`CarriageMixin`, `CommonEventsMixin`, `GlobalRailwayManagerAccessor`, `MinecraftServerMixin`, `TrainMixin`) verified against live `create-26.4-6.0.11.jar` and MC 26.4.
- Isolated headless NeoForge `26.4.0.32-beta` boot + 2s live ticking + `/stop` with `create-26.4-6.0.11.jar`: `Done (0.334s)!`, 0 mod/mixin errors, clean `/stop` `rc=0`, 0 registered items (0 `ages.json` impact).
