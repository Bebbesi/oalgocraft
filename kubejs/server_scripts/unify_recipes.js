// OalgoCraft — Recipe Unification (KubeJS 8 on MC 26.4)
// AlmostUnified's built-in recipe unifier never executes on MC 26.4 (RecipeManagerMixin
// was removed from almostunified.mixins.json, and UnificationHelperImpl does not handle
// MC 26.4 string-primitive Ingredient JSON). This script queries AlmostUnified's live
// tag lookup (populated by TagLoaderMixin) with a verified static fallback so:
//   1. Hardcoded item inputs (both canonical and non-canonical variants) become #c:* tags
//      using exact matching ({ match: itemId, exact: true }) so broad tags like #c:ingots
//      are never narrowed.
//   2. Non-canonical recipe outputs are replaced with the single canonical item.

(function () {
  const IGNORED_ITEMS = {
    'spelunkery:raw_magnetite': true,
    'spelunkery:raw_magnetite_block': true,
    'createbigcannons:steel_scrap': true,
    'createbigcannons:bronze_scrap': true,
    'tfmg:rebar': true,
    'magistuarmory:steel_plate': true,
    'oritech:biosteel_ingot': true,
    'cluttered:chiseled_gold_block': true
  };

  // Verified fallback table matching config/almostunified/unification/{materials,minerals}.json
  const FALLBACK_UNIFIED_TAGS = {
    // --- Tin ---
    'c:raw_materials/tin': { canonical: 'bronze:raw_tin', items: ['bronze:raw_tin', 'mekanism:raw_tin'] },
    'c:ingots/tin': { canonical: 'bronze:tin_ingot', items: ['bronze:tin_ingot', 'mekanism:ingot_tin', 'magistuarmory:tin_ingot'] },
    'c:nuggets/tin': { canonical: 'bronze:tin_nugget', items: ['bronze:tin_nugget', 'mekanism:nugget_tin'] },
    'c:storage_blocks/tin': { canonical: 'bronze:tin_block', items: ['bronze:tin_block', 'mekanism:block_tin'] },
    'c:storage_blocks/raw_tin': { canonical: 'bronze:raw_tin_block', items: ['bronze:raw_tin_block', 'mekanism:block_raw_tin'] },
    'c:dusts/tin': { canonical: 'mekanism:dust_tin', items: ['mekanism:dust_tin', 'enderio:powdered_tin'] },

    // --- Bronze ---
    'c:ingots/bronze': { canonical: 'bronze:bronze_ingot', items: ['bronze:bronze_ingot', 'mekanism:ingot_bronze', 'magistuarmory:bronze_ingot'] },
    'c:nuggets/bronze': { canonical: 'bronze:bronze_nugget', items: ['bronze:bronze_nugget', 'mekanism:nugget_bronze'] },
    'c:storage_blocks/bronze': { canonical: 'bronze:bronze_block', items: ['bronze:bronze_block', 'mekanism:block_bronze'] },

    // --- Lead ---
    'c:raw_materials/lead': { canonical: 'mekanism:raw_lead', items: ['mekanism:raw_lead', 'createnuclear:raw_lead', 'eidolon_repraised:raw_lead', 'immersiveengineering:raw_lead'] },
    'c:ingots/lead': { canonical: 'mekanism:ingot_lead', items: ['mekanism:ingot_lead', 'createnuclear:lead_ingot', 'eidolon_repraised:lead_ingot', 'immersiveengineering:ingot_lead'] },
    'c:nuggets/lead': { canonical: 'mekanism:nugget_lead', items: ['mekanism:nugget_lead', 'createnuclear:lead_nugget', 'eidolon_repraised:lead_nugget', 'immersiveengineering:nugget_lead'] },
    'c:storage_blocks/lead': { canonical: 'mekanism:block_lead', items: ['mekanism:block_lead', 'createnuclear:lead_block', 'eidolon_repraised:lead_block', 'immersiveengineering:storage_lead'] },
    'c:storage_blocks/raw_lead': { canonical: 'mekanism:block_raw_lead', items: ['mekanism:block_raw_lead', 'createnuclear:raw_lead_block', 'eidolon_repraised:raw_lead_block', 'immersiveengineering:raw_block_lead'] },
    'c:dusts/lead': { canonical: 'mekanism:dust_lead', items: ['mekanism:dust_lead', 'immersiveengineering:dust_lead'] },

    // --- Silver ---
    'c:raw_materials/silver': { canonical: 'iceandfire:raw_silver', items: ['iceandfire:raw_silver', 'eidolon_repraised:raw_silver', 'immersiveengineering:raw_silver', 'occultism:raw_silver'] },
    'c:ingots/silver': { canonical: 'iceandfire:silver_ingot', items: ['iceandfire:silver_ingot', 'eidolon_repraised:silver_ingot', 'immersiveengineering:ingot_silver', 'magistuarmory:silver_ingot', 'moremekanismprocessing:silver_ingot', 'occultism:silver_ingot'] },
    'c:nuggets/silver': { canonical: 'iceandfire:silver_nugget', items: ['iceandfire:silver_nugget', 'eidolon_repraised:silver_nugget', 'immersiveengineering:nugget_silver', 'moremekanismprocessing:silver_nugget', 'occultism:silver_nugget'] },
    'c:storage_blocks/silver': { canonical: 'iceandfire:silver_block', items: ['iceandfire:silver_block', 'eidolon_repraised:silver_block', 'immersiveengineering:storage_silver', 'occultism:silver_block'] },
    'c:storage_blocks/raw_silver': { canonical: 'iceandfire:raw_silver_block', items: ['iceandfire:raw_silver_block', 'eidolon_repraised:raw_silver_block', 'immersiveengineering:raw_block_silver', 'occultism:raw_silver_block'] },
    'c:dusts/silver': { canonical: 'immersiveengineering:dust_silver', items: ['immersiveengineering:dust_silver', 'moremekanismprocessing:dust_silver', 'occultism:silver_dust'] },

    // --- Steel ---
    'c:ingots/steel': { canonical: 'mekanism:ingot_steel', items: ['mekanism:ingot_steel', 'ad_astra:steel_ingot', 'createnuclear:steel_ingot', 'immersiveengineering:ingot_steel', 'magistuarmory:steel_ingot', 'oritech:steel_ingot', 'tconstruct:steel_ingot'] },
    'c:nuggets/steel': { canonical: 'mekanism:nugget_steel', items: ['mekanism:nugget_steel', 'ad_astra:steel_nugget', 'createnuclear:steel_nugget', 'immersiveengineering:nugget_steel', 'magistuarmory:steel_nugget', 'tconstruct:steel_nugget'] },
    'c:storage_blocks/steel': { canonical: 'mekanism:block_steel', items: ['mekanism:block_steel', 'ad_astra:steel_block', 'createnuclear:steel_block', 'immersiveengineering:storage_steel', 'oritech:steel', 'tconstruct:steel_block'] },
    'c:dusts/steel': { canonical: 'mekanism:dust_steel', items: ['mekanism:dust_steel', 'immersiveengineering:dust_steel', 'oritech:steel_dust'] },
    'c:plates/steel': { canonical: 'immersiveengineering:plate_steel', items: ['immersiveengineering:plate_steel', 'ad_astra:steel_plate'] },
    'c:rods/steel': { canonical: 'immersiveengineering:stick_steel', items: ['immersiveengineering:stick_steel', 'ad_astra:steel_rod'] },

    // --- Uranium ---
    'c:raw_materials/uranium': { canonical: 'mekanism:raw_uranium', items: ['mekanism:raw_uranium', 'alexscaves:uranium', 'bigreactors:raw_yellorium', 'createnuclear:raw_uranium', 'immersiveengineering:raw_uranium', 'oritech:raw_uranium'] },
    'c:ingots/uranium': { canonical: 'mekanism:ingot_uranium', items: ['mekanism:ingot_uranium', 'bigreactors:yellorium_ingot', 'immersiveengineering:ingot_uranium'] },
    'c:nuggets/uranium': { canonical: 'mekanism:nugget_uranium', items: ['mekanism:nugget_uranium', 'alexscaves:uranium_shard', 'immersiveengineering:nugget_uranium'] },
    'c:storage_blocks/uranium': { canonical: 'mekanism:block_uranium', items: ['mekanism:block_uranium', 'alexscaves:block_of_uranium', 'immersiveengineering:storage_uranium'] },
    'c:storage_blocks/raw_uranium': { canonical: 'mekanism:block_raw_uranium', items: ['mekanism:block_raw_uranium', 'bigreactors:raw_yellorium_block', 'createnuclear:raw_uranium_block', 'immersiveengineering:raw_block_uranium', 'oritech:raw_uranium_block'] },
    'c:dusts/uranium': { canonical: 'mekanism:dust_uranium', items: ['mekanism:dust_uranium', 'createnuclear:uranium_powder', 'immersiveengineering:dust_uranium', 'oritech:uranium_dust'] },

    // --- Nickel ---
    'c:raw_materials/nickel': { canonical: 'immersiveengineering:raw_nickel', items: ['immersiveengineering:raw_nickel', 'oritech:raw_nickel'] },
    'c:ingots/nickel': { canonical: 'immersiveengineering:ingot_nickel', items: ['immersiveengineering:ingot_nickel', 'moremekanismprocessing:nickel_ingot', 'oritech:nickel_ingot'] },
    'c:nuggets/nickel': { canonical: 'immersiveengineering:nugget_nickel', items: ['immersiveengineering:nugget_nickel', 'moremekanismprocessing:nickel_nugget', 'oritech:nickel_nugget'] },
    'c:storage_blocks/nickel': { canonical: 'immersiveengineering:storage_nickel', items: ['immersiveengineering:storage_nickel', 'oritech:nickel'] },
    'c:storage_blocks/raw_nickel': { canonical: 'immersiveengineering:raw_block_nickel', items: ['immersiveengineering:raw_block_nickel', 'oritech:raw_nickel_block'] },
    'c:dusts/nickel': { canonical: 'immersiveengineering:dust_nickel', items: ['immersiveengineering:dust_nickel', 'moremekanismprocessing:dust_nickel', 'oritech:nickel_dust'] },

    // --- Aluminum ---
    'c:ingots/aluminum': { canonical: 'immersiveengineering:ingot_aluminum', items: ['immersiveengineering:ingot_aluminum', 'moremekanismprocessing:aluminum_ingot'] },
    'c:nuggets/aluminum': { canonical: 'immersiveengineering:nugget_aluminum', items: ['immersiveengineering:nugget_aluminum', 'moremekanismprocessing:aluminum_nugget'] },
    'c:dusts/aluminum': { canonical: 'immersiveengineering:dust_aluminum', items: ['immersiveengineering:dust_aluminum', 'moremekanismprocessing:dust_aluminum'] },

    // --- Electrum ---
    'c:ingots/electrum': { canonical: 'immersiveengineering:ingot_electrum', items: ['immersiveengineering:ingot_electrum', 'createaddition:electrum_ingot', 'oritech:electrum_ingot'] },
    'c:nuggets/electrum': { canonical: 'immersiveengineering:nugget_electrum', items: ['immersiveengineering:nugget_electrum', 'createaddition:electrum_nugget'] },
    'c:storage_blocks/electrum': { canonical: 'immersiveengineering:storage_electrum', items: ['immersiveengineering:storage_electrum', 'createaddition:electrum_block', 'oritech:electrum'] },
    'c:dusts/electrum': { canonical: 'immersiveengineering:dust_electrum', items: ['immersiveengineering:dust_electrum', 'oritech:electrum_dust'] },
    'c:plates/electrum': { canonical: 'immersiveengineering:plate_electrum', items: ['immersiveengineering:plate_electrum', 'createaddition:electrum_sheet'] },
    'c:rods/electrum': { canonical: 'immersiveposts:stick_electrum', items: ['immersiveposts:stick_electrum', 'createaddition:electrum_rod'] },

    // --- Zinc ---
    'c:ingots/zinc': { canonical: 'create:zinc_ingot', items: ['create:zinc_ingot', 'moremekanismprocessing:zinc_ingot'] },
    'c:nuggets/zinc': { canonical: 'create:zinc_nugget', items: ['create:zinc_nugget', 'moremekanismprocessing:zinc_nugget'] },
    'c:plates/zinc': { canonical: 'createaddition:zinc_sheet', items: ['createaddition:zinc_sheet', 'createcasing:zinc_sheet', 'createdeco:zinc_sheet'] },

    // --- Platinum / Thorium / Cobalt / Magnesium ---
    'c:ingots/platinum': { canonical: 'oritech:platinum_ingot', items: ['oritech:platinum_ingot', 'moremekanismprocessing:platinum_ingot'] },
    'c:nuggets/platinum': { canonical: 'oritech:platinum_nugget', items: ['oritech:platinum_nugget', 'moremekanismprocessing:platinum_nugget'] },
    'c:dusts/platinum': { canonical: 'oritech:platinum_dust', items: ['oritech:platinum_dust', 'moremekanismprocessing:dust_platinum'] },
    'c:ingots/thorium': { canonical: 'createnuclear:thorium_ingot', items: ['createnuclear:thorium_ingot', 'moremekanismprocessing:thorium_ingot'] },
    'c:nuggets/thorium': { canonical: 'createnuclear:thorium_nugget', items: ['createnuclear:thorium_nugget', 'moremekanismprocessing:thorium_nugget'] },
    'c:dusts/thorium': { canonical: 'createnuclear:thorium_dust', items: ['createnuclear:thorium_dust', 'moremekanismprocessing:dust_thorium'] },
    'c:ingots/cobalt': { canonical: 'tconstruct:cobalt_ingot', items: ['tconstruct:cobalt_ingot', 'moremekanismprocessing:cobalt_ingot'] },
    'c:nuggets/cobalt': { canonical: 'tconstruct:cobalt_nugget', items: ['tconstruct:cobalt_nugget', 'moremekanismprocessing:cobalt_nugget'] },
    'c:ingots/magnesium': { canonical: 'immersivetechnology:ingot_magnesium', items: ['immersivetechnology:ingot_magnesium', 'moremekanismprocessing:magnesium_ingot'] },
    'c:dusts/magnesium': { canonical: 'immersivetechnology:dust_magnesium', items: ['immersivetechnology:dust_magnesium', 'moremekanismprocessing:dust_magnesium'] },

    // --- Plutonium / Draconium / Ad Astra / Knightmetal / Bismuth / Silicon ---
    'c:ingots/plutonium': { canonical: 'immersivetechnology:ingot_plutonium', items: ['immersivetechnology:ingot_plutonium', 'bigreactors:blutonium_ingot'] },
    'c:ingots/draconium': { canonical: 'draconicevolution:draconium_ingot', items: ['draconicevolution:draconium_ingot', 'moremekanismprocessing:draconium_ingot'] },
    'c:nuggets/draconium': { canonical: 'draconicevolution:draconium_nugget', items: ['draconicevolution:draconium_nugget', 'moremekanismprocessing:draconium_nugget'] },
    'c:dusts/draconium': { canonical: 'draconicevolution:draconium_dust', items: ['draconicevolution:draconium_dust', 'moremekanismprocessing:dust_draconium'] },
    'c:ingots/desh': { canonical: 'ad_astra:desh_ingot', items: ['ad_astra:desh_ingot', 'moremekanismprocessing:desh_ingot'] },
    'c:nuggets/desh': { canonical: 'ad_astra:desh_nugget', items: ['ad_astra:desh_nugget', 'moremekanismprocessing:desh_nugget'] },
    'c:ingots/ostrum': { canonical: 'ad_astra:ostrum_ingot', items: ['ad_astra:ostrum_ingot', 'moremekanismprocessing:ostrum_ingot'] },
    'c:nuggets/ostrum': { canonical: 'ad_astra:ostrum_nugget', items: ['ad_astra:ostrum_nugget', 'moremekanismprocessing:ostrum_nugget'] },
    'c:ingots/calorite': { canonical: 'ad_astra:calorite_ingot', items: ['ad_astra:calorite_ingot', 'moremekanismprocessing:calorite_ingot'] },
    'c:nuggets/calorite': { canonical: 'ad_astra:calorite_nugget', items: ['ad_astra:calorite_nugget', 'moremekanismprocessing:calorite_nugget'] },
    'c:ingots/knightmetal': { canonical: 'twilightforest:knightmetal_ingot', items: ['twilightforest:knightmetal_ingot', 'tconstruct:knightmetal_ingot'] },
    'c:storage_blocks/knightmetal': { canonical: 'twilightforest:knightmetal_block', items: ['twilightforest:knightmetal_block', 'tconstruct:knightmetal_block'] },
    'c:nuggets/bismuth': { canonical: 'spelunkery:bismuth_nugget', items: ['spelunkery:bismuth_nugget', 'moremekanismprocessing:bismuth_nugget'] },
    'c:storage_blocks/silicon': { canonical: 'oritech:silicon_block', items: ['oritech:silicon_block', 'ae2cs:silicon_block', 'extendedae:silicon_block'] },

    // --- Copper / Iron / Gold / Netherite ---
    'c:nuggets/copper': { canonical: 'minecraft:copper_nugget', items: ['minecraft:copper_nugget', 'create:copper_nugget', 'iceandfire:copper_nugget', 'immersiveengineering:nugget_copper', 'malum:copper_nugget', 'pneumaticcraft:copper_nugget', 'spelunkery:copper_nugget', 'tconstruct:copper_nugget'] },
    'c:plates/copper': { canonical: 'create:copper_sheet', items: ['create:copper_sheet', 'immersiveengineering:plate_copper'] },
    'c:rods/copper': { canonical: 'immersiveposts:stick_copper', items: ['immersiveposts:stick_copper', 'createaddition:copper_rod'] },
    'c:dusts/copper': { canonical: 'immersiveengineering:dust_copper', items: ['immersiveengineering:dust_copper', 'enderio:powdered_copper', 'mekanism:dust_copper', 'occultism:copper_dust', 'oritech:copper_dust'] },

    'c:plates/iron': { canonical: 'create:iron_sheet', items: ['create:iron_sheet', 'ad_astra:iron_plate', 'immersiveengineering:plate_iron'] },
    'c:rods/iron': { canonical: 'immersiveengineering:stick_iron', items: ['immersiveengineering:stick_iron', 'ad_astra:iron_rod', 'createaddition:iron_rod'] },
    'c:dusts/iron': { canonical: 'immersiveengineering:dust_iron', items: ['immersiveengineering:dust_iron', 'enderio:powdered_iron', 'mekanism:dust_iron', 'occultism:iron_dust', 'oritech:iron_dust'] },
    'c:gears/iron': { canonical: 'industrialforegoing:iron_gear', items: ['industrialforegoing:iron_gear', 'enderio:iron_gear'] },

    'c:plates/gold': { canonical: 'create:golden_sheet', items: ['create:golden_sheet', 'immersiveengineering:plate_gold'] },
    'c:rods/gold': { canonical: 'immersiveposts:stick_gold', items: ['immersiveposts:stick_gold', 'createaddition:gold_rod'] },
    'c:dusts/gold': { canonical: 'immersiveengineering:dust_gold', items: ['immersiveengineering:dust_gold', 'enderio:powdered_gold', 'mekanism:dust_gold', 'occultism:gold_dust', 'oritech:gold_dust'] },

    'c:nuggets/netherite': { canonical: 'tconstruct:netherite_nugget', items: ['tconstruct:netherite_nugget', 'immersiveengineering:nugget_netherite'] },
    'c:dusts/netherite': { canonical: 'mekanism:dust_netherite', items: ['mekanism:dust_netherite', 'occultism:netherite_dust'] },

    // --- Mineral Dusts ---
    'c:dusts/amethyst': { canonical: 'moremekanismprocessing:dust_amethyst', items: ['moremekanismprocessing:dust_amethyst', 'occultism:amethyst_dust'] },
    'c:dusts/coal': { canonical: 'oritech:coal_dust', items: ['oritech:coal_dust', 'createnuclear:coal_dust', 'enderio:powdered_coal', 'mekanism:dust_coal'] },
    'c:dusts/diamond': { canonical: 'createaddition:diamond_grit', items: ['createaddition:diamond_grit', 'appflux:diamond_dust', 'mekanism:dust_diamond'] },
    'c:dusts/emerald': { canonical: 'mekanism:dust_emerald', items: ['mekanism:dust_emerald', 'appflux:emerald_dust', 'occultism:emerald_dust'] },
    'c:dusts/lapis': { canonical: 'enderio:powdered_lapis_lazuli', items: ['enderio:powdered_lapis_lazuli', 'mekanism:dust_lapis_lazuli', 'occultism:lapis_dust'] },
    'c:dusts/obsidian': { canonical: 'create:powdered_obsidian', items: ['create:powdered_obsidian', 'enderio:powdered_obsidian', 'mekanism:dust_obsidian', 'occultism:obsidian_dust'] },
    'c:dusts/quartz': { canonical: 'oritech:quartz_dust', items: ['oritech:quartz_dust', 'ae2cs:nether_quartz_dust', 'enderio:powdered_quartz', 'mekanism:dust_quartz'] },
    'c:dusts/salt': { canonical: 'expandeddelight:salt', items: ['expandeddelight:salt', 'culturaldelights:salt', 'immersivetechnology:salt', 'mekanism:salt', 'spelunkery:salt'] },
    'c:dusts/saltpeter': { canonical: 'spelunkery:saltpeter', items: ['spelunkery:saltpeter', 'eternal_starlight:saltpeter_powder', 'immersiveengineering:dust_saltpeter'] },
    'c:dusts/sulfur': { canonical: 'spelunkery:sulfur', items: ['spelunkery:sulfur', 'alexscaves:sulfur_dust', 'eidolon_repraised:sulfur', 'immersiveengineering:dust_sulfur', 'mekanism:dust_sulfur'] }
  };

  function collectUnifiedTags() {
    const result = {};
    let fromAlmostUnified = 0;

    if (typeof AlmostUnified !== 'undefined') {
      try {
        const tags = AlmostUnified.getTags();
        if (tags) {
          tags.forEach(tagId => {
            const targetStack = AlmostUnified.getTagTargetItem(tagId);
            if (!targetStack || targetStack.empty) return;
            const canonicalId = targetStack.id;
            if (!canonicalId || IGNORED_ITEMS[canonicalId] || !Item.exists(canonicalId)) return;

            const entries = AlmostUnified.getTagEntries(tagId);
            if (!entries) return;
            const itemList = [];
            entries.forEach(itemId => {
              if (itemId && !IGNORED_ITEMS[itemId] && Item.exists(itemId)) {
                itemList.push(itemId);
              }
            });

            if (itemList.length > 1) {
              result[tagId] = { canonical: canonicalId, items: itemList };
              fromAlmostUnified++;
            }
          });
        }
      } catch (e) {
        console.warn('[OalgoCraft] unify_recipes: AlmostUnified query failed, using fallback table: ' + e);
      }
    }

    if (fromAlmostUnified > 0) {
      return { tags: result, source: 'AlmostUnified' };
    }

    Object.keys(FALLBACK_UNIFIED_TAGS).forEach(tagId => {
      const def = FALLBACK_UNIFIED_TAGS[tagId];
      if (!Item.exists(def.canonical)) return;
      const validItems = def.items.filter(id => !IGNORED_ITEMS[id] && Item.exists(id));
      if (validItems.length > 1) {
        result[tagId] = { canonical: def.canonical, items: validItems };
      }
    });
    return { tags: result, source: 'fallback' };
  }

  function buildRecipeFilter() {
    const excluded = [];
    if (Platform.isLoaded('cucumber')) {
      excluded.push({ type: 'cucumber:shaped_tag' });
    }
    if (Platform.isLoaded('createmetallurgy')) {
      excluded.push({ type: 'createmetallurgy:casting_in_table' });
      excluded.push({ type: 'createmetallurgy:casting_in_basin' });
    }
    return excluded.length > 0 ? { not: excluded } : {};
  }

  ServerEvents.recipes(event => {
    const collected = collectUnifiedTags();
    const unifiedTags = collected.tags;
    const recipeFilter = buildRecipeFilter();
    const tagIds = Object.keys(unifiedTags);

    let inputReplacements = 0;
    let outputReplacements = 0;

    tagIds.forEach(tagId => {
      const def = unifiedTags[tagId];
      const canonicalId = def.canonical;
      const tagIngredient = '#' + tagId;

      def.items.forEach(itemId => {
        // Replace ALL hardcoded item inputs (canonical + non-canonical) with #c:* tag
        // using exact: true so broad tags like #c:ingots are never narrowed.
        event.replaceInput(recipeFilter, { match: itemId, exact: true }, tagIngredient);
        inputReplacements++;

        // Replace ALL non-canonical recipe outputs with the single canonical item.
        if (itemId !== canonicalId) {
          event.replaceOutput(recipeFilter, itemId, canonicalId);
          outputReplacements++;
        }
      });
    });

    console.info(
      '[OalgoCraft] unify_recipes: unified ' + tagIds.length + ' tags (' +
      inputReplacements + ' input rules, ' + outputReplacements + ' output rules, source=' +
      collected.source + ')'
    );

    // ------------------------------------------------------------------
    // Gear Recipe Deduplication & Conflict Resolution
    // Ensures 1 canonical craftable set per material (Copper -> oalgocraft:copper_*,
    // Bronze -> oalgocraft:bronze_*, Steel -> oalgocraft:medieval_steel_*,
    // Silver -> occultism:silver_*), moves Farmer's Delight / Delightful / TMTED
    // knives to diagonal shape so they never collide with oalgocraft:*_dagger,
    // updates Mekanism Paxel inputs to oalgocraft tools, and resolves remaining
    // gear/tool pattern collisions.
    // ------------------------------------------------------------------

    // 1. Remove duplicate static datapack copies of oalgocraft gear recipes from
    // oalgocraft-core jar (oalgocraft_gear_recipes.js already registers them via KubeJS).
    event.remove({
      id: /^oalgocraft:(primitive|stone|copper|bronze|wrought_iron|medieval_steel|arcane_steel|industrial_steel|voltaic|irradiated|titanium|quantum|celestial_gold|dimensional|abyssal|singularity)_/
    });

    const REMOVED_GEAR_RECIPE_IDS = [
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
      'notreepunchingremastered:tool/copper_pickaxe',
      'notreepunchingremastered:tool/copper_axe',
      'notreepunchingremastered:tool/copper_shovel',
      'notreepunchingremastered:tool/copper_hoe',
      'notreepunchingremastered:tool/copper_sword',
      'notreepunchingremastered:tool/copper_knife',

      // Bronze duplicates (keep oalgocraft:bronze_*)
      'bronze:crafting/bronze_pickaxe',
      'bronze:crafting/bronze_axe',
      'bronze:crafting/bronze_shovel',
      'bronze:crafting/bronze_hoe',
      'bronze:crafting/bronze_sword',
      'bronze:crafting/bronze_spear',
      'bronze:crafting/bronze_helmet',
      'bronze:crafting/bronze_chestplate',
      'bronze:crafting/bronze_leggings',
      'bronze:crafting/bronze_boots',
      'bronze:crafting/compat/crafting/bronze_knife',
      'bronze:crafting/compat/crafting/tin_knife',
      'mekanismtools:bronze/tools/pickaxe',
      'mekanismtools:bronze/tools/axe',
      'mekanismtools:bronze/tools/shovel',
      'mekanismtools:bronze/tools/hoe',
      'mekanismtools:bronze/tools/sword',
      'mekanismtools:bronze/tools/spear',
      'mekanismtools:bronze/armor/helmet',
      'mekanismtools:bronze/armor/chestplate',
      'mekanismtools:bronze/armor/leggings',
      'mekanismtools:bronze/armor/boots',

      // Steel duplicates (keep oalgocraft:medieval_steel_*)
      'mekanismtools:steel/tools/pickaxe',
      'mekanismtools:steel/tools/axe',
      'mekanismtools:steel/tools/shovel',
      'mekanismtools:steel/tools/hoe',
      'mekanismtools:steel/tools/sword',
      'mekanismtools:steel/tools/spear',
      'mekanismtools:steel/armor/helmet',
      'mekanismtools:steel/armor/chestplate',
      'mekanismtools:steel/armor/leggings',
      'mekanismtools:steel/armor/boots',
      'notreepunchingremastered:compat/immersiveengineering/tool/steel_knife',
      'delightful:knives/steel_knife',

      // Silver duplicates (keep occultism:silver_* for Occultism infused gear rituals)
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

      // Remaining duplicate knives (keep farmersdelight / undergardendelight / infusion)
      'notreepunchingremastered:tool/iron_knife',
      'notreepunchingremastered:tool/golden_knife',
      'notreepunchingremastered:tool/diamond_knife',
      'notreepunchingremastered:tool/netherite_knife_smithing',
      'delightful:knives/cloggrum_knife',
      'delightful:knives/froststeel_knife',
      'delightful:knives/utherium_knife',
      'delightful:knives/infused_veridium_knife'
    ];

    REMOVED_GEAR_RECIPE_IDS.forEach(recipeId => {
      event.remove({ id: recipeId });
    });

    // Update Mekanism Paxel recipes to use canonical oalgocraft tools
    ['pickaxe', 'axe', 'shovel'].forEach(kind => {
      event.replaceInput(
        { id: 'mekanismtools:copper_paxel' },
        { match: 'minecraft:copper_' + kind, exact: true },
        'oalgocraft:copper_' + kind
      );
      event.replaceInput(
        { id: 'mekanismtools:bronze/tools/paxel' },
        { match: 'mekanismtools:bronze_' + kind, exact: true },
        'oalgocraft:bronze_' + kind
      );
      event.replaceInput(
        { id: 'mekanismtools:steel/tools/paxel' },
        { match: 'mekanismtools:steel_' + kind, exact: true },
        'oalgocraft:medieval_steel_' + kind
      );
    });

    // Reshape canonical knives to diagonal [' M', 'S '] so they never collide with oalgocraft:*_dagger
    let reshapedCount = 0;
    const DIAGONAL_KNIVES = [
      { id: 'delightful:knives/copper_knife', output: 'delightful:copper_knife', mat: '#c:ingots/copper' },
      { id: 'delightful:knives/bronze_knife', output: 'delightful:bronze_knife', mat: '#c:ingots/bronze' },
      { id: 'tmted:steel_knife', output: 'tmted:steel_knife', mat: '#c:ingots/steel' }
    ];
    DIAGONAL_KNIVES.forEach(entry => {
      if (Item.exists(entry.output)) {
        event.remove({ id: entry.id });
        event.shaped(entry.output, [' M', 'S '], { M: entry.mat, S: '#c:rods/wooden' });
        reshapedCount++;
      }
    });

    // Resolve IE steel boots/leggings vs MagistuArmory knight boots/leggings
    if (Item.exists('immersiveengineering:hemp_fabric')) {
      if (Item.exists('immersiveengineering:armor_steel_boots')) {
        event.remove({ id: 'immersiveengineering:crafting/armor_steel_boots' });
        event.shaped('immersiveengineering:armor_steel_boots', [' H ', 'x x', 'x x'], {
          x: '#c:plates/steel',
          H: 'immersiveengineering:hemp_fabric'
        });
        reshapedCount++;
      }
      if (Item.exists('immersiveengineering:armor_steel_leggings')) {
        event.remove({ id: 'immersiveengineering:crafting/armor_steel_leggings' });
        event.shaped('immersiveengineering:armor_steel_leggings', ['xxx', 'xHx', 'x x'], {
          x: '#c:plates/steel',
          H: 'immersiveengineering:hemp_fabric'
        });
        reshapedCount++;
      }
    }

    // Resolve JEG light_grip vs minecraft:iron_shovel
    if (Item.exists('jeg:light_grip')) {
      event.remove({ id: 'jeg:light_grip' });
      event.shaped('jeg:light_grip', [' S ', ' I ', ' S '], {
        I: '#c:ingots/iron',
        S: '#c:rods/wooden'
      });
      reshapedCount++;
    }

    // Resolve Armor of the Ages bamboo_hat vs Tinkers Construct punji
    if (Item.exists('armoroftheages:bamboo_hat')) {
      event.remove({ id: 'armoroftheages:bamboo_hat' });
      event.shaped('armoroftheages:bamboo_hat', [' B ', 'BSB'], {
        B: 'minecraft:bamboo',
        S: '#c:strings'
      });
      reshapedCount++;
    }

    console.info(
      '[OalgoCraft] unify_recipes: deduplicated ' + REMOVED_GEAR_RECIPE_IDS.length +
      ' gear recipes and reshaped ' + reshapedCount + ' conflicting tools/knives'
    );
  });
})();
