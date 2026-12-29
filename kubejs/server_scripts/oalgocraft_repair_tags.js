// Repair material tags for the OalgoCraft Age gear tiers (see startup_scripts/oalgocraft_gear.js).
// The tool tiers / armor materials repair with '#oalgocraft:repair/<age id>' so the startup script never
// references an item before it is registered.
(function () {
const OC_REPAIR = {
  primitive: 'minecraft:flint', stone: 'minecraft:stone', copper: '#c:ingots/copper', bronze: '#c:ingots/bronze',
  wrought_iron: 'oalgocraft:wrought_iron_ingot', medieval_steel: '#c:ingots/steel', arcane_steel: 'oalgocraft:arcane_steel_ingot',
  industrial_steel: 'oalgocraft:industrial_steel_ingot', voltaic: 'oalgocraft:voltaic_alloy_ingot',
  irradiated: 'oalgocraft:irradiated_alloy_ingot', titanium: 'oalgocraft:titanium_ingot', quantum: 'oalgocraft:quantum_crystal',
  celestial_gold: 'oalgocraft:celestial_gold_ingot', dimensional: 'oalgocraft:dimensional_alloy_ingot',
  abyssal: 'oalgocraft:abyssal_ingot', singularity: 'oalgocraft:singularity_core'
}
ServerEvents.tags('item', event => {
  Object.keys(OC_REPAIR).forEach(id => event.add('oalgocraft:repair/' + id, OC_REPAIR[id]))
})
})();
