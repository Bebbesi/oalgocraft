// Allow crafting Sophisticated Storage Controller before Nether / Quartz (Age 6).
// Replaces minecraft:comparator (requires Age 6 minecraft:quartz) with minecraft:repeater,
// matching storage_io, storage_input, storage_output, and storage_link.
// Preserves the original recipe ID ('sophisticatedstorage:controller') so existing
// ServerRecipeBook unlocks and Sophisticated Storage's controller advancement stay valid.
ServerEvents.recipes(event => {
  event.remove({ id: 'sophisticatedstorage:controller' });
  event.shaped('sophisticatedstorage:controller', [
    'SRS',
    'PBP',
    'SRS'
  ], {
    S: '#c:stones',
    R: 'minecraft:repeater',
    P: '#minecraft:planks',
    B: '#sophisticatedstorage:base_tier_wooden_storage'
  }).id('sophisticatedstorage:controller');
});
