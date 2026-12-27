# mysticalengineering (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)
- Source: `sources/mysticalengineering/decompiled_cf` + `mysticalengineering-21.1.1-1.0.1-neoforge.jar`
- Output: `out/jars/mysticalengineering-1.0.1-mc26.4.jar` (1 class, max_major=69, 0 errors, 0 warnings, 0 link problems)
- Aligned with live `ImmersiveEngineering-Suite-26.4.jar` (`12.4.3-194`) and `Mystical-Suite-26.4.jar` (`mysticalagriculture 9.0.12`).
- Changes:
  - Converted all 134 IE Garden Cloche recipe JSONs from 1.21.1 schema (`input: {"item":...}`, `soil: {"item":...}`, `results[0].basePredicate.item`) to MC 26.4 schema (flat strings + `results[0].id`).
  - Removed 1.21 datagen hooks from runtime `@Mod` class.
  - Updated `pack.mcmeta` (`104`, `84..129`) and `META-INF/neoforge.mods.toml`.
