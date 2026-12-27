# `ohthetreesyoullgrow` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `ohthetreesyoullgrow`
- **Version**: `12.0.4`
- **JAR**: `ohthetreesyoullgrow-neoforge-26.4-12.0.4.jar` (`154738` B, SHA-256 `F02C31F388DC2F0A283E283B89EC4336915DB32393650B6EDE1E6ED5A068AE30`)
- **Owning Suite**: `Biomes-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Oh The Trees You'll Grow: MC 26.4 port

- **Slug:** `oh-the-trees-youll-grow`
- **Upstream repository:** `https://github.com/CorgiTaco-MC/Oh-The-Trees-Youll-Grow`
- **Branch / commit:** `26.3` @ `7b51b142fc70825ed905b1f4d449b4baf7f0cbfd`
- **Licence (LICENSE file at that commit):** MPL-2.0 (Mozilla Public License Version 2.0; the build metadata also says "MPL 2.0")
- **Mod id / version:** `ohthetreesyoullgrow` / `12.0.4`
- **Dependencies:** none
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `ohthetreesyoullgrow-neoforge-26.4-12.0.4.jar`

## Changes

- Minecraft 26.4, NeoForm `26.4-1`, NeoForge `26.4.0.32-beta`; dependency ranges `[26.4,26.5)` and `[26.4,)`. The Fabric and Forge modules are not included in the build.
- `MixinServerLevel`: new `Level` constructor without the debug flag and biome seed.
- `NeoForgeModPlatform`: `DeferredRegister.create` takes the registry key instead of its identifier.
- `TYGDataProvider`: data generation uses `GatherDataRegistryEntriesEvent`; the same features and placed features are generated.

## Removed or degraded

None known.

## Build and checks

- `build`: successful (the project has no tests). Data generation was not run; the committed JSON is unchanged.
- `check_jar.py`: OK. The mixin targets, handler arguments and shadows and the access transformer were compared statically with the 26.4 classes: no mismatch. The mod's feature JSON was compared by eye with vanilla 26.4 feature JSON; it was not loaded in a world.
- Not tested in game.
