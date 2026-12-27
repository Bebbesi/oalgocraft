# `addonslib-neoforge-26.4-1.0` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `addonslib-neoforge-26.4-1.0`
- **Version**: `26.4`
- **JAR**: `addonslib-neoforge-26.4-1.0.jar` (`129626` B, SHA-256 `7A472EAC27F2455B6C5E2165BC10FF9D03B66EE83E553211E17A41BBE4853026`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# AddonsLib: MC 26.4 port

- **Slug:** `addonslib`
- **Upstream repository:** `https://github.com/Samlegamer/AddonsLib`
- **Branch / commit:** `main (project folder `26.3-Multi`)` @ `0bf0f2466f46a7022983c37213bd5a10355b22ea`
- **Licence (LICENSE file at that commit):** conflicting: MIT, CC0-1.0 and All Rights Reserved (texts at this commit: root `LICENSE`: "MIT License, Copyright (c) 2025 Samlegamer"; `26.3-Multi/LICENSE`: "Creative Commons Legal Code, CC0 1.0 Universal"; `_GlobalRsc/globalgradle.properties`: `mod_license=All Rights Reserved` , which ends up in the mod metadata)
- **Mod id / version:** `addonslib` / `26.4-1.0`
- **Dependencies:** none
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `addonslib-neoforge-26.4-1.0.jar`

## Changes

- Minecraft 26.4, NeoForm `26.4-1`, NeoForge `26.4.0.32-beta`; dependency ranges `[26.4, 26.5)` and `[26.4,)`. The Fabric and Forge modules are not included in the build.
- **API change:** `SoundType` constants no longer exist. `RegistryUtils` and `McwRegistry` use `ResourceKey<BlockSoundSet>` in the maps and parameters that had `SoundType`.
- `BlockSetType.OAK` is `DEFAULT_WOOD`; the block and item tag providers follow the new NeoForge constructors.
- `common/build.gradle`: the default source folders were listed twice, which stopped the build on duplicate entries.

## Removed or degraded

None known.

## Build and checks

- `build`: successful (the project has no tests). Data generation was not run.
- `check_jar.py`: OK. The mod has no mixins and no NeoForge access transformer.
- Not tested in game.

## Use

Private LAN server use, patch only: do not redistribute the modified jar or its assets.
