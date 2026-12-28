// Allow crafting Sophisticated Storage & Functional Storage Controllers before Nether / Quartz (Age 6).
// Preserves original recipe IDs so existing ServerRecipeBook unlocks and advancements stay valid.
ServerEvents.recipes(event => {
  // Sophisticated Storage Controller: repeater instead of comparator (Age 6 quartz)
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

  // Functional Storage Controller (Age 4 Bronze): bronze ingots + repeater instead of quartz block + comparator
  event.remove({ id: 'functionalstorage:storage_controller' });
  event.shaped('functionalstorage:storage_controller', [
    'IBI',
    'CDC',
    'IBI'
  ], {
    I: '#c:stones',
    B: '#c:ingots/bronze',
    C: '#functionalstorage:drawer',
    D: 'minecraft:repeater'
  }).id('functionalstorage:storage_controller');

  // Functional Storage Controller Extension (Age 3/4): copper ingots instead of quartz block
  event.remove({ id: 'functionalstorage:controller_extension' });
  event.shaped('functionalstorage:controller_extension', [
    'IBI',
    'CDC',
    'IBI'
  ], {
    I: '#c:stones',
    B: '#c:ingots/copper',
    C: '#functionalstorage:drawer',
    D: 'minecraft:repeater'
  }).id('functionalstorage:controller_extension');

  // Functional Storage Linking Tool (Age 4 Bronze): bronze ingot instead of diamond (Age 5)
  event.remove({ id: 'functionalstorage:linking_tool' });
  event.shaped('functionalstorage:linking_tool', [
    'PPG',
    'PDG',
    'PEP'
  ], {
    P: 'minecraft:paper',
    G: '#c:ingots/gold',
    D: '#functionalstorage:drawer',
    E: '#c:ingots/bronze'
  }).id('functionalstorage:linking_tool');
});
