- **port-26 (W6 JEI, Create & Tinkers):** added `port/tools/patch_w6_jei_create_tcon_26_4.py` optimizing
  `Create-Suite-26.4.jar` (`create:jei_plugin`, `create_dragons_plus:jei_plugin`) and `Tinkers-Suite-26.4.jar`
  (`tconstruct:jei_plugin` `registerAdvanced`) with zero recipe changes and full compatibility with prior Create/Tinkers
  patchers (`OalgoCreateJeiPerf` untouched). Fast-paths non-custom `HolderSet<Item>` lookups in `CreateRecipeHelper.getItems`
  and `ItemHelper.matchIngredients`, checks ingredient list size before matching in `MechanicalPressBlockEntity.canCompress`,
  simulates fills before `ItemStack.copy()`/`ItemAccess` in `SpoutCategory.consumeRecipes` with cached registry keys and
  plain-item `Ingredient`s, caches and bitmask-prefilters `FanColoringCategory.getAllRecipes()` (reused by
  `AutomatedColoringCategory`), and caches `MaterialStatsId -> List<IMaterial>` while dropping redundant `ItemStack.copy()`
  calls in `ToolMaterialSwappingRecipe` and `TinkerStationPartSwapping`.
