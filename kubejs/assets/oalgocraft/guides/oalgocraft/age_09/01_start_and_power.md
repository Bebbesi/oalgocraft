---
navigation:
  title: 1. Starter Power & Cables
  parent: index.md
  position: 10
  icon: powah:furnator_basic
item_ids:
  - powah:energy_cable_basic
  - powah:energy_cell_basic
  - powah:furnator_basic
  - powah:solar_panel_basic
  - powah:thermo_generator_basic
  - powah:energizing_orb
  - powah:energizing_rod_basic
  - powah:steel_energized
  - minecraft:redstone_block
---

# 1. Starter Power & Cables

## Step 1 — Enter the Electrical Age (`a09_start`)

Open the quest chapter and check off **Enter the Electrical Age** to mark your active frontier. Keep a stack of iron, redstone, copper, gold, coal, and clay ready—Powah's dielectric paste consumes clay, coal, and blaze powder quickly.

## Step 2 — Bundle Insulated Cables (`a09_field_kit`)

Craft **8x <ItemLink id="powah:energy_cable_basic" />** to wire your very first FE grid. This quest rewards **4x <ItemLink id="powah:steel_energized" />**, saving you an early energizing setup.

<RecipeFor id="powah:energy_cable_basic" fallbackText="Craft Basic Energy Cables with dielectric paste, iron, and redstone." />

**Tip:** Powah cables can be right-clicked at any connector face to switch between *Extract*, *Insert*, *Pull*, or *Disabled* without breaking blocks.

## Step 3 — Power Line Progression (Steps 1/5–5/5)

Once `a09_research` is completed (see [Chapter 2](02_voltaic_alloy_and_gear.md) and [Chapter 4](04_enderio_and_oritech.md)), build the backbone of a resilient electrical room:

1. **Store energy (`a09_step_energy_cell`):** Craft **1x <ItemLink id="powah:energy_cell_basic" />**. Always buffer generators through a cell so spikes from furnaces, autocrafters, or energizing rods never brown out your storage grid.
2. **Burn fuel for power (`a09_step_furnator`):** Craft **1x <ItemLink id="powah:furnator_basic" />** and feed it coal, charcoal, or dried kelp blocks. Route its output into your Energy Cell via Basic Energy Cables.
3. **Wire a storage network (`a09_step_rs_controller`):** Craft **1x <ItemLink id="refinedstorage:controller" />** (covered in depth in [Chapter 3](03_storage_and_logistics.md)).
4. **Stockpile redstone (`a09_step_redstone_block`):** Compact **4x <ItemLink id="minecraft:redstone_block" />** (36 dust). Nearly every Powah, Ender IO, and Oritech component drinks redstone.
5. **Catch the sun (`a09_step_solar`):** Mount **1x <ItemLink id="powah:solar_panel_basic" />** under open sky. Solar panels give zero-maintenance daytime FE for chunk loaders, remote terminals, and quiet base automation.

<ItemGrid>
  <ItemIcon id="powah:energy_cell_basic" />
  <ItemIcon id="powah:furnator_basic" />
  <ItemIcon id="refinedstorage:controller" />
  <ItemIcon id="minecraft:redstone_block" />
  <ItemIcon id="powah:solar_panel_basic" />
</ItemGrid>

## Optional Upgrades: Thermo Power & Energizing

- **Start a thermo generator (`a09_automation`, optional):** Place **1x <ItemLink id="powah:thermo_generator_basic" />** directly above lava or magma (or blazing crystal blocks later) and pump water inside. It runs **24/7 with no fuel consumption**—easily the cleanest early continuous generator.
- **Build a Powah energizing orb (`a09_energy_node`, optional):** Place **1x <ItemLink id="powah:energizing_orb" />** surrounded by powered **<ItemLink id="powah:energizing_rod_basic" />** rods within a 4-block radius. Drop ingredients into the orb to craft <ItemLink id="powah:steel_energized" />, <ItemLink id="powah:crystal_blazing" />, <ItemLink id="powah:crystal_niotic" />, and <ItemLink id="powah:crystal_spirited" />.
- **Next-tier generation:** Look into <ItemLink id="powah:magmator_basic" /> (lava fuel) and <ItemLink id="powah:reactor_basic" /> (uraninite once you approach Age 10), plus <ItemLink id="powah:player_transmitter_basic" /> to recharge items directly in your inventory.
