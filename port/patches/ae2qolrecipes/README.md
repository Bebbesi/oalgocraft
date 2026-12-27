# ae2qolrecipes (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)
- Source: `sources/ae2qolrecipes/repo` + `ae2qolrecipes-neoforge-1.21.x-1.3.0.jar`
- Output: `out/jars/ae2qolrecipes-1.3.0-mc26.4.jar` (1 class, max_major=69, 0 errors, 0 warnings, 0 link problems)
- Changes:
  - Rebuilt with Gradle 9.9.4 + MDG 2.0.150 + NeoForge 26.4.0.32-beta + `--release 25` (bytecode major 69).
  - Converted all 311 recipe JSONs from 1.21.x object ingredients (`{"item":"..."}`/`{"tag":"..."}`) to MC 26.4 flat string format (`"..."`/`"#..."`).
  - Updated `pack.mcmeta` (`pack_format: 104`, `min_format: 84`, `max_format: 129`) and `META-INF/neoforge.mods.toml` (`loaderVersion: "[13,)"`, `neoforge: "[26.4.0-beta,)"`, `minecraft: "[26.4,26.5)"`, `ae2: "[26.4,)"`).
