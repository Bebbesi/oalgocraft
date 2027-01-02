// OalgoCraft — LatexCraft Omega (V3) Tech-Mod & Mineral Compatibility (KubeJS 8 / MC 26.4)
// Strictly mod-loaded- and item-existence-guarded integration:
//   1. Optional Industrial Foregoing fluid & machine synergy (Liquid Latex <-> IF Latex
//      interoperability across V3 Industrial Vulcanizer, Vacuum Latex Condenser, Polymer
//      Extruder, IF Dissolution Chamber, IF Tree Fluid Extractor, and #c:latex fluid tag).
//      LatexCraft remains 100% standalone when Industrial Foregoing is absent.
//   2. Optional Create Crushing for the 18 uncovered vulcanized/abyssal dimension ores
//      (completing 26/26 coverage alongside Create's native #c:ores/{aluminum,nickel,silver,platinum})
//      plus all 12 new LatexCraft V3 minerals (24 ore blocks + 6 raw/chunk feedstocks),
//      yielding Latex Dimension host rock (never vanilla grey cobblestone).
//   3. Optional Mekanism Enriching & Crushing for all 12 new LatexCraft V3 minerals
//      (plus fallback tech-ore enriching when moremekanismprocessing is absent).
//   4. Optional Immersive Engineering Crusher & Arc Furnace recipes for all 12 new
//      LatexCraft V3 minerals (all 26 dimension ores already inherit IE #c:ores/* recipes).
//
// Zero Age-progression skips (Age 10 IF outputs are strictly gated behind Age 10 IF machines),
// zero dupe loops, and zero grey stone/ore leaks into latexcraft:latex_dimension.
(function () {
  if (!Platform.isLoaded('latexcraft')) {
    return;
  }

  const hasIF = Platform.isLoaded('industrialforegoing');
  const hasCreate = Platform.isLoaded('create');
  const hasMekanism = Platform.isLoaded('mekanism');
  const hasMoreMek = Platform.isLoaded('moremekanismprocessing');
  const hasIE = Platform.isLoaded('immersiveengineering');

  function allItemsExist(ids) {
    for (var i = 0; i < ids.length; i++) {
      if (!Item.exists(ids[i])) {
        return false;
      }
    }
    return true;
  }

  // ---------------------------------------------------------------------------
  // Canonical V3 LatexCraft Mineral Catalog (12 exclusive minerals, 24 ore blocks)
  // ---------------------------------------------------------------------------
  const V3_MINERALS = [
    {
      id: 'vulcanite',
      vulcOre: 'latexcraft:vulcanized_vulcanite_ore',
      abyssOre: 'latexcraft:abyssal_vulcanite_ore',
      raw: 'latexcraft:raw_vulcanite',
      refined: 'latexcraft:vulcanite_ingot',
      dust: 'latexcraft:vulcanite_dust',
      oreOut: 'latexcraft:vulcanite_dust',
      createOreCount: 2,
      createOreBonus: 0.5,
      createTime: 250,
      xpCount: 1,
      mekOreCount: 2,
      mekXp: 0.35,
      ieOreCount: 2,
      ieEnergy: 6000,
      arcSmelt: true,
      arcIngotTag: '#c:ingots/vulcanite'
    },
    {
      id: 'carbon_shale',
      vulcOre: 'latexcraft:vulcanized_carbon_shale_ore',
      abyssOre: 'latexcraft:abyssal_carbon_shale_ore',
      raw: 'latexcraft:carbon_shale_chunk',
      refined: null,
      dust: 'latexcraft:carbon_black_dust',
      oreOut: 'latexcraft:carbon_black_dust',
      createOreCount: 3,
      createOreBonus: 0.5,
      createTime: 200,
      xpCount: 1,
      mekOreCount: 4,
      mekXp: 0.25,
      ieOreCount: 4,
      ieEnergy: 5000,
      arcSmelt: false,
      arcIngotTag: null
    },
    {
      id: 'elastium',
      vulcOre: 'latexcraft:vulcanized_elastium_ore',
      abyssOre: 'latexcraft:abyssal_elastium_ore',
      raw: 'latexcraft:raw_elastium',
      refined: 'latexcraft:elastium_ingot',
      dust: 'latexcraft:elastium_dust',
      oreOut: 'latexcraft:elastium_dust',
      createOreCount: 2,
      createOreBonus: 0.5,
      createTime: 250,
      xpCount: 1,
      mekOreCount: 2,
      mekXp: 0.4,
      ieOreCount: 2,
      ieEnergy: 6000,
      arcSmelt: true,
      arcIngotTag: '#c:ingots/elastium'
    },
    {
      id: 'chrome_ferrite',
      vulcOre: 'latexcraft:vulcanized_chrome_ferrite_ore',
      abyssOre: 'latexcraft:abyssal_chrome_ferrite_ore',
      raw: 'latexcraft:raw_chrome_ferrite',
      refined: 'latexcraft:chrome_ferrite_ingot',
      dust: 'latexcraft:chrome_ferrite_dust',
      oreOut: 'latexcraft:chrome_ferrite_dust',
      createOreCount: 2,
      createOreBonus: 0.5,
      createTime: 250,
      xpCount: 1,
      mekOreCount: 2,
      mekXp: 0.4,
      ieOreCount: 2,
      ieEnergy: 6000,
      arcSmelt: true,
      arcIngotTag: '#c:ingots/chrome_ferrite'
    },
    {
      id: 'cinnabar_resin',
      vulcOre: 'latexcraft:vulcanized_cinnabar_resin_ore',
      abyssOre: 'latexcraft:abyssal_cinnabar_resin_ore',
      raw: null,
      refined: 'latexcraft:cinnabar_crystal',
      dust: 'latexcraft:cinnabar_dust',
      oreOut: 'latexcraft:cinnabar_crystal',
      createOreCount: 2,
      createOreBonus: 0.75,
      createTime: 250,
      xpCount: 1,
      mekOreCount: 3,
      mekXp: 0.5,
      ieOreCount: 3,
      ieEnergy: 6000,
      arcSmelt: false,
      arcIngotTag: null
    },
    {
      id: 'phosphor_latexite',
      vulcOre: 'latexcraft:vulcanized_phosphor_latexite_ore',
      abyssOre: 'latexcraft:abyssal_phosphor_latexite_ore',
      raw: null,
      refined: 'latexcraft:phosphor_crystal',
      dust: 'latexcraft:phosphor_dust',
      oreOut: 'latexcraft:phosphor_crystal',
      createOreCount: 2,
      createOreBonus: 0.75,
      createTime: 250,
      xpCount: 1,
      mekOreCount: 3,
      mekXp: 0.5,
      ieOreCount: 3,
      ieEnergy: 6000,
      arcSmelt: false,
      arcIngotTag: null
    },
    {
      id: 'abyssal_latexite',
      vulcOre: 'latexcraft:vulcanized_abyssal_latexite_ore',
      abyssOre: 'latexcraft:abyssal_latexite_ore',
      raw: 'latexcraft:raw_abyssal_latexite',
      refined: 'latexcraft:abyssal_latexite_ingot',
      dust: 'latexcraft:abyssal_latexite_dust',
      oreOut: 'latexcraft:abyssal_latexite_dust',
      createOreCount: 2,
      createOreBonus: 0.5,
      createTime: 350,
      xpCount: 2,
      mekOreCount: 2,
      mekXp: 0.6,
      ieOreCount: 2,
      ieEnergy: 7200,
      arcSmelt: true,
      arcIngotTag: '#c:ingots/abyssal_latexite'
    },
    {
      id: 'obsidian_quartz',
      vulcOre: 'latexcraft:vulcanized_obsidian_quartz_ore',
      abyssOre: 'latexcraft:abyssal_obsidian_quartz_ore',
      raw: null,
      refined: 'latexcraft:polished_obsidian_quartz',
      dust: 'latexcraft:obsidian_quartz_dust',
      oreOut: 'latexcraft:obsidian_quartz_shard',
      createOreCount: 2,
      createOreBonus: 0.75,
      createTime: 300,
      xpCount: 1,
      mekOreCount: 3,
      mekXp: 0.5,
      ieOreCount: 3,
      ieEnergy: 6000,
      arcSmelt: true,
      arcIngotTag: null
    },
    {
      id: 'silicone_beryl',
      vulcOre: 'latexcraft:vulcanized_silicone_beryl_ore',
      abyssOre: 'latexcraft:abyssal_silicone_beryl_ore',
      raw: null,
      refined: 'latexcraft:refined_silicone',
      dust: 'latexcraft:silicone_beryl_dust',
      oreOut: 'latexcraft:silicone_beryl_crystal',
      createOreCount: 2,
      createOreBonus: 0.75,
      createTime: 250,
      xpCount: 1,
      mekOreCount: 3,
      mekXp: 0.5,
      ieOreCount: 3,
      ieEnergy: 6000,
      arcSmelt: true,
      arcIngotTag: null
    },
    {
      id: 'ferro_polymer',
      vulcOre: 'latexcraft:vulcanized_ferro_polymer_ore',
      abyssOre: 'latexcraft:abyssal_ferro_polymer_ore',
      raw: 'latexcraft:raw_ferro_polymer',
      refined: 'latexcraft:ferro_polymer_ingot',
      dust: 'latexcraft:ferro_polymer_dust',
      oreOut: 'latexcraft:ferro_polymer_dust',
      createOreCount: 2,
      createOreBonus: 0.5,
      createTime: 350,
      xpCount: 2,
      mekOreCount: 2,
      mekXp: 0.6,
      ieOreCount: 2,
      ieEnergy: 7200,
      arcSmelt: true,
      arcIngotTag: '#c:ingots/ferro_polymer'
    },
    {
      id: 'prismatic_amber',
      vulcOre: 'latexcraft:vulcanized_prismatic_amber_ore',
      abyssOre: 'latexcraft:abyssal_prismatic_amber_ore',
      raw: null,
      refined: 'latexcraft:prismatic_amber_gem',
      dust: 'latexcraft:prismatic_amber_dust',
      oreOut: 'latexcraft:prismatic_amber_gem',
      createOreCount: 2,
      createOreBonus: 0.5,
      createTime: 350,
      xpCount: 2,
      mekOreCount: 2,
      mekXp: 0.75,
      ieOreCount: 2,
      ieEnergy: 7200,
      arcSmelt: false,
      arcIngotTag: null
    },
    {
      id: 'aether_elastomer',
      vulcOre: 'latexcraft:vulcanized_aether_elastomer_ore',
      abyssOre: 'latexcraft:abyssal_aether_elastomer_ore',
      raw: null,
      refined: 'latexcraft:aether_elastomer_ingot',
      dust: 'latexcraft:aether_elastomer_dust',
      oreOut: 'latexcraft:aether_elastomer_shard',
      createOreCount: 1,
      createOreBonus: 0.75,
      createTime: 400,
      xpCount: 2,
      mekOreCount: 2,
      mekXp: 1.0,
      ieOreCount: 2,
      ieEnergy: 8400,
      arcSmelt: true,
      arcIngotTag: '#c:ingots/aether_elastomer'
    }
  ];

  // ---------------------------------------------------------------------------
  // 18 Uncovered Vulcanized/Abyssal Dimension Ores for Create Crushing
  // (The other 8 — aluminum, nickel, silver, platinum x 2 strata — already match
  // Create's native #c:ores/{aluminum,nickel,silver,platinum} crushing recipes.)
  // ---------------------------------------------------------------------------
  const CREATE_DIM_ORES = [
    { key: 'coal', out: 'minecraft:coal', count: 1, bonusChance: 0.75, xpCount: 1, time: 150 },
    { key: 'iron', out: 'create:crushed_raw_iron', count: 1, bonusChance: 0.75, xpCount: 1, time: 250 },
    { key: 'copper', out: 'create:crushed_raw_copper', count: 5, bonusChance: 0.25, xpCount: 1, time: 250 },
    { key: 'gold', out: 'create:crushed_raw_gold', count: 1, bonusChance: 0.75, xpCount: 2, time: 250 },
    { key: 'redstone', out: 'minecraft:redstone', count: 6, bonusChance: 0.5, xpCount: 1, time: 250 },
    { key: 'lapis', out: 'minecraft:lapis_lazuli', count: 10, bonusChance: 0.5, xpCount: 1, time: 250 },
    { key: 'diamond', out: 'minecraft:diamond', count: 1, bonusChance: 0.75, xpCount: 1, time: 350 },
    { key: 'emerald', out: 'minecraft:emerald', count: 1, bonusChance: 0.75, xpCount: 1, time: 350 },
    { key: 'zinc', out: 'create:crushed_raw_zinc', count: 1, bonusChance: 0.75, xpCount: 1, time: 250 }
  ];

  // ===========================================================================
  // A. Optional Industrial Foregoing Fluid & Item Tag Interop
  // ===========================================================================
  ServerEvents.tags('fluid', event => {
    if (hasIF) {
      // Unify Liquid Latex <-> Industrial Foregoing Latex under #c:latex so
      // IF Fluid Dictionary Converter, Create #c:latex mixing, and LatexCraft V3
      // Vulcanizer / Vacuum Latex Condenser interoperate cleanly.
      event.add('c:latex', 'industrialforegoing:latex');
      event.add('c:latex', 'latexcraft:liquid_latex');
      event.add('c:latex', 'latexcraft:black_liquid_latex');
      event.add('c:latex', 'latexcraft:white_liquid_latex');
      event.add('c:latex', 'latexcraft:liquid_goo');
    }
  });

  ServerEvents.tags('item', event => {
    if (hasIF) {
      if (Item.exists('industrialforegoing:dryrubber')) {
        event.add('c:rubber', 'industrialforegoing:dryrubber');
      }
      if (Item.exists('latexcraft:vulcanizer_rubber_sheet')) {
        event.add('c:plastics', 'latexcraft:vulcanizer_rubber_sheet');
      }
      if (Item.exists('latexcraft:vacuum_condenser_rubber_pearl')) {
        event.add('c:rubber', 'latexcraft:vacuum_condenser_rubber_pearl');
      }
    }
  });

  // ===========================================================================
  // B. Recipes
  // ===========================================================================
  ServerEvents.recipes(event => {
    // -------------------------------------------------------------------------
    // 1. Optional Industrial Foregoing <-> LatexCraft V3 Machine Synergy
    // -------------------------------------------------------------------------
    if (hasIF) {
      // 1A. V3 Industrial Vulcanizer (tank already accepts industrialforegoing:latex
      //     for all any_latex/liquid_latex recipes; add IF dryrubber & plastic feedstocks).
      if (allItemsExist([
        'industrialforegoing:dryrubber',
        'latexcraft:vulcanizer_rubber_sheet',
        'latexcraft:vulcanized_rubber',
        'latexcraft:carbon_black_dust',
        'latexcraft:vulcanite_dust'
      ])) {
        event.custom({
          type: 'latexcraft:industrial_vulcanizing',
          primary: 'industrialforegoing:dryrubber',
          catalyst: [
            'latexcraft:carbon_black_dust',
            'latexcraft:vulcanite_dust',
            'minecraft:coal',
            'minecraft:charcoal'
          ],
          fluid_kind: 'any_latex',
          fluid_amount: 250,
          min_heat: 160,
          result: { id: 'latexcraft:vulcanizer_rubber_sheet', count: 3 },
          byproduct: { id: 'latexcraft:vulcanized_rubber', count: 1 },
          byproduct_chance: 0.25,
          cooking_time: 140,
          fe_per_tick: 32,
          experience: 0.55,
          group: 'vulcanizer_rubber_sheet'
        }).id('oalgocraft:latexcraft_omega/if/industrial_vulcanizer/rubber_sheet_from_dryrubber');
      }

      if (allItemsExist([
        'industrialforegoing:dryrubber',
        'latexcraft:vulcanized_rubber',
        'latexcraft:latex_sheet'
      ])) {
        event.custom({
          type: 'latexcraft:industrial_vulcanizing',
          primary: 'industrialforegoing:dryrubber',
          fluid_kind: 'any_latex',
          fluid_amount: 250,
          min_heat: 120,
          result: { id: 'latexcraft:vulcanized_rubber', count: 3 },
          byproduct: { id: 'latexcraft:latex_sheet', count: 1 },
          byproduct_chance: 0.2,
          cooking_time: 120,
          fe_per_tick: 28,
          experience: 0.45,
          group: 'vulcanized_rubber'
        }).id('oalgocraft:latexcraft_omega/if/industrial_vulcanizer/vulcanized_rubber_from_dryrubber');
      }

      if (allItemsExist([
        'industrialforegoing:plastic',
        'latexcraft:vulcanizer_rubber_sheet',
        'latexcraft:latex_sheet'
      ])) {
        event.custom({
          type: 'latexcraft:industrial_vulcanizing',
          primary: 'industrialforegoing:plastic',
          fluid_kind: 'none',
          fluid_amount: 0,
          min_heat: 140,
          result: { id: 'latexcraft:vulcanizer_rubber_sheet', count: 2 },
          byproduct: { id: 'latexcraft:latex_sheet', count: 1 },
          byproduct_chance: 0.25,
          cooking_time: 130,
          fe_per_tick: 28,
          experience: 0.5,
          group: 'vulcanizer_rubber_sheet'
        }).id('oalgocraft:latexcraft_omega/if/industrial_vulcanizer/rubber_sheet_from_plastic');
      }

      if (allItemsExist([
        'industrialforegoing:plastic',
        'latexcraft:vulcanizer_elastomer_plate',
        'latexcraft:latex_sheet',
        'latexcraft:chrome_ferrite_ingot',
        'latexcraft:ferro_polymer_ingot'
      ])) {
        event.custom({
          type: 'latexcraft:industrial_vulcanizing',
          primary: 'industrialforegoing:plastic',
          catalyst: [
            'latexcraft:chrome_ferrite_ingot',
            'latexcraft:ferro_polymer_ingot',
            'minecraft:iron_ingot'
          ],
          fluid_kind: 'any_latex',
          fluid_amount: 500,
          min_heat: 300,
          result: { id: 'latexcraft:vulcanizer_elastomer_plate', count: 1 },
          byproduct: { id: 'latexcraft:latex_sheet', count: 1 },
          byproduct_chance: 0.25,
          cooking_time: 190,
          fe_per_tick: 40,
          experience: 0.8,
          group: 'vulcanizer_elastomer_plate'
        }).id('oalgocraft:latexcraft_omega/if/industrial_vulcanizer/elastomer_plate_from_plastic');
      }

      // 1B. V3 High-Pressure Polymer Extruder — IF plastic & dryrubber extrusion feedstocks
      if (allItemsExist([
        'industrialforegoing:plastic',
        'latexcraft:polymer_extruder_cable',
        'latexcraft:latex_strap',
        'latexcraft:elastium_ingot'
      ])) {
        event.custom({
          type: 'latexcraft:extruding',
          polymer: 'industrialforegoing:plastic',
          core: [
            'minecraft:copper_ingot',
            'minecraft:gold_ingot',
            'minecraft:redstone',
            'latexcraft:elastium_ingot'
          ],
          min_pressure: 180,
          result: { id: 'latexcraft:polymer_extruder_cable', count: 4 },
          byproduct: { id: 'latexcraft:latex_strap', count: 1 },
          byproduct_chance: 0.2,
          extrusion_time: 120,
          fe_per_tick: 32,
          experience: 0.5,
          group: 'polymer_extruder_cable'
        }).id('oalgocraft:latexcraft_omega/if/polymer_extruder/cable_from_plastic');
      }

      if (allItemsExist([
        'industrialforegoing:plastic',
        'latexcraft:polymer_extruder_tubing',
        'latexcraft:rubber_steel_nugget',
        'latexcraft:chrome_ferrite_ingot',
        'latexcraft:rubber_steel_ingot'
      ])) {
        event.custom({
          type: 'latexcraft:extruding',
          polymer: 'industrialforegoing:plastic',
          core: [
            'latexcraft:chrome_ferrite_ingot',
            'latexcraft:rubber_steel_ingot',
            'minecraft:iron_ingot'
          ],
          min_pressure: 300,
          result: { id: 'latexcraft:polymer_extruder_tubing', count: 3 },
          byproduct: { id: 'latexcraft:rubber_steel_nugget', count: 2 },
          byproduct_chance: 0.25,
          extrusion_time: 150,
          fe_per_tick: 40,
          experience: 0.65,
          group: 'polymer_extruder_tubing'
        }).id('oalgocraft:latexcraft_omega/if/polymer_extruder/tubing_from_plastic');
      }

      if (allItemsExist([
        'industrialforegoing:plastic',
        'latexcraft:polymer_extruder_elastic_band'
      ])) {
        event.custom({
          type: 'latexcraft:extruding',
          polymer: 'industrialforegoing:plastic',
          min_pressure: 120,
          result: { id: 'latexcraft:polymer_extruder_elastic_band', count: 3 },
          extrusion_time: 100,
          fe_per_tick: 28,
          experience: 0.4,
          group: 'polymer_extruder_elastic_band'
        }).id('oalgocraft:latexcraft_omega/if/polymer_extruder/elastic_band_from_plastic');
      }

      if (allItemsExist([
        'industrialforegoing:dryrubber',
        'latexcraft:latex_strap',
        'latexcraft:vulcanized_rubber'
      ])) {
        event.custom({
          type: 'latexcraft:extruding',
          polymer: 'industrialforegoing:dryrubber',
          min_pressure: 100,
          result: { id: 'latexcraft:latex_strap', count: 3 },
          byproduct: { id: 'latexcraft:vulcanized_rubber', count: 1 },
          byproduct_chance: 0.15,
          extrusion_time: 100,
          fe_per_tick: 24,
          experience: 0.35,
          group: 'latex_strap'
        }).id('oalgocraft:latexcraft_omega/if/polymer_extruder/strap_from_dryrubber');
      }

      if (allItemsExist([
        'industrialforegoing:dryrubber',
        'latexcraft:filter_cartridge',
        'latexcraft:carbon_black_dust',
        'latexcraft:refined_silicone'
      ])) {
        event.custom({
          type: 'latexcraft:extruding',
          polymer: 'industrialforegoing:dryrubber',
          core: [
            'latexcraft:carbon_black_dust',
            'latexcraft:refined_silicone',
            'minecraft:coal',
            'minecraft:charcoal'
          ],
          min_pressure: 220,
          result: { id: 'latexcraft:filter_cartridge', count: 2 },
          extrusion_time: 130,
          fe_per_tick: 32,
          experience: 0.5,
          group: 'filter_cartridge'
        }).id('oalgocraft:latexcraft_omega/if/polymer_extruder/filter_cartridge_from_dryrubber');
      }

      // 1C. Age 10 IF Dissolution Chamber — Liquid Latex & Vacuum Condenser -> IF Latex/Rubber/Plastic
      //     (Machine itself is Age 10, so ZERO Age 9 -> Age 10 skips; all ratios strictly non-duping.)
      if (allItemsExist([
        'latexcraft:vacuum_condenser_rubber_pearl',
        'latexcraft:liquid_latex_bucket',
        'industrialforegoing:dryrubber',
        'industrialforegoing:latex_bucket'
      ])) {
        event.custom({
          type: 'industrialforegoing:dissolution_chamber',
          input: ['latexcraft:vacuum_condenser_rubber_pearl'],
          inputFluid: { amount: 1000, ingredient: 'latexcraft:liquid_latex' },
          output: { id: 'industrialforegoing:dryrubber', count: 1 },
          outputFluid: { amount: 1000, id: 'industrialforegoing:latex' },
          processingTime: 120
        }).id('oalgocraft:latexcraft_omega/if/dissolution/liquid_latex_to_if_latex');
      }

      if (allItemsExist([
        'latexcraft:vacuum_condenser_mist_canister',
        'industrialforegoing:latex_bucket'
      ])) {
        event.custom({
          type: 'industrialforegoing:dissolution_chamber',
          input: [
            'latexcraft:vacuum_condenser_mist_canister',
            'latexcraft:vacuum_condenser_mist_canister',
            'latexcraft:vacuum_condenser_mist_canister',
            'latexcraft:vacuum_condenser_mist_canister'
          ],
          inputFluid: { amount: 250, ingredient: 'minecraft:water' },
          output: { id: 'minecraft:glass_bottle', count: 4 },
          outputFluid: { amount: 1000, id: 'industrialforegoing:latex' },
          processingTime: 100
        }).id('oalgocraft:latexcraft_omega/if/dissolution/mist_canister_to_if_latex');
      }

      if (allItemsExist([
        'latexcraft:vacuum_condenser_rubber_pearl',
        'industrialforegoing:dryrubber'
      ])) {
        event.custom({
          type: 'industrialforegoing:dissolution_chamber',
          input: [
            'latexcraft:vacuum_condenser_rubber_pearl',
            'latexcraft:vacuum_condenser_rubber_pearl'
          ],
          inputFluid: { amount: 1000, ingredient: 'minecraft:water' },
          output: { id: 'industrialforegoing:dryrubber', count: 1 },
          processingTime: 100
        }).id('oalgocraft:latexcraft_omega/if/dissolution/condenser_pearl_to_dryrubber');
      }

      // Strictly non-duping reverse conversion (max forward 1 plastic -> 3 latex_sheet -> 6 rubber_sheet)
      if (allItemsExist([
        'latexcraft:vulcanizer_rubber_sheet',
        'industrialforegoing:plastic'
      ])) {
        event.custom({
          type: 'industrialforegoing:dissolution_chamber',
          input: [
            'latexcraft:vulcanizer_rubber_sheet',
            'latexcraft:vulcanizer_rubber_sheet',
            'latexcraft:vulcanizer_rubber_sheet',
            'latexcraft:vulcanizer_rubber_sheet',
            'latexcraft:vulcanizer_rubber_sheet',
            'latexcraft:vulcanizer_rubber_sheet'
          ],
          inputFluid: { amount: 500, ingredient: '#c:latex' },
          output: { id: 'industrialforegoing:plastic', count: 1 },
          processingTime: 160
        }).id('oalgocraft:latexcraft_omega/if/dissolution/vulcanizer_sheet_to_plastic');
      }

      // 1D. Age 10 IF Tree Fluid Extractor — harvest IF Latex directly from Latex Dimension trees
      var IF_EXTRACTOR_LOGS = [
        { id: 'latexcraft:latex_tree_log', key: 'latex_tree_log', amount: 6 },
        { id: 'latexcraft:chrome_latex_log', key: 'chrome_latex_log', amount: 6 },
        { id: 'latexcraft:crimson_resin_log', key: 'crimson_resin_log', amount: 7 },
        { id: 'latexcraft:amethyst_bark_log', key: 'amethyst_bark_log', amount: 5 }
      ];
      for (var logIdx = 0; logIdx < IF_EXTRACTOR_LOGS.length; logIdx++) {
        var entry = IF_EXTRACTOR_LOGS[logIdx];
        if (allItemsExist([entry.id, 'industrialforegoing:latex_bucket'])) {
          event.custom({
            type: 'industrialforegoing:fluid_extractor',
            breakChance: 0.01,
            defaultRecipe: false,
            input: entry.id,
            output: { amount: entry.amount, id: 'industrialforegoing:latex' },
            result: 'minecraft:air'
          }).id('oalgocraft:latexcraft_omega/if/fluid_extractor/' + entry.key);
        }
      }

      // 1E. Create + IF Fluid Mixing — IF Latex (Age 10) + Raw Latex Bottle -> LatexCraft Liquid Latex (Age 9)
      if (hasCreate && allItemsExist([
        'industrialforegoing:latex_bucket',
        'latexcraft:liquid_latex_bucket',
        'latexcraft:raw_latex_bottle'
      ])) {
        event.custom({
          type: 'create:mixing',
          ingredients: [
            { ingredient: 'industrialforegoing:latex', amount: 500 },
            'latexcraft:raw_latex_bottle'
          ],
          results: [
            { id: 'latexcraft:liquid_latex', amount: 750 },
            { id: 'minecraft:glass_bottle', count: 1 }
          ]
        }).id('oalgocraft:latexcraft_omega/if_create/mixing/if_latex_to_liquid_latex');
      }
    }

    // -------------------------------------------------------------------------
    // 2. Create Crushing — 18 Uncovered Dimension Ores + 12 V3 Minerals (24 Ores + 6 Raw)
    // -------------------------------------------------------------------------
    if (hasCreate && Item.exists('create:experience_nugget')) {
      var vulcRock = 'latexcraft:vulcanized_cobble';
      var abyssRock = 'latexcraft:vulcanized_basalt';
      var hasRocks = allItemsExist([vulcRock, abyssRock]);

      // 2A. 18 Vulcanized & Abyssal Dimension Ores (vanilla 8 + zinc x 2 rock strata)
      for (var dimIdx = 0; dimIdx < CREATE_DIM_ORES.length; dimIdx++) {
        var ore = CREATE_DIM_ORES[dimIdx];
        var strata = [
          { prefix: 'vulcanized', rock: vulcRock },
          { prefix: 'abyssal', rock: abyssRock }
        ];
        for (var sIdx = 0; sIdx < strata.length; sIdx++) {
          var st = strata[sIdx];
          var oreId = 'latexcraft:' + st.prefix + '_' + ore.key + '_ore';
          if (allItemsExist([oreId, ore.out])) {
            var dimResults = [
              ore.count > 1 ? { id: ore.out, count: ore.count } : { id: ore.out },
              { id: ore.out, chance: ore.bonusChance },
              ore.xpCount > 1
                ? { id: 'create:experience_nugget', count: ore.xpCount, chance: 0.75 }
                : { id: 'create:experience_nugget', chance: 0.75 }
            ];
            if (hasRocks) {
              dimResults.push({ id: st.rock, chance: 0.125 });
            }
            event.custom({
              type: 'create:crushing',
              ingredients: [oreId],
              processing_time: ore.time,
              results: dimResults
            }).id('oalgocraft:latexcraft_omega/create/crushing/' + st.prefix + '_' + ore.key + '_ore');
          }
        }
      }

      // 2B. All 12 New LatexCraft V3 Minerals — 24 Ore Blocks + 6 Raw/Chunk Crushing
      for (var minIdx = 0; minIdx < V3_MINERALS.length; minIdx++) {
        var m = V3_MINERALS[minIdx];
        var oreEntries = [
          { suffix: 'vulcanized', id: m.vulcOre, rock: vulcRock },
          { suffix: 'abyssal', id: m.abyssOre, rock: abyssRock }
        ];
        for (var oeIdx = 0; oeIdx < oreEntries.length; oeIdx++) {
          var oe = oreEntries[oeIdx];
          if (allItemsExist([oe.id, m.oreOut])) {
            var minResults = [
              m.createOreCount > 1 ? { id: m.oreOut, count: m.createOreCount } : { id: m.oreOut },
              { id: m.oreOut, chance: m.createOreBonus },
              m.xpCount > 1
                ? { id: 'create:experience_nugget', count: m.xpCount, chance: 0.75 }
                : { id: 'create:experience_nugget', chance: 0.75 }
            ];
            if (hasRocks) {
              minResults.push({ id: oe.rock, chance: 0.125 });
            }
            event.custom({
              type: 'create:crushing',
              ingredients: [oe.id],
              processing_time: m.createTime,
              results: minResults
            }).id('oalgocraft:latexcraft_omega/create/crushing/mineral_' + oe.suffix + '_' + m.id + '_ore');
          }
        }

        if (m.raw !== null && allItemsExist([m.raw, m.dust])) {
          event.custom({
            type: 'create:crushing',
            ingredients: [m.raw],
            processing_time: 300,
            results: [
              { id: m.dust },
              { id: m.dust, chance: 0.33 },
              { id: 'create:experience_nugget', chance: 0.75 }
            ]
          }).id('oalgocraft:latexcraft_omega/create/crushing/mineral_raw_' + m.id);
        }
      }
    }

    // -------------------------------------------------------------------------
    // 3. Mekanism Enriching & Crushing — All 12 New LatexCraft V3 Minerals
    //    (All 26 dimension ores are already processed via #c:ores/* by Mekanism +
    //    MoreMekanismProcessing; add fallback enriching only if MoreMek is absent.)
    // -------------------------------------------------------------------------
    if (hasMekanism) {
      for (var mekIdx = 0; mekIdx < V3_MINERALS.length; mekIdx++) {
        var mm = V3_MINERALS[mekIdx];

        // 3A. Ore Enriching (#c:ores/<mineral> covers both vulcanized & abyssal strata)
        if (allItemsExist([mm.vulcOre, mm.abyssOre, mm.oreOut])) {
          event.custom({
            type: 'mekanism:enriching',
            experience: mm.mekXp,
            input: { count: 1, ingredient: '#c:ores/' + mm.id },
            output: { id: mm.oreOut, count: mm.mekOreCount }
          }).id('oalgocraft:latexcraft_omega/mekanism/enriching/ore_' + mm.id);
        }

        // 3B. Raw / Chunk Enriching (standard Mekanism 3 -> 4 raw enrichment)
        if (mm.raw !== null && allItemsExist([mm.raw, mm.dust])) {
          event.custom({
            type: 'mekanism:enriching',
            experience: mm.mekXp,
            input: { count: 3, ingredient: mm.raw },
            output: { id: mm.dust, count: 4 }
          }).id('oalgocraft:latexcraft_omega/mekanism/enriching/raw_' + mm.id);
        }

        // 3C. Refined Ingot/Crystal/Gem -> Dust Crushing (strictly 1:1 lossless, zero dupes)
        var crushInput = mm.refined !== null ? mm.refined : mm.raw;
        if (crushInput !== null && allItemsExist([crushInput, mm.dust])) {
          event.custom({
            type: 'mekanism:crushing',
            experience: 0.2,
            input: { count: 1, ingredient: crushInput },
            output: { id: mm.dust, count: 1 }
          }).id('oalgocraft:latexcraft_omega/mekanism/crushing/' + mm.id + '_to_dust');
        }
      }

      // 3D. Fallback Mekanism Enriching for tech dimension ores ONLY if MoreMek is absent
      if (!hasMoreMek) {
        var FALLBACK_TECH_ORES = [
          { key: 'aluminum', out: 'immersiveengineering:dust_aluminum', count: 2 },
          { key: 'nickel', out: 'immersiveengineering:dust_nickel', count: 2 },
          { key: 'platinum', out: 'oritech:platinum_dust', count: 2 },
          { key: 'zinc', out: 'create:crushed_raw_zinc', count: 2 }
        ];
        for (var fbIdx = 0; fbIdx < FALLBACK_TECH_ORES.length; fbIdx++) {
          var t = FALLBACK_TECH_ORES[fbIdx];
          var vOre = 'latexcraft:vulcanized_' + t.key + '_ore';
          var aOre = 'latexcraft:abyssal_' + t.key + '_ore';
          if (allItemsExist([vOre, aOre, t.out])) {
            event.custom({
              type: 'mekanism:enriching',
              experience: 0.35,
              input: { count: 1, ingredient: vOre },
              output: { id: t.out, count: t.count }
            }).id('oalgocraft:latexcraft_omega/mekanism/enriching/fallback_vulcanized_' + t.key + '_ore');
            event.custom({
              type: 'mekanism:enriching',
              experience: 0.35,
              input: { count: 1, ingredient: aOre },
              output: { id: t.out, count: t.count }
            }).id('oalgocraft:latexcraft_omega/mekanism/enriching/fallback_abyssal_' + t.key + '_ore');
          }
        }
      }
    }

    // -------------------------------------------------------------------------
    // 4. Immersive Engineering Crusher & Arc Furnace — All 12 New V3 Minerals
    //    (All 26 vulcanized/abyssal dimension ores already inherit IE's native
    //    #c:ores/* Crusher & Arc Furnace recipes via LatexCraft's #c:ores/* tags.)
    // -------------------------------------------------------------------------
    if (hasIE) {
      for (var ieIdx = 0; ieIdx < V3_MINERALS.length; ieIdx++) {
        var im = V3_MINERALS[ieIdx];

        // 4A. IE Crusher — Ore (#c:ores/<mineral>) -> Dust / Crystal / Gem / Shard
        if (allItemsExist([im.vulcOre, im.abyssOre, im.oreOut])) {
          event.custom({
            type: 'immersiveengineering:crusher',
            energy: im.ieEnergy,
            input: '#c:ores/' + im.id,
            result: { basePredicate: im.oreOut, count: im.ieOreCount }
          }).id('oalgocraft:latexcraft_omega/ie/crusher/ore_' + im.id);
        }

        // 4B. IE Crusher — Raw Metal / Chunk -> 1x Dust + 33.3% Bonus Dust
        if (im.raw !== null && allItemsExist([im.raw, im.dust])) {
          event.custom({
            type: 'immersiveengineering:crusher',
            energy: 6000,
            input: im.raw,
            result: { id: im.dust },
            secondaries: [
              { chance: 0.33333334, output: im.dust }
            ]
          }).id('oalgocraft:latexcraft_omega/ie/crusher/raw_' + im.id);
        }

        // 4C. IE Crusher — Refined Ingot/Crystal/Gem -> 1x Dust (strictly 1:1 lossless)
        if (im.refined !== null && allItemsExist([im.refined, im.dust])) {
          event.custom({
            type: 'immersiveengineering:crusher',
            energy: 3000,
            input: im.refined,
            result: { id: im.dust }
          }).id('oalgocraft:latexcraft_omega/ie/crusher/refined_' + im.id);
        }

        // 4D. IE Arc Furnace — Fast Industrial Smelting for 8 Smeltable V3 Minerals
        if (im.arcSmelt && im.refined !== null && allItemsExist([im.vulcOre, im.abyssOre, im.refined, im.dust])) {
          // Ore -> 2x Ingot/Refined + #c:slag
          event.custom({
            type: 'immersiveengineering:arc_furnace',
            additives: [],
            energy: 102400,
            input: '#c:ores/' + im.id,
            results: [{ id: im.refined, count: 2 }],
            slag: '#c:slag',
            time: 200
          }).id('oalgocraft:latexcraft_omega/ie/arc_furnace/ore_' + im.id);

          // Dust -> 1x Ingot/Refined
          event.custom({
            type: 'immersiveengineering:arc_furnace',
            additives: [],
            energy: 51200,
            input: im.dust,
            results: [{ id: im.refined }],
            time: 100
          }).id('oalgocraft:latexcraft_omega/ie/arc_furnace/dust_' + im.id);

          // Raw Metal -> 1x Ingot + 50% Bonus Ingot
          if (im.raw !== null && im.arcIngotTag !== null && Item.exists(im.raw)) {
            event.custom({
              type: 'immersiveengineering:arc_furnace',
              additives: [],
              energy: 25600,
              input: im.raw,
              results: [im.arcIngotTag],
              secondaries: [
                { chance: 0.5, output: im.arcIngotTag }
              ],
              time: 100
            }).id('oalgocraft:latexcraft_omega/ie/arc_furnace/raw_' + im.id);
          }
        }
      }
    }
  });
})();
