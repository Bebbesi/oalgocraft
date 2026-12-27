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
  - powah:crystal_niotic
  - minecraft:redstone_block
---

# 1. Energia e Cavi Base

## Passo 1 — Entra nell'Età Elettrica

Apri il capitolo missioni e spunta **Entra nell'Età Elettrica** per ricevere la guida dell'Età Elettrica e avviare la rete energetica. Tieni pronti ferro, pietrarossa, rame, oro, carbone e argilla: la Pasta Dielettrica di Powah consuma carbone, argilla e un secchio di lava o polvere di blaze.

## Passo 2 — Linea Energetica Principale (Passi 1/5–5/5)

Costruisci la tua sala macchine seguendo l'ordine esatto dell'energia:

1. **Accumula pietrarossa (Passo 1/5):** Compatta **4x <ItemLink id="minecraft:redstone_block" />** (36 polveri). Quasi ogni componente Powah, Ender IO e Oritech richiede pietrarossa, e questa tappa apre sia **Ottieni la lega voltaica** ([Capitolo 2](02_voltaic_alloy_and_gear.md)) sia il tuo primo generatore (premia con **2x <ItemLink id="powah:crystal_blazing" />** + **130 XP**).
2. **Brucia combustibile per energia (Passo 2/5):** Prepara un Furnator iniziale con Pasta Dielettrica, Involucro Dielettrico e Condensatori Base, poi potenzialo (5 lingotti di ferro, 2 Condensatori Base e 1 Involucro Dielettrico) in **1x <ItemLink id="powah:furnator_basic" />** per energia FE continua a carbone (premia con **2x <ItemLink id="powah:crystal_blazing" />** + **130 XP**).
3. **Accumula energia (Passo 3/5):** Crea **1x <ItemLink id="powah:energy_cell_basic" />** (4 lingotti di ferro, 4 Condensatori Base e 1 Involucro Dielettrico, oppure potenziando due celle iniziali) per assorbire i picchi di consumo tra il Furnator e i macchinari (premia con **130 XP**).
4. **Cabla una rete di archiviazione (Passo 4/5):** Una volta pronta la Cella Energetica, crea **1x <ItemLink id="refinedstorage:controller" />** (approfondito nel [Capitolo 3](03_storage_and_logistics.md); premia con **2x <ItemLink id="powah:crystal_blazing" />** + **130 XP**).
5. **Cattura il sole (Passo 5/5):** Unisci 3 Pannelli Solari iniziali, 2 Condensatori Base, 1 Involucro Dielettrico e 3 lingotti di ferro per **1x <ItemLink id="powah:solar_panel_basic" />** sotto il cielo aperto, ottenendo FE diurna senza carburante (premia con **2x <ItemLink id="powah:steel_energized" />** + **133 XP**).

<ItemGrid>
  <ItemIcon id="minecraft:redstone_block" />
  <ItemIcon id="powah:furnator_basic" />
  <ItemIcon id="powah:energy_cell_basic" />
  <ItemIcon id="refinedstorage:controller" />
  <ItemIcon id="powah:solar_panel_basic" />
</ItemGrid>

## Passo 3 — Prepara cavi isolati

Subito dopo **Brucia combustibile per energia**, crea **8x <ItemLink id="powah:energy_cable_basic" />** per collegare il Furnator a celle energetiche, Alloy Smelter e blocchi Refined Storage (premia con **4x <ItemLink id="powah:steel_energized" />** + **110 XP**).

<RecipeFor id="powah:energy_cable_basic" fallbackText="Crea 12 Cavi Energetici Basic con 6 Aste Dielettriche orizzontali, 2 lingotti di ferro e 1 Condensatore Base (o potenzia i cavi iniziali per 6)." />

**Consiglio:** puoi cliccare col tasto destro sul connettore di ogni cavo Powah per impostare la faccia su *Estrazione*, *Inserimento*, *Prelievo* o *Disattivata* senza rompere i blocchi. Anche **Forgia lega energetica** ([Capitolo 4](04_enderio_and_oritech.md)) si sblocca direttamente dopo **Accumula energia**.

## Potenziamenti Facoltativi: Termoelettrico ed Energizzazione

Entrambe le missioni energetiche facoltative si aprono subito dopo **Accumula energia**:

- **Avvia un generatore termico (facoltativa):** Crea **1x <ItemLink id="powah:thermo_generator_basic" />** (potenziando un Generatore Termico iniziale con Piastre Termoelettriche, Pasta Dielettrica, ferro e Condensatori Base). Posizionalo sopra lava, magma o blocchi di cristallo ardente e riempilo d'acqua per ottenere FE continuo (premia con **2x <ItemLink id="powah:crystal_niotic" />** + **165 XP**).
- **Costruisci una sfera energizzante Powah (facoltativa):** Crea **1x <ItemLink id="powah:energizing_orb" />** con vetro, 1 Involucro Dielettrico e 3 Aste Dielettriche orizzontali, poi punta verso di essa delle **<ItemLink id="powah:energizing_rod_basic" />** alimentate per produrre <ItemLink id="powah:steel_energized" />, <ItemLink id="powah:crystal_blazing" />, <ItemLink id="powah:crystal_niotic" /> e <ItemLink id="powah:crystal_spirited" /> (premia con **8x <ItemLink id="powah:energy_cable_basic" />** + **170 XP**).
- **Produzione futura:** Quando avrai più risorse, valuta anche <ItemLink id="powah:magmator_basic" /> (lava) e <ItemLink id="powah:reactor_basic" /> (uraninite avvicinandoti all'Età 10), oltre a <ItemLink id="powah:player_transmitter_basic" /> per ricaricare gli oggetti direttamente nell'inventario.

## Ramo facoltativo Create Power (1/3–3/3)

Collega le linee cinetiche di Create alla rete elettrica FE e viceversa:

1. **Avvolgi una Bobina Generatrice (1/3):** Forgia una <ItemLink id="create_new_age:generator_coil" /> (ricompensa: **2×** Spazzole al Carbonio).
2. **Installa un Motore Elettrico Base (2/3):** Costruisci un <ItemLink id="create_new_age:basic_motor" /> per trasformare la FE in rotazione SU (ricompensa: **4×** Connettori Elettrici).
3. **Avvia un Alternatore (3/3):** Assembla un <ItemLink id="createaddition:alternator" /> per produrre FE dalla rotazione di Create (ricompensa: **2×** Condensatori).
