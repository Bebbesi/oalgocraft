# Snow Under Trees: MC 26.4 port

- **Slug:** `snowundertrees`
- **Upstream repository:** `https://github.com/bl4ckscor3/SnowUnderTrees`
- **Branch / commit:** `26.4` @ `e630464b8d275c7eb6ff68b0731d81a1375de4cd`
- **Licence (LICENSE file at that commit):** MIT License (`Copyright (c) 2026 bl4ckscor3`)
- **Mod id / version:** `snowundertrees` / `1.7.1`
- **Dependencies:** none required (optional compat compiled against Dynamic Trees, GlitchCore, Kiwi, Moonrise, Serene Seasons, and Snow! Real Magic!)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `snowundertrees-neoforge-26.4-1.7.1.jar`

## Why backported instead of using the official release

An official NeoForge release exists on Modrinth for Minecraft `26.4.1` (`v1.7.1`, `https://modrinth.com/mod/snow-under-trees/version/nlfAQudo`), but its upstream `gradle.properties` sets `minecraft_min_version=26.4.1` and `neoforge_min_version=26.4.1.0-beta`, so it cannot load unmodified on Minecraft `26.4` / NeoForge `26.4.0.32-beta`.

## Changes

- `gradle.properties`: targeted `minecraft_version=26.4`, `minecraft_min_version=26.4`, `neo_form_version=26.4-1`, `mdg_version=2.0.150`, `neoforge_version=26.4.0.32-beta`, `neoforge_min_version=26.4`.
- `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: set Minecraft dependency range to `[26.4,26.5)` (NeoForge resolves to `[26.4,)`).
- `settings.gradle`: commented out `include('fabric')` so only `common` and `neoforge` build.

## Removed or degraded

None. No Java sources, mixins, or data files needed changes (`SnowUnderTrees` has no mixins and its single access transformer `public net.minecraft.server.level.ChunkMap visibleChunkMap` matches MC 26.4).

## Build and checks

- `:neoforge:build`: successful (`BUILD SUCCESSFUL in 1m 58s`, Java 25, ModDevGradle `2.0.150`; the project has no test suite).
- `check_jar.py`: `OK` (`mod snowundertrees 1.7.1 | license MIT`, `dep neoforge required [26.4,)`, `dep minecraft required [26.4,26.5)`, `17 classes, max major 69, 43 entries`).
- Static verification: `accesstransformer.cfg` (`public net.minecraft.server.level.ChunkMap visibleChunkMap`) confirmed against MC 26.4 `ChunkMap.java`; zero OpenGL/GLFW/GlStateManager/Fabric API references; JSON files validated by `check_jar.py`.
- Not tested in game.
