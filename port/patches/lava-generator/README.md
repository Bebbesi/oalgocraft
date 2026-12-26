# lava-generator (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)
- Source: `sources/lava-generator/decompiled_cf` (`lava_generator-1.0.1-neoforge-1.21.1.jar`)
- Output: `out/jars/lava_generator-1.0.1-mc26.4.jar` (9 classes, max_major=69, 0 errors, 0 warnings, 0 link problems)
- Changes:
  - Rewrote cleanly on NeoForge 26.4 Transfer API (`ResourceHandler<FluidResource>`, `Transaction.openRoot()`), pushing lava to adjacent fluid handlers every 10 ticks with zero MCreator global `MapVariables` overhead.
  - Updated `BlockSoundSets.METAL`, `EnumProperty<Direction>`, `registerBlock`/`registerItem`, `Player.drop(..., Prediction.SERVER_ONLY)`, `useItemOn` bucket filling.
  - Converted recipe JSON to flat strings, generated `assets/lava_generator/items/*.json`, updated `pack.mcmeta` & `neoforge.mods.toml`.
