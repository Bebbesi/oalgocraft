# Data Anchor: MC 26.4 port

- **Slug:** `data-anchor`
- **Upstream repository:** `https://github.com/CorgiTaco-MC/Data-Anchor`
- **Branch / commit:** `26.3` @ `1db9145790f4ed0dab660cf509278048c404c472`
- **Licence (LICENSE file at that commit):** MPL-2.0 (Mozilla Public License Version 2.0)
- **Mod id / version:** `dataanchor` / `6.0.0.2`
- **Dependencies:** none
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `dataanchor-neoforge-26.4-6.0.0.2.jar`

## Changes

- Minecraft 26.4, NeoForm `26.4-1`, NeoForge `26.4.0.32-beta`; dependency ranges `[26.4,26.5)` and `[26.4,)`. The Fabric module is not included in the build.
- `ServerLevelMixin`: new `Level` constructor without the debug flag and biome seed.
- `BlockEntityMixin`: `loadStatic` now receives `HolderGetter.Provider`. The save hook names the overload that returns a `CompoundTag`. The old handlers compiled but would have failed when the mixin was applied.
- `NeoforgeRegistryHelper`: `DeferredRegister.create` takes the registry key instead of its identifier.

## Removed or degraded

None known.

## Build and checks

- `build`: successful.
- `check_jar.py`: OK. The targets, handler arguments and shadows of all mixins were compared statically with the 26.4 classes: no mismatch.
- Not tested in game.
