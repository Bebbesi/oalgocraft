// Hide per-mob EnderIO Soul Vial and Broken Spawner JEI spam (~1,600-2,400 entries)
// while keeping a single empty/base entry for crafting and recipe lookup,
// and hide deduplicated duplicate tool/weapon/armor variants whose crafting recipes were removed.
(function () {
if (typeof RecipeViewerEvents !== 'undefined') {
  var hiddenDuplicateGear = [
    // Copper duplicates (keep oalgocraft:copper_*)
    'minecraft:copper_pickaxe',
    'minecraft:copper_axe',
    'minecraft:copper_shovel',
    'minecraft:copper_hoe',
    'minecraft:copper_sword',
    'minecraft:copper_spear',
    'minecraft:copper_helmet',
    'minecraft:copper_chestplate',
    'minecraft:copper_leggings',
    'minecraft:copper_boots',
    'iceandfire:copper_pickaxe',
    'iceandfire:copper_axe',
    'iceandfire:copper_shovel',
    'iceandfire:copper_hoe',
    'iceandfire:copper_sword',
    'iceandfire:armor_copper_metal_helmet',
    'iceandfire:armor_copper_metal_chestplate',
    'iceandfire:armor_copper_metal_leggings',
    'iceandfire:armor_copper_metal_boots',
    'notreepunchingremastered:copper_pickaxe',
    'notreepunchingremastered:copper_axe',
    'notreepunchingremastered:copper_shovel',
    'notreepunchingremastered:copper_hoe',
    'notreepunchingremastered:copper_sword',
    'notreepunchingremastered:copper_knife',

    // Bronze duplicates (keep oalgocraft:bronze_*)
    'bronze:bronze_pickaxe',
    'bronze:bronze_axe',
    'bronze:bronze_shovel',
    'bronze:bronze_hoe',
    'bronze:bronze_sword',
    'bronze:bronze_spear',
    'bronze:bronze_knife',
    'bronze:bronze_helmet',
    'bronze:bronze_chestplate',
    'bronze:bronze_leggings',
    'bronze:bronze_boots',
    'bronze:tin_knife',
    'mekanismtools:bronze_pickaxe',
    'mekanismtools:bronze_axe',
    'mekanismtools:bronze_shovel',
    'mekanismtools:bronze_hoe',
    'mekanismtools:bronze_sword',
    'mekanismtools:bronze_spear',
    'mekanismtools:bronze_helmet',
    'mekanismtools:bronze_chestplate',
    'mekanismtools:bronze_leggings',
    'mekanismtools:bronze_boots',

    // Steel duplicates (keep oalgocraft:medieval_steel_*)
    'mekanismtools:steel_pickaxe',
    'mekanismtools:steel_axe',
    'mekanismtools:steel_shovel',
    'mekanismtools:steel_hoe',
    'mekanismtools:steel_sword',
    'mekanismtools:steel_spear',
    'mekanismtools:steel_helmet',
    'mekanismtools:steel_chestplate',
    'mekanismtools:steel_leggings',
    'mekanismtools:steel_boots',
    'notreepunchingremastered:steel_knife',
    'delightful:steel_knife',

    // Silver duplicates (keep occultism:silver_*)
    'eidolon_repraised:silver_pickaxe',
    'eidolon_repraised:silver_axe',
    'eidolon_repraised:silver_shovel',
    'eidolon_repraised:silver_hoe',
    'eidolon_repraised:silver_sword',
    'eidolon_repraised:silver_helmet',
    'eidolon_repraised:silver_chestplate',
    'eidolon_repraised:silver_leggings',
    'eidolon_repraised:silver_boots',
    'iceandfire:silver_pickaxe',
    'iceandfire:silver_axe',
    'iceandfire:silver_shovel',
    'iceandfire:silver_hoe',
    'iceandfire:silver_sword',
    'iceandfire:armor_silver_metal_helmet',
    'iceandfire:armor_silver_metal_chestplate',
    'iceandfire:armor_silver_metal_leggings',
    'iceandfire:armor_silver_metal_boots',

    // Remaining duplicate knives
    'notreepunchingremastered:iron_knife',
    'notreepunchingremastered:golden_knife',
    'notreepunchingremastered:diamond_knife',
    'notreepunchingremastered:netherite_knife',
    'delightful:cloggrum_knife',
    'delightful:forgotten_knife',
    'delightful:froststeel_knife',
    'delightful:infused_veridium_knife',
    'delightful:utherium_knife'
  ];

  var hasSoulVial = null;
  var hasBrokenSpawner = null;

  RecipeViewerEvents.removeEntries('item', event => {
    if (hasSoulVial === null) {
      hasSoulVial = Item.exists('enderio:soul_vial');
    }
    if (hasBrokenSpawner === null) {
      hasBrokenSpawner = Item.exists('enderio:broken_spawner');
    }
    var toHide = [];
    if (hasSoulVial) {
      toHide.push('enderio:soul_vial');
    }
    if (hasBrokenSpawner) {
      toHide.push('enderio:broken_spawner');
    }
    for (var i = 0; i < hiddenDuplicateGear.length; i++) {
      if (Item.exists(hiddenDuplicateGear[i])) {
        toHide.push(hiddenDuplicateGear[i]);
      }
    }
    // Single batched remove scans JEI's allIngredients list once (O(N)) instead of 89 times.
    if (toHide.length > 0) {
      event.remove(toHide);
    }
  });

  RecipeViewerEvents.addEntries('item', event => {
    if (hasSoulVial === null) {
      hasSoulVial = Item.exists('enderio:soul_vial');
    }
    if (hasBrokenSpawner === null) {
      hasBrokenSpawner = Item.exists('enderio:broken_spawner');
    }
    if (hasSoulVial) {
      event.add('enderio:soul_vial');
    }
    if (hasBrokenSpawner) {
      event.add('enderio:broken_spawner');
    }
  });
}
})();
