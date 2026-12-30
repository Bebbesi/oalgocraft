// OalgoCraft — v1.0.53 NuclearCraft: Neohaul & CelesTech Compatibility Script
// Resolves cocoa cooking collisions, prevents unification input softlocks in custom
// NuclearCraft processor/irradiator/decay-generator recipes, untags fertile isotope
// blocks from plain metal storage_blocks tags, and tags CelesTech's wrench.
(function () {
  const hasNuclearCraft = Platform.isLoaded('nuclearcraftneohaul');
  const hasCreateFood = Platform.isLoaded('createfood');
  const hasCelestech = Platform.isLoaded('celestech');
  let fertileUraniumBlockExists = null;
  function hasFertileUraniumBlock() {
    if (fertileUraniumBlockExists === null) {
      fertileUraniumBlockExists = Item.exists('nuclearcraftneohaul:fertile_isotope_uranium_block');
    }
    return fertileUraniumBlockExists;
  }

  ServerEvents.recipes(event => {
    // 1. Resolve Furnace / Smoker / Campfire collision on minecraft:cocoa_beans between
    //    createfood:cacao_nibs (Age 4) and nuclearcraftneohaul:roasted_cocoa_beans (Age 10).
    //    Keep vanilla cocoa_beans cooking -> Age 4 createfood:cacao_nibs, and re-author
    //    NuclearCraft's roasted_cocoa_beans cooking recipes (preserving exact recipe IDs)
    //    to roast createfood:cacao_nibs -> nuclearcraftneohaul:roasted_cocoa_beans.
    if (hasNuclearCraft && hasCreateFood
        && Item.exists('createfood:cacao_nibs')
        && Item.exists('nuclearcraftneohaul:roasted_cocoa_beans')) {
      event.remove({ id: 'nuclearcraftneohaul:roasted_cocoa_beans_smelting' });
      event.remove({ id: 'nuclearcraftneohaul:roasted_cocoa_beans_smoking' });
      event.remove({ id: 'nuclearcraftneohaul:roasted_cocoa_beans_campfire' });

      event.custom({
        type: 'minecraft:smelting',
        category: 'misc',
        cookingtime: 200,
        experience: 0.35,
        ingredient: 'createfood:cacao_nibs',
        result: { count: 1, id: 'nuclearcraftneohaul:roasted_cocoa_beans' }
      }).id('nuclearcraftneohaul:roasted_cocoa_beans_smelting');
      event.custom({
        type: 'minecraft:smoking',
        category: 'food',
        cookingtime: 100,
        experience: 0.35,
        ingredient: 'createfood:cacao_nibs',
        result: { count: 1, id: 'nuclearcraftneohaul:roasted_cocoa_beans' }
      }).id('nuclearcraftneohaul:roasted_cocoa_beans_smoking');
      event.custom({
        type: 'minecraft:campfire_cooking',
        category: 'food',
        cookingtime: 300,
        experience: 0.35,
        ingredient: 'createfood:cacao_nibs',
        result: { count: 1, id: 'nuclearcraftneohaul:roasted_cocoa_beans' }
      }).id('nuclearcraftneohaul:roasted_cocoa_beans_campfire');
    }

    // 2. Replace hardcoded non-canonical nuclearcraftneohaul:* inputs with #c:* tags in
    //    custom NuclearCraft machine recipes (KubeJS replaceInput does not rewrite custom
    //    SizedChanceItemIngredient schemas), so canonical unified materials work seamlessly.
    if (hasNuclearCraft) {
      if (Item.exists('nuclearcraftneohaul:graphite_dust')) {
        event.remove({ id: 'nuclearcraftneohaul:manufactory/graphite_dust' });
        event.custom({
          type: 'nuclearcraftneohaul:manufactory_recipe',
          itemIngredients: [{ count: 1, ingredient: '#c:dusts/coal' }],
          itemProducts: [{ count: 1, ingredient: 'nuclearcraftneohaul:graphite_dust' }],
          powerModifier: 0.5,
          radiation: 0.0,
          timeModifier: 0.25
        }).id('nuclearcraftneohaul:manufactory/graphite_dust');
      }

      if (Item.exists('nuclearcraftneohaul:tin_oxide_ingot')) {
        event.remove({ id: 'nuclearcraftneohaul:fluid_infuser/tin_oxide_ingot' });
        event.custom({
          type: 'nuclearcraftneohaul:infuser_recipe',
          fluidIngredients: [{ amount: 1000, ingredient: '#c:oxygen' }],
          itemIngredients: [{ count: 1, ingredient: '#c:ingots/tin' }],
          itemProducts: [{ count: 1, ingredient: 'nuclearcraftneohaul:tin_oxide_ingot' }],
          powerModifier: 1.0,
          radiation: 0.0,
          timeModifier: 1.0
        }).id('nuclearcraftneohaul:fluid_infuser/tin_oxide_ingot');
      }

      event.remove({ id: 'nuclearcraftneohaul:fluid_enricher/fluorite_water_from_water' });
      event.custom({
        type: 'nuclearcraftneohaul:enricher_recipe',
        fluidIngredients: [{ amount: 1000, ingredient: 'minecraft:water' }],
        fluidProducts: [{ amount: 666, ingredient: 'nuclearcraftneohaul:fluorite_water' }],
        itemIngredients: [{ count: 1, ingredient: '#c:dusts/fluorite' }],
        powerModifier: 1.0,
        radiation: 0.0,
        timeModifier: 1.0
      }).id('nuclearcraftneohaul:fluid_enricher/fluorite_water_from_water');

      if (Item.exists('nuclearcraftneohaul:fluorite_gem')) {
        event.remove({ id: 'nuclearcraftneohaul:pressurizer/fluorite_gem' });
        event.custom({
          type: 'nuclearcraftneohaul:pressurizer_recipe',
          itemIngredients: [{ count: 1, ingredient: '#c:dusts/fluorite' }],
          itemProducts: [{ count: 1, ingredient: 'nuclearcraftneohaul:fluorite_gem' }],
          powerModifier: 1.0,
          radiation: 0.0,
          timeModifier: 1.0
        }).id('nuclearcraftneohaul:pressurizer/fluorite_gem');
      }

      event.remove({ id: 'nuclearcraftneohaul:melter/molten_coal_from_coal' });
      event.custom({
        type: 'nuclearcraftneohaul:melter_recipe',
        fluidProducts: [{ amount: 100, ingredient: 'nuclearcraftneohaul:coal' }],
        itemIngredients: [{
          count: 1,
          ingredient: {
            'neoforge:ingredient_type': 'neoforge:compound',
            children: ['minecraft:coal', '#c:dusts/coal']
          }
        }],
        powerModifier: 1.0,
        radiation: 0.0,
        timeModifier: 0.5
      }).id('nuclearcraftneohaul:melter/molten_coal_from_coal');

      event.remove({ id: 'nuclearcraftneohaul:melter/molten_obsidian_from_dust' });
      event.custom({
        type: 'nuclearcraftneohaul:melter_recipe',
        fluidProducts: [{ amount: 72, ingredient: 'nuclearcraftneohaul:obsidian' }],
        itemIngredients: [{ count: 1, ingredient: '#c:dusts/obsidian' }],
        powerModifier: 2.0,
        radiation: 0.0,
        timeModifier: 0.5
      }).id('nuclearcraftneohaul:melter/molten_obsidian_from_dust');

      const leadDust = Item.exists('mekanism:dust_lead') ? 'mekanism:dust_lead' : 'nuclearcraftneohaul:lead_dust';
      if (Item.exists(leadDust)) {
        event.remove({ id: 'nuclearcraftneohaul:decay_hastener/lead_from_thorium' });
        event.custom({
          type: 'nuclearcraftneohaul:decay_hastener_recipe',
          itemIngredients: [{ count: 1, ingredient: '#c:ingots/thorium' }],
          itemProducts: [{ count: 1, ingredient: leadDust }],
          powerModifier: 1.0,
          radiation: 7.15e-11,
          timeModifier: 16.94375
        }).id('nuclearcraftneohaul:decay_hastener/lead_from_thorium');
      }

      if (Item.exists('nuclearcraftneohaul:tbp_dust')) {
        event.remove({ id: 'nuclearcraftneohaul:fission_irradiator/tbp_dust' });
        event.custom({
          type: 'nuclearcraftneohaul:fission_irradiator_recipe',
          irradiatorBaseProcessRadiation: 7.15e-11,
          irradiatorFluxRequired: 160000,
          irradiatorHeatPerFlux: 0.0,
          irradiatorMaxFluxPerTick: -1,
          irradiatorMinFluxPerTick: 0,
          irradiatorProcessEfficiency: 0.0,
          itemIngredient: {
            count: 1,
            ingredient: {
              'neoforge:ingredient_type': 'neoforge:compound',
              children: ['#c:ingots/thorium', '#c:dusts/thorium']
            }
          },
          itemProduct: { count: 1, ingredient: 'nuclearcraftneohaul:tbp_dust' }
        }).id('nuclearcraftneohaul:fission_irradiator/tbp_dust');
      }

      if (hasFertileUraniumBlock()) {
        event.remove({ id: 'nuclearcraftneohaul:decay_generator/fertile_isotope_uranium_block' });
        event.custom({
          type: 'nuclearcraftneohaul:decay_generator_recipe',
          decayFactor: 1.2,
          efficiency: 10000.0,
          itemIngredient: { count: 1, ingredient: '#c:storage_blocks/uranium' },
          itemProduct: { count: 1, ingredient: 'nuclearcraftneohaul:fertile_isotope_uranium_block' },
          radiation: 3.85e-10
        }).id('nuclearcraftneohaul:decay_generator/fertile_isotope_uranium_block');
      }

      const leadBlock = Item.exists('mekanism:block_lead') ? 'mekanism:block_lead' : 'nuclearcraftneohaul:lead_block';
      if (Item.exists(leadBlock)) {
        event.remove({ id: 'nuclearcraftneohaul:decay_generator/lead_from_thorium' });
        event.custom({
          type: 'nuclearcraftneohaul:decay_generator_recipe',
          decayFactor: 0.75,
          efficiency: 16000.0,
          itemIngredient: { count: 1, ingredient: '#c:storage_blocks/thorium' },
          itemProduct: { count: 1, ingredient: leadBlock },
          radiation: 7.15e-11
        }).id('nuclearcraftneohaul:decay_generator/lead_from_thorium');
      }
    }
  });

  ServerEvents.tags('item', event => {
    // 3. Remove NuclearCraft fertile isotope blocks from plain metal #c:storage_blocks/* tags
    //    so plain-ingot unpack recipes (createatomic uranium/plutonium, aquaculture neptunium)
    //    never intercept NuclearCraft's fertile isotope unpacking (uranium_238, plutonium_242,
    //    neptunium_237) and Decay Generator #c:storage_blocks/uranium never loops.
    if (hasNuclearCraft) {
      if (hasFertileUraniumBlock()) {
        event.remove('c:storage_blocks/uranium', 'nuclearcraftneohaul:fertile_isotope_uranium_block');
      }
      if (Item.exists('nuclearcraftneohaul:fertile_isotope_plutonium_block')) {
        event.remove('c:storage_blocks/plutonium', 'nuclearcraftneohaul:fertile_isotope_plutonium_block');
      }
      if (Item.exists('nuclearcraftneohaul:fertile_isotope_neptunium_block')) {
        event.remove('c:storage_blocks/neptunium', 'nuclearcraftneohaul:fertile_isotope_neptunium_block');
      }
    }

    // 4. Tag CelesTech's wrench under #c:tools/wrench and #c:wrenches for cross-mod interop.
    if (hasCelestech && Item.exists('celestech:wrench')) {
      event.add('c:tools/wrench', 'celestech:wrench');
      event.add('c:wrenches', 'celestech:wrench');
    }
  });
})();
