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
    'cluttered:chiseled_gold_block': true,
    'nuclearcraftneohaul:fertile_isotope_uranium_block': true,
    'nuclearcraftneohaul:fertile_isotope_plutonium_block': true,
    'nuclearcraftneohaul:fertile_isotope_neptunium_block': true,
    'latexcraft:molten_foundry_steel_ingot': true,
    'latexcraft:molten_foundry_tempered_plate': true,
    'latexcraft:steel_laminator_armored_plate': true
  };

  // Verified fallback table matching config/almostunified/unification/{materials,minerals}.json
  const FALLBACK_UNIFIED_TAGS = {
    // --- aluminum ---
    'c:dusts/aluminum': { canonical: 'immersiveengineering:dust_aluminum', items: ['immersiveengineering:dust_aluminum', 'moremekanismprocessing:dust_aluminum', 'nuclearcraftneohaul:aluminum_dust'] },
    'c:ingots/aluminum': { canonical: 'immersiveengineering:ingot_aluminum', items: ['immersiveengineering:ingot_aluminum', 'creatingspace:aluminum_ingot', 'moremekanismprocessing:aluminum_ingot', 'nuclearcraftneohaul:aluminum_ingot'] },
    'c:nuggets/aluminum': { canonical: 'immersiveengineering:nugget_aluminum', items: ['immersiveengineering:nugget_aluminum', 'creatingspace:aluminum_nugget', 'moremekanismprocessing:aluminum_nugget'] },
    'c:plates/aluminum': { canonical: 'immersiveengineering:plate_aluminum', items: ['immersiveengineering:plate_aluminum', 'creatingspace:aluminum_sheet'] },
    'c:raw_materials/aluminum': { canonical: 'immersiveengineering:raw_aluminum', items: ['immersiveengineering:raw_aluminum', 'creatingspace:raw_aluminum'] },
    'c:storage_blocks/aluminum': { canonical: 'immersiveengineering:storage_aluminum', items: ['immersiveengineering:storage_aluminum', 'creatingspace:aluminum_block', 'nuclearcraftneohaul:aluminum_block'] },
    'c:storage_blocks/raw_aluminum': { canonical: 'immersiveengineering:raw_block_aluminum', items: ['immersiveengineering:raw_block_aluminum', 'creatingspace:raw_aluminum_block'] },

    // --- amethyst ---
    'c:dusts/amethyst': { canonical: 'moremekanismprocessing:dust_amethyst', items: ['moremekanismprocessing:dust_amethyst', 'occultism:amethyst_dust'] },

    // --- bismuth ---
    'c:dusts/bismuth': { canonical: 'nuclearcraftneohaul:bismuth_dust', items: ['nuclearcraftneohaul:bismuth_dust', 'moremekanismprocessing:dust_bismuth'] },
    'c:nuggets/bismuth': { canonical: 'spelunkery:bismuth_nugget', items: ['spelunkery:bismuth_nugget', 'moremekanismprocessing:bismuth_nugget'] },

    // --- boron ---
    'c:dusts/boron': { canonical: 'nuclearcraftneohaul:boron_dust', items: ['nuclearcraftneohaul:boron_dust', 'moremekanismprocessing:dust_boron'] },
    'c:ingots/boron': { canonical: 'nuclearcraftneohaul:boron_ingot', items: ['nuclearcraftneohaul:boron_ingot', 'moremekanismprocessing:boron_ingot'] },
    'c:nuggets/boron': { canonical: 'nuclearcraftneohaul:boron_nugget', items: ['nuclearcraftneohaul:boron_nugget', 'moremekanismprocessing:boron_nugget'] },

    // --- bronze ---
    'c:ingots/bronze': { canonical: 'bronze:bronze_ingot', items: ['bronze:bronze_ingot', 'mekanism:ingot_bronze', 'nuclearcraftneohaul:bronze_alloy'] },
    'c:nuggets/bronze': { canonical: 'bronze:bronze_nugget', items: ['bronze:bronze_nugget', 'mekanism:nugget_bronze'] },
    'c:storage_blocks/bronze': { canonical: 'bronze:bronze_block', items: ['bronze:bronze_block', 'mekanism:block_bronze'] },

    // --- calorite ---
    'c:ingots/calorite': { canonical: 'ad_astra:calorite_ingot', items: ['ad_astra:calorite_ingot', 'moremekanismprocessing:calorite_ingot'] },
    'c:nuggets/calorite': { canonical: 'ad_astra:calorite_nugget', items: ['ad_astra:calorite_nugget', 'moremekanismprocessing:calorite_nugget'] },

    // --- charcoal ---
    'c:storage_blocks/charcoal': { canonical: 'quark:charcoal_block', items: ['quark:charcoal_block', 'justdirethings:charcoal', 'mekanism:block_charcoal'] },

    // --- coal ---
    'c:dusts/coal': { canonical: 'oritech:coal_dust', items: ['oritech:coal_dust', 'celestech:coal_dust', 'createnuclear:coal_dust', 'enderio:powdered_coal', 'mekanism:dust_coal', 'nuclearcraftneohaul:coal_gem_dust'] },

    // --- cobalt ---
    'c:ingots/cobalt': { canonical: 'tconstruct:cobalt_ingot', items: ['tconstruct:cobalt_ingot', 'creatingspace:cobalt_ingot', 'moremekanismprocessing:cobalt_ingot'] },
    'c:nuggets/cobalt': { canonical: 'tconstruct:cobalt_nugget', items: ['tconstruct:cobalt_nugget', 'creatingspace:cobalt_nugget', 'moremekanismprocessing:cobalt_nugget'] },
    'c:raw_materials/cobalt': { canonical: 'tconstruct:raw_cobalt', items: ['tconstruct:raw_cobalt', 'creatingspace:raw_cobalt'] },
    'c:storage_blocks/cobalt': { canonical: 'tconstruct:cobalt_block', items: ['tconstruct:cobalt_block', 'creatingspace:cobalt_block', 'nuclearcraftneohaul:cobalt_block'] },
    'c:storage_blocks/raw_cobalt': { canonical: 'tconstruct:raw_cobalt_block', items: ['tconstruct:raw_cobalt_block', 'creatingspace:raw_cobalt_block'] },

    // --- copper ---
    'c:dusts/copper': { canonical: 'immersiveengineering:dust_copper', items: ['immersiveengineering:dust_copper', 'appgen:copper_dust', 'celestech:copper_dust', 'enderio:powdered_copper', 'mekanism:dust_copper', 'nuclearcraftneohaul:copper_dust', 'occultism:copper_dust', 'oritech:copper_dust'] },
    'c:nuggets/copper': { canonical: 'minecraft:copper_nugget', items: ['minecraft:copper_nugget', 'create:copper_nugget', 'iceandfire:copper_nugget', 'immersiveengineering:nugget_copper', 'pneumaticcraft:copper_nugget', 'spelunkery:copper_nugget', 'tconstruct:copper_nugget'] },
    'c:plates/copper': { canonical: 'create:copper_sheet', items: ['create:copper_sheet', 'immersiveengineering:plate_copper'] },
    'c:rods/copper': { canonical: 'immersiveposts:stick_copper', items: ['immersiveposts:stick_copper', 'createaddition:copper_rod'] },

    // --- desh ---
    'c:ingots/desh': { canonical: 'ad_astra:desh_ingot', items: ['ad_astra:desh_ingot', 'moremekanismprocessing:desh_ingot'] },
    'c:nuggets/desh': { canonical: 'ad_astra:desh_nugget', items: ['ad_astra:desh_nugget', 'moremekanismprocessing:desh_nugget'] },

    // --- diamond ---
    'c:dusts/diamond': { canonical: 'createaddition:diamond_grit', items: ['createaddition:diamond_grit', 'appflux:diamond_dust', 'celestech:diamond_dust', 'mekanism:dust_diamond', 'nuclearcraftneohaul:diamond_gem_dust'] },

    // --- draconium ---
    'c:dusts/draconium': { canonical: 'draconicevolution:draconium_dust', items: ['draconicevolution:draconium_dust', 'moremekanismprocessing:dust_draconium'] },
    'c:ingots/draconium': { canonical: 'draconicevolution:draconium_ingot', items: ['draconicevolution:draconium_ingot', 'moremekanismprocessing:draconium_ingot'] },
    'c:nuggets/draconium': { canonical: 'draconicevolution:draconium_nugget', items: ['draconicevolution:draconium_nugget', 'moremekanismprocessing:draconium_nugget'] },

    // --- electrum ---
    'c:dusts/electrum': { canonical: 'immersiveengineering:dust_electrum', items: ['immersiveengineering:dust_electrum', 'oritech:electrum_dust'] },
    'c:ingots/electrum': { canonical: 'immersiveengineering:ingot_electrum', items: ['immersiveengineering:ingot_electrum', 'createaddition:electrum_ingot', 'oritech:electrum_ingot'] },
    'c:nuggets/electrum': { canonical: 'immersiveengineering:nugget_electrum', items: ['immersiveengineering:nugget_electrum', 'createaddition:electrum_nugget'] },
    'c:plates/electrum': { canonical: 'immersiveengineering:plate_electrum', items: ['immersiveengineering:plate_electrum', 'createaddition:electrum_sheet'] },
    'c:rods/electrum': { canonical: 'immersiveposts:stick_electrum', items: ['immersiveposts:stick_electrum', 'createaddition:electrum_rod'] },
    'c:storage_blocks/electrum': { canonical: 'immersiveengineering:storage_electrum', items: ['immersiveengineering:storage_electrum', 'createaddition:electrum_block', 'oritech:electrum'] },

    // --- emerald ---
    'c:dusts/emerald': { canonical: 'mekanism:dust_emerald', items: ['mekanism:dust_emerald', 'appflux:emerald_dust', 'celestech:emerald_dust', 'occultism:emerald_dust'] },

    // --- fluorite ---
    'c:dusts/fluorite': { canonical: 'mekanism:dust_fluorite', items: ['mekanism:dust_fluorite', 'nuclearcraftneohaul:fluorite_gem_dust'] },

    // --- gold ---
    'c:dusts/gold': { canonical: 'immersiveengineering:dust_gold', items: ['immersiveengineering:dust_gold', 'appgen:gold_dust', 'celestech:gold_dust', 'enderio:powdered_gold', 'mekanism:dust_gold', 'occultism:gold_dust', 'oritech:gold_dust'] },
    'c:plates/gold': { canonical: 'create:golden_sheet', items: ['create:golden_sheet', 'immersiveengineering:plate_gold'] },
    'c:rods/gold': { canonical: 'immersiveposts:stick_gold', items: ['immersiveposts:stick_gold', 'createaddition:gold_rod'] },

    // --- iron ---
    'c:dusts/iron': { canonical: 'immersiveengineering:dust_iron', items: ['immersiveengineering:dust_iron', 'celestech:iron_dust', 'enderio:powdered_iron', 'mekanism:dust_iron', 'occultism:iron_dust', 'oritech:iron_dust'] },
    'c:gears/iron': { canonical: 'industrialforegoing:iron_gear', items: ['industrialforegoing:iron_gear', 'enderio:iron_gear'] },
    'c:plates/iron': { canonical: 'create:iron_sheet', items: ['create:iron_sheet', 'ad_astra:iron_plate', 'immersiveengineering:plate_iron'] },
    'c:rods/iron': { canonical: 'immersiveengineering:stick_iron', items: ['immersiveengineering:stick_iron', 'ad_astra:iron_rod', 'createaddition:iron_rod'] },

    // --- knightmetal ---
    'c:ingots/knightmetal': { canonical: 'twilightforest:knightmetal_ingot', items: ['twilightforest:knightmetal_ingot', 'tconstruct:knightmetal_ingot'] },
    'c:storage_blocks/knightmetal': { canonical: 'twilightforest:knightmetal_block', items: ['twilightforest:knightmetal_block', 'tconstruct:knightmetal_block'] },

    // --- lapis ---
    'c:dusts/lapis': { canonical: 'enderio:powdered_lapis_lazuli', items: ['enderio:powdered_lapis_lazuli', 'celestech:lapis_dust', 'mekanism:dust_lapis_lazuli', 'occultism:lapis_dust'] },

    // --- lead ---
    'c:dusts/lead': { canonical: 'mekanism:dust_lead', items: ['mekanism:dust_lead', 'immersiveengineering:dust_lead', 'nuclearcraftneohaul:lead_dust'] },
    'c:ingots/lead': { canonical: 'mekanism:ingot_lead', items: ['mekanism:ingot_lead', 'createnuclear:lead_ingot', 'eidolon_repraised:lead_ingot', 'immersiveengineering:ingot_lead', 'nuclearcraftneohaul:lead_ingot'] },
    'c:nuggets/lead': { canonical: 'mekanism:nugget_lead', items: ['mekanism:nugget_lead', 'createnuclear:lead_nugget', 'eidolon_repraised:lead_nugget', 'immersiveengineering:nugget_lead', 'nuclearcraftneohaul:lead_nugget'] },
    'c:raw_materials/lead': { canonical: 'mekanism:raw_lead', items: ['mekanism:raw_lead', 'createnuclear:raw_lead', 'eidolon_repraised:raw_lead', 'immersiveengineering:raw_lead', 'nuclearcraftneohaul:lead_raw'] },
    'c:storage_blocks/lead': { canonical: 'mekanism:block_lead', items: ['mekanism:block_lead', 'createnuclear:lead_block', 'eidolon_repraised:lead_block', 'immersiveengineering:storage_lead', 'nuclearcraftneohaul:lead_block'] },
    'c:storage_blocks/raw_lead': { canonical: 'mekanism:block_raw_lead', items: ['mekanism:block_raw_lead', 'createnuclear:raw_lead_block', 'eidolon_repraised:raw_lead_block', 'immersiveengineering:raw_block_lead', 'nuclearcraftneohaul:raw_lead_block'] },

    // --- lithium ---
    'c:dusts/lithium': { canonical: 'mekanism:dust_lithium', items: ['mekanism:dust_lithium', 'celestech:lithium_dust', 'nuclearcraftneohaul:lithium_dust'] },
    'c:ingots/lithium': { canonical: 'nuclearcraftneohaul:lithium_ingot', items: ['nuclearcraftneohaul:lithium_ingot', 'celestech:lithium_ingot', 'moremekanismprocessing:lithium_ingot'] },
    'c:nuggets/lithium': { canonical: 'nuclearcraftneohaul:lithium_nugget', items: ['nuclearcraftneohaul:lithium_nugget', 'moremekanismprocessing:lithium_nugget'] },
    'c:raw_materials/lithium': { canonical: 'nuclearcraftneohaul:lithium_raw', items: ['nuclearcraftneohaul:lithium_raw', 'celestech:spodumene'] },

    // --- magnesium ---
    'c:dusts/magnesium': { canonical: 'immersivetechnology:dust_magnesium', items: ['immersivetechnology:dust_magnesium', 'moremekanismprocessing:dust_magnesium', 'nuclearcraftneohaul:magnesium_dust'] },
    'c:ingots/magnesium': { canonical: 'immersivetechnology:ingot_magnesium', items: ['immersivetechnology:ingot_magnesium', 'moremekanismprocessing:magnesium_ingot', 'nuclearcraftneohaul:magnesium_ingot'] },
    'c:nuggets/magnesium': { canonical: 'nuclearcraftneohaul:magnesium_nugget', items: ['nuclearcraftneohaul:magnesium_nugget', 'moremekanismprocessing:magnesium_nugget'] },
    'c:raw_materials/magnesium': { canonical: 'immersivetechnology:raw_magnesium', items: ['immersivetechnology:raw_magnesium', 'nuclearcraftneohaul:magnesium_raw'] },
    'c:storage_blocks/magnesium': { canonical: 'immersivetechnology:storage_magnesium', items: ['immersivetechnology:storage_magnesium', 'nuclearcraftneohaul:magnesium_block'] },

    // --- netherite ---
    'c:dusts/netherite': { canonical: 'mekanism:dust_netherite', items: ['mekanism:dust_netherite', 'appgen:netherite_dust', 'occultism:netherite_dust'] },
    'c:nuggets/netherite': { canonical: 'tconstruct:netherite_nugget', items: ['tconstruct:netherite_nugget', 'createdeco:netherite_nugget', 'immersiveengineering:nugget_netherite'] },

    // --- nickel ---
    'c:dusts/nickel': { canonical: 'immersiveengineering:dust_nickel', items: ['immersiveengineering:dust_nickel', 'celestech:nickel_dust', 'moremekanismprocessing:dust_nickel', 'oritech:nickel_dust'] },
    'c:ingots/nickel': { canonical: 'immersiveengineering:ingot_nickel', items: ['immersiveengineering:ingot_nickel', 'celestech:nickel_ingot', 'creatingspace:nickel_ingot', 'moremekanismprocessing:nickel_ingot', 'oritech:nickel_ingot'] },
    'c:nuggets/nickel': { canonical: 'immersiveengineering:nugget_nickel', items: ['immersiveengineering:nugget_nickel', 'creatingspace:nickel_nugget', 'moremekanismprocessing:nickel_nugget', 'oritech:nickel_nugget'] },
    'c:plates/nickel': { canonical: 'immersiveengineering:plate_nickel', items: ['immersiveengineering:plate_nickel', 'celestech:nickel_plate', 'creatingspace:nickel_sheet'] },
    'c:raw_materials/nickel': { canonical: 'immersiveengineering:raw_nickel', items: ['immersiveengineering:raw_nickel', 'celestech:pentlandite', 'creatingspace:raw_nickel', 'oritech:raw_nickel'] },
    'c:storage_blocks/nickel': { canonical: 'immersiveengineering:storage_nickel', items: ['immersiveengineering:storage_nickel', 'creatingspace:nickel_block', 'nuclearcraftneohaul:nickel_block', 'oritech:nickel'] },
    'c:storage_blocks/raw_nickel': { canonical: 'immersiveengineering:raw_block_nickel', items: ['immersiveengineering:raw_block_nickel', 'creatingspace:raw_nickel_block', 'oritech:raw_nickel_block'] },

    // --- obsidian ---
    'c:dusts/obsidian': { canonical: 'create:powdered_obsidian', items: ['create:powdered_obsidian', 'enderio:powdered_obsidian', 'mekanism:dust_obsidian', 'nuclearcraftneohaul:obsidian_gem_dust', 'occultism:obsidian_dust'] },

    // --- ostrum ---
    'c:ingots/ostrum': { canonical: 'ad_astra:ostrum_ingot', items: ['ad_astra:ostrum_ingot', 'moremekanismprocessing:ostrum_ingot'] },
    'c:nuggets/ostrum': { canonical: 'ad_astra:ostrum_nugget', items: ['ad_astra:ostrum_nugget', 'moremekanismprocessing:ostrum_nugget'] },

    // --- palladium ---
    'c:dusts/palladium': { canonical: 'nuclearcraftneohaul:palladium_dust', items: ['nuclearcraftneohaul:palladium_dust', 'moremekanismprocessing:dust_palladium'] },
    'c:ingots/palladium': { canonical: 'nuclearcraftneohaul:palladium_ingot', items: ['nuclearcraftneohaul:palladium_ingot', 'moremekanismprocessing:palladium_ingot'] },

    // --- platinum ---
    'c:dusts/platinum': { canonical: 'oritech:platinum_dust', items: ['oritech:platinum_dust', 'moremekanismprocessing:dust_platinum'] },
    'c:ingots/platinum': { canonical: 'oritech:platinum_ingot', items: ['oritech:platinum_ingot', 'moremekanismprocessing:platinum_ingot'] },
    'c:nuggets/platinum': { canonical: 'oritech:platinum_nugget', items: ['oritech:platinum_nugget', 'moremekanismprocessing:platinum_nugget'] },
    'c:storage_blocks/platinum': { canonical: 'oritech:platinum', items: ['oritech:platinum', 'nuclearcraftneohaul:platinum_block'] },

    // --- plutonium ---
    'c:ingots/plutonium': { canonical: 'immersivetechnology:ingot_plutonium', items: ['immersivetechnology:ingot_plutonium', 'bigreactors:blutonium_ingot', 'createatomic:plutonium_ingot'] },

    // --- quartz ---
    'c:dusts/quartz': { canonical: 'oritech:quartz_dust', items: ['oritech:quartz_dust', 'ae2cs:nether_quartz_dust', 'celestech:quartz_dust', 'enderio:powdered_quartz', 'mekanism:dust_quartz', 'nuclearcraftneohaul:quartz_gem_dust'] },

    // --- salt ---
    'c:dusts/salt': { canonical: 'expandeddelight:salt', items: ['expandeddelight:salt', 'createfood:salt', 'culturaldelights:salt', 'garnished:crushed_salt', 'immersivetechnology:salt', 'meadow:alpine_salt', 'mekanism:salt', 'spelunkery:salt'] },

    // --- saltpeter ---
    'c:dusts/saltpeter': { canonical: 'spelunkery:saltpeter', items: ['spelunkery:saltpeter', 'eternal_starlight:saltpeter_powder', 'immersiveengineering:dust_saltpeter'] },
    'c:storage_blocks/saltpeter': { canonical: 'spelunkery:saltpeter_block', items: ['spelunkery:saltpeter_block', 'eternal_starlight:saltpeter_block'] },

    // --- silicon ---
    'c:storage_blocks/silicon': { canonical: 'oritech:silicon_block', items: ['oritech:silicon_block', 'ae2cs:silicon_block', 'extendedae:silicon_block'] },

    // --- silver ---
    'c:dusts/silver': { canonical: 'immersiveengineering:dust_silver', items: ['immersiveengineering:dust_silver', 'mekmm:dust_silver', 'moremekanismprocessing:dust_silver', 'nuclearcraftneohaul:silver_dust', 'occultism:silver_dust'] },
    'c:ingots/silver': { canonical: 'iceandfire:silver_ingot', items: ['iceandfire:silver_ingot', 'eidolon_repraised:silver_ingot', 'immersiveengineering:ingot_silver', 'mekmm:ingot_silver', 'moremekanismprocessing:silver_ingot', 'nuclearcraftneohaul:silver_ingot', 'occultism:silver_ingot'] },
    'c:nuggets/silver': { canonical: 'iceandfire:silver_nugget', items: ['iceandfire:silver_nugget', 'eidolon_repraised:silver_nugget', 'immersiveengineering:nugget_silver', 'mekmm:nugget_silver', 'moremekanismprocessing:silver_nugget', 'occultism:silver_nugget'] },
    'c:raw_materials/silver': { canonical: 'iceandfire:raw_silver', items: ['iceandfire:raw_silver', 'eidolon_repraised:raw_silver', 'immersiveengineering:raw_silver', 'mekmm:raw_silver', 'occultism:raw_silver'] },
    'c:storage_blocks/raw_silver': { canonical: 'iceandfire:raw_silver_block', items: ['iceandfire:raw_silver_block', 'eidolon_repraised:raw_silver_block', 'immersiveengineering:raw_block_silver', 'mekmm:block_raw_silver', 'occultism:raw_silver_block'] },
    'c:storage_blocks/silver': { canonical: 'iceandfire:silver_block', items: ['iceandfire:silver_block', 'eidolon_repraised:silver_block', 'immersiveengineering:storage_silver', 'mekmm:block_silver', 'nuclearcraftneohaul:silver_block', 'occultism:silver_block'] },

    // --- steel ---
    'c:dusts/steel': { canonical: 'mekanism:dust_steel', items: ['mekanism:dust_steel', 'immersiveengineering:dust_steel', 'oritech:steel_dust'] },
    'c:ingots/steel': { canonical: 'mekanism:ingot_steel', items: ['mekanism:ingot_steel', 'ad_astra:steel_ingot', 'celestech:steel_ingot', 'createnuclear:steel_ingot', 'immersiveengineering:ingot_steel', 'magistuarmory:steel_ingot', 'nuclearcraftneohaul:steel_alloy', 'oritech:steel_ingot', 'tconstruct:steel_ingot'] },
    'c:nuggets/steel': { canonical: 'mekanism:nugget_steel', items: ['mekanism:nugget_steel', 'ad_astra:steel_nugget', 'createnuclear:steel_nugget', 'immersiveengineering:nugget_steel', 'magistuarmory:steel_nugget', 'tconstruct:steel_nugget'] },
    'c:plates/steel': { canonical: 'immersiveengineering:plate_steel', items: ['immersiveengineering:plate_steel', 'ad_astra:steel_plate', 'celestech:steel_plate'] },
    'c:rods/steel': { canonical: 'immersiveengineering:stick_steel', items: ['immersiveengineering:stick_steel', 'ad_astra:steel_rod'] },
    'c:storage_blocks/steel': { canonical: 'mekanism:block_steel', items: ['mekanism:block_steel', 'ad_astra:steel_block', 'createnuclear:steel_block', 'immersiveengineering:storage_steel', 'oritech:steel', 'tconstruct:steel_block'] },

    // --- sulfur ---
    'c:dusts/sulfur': { canonical: 'spelunkery:sulfur', items: ['spelunkery:sulfur', 'alexscaves:sulfur_dust', 'eidolon_repraised:sulfur', 'immersiveengineering:dust_sulfur', 'mekanism:dust_sulfur', 'nuclearcraftneohaul:sulfur_gem_dust'] },

    // --- thorium ---
    'c:dusts/thorium': { canonical: 'createnuclear:thorium_dust', items: ['createnuclear:thorium_dust', 'moremekanismprocessing:dust_thorium', 'nuclearcraftneohaul:thorium_dust'] },
    'c:ingots/thorium': { canonical: 'createnuclear:thorium_ingot', items: ['createnuclear:thorium_ingot', 'moremekanismprocessing:thorium_ingot', 'nuclearcraftneohaul:thorium_ingot'] },
    'c:nuggets/thorium': { canonical: 'createnuclear:thorium_nugget', items: ['createnuclear:thorium_nugget', 'moremekanismprocessing:thorium_nugget', 'nuclearcraftneohaul:thorium_nugget'] },
    'c:raw_materials/thorium': { canonical: 'createnuclear:raw_thorium', items: ['createnuclear:raw_thorium', 'nuclearcraftneohaul:thorium_raw'] },
    'c:storage_blocks/raw_thorium': { canonical: 'createnuclear:raw_thorium_block', items: ['createnuclear:raw_thorium_block', 'nuclearcraftneohaul:raw_thorium_block'] },
    'c:storage_blocks/thorium': { canonical: 'createnuclear:thorium_block', items: ['createnuclear:thorium_block', 'nuclearcraftneohaul:thorium_block'] },

    // --- tin ---
    'c:dusts/tin': { canonical: 'mekanism:dust_tin', items: ['mekanism:dust_tin', 'enderio:powdered_tin', 'nuclearcraftneohaul:tin_dust'] },
    'c:ingots/tin': { canonical: 'bronze:tin_ingot', items: ['bronze:tin_ingot', 'mekanism:ingot_tin', 'nuclearcraftneohaul:tin_ingot'] },
    'c:nuggets/tin': { canonical: 'bronze:tin_nugget', items: ['bronze:tin_nugget', 'mekanism:nugget_tin', 'nuclearcraftneohaul:tin_nugget'] },
    'c:raw_materials/tin': { canonical: 'bronze:raw_tin', items: ['bronze:raw_tin', 'mekanism:raw_tin', 'nuclearcraftneohaul:tin_raw'] },
    'c:storage_blocks/raw_tin': { canonical: 'bronze:raw_tin_block', items: ['bronze:raw_tin_block', 'mekanism:block_raw_tin', 'nuclearcraftneohaul:raw_tin_block'] },
    'c:storage_blocks/tin': { canonical: 'bronze:tin_block', items: ['bronze:tin_block', 'mekanism:block_tin', 'nuclearcraftneohaul:tin_block'] },

    // --- titanium ---
    'c:ingots/titanium': { canonical: 'celestech:titanium_ingot', items: ['celestech:titanium_ingot', 'moremekanismprocessing:titanium_ingot'] },

    // --- uranium ---
    'c:dusts/uranium': { canonical: 'mekanism:dust_uranium', items: ['mekanism:dust_uranium', 'createnuclear:uranium_powder', 'immersiveengineering:dust_uranium', 'nuclearcraftneohaul:uranium_dust', 'oritech:uranium_dust'] },
    'c:ingots/uranium': { canonical: 'mekanism:ingot_uranium', items: ['mekanism:ingot_uranium', 'bigreactors:yellorium_ingot', 'createatomic:uranium_ingot', 'immersiveengineering:ingot_uranium', 'nuclearcraftneohaul:uranium_ingot'] },
    'c:nuggets/uranium': { canonical: 'mekanism:nugget_uranium', items: ['mekanism:nugget_uranium', 'alexscaves:uranium_shard', 'createatomic:uranium_nugget', 'immersiveengineering:nugget_uranium', 'nuclearcraftneohaul:uranium_nugget'] },
    'c:raw_materials/uranium': { canonical: 'mekanism:raw_uranium', items: ['mekanism:raw_uranium', 'alexscaves:uranium', 'bigreactors:raw_yellorium', 'createatomic:raw_uranium', 'createnuclear:raw_uranium', 'immersiveengineering:raw_uranium', 'nuclearcraftneohaul:uranium_raw', 'oritech:raw_uranium'] },
    'c:storage_blocks/raw_uranium': { canonical: 'mekanism:block_raw_uranium', items: ['mekanism:block_raw_uranium', 'bigreactors:raw_yellorium_block', 'createatomic:raw_uranium_block', 'createnuclear:raw_uranium_block', 'immersiveengineering:raw_block_uranium', 'nuclearcraftneohaul:raw_uranium_block', 'oritech:raw_uranium_block'] },
    'c:storage_blocks/uranium': { canonical: 'mekanism:block_uranium', items: ['mekanism:block_uranium', 'alexscaves:block_of_uranium', 'createatomic:uranium_block', 'immersiveengineering:storage_uranium', 'nuclearcraftneohaul:uranium_block'] },

    // --- zinc ---
    'c:ingots/zinc': { canonical: 'create:zinc_ingot', items: ['create:zinc_ingot', 'moremekanismprocessing:zinc_ingot'] },
    'c:nuggets/zinc': { canonical: 'create:zinc_nugget', items: ['create:zinc_nugget', 'moremekanismprocessing:zinc_nugget'] },
    'c:plates/zinc': { canonical: 'createaddition:zinc_sheet', items: ['createaddition:zinc_sheet', 'createcasing:zinc_sheet', 'createdeco:zinc_sheet'] }
  };

  function getAlmostUnifiedApi() {
    if (typeof AlmostUnified !== 'undefined') return AlmostUnified;
    try {
      return Java.loadClass('com.almostreliable.unified.compat.kube.AlmostKube');
    } catch (e) {
      return null;
    }
  }

  var IdentifierClass = null;
  var AlmostUnifiedApi = null;
  var ItemStackClass = null;
  var IngredientClass = null;
  var SizedIngredientClass = null;
  var ListClass = null;
  var OptionalClass = null;
  var IdentityHashMapClass = null;
  try {
    IdentifierClass = Java.loadClass('net.minecraft.resources.Identifier');
  } catch (e) {
    IdentifierClass = null;
  }
  try {
    AlmostUnifiedApi = Java.loadClass('com.almostreliable.unified.api.AlmostUnified');
  } catch (e) {
    AlmostUnifiedApi = null;
  }
  try {
    ItemStackClass = Java.loadClass('net.minecraft.world.item.ItemStack');
    IngredientClass = Java.loadClass('net.minecraft.world.item.crafting.Ingredient');
    SizedIngredientClass = Java.loadClass('net.neoforged.neoforge.common.crafting.SizedIngredient');
    ListClass = Java.loadClass('java.util.List');
    OptionalClass = Java.loadClass('java.util.Optional');
    IdentityHashMapClass = Java.loadClass('java.util.IdentityHashMap');
  } catch (e) {
    ItemStackClass = null;
    IngredientClass = null;
    SizedIngredientClass = null;
    ListClass = null;
    OptionalClass = null;
    IdentityHashMapClass = null;
  }

  function isAlmostUnifiedReady() {
    try {
      return AlmostUnifiedApi === null || !AlmostUnifiedApi.INSTANCE || AlmostUnifiedApi.INSTANCE.isRuntimeLoaded();
    } catch (e) {
      return false;
    }
  }

  function parseTagKey(tagId) {
    return IdentifierClass !== null ? IdentifierClass.parse(tagId) : tagId;
  }

  const SAFE_JAVA_CLASS_NAMES = {
    'java.lang.String': true,
    'java.lang.Integer': true,
    'java.lang.Long': true,
    'java.lang.Float': true,
    'java.lang.Double': true,
    'java.lang.Short': true,
    'java.lang.Byte': true,
    'java.lang.Boolean': true,
    'java.lang.Character': true,
    'net.minecraft.resources.Identifier': true,
    'net.minecraft.resources.ResourceKey': true,
    'net.minecraft.tags.TagKey': true
  };

  function getCachedItem(itemId, itemCache) {
    var cached = itemCache[itemId];
    if (cached !== undefined) return cached === false ? null : cached;
    if (!Item.exists(itemId)) {
      itemCache[itemId] = false;
      return null;
    }
    cached = Item.getItem(itemId);
    if (cached === null || cached === undefined) {
      itemCache[itemId] = false;
      return null;
    }
    itemCache[itemId] = cached;
    return cached;
  }

  function collectUnifiedTags(itemCache) {
    var result = {};
    var fromAlmostUnified = 0;
    var au = getAlmostUnifiedApi();
    var tags, fallbackTagIds, i, j, tagId, def, validItems, id;

    if (au !== null) {
      if (!isAlmostUnifiedReady()) {
        console.info('[OalgoCraft] unify_recipes: AlmostUnified runtime not yet loaded during recipe reload, using fallback table');
      } else {
        try {
          tags = au.getTags();
          if (tags) {
            tags.forEach(auTagId => {
              var key = parseTagKey(auTagId);
              var targetStack = au.getTagTargetItem(key);
              var canonicalId, entries, itemList;
              if (!targetStack || targetStack.empty) return;
              canonicalId = targetStack.id;
              if (!canonicalId || IGNORED_ITEMS[canonicalId] || getCachedItem(canonicalId, itemCache) === null) return;

              entries = au.getTagEntries(key);
              if (!entries) return;
              itemList = [];
              entries.forEach(itemId => {
                if (itemId && !IGNORED_ITEMS[itemId] && getCachedItem(itemId, itemCache) !== null) {
                  itemList.push(itemId);
                }
              });

              if (itemList.length > 1) {
                result[auTagId] = { canonical: canonicalId, items: itemList };
                fromAlmostUnified++;
              }
            });
          }
        } catch (e) {
          console.info('[OalgoCraft] unify_recipes: AlmostUnified runtime unavailable during recipe reload, using fallback table: ' + e);
        }
      }
    }

    if (fromAlmostUnified > 0) {
      return { tags: result, source: 'AlmostUnified' };
    }

    fallbackTagIds = Object.keys(FALLBACK_UNIFIED_TAGS);
    for (i = 0; i < fallbackTagIds.length; i++) {
      tagId = fallbackTagIds[i];
      def = FALLBACK_UNIFIED_TAGS[tagId];
      if (getCachedItem(def.canonical, itemCache) === null) continue;
      validItems = [];
      for (j = 0; j < def.items.length; j++) {
        id = def.items[j];
        if (!IGNORED_ITEMS[id] && getCachedItem(id, itemCache) !== null) {
          validItems.push(id);
        }
      }
      if (validItems.length > 1) {
        result[tagId] = { canonical: def.canonical, items: validItems };
      }
    }
    return { tags: result, source: 'fallback' };
  }

  function buildExcludedTypes() {
    var map = {};
    if (Platform.isLoaded('cucumber')) {
      map['cucumber:shaped_tag'] = true;
    }
    if (Platform.isLoaded('createmetallurgy')) {
      map['createmetallurgy:casting_in_table'] = true;
      map['createmetallurgy:casting_in_basin'] = true;
    }
    if (Platform.isLoaded('malum')) {
      // Malum custom recipe schemas (geas_types / validItems) cannot be round-tripped by KubeJS
      map['malum:soul_binding'] = true;
      map['malum:spirit_repair'] = true;
    }
    if (Platform.isLoaded('xenoflux')) {
      // XenoFlux custom recipe schemas cannot be round-tripped by KubeJS
      map['xenoflux:thermal_process'] = true;
      map['xenoflux:material_science'] = true;
    }
    return map;
  }

  function buildRecipeFilter() {
    var excluded = [];
    if (Platform.isLoaded('cucumber')) {
      excluded.push({ type: 'cucumber:shaped_tag' });
    }
    if (Platform.isLoaded('createmetallurgy')) {
      excluded.push({ type: 'createmetallurgy:casting_in_table' });
      excluded.push({ type: 'createmetallurgy:casting_in_basin' });
    }
    if (Platform.isLoaded('malum')) {
      // Malum custom recipe schemas (geas_types / validItems) cannot be round-tripped by KubeJS
      excluded.push({ type: 'malum:soul_binding' });
      excluded.push({ type: 'malum:spirit_repair' });
    }
    if (Platform.isLoaded('xenoflux')) {
      // XenoFlux custom recipe schemas cannot be round-tripped by KubeJS
      excluded.push({ type: 'xenoflux:thermal_process' });
      excluded.push({ type: 'xenoflux:material_science' });
    }
    return excluded.length > 0 ? { not: excluded } : {};
  }

  function escapeRegexNamespace(ns) {
    return ns.replace(/\./g, '\\.');
  }

  // Returns false if value contains a custom Ingredient or unrecognized component type
  // so caller falls back cleanly to recipe.json scanning for that single recipe.
  function collectItemsFromValue(val, itemToId, seenMap, gen, hitBuf, isInput) {
    var t, id, values, holder, i, n, cls;
    if (val === null || val === undefined) return true;
    t = typeof val;
    if (t === 'string' || t === 'number' || t === 'boolean') return true;
    if (IdentifierClass !== null && val instanceof IdentifierClass) return true;
    if (val instanceof ItemStackClass) {
      if (!val.isEmpty()) {
        id = itemToId.get(val.getItem());
        if (id != null && seenMap[id] !== gen) {
          seenMap[id] = gen;
          hitBuf.push(id);
        }
      }
      return true;
    }
    if (val instanceof IngredientClass) {
      if (!isInput) return false;
      if (val.isEmpty()) return true;
      if (val.isCustom()) return false;
      values = val.getValues();
      if (values != null && values.size() === 1) {
        holder = values.get(0);
        if (holder != null) {
          id = itemToId.get(holder.value());
          if (id != null && seenMap[id] !== gen) {
            seenMap[id] = gen;
            hitBuf.push(id);
          }
        }
      }
      return true;
    }
    if (val instanceof SizedIngredientClass) {
      return collectItemsFromValue(val.ingredient(), itemToId, seenMap, gen, hitBuf, isInput);
    }
    if (val instanceof ListClass) {
      for (i = 0, n = val.size(); i < n; i++) {
        if (!collectItemsFromValue(val.get(i), itemToId, seenMap, gen, hitBuf, isInput)) return false;
      }
      return true;
    }
    if (val instanceof OptionalClass) {
      if (val.isPresent()) {
        return collectItemsFromValue(val.get(), itemToId, seenMap, gen, hitBuf, isInput);
      }
      return true;
    }
    if (Array.isArray(val)) {
      for (i = 0; i < val.length; i++) {
        if (!collectItemsFromValue(val[i], itemToId, seenMap, gen, hitBuf, isInput)) return false;
      }
      return true;
    }
    if (typeof val.getClass === 'function') {
      cls = val.getClass();
      if (cls.isArray()) {
        for (i = 0; i < val.length; i++) {
          if (!collectItemsFromValue(val[i], itemToId, seenMap, gen, hitBuf, isInput)) return false;
        }
        return true;
      }
      if (SAFE_JAVA_CLASS_NAMES[cls.getName()] || cls.isEnum()) {
        return true;
      }
    }
    return false;
  }

  function scanJsonForMatches(rawJson, itemRegex, idMap, seenMap, gen, hitBuf) {
    var m, id;
    itemRegex.lastIndex = 0;
    while ((m = itemRegex.exec(rawJson)) !== null) {
      if (m.index > 0 && rawJson.charCodeAt(m.index - 1) === 35) continue; // skip '#' tag refs
      id = m[0];
      if (idMap[id] !== undefined && seenMap[id] !== gen) {
        seenMap[id] = gen;
        hitBuf.push(id);
      }
    }
  }

  ServerEvents.recipes(event => {
    var itemCache = {};
    var collected = collectUnifiedTags(itemCache);
    var unifiedTags = collected.tags;
    var tagIds = Object.keys(unifiedTags);
    var inputReplacements = 0;
    var outputReplacements = 0;
    var recipeFilter, i, j, tagId, def, canonicalId, tagIngredient, itemId, itemObj, colon;
    var excludedTypes, inputItemToId, outputItemToId, inputIdToTag, inputMatchArgs, outputIdToCanonical, namespaces;
    var nsKeys, nsPattern, unifiedItemRegex;
    var pendingInputs, pendingOutputs, unscannableInputIds, unscannableOutputIds;
    var inSeen, outSeen, inBuf, outBuf, scanGen;
    var rid, inIds, outIds, idFilter;

    if (ItemStackClass === null || IngredientClass === null || SizedIngredientClass === null ||
        ListClass === null || OptionalClass === null || IdentityHashMapClass === null) {
      recipeFilter = buildRecipeFilter();
      for (i = 0; i < tagIds.length; i++) {
        tagId = tagIds[i];
        def = unifiedTags[tagId];
        canonicalId = def.canonical;
        tagIngredient = '#' + tagId;
        for (j = 0; j < def.items.length; j++) {
          itemId = def.items[j];
          event.replaceInput(recipeFilter, { match: itemId, exact: true }, tagIngredient);
          inputReplacements++;
          if (itemId !== canonicalId) {
            event.replaceOutput(recipeFilter, itemId, canonicalId);
            outputReplacements++;
          }
        }
      }
      console.info(
        '[OalgoCraft] unify_recipes: unified ' + tagIds.length + ' tags (' +
        inputReplacements + ' input rules, ' + outputReplacements + ' output rules, source=' +
        collected.source + ', mode=fallback-multi)'
      );
      return;
    }

    // Build O(1) lookup tables once so we scan all recipes in a SINGLE pass instead of
    // issuing 725 replaceInput/replaceOutput calls that fan out over alwaysInputs/alwaysOutputs.
    excludedTypes = buildExcludedTypes();
    inputItemToId = new IdentityHashMapClass(512);
    outputItemToId = new IdentityHashMapClass(512);
    inputIdToTag = {};
    inputMatchArgs = {};
    outputIdToCanonical = {};
    namespaces = {};

    for (i = 0; i < tagIds.length; i++) {
      tagId = tagIds[i];
      def = unifiedTags[tagId];
      canonicalId = def.canonical;
      tagIngredient = '#' + tagId;

      for (j = 0; j < def.items.length; j++) {
        itemId = def.items[j];
        itemObj = getCachedItem(itemId, itemCache);
        if (itemObj === null) continue;

        inputItemToId.put(itemObj, itemId);
        inputIdToTag[itemId] = tagIngredient;
        inputMatchArgs[itemId] = { match: itemId, exact: true };
        inputReplacements++;

        colon = itemId.indexOf(':');
        if (colon > 0) {
          namespaces[itemId.substring(0, colon)] = true;
        }

        if (itemId !== canonicalId) {
          outputItemToId.put(itemObj, itemId);
          outputIdToCanonical[itemId] = canonicalId;
          outputReplacements++;
        }
      }
    }

    nsKeys = Object.keys(namespaces);
    nsPattern = [];
    for (i = 0; i < nsKeys.length; i++) {
      nsPattern.push(escapeRegexNamespace(nsKeys[i]));
    }
    unifiedItemRegex = nsPattern.length > 0
      ? new RegExp('(?:' + nsPattern.join('|') + '):[a-z0-9_./-]+', 'g')
      : null;

    pendingInputs = [];
    pendingOutputs = [];
    unscannableInputIds = [];
    unscannableOutputIds = [];
    inSeen = {};
    outSeen = {};
    inBuf = [];
    outBuf = [];
    scanGen = 0;

    event.forEachRecipe({}, recipe => {
      var typeFn, inComplete, outComplete;
      var inVals, outVals, k, entry, rawJson, recipeId;
      if (!recipe || recipe.removed) return;
      typeFn = recipe.type;
      if (typeFn && excludedTypes[typeFn.idString]) return;

      scanGen++;
      inBuf.length = 0;
      outBuf.length = 0;
      inComplete = true;
      outComplete = true;

      inVals = recipe.inputValues();
      if (inVals !== null && inVals !== undefined) {
        for (k = 0; k < inVals.length; k++) {
          entry = inVals[k];
          if (entry !== null && entry !== undefined) {
            if (!collectItemsFromValue(entry.value, inputItemToId, inSeen, scanGen, inBuf, true)) {
              inComplete = false;
              break;
            }
          }
        }
      }

      outVals = recipe.outputValues();
      if (outVals !== null && outVals !== undefined) {
        for (k = 0; k < outVals.length; k++) {
          entry = outVals[k];
          if (entry !== null && entry !== undefined) {
            if (!collectItemsFromValue(entry.value, outputItemToId, outSeen, scanGen, outBuf, false)) {
              outComplete = false;
              break;
            }
          }
        }
      }

      rawJson = null;
      recipeId = null;
      if (!inComplete || !outComplete) {
        if (recipe.json !== null && recipe.json !== undefined && unifiedItemRegex !== null) {
          rawJson = String(recipe.json);
          if (!inComplete) scanJsonForMatches(rawJson, unifiedItemRegex, inputIdToTag, inSeen, scanGen, inBuf);
          if (!outComplete) scanJsonForMatches(rawJson, unifiedItemRegex, outputIdToCanonical, outSeen, scanGen, outBuf);
        } else {
          recipeId = String(recipe.getOrCreateId());
          if (!inComplete) unscannableInputIds.push(recipeId);
          if (!outComplete) unscannableOutputIds.push(recipeId);
        }
      }

      if (inBuf.length > 0) {
        if (recipeId === null) recipeId = String(recipe.getOrCreateId());
        for (k = 0; k < inBuf.length; k++) {
          pendingInputs.push(recipeId);
          pendingInputs.push(inBuf[k]);
        }
      }

      if (outBuf.length > 0) {
        if (recipeId === null) recipeId = String(recipe.getOrCreateId());
        for (k = 0; k < outBuf.length; k++) {
          pendingOutputs.push(recipeId);
          pendingOutputs.push(outBuf[k]);
        }
      }
    });

    // Apply matched replacements via O(1) IDFilter lookups after iteration completes.
    for (i = 0; i < pendingInputs.length; i += 2) {
      rid = pendingInputs[i];
      itemId = pendingInputs[i + 1];
      event.replaceInput({ id: rid }, inputMatchArgs[itemId], inputIdToTag[itemId]);
    }
    for (i = 0; i < pendingOutputs.length; i += 2) {
      rid = pendingOutputs[i];
      itemId = pendingOutputs[i + 1];
      event.replaceOutput({ id: rid }, itemId, outputIdToCanonical[itemId]);
    }

    // Rare safety net for recipes with custom/unknown values and null recipe.json.
    if (unscannableInputIds.length > 0) {
      inIds = Object.keys(inputIdToTag);
      for (i = 0; i < unscannableInputIds.length; i++) {
        idFilter = { id: unscannableInputIds[i] };
        for (j = 0; j < inIds.length; j++) {
          itemId = inIds[j];
          event.replaceInput(idFilter, inputMatchArgs[itemId], inputIdToTag[itemId]);
        }
      }
    }
    if (unscannableOutputIds.length > 0) {
      outIds = Object.keys(outputIdToCanonical);
      for (i = 0; i < unscannableOutputIds.length; i++) {
        idFilter = { id: unscannableOutputIds[i] };
        for (j = 0; j < outIds.length; j++) {
          itemId = outIds[j];
          event.replaceOutput(idFilter, itemId, outputIdToCanonical[itemId]);
        }
      }
    }

    console.info(
      '[OalgoCraft] unify_recipes: unified ' + tagIds.length + ' tags (' +
      inputReplacements + ' input rules, ' + outputReplacements + ' output rules, ' +
      (pendingInputs.length / 2) + ' in-hits, ' + (pendingOutputs.length / 2) + ' out-hits, ' +
      unscannableInputIds.length + '/' + unscannableOutputIds.length + ' unscannable, source=' +
      collected.source + ', mode=single-pass)'
    );
  });
})();
