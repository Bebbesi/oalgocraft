# atmosphericwatergenerator (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)
- Source: `sources/atmosphericwatergenerator/decompiled_cf` (`atmosphericwatergenerator-1.0.12-neoforge-1.21.1.jar`)
- Output: `out/jars/atmosphericwatergenerator-1.0.12-mc26.4.jar` (9 classes, max_major=69, 0 errors, 0 warnings, 0 link problems)
- Changes:
  - Rewrote cleanly on NeoForge 26.4 Transfer API (`ResourceHandler<FluidResource>`, `Transaction.openRoot()`), pushing water to adjacent fluid handlers every 10 ticks with zero MCreator global `MapVariables` overhead.
  - Updated `BlockSoundSets.METAL`, `EnumProperty<Direction>`, `registerBlock`/`registerItem`, `Player.drop(..., Prediction.SERVER_ONLY)`, `useItemOn` bucket filling.
  - Converted 3 recipe JSONs to flat strings, generated `assets/atmosphericwatergenerator/items/*.json`, updated `pack.mcmeta` & `neoforge.mods.toml`.
