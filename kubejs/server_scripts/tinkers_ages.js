/*
 * Tinkers' Construct (modernfoundry) progression, Age-gate alignment, and unification.
 *
 * Age 3 (Copper):  Crafting Station, Part Builder, Tinker Station, Seared Melter, Sand/Red Sand casts.
 * Age 4 (Bronze):  Seared Smeltery (Controller gated behind Bronze), Bronze/Tin/Lead/Silver casting.
 * Age 5 (Iron):    Tier 2 alloys (Slimesteel, Rose Gold, Pig Iron, Amethyst Bronze).
 * Age 6 (Nether):  Tinker's/Scorched Anvil (gated behind Age 6+ metals), Scorched Foundry,
 *                  Cobalt, Manyullyn, Hepatizon, Queen's Slime, Cinderslime, Blazing Blood.
 */

const EARLY_ANVIL_METALS = [
  '#c:storage_blocks/bronze',
  '#c:storage_blocks/brass',
  '#c:storage_blocks/rose_gold',
  '#c:storage_blocks/slimesteel',
  '#c:storage_blocks/amethyst_bronze',
  '#c:storage_blocks/pig_iron',
  '#c:storage_blocks/pewter',
  '#c:storage_blocks/duralumin',
  '#c:storage_blocks/bendalloy',
  '#c:storage_blocks/invar',
  '#c:storage_blocks/constantan',
  '#c:storage_blocks/electrum'
];

ServerEvents.tags('item', event => {
  // Prevent Age 4-5 metals from crafting the Age 6 Tinker's / Scorched Anvil.
  EARLY_ANVIL_METALS.forEach(tag => event.remove('modernfoundry:anvil_metal', tag));
  event.add('modernfoundry:anvil_metal', '#c:storage_blocks/steel');

  // Ensure Tinkers' steel & copper nuggets/ingots/blocks are tagged for cross-mod unification.
  event.add('c:ingots/steel', 'modernfoundry:steel_ingot');
  event.add('c:nuggets/steel', 'modernfoundry:steel_nugget');
  event.add('c:storage_blocks/steel', 'modernfoundry:steel_block');
  event.add('c:nuggets/copper', 'modernfoundry:copper_nugget');
  event.add('c:nuggets/netherite', 'modernfoundry:netherite_nugget');
});

ServerEvents.tags('block', event => {
  EARLY_ANVIL_METALS.forEach(tag => event.remove('modernfoundry:anvil_metal', tag));
  event.add('modernfoundry:anvil_metal', '#c:storage_blocks/steel');
});

ServerEvents.recipes(event => {
  // Gate Seared Smeltery Controller to Age 4 (Bronze) instead of Age 3 (Copper).
  event.remove({ id: 'modernfoundry:smeltery/casting/seared/smeltery_controller' });
  event.custom({
    type: 'modernfoundry:retextured_casting_basin',
    cast: { tag: 'modernfoundry:smeltery_bricks' },
    cast_consumed: true,
    cooling_time: 120,
    fluid: {
      tag: 'c:molten_bronze',
      amount: 360
    },
    result: 'modernfoundry:smeltery_controller'
  }).id('oalgocraft:tinkers/smeltery_controller_bronze');

  // Gate molten_obsidian alloying behind Blazing Blood temperature (1500C, Age 6)
  // so an Age 4 lava-fueled smeltery cannot synthesize obsidian or a Foundry Controller early.
  event.remove({ id: 'modernfoundry:smeltery/alloys/molten_obsidian' });
  event.custom({
    type: 'modernfoundry:alloy',
    inputs: [
      { fluid: 'minecraft:water', amount: 250 },
      { fluid: 'minecraft:lava', amount: 100 }
    ],
    result: {
      fluid: 'modernfoundry:molten_obsidian',
      amount: 100
    },
    temperature: 1500
  }).id('oalgocraft:tinkers/molten_obsidian_blazing');

  // Unify Steel nugget <-> ingot crafting output to OalgoCraft's Age 6 target (immersiveengineering:ingot_steel)
  // when Immersive Engineering is loaded, while still accepting any #c:ingots/steel / #c:nuggets/steel.
  event.replaceOutput(
    { mod: 'modernfoundry', output: 'modernfoundry:steel_ingot' },
    'modernfoundry:steel_ingot',
    'immersiveengineering:ingot_steel'
  );
});
