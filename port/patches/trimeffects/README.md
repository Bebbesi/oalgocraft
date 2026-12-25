# TrimEffects — MC 26.4 Port

- **Slug:** `trimeffects`
- **Upstream repo:** none public; the published data pack jar from `https://modrinth.com/mod/trimeffects` was used
- **Branch / Commit:** not applicable; version `1.21.x-26.2`
- **License:** MIT, as declared in the jar's `neoforge.mods.toml` and on Modrinth (the jar has no licence file).
- **Mod id / version:** `mr_trimeffects` `1.21.x-26.2`
- **Dependencies:** minecraft `[26.4,26.5)`, neoforge `[26.4,)`
- **Outcome:** Built. Not tested in game.
- **Built jar:** `trimeffects-neoforge-26.4-1.21.x-26.2.jar` (13,940 bytes)
- **Build environment:** No build: a data pack jar without classes, repacked from the published jar
- **Result:** `check_jar.py`: OK (no classes). The vanilla 26.4 server data loader accepts the pack and loads all 40 functions without errors; a headless NeoForge `26.4.0.32-beta` game test server starts with it.
- **Summary of changes:**
  1. `pack.mcmeta`: data format 129 (Minecraft 26.4).
  2. `neoforge.mods.toml`: minecraft and neoforge dependency ranges.
  3. The functions, predicates and tags are unchanged: they are valid in 26.4.

## Removed or degraded

None known.
