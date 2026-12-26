# Catalogo Completo Mod Portate — OalgoCraft MC 26.4 Vulkan (Collaboratore 1)

> **Target tecnico:** Minecraft `26.4` · NeoForge `26.4.0.32-beta` · Java `25` (`--release 25`, bytecode major `<= 69`) · Renderer **Vulkan nativo** (`RenderPearl`, `0` chiamate OpenGL/GLFW/`GlStateManager`)
> **Allineamento repo:** `https://github.com/Bebbesi/oalgocraft` (branch PR batch `port/collaborator-1-batch-26-4`, **non mergiata**)
> **Verifica eseguita:** Dual-GPU (`asus-rog` RTX 5080 + `nerv` RTX 3070), `oalgo_qa_probe` v2 (`188` namespace), **Profile A-FULL** (`766` mod) + **Profile B2-FULL** (`VS2-Suite` + `Sable v8` + `178/178` senza `ScalableLux`, `0` conflitti mixin VS2/Sable) + **Co-op LAN 2-PC reale** (`130s`, `0` crash/kick).

## Riepilogo Numerico

| Categoria | Quantità |
|---|---:|
| **Mod certificate e shippabili (`out/jars/`)** | **178** |
| — Create Aeronautics / Sable: Core & Librerie Tier 0/1 | 9 |
| — Create Aeronautics / Sable: Addon, Propulsione, Fisica & Compatibilità | 39 |
| — Create: Automazione, Logistica, Energia, Treni, Decorazione & Compat | 84 |
| — Applied Energistics 2 (AE2) & Storage Tech | 17 |
| — Chimica, Tech, Mekanism, Industrial Foregoing, Quarry & Veicoli | 28 |
| — Compatibilità Pack OalgoCraft MC 26.4 | 1 |
| **Mod compilata ma trattenuta (`held-out`)** | **1** (`deployer`) |
| **Mod in appendice quarantena (`out/appendix/`)** | **1** (`pipezlagfix`) |
| **Voci Active v2 non incluse / sostituite / deferred** | **4** |
| **Rimozioni / Appendice A3 storiche** | **4** |

### Metriche Chiave di Certificazione

- **Atlante texture:** `16384x16384x2 (mip=2, dual-GPU RTX 5080 + RTX 3070)` (`missing_textures_ported = 0`, `missing_models_ported = 0`)
- **Lingua e UI:** `14242 / 14242 (0 missing)`, `174 / 174 registered (0 missing; 1 probe-null portableStockTicker)`, `8222 / 8222 (0 fail, 0 missing)`, `8222 / 8222 (0 fail)`
- **Server & Ricette:** `5407 pass / 0 fail`, `8222 pass / 0 fail`, `9391 pass / 0 fail (empty_ingredients=0)`, `5098 present / 0 fail`, `203 pass / 0 fail`
- **Performance (200 tick su NERV):** `min=9.55ms avg=13.82ms p95=25.46ms max=42.40ms exceptions=0`
- **Co-op LAN 2-PC:** `PASS (130s live, Sable UDP routed, 0 kicks, 0 crashes)` (`nerv (192.168.1.9:25575)` ↔ `asus-rog (RTX 5080, 192.168.1.15)`)

## Sezione 1 — Create Aeronautics / Sable: Core & Librerie Tier 0/1 (9)

| # | Mod | `modId` | JAR `26.4` | Cos'è e cosa fa |
|---:|---|---|---|---|
| 1 | **Azimuth API** | `azimuth` | `azimuth-1.4.10-mc26.4.jar` | Libreria di supporto per gli addon di Create (gruppo Aztech) che espone helper condivisi per blocchi, meccaniche cinetiche, rendering e configurazioni. |
| 2 | **Create Aeronautics (Bundle)** | `aeronautics_bundled` *(JiJ: `aeronautics`, `offroad`, `simulated`)* | `create-aeronautics-bundled-26.4-1.3.2.jar` | Espande Create con contraption fisiche complete per costruire dirigibili, aerei, navi e veicoli terrestri. Il JAR bundle include i tre moduli interni `aeronautics`, `simulated` e `offroad`. |
| 3 | **Create Aeronautics: Dyeable Components** | `aeronautics_dyeable_components` | `aeronautics_dyeable_components-1.0.4+mc26.4.jar` | Aggiunge varianti colorabili dei componenti di Create Aeronautics (come blocchi di Levitite in tutti i 16 colori) per personalizzare dirigibili e veicoli. |
| 4 | **Create Big Cannons** | `createbigcannons` | `createbigcannons-5.11.7-mc26.4.jar` | Aggiunge artiglieria pesante e cannoni modulari a Create: culatte, canne, cariche propellenti, proiettili personalizzabili e sistemi di caricamento/sparo balistico. |
| 5 | **Create: Linear Bearing** | `linearbearing` | `linearbearing-1.3.5-mc26.4.jar` | Introduce cuscinetti lineari e blocchi per movimenti traslazionali guidati su sub-level fisici di Create Aeronautics e Sable. |
| 6 | **Formic API** | `formicapi` | `formicapi-2.5.1-mc26.4.jar` | Libreria core e API condivisa usata dagli addon del team Engineer Colony (es. Create: CROWNS) per blocchi, energia e strutture industriali. |
| 7 | **Linear Bearings Fix** | `linearbearingsfix` | `linearbearingsfix-1.0.3-mc26.4.jar` | Patch di compatibilità dedicata per Linear Bearing che elimina il crash sul server dedicato rimuovendo listener lato client dal costruttore. |
| 8 | **Sable** | `sable` *(JiJ: `sablecompanion`, `veil`)* | `sable-neoforge-26.4-2.0.7.jar` | Motore fisico a sub-level interattivi per Minecraft 26.4 Vulkan: trasforma strutture di blocchi in oggetti fisici rigidi mobili con collisioni reali, massa e inerzia. Include i moduli integrati `sablecompanion`, `sable_rapier` e `veil` (adattato senza OpenGL). |
| 9 | **Strut Your Stuff (Struts)** | `struts` | `struts-1.3.1-mc26.4.jar` | Libreria estratta per NeoForge che fornisce puntoni, travi reticolari e collegamenti strutturali inclinati compatibili con gli addon di Create. |

## Sezione 2 — Create Aeronautics / Sable: Addon, Propulsione, Fisica & Compatibilità (39)

| # | Mod | `modId` | JAR `26.4` | Cos'è e cosa fa |
|---:|---|---|---|---|
| 1 | **Aeronautics Joystick** | `aeronautics_joystick` | `aeronautics_joystick-1.0.0.jar` | Addon di controllo che introduce un joystick/cloche dedicato per pilotare in modo più preciso e immersivo i veicoli di Create Aeronautics. |
| 2 | **Aeronautics: Simulated Copycats** | `sim_copycats` | `sim_copycats-1.3.2.jar` | Fornisce blocchi Copycat con supporto nativo alle proprietà fisiche di Simulated e Create Aeronautics. |
| 3 | **Climbable Ropes for Create Aeronautics** | `climbable_ropes` | `climbable_ropes-2.2.3.jar` | Rende scalabili a mani nude le corde sospese e i plunger rope di Create Aeronautics, includendo anche una modalità teleferica (zipline) usando la chiave inglese. |
| 4 | **Copycats+ Aeronautics Weight** | `aerocopycats` | `aerocopycats-1.1.0-mc26.4.jar` | Assegna masse e proprietà fisiche corrette in Sable/Create Aeronautics a tutti i blocchi personalizzabili di Create: Copycats+. |
| 5 | **Create Aero + Connected FluidVessel Compat** | `aeroconnectedfluidvessel` | `aeroconnectedfluidvessel-1.0.0.jar` | Ponte di compatibilità tra le prese di vapore di Create Aeronautics e i serbatoi multiblocco Fluid Vessel di Create: Connected. |
| 6 | **Create Aeronautics Physics Gantry** | `createaerophysicsgantry` | `createaerophysicsgantry-1.2.1.jar` | Aggiunge un gantry (carro ponte) fisico compatibile con Create Aeronautics per movimentare carichi e sottostrutture lungo guide su velivoli o hangar. |
| 7 | **Create Aeronautics Structures** | `cr_aero_structures` | `cr_aero_structures-1.1.0-Beta-3.1.jar` | Aggiunge strutture generate naturalmente nel mondo ispirate a Create e Create Aeronautics (hangar, basi volanti, officine e relitti). |
| 8 | **Create Aeronautics x Curios Compat** | `aeronautics_curios_compat` | `aeronautics_curios_compat-2.4.jar` | Integra Curios API con Create Aeronautics consentendo di equipaggiare gli Aviator Goggles negli slot Curios con rendering dedicato e usare il Linked Typewriter da remoto. |
| 9 | **Create Aeronautics: Automated Logistics** | `create_aeronautics_automated_logistics` | `create_aeronautics_automated_logistics-26.4-0.7.0.jar` | Permette di automatizzare i dirigibili cargo: rotte registrate, viaggi in chunk non caricati, code di attracco, trasferimento merci e pianificazione oraria. |
| 10 | **Create Aeronautics: Encased Fluid Pipes** | `aeroencasedpipe` | `aeroencasedpipe-1.0.8.jar` | Aggiunge tubi dei fluidi rivestiti con involucro di tela aeronautica (envelope) per integrare le tubazioni nei palloni e negli scafi dei dirigibili. |
| 11 | **Create Aeronautics: Mekanism Compatibility** | `create_mekanism_compat` | `create_mekanism_compat-0.1.21.jar` | Garantisce il corretto funzionamento di macchine, cavi/trasmettitori, serbatoi, teletrasportatori e suoni di Mekanism quando montati su veicoli Sable mobili. |
| 12 | **Create Aeronautics: Mekanism Weight** | `camw` | `camw-1.0.1-mc26.4.jar` | Definisce pesi fisici bilanciati (kg) per i blocchi e i macchinari di Mekanism e Mekanism Generators quando montati su strutture Sable/Aeronautics. |
| 13 | **Create Aeronautics: Rechiseled Compat** | `aeronautics_rechiseled` | `aeronautics_rechiseled-1.2.2-mc26.4.jar` | Assegna valori di peso fisico realistici in Create Aeronautics/Sable ai blocchi decorativi introdotti da Rechiseled. |
| 14 | **Create Aeronautics: Throwable Rope Connector** | `create_aeronautics_throwable_rope_connector` | `create_aeronautics_throwable_rope_connector-26.4-0.5.1.jar` | Consente di lanciare a mano o sparare tramite lanciacorde montato i connettori di fune per facilitare l'ormeggio rapido dei dirigibili. |
| 15 | **Create Aeronautics: Toolgun** | `create_aeronautics_toolgun` | `create_aeronautics_toolgun-26.4-0.3.9.jar` | Multitool avanzato per Create Aeronautics dedicato a blueprint, spostamento, saldatura/magneti, regolazione e impacchettamento rapido dei veicoli fisici. |
| 16 | **Create Aeronautics: Transmission & Linkage** | `aeronautics_utility_objects` | `aeronautics_utility_objects-26.4-0.2.9.jar` | Aggiunge giunti cardanici (universal joints), collegamenti idraulici e convertitori cinetici per trasmettere rotazione e movimento tra strutture fisiche Aeronautics collegate. |
| 17 | **Create Big Cannons: Going Ballistic** | `cbc_going_ballistic` | `cbc_going_ballistic-0.3.4-mc26.4.jar` | Estende la balistica di Create Big Cannons aggiungendo calcoli avanzati di traiettoria, rinculo fisico su strutture Sable, carichi di fluidi e integrazione radar. |
| 18 | **Create Propulsion: Simulated** | `createpropulsion` | `createpropulsion-2.1-mc26.4.jar` | Sistema avanzato di propulsione e carburanti per Create con pieno supporto alle strutture fisiche mobili di Sable/Simulated. |
| 19 | **Create Simulated Thrusters** | `create_simulated_thrusters` | `create_simulated_thrusters-26.4-1.0.1.jar` | Introduce propulsori a redstone e a fiamma di blaze per dare spinta direzionale alle contraption fisiche di Create Aeronautics. |
| 20 | **Create: Aeroworks** | `aeroworks` | `aeroworks-26.4-1.5.0.jar` | Raccolta di blocchi, meccanismi e utilità aeronautiche per espandere la costruzione e il controllo delle contraption volanti di Create Aeronautics. |
| 21 | **Create: Ballast** | `ballastmod` | `ballastmod-26.4-0.1.1.jar` | Introduce blocchi zavorra regolabili per bilanciare facilmente il baricentro e la spinta di galleggiamento delle navi e dei dirigibili Aeronautics. |
| 22 | **Create: Flight Control** | `create_flight_control` | `create_flight_control-0.8.4-beta-mc26.4.jar` | Fornisce blocchi di controllo volo, computer di bordo, uscite redstone configurabili e un'API opzionale per ComputerCraft dedicata ai sub-level Sable. |
| 23 | **Create: Radars** | `create_radar` | `create_radar-5.1.3-mc26.4.jar` | Sistema completo di sorveglianza, rilevamento bersagli e controllo automatico delle torrette/cannoni di Create Big Cannons tramite radar e monitor. |
| 24 | **Create: Simulated Additions** | `create_simulated_additions` | `create_simulated_additions-0.2.3.jar` | Aggiunge motori aggiuntivi e calcolatori/computatori a redstone pensati per interfacciare Create con la fisica di Simulated. |
| 25 | **Create: Steel Armor Blocks** | `s_a_b` | `s_a_b-1.4.3-mc26.4.jar` | Aggiunge blocchi corazzati in acciaio, piastre doppie e varianti mimetiche (foresta, deserto, mesa, colori) resistenti ai colpi dei cannoni di Create Big Cannons. |
| 26 | **Create: Turbines** | `turbines` | `turbines-neoforge-26.4-1.3.233.jar` | Introduce turbine azionate a vapore progettate per generare energia cinetica e propulsione compatibile con Create e Create Aeronautics. |
| 27 | **Dyeable Components Compat** | `dyeable_components_compat` | `dyeable_components_compat-1.0.0-mc26.4.jar` | Aggiunge ricette di colorazione di Create: Dragons Plus per tingere i componenti aeronautici di Create Aeronautics: Dyeable Components. |
| 28 | **Dyeable Ropes for Create Aeronautics** | `dyeable_ropes` | `dyeable_ropes-1.2.4.jar` | Aggiunge varianti colorate con tutti i coloranti per le funi di collegamento di Create Aeronautics. |
| 29 | **Gravestone Sable Compat** | `gravestone_sable_compat` | `gravestone_sable_compat-1.0.0-mc26.4.jar` | Assicura che le lapidi della mod Gravestone vengano posizionate correttamente sul sub-level Sable (es. ponte di un dirigibile) se il giocatore muore a bordo. |
| 30 | **Ironsable** | `ironsable` | `ironsable-neoforge-26.4-1.3.2.jar` | Integra la magia di Iron's Spells 'n Spellbooks con la fisica di Sable: gli incantesimi possono spingere, sollevare, far ruotare, bloccare e incollare navi e dirigibili assemblati. |
| 31 | **Jade Sable Compat** | `sablejade` | `sablejade-1.3.0.jar` | Ripara il puntamento del tooltip HUD Jade sui sub-level di Sable e mostra direttamente a schermo i dati fisici dei blocchi di Simulated. |
| 32 | **KubeJSable** | `kubejsable` | `kubejsable-1.1.0.jar` | Espone binding ed eventi di Sable dentro KubeJS per creare script di pack, ricette e logiche personalizzate sulle strutture fisiche. |
| 33 | **More Propulsion** | `morepropulsion` | `morepropulsion-neoforge-26.4-1.8.3.jar` | Addon modulare di motori a reazione (jet engine) per Create Aeronautics, con stadi costruibili, carburanti dedicati, macchinari e scene Ponder interattive. |
| 34 | **Sable & Immersive Engineering Compat** | `sableiefix` | `sableiefix-1.0.0-mc26.4.jar` | Corregge un crash (NPE) nei pali/PostBlock di Immersive Engineering quando interagiscono con i sub-level fisici di Sable. |
| 35 | **Sable Power Loader Compat** | `sablepowerloadercompat` | `sablepowerloadercompat-1.0.1.jar` | Estende i chunk loader di Create: Power Loader ai sub-level di Sable, con modalità sempre attivo o solo quando il proprietario è online. |
| 36 | **Sable: Physics Compat** | `sablephysicscompat` | `sablephysicscompat-1.3.0-mc26.4.jar` | Mod di compatibilità che fornisce tag fisici (massa, galleggiamento, proprietà materiali) per integrare blocchi di altre mod con Sable/Aeronautics. |
| 37 | **Sable: Weighted** | `sable_weighted` | `sable_weighted-1.0-mc26.4.jar` | Definisce proprietà fisiche di peso e attrito in Sable per blocchi provenienti da numerose mod esterne del modpack. |
| 38 | **Shield Generators** | `shield_generators` | `shield_generators-1.4.0-mc26.4.jar` | Aggiunge generatori di scudi in stile Holtzmann che proiettano barriere energetiche attorno alle strutture Sable per fermare proiettili ad alta velocità. |
| 39 | **Waystones: Sable** | `waystonessable` | `waystonessable-2.0.0-SNAPSHOT.jar` | Permette di piazzare e usare correttamente le Waystones anche sopra strutture mobili e dirigibili sui sub-level di Sable. |

## Sezione 3 — Create: Automazione, Logistica, Energia, Treni, Decorazione & Compat (84)

| # | Mod | `modId` | JAR `26.4` | Cos'è e cosa fa |
|---:|---|---|---|---|
| 1 | **Applied Create** | `appliedcreate` | `appliedcreate-1.1.8-mc26.4.jar` | Ponte profondo tra Create e Applied Energistics 2: immagazzinamento di Stress Unit (SU), tunnel P2P cinetici, pattern provider compatibili e integrazioni logistiche. |
| 2 | **Create Cobblestone** | `createcobblestone` | `createcobblestone-1.5.1-mc26.4.jar` | Aggiunge un blocco generatore di cobblestone alimentato a Stress Unit (SU) per produrre pietra senza appesantire il framerate con generatori fluidi tradizionali. |
| 3 | **Create Configured** | `create_configured` *(JiJ: `conditional_mixin`)* | `create_configured-1.3.5-mc26.4.jar` | Aggiunge opzioni di configurazione extra e piccoli miglioramenti QoL per Create e diversi suoi addon (include `conditional_mixin`). |
| 4 | **Create Connected: Encased** | `create_connected_encased` | `create_connected_encased-1.2.2-mc26.4.jar` | Estende l'integrazione tra Create: Connected e Create Encased aggiungendo shear pin in vari legni, dashboard e contenitori/serbatoi orizzontali rivestiti. |
| 5 | **Create Contraption Terminals** | `createcontraptionterminals` | `createcontraptionterminals-1.4.0-mc26.4.jar` | Permette di utilizzare i terminali di Tom's Simple Storage direttamente mentre sono montati su contraption mobili e treni di Create. |
| 6 | **Create Energy Meter** | `industrial_motor_meter` | `create_energy_meter-0.1.0-mc26.4.jar` | Aggiunge un blocco contatore di energia elettrica (FE) con schermata GUI dedicata per monitorare assorbimenti e flussi dei motori industriali. |
| 7 | **Create JEI Compat** | `createjeicompat` | `createjeicompat-1.0.3-mc26.4.jar` | Migliora la visualizzazione delle ricette Sequenced Assembly di Create dentro JEI con controlli di pagina, scorrimento rapido e refresh dell'interfaccia. |
| 8 | **Create Jetpack** | `create_jetpack` *(JiJ: `flightlib`)* | `create_jetpack-5.2.1-mc26.4.jar` | Trasforma il backtank di rame/netherite in un jetpack ad aria compressa per volare sfruttando la pressione ricaricata con Create (include `flightlib`). |
| 9 | **Create Mechanical Chicken** | `create_mechanical_chicken` | `create_mechanical_chicken-1.4.2-6.0.10-mc26.4.jar` | Macchina cinetica compatta che genera uova automaticamente a partire da energia rotazionale (SU) e mangimi. |
| 10 | **Create Mechanical Companion** | `createmechanicalcompanion` | `createmechanicalcompanion-1.9-mc26.4.jar` | Introduce un lupo meccanico evocabile e potenziabile tramite moduli (difesa, armatura, balestra offensiva, cure con chiave inglese), legato alle officine degli Illager. |
| 11 | **Create More Seats** | `cms` | `cms-1.2.0-mc26.4.jar` | Introduce nuovi sedili moderni e varianti colorate compatibili con le contraption e i treni di Create. |
| 12 | **Create More: Package Couriers** | `cmpackagecouriers` | `cmpackagecouriers-2.3.1-mc26.4.jar` | Aggiunge nuove modalità di spedizione e consegna automatica per i pacchi del sistema logistico di Create 6. |
| 13 | **Create New Beginnings** | `createnewbeg` | `createnewbeg-0.1.0-mc26.4.jar` | Aggiunge ai villaggi vanilla nuove strutture e botteghe che utilizzano e mostrano in funzione i macchinari base di Create. |
| 14 | **Create O' Plenty** | `createoplenty` | `createoplenty-3.0-mc26.4.jar` | Mod di compatibilità che introduce ricette e oggetti ponte tra Create e Biomes O' Plenty. |
| 15 | **Create Oritech Compat** | `createoritechcompat` | `createoritechcompat-1.0-mc26.4.jar` | Aggiunge ricette di integrazione e compatibilità dei materiali tra Create e la mod tecnologica Oritech. |
| 16 | **Create Package** | `createpackage` | `createpackage-1.0.0-mc26.4.jar` | Permette di impacchettare le lavorazioni Sequenced Assembly di Create per automatizzarle in modo pulito tramite l'autocrafting di AE2. |
| 17 | **Create Photomovement** | `createphotomovement` | `createphotomovement-0.4.0-mc26.4.jar` | Introduce pannelli/generatori solari orizzontali e verticali in stile Create (anche in varianti colorate e avanzate) per generare energia pulita dalla luce. |
| 18 | **Create Real Water Wheel** | `create_real_water_wheel` | `create_real_water_wheel-1.2-mc26.4.jar` | Assegna alle ruote idrauliche di Create un bonus realistico di Stress Unit proporzionale al dislivello dell'acqua in caduta. |
| 19 | **Create Realism** | `realism` | `realism-0.7.1-mc26.4.jar` | Aggiunge miglioramenti di fisica/realismo alle contraption orientate, pianificazioni dei treni ed effetti sonori/meccanici per Create. |
| 20 | **Create Station Essentials** | `tracksta` | `tracksta-1.1.3-mc26.4.jar` | Aggiunge blocchi costruttivi per binari e stazioni ferroviarie, come cartelli di banchina e pannelli/muri antirumore. |
| 21 | **Create Stuff 'N Additions** | `create_sa` | `create_sa-2.1.5a-mc26.4.jar` | Grande espansione per Create con jetpack a ottone/rame, serbatoi portatili, strumenti e armature a energia/zinco/rame, esoscheletri e componenti di crafting. |
| 22 | **Create Track Map** | `createtrackmap` | `create-track-map-2.1-mc26.4.jar` | Ospita una mappa web interattiva in tempo reale delle linee ferroviarie, stazioni e treni di Create sul server (con runtime Ktor integrato). |
| 23 | **Create Train Utilities (Train Doors)** | `trainutilities` | `trainutilities-4.0.0-beta.2-mc26.4.jar` | Introduce porte scorrevoli per treni con animazioni e suoni realistici di apertura, chiusura e avviso, oltre a blocchi costruttivi ferroviari. |
| 24 | **Create Tweaked Controllers** | `create_tweaked_controllers` | `create_tweaked_controllers-1.2.7-mc26.4.jar` | Estende i Linked Controller e Lectern Controller di Create permettendo di associare le frequenze Redstone Link ai tasti e agli assi di un gamepad/controller fisico. |
| 25 | **Create: Additional Logistics** | `createadditionallogistics` | `createadditionallogistics-1.4.5-mc26.4.jar` | Potenzia la logistica di Create 6 con nuovi blocchi smistatori e il supporto alle espressioni regolari (regex) nei filtri di ricerca e spedizione. |
| 26 | **Create: AE2 Recipes** | `create_ae2recipes` | `create_ae2recipes-0.2.1-mc26.4.jar` | Aggiunge ricette di lavorazione che permettono di fabbricare componenti di Applied Energistics 2 usando i macchinari di Create. |
| 27 | **Create: Atomic** | `createatomic` | `createatomic-1.3.2-mc26.4.jar` | Introduce l'energia nucleare in stile Create: minerale di uranio, plutonio, rivestimenti reattore, generatori di calore a radioisotopi e ordigni nucleari. |
| 28 | **Create: Better Motors** | `create_better_motors` | `create_better_motors-4.1.0-mc26.4.jar` | Versioni potenziate di motori elettrici e alternatori basati su Create Crafts & Additions, con maggiore efficienza, capacità di coppia e funzioni avanzate. |
| 29 | **Create: Bits 'n' Bobs** | `bits_n_bobs` | `bits_n_bobs-26.4-2.3.5.jar` | Aggiunge numerosi blocchi decorativi, varianti meccaniche e piccoli accessori costruttivi per arricchire le macchine di Create. |
| 30 | **Create: Chocolate Fountain** | `create_chocolate_fountain` | `create_chocolate_fountain-26.4-1.1.0.jar` | Aggiunge una fontana di cioccolato decorativa e funzionale in stile Create per glassare dolciumi e arricchire cucine o fabbriche. |
| 31 | **Create: Compatible Storage** | `create_compatible_storage` | `create_compatible_storage-2.14.0-mc26.4.jar` | Rende compatibili casse, porte speciali e contenitori di altre mod come storage montabili e interattivi sopra le contraption di Create. |
| 32 | **Create: Copycat Casing** | `createcopycatcasing` | `createcopycatcasing-0.7.1-mc26.4.jar` | Consente di rivestire alberi, ingranaggi e tubi di Create con un casing Copycat personalizzabile cliccandoci sopra con qualsiasi blocco per imitarne la texture. |
| 33 | **Create: CROWNS** | `crowns` | `crowns-26.4-2.2.5.jar` | Addon nucleare per Create (basato su Formic API): uranio, barre di grafite e boro, gruppi combustibile, scambiatori di calore, compressori e gestione corium. |
| 34 | **Create: Easy Structures** | `create_easy_structures` | `create_easy_structures-0.2a-mc26.4.jar` | Genera nel mondo piccole strutture e officine realizzate con blocchi e componenti di Create. |
| 35 | **Create: Electro Energetics** | `electroenergetics` *(JiJ: `sablecompanion`)* | `electroenergetics-1.2.0-mc26.4.jar` | Sistema elettrico realistico per Create con tensione, corrente, cavi, componenti di rete e supporto opzionale ai sub-level Sable (`sablecompanion`). |
| 36 | **Create: Enchantable Machinery** | `createenchantablemachinery` | `createenchantablemachinery-3.6.0-mc26.4.jar` | Permette di incantare vari blocchi e macchinari di Create (es. efficienza, fortuna, velocità) per potenziare gli impianti. |
| 37 | **Create: Ender Gateway** | `createendergateway` | `createendergateway-1.2.0-mc26.4.jar` | Aggiunge portali End Gateway riparabili che supportano il transito diretto dei treni di Create. |
| 38 | **Create: Ender Transmission** | `createendertransmission` | `createendertransmission-2.1.1-mc26.4.jar` | Introduce blocchi di trasmissione dimensionale senza fili per trasferire energia cinetica (SU), oggetti e fluidi a lunga distanza o tra dimensioni diverse. |
| 39 | **Create: Factory Controller** | `createfactorycontroller` | `createfactorycontroller-1.3.0-mc26.4.jar` | Offre un pannello di controllo centralizzato con dashboard virtuale per gestire, monitorare e coordinare i Factory Gauge delle linee logistiche di Create. |
| 40 | **Create: Filters Anywhere** | `createfiltersanywhere` | `createfiltersanywhere-2.8.0-mc26.4.jar` | Estende l'uso degli oggetti filtro e lista di Create permettendone l'impiego in numerosi altri inventari e macchinari compatibili. |
| 41 | **Create: FluidLogistics** | `fluidlogistics` | `fluidlogistics-1.3.3-mc26.4.jar` | Estende la logistica di Create 6 alla gestione avanzata e al trasporto su rete dei fluidi, inclusi contenitori portatili e interfacce dedicate. |
| 42 | **Create: Framed** | `createframed` | `createframed-1.8.2-mc26.4.jar` | Aggiunge vetri intelaiati, porte, botole, finestre, blocchi di cartone e varianti di pacchi coordinati allo stile visivo di Create. |
| 43 | **Create: Garnished Additions** | `garnished_additions` | `garnished_additions-0.8.8-mc26.4.jar` | Espande Create: Garnished con nuovi cibi, set in legno etereo, equipaggiamento in nutium e ricette aggiuntive. |
| 44 | **Create: Gunsmithing** | `cgs` | `cgs-1.4.9-mc26.4.jar` | Introduce armi da fuoco steampunk e munizioni in stile Create costruite sull'infrastruttura di NukaTeam's Gun Lib (NTGL). |
| 45 | **Create: Integrated Farming** | `create_integrated_farming` | `create_integrated_farming-1.4.5-mc26.4.jar` | Potenzia l'automazione agricola di Create con migliori integrazioni di raccolta, semina e gestione dei prodotti delle fattorie. |
| 46 | **Create: Mechanical Botany** | `mechanical_botany` | `mechanical_botany-1.1.3-mc26.4.jar` | Aggiunge l'insolatore meccanico, il composter meccanico e fluidi di compost per coltivare e riciclare risorse vegetali usando energia rotazionale. |
| 47 | **Create: Mechanical Spawner** | `create_mechanical_spawner` | `create_mechanical_spawner-1.3.2-6.0.10-mc26.4.jar` | Introduce uno spawner meccanico alimentato a energia rotazionale e fluidi dedicati per generare mob in modo automatizzato e bilanciato. |
| 48 | **Create: Meta Logistics** | `createmetalogistics` *(JiJ: `create_factory_abstractions`)* | `createmetalogistics-0.4.7a-mc26.4.jar` | Consente di collegare e gestire reti di storage remote o offline in Create per costruire hub logistici centralizzati (include `create_factory_abstractions`). |
| 49 | **Create: Metallurgy** | `createmetallurgy` | `createmetallurgy-1.0.3-mc26.4.jar` | Espande la lavorazione dei metalli di Create con forni fusori, crogioli, stampi, leghe avanzate e automazione siderurgica. |
| 50 | **Create: Misc and Things** | `create_things_and_misc` | `create_things_and_misc-4.1.1-mc26.4.jar` | Collezione di oggetti, armi e decorazioni Create: torretta lancia-patate, lanciatori appiccicosi, Spout Gun, Blaze Balloon Cannon, buffer ferroviari, piastrelle e rune. |
| 51 | **Create: Mixed Casing** | `create_mixed_casing` | `create_mixed_casing-1.1.1-mc26.4.jar` | Aggiunge varianti di rivestimenti (casing) misti per migliorare l'estetica di ingranaggi, alberi e macchinari di Create. |
| 52 | **Create: Mobile Packages** | `create_mobile_packages` *(JiJ: `create_factory_abstractions`)* | `create_mobile_packages-0.7.8-mc26.4.jar` | Introduce droni volanti (Robo Bees) e terminali Stock Ticker portatili per ritirare e spedire pacchi dalle reti logistiche di Create (include `create_factory_abstractions`). |
| 53 | **Create: More Chocolate** | `create_chocolate` | `create_chocolate-26.4-3.6.0.jar` | Espande la produzione dolciaria di Create introducendo nuove varietà di cioccolato, ingredienti e alimenti lavorabili in linea. |
| 54 | **Create: More Girder** | `createmoregirder` | `create-more-girder-26.4-2.3.0.jar` | Amplia la famiglia delle travi (girder) di Create con nuovi materiali e strutture compatibili con la libreria Struts. |
| 55 | **Create: New Age Accumulators** | `create_new_age_accumulators` | `create_new_age_accumulators-1.7.0-mc26.4.jar` | Espande Create: New Age aggiungendo quattro livelli di accumulatori elettrici con elevata capacità FE e gestione I/O compatibile Transfer API. |
| 56 | **Create: Pantographs & Wires** | `pantographsandwires` | `pantographsandwires-0.2.3-C6-mc26.4.jar` | Introduce pantografi, mensole catenarie (anche ossidate/zincate) e linee aeree realistiche per elettrificare e decorare le ferrovie di Create. |
| 57 | **Create: Pillagers Arise** | `create_pillagers_arise` | `create_pillagers_arise-132.36-mc26.4.jar` | Genera accampamenti, fortezze e avamposti dei pillager a tema Create con generazione configurabile nel mondo. |
| 58 | **Create: Polymer** | `createpolymer` | `createpolymer-1.0.3-mc26.4.jar` | Aggiunge alberi della gomma e componenti in gomma (ispirati a Tech Reborn) nella progressione di Create come alternativa alle alghe (kelp). |
| 59 | **Create: Power Grid** | `powergrid` | `powergrid-0.6.2-mc26.4.jar` | Simulazione di reti elettriche complete per Create con generatori, trasformatori, linee aeree, luci a cordone, relè e interfacce su sub-level. |
| 60 | **Create: Prismatic Shine** | `createprism` | `createprism-1.2.2-mc26.4.jar` | Introduce casing in vetro e varianti di casing luminose/prismate per illuminare e decorare gli impianti Create. |
| 61 | **Create: Quarry** | `create_quarry` | `create_quarry-1.1.0-mc26.4.jar` | Aggiunge una cava automatizzata alimentata a energia cinetica (SU) senza GUI che scava l'area delimitata da due picchetti collegati (Quarry Stakes). |
| 62 | **Create: Ratatouille** | `ratatouille` | `ratatouille-1.4.1-mc26.4.jar` | Addon culinario e agricolo (compatibile Farmer's Delight): torri di compost e irrigazione, biogas, lavorazione cacao/uova, blocchi congelati e sformatore meccanico. |
| 63 | **Create: Redstone Link GUI** | `createredstonelinkgui` | `createredstonelinkgui-1.9.3-mc26.4.jar` | Aggiunge un'interfaccia grafica dedicata (selettore frequenze e anteprima blocchi) per configurare rapidamente i Redstone Link, inclusi quelli miniaturizzati o dei thrusters. |
| 64 | **Create: Remote Terminal** | `createterminal` | `createterminal-1.0.4-mc26.4.jar` | Introduce un terminale remoto per accedere e richiedere oggetti dal sistema Stock Keeper di Create a distanza. |
| 65 | **Create: Rustic Structures** | `create_rustic_structures` | `create_rustic_structures-1.0.1-mc26.4.jar` | Aggiunge strutture rustiche funzionali e decorative sparse nel mondo, costruite usando i blocchi di Create. |
| 66 | **Create: Security Program** | `create_security` | `create_security-2.01-mc26.4.jar` | Introduce controlli d'accesso in stile Create: tornelli/ticket gate, lettori di badge, inciditore di schede, biglietti e lente d'ispezione. |
| 67 | **Create: Solar Powered** | `createsolar` | `createsolar-1.2.2-mc26.4.jar` | Aggiunge un pannello solare compatto per produrre energia all'interno dell'ecosistema Create. |
| 68 | **Create: Solarpunk** | `solarpunk` | `solarpunk-2.2.1-mc26.4.jar` | Introduce energia solare termica in stile solarpunk: torri solari con campo di specchi inseguitori, sali fusi, batterie termiche ed elettrolizzatori. |
| 69 | **Create: Sophisticated Backpacks Compat** | `create_sophback_compat` | `create_sophback_compat-1.0-mc26.4.jar` | Aggiunge ricette di macinazione e riciclo in Create per gli upgrade di Sophisticated Backpacks. |
| 70 | **Create: Steam Powered** | `steampowered` | `steampowered-3.2.1-mc26.4.jar` | Reintroduce motori a vapore classici in bronzo, ghisa e acciaio con serbatoi pressurizzati per gas e vapore e relative lastre/lingotti. |
| 71 | **Create: Structures Arise** | `create_structures_arise` | `create_structures_arise-176.49.49-mc26.4.jar` | Aggiunge numerose strutture a tema Create (mulini, fabbriche, ponti, torri) con generazione mondiale configurabile. |
| 72 | **Create: Structures Overhaul** | `create_structures_overhaul` | `create_structures_overhaul-1.3.1-mc26.4.jar` | Espande la generazione del mondo con strutture industriali e meccaniche aggiuntive basate sui blocchi di Create. |
| 73 | **Create: The Factory Must Grow (Community Edition)** | `tfmg` | `tfmg-1.3.3a-community-mc26.4.jar` | Grande espansione industriale per Create che porta l'era dell'acciaio, dell'estrazione/raffinazione del petrolio, dei combustibili, del calcestruzzo e dell'elettricità pesante. |
| 74 | **Create: Train Lights** | `ctl` | `ctl-1.2.0-mc26.4.jar` | Aggiunge luci interne, fari anteriori e luci posteriori personalizzabili per i treni Create che si invertono automaticamente in base alla direzione di marcia. |
| 75 | **Create: Train Perspective** | `create_train_perspective` | `create_train_perspective-1.1.1-mc26.4.jar` | Aggiunge prospettive e transizioni di telecamera dedicate durante la guida dei treni di Create per migliorare visibilità e realismo. |
| 76 | **Create: Ultimate Factory** | `create_ultimate_factory` | `create_ultimate_factory-26.4-2.2.4.jar` | Aggiunge circa 30 ricette bilanciate per automatizzare materiali e risorse altrimenti non rinnovabili attraverso linee di produzione Create. |
| 77 | **Create: Vintage** | `vintage` | `vintage-1.6.5-mc26.4.jar` | Ripropone e migliora i macchinari meccanici in stile industriale classico (presse, molatrici, torni, nastri) allineati a Create 6.0.11. |
| 78 | **Creating Space** | `creatingspace` | `creatingspace-1.7.23-mc26.4.jar` | Addon spaziale per Create: permette di progettare e costruire razzi, motori, serbatoi criogenici, liquefattori d'aria e tute/bombole di ossigeno per esplorare lo spazio. |
| 79 | **Design n' Decor** | `dndecor` | `dndecor-2.2b-mc26.4.jar` | Vasta raccolta di blocchi decorativi industriali e QoL in stile Create: ingranaggi, flywheel, ventole, display board, container e lastre metalliche in molteplici colori. |
| 80 | **Extreme Reactors 2 - Create Compat** | `er2create` | `er2create-1.0.4-mc26.4.jar` | Aggiunge ricette e compatibilità per integrare i materiali e i processi di Extreme Reactors con i macchinari di Create. |
| 81 | **KubeJS Create** | `kubejs_create` | `kubejs_create-26.4-2101.3.1.jar` | Integrazione ufficiale tra KubeJS e Create per registrare, modificare o rimuovere tramite script tutte le ricette dei macchinari Create. |
| 82 | **Lever Drugster** | `analogleverdrag` | `analogleverdrag-1.8.9-mc26.4.jar` | Rielabora la leva analogica di Create (e varianti di Design n' Decor) permettendo di regolarne il segnale trascinando a scatti come una manetta di Create Aeronautics. |
| 83 | **Rechiseled: Create** | `rechiseledcreate` | `rechiseledcreate-1.1.1-mc26.4.jar` | Collega Rechiseled a Create consentendo di cesellare varianti decorative di blocchi e metalli provenienti da Create. |
| 84 | **Sophisticated Storage Create Integration** | `sophisticatedstoragecreateintegration` | `sophisticatedstoragecreateintegration-26.4-0.1.17.jar` | Permette il pieno funzionamento di casse, barili e storage controller di Sophisticated Storage direttamente sulle contraption mobili di Create. |

## Sezione 4 — Applied Energistics 2 (AE2) & Storage Tech (17)

| # | Mod | `modId` | JAR `26.4` | Cos'è e cosa fa |
|---:|---|---|---|---|
| 1 | **[TACZ] Applied Ammo Box** | `applied_ammo_box` | `applied_ammo_box-1.2.5-mc26.4.jar` | Introduce una scatola di munizioni wireless per le armi di Timeless & Classics Zero (TaCZ) che preleva automaticamente i proiettili dalla rete ME. |
| 2 | **AE2 AI Pattern Forge** | `aipatternforge` | `aipatternforge-26.4-1.3.3.jar` | Strumento di automazione che assiste e velocizza la codifica automatica dei pattern di crafting per le reti Applied Energistics 2. |
| 3 | **AE2 Draconic Fusion Autocrafter** | `ae2_draconic_fusion_autocrafter` | `ae2_draconic_fusion_autocrafter-26.4-0.1.7.jar` | Addon AE2 che consente di automatizzare il Fusion Crafting di Draconic Evolution tramite connessione diretta al nucleo. |
| 4 | **AE2 Extras** | `ae2extras` | `ae2extras-26.4-1.0.0.jar` | Introduce celle di storage ad alta capacità, mono-celle, moduli di crafting storage potenziati ed energy cell aggiuntive per reti ME. |
| 5 | **AE2 Growth Accelerator Tiers** | `ae2growthtiers` | `ae2growthtiers-26.4-2.3.0.jar` | Aggiunge quattro livelli potenziati di Growth Accelerator per AE2 dotati di indicatore energetico, modalità operative, controllo redstone e compatibilità FE. |
| 6 | **AE2 MEGA Things** | `ae2_mega_things` | `ae2_mega_things-26.4-2.0.4.jar` | Combina MEGA Cells con AE2 Things aggiungendo celle di capacità MEGA e Chemical DISK Drive per Mekanism/sostanze chimiche. |
| 7 | **AE2 QoL Recipes** | `ae2qolrecipes` | `ae2qolrecipes-1.3.0-mc26.4.jar` | Aggiunge ricette di comodità (Quality of Life) per velocizzare e semplificare la fabbricazione di componenti comuni di Applied Energistics 2. |
| 8 | **AE2 Things** | `ae2things` | `ae2things-1.4.2-mc26.4.jar` | Introduce le celebri celle di storage DISK senza limite di tipi di oggetto (deep item storage) insieme a blocchi avanzati per AE2. |
| 9 | **AE2: Crafting Tree** | `ae2ct` | `ae2ct-26.4-1.1.1.jar` | Aggiunge una vista grafica ad albero delle dipendenze nell'interfaccia di autocrafting di Applied Energistics 2 per individuare colli di bottiglia e materiali mancanti. |
| 10 | **Applied Construction Sticks** | `appliedsticks` | `appliedsticks-26.4-3.0.0.jar` | Collega le bacchette costruttive di Construction Sticks alla rete AE2 per costruire prelevando automaticamente i blocchi dal sistema ME. |
| 11 | **Applied Extended Crafting** | `applied_extended_crafting` | `applied_extended_crafting-26.4-1.2.0.jar` | Collega AE2 a Extended Crafting aggiungendo blocchi dedicati per automatizzare i crafting su griglie estese 5×5, 7×7, 9×9 e oltre. |
| 12 | **Applied Generators** | `appgen` | `applied-generators-26.4-0.3.4.jar` | Aggiunge generatori di energia FE integrabili direttamente nella rete ME di Applied Energistics 2 (compatibile con AppliedFlux). |
| 13 | **AppliedSoul** | `appliedsoul` | `appliedsoul-26.4-build.1.jar` | Aggiunge Soul Cell dedicate ad immagazzinare e distribuire anime di Industrial Foregoing: Souls all'interno delle reti ME di AE2. |
| 14 | **Polymorphic Energistics** | `polyeng` | `polyeng-0.4.1-mc26.4.jar` | Integra Polymorph dentro i terminali di crafting e di codifica pattern di Applied Energistics 2 per scegliere tra ricette in conflitto. |
| 15 | **Rechiseled: AE2** | `rechiseledae` | `rechiseledae-26.4-1.0.1.jar` | Aggiunge nuove varianti decorative dei blocchi di Applied Energistics 2 sbloccabili tramite lo scalpello di Rechiseled. |
| 16 | **Recursive AE2 Pattern Provider** | `recursiveae2patternprovider` | `recursiveae2patternprovider-26.4-1.1.3.jar` | Introduce un Pattern Provider ricorsivo automatico che gestisce sottoricette nidificate in AE2 evitando di duplicare i pattern intermedi. |
| 17 | **Soulplied Energistics** | `soulplied_energistics` | `soulplied_energistics-26.4-1.0.3.jar` | Integrazione base tra Industrial Foregoing: Souls e AE2 che permette il trasporto, il monitoraggio e la gestione delle anime nei canali ME. |

## Sezione 5 — Chimica, Tech, Mekanism, Industrial Foregoing, Quarry & Veicoli (28)

| # | Mod | `modId` | JAR `26.4` | Cos'è e cosa fa |
|---:|---|---|---|---|
| 1 | **[Immersive Vehicles] IAV Parts Pack** | `iav`, `iavm`, `iavn` | `iav-1.1.11-mc26.4.jar` | Pacchetto di ricambi e componenti condivisi richiesto da diversi content pack automobilistici per Immersive Vehicles (contiene `iav`, `iavm`, `iavn`). |
| 2 | **AdLods (Large Ore Deposits)** | `adlods` | `adlods-26.4-26.4.0.0.jar` | Genera rarissimi ma enormi giacimenti minerari sotterranei (basato su ForgeEndertech) che rendono l'esplorazione e le operazioni minerarie molto gratificanti. |
| 3 | **Atmospheric Water Generator** | `atmosphericwatergenerator` | `atmosphericwatergenerator-1.0.12-mc26.4.jar` | Aggiunge un macchinario con filtri d'aria e acqua che condensa automaticamente acqua potabile/fluida dall'umidità atmosferica. |
| 4 | **B'Quarry** | `bquarry` | `bquarry-1.0.1-mc26.4.jar` | Cava mineraria semplice alimentata a energia elettrica (FE) con slot di upgrade per velocità, portata ed efficienza di scavo. |
| 5 | **Chemica** | `chemica` | `chemica-0.7.2-mc26.4.jar` | Ampia espansione chimica per Create: The Factory Must Grow (basata su Rutile) con elementi, composti, reazioni e lavorazioni avanzate dei materiali. |
| 6 | **DragN's Valiant Vehicles!** | `dragnvehicles` | `dragnvehicles-26.4.0-1.5.jar` | Introduce nuove automobili, camion, motociclette e rimorchi guidabili animati con GeckoLib 5.6 adattato al renderer Vulkan nativo. |
| 7 | **ElevatorMod (OpenBlocks Elevator)** | `elevatorid` | `elevatorid-neoforge-26.4-1.16.8.jar` | Aggiunge i classici blocchi ascensore istantanei (salto per salire, accovacciarsi per scendere) in tutti i colori vanilla. |
| 8 | **Fluidic Tanks** | `fluidic_tanks` | `fluidic_tanks-1.1.1-mc26.4.jar` | Introduce nuovi serbatoi e vault ad alta capacità per conservare grandi volumi di fluidi tramite Transfer API di MC 26.4. |
| 9 | **Hostile Neural Networks** | `hostilenetworks` | `hostileneuralnetworks-26.4-7.1.0.jar` | Permette di farmare drop dei mob senza mob farm fisiche: addestra Data Model nella Simulation Chamber, sintetizza drop nel Loot Fabricator e scala fino a 25 modelli nel multiblocco Data Center. |
| 10 | **Immersive Mechanical** | `immersive_mechanical` | `immersive_mechanical-26.4-0.0.0-pre6.jar` | Espande Immersive Engineering con batterie di grande capacità, connettori EHV, serre (Green House), flywheel, torrette laser, mine e piccole perforatrici. |
| 11 | **Immersive Vehicles — Official Automobile Pack (OAmP)** | `oamp` | `oamp-4-mc26.4.jar` | Pacchetto ufficiale di automobili moderne e classiche compatibili con Immersive Vehicles e il pacchetto base MTS. |
| 12 | **Immersive Vehicles — Official Content Pack** | `mtsofficialpack` | `mts-official-pack-30-mc26.4.jar` | Pacchetto ufficiale base di veicoli, aerei, motori, ruote e accessori per Immersive Vehicles (MTS/IV). |
| 13 | **Immersive Vehicles — Repair Lancer Evo VIII** | `repair` | `repair-lancerevoviii-pack-1.0-mc26.4.jar` | Content pack automobilistico per Immersive Vehicles che aggiunge la Mitsubishi Lancer Evo VIII e i relativi pezzi di ricambio. |
| 14 | **Immersive Vehicles — SaltyFish Vehicle Pack** | `saltyfishairline` | `saltyfishvehicle-1.3.5-mc26.4.jar` | Content pack di veicoli civili e aerei per Immersive Vehicles (MTS/IV). |
| 15 | **Immersive Vehicles — VEB Automobilwerke Schwikau** | `auweschveb`, `auweschvebh`, `auweschvebm`, `auweschvebx` | `veb-aws-1.1.11-mc26.4.jar` | Content pack di veicoli storici dell'Europa orientale per Immersive Vehicles (contiene `auweschveb`, `auweschvebh`, `auweschvebm`, `auweschvebx`). |
| 16 | **Industrial Foregoing: Souls** | `industrialforegoingsouls` | `industrial-foregoing-souls-26.4-1.10.7.jar` | Addon ufficiale per Industrial Foregoing dedicato all'estrazione, accumulo e utilizzo dell'energia delle anime (Souls) per accelerare i macchinari. |
| 17 | **KubeJS Mekanism** | `kubejs_mekanism` | `kubejs_mekanism-26.4.0-1.7.18.jar` | Integrazione tra KubeJS e Mekanism per scrivere, modificare o ribilanciare via script le ricette chimiche, energetiche e metallurgiche. |
| 18 | **Mekanism Cobblestone to Lava Generator** | `lava_generator` | `lava_generator-1.0.1-mc26.4.jar` | Aggiunge un macchinario compatto che converte cobblestone in lava usando energia elettrica (FE) via Transfer API. |
| 19 | **Mekanism: MoreMachine** | `mekmm` | `mekmm-1.4.3-mc26.4.jar` | Espande Mekanism con numerosi nuovi macchinari, stazioni di coltivazione, generatori wireless e factory di elaborazione aggiuntive. |
| 20 | **Mekanism: Ponders** | `mekanism_ponders` | `mekanism_ponders-26.4.0-1.0.4.jar` | Aggiunge scene animate interattive in stile Ponder di Create per spiegare visivamente il funzionamento delle macchine e dei multiblocchi di Mekanism. |
| 21 | **Mekanism: Pumps** | `mekapumps` | `mekapumps-26.4.0-1.0.2.jar` | Introduce pompe d'acqua potenziate a più livelli per Mekanism, ideali per alimentare grandi reattori a fissione senza piazzare decine di pompe vanilla. |
| 22 | **ModularBees** | `modularbees` | `modularbees-26.4-3.4-neoforge.jar` | Introduce un alveare multiblocco espandibile per Productive Bees capace di gestire in scala industriale più api e produzioni in parallelo. |
| 23 | **More Industrial Foregoing Addons (MIFA)** | `mifa` | `mifa-2.1.0-mc26.4.jar` | Aggiunge moduli addon extra di velocità, efficienza e lavorazione per potenziare ulteriormente i macchinari di Industrial Foregoing. |
| 24 | **Mystical Engineering** | `mysticalengineering` | `mysticalengineering-1.0.1-mc26.4.jar` | Aggiunge compatibilità e ricette dedicate per coltivare i semi di Mystical Agriculture all'interno della Garden Cloche di Immersive Engineering. |
| 25 | **Oritech Things** | `oritechthings` | `oritechthings-26.4-0.1.9.jar` | Aggiunge vari blocchi, accessori e miglioramenti aggiuntivi che estendono la mod tecnologica Oritech. |
| 26 | **Quantum Quarry Plus** | `quantum_quarry` | `quantum_quarry-1.1.0-mc26.4.jar` | Introduce una cava quantistica multiblocco alimentata a energia che estrae minerali da una dimensione virtuale senza devastare il terreno del mondo. |
| 27 | **Rutile** | `rutile` | `rutile-2.1.3-mc26.4.jar` | API condivisa per elementi chimici e materiali sviluppata dal team Metallurgists of Create, prerequisito fondamentale di Chemica. |
| 28 | **Simple Quarries** | `simplequarries` | `simplequarries-1.0.4-mc26.4.jar` | Aggiunge trapani e cave progressive (Standard, Advanced, Ultimate, Admin) con moduli di portata, teste intercambiabili, Autosmelt e Fortune. |

## Sezione 6 — Compatibilità Pack OalgoCraft MC 26.4 (1)

| # | Mod | `modId` | JAR `26.4` | Cos'è e cosa fa |
|---:|---|---|---|---|
| 1 | **OalgoCraft Port Compat Overrides** | `oalgocraft_port_compat` | `oalgocraft_port_compat-1.0.0-mc26.4.jar` | Mod datapack server-side integrata caricata a `Pack.Position.TOP` che applica 128 override JSON (loot table, ricette e advancement) per armonizzare i pacchetti base con le 178 mod portate senza toccare `C:\oalgo_v3_test\`. |

## Sezione 7 — Mod Trattenute, in Appendice & Non Incluse (con motivazione)

| Mod | `modId` / Slug | Stato | File / Riferimento | Motivo |
|---|---|---|---|---|
| **Create: Deployer API** | `deployer` | `HELD_OUT` | `deployer-1.4.0-mc26.4.jar` (`out/jars/`) | Portata e compilata per Java 25, ma **non spedita nel profilo live** perché `Create-Suite-26.4.jar` incorpora già internamente una versione adattata di `net/liukrast/deployer/` + `deployer.mixins.json`. |
| **Pipez Lag Fix** | `pipezlagfix` | `APPENDIX` | `pipezlagfix-1.1.0-mc26.4.jar` (`out/appendix/`) | Portata a Transfer API 26.4 (backoff esponenziale per tubi Pipez inattivi), ma tenuta in quarantena per la contraddizione storica in `modlist.json` (`pipez` elencata tra le escluse pur essendo live in `Storage-Addons-Suite-26.4.jar`). |
| **AE2 JEI Integration** | `ae2jeiintegration` | `SUPERSEDED` | `port/patches/ae2jeiintegration/` | Completamente sostituita dal plugin JEI nativo integrato dentro `AE2-Suite-26.4.jar` (53 classi `appeng/client/integrations/jei/*`). |
| **Create Aeronautics: Gadgets & Gizmos** | `create-aeronautics-gadgets-and-gizmos` | `DEFERRED` | `port/patches/create-aeronautics-gadgets-and-gizmos/` | Rimandata per decisione di coordinamento: sorgente closed-source con libreria mancante (5.934 classi, 80 classi OpenGL da riscrivere). |
| **Create: Ice Creams** | `create-ice-creams` | `MISSING_UPSTREAM` | CurseForge `1225603` | File sorgente non scaricabile (pagina CurseForge protetta da anti-bot Cloudflare e nessun mirror pubblico disponibile). |
| **New_Cars (IV/MTS Pack)** | `new-cars` | `MISSING_UPSTREAM` | `port/patches/new-cars/` | Content pack locale per Immersive Vehicles non reperibile su Modrinth o CurseForge; serve fornire manualmente il JAR originale per la verifica 26.4. |
| **Mekalus** | `mekalus` | `DROP_EXCLUDED` | `port/patches/mekalus/` | Fork non ufficiale di Oculus per MC 1.20.1 (shader OpenGL per MekaSuit): incompatibile e obsoleto rispetto al renderer Vulkan nativo di MC 26.4. |
| **AE2 Import Export Card** | `ae2insertexportcard` | `DROP_ALREADY_LIVE` | `AE2-Suite-26.4.jar` | Alias 1.20.1 di `ae2importexportcard`, già presente e attivo in versione 26.4 dentro `AE2-Suite-26.4.jar`. |
| **Applied Enough Items** | `appliedenoughitems` | `OBSOLETE` | — | Mod 1.20.1 sostituita dal plugin JEI nativo già incluso in `AE2-Suite-26.4.jar`. |
| **Myotus Lib** | `myotus-lib` | `ORPHAN` | — | Rimossa dalla dipendenza di `ae2tb` 26.4; zero consumer attivi nel roster del Collaboratore 1. |

## Avvisi sui Pacchetti Base (sola lettura, non modificati)

- Create-Suite-26.4.jar PackageEntity.tick:176 instanceof PonderLevel (NoClassDefFoundError on dedicated server for createmetallurgy:ladle)
- SkyAesthetics-Suite-26.4.jar (ExoConfig exoconfig:sync_config) must match between server and clients
- ExtremeReactors-Suite-26.4.jar (zerocore:recipes_sync) logs non-fatal RegistryAccess not available on remote login
- DistantHorizons ssao_render shader preload errors (non-fatal)
- bookshelf CreativeModeTab.buildContents ConcurrentModificationException race with JEI-AsyncStart (non-fatal)
- tfmg:oil_deposit far-chunk setBlock warnings during worldgen (non-fatal)
- read-only quest codex_08.json typo: create_things_and_misc:balloon_blaze (registered as ballon_blaze)
