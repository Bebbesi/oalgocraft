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

## Tappe Obbligatorie della Rete ME

1. **Coltiva quarzo certus (`a11_step_certus`):** Raccogli **16x <ItemLink id="ae2:certus_quartz_crystal" />**. Segui una <ItemLink id="ae2:meteorite_compass" /> verso un meteorite per trovare i blocchi *budding* e i **4 stampi** dell'Inscriber (<ItemLink id="ae2:silicon_press" />, <ItemLink id="ae2:logic_processor_press" />, <ItemLink id="ae2:calculation_processor_press" />, <ItemLink id="ae2:engineering_processor_press" />). Getta certus carico + pietrarossa + quarzo del Nether nell'acqua per creare <ItemLink id="ae2:fluix_crystal" />!
2. **Alimenta una rete ME (`a11_step_me_controller`):** Piazza **1x <ItemLink id="ae2:controller" />** (premia con 2 processori di calcolo). Alimentalo con energia FE (o via <ItemLink id="ae2:energy_acceptor" />). Ogni faccia fornisce **32 canali** con <ItemLink id="ae2:fluix_smart_dense_cable" /> (8 canali sui cavi normali).
3. **Installa un'unità ME (`a11_step_me_drive`):** Collega **1x <ItemLink id="ae2:drive" />** (premia con 2 processori di calcolo) e inserisci le celle di memoria formattate.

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

## Missioni Facoltative: Archivio e Autocrafting

- **Formatta una cella ME 4k (`a11_storage`, facoltativa):** Crea **1x <ItemLink id="ae2:item_storage_cell_4k" />** (premia con 4x <ItemLink id="ae2:calculation_processor" />). Più avanti potrai passare a <ItemLink id="megacells:item_storage_cell_1m" />!
- **Installa un assemblatore molecolare (`a11_automation`, facoltativa):** Crea **1x <ItemLink id="ae2:molecular_assembler" />** (premia con 4x <ItemLink id="ae2:engineering_processor" />). Circonda un <ItemLink id="ae2:pattern_provider" /> con assemblatori e costruisci una CPU di crafting (<ItemLink id="ae2:crafting_unit" /> + <ItemLink id="ae2:4k_crafting_storage" />).
- **Addon wireless e comodità:** Usa <ItemLink id="ae2wtlib:wireless_universal_terminal" /> + <ItemLink id="aeinfinitybooster:infinity_card" /> per accesso infinito ovunque, <ItemLink id="merequester:requester" /> per mantenere scorte automatiche e <ItemLink id="ae2:fluid_storage_cell_4k" /> per i fluidi.

## Dimensioni Tascabili Facoltative Collegate ad AE2

- **Esplora l'Archivio Spaziale AE2 (`a11_frontier_extra_ae2_spatial_storage`):** Archivia intere stanze dentro celle spaziali usando un <ItemLink id="ae2:spatial_io_port" /> (`ae2:spatial_storage`).
- **Esplora la Stanza di Pratica Wireless (`a11_frontier_extra_wcwt_practice`):** Sperimenta i terminali wireless in `wcwt:practice` con <ItemLink id="wcwt:wireless_comprehensive_work_terminal" />. Entrambe ricompensano con **4x <ItemLink id="ad_astra:desh_ingot" />**!
