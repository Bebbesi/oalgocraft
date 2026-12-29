---
navigation:
  title: 4b. HNN e Arsenale Tattico
  parent: index.md
  position: 45
  icon: hostilenetworks:sim_chamber
item_ids:
  - hostilenetworks:deep_learner
  - hostilenetworks:blank_data_model
  - hostilenetworks:data_model
  - hostilenetworks:prediction_matrix
  - hostilenetworks:sim_chamber
  - hostilenetworks:loot_fabricator
  - hostilenetworks:fab_directive
  - hostilenetworks:overworld_prediction
  - hostilenetworks:nether_prediction
  - hostilenetworks:twilight_prediction
  - lrtactical:melee
  - lrtactical:throwable
  - lrtactical:flash_shield
  - lrtactical:detonator
  - lrtactical:consumable
  - tacz_tactical_breaching:flashbang_grenade
  - tacz_tactical_breaching:frag_grenade
  - tacz_tactical_breaching:gas_mask
  - tacz_tactical_breaching:basic_filter
  - tacz_tactical_breaching:military_filter
  - tacz_tactical_breaching:advanced_nbc_filter
  - tacz_tactical_breaching:handcuffs
  - tacz_tactical_breaching:handcuff_key
---

# 4b. Hostile Neural Networks e Arsenale Tattico

Accanto alle officine elettriche, l'**Età 9** sblocca la produzione digitale di bottini senza lag con **Hostile Neural Networks (HNN)** e un aggiornamento tattico completo per **TaCZ**.

## Hostile Neural Networks (HNN) — Simulazione Mob Senza Lag

Sostituisci le rumorose mob farm con simulazioni neurali alimentate a energia FE:

1. **Addestra un Modello Dati:** crea un **<ItemLink id="hostilenetworks:blank_data_model" />** e fai clic destro sul mob bersaglio per imprimere un **<ItemLink id="hostilenetworks:data_model" />**. Inseriscilo in un **<ItemLink id="hostilenetworks:deep_learner" />** (nella hotbar o nello slot Curios) e sconfiggi quel mob fino a raggiungere almeno il grado **Base**.
2. **Avvia le Simulazioni:** inserisci il Modello addestrato insieme alle **<ItemLink id="hostilenetworks:prediction_matrix" />** in una **<ItemLink id="hostilenetworks:sim_chamber" />** alimentata. Ogni ciclo fa crescere il modello (Base → Avanzato → Superiore → Autocosciente!) generando predizioni specifiche del mob e predizioni generalizzate (**<ItemLink id="hostilenetworks:overworld_prediction" />**, **<ItemLink id="hostilenetworks:nether_prediction" />** e **<ItemLink id="hostilenetworks:twilight_prediction" />**).
3. **Fabbrica i Drop Esatti:** convoglia le predizioni in un **<ItemLink id="hostilenetworks:loot_fabricator" />** (e copia rapidamente la selezione su più macchine con una **<ItemLink id="hostilenetworks:fab_directive" />**) per stampare su richiesta Verghe di Blaze, Teschi di Wither Skeleton, Perle di Ender o Lacrime di Ghast!

<ItemGrid>
  <ItemIcon id="hostilenetworks:deep_learner" />
  <ItemIcon id="hostilenetworks:blank_data_model" />
  <ItemIcon id="hostilenetworks:prediction_matrix" />
  <ItemIcon id="hostilenetworks:sim_chamber" />
  <ItemIcon id="hostilenetworks:loot_fabricator" />
  <ItemIcon id="hostilenetworks:fab_directive" />
</ItemGrid>

> **Sblocchi HNN nelle Età Successive:** le **Predizioni Ender Generalizzate** si sbloccano nell'**Età 10** insieme all'End, mentre il **Data Center** multiblocco ad alta densità arriva con le Schegge dell'Eco nell'**Età 11**.

## Arsenale Tattico — Espansioni e Comodità per TaCZ

Le armi da fuoco **TaCZ** dell'Età 8 ricevono cinque estensioni tattiche e di comodità nell'**Età 9**:

- **LesRaisins Tactical Equipments:** equipaggia armi ravvicinate **<ItemLink id="lrtactical:melee" />**, granate e dispositivi **<ItemLink id="lrtactical:throwable" />**, uno scudo balistico **<ItemLink id="lrtactical:flash_shield" />**, un **<ItemLink id="lrtactical:detonator" />** remoto e **<ItemLink id="lrtactical:consumable" />** da campo.
- **TaCZ Tactical Breaching:** aggiunge brecce balistiche sui blocchi e bossoli realistici insieme a **<ItemLink id="tacz_tactical_breaching:flashbang_grenade" />**, **<ItemLink id="tacz_tactical_breaching:frag_grenade" />**, **<ItemLink id="tacz_tactical_breaching:handcuffs" />** (+ **<ItemLink id="tacz_tactical_breaching:handcuff_key" />**) e una **<ItemLink id="tacz_tactical_breaching:gas_mask" />** compatibile con filtri **<ItemLink id="tacz_tactical_breaching:basic_filter" />**, **<ItemLink id="tacz_tactical_breaching:military_filter" />** e **<ItemLink id="tacz_tactical_breaching:advanced_nbc_filter" />**.
- **Curios for Ammo Box:** aggiunge uno slot **Curios** dedicato alle Scatole di Munizioni TaCZ, così le riserve alimentano automaticamente le armi senza occupare l'inventario!
- **TACZ-addon e TaCZ Tweaks:** **TACZ-addon** aggiunge il tasto di cambio arma rapido, la paginazione con filtri nel Banco d'Armaiolo, tooltip dettagliati per gli accessori e la raccolta rapida munizioni con **Maiusc+clic destro** (compatibile con Sophisticated Backpacks), mentre **TaCZ Tweaks** rifinisce balistica e compatibilità delle posture in tutto il modpack.

<ItemGrid>
  <ItemIcon id="lrtactical:flash_shield" />
  <ItemIcon id="lrtactical:detonator" />
  <ItemIcon id="tacz_tactical_breaching:flashbang_grenade" />
  <ItemIcon id="tacz_tactical_breaching:frag_grenade" />
  <ItemIcon id="tacz_tactical_breaching:gas_mask" />
  <ItemIcon id="tacz_tactical_breaching:advanced_nbc_filter" />
</ItemGrid>
