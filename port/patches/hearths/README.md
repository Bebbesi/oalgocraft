# Hearths — MC 26.4 Port

- **Slug:** `hearths`
- **Upstream repo:** none public; the published data pack jar from `https://modrinth.com/datapack/hearths` was used
- **Branch / Commit:** not applicable; version `1.0.5`
- **License:** All rights reserved on Modrinth; the jar declares `N/A`. Do not redistribute the modified files without the author's permission.
- **Mod id / version:** `hearths` `1.0.5`
- **Dependencies:** minecraft `[26.4,26.5)`, neoforge `[26.4,)`
- **Outcome:** Built. Not tested in game.
- **Built jar:** `hearths-neoforge-26.4-1.0.5.jar` (126,499 bytes)
- **Build environment:** No build: a data pack jar without classes, repacked from the published jar
- **Result:** `check_jar.py`: OK (no classes). The vanilla 26.4 server data loader and a headless NeoForge `26.4.0.32-beta` game test server load every registry entry without errors. No Nether terrain was generated.
- **Summary of changes:**
  1. `pack.mcmeta`: data format 129; the overlays for formats 41 and 61 are merged into the base data.
  2. `worldgen/configured_feature` -> `worldgen/feature`, with the configuration inlined.
  3. Block states, block state providers and tree fields (`below_trunk_provider`) use the 26.4 format.
  4. `random_patch` and `nether_forest_vegetation` no longer exist: they are now a feature with `count`, `offset` and block predicate placement, with the same tries and spread, as vanilla does.
  5. Structure spawn overrides use `count`.
  6. The three replaced Nether biomes are the vanilla 26.4 biomes with the Hearths feature lists, so sounds, fog and spawns use the 26.4 attributes.
  7. `neoforge.mods.toml`: minecraft range (was `[1.20,)`), neoforge dependency, no `lowcodefml`.

## Removed or degraded

- None known. The biome `sky_color` and `water_fog_color` values, which the old files copied from vanilla, are dropped as in the vanilla 26.4 biomes.

## Use

Private LAN server use, patch only: do not redistribute the modified jar or its assets.
