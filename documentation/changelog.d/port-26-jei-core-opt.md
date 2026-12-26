- **port-26 (W6 JEI Core/JEED/JER):** new `port/tools/patch_w6_jei_core_26_4.py` stops `OalgoJeiAsyncStart`
  from forcing non-recipe JEED phases (`Configuring JEI`, item/fluid subtypes, etc.) onto the Render thread (only
  `Registering recipes` touches `Font.getSplitter()`), replaces JER `EnchantmentRegistry`'s O(items * enchants)
  `isSupportedItem` scan and `EnchantmentWrapper` monitor lock with an atomically-published O(1) inverted
  `IdentityHashMap` index plus single-pass `removeAll`, deduplicates `ItemStackListFactory` block and creative-tab
  search stacks by identity, and short-circuits `ItemStackSubtypeInterpreter.getSubtypeData` on empty patches or
  empty `ignoredComponents`.
