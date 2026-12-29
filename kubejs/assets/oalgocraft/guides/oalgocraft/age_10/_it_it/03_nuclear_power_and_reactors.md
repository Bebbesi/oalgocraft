---
navigation:
  title: 3. Reattori e Sicurezza Nucleare
  parent: index.md
  position: 30
  icon: mekanismgenerators:fission_reactor_port
item_ids:
  - mekanismgenerators:fission_reactor_port
  - mekanismgenerators:fission_reactor_casing
  - mekanismgenerators:turbine_casing
  - mekanism:hazmat_mask
  - mekanism:hazmat_gown
  - mekanism:hazmat_pants
  - mekanism:hazmat_boots
  - mekanism:radioactive_waste_barrel
  - bigreactors:basic_reactorcontroller
  - createnuclear:reactor_controller
  - mekapumps:basic_electric_pump
  - mekapumps:advanced_electric_pump
  - mekapumps:elite_electric_pump
  - mekapumps:ultimate_electric_pump
  - mekanism_water_provider:water_provider
  - atmosphericwatergenerator:atmospheric_water_generator
  - atmosphericwatergenerator:air_filter
  - atmosphericwatergenerator:water_filter
  - lava_generator:lava_generator_block
  - er2create:basic_reactordisplaysource
  - er2create:reinforced_reactordisplaysource
  - er2create:basic_turbinedisplaysource
  - er2create:reinforced_turbinedisplaysource
  - er2create:energizerdisplaysource
  - remotedesk:desk
  - remotedesk:keyboard
  - remotedesk:antenna_off
  - remotedesk:usb_configurator
  - remotedesk:tablet_off
  - remotedesk:dimmer_redstone_lamp_off_15
---

# 3. Reattori e Sicurezza Nucleare

## Tappa Facoltativa — Costruisci una porta del reattore a fissione

Si sblocca dopo **Stampa circuiti di controllo** e **Crea 2 involucri d'acciaio**. Combina 4 lingotti di piombo e 1 Involucro d'Acciaio per i rivestimenti a fissione, poi circonda 1 Circuito d'Elite con 4 rivestimenti per forgiare **<ItemLink id="mekanismgenerators:fission_reactor_port" />** (fornisce 2 porte; premia con **2x <ItemLink id="minecraft:ender_eye" />** + **185 XP**). Costruisci sempre i reattori **lontano dal magazzino principale** (o in un bunker separato).

<ItemGrid>
  <ItemIcon id="mekanismgenerators:fission_reactor_casing" />
  <ItemIcon id="mekanismgenerators:fission_reactor_port" />
  <ItemIcon id="mekanismgenerators:fission_fuel_assembly" />
  <ItemIcon id="mekanismgenerators:control_rod_assembly" />
  <ItemIcon id="mekanismgenerators:turbine_casing" />
  <ItemIcon id="mekanismgenerators:turbine_rotor" />
  <ItemIcon id="mekanism:radioactive_waste_barrel" />
</ItemGrid>

### Regole Fondamentali di Sicurezza

- **Indossa la tuta anti-radiazioni completa** quando maneggi gas o scorie: <ItemLink id="mekanism:hazmat_mask" />, <ItemLink id="mekanism:hazmat_gown" />, <ItemLink id="mekanism:hazmat_pants" /> e <ItemLink id="mekanism:hazmat_boots" />.
- *(Facoltativa)* **Assembla un Contatore Geiger:** Crea un <ItemLink id="mekanism:geiger_counter" /> (ricompensa: una Maschera Anti-Radiazioni) per controllare le radiazioni prima di aprire i tubi pressurizzati.
- **Non rompere mai tubi pieni di scorie radioattive!** Convogliale tramite <ItemLink id="mekanism:basic_pressurized_tube" /> nei <ItemLink id="mekanism:radioactive_waste_barrel" /> per il decadimento sicuro o riprocessale in <ItemLink id="mekanism:pellet_plutonium" /> e <ItemLink id="mekanism:pellet_polonium" />.
- **Prima il raffreddamento:** abbina il reattore a una **Turbina Industriale** (<ItemLink id="mekanismgenerators:turbine_casing" /> + <ItemLink id="mekanismgenerators:turbine_rotor" />) e pompe idriche ridondanti per convertire il vapore in enormi quantità di FE e recuperare acqua.
- **Arresto d'emergenza:** collega sempre sensori di pietrarossa per spegnere il nocciolo se il danno supera l'**1%** o scende il refrigerante.

## Altri Reattori Disponibili nell'Età 10

- **Extreme Reactors — Costruisci un Controller Reattore Base *(facoltativa)*:** zero rischi di esplosione! Costruisci un reattore base con <ItemLink id="bigreactors:basic_reactorcasing" />, <ItemLink id="bigreactors:basic_reactorcontroller" />, <ItemLink id="bigreactors:basic_reactorfuelrod" />, <ItemLink id="bigreactors:basic_reactorcontrolrod" /> e <ItemLink id="bigreactors:basic_reactorpowertapfe_active" /> alimentato a <ItemLink id="bigreactors:yellorium_ingot" /> (produce <ItemLink id="bigreactors:cyanite_ingot" />).
- **Create Nuclear — Prepara Involucri Nucleari Create *(facoltativa)*:** fonde ingegneria cinetica e fissione con <ItemLink id="createnuclear:reactor_casing" /> (ricompensa: **4×** Yellowcake), <ItemLink id="createnuclear:reactor_controller" /> e <ItemLink id="createnuclear:uranium_rod" />.
- **Create: Atomic *(facoltativa)*:** costruisci reattori a turbina cinetica con **<ItemLink id="createatomic:reactor_casing" />** e barre **<ItemLink id="createatomic:refined_uranium_rod" />** — indossa sempre protezioni come il **<ItemLink id="createatomic:hazmat_helmet" />** vicino al nocciolo.
- **Alternative pulite:** prima della fissione puoi generare moltissima energia col <ItemLink id="mekanismgenerators:gas_burning_generator" /> (a etilene), e puntare più avanti al <ItemLink id="mekanismgenerators:fusion_reactor_controller" />.

## Refrigerazione Reattori, Energia Termica e Sale Controllo

Mantieni sempre raffreddati e monitorati i noccioli a fissione della tua base:

- **MekaPumps:** sostituisci decine di pompe lente con pompe elettriche ad alta portata — **<ItemLink id="mekapumps:basic_electric_pump" />**, **<ItemLink id="mekapumps:advanced_electric_pump" />**, **<ItemLink id="mekapumps:elite_electric_pump" />** e **<ItemLink id="mekapumps:ultimate_electric_pump" />** — pensate per alimentare i reattori a fissione Mekanism.
- **Mekanism Water Provider:** inserisci due secchi uguali di acqua o lava ai lati del **<ItemLink id="mekanism_water_provider:water_provider" />** per generare fluido infinito senza consumare i secchi!
- **Atmospheric Water Generator:** condensa acqua pulita direttamente dall'aria con l'**<ItemLink id="atmosphericwatergenerator:atmospheric_water_generator" />** dotato di **<ItemLink id="atmosphericwatergenerator:air_filter" />** e **<ItemLink id="atmosphericwatergenerator:water_filter" />**, ideale per bunker sigillati o dimensioni aride.
- **Lava Generator:** trasforma riserve continue di lava in energia FE compatta con il **<ItemLink id="lava_generator:lava_generator_block" />** di grado Mekanism.
- **Extreme Reactors 2 - Create Compat *(Telemetria Cross-Mod)*:** collega **<ItemLink id="er2create:basic_reactordisplaysource" />**, **<ItemLink id="er2create:reinforced_reactordisplaysource" />**, **<ItemLink id="er2create:basic_turbinedisplaysource" />**, **<ItemLink id="er2create:reinforced_turbinedisplaysource" />** o **<ItemLink id="er2create:energizerdisplaysource" />** per leggere carburante, vapore, giri turbina ed energia FE sui pannelli Display Board di Create!
- **Redstone Remote Desk:** realizza console wireless d'emergenza e quadri comando per la fabbrica con **<ItemLink id="remotedesk:desk" />**, **<ItemLink id="remotedesk:keyboard" />**, **<ItemLink id="remotedesk:antenna_off" />**, **<ItemLink id="remotedesk:usb_configurator" />**, **<ItemLink id="remotedesk:tablet_off" />** portatile e indicatori **<ItemLink id="remotedesk:dimmer_redstone_lamp_off_15" />**.

<ItemGrid>
  <ItemIcon id="mekapumps:ultimate_electric_pump" />
  <ItemIcon id="mekanism_water_provider:water_provider" />
  <ItemIcon id="atmosphericwatergenerator:atmospheric_water_generator" />
  <ItemIcon id="lava_generator:lava_generator_block" />
  <ItemIcon id="er2create:reinforced_reactordisplaysource" />
  <ItemIcon id="remotedesk:desk" />
  <ItemIcon id="remotedesk:antenna_off" />
</ItemGrid>

## Propulsione ad Alta Spinta per Aeronavi e Jet *(Facoltativa)*

- **Create Aeronautics: Mekanism Compatibility *(Ponte Cross-Mod)*:** monta macchinari, condotti, cisterne chimiche e teletrasporti Mekanism pienamente funzionanti direttamente a bordo dei dirigibili fisici di **Create: Aeronautics**!

- **Create: Simulated Thrusters:** monta un **<ItemLink id="create_simulated_thrusters:blaze_thruster" />** sui velivoli fisici pesanti per la spinta principale e regola l'assetto con i **<ItemLink id="create_simulated_thrusters:redstone_thruster" />**.
- **More Propulsion:** assembla turbine a reazione multistadio partendo da un **<ItemLink id="morepropulsion:compressor" />** e aggiungi un **<ItemLink id="morepropulsion:afterburner" />** per scatti supersonici!
