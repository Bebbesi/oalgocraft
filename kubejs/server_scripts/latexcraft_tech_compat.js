// OalgoCraft — LatexCraft Tech-Mod Compatibility (Create, Mekanism, Applied Energistics 2)
// Adds mod- and item-existence-guarded MC 26.4 machine recipes for LatexCraft's core
// materials (vulcanized_rubber, rubber_steel_ingot, obsidian_latex_crystal, processed_latex_orb,
// plus natural sheet/goo/mineral processing) with zero Age-progression bypasses and zero dupe loops.
(function () {
  const hasLatexCraft = Platform.isLoaded('latexcraft');
  if (!hasLatexCraft) {
    return;
  }

  const hasCreate = Platform.isLoaded('create');
  const hasMekanism = Platform.isLoaded('mekanism');
  const hasAE2 = Platform.isLoaded('ae2');

  function allItemsExist(ids) {
    for (let i = 0; i < ids.length; i++) {
      if (!Item.exists(ids[i])) {
        return false;
      }
    }
    return true;
  }

  ServerEvents.recipes(event => {
    // -------------------------------------------------------------------------
    // 1. Create (Age 8 tech + Age 9 LatexCraft => usable once LatexCraft unlocks)
    // -------------------------------------------------------------------------
    if (hasCreate) {
      // 1a. Create Mixing — Heated Vulcanized Rubber from Latex Sheets
      //     2 sheets + 1 coal/charcoal -> 3 vulcanized_rubber (between crafting 1:1 and Vulcanizer 2:1)
      if (allItemsExist(['latexcraft:latex_sheet', 'latexcraft:vulcanized_rubber'])) {
        event.custom({
          type: 'create:mixing',
          heat_requirement: 'heated',
          ingredients: [
            'latexcraft:latex_sheet',
            'latexcraft:latex_sheet',
            '#minecraft:coals'
          ],
          results: [{ id: 'latexcraft:vulcanized_rubber', count: 3 }]
        }).id('oalgocraft:latexcraft_compat/create/mixing/vulcanized_rubber_from_sheets');
      }

      // 1b. Create Mixing — Heated Vulcanized Rubber from Liquid Latex (parity with Vulcanizer fluid recipe)
      //     Accepts #c:latex (LatexCraft liquid latex/goo + optional Industrial Foregoing latex when loaded).
      if (allItemsExist(['latexcraft:liquid_latex_bucket', 'latexcraft:vulcanized_rubber'])) {
        event.custom({
          type: 'create:mixing',
          heat_requirement: 'heated',
          ingredients: [
            { ingredient: '#c:latex', amount: 500 },
            '#minecraft:coals'
          ],
          results: [{ id: 'latexcraft:vulcanized_rubber', count: 3 }]
        }).id('oalgocraft:latexcraft_compat/create/mixing/vulcanized_rubber_from_fluid');
      }

      // 1c. Create Mixing — Heated Rubber-Steel Alloying
      if (allItemsExist(['latexcraft:vulcanized_rubber', 'latexcraft:rubber_steel_ingot'])) {
        event.custom({
          type: 'create:mixing',
          heat_requirement: 'heated',
          ingredients: [
            'latexcraft:vulcanized_rubber',
            'latexcraft:vulcanized_rubber',
            '#c:ingots/iron',
            '#minecraft:coals'
          ],
          results: [{ id: 'latexcraft:rubber_steel_ingot', count: 2 }]
        }).id('oalgocraft:latexcraft_compat/create/mixing/rubber_steel_ingot');
      }

      // 1d. Create Mixing — Superheated Obsidian Latex Crystal (Fortune-safe non-duping ratio)
      if (allItemsExist([
        'latexcraft:rubber_block',
        'minecraft:obsidian',
        'minecraft:amethyst_block',
        'latexcraft:obsidian_latex_crystal'
      ])) {
        event.custom({
          type: 'create:mixing',
          heat_requirement: 'superheated',
          ingredients: [
            'latexcraft:rubber_block',
            'minecraft:obsidian',
            'minecraft:obsidian',
            'minecraft:obsidian',
            'minecraft:obsidian',
            'minecraft:amethyst_block'
          ],
          results: [{ id: 'latexcraft:obsidian_latex_crystal', count: 1 }]
        }).id('oalgocraft:latexcraft_compat/create/mixing/obsidian_latex_crystal');
      }

      // 1e. Create Mixing — Superheated Processed Latex Orb
      //     3 rubber_block (13.5 vulcanized_rubber) + 2 goo + amethyst_shard -> 1 orb
      //     Strictly non-duping vs max orb unpack (1 orb -> 6 sheets -> 12 vulcanized_rubber).
      if (allItemsExist([
        'latexcraft:rubber_block',
        'latexcraft:latex_goo_ball',
        'minecraft:amethyst_shard',
        'latexcraft:processed_latex_orb'
      ])) {
        event.custom({
          type: 'create:mixing',
          heat_requirement: 'superheated',
          ingredients: [
            'latexcraft:rubber_block',
            'latexcraft:rubber_block',
            'latexcraft:rubber_block',
            'latexcraft:latex_goo_ball',
            'latexcraft:latex_goo_ball',
            'minecraft:amethyst_shard'
          ],
          results: [{ id: 'latexcraft:processed_latex_orb', count: 1 }]
        }).id('oalgocraft:latexcraft_compat/create/mixing/processed_latex_orb');
      }

      // 1f. Create Pressing — Rubber Boulder -> 2x Vulcanized Rubber (matches stonecutting ratio)
      if (allItemsExist(['latexcraft:rubber_boulder', 'latexcraft:vulcanized_rubber'])) {
        event.custom({
          type: 'create:pressing',
          ingredients: ['latexcraft:rubber_boulder'],
          results: [{ id: 'latexcraft:vulcanized_rubber', count: 2 }]
        }).id('oalgocraft:latexcraft_compat/create/pressing/vulcanized_rubber_from_boulder');
      }

      // 1g. Create Pressing — Solid Goo Block -> 2x Latex Goo Ball (matches lossless unpack ratio)
      if (allItemsExist(['latexcraft:solid_goo_block', 'latexcraft:latex_goo_ball'])) {
        event.custom({
          type: 'create:pressing',
          ingredients: ['latexcraft:solid_goo_block'],
          results: [{ id: 'latexcraft:latex_goo_ball', count: 2 }]
        }).id('oalgocraft:latexcraft_compat/create/pressing/latex_goo_ball_from_solid_goo_block');
      }

      // 1h. Create Deploying — Coat Steel Ingot with Vulcanized Rubber -> 2x Rubber-Steel Ingot
      if (allItemsExist(['latexcraft:vulcanized_rubber', 'latexcraft:rubber_steel_ingot'])) {
        event.custom({
          type: 'create:deploying',
          ingredients: ['#c:ingots/steel', 'latexcraft:vulcanized_rubber'],
          results: [{ id: 'latexcraft:rubber_steel_ingot', count: 2 }]
        }).id('oalgocraft:latexcraft_compat/create/deploying/rubber_steel_ingot_from_steel');
      }

      // 1i. Create Deploying — Bind Processed Latex Orb onto Crying Obsidian -> Obsidian Latex Crystal
      if (allItemsExist([
        'minecraft:crying_obsidian',
        'latexcraft:processed_latex_orb',
        'latexcraft:obsidian_latex_crystal'
      ])) {
        event.custom({
          type: 'create:deploying',
          ingredients: ['minecraft:crying_obsidian', 'latexcraft:processed_latex_orb'],
          results: [{ id: 'latexcraft:obsidian_latex_crystal', count: 1 }]
        }).id('oalgocraft:latexcraft_compat/create/deploying/obsidian_latex_crystal_from_crying_obsidian');
      }
    }

    // -------------------------------------------------------------------------
    // 2. Mekanism (Age 10+ Enrichment Chamber & Metallurgic Infuser)
    // -------------------------------------------------------------------------
    if (hasMekanism) {
      // 2a. Mekanism Enriching — Rubber Boulder -> 3x Vulcanized Rubber (1.5x worldgen enrichment)
      if (allItemsExist(['latexcraft:rubber_boulder', 'latexcraft:vulcanized_rubber'])) {
        event.custom({
          type: 'mekanism:enriching',
          experience: 0.35,
          input: { count: 1, ingredient: 'latexcraft:rubber_boulder' },
          output: { id: 'latexcraft:vulcanized_rubber', count: 3 }
        }).id('oalgocraft:latexcraft_compat/mekanism/enriching/vulcanized_rubber_from_boulder');
      }

      // 2b. Mekanism Enriching — Raw Latex Bottle -> 2x Latex Sheet (matches Vulcanizer yield)
      if (allItemsExist(['latexcraft:raw_latex_bottle', 'latexcraft:latex_sheet'])) {
        event.custom({
          type: 'mekanism:enriching',
          experience: 0.3,
          input: { count: 1, ingredient: 'latexcraft:raw_latex_bottle' },
          output: { id: 'latexcraft:latex_sheet', count: 2 }
        }).id('oalgocraft:latexcraft_compat/mekanism/enriching/latex_sheet_from_bottle');
      }

      // 2c. Mekanism Enriching — Chrome Mineral Cluster -> 2x Rubber-Steel Nugget
      if (allItemsExist(['latexcraft:chrome_mineral_cluster', 'latexcraft:rubber_steel_nugget'])) {
        event.custom({
          type: 'mekanism:enriching',
          experience: 0.4,
          input: { count: 1, ingredient: 'latexcraft:chrome_mineral_cluster' },
          output: { id: 'latexcraft:rubber_steel_nugget', count: 2 }
        }).id('oalgocraft:latexcraft_compat/mekanism/enriching/rubber_steel_nugget_from_chrome_cluster');
      }

      // 2d. Mekanism Enriching — Metallic Rubber Shale -> 2x Rubber-Steel Nugget
      if (allItemsExist(['latexcraft:metallic_rubber_shale', 'latexcraft:rubber_steel_nugget'])) {
        event.custom({
          type: 'mekanism:enriching',
          experience: 0.35,
          input: { count: 1, ingredient: 'latexcraft:metallic_rubber_shale' },
          output: { id: 'latexcraft:rubber_steel_nugget', count: 2 }
        }).id('oalgocraft:latexcraft_compat/mekanism/enriching/rubber_steel_nugget_from_shale');
      }

      // 2e. Mekanism Metallurgic Infusing — Carbon-Vulcanized Rubber (1 sheet + 10 mB carbon -> 2)
      if (allItemsExist(['latexcraft:latex_sheet', 'latexcraft:vulcanized_rubber'])) {
        event.custom({
          type: 'mekanism:metallurgic_infusing',
          chemical_input: { amount: 10, ingredient: '#mekanism:carbon' },
          experience: 0.35,
          item_input: { count: 1, ingredient: 'latexcraft:latex_sheet' },
          output: { id: 'latexcraft:vulcanized_rubber', count: 2 },
          per_tick_usage: false
        }).id('oalgocraft:latexcraft_compat/mekanism/metallurgic_infusing/vulcanized_rubber');
      }

      // 2f. Mekanism Metallurgic Infusing — Alloy Vulcanized Rubber with Tin -> Rubber-Steel Ingot
      if (allItemsExist(['latexcraft:vulcanized_rubber', 'latexcraft:rubber_steel_ingot'])) {
        event.custom({
          type: 'mekanism:metallurgic_infusing',
          chemical_input: { amount: 20, ingredient: '#mekanism:tin' },
          experience: 0.5,
          item_input: { count: 1, ingredient: 'latexcraft:vulcanized_rubber' },
          output: { id: 'latexcraft:rubber_steel_ingot', count: 1 },
          per_tick_usage: false
        }).id('oalgocraft:latexcraft_compat/mekanism/metallurgic_infusing/rubber_steel_ingot');
      }

      // 2g. Mekanism Metallurgic Infusing — Refined Obsidian + Rubber Block -> Obsidian Latex Crystal
      if (allItemsExist(['latexcraft:rubber_block', 'latexcraft:obsidian_latex_crystal'])) {
        event.custom({
          type: 'mekanism:metallurgic_infusing',
          chemical_input: { amount: 40, ingredient: '#mekanism:refined_obsidian' },
          experience: 0.75,
          item_input: { count: 1, ingredient: 'latexcraft:rubber_block' },
          output: { id: 'latexcraft:obsidian_latex_crystal', count: 1 },
          per_tick_usage: false
        }).id('oalgocraft:latexcraft_compat/mekanism/metallurgic_infusing/obsidian_latex_crystal');
      }

      // 2h. Mekanism Metallurgic Infusing — Diamond + 3x Rubber Block -> Processed Latex Orb
      //     3 rubber_block (13.5 vulcanized_rubber) + 40 mB diamond -> 1 orb (strictly non-duping).
      if (allItemsExist(['latexcraft:rubber_block', 'latexcraft:processed_latex_orb'])) {
        event.custom({
          type: 'mekanism:metallurgic_infusing',
          chemical_input: { amount: 40, ingredient: '#mekanism:diamond' },
          experience: 1.0,
          item_input: { count: 3, ingredient: 'latexcraft:rubber_block' },
          output: { id: 'latexcraft:processed_latex_orb', count: 1 },
          per_tick_usage: false
        }).id('oalgocraft:latexcraft_compat/mekanism/metallurgic_infusing/processed_latex_orb');
      }
    }

    // -------------------------------------------------------------------------
    // 3. Applied Energistics 2 (Age 11+ Inscriber press automation)
    // -------------------------------------------------------------------------
    if (hasAE2) {
      // 3a. AE2 Inscriber — Press Latex Sheets + Coal -> 3x Vulcanized Rubber
      if (allItemsExist(['latexcraft:latex_sheet', 'latexcraft:vulcanized_rubber'])) {
        event.custom({
          type: 'ae2:inscriber',
          ingredients: {
            top: 'latexcraft:latex_sheet',
            middle: '#minecraft:coals',
            bottom: 'latexcraft:latex_sheet'
          },
          mode: 'press',
          result: { id: 'latexcraft:vulcanized_rubber', count: 3 }
        }).id('oalgocraft:latexcraft_compat/ae2/inscriber/vulcanized_rubber');
      }

      // 3b. AE2 Inscriber — Press Vulcanized Rubber + Iron Ingot -> 2x Rubber-Steel Ingot
      if (allItemsExist(['latexcraft:vulcanized_rubber', 'latexcraft:rubber_steel_ingot'])) {
        event.custom({
          type: 'ae2:inscriber',
          ingredients: {
            top: 'latexcraft:vulcanized_rubber',
            middle: '#c:ingots/iron',
            bottom: 'latexcraft:vulcanized_rubber'
          },
          mode: 'press',
          result: { id: 'latexcraft:rubber_steel_ingot', count: 2 }
        }).id('oalgocraft:latexcraft_compat/ae2/inscriber/rubber_steel_ingot');
      }

      // 3c. AE2 Inscriber — Press Crying Obsidian + Fluix Crystal + Rubber Block -> Obsidian Latex Crystal
      if (allItemsExist([
        'minecraft:crying_obsidian',
        'ae2:fluix_crystal',
        'latexcraft:rubber_block',
        'latexcraft:obsidian_latex_crystal'
      ])) {
        event.custom({
          type: 'ae2:inscriber',
          ingredients: {
            top: 'minecraft:crying_obsidian',
            middle: 'ae2:fluix_crystal',
            bottom: 'latexcraft:rubber_block'
          },
          mode: 'press',
          result: { id: 'latexcraft:obsidian_latex_crystal', count: 1 }
        }).id('oalgocraft:latexcraft_compat/ae2/inscriber/obsidian_latex_crystal');
      }

      // 3d. AE2 Inscriber — Compress 2x Rubber Block around Obsidian Latex Crystal -> Processed Latex Orb
      //     9 + 4 = 13 vulcanized_rubber + obsidian + amethyst > 12 max orb rubber unpack (strictly non-duping).
      if (allItemsExist([
        'latexcraft:rubber_block',
        'latexcraft:obsidian_latex_crystal',
        'latexcraft:processed_latex_orb'
      ])) {
        event.custom({
          type: 'ae2:inscriber',
          ingredients: {
            top: 'latexcraft:rubber_block',
            middle: 'latexcraft:obsidian_latex_crystal',
            bottom: 'latexcraft:rubber_block'
          },
          mode: 'press',
          result: { id: 'latexcraft:processed_latex_orb', count: 1 }
        }).id('oalgocraft:latexcraft_compat/ae2/inscriber/processed_latex_orb');
      }
    }
  });
})();
