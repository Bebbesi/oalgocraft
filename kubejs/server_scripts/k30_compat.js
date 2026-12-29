// OalgoCraft — K30 Tech Expansion Recipe Conflict Resolution, Exploit Removal & Tag Bridges
// Runs alphabetically before unify_recipes.js so kept/adjusted recipes receive canonical unification.
(function () {
  ServerEvents.recipes(event => {
    // 1. Remove Polymorphic Energistics upstream dev test recipes (1 dirt -> diamond / emerald),
    //    which bypass Age 1 -> Age 5/6 progression completely.
    if (Platform.isLoaded('polyeng')) {
      event.remove({ id: 'polyeng:test_diamonds' });
      event.remove({ id: 'polyeng:test_emeralds' });
    }

    // 2. Resolve exact shaped crafting collision between jdte:basic_fluid_receiver and
    //    jdte:basic_fluid_sender (both upstream use bucket + iron_ingot + redstone).
    //    Keep basic_fluid_sender unchanged and align basic_fluid_receiver with basic_item_receiver
    //    by using a hopper in the center, preserving the original recipe ID.
    if (Platform.isLoaded('jdte') && Item.exists('jdte:basic_fluid_receiver')) {
      event.remove({ id: 'jdte:basic_fluid_receiver' });
      event.shaped('jdte:basic_fluid_receiver', [
        ' R ',
        'BHB',
        ' R '
      ], {
        B: 'minecraft:bucket',
        H: 'minecraft:hopper',
        R: 'minecraft:redstone'
      }).id('jdte:basic_fluid_receiver');
    }

    // 3. Resolve exact shaped crafting collision between securitycraft:reinforced_deepslate_bricks
    //    and securitycraft:reinforced_deepslate_tiles (both upstream use 2x2 reinforced_polished_deepslate).
    //    Match vanilla Minecraft progression (2x2 reinforced_deepslate_bricks -> 4x reinforced_deepslate_tiles),
    //    preserving the original recipe ID so SecurityCraft recipe advancements stay valid.
    if (Platform.isLoaded('securitycraft')
        && Item.exists('securitycraft:reinforced_deepslate_bricks')
        && Item.exists('securitycraft:reinforced_deepslate_tiles')) {
      event.remove({ id: 'securitycraft:reinforced_deepslate_tiles' });
      event.shaped('4x securitycraft:reinforced_deepslate_tiles', [
        'BB',
        'BB'
      ], {
        B: 'securitycraft:reinforced_deepslate_bricks'
      }).id('securitycraft:reinforced_deepslate_tiles');
    }

    // 4. Resolve Create Mechanical Saw collision on copper and brass ingots between
    //    create_ae2recipes:cutting/cable_anchor (#ae2:metal_ingots -> Age 11 ae2:cable_anchor)
    //    and createcasing:cutting/{copper,brass}_ingot (Age 4/6 shafts). Narrowing the saw
    //    recipe to iron_ingot eliminates shaft collisions and early-Age saw output locks
    //    while preserving the original recipe ID.
    if (Platform.isLoaded('create_ae2recipes') && Platform.isLoaded('create') && Platform.isLoaded('ae2')
        && Item.exists('ae2:cable_anchor')) {
      event.remove({ id: 'create_ae2recipes:cutting/cable_anchor' });
      event.custom({
        type: 'create:cutting',
        ingredients: ['minecraft:iron_ingot'],
        processing_time: 150,
        results: [{ id: 'ae2:cable_anchor', count: 4 }]
      }).id('create_ae2recipes:cutting/cable_anchor');
    }
  });

  // Bridge Immersive Technology chromium items into Immersive Mechanical's #c:*/chrome tags
  // so Chromium mined or excavated via Immersive Technology works seamlessly in Immersive Mechanical
  // Nichrome alloying, plate/rod pressing, and Industrial Furnace recipes.
  ServerEvents.tags('item', event => {
    if (Platform.isLoaded('immersive_mechanical') && Platform.isLoaded('immersivetechnology')) {
      if (Item.exists('immersivetechnology:ingot_chromium')) {
        event.add('c:ingots/chrome', 'immersivetechnology:ingot_chromium');
      }
      if (Item.exists('immersivetechnology:dust_chromium')) {
        event.add('c:dusts/chrome', 'immersivetechnology:dust_chromium');
      }
      if (Item.exists('immersivetechnology:raw_chromium')) {
        event.add('c:raw_materials/chrome', 'immersivetechnology:raw_chromium');
      }
      if (Item.exists('immersivetechnology:ore_chromium')) {
        event.add('c:ores/chrome', 'immersivetechnology:ore_chromium');
      }
      if (Item.exists('immersivetechnology:deepslate_ore_chromium')) {
        event.add('c:ores/chrome', 'immersivetechnology:deepslate_ore_chromium');
      }
    }
  });
})();
