- **port-26 / core:** opening a world a second time in the same session no longer fails with the datapack error screen,
  and Productive Bees recipes that depend on a bee are no longer missing. MC 26.4 parses recipes before Productive Bees
  has loaded its bees; `oalgocraft-core` now reads them first. New `port/tools/patch_productivebees_recipes_26_4.py`
  converts 10 compat recipes that would stop the load (the Deorum bee's Clibano recipe is removed: its recipe type no
  longer exists).
