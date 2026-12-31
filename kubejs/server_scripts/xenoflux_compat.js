// OalgoCraft — XenoFlux Compatibility, Collision & Progression Fixes (KubeJS 8 / MC 26.4)
// 1. Removes xenoflux:basalt_block (9-ingot metal storage block) from #c:basalt.
// 2. Broadens early-tier basalt crafting/thermal recipes to accept #xenoflux:basalt_blocks
//    (minecraft:basalt, minecraft:smooth_basalt, minecraft:polished_basalt).
// 3. Resolves external recipe collisions (vanilla basalt smelting, Mekanism Metallurgic
//    Infuser & Enrichment Chamber, Create Crushing & Milling).
// 4. Resolves all 7 internal xenoflux:thermal_process runtime shadowing bugs (6 Magma Press
//    Gear vs Plate pairs + 1 Relativistic Chamber singularity_core_ingot pair).
// 5. Adds crafting recipes for unobtainable/chest-only flora (charred_basalt_sapling, pyro_fungus).
// 6. Eliminates Age 8 -> Age 11 reverse leaks & inversions (echo_shard in T6/T7 + void_ember blasting).
(function () {
  if (!Platform.isLoaded('xenoflux')) {
    return;
  }

  const hasMekanism = Platform.isLoaded('mekanism');
  const hasCreate = Platform.isLoaded('create');

  // ---------------------------------------------------------------------------
  // 1. Tag Cleanup: xenoflux:basalt_block is a 9-ingot metal storage block
  //    (already in #c:storage_blocks/basalt) and should not pollute #c:basalt.
  // ---------------------------------------------------------------------------
  ServerEvents.tags('item', event => {
    event.remove('c:basalt', 'xenoflux:basalt_block');
  });

  ServerEvents.tags('block', event => {
    event.remove('c:basalt', 'xenoflux:basalt_block');
  });

  // ---------------------------------------------------------------------------
  // 2. Recipe Fixes (preserving exact recipe IDs wherever overriding existing)
  // ---------------------------------------------------------------------------
  ServerEvents.recipes(event => {
    // -------------------------------------------------------------------------
    // 2A. Basalt / Smooth Basalt / Polished Basalt acceptance (#xenoflux:basalt_blocks)
    // -------------------------------------------------------------------------
    event.remove({ id: 'xenoflux:components/basalt_casing' });
    event.custom({
      type: 'minecraft:crafting_shaped',
      category: 'building',
      pattern: [
        'PIP',
        'ICI',
        'PIP'
      ],
      key: {
        P: 'xenoflux:basalt_plate',
        I: 'xenoflux:basalt_ingot',
        C: '#xenoflux:basalt_blocks'
      },
      result: { id: 'xenoflux:basalt_casing', count: 2 }
    }).id('xenoflux:components/basalt_casing');

    event.remove({ id: 'xenoflux:t0_t1/xenoflux_codex' });
    event.custom({
      type: 'minecraft:crafting_shapeless',
      category: 'misc',
      ingredients: [
        'minecraft:book',
        '#xenoflux:basalt_blocks'
      ],
      result: { id: 'xenoflux:xenoflux_codex', count: 1 }
    }).id('xenoflux:t0_t1/xenoflux_codex');

    event.remove({ id: 'xenoflux:pyroculture/scorched_loam' });
    event.custom({
      type: 'minecraft:crafting_shaped',
      category: 'building',
      pattern: [
        'BDB',
        'DMD',
        'BDB'
      ],
      key: {
        B: '#xenoflux:basalt_blocks',
        D: 'minecraft:dirt',
        M: 'minecraft:magma_block'
      },
      result: { id: 'xenoflux:scorched_loam', count: 4 }
    }).id('xenoflux:pyroculture/scorched_loam');

    event.remove({ id: 'xenoflux:pyroculture_bio/bio_insulation_basalt_casing' });
    event.custom({
      type: 'minecraft:crafting_shaped',
      category: 'building',
      pattern: [
        'RFR',
        'BPB',
        'RFR'
      ],
      key: {
        R: 'xenoflux:cinder_reed',
        F: 'xenoflux:pyro_flax',
        B: '#xenoflux:basalt_blocks',
        P: 'xenoflux:basalt_plate'
      },
      result: { id: 'xenoflux:basalt_casing', count: 2 }
    }).id('xenoflux:pyroculture_bio/bio_insulation_basalt_casing');

    event.remove({ id: 'xenoflux:pyroculture_bio/bio_insulation_magma_block' });
    event.custom({
      type: 'minecraft:crafting_shaped',
      category: 'building',
      pattern: [
        'RBR',
        'BPB',
        'RBR'
      ],
      key: {
        R: 'xenoflux:cinder_reed',
        B: '#xenoflux:basalt_blocks',
        P: 'minecraft:blaze_powder'
      },
      result: { id: 'minecraft:magma_block', count: 2 }
    }).id('xenoflux:pyroculture_bio/bio_insulation_magma_block');

    event.remove({ id: 'xenoflux:t2_t3/press_obsidian_from_basalt' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'press',
      item_inputs: [
        { ingredient: '#xenoflux:basalt_blocks', count: 4 }
      ],
      fluid_input: { ingredient: 'minecraft:lava', amount: 250 },
      min_temp_k: 1500,
      max_temp_k: 2800,
      duration_ticks: 140,
      energy_per_tick: 50,
      item_outputs: [
        { id: 'minecraft:obsidian', count: 1, chance: 1.0 }
      ],
      fluid_outputs: [],
      group: 'magma_press_utility'
    }).id('xenoflux:t2_t3/press_obsidian_from_basalt');

    event.remove({ id: 'xenoflux:wave_b2/volcanic_basalt_lamp' });
    event.custom({
      type: 'minecraft:crafting_shaped',
      category: 'building',
      pattern: [
        'BMB',
        'BNB',
        'NNN'
      ],
      key: {
        B: '#xenoflux:basalt_blocks',
        M: 'minecraft:magma_block',
        N: 'xenoflux:basalt_nugget'
      },
      result: { id: 'xenoflux:volcanic_basalt_lamp', count: 4 }
    }).id('xenoflux:wave_b2/volcanic_basalt_lamp');

    event.remove({ id: 'xenoflux:wave_b5/basalt_plating' });
    event.custom({
      type: 'minecraft:crafting_shaped',
      category: 'building',
      pattern: [
        'PBP',
        'BNB',
        'PBP'
      ],
      key: {
        P: 'xenoflux:basalt_plate',
        B: '#xenoflux:basalt_blocks',
        N: 'xenoflux:slagsteel_nugget'
      },
      result: { id: 'xenoflux:basalt_plating', count: 8 }
    }).id('xenoflux:wave_b5/basalt_plating');

    // -------------------------------------------------------------------------
    // 2B. External Recipe Collisions
    // -------------------------------------------------------------------------
    // Vanilla minecraft:basalt -> minecraft:smooth_basalt smelting collision:
    // remove basalt_ingot_from_smelting and smelt smooth_basalt -> basalt_ingot instead.
    event.remove({ id: 'xenoflux:t0_t1/basalt_ingot_from_smelting' });
    event.custom({
      type: 'minecraft:smelting',
      category: 'misc',
      ingredient: 'minecraft:smooth_basalt',
      result: { id: 'xenoflux:basalt_ingot', count: 1 },
      experience: 0.25,
      cookingtime: 200
    }).id('xenoflux:t0_t1/basalt_ingot_from_smooth_basalt_smelting');

    if (hasMekanism) {
      // Preserves Mekanism steel progression (iron_ingot + carbon -> enriched_iron)
      event.remove({ id: 'xenoflux:compat/mekanism/metallurgic_infusing_slagsteel_ingot' });
      event.custom({
        type: 'mekanism:metallurgic_infusing',
        item_input: { count: 1, ingredient: 'xenoflux:basalt_ingot' },
        chemical_input: { amount: 40, ingredient: '#mekanism:carbon' },
        output: { count: 1, id: 'xenoflux:slagsteel_ingot' },
        per_tick_usage: false
      }).id('xenoflux:compat/mekanism/metallurgic_infusing_slagsteel_ingot');

      // Avoids colliding with mekanism:enriching/conversion/basalt_or_smooth_to_polished_basalt
      event.remove({ id: 'xenoflux:compat/mekanism/enriching_basalt_to_ingot' });
      event.custom({
        type: 'mekanism:enriching',
        input: { count: 1, ingredient: 'minecraft:polished_basalt' },
        output: { count: 2, id: 'xenoflux:basalt_ingot' }
      }).id('xenoflux:compat/mekanism/enriching_basalt_to_ingot');
    }

    if (hasCreate) {
      // Avoids colliding with createsifter & garnished basalt crushing/milling
      event.remove({ id: 'xenoflux:compat/create/crushing/basalt' });
      event.custom({
        type: 'create:crushing',
        ingredients: ['xenoflux:basalt_plating'],
        processing_time: 200,
        results: [
          { id: 'xenoflux:basalt_nugget', count: 2 },
          { id: 'xenoflux:basalt_nugget', chance: 0.35 },
          { id: 'minecraft:coal', chance: 0.15 }
        ]
      }).id('xenoflux:compat/create/crushing/basalt');

      event.remove({ id: 'xenoflux:compat/create/milling/basalt' });
      event.custom({
        type: 'create:milling',
        ingredients: ['xenoflux:basalt_plating'],
        processing_time: 150,
        results: [
          { id: 'xenoflux:basalt_nugget', count: 2 },
          { id: 'xenoflux:basalt_nugget', chance: 0.25 }
        ]
      }).id('xenoflux:compat/create/milling/basalt');
    }

    // -------------------------------------------------------------------------
    // 2C. Internal xenoflux:thermal_process Shadowing Fixes (7 pairs)
    //     6 Magma Press Gear recipes: use 4x <material>_plate instead of ingots
    //     so Gear NEVER shadows Plate when ingots are piped into Magma Press.
    // -------------------------------------------------------------------------
    event.remove({ id: 'xenoflux:t2_t3/press_basalt_gear' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'press',
      item_inputs: [{ ingredient: 'xenoflux:basalt_plate', count: 4 }],
      fluid_input: { ingredient: 'minecraft:lava', amount: 150 },
      min_temp_k: 950,
      max_temp_k: 1800,
      duration_ticks: 90,
      energy_per_tick: 25,
      item_outputs: [{ id: 'xenoflux:basalt_gear', count: 1, chance: 1.0 }],
      fluid_outputs: [],
      group: 'magma_press_gears'
    }).id('xenoflux:t2_t3/press_basalt_gear');

    event.remove({ id: 'xenoflux:t2_t3/press_slagsteel_gear' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'press',
      item_inputs: [{ ingredient: 'xenoflux:slagsteel_plate', count: 4 }],
      fluid_input: { ingredient: 'minecraft:lava', amount: 200 },
      min_temp_k: 1150,
      max_temp_k: 2200,
      duration_ticks: 110,
      energy_per_tick: 40,
      item_outputs: [{ id: 'xenoflux:slagsteel_gear', count: 1, chance: 1.0 }],
      fluid_outputs: [],
      group: 'magma_press_gears'
    }).id('xenoflux:t2_t3/press_slagsteel_gear');

    event.remove({ id: 'xenoflux:t2_t3/press_pyrite_brass_gear' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'press',
      item_inputs: [{ ingredient: 'xenoflux:pyrite_brass_plate', count: 4 }],
      fluid_input: { ingredient: 'minecraft:lava', amount: 250 },
      min_temp_k: 1450,
      max_temp_k: 2600,
      duration_ticks: 130,
      energy_per_tick: 55,
      item_outputs: [{ id: 'xenoflux:pyrite_brass_gear', count: 1, chance: 1.0 }],
      fluid_outputs: [],
      group: 'magma_press_gears'
    }).id('xenoflux:t2_t3/press_pyrite_brass_gear');

    event.remove({ id: 'xenoflux:t2_t3/press_obsidianic_steel_gear' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'press',
      item_inputs: [{ ingredient: 'xenoflux:obsidianic_steel_plate', count: 4 }],
      fluid_input: { ingredient: 'xenoflux:molten_slag', amount: 300 },
      min_temp_k: 1750,
      max_temp_k: 3200,
      duration_ticks: 150,
      energy_per_tick: 75,
      item_outputs: [{ id: 'xenoflux:obsidianic_steel_gear', count: 1, chance: 1.0 }],
      fluid_outputs: [],
      group: 'magma_press_gears'
    }).id('xenoflux:t2_t3/press_obsidianic_steel_gear');

    event.remove({ id: 'xenoflux:t4_t5/violite_alloy_gear_press' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'press',
      item_inputs: [{ ingredient: 'xenoflux:violite_alloy_plate', count: 4 }],
      min_temp_k: 1400,
      max_temp_k: 3800,
      duration_ticks: 180,
      energy_per_tick: 112,
      item_outputs: [{ id: 'xenoflux:violite_alloy_gear', count: 2, chance: 1.0 }],
      fluid_outputs: [],
      group: 'violite_alloy_gear'
    }).id('xenoflux:t4_t5/violite_alloy_gear_press');

    event.remove({ id: 'xenoflux:t4_t5/xeno_titanium_gear_press' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'press',
      item_inputs: [{ ingredient: 'xenoflux:xeno_titanium_plate', count: 4 }],
      min_temp_k: 1700,
      max_temp_k: 4400,
      duration_ticks: 220,
      energy_per_tick: 192,
      item_outputs: [{ id: 'xenoflux:xeno_titanium_gear', count: 2, chance: 1.0 }],
      fluid_outputs: [],
      group: 'xeno_titanium_gear'
    }).id('xenoflux:t4_t5/xeno_titanium_gear_press');

    // Relativistic Chamber collision: use 2x hyperflux_alloy_plate so
    // cross_branch_nether_star_singularity_flux (1000mB) never shadows it.
    event.remove({ id: 'xenoflux:expansion/singularity_core_ingot_relativistic' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'relativistic',
      group: 'singularity_core',
      item_inputs: [
        { ingredient: 'xenoflux:hyperflux_alloy_plate', count: 2 },
        'minecraft:nether_star'
      ],
      fluid_input: { ingredient: 'xenoflux:antimatter_lava', amount: 500 },
      min_temp_k: 9500,
      max_temp_k: 12800,
      duration_ticks: 260,
      energy_per_tick: 8000,
      item_outputs: [
        { id: 'xenoflux:singularity_core_ingot', count: 1, chance: 1.0 },
        { id: 'xenoflux:singularity_core_nugget', count: 1, chance: 0.35 }
      ],
      fluid_outputs: []
    }).id('xenoflux:expansion/singularity_core_ingot_relativistic');

    // -------------------------------------------------------------------------
    // 2D. Unobtainable & Chest-Only Flora (charred_basalt_sapling, pyro_fungus)
    //     Growing charred_basalt_sapling yields charred_basalt_log + leaves.
    // -------------------------------------------------------------------------
    if (Item.exists('xenoflux:charred_basalt_sapling') && Item.exists('xenoflux:slagbloom')) {
      event.custom({
        type: 'minecraft:crafting_shaped',
        category: 'misc',
        pattern: [
          ' B ',
          'BSB',
          ' L '
        ],
        key: {
          B: '#xenoflux:basalt_blocks',
          S: '#minecraft:saplings',
          L: 'xenoflux:slagbloom'
        },
        result: { id: 'xenoflux:charred_basalt_sapling', count: 2 }
      }).id('xenoflux:pyroculture/charred_basalt_sapling');
    }

    if (Item.exists('xenoflux:pyro_fungus') && Item.exists('xenoflux:slagbloom')) {
      event.custom({
        type: 'minecraft:crafting_shapeless',
        category: 'misc',
        ingredients: [
          'minecraft:crimson_fungus',
          'xenoflux:slagbloom',
          'minecraft:blaze_powder'
        ],
        result: { id: 'xenoflux:pyro_fungus', count: 2 }
      }).id('xenoflux:pyroculture/pyro_fungus');
    }

    // -------------------------------------------------------------------------
    // 2E. Age 8 Reverse Progression Leaks & Age 11 Inversions
    //     Replace minecraft:echo_shard (Age 11) in T6/T7 recipes with
    //     xenoflux:violite_crystal_cluster, and gate echo_shard blasting behind
    //     Age 11 xenoflux:singularity_core_nugget so Age 10 void_ember cannot
    //     leak Age 11 echo_shard.
    // -------------------------------------------------------------------------
    event.remove({ id: 'xenoflux:t6_t7/extract_violite_vein' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'extract',
      item_inputs: ['xenoflux:thermovoid_steel_plate'],
      fluid_input: { ingredient: 'xenoflux:cryo_coolant', amount: 500 },
      min_temp_k: 4000,
      max_temp_k: 7500,
      duration_ticks: 220,
      energy_per_tick: 1800,
      item_outputs: [
        { id: 'xenoflux:violite_crystal_cluster', count: 2, chance: 1.0 },
        { id: 'xenoflux:xenonite_nugget', count: 3, chance: 0.55 },
        { id: 'xenoflux:violite_crystal_cluster', count: 1, chance: 0.2 }
      ],
      fluid_outputs: [
        { id: 'xenoflux:violite_resonance', amount: 750, chance: 1.0 }
      ],
      group: 'mantle_extractor'
    }).id('xenoflux:t6_t7/extract_violite_vein');

    event.remove({ id: 'xenoflux:vault_violite_spire_extraction' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'extract',
      group: 'xenoflux_obsidian_geode_vault',
      item_inputs: [
        'xenoflux:violite_spire',
        'minecraft:amethyst_block'
      ],
      fluid_input: { ingredient: 'xenoflux:violite_resonance', amount: 250 },
      min_temp_k: 3200,
      max_temp_k: 6500,
      duration_ticks: 220,
      energy_per_tick: 360,
      item_outputs: [
        { id: 'xenoflux:violite_crystal_cluster', count: 4, chance: 1.0 },
        { id: 'xenoflux:violite_crystal_cluster', count: 1, chance: 0.4 },
        { id: 'xenoflux:xenonite_nugget', count: 2, chance: 0.35 }
      ],
      fluid_outputs: [
        { id: 'xenoflux:pyro_plasma', amount: 250, chance: 0.45 }
      ]
    }).id('xenoflux:vault_violite_spire_extraction');

    event.remove({ id: 'xenoflux:t6_t7/harmonic_cryo_stabilized_xenonite' });
    event.custom({
      type: 'xenoflux:thermal_process',
      process_type: 'harmonic',
      item_inputs: [
        { ingredient: 'xenoflux:thermovoid_steel_ingot', count: 2 },
        'xenoflux:violite_crystal_cluster'
      ],
      fluid_input: { ingredient: 'xenoflux:cryo_coolant', amount: 500 },
      min_temp_k: 4800,
      max_temp_k: 7800,
      duration_ticks: 220,
      energy_per_tick: 0,
      item_outputs: [
        { id: 'xenoflux:xenonite_ingot', count: 2, chance: 1.0 },
        { id: 'xenoflux:xenonite_nugget', count: 3, chance: 0.45 }
      ],
      fluid_outputs: [
        { id: 'xenoflux:pyro_plasma', amount: 150, chance: 1.0 }
      ],
      group: 'harmonic_reactor'
    }).id('xenoflux:t6_t7/harmonic_cryo_stabilized_xenonite');

    // Prevent Age 10 void_ember from leaking Age 11 minecraft:echo_shard
    event.remove({ id: 'xenoflux:pyroculture_bio/bio_singularity_void_ember_echo_blasting' });
    event.custom({
      type: 'minecraft:blasting',
      category: 'misc',
      ingredient: 'xenoflux:singularity_core_nugget',
      result: { id: 'minecraft:echo_shard', count: 1 },
      experience: 0.8,
      cookingtime: 160
    }).id('xenoflux:pyroculture_bio/bio_singularity_void_ember_echo_blasting');
  });
})();
