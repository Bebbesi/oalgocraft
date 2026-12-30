/*
 * OalgoCraft Age gear for KubeJS 8 / Minecraft 26.4, with KubeJS 2101 / Minecraft 1.21.1 fallback.
 * Uses MC 26.4 ArmorType/ArmorMaterial/EquipmentAssets/Identifier APIs when available (IS_MODERN_ARMOR),
 * and falls back to the 2101.7.2-build.381 MutableToolTier / armor_material registry APIs on 1.21.1.
 * gear_spec.json stores the monotonic 0-4 harvest_level and this maps it to vanilla's
 * wooden/stone/iron/diamond/netherite tags. The remaining stats grow each Age.
 */
const AGE_IDS = [
  'primitive', 'stone', 'copper', 'bronze', 'wrought_iron', 'medieval_steel',
  'arcane_steel', 'industrial_steel', 'voltaic', 'irradiated', 'titanium',
  'quantum', 'celestial_gold', 'dimensional', 'abyssal', 'singularity'
];
const QUEST_AGE_KEYS = [
  'primitive', 'stone', 'copper', 'bronze', 'iron', 'medieval', 'renaissance',
  'industrial', 'electrical', 'atomic', 'futuristic', 'cosmic', 'divine',
  'dimensional', 'oblivion', 'singularity'
];
const AGE_PREFIXES = [
  'Primitive Flint and Bone', 'Hardened Stone', 'Copper', 'Bronze', 'Wrought Iron',
  'Medieval Steel', 'Arcane Steel', 'Industrial Steel', 'Voltaic', 'Irradiated Alloy',
  'Titanium', 'Quantum', 'Celestial Gold', 'Dimensional', 'Abyssal', 'Singularity'
];
const GEAR_TYPES = [
  'pickaxe', 'axe', 'shovel', 'hoe', 'sword', 'spear', 'dagger', 'greatsword',
  'halberd', 'battle_axe', 'helmet', 'chestplate', 'leggings', 'boots'
];
const WEAPON_TYPES = ['sword', 'spear', 'dagger', 'greatsword', 'halberd', 'battle_axe'];
const TOOL_DURABILITY = [80,160,240,360,520,750,1100,1561,1900,2200,2600,3100,3600,4200,4900,5800];
const ARMOR_DURABILITY = [90,150,195,270,360,450,525,600,720,840,975,1125,1320,1530,1800,2100];
const MINING_SPEED = [2.6,4.2,5.2,6.2,7.0,7.8,8.5,9.2,10.0,10.8,11.5,12.2,13.0,13.8,14.6,15.5];
const DAMAGE_BONUS = [0.5,1.0,1.4,1.8,2.3,2.8,3.2,3.6,4.0,4.4,4.8,5.3,5.8,6.4,7.0,7.8];
const ENCHANTABILITY = [8,10,14,15,16,17,20,21,22,23,25,27,29,31,33,35];
const HARVEST_LEVEL = [0,1,1,2,2,2,3,3,3,3,3,4,4,4,4,4];
const INCORRECT_TAGS = [
  'minecraft:incorrect_for_wooden_tool', 'minecraft:incorrect_for_stone_tool',
  'minecraft:incorrect_for_iron_tool', 'minecraft:incorrect_for_diamond_tool',
  'minecraft:incorrect_for_netherite_tool'
];
const REPAIR = [
  'minecraft:flint', 'minecraft:stone', '#c:ingots/copper', '#c:ingots/bronze',
  'oalgocraft:wrought_iron_ingot', '#c:ingots/steel', 'oalgocraft:arcane_steel_ingot',
  'oalgocraft:industrial_steel_ingot', 'oalgocraft:voltaic_alloy_ingot',
  'oalgocraft:irradiated_alloy_ingot', 'oalgocraft:titanium_ingot',
  'oalgocraft:quantum_crystal', 'oalgocraft:celestial_gold_ingot',
  'oalgocraft:dimensional_alloy_ingot', 'oalgocraft:abyssal_ingot',
  'oalgocraft:singularity_core'
];
const ARMOR = [
  {helmet:1,chestplate:3,leggings:2,boots:1},{helmet:1,chestplate:3,leggings:3,boots:1},
  {helmet:2,chestplate:5,leggings:3,boots:2},{helmet:2,chestplate:6,leggings:5,boots:2},
  {helmet:3,chestplate:7,leggings:5,boots:2},{helmet:3,chestplate:7,leggings:6,boots:3},
  {helmet:3,chestplate:8,leggings:6,boots:3},{helmet:4,chestplate:8,leggings:7,boots:3},
  {helmet:4,chestplate:9,leggings:7,boots:4},{helmet:4,chestplate:9,leggings:8,boots:4},
  {helmet:5,chestplate:10,leggings:8,boots:4},{helmet:5,chestplate:10,leggings:9,boots:5},
  {helmet:5,chestplate:11,leggings:9,boots:5},{helmet:6,chestplate:11,leggings:10,boots:6},
  {helmet:6,chestplate:12,leggings:10,boots:6},{helmet:7,chestplate:12,leggings:11,boots:7}
];
const TOUGHNESS = [0,0.1,0.25,0.5,1.0,1.5,2.0,2.5,3.0,3.5,4.0,4.5,5.0,5.5,6.0,6.5];
const KNOCKBACK = [0,0,0,0.02,0.04,0.06,0.08,0.10,0.12,0.15,0.18,0.22,0.25,0.28,0.32,0.35];
const TOOL_RECIPE_MATERIAL = [
  'minecraft:flint','minecraft:stone','#c:ingots/copper','#c:ingots/bronze',
  'oalgocraft:wrought_iron_ingot','#c:ingots/steel','oalgocraft:arcane_steel_ingot',
  'oalgocraft:industrial_steel_ingot','oalgocraft:voltaic_alloy_ingot',
  'oalgocraft:irradiated_alloy_ingot','oalgocraft:titanium_ingot',
  'oalgocraft:quantum_crystal','oalgocraft:celestial_gold_ingot',
  'oalgocraft:dimensional_alloy_ingot','oalgocraft:abyssal_ingot',
  'oalgocraft:singularity_core'
];
const HANDLES = [
  'minecraft:bone','minecraft:stick','minecraft:stick','minecraft:stick',
  'minecraft:stick','minecraft:stick','minecraft:stick','minecraft:stick',
  'minecraft:stick','minecraft:stick','minecraft:stick','minecraft:stick',
  'minecraft:stick','minecraft:stick','minecraft:stick','minecraft:stick'
];
const BASE_DAMAGE = {
  pickaxe:1.0, axe:6.0, shovel:1.5, hoe:0.0, sword:3.0, spear:2.2,
  dagger:1.2, greatsword:5.0, halberd:4.3, battle_axe:5.2
};
const TOOL_ATTACK_SPEED = {pickaxe:1.2,axe:0.9,shovel:1.0,hoe:1.0};
const WEAPON_ATTACK_SPEED = {sword:1.6,spear:1.4,dagger:2.4,greatsword:1.1,halberd:1.25,battle_axe:1.0};
const MATERIAL_ITEMS = [
  {id:'wrought_iron_ingot',age:5,name:'Wrought Iron Ingot'},
  {id:'arcane_steel_ingot',age:7,name:'Arcane Steel Ingot'},
  {id:'industrial_steel_ingot',age:8,name:'Industrial Steel Ingot'},
  {id:'voltaic_alloy_ingot',age:9,name:'Voltaic Alloy Ingot'},
  {id:'irradiated_alloy_ingot',age:10,name:'Irradiated Alloy Ingot'},
  {id:'titanium_ingot',age:11,name:'Titanium Ingot'},
  {id:'quantum_crystal',age:12,name:'Quantum Crystal'},
  {id:'celestial_gold_ingot',age:13,name:'Celestial Gold Ingot'},
  {id:'dimensional_alloy_ingot',age:14,name:'Dimensional Alloy Ingot'},
  {id:'abyssal_ingot',age:15,name:'Abyssal Ingot'},
  {id:'singularity_core',age:16,name:'Singularity Core'}
];
const AGE_DATA = AGE_IDS.map((id, i) => ({
  id: id, age: i + 1, prefix: AGE_PREFIXES[i], tool_tier: 'oc_' + id,
  tool_durability: TOOL_DURABILITY[i], armor_durability: ARMOR_DURABILITY[i],
  mining_speed: MINING_SPEED[i], attack_damage_bonus: DAMAGE_BONUS[i],
  enchantability: ENCHANTABILITY[i], harvest_level: HARVEST_LEVEL[i],
  incorrect_blocks_for_drops_tag: INCORRECT_TAGS[HARVEST_LEVEL[i]],
  repair: REPAIR[i], recipe: TOOL_RECIPE_MATERIAL[i], handle: HANDLES[i],
  armor: ARMOR[i], toughness: TOUGHNESS[i], knockback_resistance: KNOCKBACK[i]
}));

let ArmorType26 = null;
try {
  ArmorType26 = Java.loadClass('net.minecraft.world.item.equipment.ArmorType');
} catch (e) {
  ArmorType26 = null;
}
const IS_MODERN_ARMOR = ArmorType26 !== null;
const ArmorItemType = IS_MODERN_ARMOR ? ArmorType26 : Java.loadClass('net.minecraft.world.item.ArmorItem$Type');
const JavaMap = Java.loadClass('java.util.Map');
const JavaInteger = Java.loadClass('java.lang.Integer');
const SoundEvents = Java.loadClass('net.minecraft.sounds.SoundEvents');
const Identifier26 = IS_MODERN_ARMOR ? Java.loadClass('net.minecraft.resources.Identifier') : null;

const ARMOR_MATERIALS_26 = {};
const REPAIR_TAG_IDS_26 = {};
const INCORRECT_TAG_IDS_26 = {};
const TIERS_26 = {};
if (IS_MODERN_ARMOR) {
  var McArmorMaterial = Java.loadClass('net.minecraft.world.item.equipment.ArmorMaterial');
  var McEquipmentAssets = Java.loadClass('net.minecraft.world.item.equipment.EquipmentAssets');
  var McResourceKey = Java.loadClass('net.minecraft.resources.ResourceKey');
  var McTagKey = Java.loadClass('net.minecraft.tags.TagKey');
  var McRegistries = Java.loadClass('net.minecraft.core.registries.Registries');
  var McMutableToolTier = Java.loadClass('dev.latvian.mods.kubejs.item.MutableToolTier');
  var McToolMaterial = Java.loadClass('net.minecraft.world.item.ToolMaterial');
  INCORRECT_TAGS.forEach(tag => {
    INCORRECT_TAG_IDS_26[tag] = Identifier26.parse(tag);
  });
  AGE_DATA.forEach(age => {
    var defense = JavaMap.of(
      ArmorItemType.BOOTS, JavaInteger.valueOf(age.armor.boots),
      ArmorItemType.LEGGINGS, JavaInteger.valueOf(age.armor.leggings),
      ArmorItemType.CHESTPLATE, JavaInteger.valueOf(age.armor.chestplate),
      ArmorItemType.HELMET, JavaInteger.valueOf(age.armor.helmet)
    );
    var durabilityMultiplier = Math.max(1, Math.round(age.armor_durability / 15));
    var repairTagId = Identifier26.fromNamespaceAndPath('oalgocraft', 'repair/' + age.id);
    var incorrectTagId = INCORRECT_TAG_IDS_26[age.incorrect_blocks_for_drops_tag];
    REPAIR_TAG_IDS_26[age.id] = repairTagId;
    var repairTag = McTagKey.create(McRegistries.ITEM, repairTagId);
    var assetId = McResourceKey.create(McEquipmentAssets.ROOT_ID, Identifier26.fromNamespaceAndPath('oalgocraft', age.id));
    ARMOR_MATERIALS_26[age.id] = new McArmorMaterial(
      durabilityMultiplier,
      defense,
      age.enchantability,
      SoundEvents.ARMOR_EQUIP_IRON,
      age.toughness,
      age.knockback_resistance,
      repairTag,
      assetId
    );
    var tier26 = new McMutableToolTier(McToolMaterial.IRON);
    tier26.setUses(age.tool_durability);
    tier26.setSpeed(age.mining_speed);
    tier26.setAttackDamageBonus(age.attack_damage_bonus);
    tier26.setEnchantmentValue(age.enchantability);
    tier26.setRepairItemsTag(repairTagId);
    tier26.setIncorrectBlocksForDropsTag(incorrectTagId);
    TIERS_26[age.id] = tier26;
  });
}

ItemEvents.toolTierRegistry(event => {
  AGE_DATA.forEach(age => event.add(age.tool_tier, tier => {
    tier.uses = age.tool_durability;
    tier.speed = age.mining_speed;
    tier.attackDamageBonus = age.attack_damage_bonus;
    tier.enchantmentValue = age.enchantability;
    // Tag ingredient: resolved lazily, so it may name items registered later in this script.
    if (IS_MODERN_ARMOR) {
      tier.repairItemsTag = REPAIR_TAG_IDS_26[age.id];
      tier.incorrectBlocksForDropsTag = INCORRECT_TAG_IDS_26[age.incorrect_blocks_for_drops_tag];
    } else {
      tier.repairIngredient = Ingredient.of('#oalgocraft:repair/' + age.id);
      tier.incorrectBlocksForDropsTag = age.incorrect_blocks_for_drops_tag;
    }
  }));
});

if (!IS_MODERN_ARMOR) {
  StartupEvents.registry('armor_material', event => {
    AGE_DATA.forEach(age => {
      const defense = JavaMap.of(
        ArmorItemType.BOOTS, JavaInteger.valueOf(age.armor.boots),
        ArmorItemType.LEGGINGS, JavaInteger.valueOf(age.armor.leggings),
        ArmorItemType.CHESTPLATE, JavaInteger.valueOf(age.armor.chestplate),
        ArmorItemType.HELMET, JavaInteger.valueOf(age.armor.helmet)
      );
      event.create('oalgocraft:' + age.id)
        .defense(defense)
        .enchantmentValue(age.enchantability)
        .equipSound(SoundEvents.ARMOR_EQUIP_IRON)
        .repairIngredient(() => Ingredient.of('#oalgocraft:repair/' + age.id))
        .toughness(age.toughness)
        .knockbackResistance(age.knockback_resistance);
      // In 1.21.1 this material id resolves to textures/models/armor/<id>_layer_1/2.png.
    });
  });
}

StartupEvents.registry('item', event => {
  const WEAPON_SET = {sword:true, spear:true, dagger:true, greatsword:true, halberd:true, battle_axe:true};
  const ARMOR_SLOT_SET = {helmet:true, chestplate:true, leggings:true, boots:true};
  AGE_DATA.forEach(age => GEAR_TYPES.forEach(kind => {
    const id = 'oalgocraft:' + age.id + '_' + kind;
    const builderType = WEAPON_SET[kind] ? 'sword' : kind;
    const builder = event.create(id, builderType);
    if (ARMOR_SLOT_SET[kind]) {
      if (IS_MODERN_ARMOR) {
        builder.material = ARMOR_MATERIALS_26[age.id];
      } else {
        builder.material('oalgocraft:' + age.id).maxDamage(age.armor_durability);
      }
      return;
    }
    const speed = WEAPON_ATTACK_SPEED[kind] === undefined
      ? TOOL_ATTACK_SPEED[kind]
      : WEAPON_ATTACK_SPEED[kind] + age.age * 0.025 - 0.025;
    if (IS_MODERN_ARMOR) {
      builder.tier(TIERS_26[age.id])
        .attackDamageBaseline(BASE_DAMAGE[kind])
        .speedBaseline(speed - 4.0);
    } else {
      builder.tier(age.tool_tier)
        .attackDamageBaseline(BASE_DAMAGE[kind])
        .speedBaseline(speed - 4.0);
    }
  }));

  MATERIAL_ITEMS.forEach(material => {
    event.create('oalgocraft:' + material.id).displayName(material.name);
  });

  AGE_DATA.forEach((age, index) => {
    event.create('oalgocraft:relic_' + QUEST_AGE_KEYS[index])
      .displayName('Age Relic: ' + age.prefix)
      .maxStackSize(1);
  });

  [7, 9, 13, 14, 15, 16].forEach(ageNumber => {
    const age = AGE_DATA[ageNumber - 1];
    event.create('oalgocraft:attunement_age' + String(ageNumber).padStart(2, '0'))
      .displayName('Attunement Sigil: ' + age.prefix)
      .maxStackSize(1);
  });

  event.create('oalgocraft:age_guide')
    .displayName('OalgoCraft Age Guide')
    .maxStackSize(1);
  event.create('oalgocraft:singularity_catalyst')
    .displayName('Singularity Catalyst')
    .maxStackSize(1);
});
