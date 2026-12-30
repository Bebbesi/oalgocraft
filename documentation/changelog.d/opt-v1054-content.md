## KubeJS recipe and loot unification optimization

- Optimized `kubejs/server_scripts/unify_recipes.js` into a single-pass `forEachRecipe` walk with hoisted ES5 `var` loop declarations for Rhino compatibility, reducing `Posted recipe events` to `~3.69s` with zero errors.
- Updated `kubejs/server_scripts/unify_loot.js` to pass all 18 `LootType` enum constants directly to `addTableModifier` (matching LootJS `BasicWrapper.ofLootTableFilter`), unifying `160` static loot table entries across `299` rules with zero errors.
- Replaced Pillow dependency in `check_gear.py` with a stdlib PNG reader and tightened KubeJS startup/compat/age-book/gear scripts.
