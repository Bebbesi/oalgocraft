---
navigation:
  title: 3. Applied Energistics 2
  parent: index.md
  position: 30
  icon: ae2:controller
item_ids:
  - ae2:certus_quartz_crystal
  - ae2:fluix_crystal
  - ae2:controller
  - ae2:drive
  - ae2:item_storage_cell_4k
  - ae2:molecular_assembler
  - ae2:inscriber
  - ae2:spatial_io_port
  - wcwt:wireless_comprehensive_work_terminal
---

# 3. Applied Energistics 2

## Mandatory ME Network Milestones

1. **Grow certus quartz (`a11_step_certus`):** Collect **16x <ItemLink id="ae2:certus_quartz_crystal" />**. Hunt meteorites using an <ItemLink id="ae2:meteorite_compass" /> to find budding Certus blocks and all **4 Inscriber Presses** (<ItemLink id="ae2:silicon_press" />, <ItemLink id="ae2:logic_processor_press" />, <ItemLink id="ae2:calculation_processor_press" />, <ItemLink id="ae2:engineering_processor_press" />). Toss charged certus + redstone + nether quartz into water to grow <ItemLink id="ae2:fluix_crystal" />!
2. **Power an ME network (`a11_step_me_controller`):** Place **1x <ItemLink id="ae2:controller" />** (rewards 2x calculation processors). Feed FE directly (or via <ItemLink id="ae2:energy_acceptor" />). Each face delivers **32 channels** over <ItemLink id="ae2:fluix_smart_dense_cable" /> (8 channels on normal smart/glass cable).
3. **Install an ME drive (`a11_step_me_drive`):** Connect **1x <ItemLink id="ae2:drive" />** (rewards 2x calculation processors) and slide in formatted storage cells.

<ItemGrid>
  <ItemIcon id="ae2:inscriber" />
  <ItemIcon id="ae2:charger" />
  <ItemIcon id="ae2:controller" />
  <ItemIcon id="ae2:drive" />
  <ItemIcon id="ae2:crafting_terminal" />
  <ItemIcon id="ae2:pattern_encoding_terminal" />
  <ItemIcon id="ae2:pattern_provider" />
  <ItemIcon id="ae2:molecular_assembler" />
</ItemGrid>

## Optional Storage & Autocrafting Quests

- **Format a 4k ME cell (`a11_storage`, optional):** Craft **1x <ItemLink id="ae2:item_storage_cell_4k" />** (rewards 4x <ItemLink id="ae2:calculation_processor" />). Later upgrade to <ItemLink id="megacells:item_storage_cell_1m" /> for massive endgame storage!
- **Assemble a molecular crafter (`a11_automation`, optional):** Craft **1x <ItemLink id="ae2:molecular_assembler" />** (rewards 4x <ItemLink id="ae2:engineering_processor" />). Surround a <ItemLink id="ae2:pattern_provider" /> with Molecular Assemblers and build a multiblock Crafting CPU (<ItemLink id="ae2:crafting_unit" /> + <ItemLink id="ae2:4k_crafting_storage" />) for hands-free autocrafting.
- **Wireless & QoL addons:** Combine wireless terminals with <ItemLink id="ae2wtlib:wireless_universal_terminal" /> + <ItemLink id="aeinfinitybooster:infinity_card" />, automate stock levels with <ItemLink id="merequester:requester" />, and store bulk fluids/items via <ItemLink id="ae2:fluid_storage_cell_4k" />.

## Optional Pocket Dimensions Linked to AE2

- **Chart AE2 Spatial Storage (`a11_frontier_extra_ae2_spatial_storage`):** Capture rooms inside spatial cells using an <ItemLink id="ae2:spatial_io_port" /> (dimension `ae2:spatial_storage`).
- **Chart the Wireless Practice Room (`a11_frontier_extra_wcwt_practice`):** Test wireless terminals in `wcwt:practice` using <ItemLink id="wcwt:wireless_comprehensive_work_terminal" />. Both quests reward **4x <ItemLink id="ad_astra:desh_ingot" />**!
