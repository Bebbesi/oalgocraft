/*
 * Runtime tag contents still need validation in a loaded pack. Provider files
 * were found in the installed jars for:
 *   #c:ingots/copper  (Quark, Goety)
 *   #c:ingots/bronze  (Mekanism, Create Big Cannons)
 *   #c:ingots/steel   (Mekanism, Immersive Engineering, Ad Astra, others)
 *   #c:ingots/lead    (Mekanism, Immersive Engineering, Create Nuclear)
 *   #c:ingots/uranium (Mekanism, Immersive Engineering)
 * Check that NeoForge merges these common tags as expected.
 * The oalgocraft material outputs are registered by oalgocraft_gear.js.
 */
(function () {
const AGE_IDS = [
  'primitive', 'stone', 'copper', 'bronze', 'wrought_iron', 'medieval_steel',
  'arcane_steel', 'industrial_steel', 'voltaic', 'irradiated', 'titanium',
  'quantum', 'celestial_gold', 'dimensional', 'abyssal', 'singularity'
];
const GEAR_TYPES = [
  'pickaxe', 'axe', 'shovel', 'hoe', 'sword', 'spear', 'dagger', 'greatsword',
  'halberd', 'battle_axe', 'helmet', 'chestplate', 'leggings', 'boots'
];
const RECIPE_MATERIAL = [
  'minecraft:flint', 'minecraft:stone', '#c:ingots/copper', '#c:ingots/bronze',
  'oalgocraft:wrought_iron_ingot', '#c:ingots/steel', 'oalgocraft:arcane_steel_ingot',
  'oalgocraft:industrial_steel_ingot', 'oalgocraft:voltaic_alloy_ingot',
  'oalgocraft:irradiated_alloy_ingot', 'oalgocraft:titanium_ingot',
  'oalgocraft:quantum_crystal', 'oalgocraft:celestial_gold_ingot',
  'oalgocraft:dimensional_alloy_ingot', 'oalgocraft:abyssal_ingot',
  'oalgocraft:singularity_core'
];
const HANDLES = [
  'minecraft:bone', 'minecraft:stick', 'minecraft:stick', 'minecraft:stick',
  'minecraft:stick', 'minecraft:stick', 'minecraft:stick', 'minecraft:stick',
  'minecraft:stick', 'minecraft:stick', 'minecraft:stick', 'minecraft:stick',
  'minecraft:stick', 'minecraft:stick', 'minecraft:stick', 'minecraft:stick'
];
const SHAPES = {
  pickaxe: ['MMM',' H ',' H '],
  axe: ['MM ','MH ',' H '],
  shovel: ['M','H','H'],
  hoe: ['MM ',' H ',' H '],
  sword: ['M','M','H'],
  spear: ['  M',' H ','H  '],
  dagger: ['M','H'],
  greatsword: ['MMM','MMM',' H '],
  halberd: ['MM ','HM ',' H '],
  battle_axe: ['MM ','MMM',' H '],
  helmet: ['MMM','M M'],
  chestplate: ['M M','MMM','MMM'],
  leggings: ['MMM','M M','M M'],
  boots: ['M M','M M']
};
const MATERIAL_RECIPES = [
  {id:'wrought_iron_ingot',pattern:['II','IC'],ingredients:{I:'minecraft:iron_ingot',C:'minecraft:coal'}},
  {id:'arcane_steel_ingot',pattern:[' S ','SAS',' L '],ingredients:{S:'#c:ingots/steel',A:'minecraft:amethyst_shard',L:'minecraft:lapis_lazuli'}},
  {id:'industrial_steel_ingot',pattern:['SCS',' R ','SCS'],ingredients:{S:'#c:ingots/steel',C:'minecraft:copper_ingot',R:'minecraft:redstone'}},
  {id:'voltaic_alloy_ingot',pattern:['CGC',' R ','CGC'],ingredients:{C:'#c:ingots/copper',G:'minecraft:gold_ingot',R:'minecraft:redstone'}},
  {id:'irradiated_alloy_ingot',pattern:['LUL','UGU','LUL'],ingredients:{L:'#c:ingots/lead',U:'#c:ingots/uranium',G:'minecraft:glowstone_dust'}},
  {id:'titanium_ingot',pattern:['SDS','DRD','SDS'],ingredients:{S:'#c:ingots/steel',D:'minecraft:diamond',R:'minecraft:redstone'}},
  {id:'quantum_crystal',pattern:['DED','EAE','DED'],ingredients:{D:'minecraft:diamond',E:'minecraft:echo_shard',A:'minecraft:amethyst_shard'}},
  {id:'celestial_gold_ingot',pattern:['GGG','GNG','GGG'],ingredients:{G:'minecraft:gold_ingot',N:'minecraft:nether_star'}},
  {id:'dimensional_alloy_ingot',pattern:['NEN','EAE','NEN'],ingredients:{N:'minecraft:netherite_scrap',E:'minecraft:ender_pearl',A:'minecraft:amethyst_shard'}},
  {id:'abyssal_ingot',pattern:['NSN','SWS','NSN'],ingredients:{N:'minecraft:netherite_scrap',S:'minecraft:soul_sand',W:'minecraft:wither_skeleton_skull'}},
  {id:'singularity_core',pattern:['NDN','DGD','NDN'],ingredients:{N:'minecraft:netherite_ingot',D:'minecraft:dragon_breath',G:'minecraft:nether_star'}}
];
const RELIC_RECIPES = [
  {age:'primitive',pattern:[' FB','FB ','   '],ingredients:{F:'minecraft:flint',B:'minecraft:bone'}},
  {age:'stone',pattern:[' S ','SFS',' S '],ingredients:{S:'minecraft:stone',F:'minecraft:flint'}},
  {age:'copper',pattern:[' C ','CLC',' C '],ingredients:{C:'minecraft:copper_ingot',L:'minecraft:lapis_lazuli'}},
  {age:'bronze',pattern:[' B ','BGB',' B '],ingredients:{B:'#c:ingots/bronze',G:'minecraft:gold_nugget'}},
  {age:'iron',pattern:[' I ','IRI',' I '],ingredients:{I:'oalgocraft:wrought_iron_ingot',R:'minecraft:redstone'}},
  {age:'medieval',pattern:[' S ','SPS',' S '],ingredients:{S:'#c:ingots/steel',P:'minecraft:shield'}},
  {age:'renaissance',pattern:[' A ','AGA',' A '],ingredients:{A:'oalgocraft:arcane_steel_ingot',G:'ars_nouveau:source_gem'}},
  {age:'industrial',pattern:[' I ','IPI',' I '],ingredients:{I:'oalgocraft:industrial_steel_ingot',P:'create:precision_mechanism'}},
  {age:'electrical',pattern:[' V ','VRV',' V '],ingredients:{V:'oalgocraft:voltaic_alloy_ingot',R:'minecraft:redstone_block'}},
  {age:'atomic',pattern:[' I ','IUI',' I '],ingredients:{I:'oalgocraft:irradiated_alloy_ingot',U:'#c:ingots/uranium'}},
  {age:'futuristic',pattern:[' T ','TCT',' T '],ingredients:{T:'oalgocraft:titanium_ingot',C:'computercraft:computer_normal'}},
  {age:'cosmic',pattern:[' Q ','QDQ',' Q '],ingredients:{Q:'oalgocraft:quantum_crystal',D:(Platform.isLoaded('eternal_starlight') ? 'eternal_starlight:starlit_diamond' : 'minecraft:echo_shard')}},
  {age:'divine',pattern:[' G ','GNG',' G '],ingredients:{G:'oalgocraft:celestial_gold_ingot',N:'minecraft:nether_star'}},
  {age:'dimensional',pattern:[' D ','DPE',' D '],ingredients:{D:'oalgocraft:dimensional_alloy_ingot',P:'minecraft:ender_pearl',E:'minecraft:ender_eye'}},
  {age:'oblivion',pattern:[' A ','ASA',' A '],ingredients:{A:'oalgocraft:abyssal_ingot',S:'minecraft:wither_skeleton_skull'}},
  {age:'singularity',pattern:[' S ','SIS',' S '],ingredients:{S:'oalgocraft:singularity_core',I:'avaritia:infinity_ingot'}}
];
const ATTUNEMENT_RECIPES = [
  {age:7,pattern:[' A ','APA',' A '],ingredients:{A:'oalgocraft:arcane_steel_ingot',P:'minecraft:amethyst_shard'}},
  {age:9,pattern:[' V ','VRV',' V '],ingredients:{V:'oalgocraft:voltaic_alloy_ingot',R:'minecraft:redstone'}},
  {age:13,pattern:['CGC','GNG','CGC'],ingredients:{C:'minecraft:glowstone_dust',G:'oalgocraft:celestial_gold_ingot',N:'minecraft:nether_star'}},
  {age:14,pattern:['ODO','DPE','ODO'],ingredients:{D:'oalgocraft:dimensional_alloy_ingot',E:'minecraft:ender_eye',O:'minecraft:crying_obsidian',P:'minecraft:ender_pearl'}},
  {age:15,pattern:[' A ','ASA',' A '],ingredients:{A:'oalgocraft:abyssal_ingot',S:'minecraft:soul_sand'}},
  {age:16,pattern:[' S ','SDS',' S '],ingredients:{S:'oalgocraft:singularity_core',D:'minecraft:dragon_breath'}}
];

ServerEvents.recipes(event => {
  MATERIAL_RECIPES.forEach(recipe => {
    event.shaped('oalgocraft:' + recipe.id, recipe.pattern, recipe.ingredients).id('oalgocraft:' + recipe.id);
  });

  event.shapeless('oalgocraft:age_guide', ['minecraft:book', 'minecraft:stick']).id('oalgocraft:age_guide');
  RELIC_RECIPES.forEach(recipe => {
    event.shaped('oalgocraft:relic_' + recipe.age, recipe.pattern, recipe.ingredients).id('oalgocraft:relic_' + recipe.age);
  });
  ATTUNEMENT_RECIPES.forEach(recipe => {
    const attId = 'oalgocraft:attunement_age' + String(recipe.age).padStart(2, '0');
    event.shaped(attId, recipe.pattern, recipe.ingredients).id(attId);
  });

  AGE_IDS.forEach((ageId, index) => {
    GEAR_TYPES.forEach(kind => {
      const ingredients = {M: RECIPE_MATERIAL[index]};
      if (SHAPES[kind].join('').indexOf('H') >= 0) {
        ingredients.H = HANDLES[index];
      }
      const gearId = 'oalgocraft:' + ageId + '_' + kind;
      event.shaped(gearId, SHAPES[kind], ingredients).id(gearId);
    });
  });
});
})();
