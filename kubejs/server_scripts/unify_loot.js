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
    'cluttered:chiseled_gold_block': true
  };

  // Exhaustive verified non-canonical -> canonical mapping matching config/almostunified
  const STATIC_REPLACEMENTS = {
    // --- Tin (canonical: bronze, dust: mekanism) ---
    'mekanism:raw_tin': 'bronze:raw_tin',
    'mekanism:ingot_tin': 'bronze:tin_ingot',
    'magistuarmory:tin_ingot': 'bronze:tin_ingot',
    'mekanism:nugget_tin': 'bronze:tin_nugget',
    'mekanism:block_tin': 'bronze:tin_block',
    'mekanism:block_raw_tin': 'bronze:raw_tin_block',
    'enderio:powdered_tin': 'mekanism:dust_tin',

    // --- Bronze (canonical: bronze, dust: mekanism) ---
    'mekanism:ingot_bronze': 'bronze:bronze_ingot',
    'magistuarmory:bronze_ingot': 'bronze:bronze_ingot',
    'mekanism:nugget_bronze': 'bronze:bronze_nugget',
    'mekanism:block_bronze': 'bronze:bronze_block',

    // --- Lead (canonical: mekanism) ---
    'createnuclear:raw_lead': 'mekanism:raw_lead',
    'eidolon_repraised:raw_lead': 'mekanism:raw_lead',
    'immersiveengineering:raw_lead': 'mekanism:raw_lead',
    'createnuclear:lead_ingot': 'mekanism:ingot_lead',
    'eidolon_repraised:lead_ingot': 'mekanism:ingot_lead',
    'immersiveengineering:ingot_lead': 'mekanism:ingot_lead',
    'createnuclear:lead_nugget': 'mekanism:nugget_lead',
    'eidolon_repraised:lead_nugget': 'mekanism:nugget_lead',
    'immersiveengineering:nugget_lead': 'mekanism:nugget_lead',
    'createnuclear:lead_block': 'mekanism:block_lead',
    'eidolon_repraised:lead_block': 'mekanism:block_lead',
    'immersiveengineering:storage_lead': 'mekanism:block_lead',
    'createnuclear:raw_lead_block': 'mekanism:block_raw_lead',
    'eidolon_repraised:raw_lead_block': 'mekanism:block_raw_lead',
    'immersiveengineering:raw_block_lead': 'mekanism:block_raw_lead',
    'immersiveengineering:dust_lead': 'mekanism:dust_lead',

    // --- Silver (canonical: iceandfire, dust/plate: immersiveengineering) ---
    'eidolon_repraised:raw_silver': 'iceandfire:raw_silver',
    'immersiveengineering:raw_silver': 'iceandfire:raw_silver',
    'mekmm:raw_silver': 'iceandfire:raw_silver',
    'occultism:raw_silver': 'iceandfire:raw_silver',
    'eidolon_repraised:silver_ingot': 'iceandfire:silver_ingot',
    'immersiveengineering:ingot_silver': 'iceandfire:silver_ingot',
    'magistuarmory:silver_ingot': 'iceandfire:silver_ingot',
    'mekmm:ingot_silver': 'iceandfire:silver_ingot',
    'moremekanismprocessing:silver_ingot': 'iceandfire:silver_ingot',
    'occultism:silver_ingot': 'iceandfire:silver_ingot',
    'eidolon_repraised:silver_nugget': 'iceandfire:silver_nugget',
    'immersiveengineering:nugget_silver': 'iceandfire:silver_nugget',
    'mekmm:nugget_silver': 'iceandfire:silver_nugget',
    'moremekanismprocessing:silver_nugget': 'iceandfire:silver_nugget',
    'occultism:silver_nugget': 'iceandfire:silver_nugget',
    'eidolon_repraised:silver_block': 'iceandfire:silver_block',
    'immersiveengineering:storage_silver': 'iceandfire:silver_block',
    'mekmm:block_silver': 'iceandfire:silver_block',
    'occultism:silver_block': 'iceandfire:silver_block',
    'eidolon_repraised:raw_silver_block': 'iceandfire:raw_silver_block',
    'immersiveengineering:raw_block_silver': 'iceandfire:raw_silver_block',
    'mekmm:block_raw_silver': 'iceandfire:raw_silver_block',
    'occultism:raw_silver_block': 'iceandfire:raw_silver_block',
    'mekmm:dust_silver': 'immersiveengineering:dust_silver',
    'moremekanismprocessing:dust_silver': 'immersiveengineering:dust_silver',
    'occultism:silver_dust': 'immersiveengineering:dust_silver',

    // --- Steel (canonical: mekanism, plate/rod: immersiveengineering) ---
    'ad_astra:steel_ingot': 'mekanism:ingot_steel',
    'createnuclear:steel_ingot': 'mekanism:ingot_steel',
    'immersiveengineering:ingot_steel': 'mekanism:ingot_steel',
    'magistuarmory:steel_ingot': 'mekanism:ingot_steel',
    'oritech:steel_ingot': 'mekanism:ingot_steel',
    'tconstruct:steel_ingot': 'mekanism:ingot_steel',
    'ad_astra:steel_nugget': 'mekanism:nugget_steel',
    'createnuclear:steel_nugget': 'mekanism:nugget_steel',
    'immersiveengineering:nugget_steel': 'mekanism:nugget_steel',
    'magistuarmory:steel_nugget': 'mekanism:nugget_steel',
    'tconstruct:steel_nugget': 'mekanism:nugget_steel',
    'ad_astra:steel_block': 'mekanism:block_steel',
    'createnuclear:steel_block': 'mekanism:block_steel',
    'immersiveengineering:storage_steel': 'mekanism:block_steel',
    'oritech:steel': 'mekanism:block_steel',
    'tconstruct:steel_block': 'mekanism:block_steel',
    'immersiveengineering:dust_steel': 'mekanism:dust_steel',
    'oritech:steel_dust': 'mekanism:dust_steel',
    'ad_astra:steel_plate': 'immersiveengineering:plate_steel',
    'ad_astra:steel_rod': 'immersiveengineering:stick_steel',

    // --- Uranium (canonical: mekanism) ---
    'alexscaves:uranium': 'mekanism:raw_uranium',
    'bigreactors:raw_yellorium': 'mekanism:raw_uranium',
    'createatomic:raw_uranium': 'mekanism:raw_uranium',
    'createnuclear:raw_uranium': 'mekanism:raw_uranium',
    'immersiveengineering:raw_uranium': 'mekanism:raw_uranium',
    'oritech:raw_uranium': 'mekanism:raw_uranium',
    'bigreactors:yellorium_ingot': 'mekanism:ingot_uranium',
    'createatomic:uranium_ingot': 'mekanism:ingot_uranium',
    'immersiveengineering:ingot_uranium': 'mekanism:ingot_uranium',
    'alexscaves:uranium_shard': 'mekanism:nugget_uranium',
    'createatomic:uranium_nugget': 'mekanism:nugget_uranium',
    'immersiveengineering:nugget_uranium': 'mekanism:nugget_uranium',
    'alexscaves:block_of_uranium': 'mekanism:block_uranium',
    'createatomic:uranium_block': 'mekanism:block_uranium',
    'immersiveengineering:storage_uranium': 'mekanism:block_uranium',
    'bigreactors:raw_yellorium_block': 'mekanism:block_raw_uranium',
    'createatomic:raw_uranium_block': 'mekanism:block_raw_uranium',
    'createnuclear:raw_uranium_block': 'mekanism:block_raw_uranium',
    'immersiveengineering:raw_block_uranium': 'mekanism:block_raw_uranium',
    'oritech:raw_uranium_block': 'mekanism:block_raw_uranium',
    'createnuclear:uranium_powder': 'mekanism:dust_uranium',
    'immersiveengineering:dust_uranium': 'mekanism:dust_uranium',
    'oritech:uranium_dust': 'mekanism:dust_uranium',

    // --- Nickel (canonical: immersiveengineering) ---
    'creatingspace:raw_nickel': 'immersiveengineering:raw_nickel',
    'oritech:raw_nickel': 'immersiveengineering:raw_nickel',
    'creatingspace:nickel_ingot': 'immersiveengineering:ingot_nickel',
    'moremekanismprocessing:nickel_ingot': 'immersiveengineering:ingot_nickel',
    'oritech:nickel_ingot': 'immersiveengineering:ingot_nickel',
    'creatingspace:nickel_nugget': 'immersiveengineering:nugget_nickel',
    'moremekanismprocessing:nickel_nugget': 'immersiveengineering:nugget_nickel',
    'oritech:nickel_nugget': 'immersiveengineering:nugget_nickel',
    'creatingspace:nickel_block': 'immersiveengineering:storage_nickel',
    'oritech:nickel': 'immersiveengineering:storage_nickel',
    'creatingspace:raw_nickel_block': 'immersiveengineering:raw_block_nickel',
    'oritech:raw_nickel_block': 'immersiveengineering:raw_block_nickel',
    'creatingspace:nickel_sheet': 'immersiveengineering:plate_nickel',
    'moremekanismprocessing:dust_nickel': 'immersiveengineering:dust_nickel',
    'oritech:nickel_dust': 'immersiveengineering:dust_nickel',

    // --- Aluminum (canonical: immersiveengineering) ---
    'creatingspace:raw_aluminum': 'immersiveengineering:raw_aluminum',
    'creatingspace:aluminum_ingot': 'immersiveengineering:ingot_aluminum',
    'moremekanismprocessing:aluminum_ingot': 'immersiveengineering:ingot_aluminum',
    'creatingspace:aluminum_nugget': 'immersiveengineering:nugget_aluminum',
    'moremekanismprocessing:aluminum_nugget': 'immersiveengineering:nugget_aluminum',
    'creatingspace:aluminum_block': 'immersiveengineering:storage_aluminum',
    'creatingspace:raw_aluminum_block': 'immersiveengineering:raw_block_aluminum',
    'creatingspace:aluminum_sheet': 'immersiveengineering:plate_aluminum',
    'moremekanismprocessing:dust_aluminum': 'immersiveengineering:dust_aluminum',

    // --- Electrum (canonical: immersiveengineering, rod: immersiveposts) ---
    'createaddition:electrum_ingot': 'immersiveengineering:ingot_electrum',
    'oritech:electrum_ingot': 'immersiveengineering:ingot_electrum',
    'createaddition:electrum_nugget': 'immersiveengineering:nugget_electrum',
    'createaddition:electrum_block': 'immersiveengineering:storage_electrum',
    'oritech:electrum': 'immersiveengineering:storage_electrum',
    'oritech:electrum_dust': 'immersiveengineering:dust_electrum',
    'createaddition:electrum_sheet': 'immersiveengineering:plate_electrum',
    'createaddition:electrum_rod': 'immersiveposts:stick_electrum',

    // --- Zinc (canonical: create, plate: createaddition) ---
    'moremekanismprocessing:zinc_ingot': 'create:zinc_ingot',
    'moremekanismprocessing:zinc_nugget': 'create:zinc_nugget',
    'createcasing:zinc_sheet': 'createaddition:zinc_sheet',
    'createdeco:zinc_sheet': 'createaddition:zinc_sheet',

    // --- Platinum (canonical: oritech) ---
    'moremekanismprocessing:platinum_ingot': 'oritech:platinum_ingot',
    'moremekanismprocessing:platinum_nugget': 'oritech:platinum_nugget',
    'moremekanismprocessing:dust_platinum': 'oritech:platinum_dust',

    // --- Thorium (canonical: createnuclear) ---
    'moremekanismprocessing:thorium_ingot': 'createnuclear:thorium_ingot',
    'moremekanismprocessing:thorium_nugget': 'createnuclear:thorium_nugget',
    'moremekanismprocessing:dust_thorium': 'createnuclear:thorium_dust',

    // --- Cobalt (canonical: tconstruct) ---
    'creatingspace:raw_cobalt': 'tconstruct:raw_cobalt',
    'creatingspace:cobalt_ingot': 'tconstruct:cobalt_ingot',
    'moremekanismprocessing:cobalt_ingot': 'tconstruct:cobalt_ingot',
    'creatingspace:cobalt_nugget': 'tconstruct:cobalt_nugget',
    'moremekanismprocessing:cobalt_nugget': 'tconstruct:cobalt_nugget',
    'creatingspace:cobalt_block': 'tconstruct:cobalt_block',
    'creatingspace:raw_cobalt_block': 'tconstruct:raw_cobalt_block',

    // --- Magnesium (canonical: immersivetechnology) ---
    'moremekanismprocessing:magnesium_ingot': 'immersivetechnology:ingot_magnesium',
    'moremekanismprocessing:dust_magnesium': 'immersivetechnology:dust_magnesium',

    // --- Plutonium / Draconium / Ad Astra / Knightmetal / Bismuth / Silicon ---
    'bigreactors:blutonium_ingot': 'immersivetechnology:ingot_plutonium',
    'createatomic:plutonium_ingot': 'immersivetechnology:ingot_plutonium',
    'moremekanismprocessing:draconium_ingot': 'draconicevolution:draconium_ingot',
    'moremekanismprocessing:draconium_nugget': 'draconicevolution:draconium_nugget',
    'moremekanismprocessing:dust_draconium': 'draconicevolution:draconium_dust',
    'moremekanismprocessing:desh_ingot': 'ad_astra:desh_ingot',
    'moremekanismprocessing:desh_nugget': 'ad_astra:desh_nugget',
    'moremekanismprocessing:ostrum_ingot': 'ad_astra:ostrum_ingot',
    'moremekanismprocessing:ostrum_nugget': 'ad_astra:ostrum_nugget',
    'moremekanismprocessing:calorite_ingot': 'ad_astra:calorite_ingot',
    'moremekanismprocessing:calorite_nugget': 'ad_astra:calorite_nugget',
    'tconstruct:knightmetal_ingot': 'twilightforest:knightmetal_ingot',
    'tconstruct:knightmetal_block': 'twilightforest:knightmetal_block',
    'moremekanismprocessing:bismuth_nugget': 'spelunkery:bismuth_nugget',
    'ae2cs:silicon_block': 'oritech:silicon_block',
    'ae2lt:silicon_block': 'oritech:silicon_block',
    'extendedae:silicon_block': 'oritech:silicon_block',

    // --- Copper / Iron / Gold / Netherite ---
    'create:copper_nugget': 'minecraft:copper_nugget',
    'iceandfire:copper_nugget': 'minecraft:copper_nugget',
    'immersiveengineering:nugget_copper': 'minecraft:copper_nugget',
    'malum:copper_nugget': 'minecraft:copper_nugget',
    'pneumaticcraft:copper_nugget': 'minecraft:copper_nugget',
    'spelunkery:copper_nugget': 'minecraft:copper_nugget',
    'tconstruct:copper_nugget': 'minecraft:copper_nugget',
    'immersiveengineering:plate_copper': 'create:copper_sheet',
    'createaddition:copper_rod': 'immersiveposts:stick_copper',
    'appgen:copper_dust': 'immersiveengineering:dust_copper',
    'enderio:powdered_copper': 'immersiveengineering:dust_copper',
    'mekanism:dust_copper': 'immersiveengineering:dust_copper',
    'occultism:copper_dust': 'immersiveengineering:dust_copper',
    'oritech:copper_dust': 'immersiveengineering:dust_copper',

    'ad_astra:iron_plate': 'create:iron_sheet',
    'immersiveengineering:plate_iron': 'create:iron_sheet',
    'ad_astra:iron_rod': 'immersiveengineering:stick_iron',
    'createaddition:iron_rod': 'immersiveengineering:stick_iron',
    'enderio:powdered_iron': 'immersiveengineering:dust_iron',
    'mekanism:dust_iron': 'immersiveengineering:dust_iron',
    'occultism:iron_dust': 'immersiveengineering:dust_iron',
    'oritech:iron_dust': 'immersiveengineering:dust_iron',
    'enderio:iron_gear': 'industrialforegoing:iron_gear',

    'immersiveengineering:plate_gold': 'create:golden_sheet',
    'createaddition:gold_rod': 'immersiveposts:stick_gold',
    'appgen:gold_dust': 'immersiveengineering:dust_gold',
    'enderio:powdered_gold': 'immersiveengineering:dust_gold',
    'mekanism:dust_gold': 'immersiveengineering:dust_gold',
    'occultism:gold_dust': 'immersiveengineering:dust_gold',
    'oritech:gold_dust': 'immersiveengineering:dust_gold',

    'createdeco:netherite_nugget': 'tconstruct:netherite_nugget',
    'immersiveengineering:nugget_netherite': 'tconstruct:netherite_nugget',
    'appgen:netherite_dust': 'mekanism:dust_netherite',
    'occultism:netherite_dust': 'mekanism:dust_netherite',

    // --- Mineral Dusts ---
    'occultism:amethyst_dust': 'moremekanismprocessing:dust_amethyst',
    'createnuclear:coal_dust': 'oritech:coal_dust',
    'enderio:powdered_coal': 'oritech:coal_dust',
    'mekanism:dust_coal': 'oritech:coal_dust',
    'appflux:diamond_dust': 'createaddition:diamond_grit',
    'mekanism:dust_diamond': 'createaddition:diamond_grit',
    'appflux:emerald_dust': 'mekanism:dust_emerald',
    'occultism:emerald_dust': 'mekanism:dust_emerald',
    'mekanism:dust_lapis_lazuli': 'enderio:powdered_lapis_lazuli',
    'occultism:lapis_dust': 'enderio:powdered_lapis_lazuli',
    'enderio:powdered_obsidian': 'create:powdered_obsidian',
    'mekanism:dust_obsidian': 'create:powdered_obsidian',
    'occultism:obsidian_dust': 'create:powdered_obsidian',
    'ae2cs:nether_quartz_dust': 'oritech:quartz_dust',
    'enderio:powdered_quartz': 'oritech:quartz_dust',
    'mekanism:dust_quartz': 'oritech:quartz_dust',
    'createfood:salt': 'expandeddelight:salt',
    'culturaldelights:salt': 'expandeddelight:salt',
    'garnished:crushed_salt': 'expandeddelight:salt',
    'immersivetechnology:salt': 'expandeddelight:salt',
    'meadow:alpine_salt': 'expandeddelight:salt',
    'mekanism:salt': 'expandeddelight:salt',
    'spelunkery:salt': 'expandeddelight:salt',
    'eternal_starlight:saltpeter_powder': 'spelunkery:saltpeter',
    'immersiveengineering:dust_saltpeter': 'spelunkery:saltpeter',
    'alexscaves:sulfur_dust': 'spelunkery:sulfur',
    'eidolon_repraised:sulfur': 'spelunkery:sulfur',
    'immersiveengineering:dust_sulfur': 'spelunkery:sulfur',
    'mekanism:dust_sulfur': 'spelunkery:sulfur',
    'justdirethings:charcoal': 'quark:charcoal_block',
    'mekanism:block_charcoal': 'quark:charcoal_block',
    'eternal_starlight:saltpeter_block': 'spelunkery:saltpeter_block'
  };

  let resolvedIdMap = null;
  let resolvedItemMap = null;
  let auSynced = false;
  let auSyncAttempts = 0;
  let IdentifierClass = null;
  try {
    IdentifierClass = Java.loadClass('net.minecraft.resources.Identifier');
  } catch (e) {
    IdentifierClass = null;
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
    if (resolvedIdMap !== null) return;
    resolvedIdMap = {};
    resolvedItemMap = {};
    Object.keys(STATIC_REPLACEMENTS).forEach(fromId => {
      if (IGNORED_ITEMS[fromId]) return;
      const toId = STATIC_REPLACEMENTS[fromId];
      if (!toId || fromId === toId) return;
      if (Item.exists(fromId) && Item.exists(toId)) {
        resolvedIdMap[fromId] = toId;
        resolvedItemMap[fromId] = Item.getItem(toId);
      }
    });
  }

  // One-shot merge of AlmostUnified's live runtime lookup into resolvedIdMap once
  // runtime loot generation begins, keeping every subsequent drop O(1) with zero
  // per-drop Java/Rhino interop or ItemStack.EMPTY allocations.
  function syncAlmostUnifiedRuntime() {
    if (auSynced) return;
    auSyncAttempts++;
    const au = getAlmostUnifiedApi();
    if (au === null) {
      auSynced = true;
      return;
    }
    try {
      const tags = au.getTags();
      if (tags && !tags.isEmpty()) {
        tags.forEach(tagId => {
          const key = IdentifierClass !== null ? IdentifierClass.parse(tagId) : tagId;
          const targetStack = au.getTagTargetItem(key);
          if (!targetStack || targetStack.empty) return;
          const canonicalId = targetStack.id;
          if (!canonicalId || IGNORED_ITEMS[canonicalId] || !Item.exists(canonicalId)) return;
          const entries = au.getTagEntries(key);
          if (!entries) return;
          entries.forEach(entryId => {
            if (entryId && entryId !== canonicalId && !IGNORED_ITEMS[entryId] && !resolvedIdMap[entryId] && Item.exists(entryId)) {
              resolvedIdMap[entryId] = canonicalId;
            }
          });
        });
        auSynced = true;
        return;
      }
    } catch (e) {
      // AlmostUnified runtime not ready yet; fall back cleanly to static map
    }
    if (auSyncAttempts >= 5) {
      auSynced = true;
    }
  }

  // 1. Mutate all static loot tables (blocks, chests, entities, fishing, archaeology, vaults, etc.)
  LootJS.lootTables(event => {
    ensureMaps();
    let replacedEntries = 0;

    event.forEachTable(table => {
      table.modifyItemEntry(entry => {
        const item = entry.getItem();
        if (!item) return entry;
        const itemId = item.id;
        if (!itemId || IGNORED_ITEMS[itemId]) return entry;

        // During LootJS.lootTables (early datapack reload), MC 26.4 has not yet bound
        // DataComponentMaps to Item Holders, so never instantiate ItemStack (Item.of) here.
        const targetItem = resolvedItemMap[itemId];

        if (targetItem && targetItem !== item) {
          entry.setItem(targetItem);
          replacedEntries++;
        }
        return entry;
      });
    });

    console.info('[OalgoCraft] unify_loot: unified ' + replacedEntries + ' static loot table item entries');
  });

  // 2. Global runtime loot modifier safety net (catches NeoForge GLMs and dynamic drops)
  LootJS.modifiers(event => {
    ensureMaps();
    event.addTableModifier(/.*/).modifyLoot(ItemFilter.ANY, stack => {
      if (!stack || stack.empty) return stack;
      const itemId = stack.id;
      if (!itemId || IGNORED_ITEMS[itemId]) return stack;
      if (!auSynced) syncAlmostUnifiedRuntime();

      const targetId = resolvedIdMap[itemId];
      if (targetId && targetId !== itemId) {
        return Item.of(targetId, stack.count);
      }
      return stack;
    });
  });
})();
