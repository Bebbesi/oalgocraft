// OalgoCraft — Create Addons Recipe Conflict Resolution & CreatingSpace/AdAstra Cross-Tagging
// Runs alphabetically before unify_recipes.js so kept recipes get canonical output unification.
(function () {
  const hasCreateChocolate = Platform.isLoaded('create_chocolate');
  const hasCreateFood = Platform.isLoaded('createfood');
  const hasCreateOritechCompat = Platform.isLoaded('createoritechcompat');
  const hasOritech = Platform.isLoaded('oritech');
  const hasCreateNuclear = Platform.isLoaded('createnuclear');
  const hasIE = Platform.isLoaded('immersiveengineering');
  const hasCreateAtomic = Platform.isLoaded('createatomic');
  const hasMekanism = Platform.isLoaded('mekanism');
  const hasCreatingSpace = Platform.isLoaded('creatingspace');
  const hasAdAstra = Platform.isLoaded('ad_astra');

  ServerEvents.recipes(event => {
    // 1. create:pressing (minecraft:cocoa_beans):
    //    create_chocolate:pressing/cocoa_smashed_beans vs createfood:create/pressing/cacao_nibs_from_pressing.
    //    Keep createfood's pressing (yields cacao_nibs + cacao_husk) and route cocoa_smashed_beans
    //    from pressing #c:cacao_nibs so both mods' full chains stay automatable with zero deadlock.
    if (hasCreateChocolate && hasCreateFood
        && Item.exists('create_chocolate:cocoa_smashed_beans')
        && Item.exists('createfood:cacao_nibs')) {
      event.remove({ id: 'create_chocolate:pressing/cocoa_smashed_beans' });
      event.custom({
        type: 'create:pressing',
        ingredients: ['#c:cacao_nibs'],
        results: [{ id: 'create_chocolate:cocoa_smashed_beans' }]
      }).id('oalgocraft:pressing/cocoa_smashed_beans_from_cacao_nibs');
    }

    // 2. create:mixing (#c:dusts/coal + #c:ingots/iron):
    //    createoritechcompat:mixing/steel_ingot (heated) vs createnuclear:mixing/steel (unheated).
    //    Keep createoritechcompat's heated steel mixing recipe (unified to mekanism:ingot_steel)
    //    and remove the unheated createnuclear duplicate.
    if (hasCreateOritechCompat && hasOritech && hasCreateNuclear) {
      event.remove({ id: 'createnuclear:mixing/steel' });
    }

    // 3. minecraft:blasting & minecraft:smelting (create:crushed_raw_nickel) +
    //    4. create:splashing (create:crushed_raw_nickel):
    //    3-way conflict between create (immersiveengineering, canonical Age 8), createoritechcompat
    //    (Age 9 platinum byproduct), and creatingspace. Keep create:{blasting,smelting,splashing} IE compat.
    if (hasIE) {
      event.remove({ id: 'createoritechcompat:blasting/nickel_ingot_from_crushed' });
      event.remove({ id: 'createoritechcompat:smelting/nickel_ingot_from_crushed' });
      event.remove({ id: 'creatingspace:blasting/nickel_ingot_from_crushed' });
      event.remove({ id: 'creatingspace:smelting/nickel_ingot_from_crushed' });

      // Also deduplicate create:crushed_raw_aluminum blasting/smelting/splashing
      // and duplicate creatingspace pressing recipes (keep canonical IE compat).
      event.remove({ id: 'creatingspace:blasting/aluminum_ingot_from_crushed' });
      event.remove({ id: 'creatingspace:smelting/aluminum_ingot_from_crushed' });
      event.remove({ id: 'creatingspace:splashing/crushed_raw_aluminum' });
      event.remove({ id: 'creatingspace:pressing/aluminum_sheet' });
      event.remove({ id: 'creatingspace:pressing/nickel_sheet' });

      event.remove({ id: 'createoritechcompat:splashing/crushed_raw_nickel' });
      event.remove({ id: 'creatingspace:splashing/crushed_raw_nickel' });
    }

    // 5. create:splashing (create:crushed_raw_uranium) + uranium crushed smelting/blasting:
    //    createatomic:splashing/crushed_raw_uranium is the sole source of createatomic:refined_uranium_nugget
    //    (and its createatomic:uranium_nugget output is unified to mekanism:nugget_uranium by unify_recipes.js).
    //    Removing the duplicate splashing recipes also prevents createoritechcompat's infinite raw_uranium loop.
    if (hasCreateAtomic) {
      event.remove({ id: 'create:splashing/mekanism/crushed_raw_uranium' });
      event.remove({ id: 'create:splashing/immersiveengineering/crushed_raw_uranium' });
      event.remove({ id: 'createoritechcompat:splashing/crushed_raw_uranium' });
    }
    if (hasMekanism) {
      event.remove({ id: 'create:blasting/ingot_uranium_compat_immersiveengineering' });
      event.remove({ id: 'create:smelting/ingot_uranium_compat_immersiveengineering' });
      event.remove({ id: 'createatomic:blasting/uranium_from_crushed_uranium' });
      event.remove({ id: 'createatomic:smelting/uranium_from_crushed_uranium' });
    }

    // 6. Audited non-conflicting overlaps (distinct inputs, kept intact):
    //    - create_ae2recipes:mixing/fluix_crystal (fluix_dust + charged_certus + water -> 1 fluix_crystal)
    //      vs create:mixing/compat/ae2/fluix_crystal (redstone + charged_certus + quartz + water -> 2 fluix_crystal)
    //    - create_chocolate:filling/cake (create_chocolate:cake_base_baked + milk -> cake)
    //      vs createaddition:filling/cake (createaddition:cake_base_baked + milk -> cake)
  });

  // Cross-tag CreatingSpace and AdAstra oxygen/hydrogen fluids cleanly (both match via fluid tags).
  ServerEvents.tags('fluid', event => {
    if (hasCreatingSpace) {
      event.add('c:oxygen', 'creatingspace:liquid_oxygen');
      event.add('c:hydrogen', 'creatingspace:liquid_hydrogen');

      if (hasAdAstra) {
        event.add('ad_astra:oxygen', 'creatingspace:liquid_oxygen');
        event.add('ad_astra:hydrogen', 'creatingspace:liquid_hydrogen');
        event.add('creatingspace:liquid_oxygen', 'ad_astra:oxygen');
        event.add('creatingspace:liquid_hydrogen', 'ad_astra:hydrogen');
      }
    }
  });

  // Cross-tag CreatingSpace and AdAstra spacesuits (verified instanceof-safe in both mods)
  // and fix minor CreatingSpace / Create Chocolate item tag gaps.
  var csBasicSuit = [
    'creatingspace:basic_spacesuit_helmet',
    'creatingspace:copper_oxygen_backtank',
    'creatingspace:basic_spacesuit_leggings',
    'creatingspace:basic_spacesuit_boots'
  ];
  var csAdvancedSuit = [
    'creatingspace:advanced_spacesuit_helmet',
    'creatingspace:netherite_oxygen_backtank',
    'creatingspace:advanced_spacesuit_leggings',
    'creatingspace:advanced_spacesuit_boots'
  ];
  var aaSuitParts = [
    'ad_astra:space_helmet',
    'ad_astra:space_suit',
    'ad_astra:space_pants',
    'ad_astra:space_boots',
    'ad_astra:netherite_space_helmet',
    'ad_astra:netherite_space_suit',
    'ad_astra:netherite_space_pants',
    'ad_astra:netherite_space_boots',
    'ad_astra:jet_suit_helmet',
    'ad_astra:jet_suit',
    'ad_astra:jet_suit_pants',
    'ad_astra:jet_suit_boots'
  ];

  ServerEvents.tags('item', event => {
    if (hasCreatingSpace) {
      // Fix upstream creatingspace typo: raw_nickel was included in c:ores/nickel.
      if (Item.exists('creatingspace:raw_nickel')) {
        event.remove('c:ores/nickel', 'creatingspace:raw_nickel');
      }

      if (hasAdAstra) {
        csBasicSuit.concat(csAdvancedSuit).forEach(id => {
          if (Item.exists(id)) {
            event.add('ad_astra:space_suit_items', id);
          }
        });
        csAdvancedSuit.forEach(id => {
          if (Item.exists(id)) {
            event.add('ad_astra:netherite_space_suit_items', id);
          }
        });

        // Tag Ad Astra armor pieces as CreatingSpace spacesuit parts (leave oxygen_sources
        // restricted to CreatingSpace backtanks since OxygenBacktankUtil reads CS OXYGEN_LEVEL).
        aaSuitParts.forEach(id => {
          if (Item.exists(id)) {
            event.add('creatingspace:spacesuit', id);
          }
        });
      }
    }

    if (hasCreateChocolate && Item.exists('create_chocolate:cake_base_baked')) {
      event.add('c:cake_base', 'create_chocolate:cake_base_baked');
    }
  });
})();
