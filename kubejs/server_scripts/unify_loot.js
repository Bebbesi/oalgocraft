// OalgoCraft — Loot Unification (KubeJS 8 / LootJS 4 on MC 26.4)
// Replaces non-canonical unified metal/mineral drops across all static loot tables
// (block, chest, entity, fishing, archaeology, vault, gift, etc.) AND runtime GLMs.
// AlmostUnified's built-in loot unifier never executes on MC 26.4 (RecipeManagerMixin
// was removed from almostunified.mixins.json), so this script enforces the exact
// canonical item table from config/almostunified/unification/{materials,minerals}.json.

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

  // Exhaustive verified non-canonical -> canonical mapping matching config/almostunified
  const STATIC_REPLACEMENTS = {
    // --- aluminum ---
    'moremekanismprocessing:dust_aluminum': 'immersiveengineering:dust_aluminum',
    'nuclearcraftneohaul:aluminum_dust': 'immersiveengineering:dust_aluminum',
    'creatingspace:aluminum_ingot': 'immersiveengineering:ingot_aluminum',
    'moremekanismprocessing:aluminum_ingot': 'immersiveengineering:ingot_aluminum',
    'nuclearcraftneohaul:aluminum_ingot': 'immersiveengineering:ingot_aluminum',
    'creatingspace:aluminum_nugget': 'immersiveengineering:nugget_aluminum',
    'moremekanismprocessing:aluminum_nugget': 'immersiveengineering:nugget_aluminum',
    'creatingspace:aluminum_sheet': 'immersiveengineering:plate_aluminum',
    'creatingspace:raw_aluminum': 'immersiveengineering:raw_aluminum',
    'creatingspace:aluminum_block': 'immersiveengineering:storage_aluminum',
    'nuclearcraftneohaul:aluminum_block': 'immersiveengineering:storage_aluminum',
    'creatingspace:raw_aluminum_block': 'immersiveengineering:raw_block_aluminum',

    // --- amethyst ---
    'occultism:amethyst_dust': 'moremekanismprocessing:dust_amethyst',

    // --- bismuth ---
    'moremekanismprocessing:dust_bismuth': 'nuclearcraftneohaul:bismuth_dust',
    'moremekanismprocessing:bismuth_nugget': 'spelunkery:bismuth_nugget',

    // --- boron ---
    'moremekanismprocessing:dust_boron': 'nuclearcraftneohaul:boron_dust',
    'moremekanismprocessing:boron_ingot': 'nuclearcraftneohaul:boron_ingot',
    'moremekanismprocessing:boron_nugget': 'nuclearcraftneohaul:boron_nugget',

    // --- bronze ---
    'mekanism:ingot_bronze': 'bronze:bronze_ingot',
    'nuclearcraftneohaul:bronze_alloy': 'bronze:bronze_ingot',
    'mekanism:nugget_bronze': 'bronze:bronze_nugget',
    'mekanism:block_bronze': 'bronze:bronze_block',

    // --- calorite ---
    'moremekanismprocessing:calorite_ingot': 'ad_astra:calorite_ingot',
    'moremekanismprocessing:calorite_nugget': 'ad_astra:calorite_nugget',

    // --- charcoal ---
    'justdirethings:charcoal': 'quark:charcoal_block',
    'mekanism:block_charcoal': 'quark:charcoal_block',

    // --- coal ---
    'celestech:coal_dust': 'oritech:coal_dust',
    'createnuclear:coal_dust': 'oritech:coal_dust',
    'enderio:powdered_coal': 'oritech:coal_dust',
    'mekanism:dust_coal': 'oritech:coal_dust',
    'nuclearcraftneohaul:coal_gem_dust': 'oritech:coal_dust',

    // --- cobalt ---
    'creatingspace:cobalt_ingot': 'tconstruct:cobalt_ingot',
    'moremekanismprocessing:cobalt_ingot': 'tconstruct:cobalt_ingot',
    'creatingspace:cobalt_nugget': 'tconstruct:cobalt_nugget',
    'moremekanismprocessing:cobalt_nugget': 'tconstruct:cobalt_nugget',
    'creatingspace:raw_cobalt': 'tconstruct:raw_cobalt',
    'creatingspace:cobalt_block': 'tconstruct:cobalt_block',
    'nuclearcraftneohaul:cobalt_block': 'tconstruct:cobalt_block',
    'creatingspace:raw_cobalt_block': 'tconstruct:raw_cobalt_block',

    // --- copper ---
    'appgen:copper_dust': 'immersiveengineering:dust_copper',
    'celestech:copper_dust': 'immersiveengineering:dust_copper',
    'enderio:powdered_copper': 'immersiveengineering:dust_copper',
    'mekanism:dust_copper': 'immersiveengineering:dust_copper',
    'nuclearcraftneohaul:copper_dust': 'immersiveengineering:dust_copper',
    'occultism:copper_dust': 'immersiveengineering:dust_copper',
    'oritech:copper_dust': 'immersiveengineering:dust_copper',
    'create:copper_nugget': 'minecraft:copper_nugget',
    'iceandfire:copper_nugget': 'minecraft:copper_nugget',
    'immersiveengineering:nugget_copper': 'minecraft:copper_nugget',
    'pneumaticcraft:copper_nugget': 'minecraft:copper_nugget',
    'spelunkery:copper_nugget': 'minecraft:copper_nugget',
    'tconstruct:copper_nugget': 'minecraft:copper_nugget',
    'immersiveengineering:plate_copper': 'create:copper_sheet',
    'createaddition:copper_rod': 'immersiveposts:stick_copper',

    // --- desh ---
    'moremekanismprocessing:desh_ingot': 'ad_astra:desh_ingot',
    'moremekanismprocessing:desh_nugget': 'ad_astra:desh_nugget',

    // --- diamond ---
    'appflux:diamond_dust': 'createaddition:diamond_grit',
    'celestech:diamond_dust': 'createaddition:diamond_grit',
    'mekanism:dust_diamond': 'createaddition:diamond_grit',
    'nuclearcraftneohaul:diamond_gem_dust': 'createaddition:diamond_grit',

    // --- draconium ---
    'moremekanismprocessing:dust_draconium': 'draconicevolution:draconium_dust',
    'moremekanismprocessing:draconium_ingot': 'draconicevolution:draconium_ingot',
    'moremekanismprocessing:draconium_nugget': 'draconicevolution:draconium_nugget',

    // --- electrum ---
    'oritech:electrum_dust': 'immersiveengineering:dust_electrum',
    'createaddition:electrum_ingot': 'immersiveengineering:ingot_electrum',
    'oritech:electrum_ingot': 'immersiveengineering:ingot_electrum',
    'createaddition:electrum_nugget': 'immersiveengineering:nugget_electrum',
    'createaddition:electrum_sheet': 'immersiveengineering:plate_electrum',
    'createaddition:electrum_rod': 'immersiveposts:stick_electrum',
    'createaddition:electrum_block': 'immersiveengineering:storage_electrum',
    'oritech:electrum': 'immersiveengineering:storage_electrum',

    // --- emerald ---
    'appflux:emerald_dust': 'mekanism:dust_emerald',
    'celestech:emerald_dust': 'mekanism:dust_emerald',
    'occultism:emerald_dust': 'mekanism:dust_emerald',

    // --- fluorite ---
    'nuclearcraftneohaul:fluorite_gem_dust': 'mekanism:dust_fluorite',

    // --- gold ---
    'appgen:gold_dust': 'immersiveengineering:dust_gold',
    'celestech:gold_dust': 'immersiveengineering:dust_gold',
    'enderio:powdered_gold': 'immersiveengineering:dust_gold',
    'mekanism:dust_gold': 'immersiveengineering:dust_gold',
    'occultism:gold_dust': 'immersiveengineering:dust_gold',
    'oritech:gold_dust': 'immersiveengineering:dust_gold',
    'immersiveengineering:plate_gold': 'create:golden_sheet',
    'createaddition:gold_rod': 'immersiveposts:stick_gold',

    // --- iron ---
    'celestech:iron_dust': 'immersiveengineering:dust_iron',
    'enderio:powdered_iron': 'immersiveengineering:dust_iron',
    'mekanism:dust_iron': 'immersiveengineering:dust_iron',
    'occultism:iron_dust': 'immersiveengineering:dust_iron',
    'oritech:iron_dust': 'immersiveengineering:dust_iron',
    'enderio:iron_gear': 'industrialforegoing:iron_gear',
    'ad_astra:iron_plate': 'create:iron_sheet',
    'immersiveengineering:plate_iron': 'create:iron_sheet',
    'ad_astra:iron_rod': 'immersiveengineering:stick_iron',
    'createaddition:iron_rod': 'immersiveengineering:stick_iron',

    // --- knightmetal ---
    'tconstruct:knightmetal_ingot': 'twilightforest:knightmetal_ingot',
    'tconstruct:knightmetal_block': 'twilightforest:knightmetal_block',

    // --- lapis ---
    'celestech:lapis_dust': 'enderio:powdered_lapis_lazuli',
    'mekanism:dust_lapis_lazuli': 'enderio:powdered_lapis_lazuli',
    'occultism:lapis_dust': 'enderio:powdered_lapis_lazuli',

    // --- lead ---
    'immersiveengineering:dust_lead': 'mekanism:dust_lead',
    'nuclearcraftneohaul:lead_dust': 'mekanism:dust_lead',
    'createnuclear:lead_ingot': 'mekanism:ingot_lead',
    'eidolon_repraised:lead_ingot': 'mekanism:ingot_lead',
    'immersiveengineering:ingot_lead': 'mekanism:ingot_lead',
    'nuclearcraftneohaul:lead_ingot': 'mekanism:ingot_lead',
    'createnuclear:lead_nugget': 'mekanism:nugget_lead',
    'eidolon_repraised:lead_nugget': 'mekanism:nugget_lead',
    'immersiveengineering:nugget_lead': 'mekanism:nugget_lead',
    'nuclearcraftneohaul:lead_nugget': 'mekanism:nugget_lead',
    'createnuclear:raw_lead': 'mekanism:raw_lead',
    'eidolon_repraised:raw_lead': 'mekanism:raw_lead',
    'immersiveengineering:raw_lead': 'mekanism:raw_lead',
    'nuclearcraftneohaul:lead_raw': 'mekanism:raw_lead',
    'createnuclear:lead_block': 'mekanism:block_lead',
    'eidolon_repraised:lead_block': 'mekanism:block_lead',
    'immersiveengineering:storage_lead': 'mekanism:block_lead',
    'nuclearcraftneohaul:lead_block': 'mekanism:block_lead',
    'createnuclear:raw_lead_block': 'mekanism:block_raw_lead',
    'eidolon_repraised:raw_lead_block': 'mekanism:block_raw_lead',
    'immersiveengineering:raw_block_lead': 'mekanism:block_raw_lead',
    'nuclearcraftneohaul:raw_lead_block': 'mekanism:block_raw_lead',

    // --- lithium ---
    'celestech:lithium_dust': 'mekanism:dust_lithium',
    'nuclearcraftneohaul:lithium_dust': 'mekanism:dust_lithium',
    'celestech:lithium_ingot': 'nuclearcraftneohaul:lithium_ingot',
    'moremekanismprocessing:lithium_ingot': 'nuclearcraftneohaul:lithium_ingot',
    'moremekanismprocessing:lithium_nugget': 'nuclearcraftneohaul:lithium_nugget',
    'celestech:spodumene': 'nuclearcraftneohaul:lithium_raw',

    // --- magnesium ---
    'moremekanismprocessing:dust_magnesium': 'immersivetechnology:dust_magnesium',
    'nuclearcraftneohaul:magnesium_dust': 'immersivetechnology:dust_magnesium',
    'moremekanismprocessing:magnesium_ingot': 'immersivetechnology:ingot_magnesium',
    'nuclearcraftneohaul:magnesium_ingot': 'immersivetechnology:ingot_magnesium',
    'moremekanismprocessing:magnesium_nugget': 'nuclearcraftneohaul:magnesium_nugget',
    'nuclearcraftneohaul:magnesium_raw': 'immersivetechnology:raw_magnesium',
    'nuclearcraftneohaul:magnesium_block': 'immersivetechnology:storage_magnesium',

    // --- netherite ---
    'appgen:netherite_dust': 'mekanism:dust_netherite',
    'occultism:netherite_dust': 'mekanism:dust_netherite',
    'createdeco:netherite_nugget': 'tconstruct:netherite_nugget',
    'immersiveengineering:nugget_netherite': 'tconstruct:netherite_nugget',

    // --- nickel ---
    'celestech:nickel_dust': 'immersiveengineering:dust_nickel',
    'moremekanismprocessing:dust_nickel': 'immersiveengineering:dust_nickel',
    'oritech:nickel_dust': 'immersiveengineering:dust_nickel',
    'celestech:nickel_ingot': 'immersiveengineering:ingot_nickel',
    'creatingspace:nickel_ingot': 'immersiveengineering:ingot_nickel',
    'moremekanismprocessing:nickel_ingot': 'immersiveengineering:ingot_nickel',
    'oritech:nickel_ingot': 'immersiveengineering:ingot_nickel',
    'creatingspace:nickel_nugget': 'immersiveengineering:nugget_nickel',
    'moremekanismprocessing:nickel_nugget': 'immersiveengineering:nugget_nickel',
    'oritech:nickel_nugget': 'immersiveengineering:nugget_nickel',
    'celestech:nickel_plate': 'immersiveengineering:plate_nickel',
    'creatingspace:nickel_sheet': 'immersiveengineering:plate_nickel',
    'celestech:pentlandite': 'immersiveengineering:raw_nickel',
    'creatingspace:raw_nickel': 'immersiveengineering:raw_nickel',
    'oritech:raw_nickel': 'immersiveengineering:raw_nickel',
    'creatingspace:nickel_block': 'immersiveengineering:storage_nickel',
    'nuclearcraftneohaul:nickel_block': 'immersiveengineering:storage_nickel',
    'oritech:nickel': 'immersiveengineering:storage_nickel',
    'creatingspace:raw_nickel_block': 'immersiveengineering:raw_block_nickel',
    'oritech:raw_nickel_block': 'immersiveengineering:raw_block_nickel',

    // --- obsidian ---
    'enderio:powdered_obsidian': 'create:powdered_obsidian',
    'mekanism:dust_obsidian': 'create:powdered_obsidian',
    'nuclearcraftneohaul:obsidian_gem_dust': 'create:powdered_obsidian',
    'occultism:obsidian_dust': 'create:powdered_obsidian',

    // --- ostrum ---
    'moremekanismprocessing:ostrum_ingot': 'ad_astra:ostrum_ingot',
    'moremekanismprocessing:ostrum_nugget': 'ad_astra:ostrum_nugget',

    // --- palladium ---
    'moremekanismprocessing:dust_palladium': 'nuclearcraftneohaul:palladium_dust',
    'moremekanismprocessing:palladium_ingot': 'nuclearcraftneohaul:palladium_ingot',

    // --- platinum ---
    'moremekanismprocessing:dust_platinum': 'oritech:platinum_dust',
    'moremekanismprocessing:platinum_ingot': 'oritech:platinum_ingot',
    'moremekanismprocessing:platinum_nugget': 'oritech:platinum_nugget',
    'nuclearcraftneohaul:platinum_block': 'oritech:platinum',

    // --- plutonium ---
    'bigreactors:blutonium_ingot': 'immersivetechnology:ingot_plutonium',
    'createatomic:plutonium_ingot': 'immersivetechnology:ingot_plutonium',

    // --- quartz ---
    'ae2cs:nether_quartz_dust': 'oritech:quartz_dust',
    'celestech:quartz_dust': 'oritech:quartz_dust',
    'enderio:powdered_quartz': 'oritech:quartz_dust',
    'mekanism:dust_quartz': 'oritech:quartz_dust',
    'nuclearcraftneohaul:quartz_gem_dust': 'oritech:quartz_dust',

    // --- salt ---
    'createfood:salt': 'expandeddelight:salt',
    'culturaldelights:salt': 'expandeddelight:salt',
    'garnished:crushed_salt': 'expandeddelight:salt',
    'immersivetechnology:salt': 'expandeddelight:salt',
    'meadow:alpine_salt': 'expandeddelight:salt',
    'mekanism:salt': 'expandeddelight:salt',
    'spelunkery:salt': 'expandeddelight:salt',

    // --- saltpeter ---
    'eternal_starlight:saltpeter_powder': 'spelunkery:saltpeter',
    'immersiveengineering:dust_saltpeter': 'spelunkery:saltpeter',
    'eternal_starlight:saltpeter_block': 'spelunkery:saltpeter_block',

    // --- silicon ---
    'ae2cs:silicon_block': 'oritech:silicon_block',
    'extendedae:silicon_block': 'oritech:silicon_block',

    // --- silver ---
    'mekmm:dust_silver': 'immersiveengineering:dust_silver',
    'moremekanismprocessing:dust_silver': 'immersiveengineering:dust_silver',
    'nuclearcraftneohaul:silver_dust': 'immersiveengineering:dust_silver',
    'occultism:silver_dust': 'immersiveengineering:dust_silver',
    'eidolon_repraised:silver_ingot': 'iceandfire:silver_ingot',
    'immersiveengineering:ingot_silver': 'iceandfire:silver_ingot',
    'mekmm:ingot_silver': 'iceandfire:silver_ingot',
    'moremekanismprocessing:silver_ingot': 'iceandfire:silver_ingot',
    'nuclearcraftneohaul:silver_ingot': 'iceandfire:silver_ingot',
    'occultism:silver_ingot': 'iceandfire:silver_ingot',
    'eidolon_repraised:silver_nugget': 'iceandfire:silver_nugget',
    'immersiveengineering:nugget_silver': 'iceandfire:silver_nugget',
    'mekmm:nugget_silver': 'iceandfire:silver_nugget',
    'moremekanismprocessing:silver_nugget': 'iceandfire:silver_nugget',
    'occultism:silver_nugget': 'iceandfire:silver_nugget',
    'eidolon_repraised:raw_silver': 'iceandfire:raw_silver',
    'immersiveengineering:raw_silver': 'iceandfire:raw_silver',
    'mekmm:raw_silver': 'iceandfire:raw_silver',
    'occultism:raw_silver': 'iceandfire:raw_silver',
    'eidolon_repraised:raw_silver_block': 'iceandfire:raw_silver_block',
    'immersiveengineering:raw_block_silver': 'iceandfire:raw_silver_block',
    'mekmm:block_raw_silver': 'iceandfire:raw_silver_block',
    'occultism:raw_silver_block': 'iceandfire:raw_silver_block',
    'eidolon_repraised:silver_block': 'iceandfire:silver_block',
    'immersiveengineering:storage_silver': 'iceandfire:silver_block',
    'mekmm:block_silver': 'iceandfire:silver_block',
    'nuclearcraftneohaul:silver_block': 'iceandfire:silver_block',
    'occultism:silver_block': 'iceandfire:silver_block',

    // --- steel ---
    'immersiveengineering:dust_steel': 'mekanism:dust_steel',
    'oritech:steel_dust': 'mekanism:dust_steel',
    'ad_astra:steel_ingot': 'mekanism:ingot_steel',
    'celestech:steel_ingot': 'mekanism:ingot_steel',
    'createnuclear:steel_ingot': 'mekanism:ingot_steel',
    'immersiveengineering:ingot_steel': 'mekanism:ingot_steel',
    'magistuarmory:steel_ingot': 'mekanism:ingot_steel',
    'nuclearcraftneohaul:steel_alloy': 'mekanism:ingot_steel',
    'oritech:steel_ingot': 'mekanism:ingot_steel',
    'tconstruct:steel_ingot': 'mekanism:ingot_steel',
    'ad_astra:steel_nugget': 'mekanism:nugget_steel',
    'createnuclear:steel_nugget': 'mekanism:nugget_steel',
    'immersiveengineering:nugget_steel': 'mekanism:nugget_steel',
    'magistuarmory:steel_nugget': 'mekanism:nugget_steel',
    'tconstruct:steel_nugget': 'mekanism:nugget_steel',
    'ad_astra:steel_plate': 'immersiveengineering:plate_steel',
    'celestech:steel_plate': 'immersiveengineering:plate_steel',
    'ad_astra:steel_rod': 'immersiveengineering:stick_steel',
    'ad_astra:steel_block': 'mekanism:block_steel',
    'createnuclear:steel_block': 'mekanism:block_steel',
    'immersiveengineering:storage_steel': 'mekanism:block_steel',
    'oritech:steel': 'mekanism:block_steel',
    'tconstruct:steel_block': 'mekanism:block_steel',

    // --- sulfur ---
    'alexscaves:sulfur_dust': 'spelunkery:sulfur',
    'eidolon_repraised:sulfur': 'spelunkery:sulfur',
    'immersiveengineering:dust_sulfur': 'spelunkery:sulfur',
    'mekanism:dust_sulfur': 'spelunkery:sulfur',
    'nuclearcraftneohaul:sulfur_gem_dust': 'spelunkery:sulfur',

    // --- thorium ---
    'moremekanismprocessing:dust_thorium': 'createnuclear:thorium_dust',
    'nuclearcraftneohaul:thorium_dust': 'createnuclear:thorium_dust',
    'moremekanismprocessing:thorium_ingot': 'createnuclear:thorium_ingot',
    'nuclearcraftneohaul:thorium_ingot': 'createnuclear:thorium_ingot',
    'moremekanismprocessing:thorium_nugget': 'createnuclear:thorium_nugget',
    'nuclearcraftneohaul:thorium_nugget': 'createnuclear:thorium_nugget',
    'nuclearcraftneohaul:thorium_raw': 'createnuclear:raw_thorium',
    'nuclearcraftneohaul:raw_thorium_block': 'createnuclear:raw_thorium_block',
    'nuclearcraftneohaul:thorium_block': 'createnuclear:thorium_block',

    // --- tin ---
    'enderio:powdered_tin': 'mekanism:dust_tin',
    'nuclearcraftneohaul:tin_dust': 'mekanism:dust_tin',
    'mekanism:ingot_tin': 'bronze:tin_ingot',
    'nuclearcraftneohaul:tin_ingot': 'bronze:tin_ingot',
    'mekanism:nugget_tin': 'bronze:tin_nugget',
    'nuclearcraftneohaul:tin_nugget': 'bronze:tin_nugget',
    'mekanism:raw_tin': 'bronze:raw_tin',
    'nuclearcraftneohaul:tin_raw': 'bronze:raw_tin',
    'mekanism:block_raw_tin': 'bronze:raw_tin_block',
    'nuclearcraftneohaul:raw_tin_block': 'bronze:raw_tin_block',
    'mekanism:block_tin': 'bronze:tin_block',
    'nuclearcraftneohaul:tin_block': 'bronze:tin_block',

    // --- titanium ---
    'moremekanismprocessing:titanium_ingot': 'celestech:titanium_ingot',

    // --- uranium ---
    'createnuclear:uranium_powder': 'mekanism:dust_uranium',
    'immersiveengineering:dust_uranium': 'mekanism:dust_uranium',
    'nuclearcraftneohaul:uranium_dust': 'mekanism:dust_uranium',
    'oritech:uranium_dust': 'mekanism:dust_uranium',
    'bigreactors:yellorium_ingot': 'mekanism:ingot_uranium',
    'createatomic:uranium_ingot': 'mekanism:ingot_uranium',
    'immersiveengineering:ingot_uranium': 'mekanism:ingot_uranium',
    'nuclearcraftneohaul:uranium_ingot': 'mekanism:ingot_uranium',
    'alexscaves:uranium_shard': 'mekanism:nugget_uranium',
    'createatomic:uranium_nugget': 'mekanism:nugget_uranium',
    'immersiveengineering:nugget_uranium': 'mekanism:nugget_uranium',
    'nuclearcraftneohaul:uranium_nugget': 'mekanism:nugget_uranium',
    'alexscaves:uranium': 'mekanism:raw_uranium',
    'bigreactors:raw_yellorium': 'mekanism:raw_uranium',
    'createatomic:raw_uranium': 'mekanism:raw_uranium',
    'createnuclear:raw_uranium': 'mekanism:raw_uranium',
    'immersiveengineering:raw_uranium': 'mekanism:raw_uranium',
    'nuclearcraftneohaul:uranium_raw': 'mekanism:raw_uranium',
    'oritech:raw_uranium': 'mekanism:raw_uranium',
    'bigreactors:raw_yellorium_block': 'mekanism:block_raw_uranium',
    'createatomic:raw_uranium_block': 'mekanism:block_raw_uranium',
    'createnuclear:raw_uranium_block': 'mekanism:block_raw_uranium',
    'immersiveengineering:raw_block_uranium': 'mekanism:block_raw_uranium',
    'nuclearcraftneohaul:raw_uranium_block': 'mekanism:block_raw_uranium',
    'oritech:raw_uranium_block': 'mekanism:block_raw_uranium',
    'alexscaves:block_of_uranium': 'mekanism:block_uranium',
    'createatomic:uranium_block': 'mekanism:block_uranium',
    'immersiveengineering:storage_uranium': 'mekanism:block_uranium',
    'nuclearcraftneohaul:uranium_block': 'mekanism:block_uranium',

    // --- zinc ---
    'moremekanismprocessing:zinc_ingot': 'create:zinc_ingot',
    'moremekanismprocessing:zinc_nugget': 'create:zinc_nugget',
    'createcasing:zinc_sheet': 'createaddition:zinc_sheet',
    'createdeco:zinc_sheet': 'createaddition:zinc_sheet'
  };

  var resolvedIdMap = null;
  var resolvedItemMap = null;
  var resolvedFromItems = null;
  var resolvedRuleCount = 0;
  var itemLookupCache = null;
  var auMerged = false;
  var IdentifierClass = null;
  var AlmostUnifiedApi = null;
  var ItemStackClass = null;
  var IngredientClass = null;
  var ByIngredientClass = null;
  var ArrayListClass = null;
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
  } catch (e) {
    ItemStackClass = null;
  }
  try {
    IngredientClass = Java.loadClass('net.minecraft.world.item.crafting.Ingredient');
    ByIngredientClass = Java.loadClass('com.almostreliable.lootjs.core.filters.ItemFilterImpl$ByIngredient');
    ArrayListClass = Java.loadClass('java.util.ArrayList');
  } catch (e) {
    IngredientClass = null;
    ByIngredientClass = null;
    ArrayListClass = null;
  }

  function getCachedItem(itemId) {
    var cached = itemLookupCache[itemId];
    if (cached !== undefined) return cached === false ? null : cached;
    if (!Item.exists(itemId)) {
      itemLookupCache[itemId] = false;
      return null;
    }
    cached = Item.getItem(itemId);
    if (cached === null || cached === undefined) {
      itemLookupCache[itemId] = false;
      return null;
    }
    itemLookupCache[itemId] = cached;
    return cached;
  }

  function isAlmostUnifiedReady() {
    try {
      return AlmostUnifiedApi !== null && AlmostUnifiedApi.INSTANCE && AlmostUnifiedApi.INSTANCE.isRuntimeLoaded();
    } catch (e) {
      return false;
    }
  }

  function getAlmostUnifiedApi() {
    if (typeof AlmostUnified !== 'undefined') return AlmostUnified;
    try {
      return Java.loadClass('com.almostreliable.unified.compat.kube.AlmostKube');
    } catch (e) {
      return null;
    }
  }

  function ensureMaps() {
    var keys, i, fromId, toId, fromItem, toItem;
    if (resolvedIdMap !== null) return;
    resolvedIdMap = {};
    resolvedItemMap = {};
    itemLookupCache = {};
    resolvedRuleCount = 0;
    keys = Object.keys(STATIC_REPLACEMENTS);
    resolvedFromItems = ArrayListClass !== null ? new ArrayListClass() : [];
    for (i = 0; i < keys.length; i++) {
      fromId = keys[i];
      if (IGNORED_ITEMS[fromId]) continue;
      toId = STATIC_REPLACEMENTS[fromId];
      if (!toId || fromId === toId) continue;
      fromItem = getCachedItem(fromId);
      if (fromItem === null) continue;
      toItem = getCachedItem(toId);
      if (toItem === null) continue;
      resolvedIdMap[fromId] = toId;
      resolvedItemMap[fromId] = toItem;
      resolvedRuleCount++;
      if (ArrayListClass !== null) {
        resolvedFromItems.add(fromItem);
      } else {
        resolvedFromItems.push(fromId);
      }
    }
  }

  // One-shot merge of AlmostUnified's live runtime lookup during reload (never per-drop),
  // guarding isRuntimeLoaded() so no IllegalStateException is thrown or retried in-world.
  function mergeAlmostUnifiedAtReload() {
    var au, tags;
    if (auMerged || !isAlmostUnifiedReady()) return;
    au = getAlmostUnifiedApi();
    if (au === null) {
      auMerged = true;
      return;
    }
    try {
      tags = au.getTags();
      if (tags && !tags.isEmpty()) {
        tags.forEach(tagId => {
          var key = IdentifierClass !== null ? IdentifierClass.parse(tagId) : tagId;
          var targetStack = au.getTagTargetItem(key);
          var canonicalId, canonicalItem, entries;
          if (!targetStack || targetStack.empty) return;
          canonicalId = targetStack.id;
          if (!canonicalId || IGNORED_ITEMS[canonicalId]) return;
          canonicalItem = getCachedItem(canonicalId);
          if (canonicalItem === null) return;
          entries = au.getTagEntries(key);
          if (!entries) return;
          entries.forEach(entryId => {
            var entryItem;
            if (entryId && entryId !== canonicalId && !IGNORED_ITEMS[entryId] && !resolvedIdMap[entryId]) {
              entryItem = getCachedItem(entryId);
              if (entryItem === null) return;
              resolvedIdMap[entryId] = canonicalId;
              resolvedItemMap[entryId] = canonicalItem;
              resolvedRuleCount++;
              if (ArrayListClass !== null) {
                resolvedFromItems.add(entryItem);
              } else {
                resolvedFromItems.push(entryId);
              }
            }
          });
        });
        auMerged = true;
      }
    } catch (e) {
      // AlmostUnified runtime not ready during this reload phase; static map has full parity
    }
  }

  // 1. Mutate all static loot tables (blocks, chests, entities, fishing, archaeology, vaults, etc.)
  LootJS.lootTables(event => {
    var replacedEntries = 0;
    ensureMaps();

    event.forEachTable(table => {
      table.modifyItemEntry(entry => {
        var item = entry.getItem();
        var itemId, targetItem;
        if (!item) return entry;
        itemId = item.id;
        if (!itemId || IGNORED_ITEMS[itemId]) return entry;

        // During LootJS.lootTables (early datapack reload), MC 26.4 has not yet bound
        // DataComponentMaps to Item Holders, so never instantiate ItemStack (Item.of) here.
        targetItem = resolvedItemMap[itemId];

        if (targetItem && targetItem !== item) {
          entry.setItem(targetItem);
          replacedEntries++;
        }
        return entry;
      });
    });

    console.info('[OalgoCraft] unify_loot: unified ' + replacedEntries + ' static loot table item entries (' + resolvedRuleCount + ' rules)');
  });

  // 2. Global runtime loot modifier safety net (catches NeoForge GLMs and dynamic drops).
  // Pass LootType enum values directly (BasicWrapper.ofLootTableFilter wraps LootType into
  // ByLootType; passing ByLootType directly would be misrouted to ofIdFilter!).
  // Uses a pure-Java Ingredient (HolderSet.Direct O(1) Set.contains) so Rhino JS is never
  // crossed for non-unified item drops (~99.9% of loot).
  LootJS.modifiers(event => {
    var itemCount, itemFilter, nonCanonicalIngredient, builder;
    ensureMaps();
    mergeAlmostUnifiedAtReload();

    itemCount = ArrayListClass !== null ? resolvedFromItems.size() : resolvedFromItems.length;
    if (itemCount === 0) return;

    itemFilter = ItemFilter.ANY;
    if (IngredientClass !== null && ByIngredientClass !== null && ArrayListClass !== null) {
      try {
        nonCanonicalIngredient = IngredientClass.of(resolvedFromItems.stream());
        itemFilter = new ByIngredientClass(nonCanonicalIngredient);
      } catch (e) {
        itemFilter = ItemFilter.ANY;
      }
    }

    if (typeof LootType !== 'undefined') {
      // Ordered hottest-first so BLOCK/ENTITY/CHEST short-circuit on iteration 0..2.
      builder = event.addTableModifier(
        LootType.BLOCK,
        LootType.ENTITY,
        LootType.CHEST,
        LootType.BLOCK_USE,
        LootType.FISHING,
        LootType.SHEARING,
        LootType.ARCHAEOLOGY,
        LootType.VAULT,
        LootType.GIFT,
        LootType.PIGLIN_BARTER,
        LootType.EQUIPMENT,
        LootType.GENERIC,
        LootType.UNKNOWN,
        LootType.ADVANCEMENT_REWARD,
        LootType.ADVANCEMENT_ENTITY,
        LootType.ADVANCEMENT_LOCATION,
        LootType.COMMAND,
        LootType.SELECTOR
      );
    } else {
      builder = event.addTableModifier(/.*/);
    }

    builder.modifyLoot(itemFilter, stack => {
      var itemId, targetId, targetItem;
      if (!stack || stack.empty) return stack;
      itemId = stack.id;
      targetId = resolvedIdMap[itemId];
      if (targetId && targetId !== itemId) {
        targetItem = resolvedItemMap[itemId];
        if (targetItem && ItemStackClass !== null) {
          return new ItemStackClass(targetItem, stack.count);
        }
        return Item.of(targetId, stack.count);
      }
      return stack;
    });
  });
})();
