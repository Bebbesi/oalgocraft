- **port-26 (W6 heavy-tech & crafting):** new `port/tools/patch_w6_tech_heavy_26_4.py` fixes uninitialized/non-volatile
  `EnderIOJEIRecipes.RECIPE_MAP` (and `MachineJEIRecipes.RECIPE_MAP` + `ConcurrentHashMap.newKeySet()`), adds
  `level.isLoaded(pos)` guards to EnderIO `ServerboundCycleIOConfigPacket` and 10 Oritech `playToServer` packet handlers
  (plus `RedstoneMode` ordinal bounds check preventing `ArrayIndexOutOfBoundsException`), snapshots/clears
  `FastWorkbench` `SlotUpdateManager.UPDATES` before callback execution (and skips removed players / handles dimension
  switches), and marks IE/IC/PneumaticCraft `clientRecipeMap` (and IE/IC `reloadCount`) `volatile` for `JEI-AsyncStart`.
  `FramedBlocks-12.0.0.jar` passed full static and log audits with zero defects and was left untouched.
