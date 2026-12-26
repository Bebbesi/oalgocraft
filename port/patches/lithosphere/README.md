# Lithosphere — MC 26.4 Port

- **Slug:** `lithosphere`
- **Upstream repo:** none public; the published data pack jar from `https://modrinth.com/datapack/lithosphere` was used
- **Branch / Commit:** not applicable; version `1.9`
- **License:** All rights reserved (`LicenseRef-All-Rights-Reserved` in the jar and on Modrinth). Do not redistribute the modified files without the author's permission.
- **Mod id / version:** `mr_lithosphere` `1.9`
- **Dependencies:** minecraft `[26.4,26.5)`, neoforge `[26.4,)`, lithostitched `[2.0.8,)`
- **Outcome:** Built. Not tested in game.
- **Built jar:** `lithosphere-neoforge-26.4-1.9+mod.jar` (310,394 bytes)
- **Build environment:** No build: a data pack jar without classes, repacked from the published jar
- **Result:** `check_jar.py`: OK (no classes). A headless NeoForge `26.4.0.32-beta` game test server with Lithostitched `2.0.8+beta1` and Apollib `1.1.6` loads every registry entry without errors. No Overworld terrain was generated.
- **Summary of changes:**
  1. Density functions `caves/entrance_caves`, `density/final_density` and `overworld/preliminary_surface_level`: `interpolated` was removed in 26.4 and is now `upscale` with the same cell sizes. The surface level does not depend on height, so its vertical cell size is 1 (26.4 allows at most 64, it was 512).
  2. Overworld dimension type: the new 26.4 attributes `straw_bed_rule` and `has_sky_occluder` have the vanilla values.
  3. `neoforge.mods.toml`: minecraft, neoforge and lithostitched dependencies.

## Removed or degraded

None known.

## Use

Private LAN server use, patch only: do not redistribute the modified jar or its assets.
