/*
 * Shapeless recovery recipes for the 16 OalgoCraft Age GuideME books (age_01..age_16).
 * Every recipe pairs oalgocraft:age_guide (crafted from book + stick in Age 1) with a
 * distinct Age signature material so players can replace any lost tome with zero
 * collisions against vanilla, modded, or OalgoCraft gear recipes.
 *
 * Uses raw MC 26.4 minecraft:crafting_shapeless JSON via event.custom so Data Components
 * (guideme:guide_id + minecraft:item_model) serialize identically to native recipes.
 */
(function () {
const AGE_BOOK_RECOVERY = [
  { age: 1,  item: 'minecraft:bone' },
  { age: 2,  item: 'minecraft:cobblestone' },
  { age: 3,  item: 'minecraft:copper_ingot' },
  { age: 4,  item: '#c:ingots/bronze' },
  { age: 5,  item: 'oalgocraft:wrought_iron_ingot' },
  { age: 6,  item: '#c:ingots/steel' },
  { age: 7,  item: 'oalgocraft:arcane_steel_ingot' },
  { age: 8,  item: 'oalgocraft:industrial_steel_ingot' },
  { age: 9,  item: 'oalgocraft:voltaic_alloy_ingot' },
  { age: 10, item: 'oalgocraft:irradiated_alloy_ingot' },
  { age: 11, item: 'oalgocraft:titanium_ingot' },
  { age: 12, item: 'oalgocraft:quantum_crystal' },
  { age: 13, item: 'oalgocraft:celestial_gold_ingot' },
  { age: 14, item: 'oalgocraft:dimensional_alloy_ingot' },
  { age: 15, item: 'oalgocraft:abyssal_ingot' },
  { age: 16, item: 'oalgocraft:singularity_core' }
];

ServerEvents.recipes(event => {
  AGE_BOOK_RECOVERY.forEach(entry => {
    const nn = String(entry.age).padStart(2, '0');
    const guideId = 'oalgocraft:age_' + nn;
    const modelId = 'oalgocraft:age_book_' + nn;
    event.custom({
      type: 'minecraft:crafting_shapeless',
      category: 'misc',
      ingredients: [
        'oalgocraft:age_guide',
        entry.item
      ],
      result: {
        id: 'guideme:guide',
        count: 1,
        components: {
          'guideme:guide_id': guideId,
          'minecraft:item_model': modelId
        }
      }
    }).id('oalgocraft:age_book_' + nn + '_recovery');
  });
});
})();
