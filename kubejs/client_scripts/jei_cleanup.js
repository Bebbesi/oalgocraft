// Hide per-mob EnderIO Soul Vial and Broken Spawner JEI spam (~1,600-2,400 entries)
// while keeping a single empty/base entry for crafting and recipe lookup.
if (typeof RecipeViewerEvents !== 'undefined') {
  RecipeViewerEvents.removeEntries('item', event => {
    if (Item.exists('enderio:soul_vial')) {
      event.remove('enderio:soul_vial');
    }
    if (Item.exists('enderio:filled_soul_vial')) {
      event.remove('enderio:filled_soul_vial');
    }
    if (Item.exists('enderio:broken_spawner')) {
      event.remove('enderio:broken_spawner');
    }
  });

  RecipeViewerEvents.addEntries('item', event => {
    if (Item.exists('enderio:soul_vial')) {
      event.add('enderio:soul_vial');
    }
    if (Item.exists('enderio:broken_spawner')) {
      event.add('enderio:broken_spawner');
    }
  });
}
