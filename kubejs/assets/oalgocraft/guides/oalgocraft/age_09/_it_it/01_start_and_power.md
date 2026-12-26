---
navigation:
  title: 1. Energia e Cavi Base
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

# 1. Energia e Cavi Base

## Passo 1 — Entra nell'Età Elettrica (`a09_start`)

Apri il capitolo missioni e spunta **Entra nell'Età Elettrica** per attivare la progressione. Prepara buone scorte di ferro, pietrarossa, rame, oro, carbone e argilla: la pasta dielettrica di Powah consuma argilla, carbone e polvere di blaze molto in fretta.

## Passo 2 — Prepara cavi isolati (`a09_field_kit`)

Crea **8x <ItemLink id="powah:energy_cable_basic" />** per cablare la tua prima rete FE. La missione ricompensa con **4x <ItemLink id="powah:steel_energized" />**, dandoti un ottimo vantaggio iniziale prima ancora dell'energizzazione.

<RecipeFor id="powah:energy_cable_basic" fallbackText="Crea i cavi energetici base con pasta dielettrica, ferro e pietrarossa." />

**Consiglio:** puoi cliccare col tasto destro sul connettore di ogni cavo Powah per impostare la faccia su *Estrazione*, *Inserimento* o *Disattivata* senza rompere i blocchi.

## Passo 3 — Linea Energetica Principale (Passi 1/5–5/5)

Dopo aver completato `a09_research` (vedi [Capitolo 2](02_voltaic_alloy_and_gear.md) e [Capitolo 4](04_enderio_and_oritech.md)), costruisci l'ossatura della tua sala macchine:

1. **Accumula energia (`a09_step_energy_cell`):** Crea **1x <ItemLink id="powah:energy_cell_basic" />**. Collega sempre i generatori a una cella tampone per evitare che i picchi di consumo spengano la rete di archiviazione.
2. **Brucia combustibile per energia (`a09_step_furnator`):** Crea **1x <ItemLink id="powah:furnator_basic" />** e alimentalo con carbone, carbonella o blocchi di alghe essiccate. Porta l'uscita alla Cella Energetica con i cavi base.
3. **Cabla una rete di archiviazione (`a09_step_rs_controller`):** Crea **1x <ItemLink id="refinedstorage:controller" />** (approfondito nel [Capitolo 3](03_storage_and_logistics.md)).
4. **Accumula pietrarossa (`a09_step_redstone_block`):** Compatta **4x <ItemLink id="minecraft:redstone_block" />** (36 polveri). Quasi ogni componente Powah, Ender IO e Oritech richiede pietrarossa in abbondanza.
5. **Cattura il sole (`a09_step_solar`):** Posiziona **1x <ItemLink id="powah:solar_panel_basic" />** sotto il cielo aperto. Genera FE gratis durante il giorno senza carburante, perfetto per avamposti remoti e chunk loader.

<ItemGrid>
  <ItemIcon id="powah:energy_cell_basic" />
  <ItemIcon id="powah:furnator_basic" />
  <ItemIcon id="refinedstorage:controller" />
  <ItemIcon id="minecraft:redstone_block" />
  <ItemIcon id="powah:solar_panel_basic" />
</ItemGrid>

## Potenziamenti Facoltativi: Termoelettrico ed Energizzazione

- **Avvia un generatore termico (`a09_automation`, facoltativa):** Posiziona **1x <ItemLink id="powah:thermo_generator_basic" />** sopra un blocco di lava (o un blocco di cristallo ardente in seguito) e forniscigli acqua. Produce energia **24 ore su 24 senza bruciare combustibile**: è il generatore continuo più comodo dell'Età 9.
- **Costruisci una sfera energizzante Powah (`a09_energy_node`, facoltativa):** Piazza **1x <ItemLink id="powah:energizing_orb" />** e orienta verso di essa una o più **<ItemLink id="powah:energizing_rod_basic" />** entro 4 blocchi di distanza. Inserisci gli ingredienti nella sfera per forgiare <ItemLink id="powah:steel_energized" />, <ItemLink id="powah:crystal_blazing" />, <ItemLink id="powah:crystal_niotic" /> e <ItemLink id="powah:crystal_spirited" />.
- **Produzione futura:** Quando avrai più risorse, valuta anche <ItemLink id="powah:magmator_basic" /> (lava) e <ItemLink id="powah:player_transmitter_basic" /> per ricaricare gli oggetti direttamente nell'inventario.
