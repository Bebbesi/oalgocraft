---
navigation:
  title: 4b. Programma Sfera di Dyson
  parent: index.md
  position: 45
  icon: dysoncubeproject:em_railejector_controller
item_ids:
  - dysoncubeproject:multiblock_structure
  - dysoncubeproject:em_railejector_controller
  - dysoncubeproject:ray_receiver_controller
  - dysoncubeproject:solar_sail
  - dysoncubeproject:solar_sail_package
  - dysoncubeproject:beam
  - dysoncubeproject:beam_package
  - ccdysoncube:dyson_data_connector
---

# 4b. Dyson Cube Project e Telemetria ComputerCraft

Perché affidarsi a generatori terrestri quando puoi raccogliere l'energia della stella stessa? L'**Età 12** sblocca **Dyson Cube Project** e il ponte **CC: Dyson Cube Program** per costruire uno Sciame di Dyson orbitale e convogliare energia cosmica illimitata alla tua base!

## Costruire lo Sciame di Dyson

1. **Assembla un Eiettore EM:** costruisci un **<ItemLink id="dysoncubeproject:em_railejector_controller" />** con i blocchi **<ItemLink id="dysoncubeproject:multiblock_structure" />** in uno spazio aperto con cielo libero e collegalo alla rete FE.
2. **Lancia Vele Solari e Travi:** automatizza la produzione di **<ItemLink id="dysoncubeproject:solar_sail" />** (o **<ItemLink id="dysoncubeproject:solar_sail_package" />**) e **<ItemLink id="dysoncubeproject:beam" />** (**<ItemLink id="dysoncubeproject:beam_package" />**) con la tua rete AE2 e inviale all'Eiettore EM per lanciarle in orbita solare!
3. **Raccogli Energia col Ricevitore di Raggi:** erigi un multiblocco **<ItemLink id="dysoncubeproject:ray_receiver_controller" />** rivolto al cielo per convertire il fascio stellare in enormi quantità di FE — zero combustibile e zero radiazioni!

<ItemGrid>
  <ItemIcon id="dysoncubeproject:multiblock_structure" />
  <ItemIcon id="dysoncubeproject:em_railejector_controller" />
  <ItemIcon id="dysoncubeproject:solar_sail" />
  <ItemIcon id="dysoncubeproject:beam" />
  <ItemIcon id="dysoncubeproject:ray_receiver_controller" />
  <ItemIcon id="ccdysoncube:dyson_data_connector" />
</ItemGrid>

## CC: Dyson Cube Program — Telemetria Lua e Controllo Lanci

Posiziona un **<ItemLink id="ccdysoncube:dyson_data_connector" />** accanto a un computer **CC:Tweaked** (o collegalo tramite Modem Cablato) per esporre in Lua i dati in tempo reale della Sfera di Dyson:

- Visualizza conteggio delle vele in orbita, potenza stellare prodotta e assorbimento dei ricevitori su grandi **Monitor ComputerCraft**.
- Sospendi automaticamente l'invio di vele all'Eiettore EM quando lo Sciame raggiunge la potenza desiderata, risparmiando risorse e CPU AE2!
