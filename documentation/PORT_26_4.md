# Brief: porting di OalgoCraft a Minecraft 26.4 (Vulkan nativo)

Generato il 2026-12-14 da `scripts/modlist.lock.json` (567 mod) e dall'API Modrinth. Sorgente del pack: MC 1.21.1, NeoForge 21.1.268, Java 21/25.

## Obiettivo e vincoli

- Target: Minecraft **26.4**, NeoForge **26.4.0.x** (ultima vista: 26.4.0.32-beta), **Java 25**.
- Renderer: il backend **Vulkan di Mojang** (default in 26.4, secondo fonti terze: verificare). VulkanMod non ha build 26.4 e va rimosso, con il patch in `modsrc/vulkanmod-patch/` e `scripts/patch_vulkanmod.py`.
- Le chiamate OpenGL dirette non funzionano su Vulkan: la colonna `GL` indica quante ne fa il jar 1.21.1 (scan `scripts/scan_gl_calls.py`, tarato su VulkanMod: è un indicatore per difetto, perché esclude le chiamate che VulkanMod emulava e il backend di Mojang non le emula). Vale per il jar 1.21.1, anche nelle righe `BUMP`.
- Lavorare in un branch/worktree nuovo. Il branch `memory-fix` ha modifiche non committate: non toccarle.
- Prima di portare un mod a mano: controllare licenza (ARR = non redistribuibile modificato) e se l'autore ha già un branch 26.x. Se non è fattibile, proporre un sostituto o la rimozione e chiedere all'utente.

Prima di iniziare rilanciare `python scripts/port_status.py`: NeoForge 26.4 è recente e le build escono ogni giorno.

## Ordine di lavoro

1. Piattaforma vuota 26.4 + NeoForge + Java 25, client Vulkan e server dedicato che partono.
2. Aggiornare i mod `BUMP` e verificare l'avvio a gruppi.
3. I **bloccanti del pack** (sezione sotto), poi librerie e radici (colonna `Dip.` alta) e i loro addon. Fare lo scan GL anche sui jar 26.4 delle righe `BUMP`.
4. Mod foglia; per quelli non portabili, decidere sostituto/rimozione.
5. Contenuti propri (sotto).

## Contenuti propri da portare

- `modsrc/oalgocraft-core` e `modsrc/oalgocraft-client` (Java).
- `modsrc/mixin-strip` e le patch di `scripts/patch_mods.py` (rivedere: quasi tutte nate per VulkanMod).
- `kubejs/` (dipende da un KubeJS 26.4), `config/`, quest FTB, `config/oalgocraft/ages.json` (registry ID e formato dati cambiati), 6 dimensioni custom, script `scripts/gen_*.py` e `check_*.py`.

## Riepilogo

| Stato | Mod | di cui espliciti |
|---|---|---|
| PORT (fermo a 1.21.1) | 257 | 235 |
| PORT (ha 1.21.x) | 26 | 21 |
| PORT (ha 26.x) | 7 | 5 |
| ATTESA (NeoForge 26.x) | 165 | 137 |
| SOLO-FABRIC | 1 | 1 |
| MANUALE | 5 | 5 |
| BUMP | 104 | 76 |
| RIMUOVERE | 2 | 1 |

- `BUMP`: esiste una build NeoForge 26.4 su Modrinth. `SOLO-FABRIC`: esiste per Fabric, serve port di loader.
- `ATTESA`: c'è una build NeoForge 26.1–26.3; probabilmente basta aspettare.
- `PORT (...)`: nessuna build 26.4 né NeoForge 26.x; la parentesi indica la versione più alta pubblicata (qualsiasi loader).
- `MANUALE`: non è su Modrinth (FTB: maven FTB arriva a 26.1.2; Antique Atlas: controllare CurseForge).
- Alcuni mod `PORT` potrebbero avere una 26.4 solo su CurseForge o GitHub: controllare prima di portare.
- `Dip.` = mod del pack che ne dipendono, anche indirettamente.

## Bloccanti del pack

Da risolvere per primi: senza di questi il pack non funziona, anche se pochi mod ne dipendono.

| Mod | Stato | Versione / ultima MC | Perché |
|---|---|---|---|
| ftb-quests | MANUALE | ? | richiesto da oalgocraft-core; tutta la progressione |
| ftb-library | MANUALE | ? | richiesto da FTB Quests |
| ftb-teams | MANUALE | ? | richiesto da FTB Quests |
| ftb-xmod-compat | MANUALE | ? | integrazione quest |
| Architectury API | BUMP | 23.2.3+neoforge | API usata da oalgocraft-core |
| Curios API | BUMP | 18.0.0-beta.2+26.4 | integrazione di core (lock degli slot) |
| Accessories | PORT (ha 1.21.x) | 1.21.10 | integrazione di core (lock degli slot) |
| Just Enough Items (JEI) | BUMP | 32.4.0.8 | core nasconde gli oggetti futuri |
| KubeJS | ATTESA (NeoForge 26.x) | 26.1.2-8.0.9+neoforge | 224 oggetti, reliquie, catalizzatore |
| Rhino | ATTESA (NeoForge 26.x) | 2101.2.8-build.91+Rhino-1.21 | motore di KubeJS |
| Pufferfish's Skills | ATTESA (NeoForge 26.x) | 0.19.2 | classi e alberi abilità |
| Almost Unified | PORT (fermo a 1.21.1) | 1.21.1 | unificazione risorse |
| Nourished | PORT (fermo a 1.21.1) | 1.21.1 | nutrizione |

## PORT (fermo a 1.21.1) (257)

| Mod | Slug | Esplicito | Dip. | GL | Ultima MC | Aggiornato | Versione 26.4 / nota | Licenza |
|---|---|---|---|---|---|---|---|---|
| Create | create | sì | 121 | 114 | 1.21.1 | 2026-04-21 |  | LicenseRef-Create-Mod-License |
| Sable | sable | sì | 22 | 324 | 1.21.1 | 2026-10-03 |  | LicenseRef-PolyForm-Shield-License-1.0.0 |
| Mekanism | mekanism | sì | 16 |  | 1.21.1 | 2026-04-10 |  | MIT |
| Farmer's Delight | farmers-delight | sì | 11 |  | 1.21.1 | 2026-08-29 |  | MIT |
| Blueprint | blueprint | no | 6 |  | 1.21.1 | 2026-12-14 |  | LicenseRef-Abnormals-License |
| DragonLib | dragonlib | sì | 5 |  | 1.21.1 | 2026-11-30 |  | GPL-3.0-or-later |
| Create Aeronautics | create-aeronautics | sì | 4 | 2 | 1.21.1 | 2026-11-20 |  | LicenseRef-Simulated-Project-License |
| [Let's Do] Foundation | lets-do-foundation | no | 4 |  | 1.21.1 | 2026-11-21 |  | LicenseRef-All-Rights-Reserved |
| Mechanicals Lib | mechanicals-lib | no | 4 | 114 | 1.21.1 | 2026-07-12 |  | LGPL-3.0-only |
| Ritchie's Projectile Library | rpl | no | 3 |  | 1.21.1 | 2026-02-07 |  | MIT |
| Ars Nouveau | ars-nouveau | sì | 2 |  | 1.21.1 | 2026-11-30 |  | LicenseRef-All-Rights-Reserved |
| Botany Pots | botany-pots | sì | 2 |  | 1.21.1 | 2026-06-13 |  | LGPL-2.1-only |
| Create Big Cannons | create-big-cannons | sì | 2 | 1 | 1.21.1 | 2026-06-22 |  | LicenseRef-Create-Big-Cannons-License |
| CodeChicken Lib | codechicken-lib | no | 2 | 49 | 1.21.1 | 2026-07-23 |  | LGPL-2.1-or-later |
| Strut Your Stuff (Struts) | strut-your-stuff | no | 2 |  | 1.21.1 | 2026-09-05 |  | MIT |
| Zeta | zeta | no | 2 |  | 1.21.1 | 2026-11-25 |  | CC-BY-NC-SA-3.0 |
| The Aether | aether | sì | 1 |  | 1.21.1 | 2025-10-03 |  | LicenseRef-Custom |
| Almost Unified | almostunified | sì | 1 |  | 1.21.1 | 2026-05-22 |  | LicenseRef-All-Rights-Reserved |
| Create: Copycats+ | copycats | sì | 1 |  | 1.21.1 | 2026-11-08 |  | LicenseRef-All-Rights-Reserved |
| Create: Connected | create-connected | sì | 1 |  | 1.21.1 | 2026-11-28 |  | AGPL-3.0-or-later |
| Create Encased | create-encased | sì | 1 |  | 1.21.1 | 2026-11-17 |  | MIT |
| Create: Garnished | create-garnished | sì | 1 |  | 1.21.1 | 2026-09-21 |  | MIT |
| Create: Power Loader | create-power-loader | sì | 1 |  | 1.21.1 | 2026-05-22 |  | MIT |
| Create Crafts & Additions | createaddition | sì | 1 |  | 1.21.1 | 2026-10-01 |  | MIT |
| Immersive Engineering | immersiveengineering | sì | 1 | 4 | 1.21.1 | 2025-07-05 |  | LicenseRef-Custom |
| Iron's Spells 'n Spellbooks | irons-spells-n-spellbooks | sì | 1 |  | 1.21.1 | 2026-11-19 |  | LicenseRef-All-Rights-Reserved |
| Create: Linear Bearing | linear-bearing | sì | 1 |  | 1.21.1 | 2026-06-07 |  | Apache-2.0 |
| Mekanism Generators | mekanism-generators | sì | 1 |  | 1.21.1 | 2026-04-10 |  | MIT |
| Create: TFMG Community Edition | tfmg-community-edition | sì | 1 |  | 1.21.1 | 2026-11-06 |  | LicenseRef-MIT-NON-AI |
| Ace's Spell Utils | aces-spell-utils | no | 1 |  | 1.21.1 | 2026-12-05 |  | MIT |
| Atlas Lib | atlas-lib | no | 1 |  | 1.21.1 | 2026-11-17 |  | LGPL-2.1-only |
| Azimuth API | azimuth-api | no | 1 |  | 1.21.1 | 2026-10-04 |  | MIT |
| Brandons Core | brandons-core | no | 1 |  | 1.21.1 | 2025-10-20 |  | LicenseRef-CoFH-Dont-Be-a-Jerk-License |
| Common Storage Lib | common-storage-lib | no | 1 |  | 1.21.1 | 2026-07-12 |  | MIT |
| Create: Deployer API | deployer | no | 1 |  | 1.21.1 | 2026-12-14 |  | MIT |
| FormicAPI | formicapi | no | 1 |  | 1.21.1 | 2026-10-17 |  | MIT |
| Lionfish-API | lionfish-api | no | 1 |  | 1.21.1 | 2026-06-30 |  | LGPL-3.0-only |
| MariesLib | marieslib | no | 1 |  | 1.21.1 | 2026-12-08 |  | LGPL-3.0-only |
| Mysterious Mountain Lib | mmlib | no | 1 |  | 1.21.1 | 2026-12-02 |  | MIT |
| [NTGL] NukaTeam's Gun Lib | ntgl | no | 1 |  | 1.21.1 | 2026-08-05 |  | LGPL-2.1-or-later |
| Platform | platform | no | 1 |  | 1.21.1 | 2026-10-25 |  | LGPL-3.0-only |
| Quark | quark | no | 1 |  | 1.21.1 | 2026-12-11 |  | CC-BY-NC-SA-3.0 |
| Simply Tooltips | simply-tooltips | no | 1 |  | 1.21.1 | 2026-08-23 |  | LicenseRef-Timefall-Development-License-1.2 |
| Ad Astra | ad-astra | sì | 0 |  | 1.21.1 | 2026-09-13 |  | LicenseRef-Terrarium-Licence |
| Advanced Peripherals | advancedperipherals | sì | 0 |  | 1.21.1 | 2026-10-04 |  | Apache-2.0 |
| Create Aeronautics: Dyeable Components | aeronautics-dyeable-components | sì | 0 |  | 1.21.1 | 2026-06-30 |  | MIT |
| AU: Immersive Engineering | almost-unified-ie | sì | 0 |  | 1.21.1 | 2025-09-29 |  | LicenseRef-All-Rights-Reserved |
| Another Furniture | another-furniture | sì | 0 |  | 1.21.1 | 2026-09-23 |  | LicenseRef-Custom |
| Applied Mekanistics | applied-mekanistics | sì | 0 |  | 1.21.1 | 2025-11-21 |  | LGPL-3.0-only |
| Aquaculture Delight | aquaculture-delight | sì | 0 |  | 1.21.1 | 2025-02-23 |  | LicenseRef-All-Rights-Reserved |
| Aquamirae | aquamirae | sì | 0 |  | 1.21.1 | 2026-10-17 |  | LicenseRef-Obscuria-Modding-License |
| Ars Additions | ars-additions | sì | 0 |  | 1.21.1 | 2026-02-18 |  | LGPL-3.0-only |
| Ars Énergistique | ars-energistique | sì | 0 |  | 1.21.1 | 2025-02-17 |  | LGPL-3.0-only |
| Ars Ocultas | ars-ocultas | sì | 0 |  | 1.21.1 | 2026-10-24 |  | LGPL-3.0-only |
| Atmospheric | atmospheric | sì | 0 |  | 1.21.1 | 2025-10-18 |  | LicenseRef-Abnormals-License |
| Autumnity | autumnity | sì | 0 |  | 1.21.1 | 2026-12-09 |  | LicenseRef-Abnormals-License |
| Create: Bells & Whistles | bellsandwhistles | sì | 0 |  | 1.21.1 | 2025-03-13 |  | GPL-3.0-or-later |
| Create: Blocks & Bogies | blocks-bogies | sì | 0 |  | 1.21.1 | 2026-08-24 |  | LGPL-3.0-only |
| Born in Chaos | borninchaos | sì | 0 |  | 1.21.1 | 2026-06-17 |  | LicenseRef-All-Rights-Reserved |
| Bosses of Mass Destruction Forge | bosses-of-mass-destruction-forge | sì | 0 |  | 1.21.1 | 2026-07-17 |  | LGPL-3.0-only |
| Botany Pots Tiers | botany-pots-tiers | sì | 0 |  | 1.21.1 | 2026-04-05 |  | LGPL-2.1-only |
| Botany Trees | botany-trees | sì | 0 |  | 1.21.1 | 2026-06-02 |  | LGPL-2.1-only |
| Brewin' And Chewin' | brewin-and-chewin | sì | 0 |  | 1.21.1 | 2026-06-24 |  | LicenseRef-All-Rights-Reserved |
| Buzzier Bees | buzzier-bees | sì | 0 |  | 1.21.1 | 2025-09-04 |  | LicenseRef-Abnormals-License |
| Cataclysm: Spellbooks | cataclysm-spellbooks | sì | 0 |  | 1.21.1 | 2026-10-26 |  | LGPL-2.1-only |
| CC:C Bridge | cccbridge | sì | 0 |  | 1.21.1 | 2026-06-11 |  | Apache-2.0 |
| Create: Gunsmithing | cgs | sì | 0 |  | 1.21.1 | 2026-07-24 |  | GPL-2.0-or-later |
| Charm of Undying | charm-of-undying | sì | 0 |  | 1.21.1 | 2024-10-26 |  | LGPL-3.0-or-later |
| Chemica | chemica | sì | 0 |  | 1.21.1 | 2026-10-18 |  | LicenseRef-Custom |
| Chipped | chipped | sì | 0 |  | 1.21.1 | 2024-10-15 |  | LicenseRef-All-Rights-Reserved |
| Cluttered | cluttered | sì | 0 |  | 1.21.1 | 2025-12-27 |  | GPL-3.0-or-later |
| Copycats+ aeronautics weight | copycats-plus-aeronautics-weight | sì | 0 |  | 1.21.1 | 2026-05-07 |  | MIT |
| Corn Delight | corn-delight | sì | 0 |  | 1.21.1 | 2026-06-09 |  | MIT |
| Create: Access Denied | create-access-denied | sì | 0 |  | 1.21.1 | 2026-04-25 |  | MIT |
| Create: Additional Logistics | create-additional-logistics | sì | 0 |  | 1.21.1 | 2026-01-14 |  | MIT |
| Create Aeronautics and Connected Fluid Vessel Compatability | create-aeronautics-and-connected-fluid-vessel-compatability | sì | 0 |  | 1.21.1 | 2026-06-14 |  | MIT |
| Create Aeronautics: Automated Logistics | create-aeronautics-automated-logistics | sì | 0 |  | 1.21.1 | 2026-10-14 |  | MIT |
| Climbable Ropes for Create Aeronautics | create-aeronautics-climbable-rope | sì | 0 |  | 1.21.1 | 2026-11-21 |  | MIT |
| Dyeable Ropes for Create Aeronautics | create-aeronautics-dyeable-ropes | sì | 0 |  | 1.21.1 | 2026-10-06 |  | MIT |
| Create Aeronautics: Encased Fluid Pipes | create-aeronautics-encased-fluid-pipes | sì | 0 |  | 1.21.1 | 2026-11-18 |  | MIT |
| Create Aeronautics: Gadgets & Gizmos | create-aeronautics-gadgets-and-gizmos | sì | 0 | 78 | 1.21.1 | 2026-12-14 |  | LicenseRef-All-Rights-Reserved |
| Create Aeronautics: Mekanism Compatibility | create-aeronautics-mekanism-compatibility | sì | 0 |  | 1.21.1 | 2026-06-22 |  | MIT |
| Create Aeronautics Physics Gantry | create-aeronautics-physics-gantry | sì | 0 |  | 1.21.1 | 2026-11-12 |  | MIT |
| Create Aeronautics: Rechiseled Compatibility | create-aeronautics-rechiseled-compatibility | sì | 0 |  | 1.21.1 | 2026-05-01 |  | LicenseRef-All-Rights-Reserved |
| Create Aeronautics: Throwable Rope Connector | create-aeronautics-throwable-rope-connector | sì | 0 |  | 1.21.1 | 2026-11-23 |  | MIT |
| Create Aeronautics: Toolgun | create-aeronautics-toolgun | sì | 0 |  | 1.21.1 | 2026-11-06 |  | CC-BY-NC-4.0 |
| Create Aeronautics: Transmission & Linkage | create-aeronautics-transmission-linkage | sì | 0 |  | 1.21.1 | 2026-11-01 |  | CC-BY-NC-4.0 |
| Create Aeronautics x Curios API Compat | create-aeronautics-x-curios-api-compat | sì | 0 |  | 1.21.1 | 2026-11-23 |  | LicenseRef-All-Rights-Reserved |
| Create: Aeroworks | create-aeroworks | sì | 0 |  | 1.21.1 | 2026-08-27 |  | LicenseRef-Create-Aeroworks-License |
| Create: Ballast | create-ballast | sì | 0 |  | 1.21.1 | 2026-09-13 |  | LicenseRef-All-Rights-Reserved |
| Create: Better Motors | create-better-motors | sì | 0 |  | 1.21.1 | 2026-06-29 |  | MIT |
| Create Big Cannons: Going Ballistic | create-big-cannons-going-ballistic | sì | 0 |  | 1.21.1 | 2026-12-14 |  | MIT |
| Create: Bionics | create-bionics | sì | 0 |  | 1.21.1 | 2026-12-03 |  | MIT |
| Create: Bits 'n' Bobs | create-bits-n-bobs | sì | 0 |  | 1.21.1 | 2026-09-15 |  | MIT |
| Create: Central Kitchen | create-central-kitchen | sì | 0 |  | 1.21.1 | 2026-10-09 |  | LGPL-3.0-or-later |
| Create Cobblestone | create-cobblestone | sì | 0 |  | 1.21.1 | 2026-10-25 |  | CC0-1.0 |
| Create: Compatible Storage | create-compatible-storage | sì | 0 |  | 1.21.1 | 2026-10-18 |  | GPL-3.0-or-later |
| Create Configured | create-configured | sì | 0 |  | 1.21.1 | 2026-10-29 |  | MIT |
| Create Connected: Encased | create-connected-encased | sì | 0 |  | 1.21.1 | 2026-12-08 |  | MIT |
| Create Contraption Terminals | create-contraption-terminals | sì | 0 |  | 1.21.1 | 2026-08-12 |  | MIT |
| Create: Copycat Casing | create-copycat-casing | sì | 0 |  | 1.21.1 | 2026-11-12 |  | MIT |
| Create : CROWNS | create-crowns | sì | 0 |  | 1.21.1 | 2026-07-09 |  | MIT |
| Create Deco | create-deco | sì | 0 |  | 1.21.1 | 2026-04-18 |  | MIT |
| Create: Design n' Decor | create-design-n-decor | sì | 0 |  | 1.21.1 | 2026-05-28 |  | LicenseRef-MIT-Code-AND-ARR-Art |
| Create: Diesel Generators | create-diesel-generators | sì | 0 |  | 1.21.1 | 2026-11-21 |  | MIT |
| Create: Dreams & Desires | create-dreams-and-desires | sì | 0 |  | 1.21.1 | 2026-05-04 |  | LicenseRef-MIT-Code-AND-ARR-Art |
| Create: Electro Energetics | create-electro-energetics | sì | 0 |  | 1.21.1 | 2026-10-14 |  | MIT |
| Create: Enchantable Machinery | create-enchantable-machinery | sì | 0 |  | 1.21.1 | 2026-03-16 |  | MIT |
| Create: Ender Gateway | create-ender-gateway | sì | 0 |  | 1.21.1 | 2026-08-09 |  | MIT |
| Create: Ender Transmission | create-ender-transmission | sì | 0 |  | 1.21.1 | 2025-11-17 |  | LicenseRef-All-Rights-Reserved |
| Create: Factory Controller | create-factory-controller | sì | 0 |  | 1.21.1 | 2026-12-14 |  | MIT |
| Create: Food | create-food | sì | 0 |  | 1.21.1 | 2026-12-03 |  | GPL-3.0-only |
| Create: Framed | create-framed | sì | 0 |  | 1.21.1 | 2026-07-08 |  | MIT |
| Create: Integrated Farming | create-integrated-farming | sì | 0 |  | 1.21.1 | 2026-11-18 |  | LGPL-3.0-only |
| Create Jetpack | create-jetpack | sì | 0 |  | 1.21.1 | 2026-07-31 |  | LicenseRef-Custom |
| Create: Mechanical Botany | create-mechanical-botany | sì | 0 |  | 1.21.1 | 2026-05-17 |  | MIT |
| Create Mechanical Chicken | create-mechanical-chicken | sì | 0 |  | 1.21.1 | 2026-07-12 |  | LGPL-3.0-only |
| Create Mechanical Extruder | create-mechanical-extruder | sì | 0 |  | 1.21.1 | 2026-07-12 |  | LGPL-3.0-only |
| Create Mechanical Spawner | create-mechanical-spawner | sì | 0 |  | 1.21.1 | 2026-07-12 |  | LGPL-3.0-only |
| Create: Metallurgy | create-metallurgy | sì | 0 |  | 1.21.1 | 2026-05-22 |  | MIT |
| Create: Misc and Things | create-misc-and-things | sì | 0 |  | 1.21.1 | 2026-05-30 |  | CC-BY-ND-4.0 |
| Create: Mixed Casing | create-mixed-casing | sì | 0 |  | 1.21.1 | 2026-04-10 |  | MIT |
| Create: Mobile Packages | create-mobile-packages | sì | 0 |  | 1.21.1 | 2026-10-05 |  | MIT |
| Create: More Girder | create-more-girder | sì | 0 |  | 1.21.1 | 2026-08-20 |  | MIT |
| Create More: Package Couriers | create-more-package-couriers | sì | 0 |  | 1.21.1 | 2026-10-29 |  | LicenseRef-Lambda-License |
| Create More Seats | create-more-seats | sì | 0 |  | 1.21.1 | 2026-08-15 |  | AGPL-3.0-only |
| Create: New Age | create-new-age | sì | 0 |  | 1.21.1 | 2026-06-08 |  | BSD-3-Clause |
| Create Ore Excavation | create-ore-excavation | sì | 0 |  | 1.21.1 | 2026-09-27 |  | MIT |
| Create: Pantographs & Wires | create-pantographs-and-wires | sì | 0 |  | 1.21.1 | 2026-06-09 |  | GPL-3.0-or-later |
| Create Photomovement | create-photomovement | sì | 0 |  | 1.21.1 | 2026-11-14 |  | MIT |
| Create: Prismatic Shine | create-prismatic-shine | sì | 0 |  | 1.21.1 | 2026-05-07 |  | MIT |
| Create Propulsion: Simulated | create-propulsion-simulated | sì | 0 | 5 | 1.21.1 | 2026-12-01 |  | LicenseRef-GPL-3.0-and-CC-BY-NC-SA-4.0 |
| Create: Radars | create-radars | sì | 0 |  | 1.21.1 | 2026-11-24 |  | LicenseRef-Arsenalists-of-Create-Source-Available-License |
| Create Railways Navigator | create-railways-navigator | sì | 0 |  | 1.21.1 | 2026-11-28 |  | LGPL-3.0-or-later |
| Create Ratatouille | create-ratatouille | sì | 0 |  | 1.21.1 | 2026-11-28 |  | LicenseRef-All-Rights-Reserved |
| Create Realism | create-realism | sì | 0 |  | 1.21.1 | 2026-11-26 |  | MIT |
| Create: Redstone Link GUI | create-redstone-link-gui | sì | 0 |  | 1.21.1 | 2026-12-13 |  | MIT |
| Create: Remote Terminal | create-remote-terminal | sì | 0 |  | 1.21.1 | 2026-08-22 |  | MIT |
| Create: Security Program | create-security-program | sì | 0 |  | 1.21.1 | 2026-08-20 |  | CC-BY-ND-4.0 |
| Create: Shuffle Filter | create-shuffle-filter | sì | 0 |  | 1.21.1 | 2026-08-08 |  | MIT |
| Create Sifting | create-sifting | sì | 0 |  | 1.21.1 | 2026-07-12 |  | LGPL-3.0-only |
| Create Simulated Additions | create-simulated-additions | sì | 0 |  | 1.21.1 | 2026-06-09 |  | LicenseRef-All-Rights-Reserved |
| Create Smart Bounds | create-smart-bounds | sì | 0 |  | 1.21.1 | 2026-11-30 |  | MIT |
| Create: Solar Powered | create-solar-powered | sì | 0 |  | 1.21.1 | 2026-04-17 |  | MIT |
| Create: Solarpunk | create-solar-punk | sì | 0 |  | 1.21.1 | 2026-11-23 |  | LicenseRef-All-Rights-Reserved |
| Create Station Essentials | create-station-essentials | sì | 0 |  | 1.21.1 | 2026-11-30 |  | AGPL-3.0-only |
| Steam 'n' Rails Neoforge | create-steam-n-rails-1.21.1 | sì | 0 |  | 1.21.1 | 2026-07-27 |  | LGPL-3.0-or-later |
| Create: Steam Powered | create-steam-powered | sì | 0 |  | 1.21.1 | 2026-03-23 |  | GPL-3.0-or-later |
| Create Stock Bridge | create-stock-bridge | sì | 0 |  | 1.21.1 | 2026-05-05 |  | MIT |
| Create: Threaded Trains | create-threaded-trains | sì | 0 |  | 1.21.1 | 2025-11-10 |  | GPL-3.0-or-later |
| Create: Track Map (UNOFFICIAL FORK) | create-track-map-unofficial-fork | sì | 0 |  | 1.21.1 | 2026-03-08 |  | MIT |
| Create: Trading floor | create-trading-floor | sì | 0 |  | 1.21.1 | 2026-02-14 |  | MIT |
| Create Train Lights | create-train-lights | sì | 0 |  | 1.21.1 | 2026-08-14 |  | AGPL-3.0-only |
| Create Train Parts | create-train-parts | sì | 0 |  | 1.21.1 | 2026-11-23 |  | MIT |
| Create: Train Perspective | create-train-perspective | sì | 0 |  | 1.21.1 | 2026-06-08 |  | MIT |
| Create Train Utilities (Create Train Doors) | create-trainutilities | sì | 0 |  | 1.21.1 | 2026-08-16 |  | AGPL-3.0-only |
| Create: Turbines | create-turbines | sì | 0 |  | 1.21.1 | 2026-10-01 |  | MIT |
| Create: Tweaked Controllers | create-tweaked-controllers | sì | 0 |  | 1.21.1 | 2026-04-20 |  | MIT |
| Create Utilities (Unofficial Port) | create-utilities-unofficial-port | sì | 0 |  | 1.21.1 | 2026-07-08 |  | MIT |
| Create: Vintage | create-vintage-unofficial-port | sì | 0 |  | 1.21.1 | 2026-11-16 |  | MIT |
| Create: Atomic | createatomic | sì | 0 |  | 1.21.1 | 2026-10-04 |  | MIT |
| Create: FluidLogistics | createfluidlogistic | sì | 0 |  | 1.21.1 | 2026-11-20 |  | BSD-3-Clause |
| Create: LazyTick | createlazytick | sì | 0 |  | 1.21.1 | 2026-12-06 |  | GPL-3.0-or-later |
| Create Nuclear | createnuclear | sì | 0 |  | 1.21.1 | 2026-11-22 |  | LGPL-3.0-only |
| Creeper Overhaul | creeper-overhaul | sì | 0 |  | 1.21.1 | 2025-01-04 |  | LicenseRef-All-Rights-Reserved |
| Curious Armor Stands | curious-armor-stands | sì | 0 |  | 1.21.1 | 2026-02-28 |  | MIT |
| Deep Aether | deep-aether | sì | 0 |  | 1.21.1 | 2026-03-29 |  | LGPL-3.0-only |
| Draconic Evolution | draconic-evolution | sì | 0 |  | 1.21.1 | 2026-09-03 |  | LicenseRef-CoFH-Dont-Be-a-Jerk-License |
| Create: Dragons Plus — Aeronautics Coloring Compat | dragons-plus-dyeable-components-compat | sì | 0 |  | 1.21.1 | 2026-07-29 |  | MIT |
| Dramatic Doors | dramatic-doors | sì | 0 |  | 1.21.1 | 2026-02-15 |  | MIT |
| Eidolon:Repraised | eidolonrepraised | sì | 0 |  | 1.21.1 | 2026-11-26 |  | GPL-3.0-only |
| Enderman Overhaul | enderman-overhaul | sì | 0 |  | 1.21.1 | 2026-02-22 |  | LicenseRef-All-Rights-Reserved |
| End's Delight | ends-delight | sì | 0 |  | 1.21.1 | 2026-08-18 |  | MIT |
| Environmental | environmental | sì | 0 |  | 1.21.1 | 2025-10-18 |  | LicenseRef-Abnormals-License |
| Eternal Starlight | eternal-starlight | sì | 0 |  | 1.21.1 | 2026-11-30 |  | MIT |
| Expanded Delight | expanded-delight | sì | 0 |  | 1.21.1 | 2026-01-10 |  | MIT |
| Explore Ruins: The Aether - Dungeons & Structures | explore-ruins-aether | sì | 0 |  | 1.21.1 | 2025-08-15 |  | LicenseRef-All-Rights-Reserved |
| Create: Extended Wrenches | extended-wrenches | sì | 0 |  | 1.21.1 | 2026-04-22 |  | MIT |
| Create: Extra Gauges | extra-gauges | sì | 0 |  | 1.21.1 | 2026-12-14 |  | MIT |
| Fruits Delight | fruits-delight | sì | 0 |  | 1.21.1 | 2026-11-24 |  | LGPL-2.1-only |
| Create: Garnished Additions | garnished-additions | sì | 0 |  | 1.21.1 | 2026-02-10 |  | MIT |
| Goety - The Dark Arts | goety | sì | 0 |  | 1.21.1 | 2026-12-01 |  | MIT |
| Gravestone and Sable Compatibility Patch | gravestone-and-sable-compatibility-patch | sì | 0 |  | 1.21.1 | 2026-05-09 |  | MIT |
| Handcrafted | handcrafted | sì | 0 |  | 1.21.1 | 2025-03-22 |  | LicenseRef-Terrarium-Licence |
| Hexerei | hexerei | sì | 0 |  | 1.21.1 | 2025-04-02 |  | LGPL-3.0-only |
| Hybrid Aquatic | hybrid-aquatic | sì | 0 |  | 1.21.1 | 2026-12-05 |  | LicenseRef-All-Rights-Reserved |
| Create: Hypertubes | hypertube | sì | 0 |  | 1.21.1 | 2026-11-19 |  | Apache-2.0 |
| Integrated Dungeons Arise | integrated-dungeons-arise | sì | 0 |  | 1.21.1 | 2026-10-02 |  | LicenseRef-All-Rights-Reserved |
| Create: Interiors | interiors | sì | 0 |  | 1.21.1 | 2026-01-29 |  | GPL-3.0-or-later |
| Iron's Spells: Incantation | irons-spells-incantation | sì | 0 |  | 1.21.1 | 2026-09-08 |  | MIT |
| IronSable (Create Aeronautics) | ironsable | sì | 0 |  | 1.21.1 | 2026-12-07 |  | LicenseRef-duble |
| Jade Sable Compat | jade-sable-compat | sì | 0 |  | 1.21.1 | 2026-08-19 |  | MIT |
| Just Enough Mekanism Multiblocks | just-enough-mekanism-multiblocks | sì | 0 |  | 1.21.1 | 2026-09-22 |  | MIT |
| KubeJS Create | kubejs-create | sì | 0 |  | 1.21.1 | 2025-11-12 |  | LGPL-3.0-only |
| KubeJS Mekanism | kubejs-mekanism | sì | 0 |  | 1.21.1 | 2025-11-12 |  | LGPL-3.0-only |
| KubeJSable | kubejsable | sì | 0 |  | 1.21.1 | 2026-05-04 |  | MIT |
| Legendary Monsters | legendary-monsters | sì | 0 |  | 1.21.1 | 2026-10-23 |  | LicenseRef-All-Rights-Reserved |
| [Let's Do] Beachparty | lets-do-beachparty | sì | 0 |  | 1.21.1 | 2026-12-13 |  | LicenseRef-custom |
| [Let's Do] BloomingNature | lets-do-bloomingnature | sì | 0 |  | 1.21.1 | 2026-12-10 |  | LicenseRef-Custom |
| [Let's Do] Farm & Charm | lets-do-farm-charm | sì | 0 |  | 1.21.1 | 2026-12-08 |  | LicenseRef-Custom |
| [Let's Do] HerbalBrews | lets-do-herbalbrews | sì | 0 |  | 1.21.1 | 2026-09-19 |  | LicenseRef-custom |
| [Let's Do] Meadow | lets-do-meadow | sì | 0 |  | 1.21.1 | 2026-12-13 |  | LicenseRef-custom |
| [Let's Do] Vinery | lets-do-vinery | sì | 0 |  | 1.21.1 | 2026-10-16 |  | LicenseRef-custom |
| [Let's Do] WilderNature | lets-do-wildernature | sì | 0 |  | 1.21.1 | 2026-11-22 |  | LicenseRef-Custom |
| Linear Bearings Fix | linear-bearings-fix | sì | 0 |  | 1.21.1 | 2026-08-15 |  | Apache-2.0 |
| Malum | malum | sì | 0 |  | 1.21.1 | 2026-01-12 |  | LGPL-3.0-or-later |
| MekaGenJei (Mekanism Generator addon) | mekagenjei-mekanism-generator-addon | sì | 0 |  | 1.21.1 | 2026-09-15 |  | LicenseRef-Ora-Et-Labora-License |
| MekaJadeUpgrades (Mekanism addon) | mekajadeupgrades-mekanism-addon | sì | 0 |  | 1.21.1 | 2026-11-25 |  | MIT |
| Mekanism: Ad Astra Ores | mekanism-ad-astra-ores | sì | 0 |  | 1.21.1 | 2026-10-03 |  | CC-BY-NC-SA-4.0 |
| Mekanism Additions | mekanism-additions | sì | 0 |  | 1.21.1 | 2026-04-10 |  | MIT |
| Mekanism Curios | mekanism-curios | sì | 0 |  | 1.21.1 | 2025-05-31 |  | MIT |
| Mekanism: Ponders | mekanism-ponders | sì | 0 | 114 | 1.21.1 | 2026-10-09 |  | LGPL-3.0-only |
| Mekanism Tools | mekanism-tools | sì | 0 |  | 1.21.1 | 2026-04-10 |  | MIT |
| Mekanism Extra | mekanism_extra | sì | 0 |  | 1.21.1 | 2026-11-06 |  | MIT |
| Miner's Delight | miners-delight | sì | 0 |  | 1.21.1 | 2026-05-27 |  | LicenseRef-All-Rights-Reserved |
| More Mekanism Processing | more-mekanism-processing | sì | 0 |  | 1.21.1 | 2025-03-14 |  | MIT |
| Mowzie's Mobs | mowzies-mobs | sì | 0 |  | 1.21.1 | 2026-04-02 |  | LicenseRef-Mowzies-Mobs-License |
| My Nether's Delight | my-nethers-delight | sì | 0 |  | 1.21.1 | 2026-09-11 |  | LicenseRef-All-Rights-Reserved |
| Nature's Aura | natures-aura | sì | 0 |  | 1.21.1 | 2026-09-04 |  | MIT |
| Neapolitan | neapolitan | sì | 0 |  | 1.21.1 | 2025-10-18 |  | LicenseRef-Abnormals-License |
| No Tree Punching Remastered | no-tree-punching-remastered | sì | 0 |  | 1.21.1 | 2026-06-18 |  | GPL-3.0-only |
| Nourished | nourished | sì | 0 |  | 1.21.1 | 2026-11-24 |  | MIT |
| Create: Numismatics | numismatics | sì | 0 |  | 1.21.1 | 2026-08-27 |  | LGPL-3.0-only |
| Ocean's Delight | oceans-delight | sì | 0 |  | 1.21.1 | 2026-04-17 |  | MIT |
| PneumaticCraft: Repressurized | pneumaticcraft-repressurized | sì | 0 |  | 1.21.1 | 2026-10-29 |  | LGPL-2.1-only |
| Polymorph | polymorph | sì | 0 |  | 1.21.1 | 2026-09-11 |  | LGPL-3.0-or-later |
| Create: Power Grid | power-grid | sì | 0 |  | 1.21.1 | 2026-09-14 |  | Apache-2.0 |
| Pretty In Pink | pretty-in-pink | sì | 0 |  | 1.21.1 | 2026-03-03 |  | MIT |
| Productive Bees | productivebees | sì | 0 |  | 1.21.1 | 2026-01-13 |  | LicenseRef-All-Rights-Reserved |
| Rechiseled: Create | rechiseled-create | sì | 0 |  | 1.21.1 | 2026-06-22 |  | LicenseRef-All-Rights-Reserved |
| Refined Storage - Mekanism Integration | refined-storage-mekanism-integration | sì | 0 |  | 1.21.1 | 2026-10-14 |  | MIT |
| Relics | relics-mod | sì | 0 |  | 1.21.1 | 2026-11-30 |  | LicenseRef-All-Rights-Reserved |
| Rotten Creatures | rottencreatures | sì | 0 |  | 1.21.1 | 2025-06-21 |  | LicenseRef-All-Rights-Reserved |
| Create: Steel armor blocks | sab | sì | 0 |  | 1.21.1 | 2026-04-19 |  | LicenseRef-All-Rights-Reserved |
| Sable & Immersive Engineering Compat | sable-immersive-engineering-compat | sì | 0 |  | 1.21.1 | 2026-07-31 |  | MIT |
| Sable Power Loader Compat | sable-power-loader-compat | sì | 0 |  | 1.21.1 | 2026-10-24 |  | LicenseRef-All-Rights-Reserved |
| Sable: Weighted | sable-weighted | sì | 0 |  | 1.21.1 | 2026-08-27 |  | Unlicense |
| Sable: Physics Compat | sablecompat | sì | 0 |  | 1.21.1 | 2026-04-24 |  | LicenseRef-All-Rights-Reserved |
| Simple Flint Tools | simple-flint-tools | sì | 0 |  | 1.21.1 | 2025-05-09 |  | MIT |
| Simply Swords | simply-swords | sì | 0 |  | 1.21.1 | 2026-08-27 |  | LicenseRef-Custom |
| Aeronautics: simulated copycats | simulated-copycats | sì | 0 |  | 1.21.1 | 2026-08-24 |  | GPL-3.0-or-later |
| Create Slice & Dice | slice-and-dice | sì | 0 |  | 1.21.1 | 2026-09-20 |  | LicenseRef-Custom |
| Species | species | sì | 0 |  | 1.21.1 | 2026-11-24 |  | LicenseRef-All-Rights-Reserved |
| Spelunkery | spelunkery | sì | 0 |  | 1.21.1 | 2026-11-15 |  | LGPL-3.0-only |
| Supplementaries Squared | supplementaries-squared | sì | 0 |  | 1.21.1 | 2026-06-17 |  | LicenseRef-All-Rights-Reserved |
| The Hordes | the-hordes | sì | 0 |  | 1.21.1 | 2026-12-13 |  | LGPL-2.1-only |
| Tips | tips | sì | 0 |  | 1.21.1 | 2026-02-12 |  | LGPL-2.1-only |
| Tough as Mekanism | tough-as-mekanism | sì | 0 |  | 1.21.1 | 2025-08-11 |  | LicenseRef-All-Rights-Reserved |
| Twigs | twigs | sì | 0 |  | 1.21.1 | 2026-06-03 |  | LicenseRef-All-Rights-Reserved |
| Upgrade Aquatic | upgrade-aquatic | sì | 0 |  | 1.21.1 | 2026-09-16 |  | LicenseRef-Abnormals-License |
| Waystones: Sable (Create Aeronautics Addon) | waystones-sable | sì | 0 |  | 1.21.1 | 2026-11-13 |  | MIT |
| Doctor Who: Weeping Angels | weeping-angels | sì | 0 |  | 1.21.1 | 2026-09-24 |  | LicenseRef-Custom |
| When Dungeons Arise | when-dungeons-arise | sì | 0 |  | 1.21.1 | 2025-10-26 |  | LicenseRef-All-Rights-Reserved |
| Xaero Train Map | xaero-train-map | sì | 0 |  | 1.21.1 | 2025-06-27 |  | MIT |
| XNet Gases | xnet-gases | sì | 0 |  | 1.21.1 | 2026-02-01 |  | MIT |
| Zombie Awareness | zombie-awareness | sì | 0 |  | 1.21.1 | 2024-09-17 |  | LicenseRef-All-Rights-Reserved |
| Integrated Patches | integrated-patches | no | 0 |  | 1.21.1 | 2026-11-27 |  | LicenseRef-All-Rights-Reserved |

## PORT (ha 1.21.x) (26)

| Mod | Slug | Esplicito | Dip. | GL | Ultima MC | Aggiornato | Versione 26.4 / nota | Licenza |
|---|---|---|---|---|---|---|---|---|
| playerAnimator | playeranimator | no | 3 |  | 1.21.7 | 2025-12-28 |  | MIT |
| Lodestone | lodestonelib | no | 2 | 51 | 1.21.3 | 2026-01-12 |  | LGPL-3.0-only |
| Accessories | accessories | no | 1 |  | 1.21.10 | 2026-10-16 |  | MIT |
| CERBON's API | cerbons-api | no | 1 |  | 1.21.6 | 2025-06-28 |  | LGPL-3.0-only |
| Trimmed | trimmed | no | 1 |  | 1.21.3 | 2024-11-13 |  | MIT |
| Additional Structures | additional-structures | sì | 0 |  | 1.21.11 | 2025-12-28 |  | LicenseRef-ARR-Expanded |
| Aether Villages | aether-villages | sì | 0 |  | 1.21.3 | 2025-06-07 |  | LicenseRef-All-Rights-Reserved |
| Bosses'Rise | bossesrise | sì | 0 |  | 1.21.3 | 2026-05-21 |  | LicenseRef-All-Rights-Reserved |
| Create: Filters Anywhere | create-filters-anywhere | sì | 0 |  | 1.21.11 | 2026-11-12 |  | AGPL-3.0-only |
| Create: Meta Logistics | create-meta-logistics | sì | 0 |  | 1.21.11 | 2026-10-20 |  | GPL-3.0-or-later |
| Create Stuff 'N Additions | create-stuff-additions | sì | 0 |  | 1.21.5 | 2026-12-03 |  | LicenseRef-All-Rights-Reserved |
| Critters and Companions | critters-and-companions | sì | 0 |  | 1.21.11 | 2026-12-09 |  | LicenseRef-All-Rights-Reserved |
| Deeper and Darker | deeperdarker | sì | 0 |  | 1.21.2 | 2026-12-05 |  | AGPL-3.0-only |
| Create: Direct Chute | direct-chute | sì | 0 |  | 1.21.11 | 2026-02-01 |  | MIT |
| Galosphere | galosphere | sì | 0 |  | 1.21.5 | 2026-06-23 |  | LicenseRef-All-Rights-Reserved |
| L_Ender's Cataclysm | l_enders-cataclysm | sì | 0 |  | 1.21.5 | 2026-09-20 |  | CC-BY-NC-ND-4.0 |
| Luki's Crazy Chambers | lukis-crazy-chambers | sì | 0 |  | 1.21.11 | 2026-01-13 |  | LicenseRef-All-Rights-Reserved |
| Luki's Grand Capitals | lukis-grand-capitals | sì | 0 |  | 1.21.11 | 2026-01-13 |  | LicenseRef-All-Rights-Reserved |
| Luki's Strongholds | lukis-strongholds | sì | 0 |  | 1.21.11 | 2025-12-18 |  | LicenseRef-All-Rights-Reserved |
| Luki's Woodland Mansions | lukis-woodland-mansions | sì | 0 |  | 1.21.11 | 2025-11-16 |  | LicenseRef-All-Rights-Reserved |
| Model Gap Fix | modelfix | sì | 0 |  | 1.21.10 | 2025-10-14 |  | GPL-3.0-only |
| MouseTweaks x Accessories Fix | mousetweaks-x-accessories-fix | sì | 0 |  | 1.21.10 | 2026-06-21 |  | MIT |
| Philips Ruins | philips-ruins | sì | 0 |  | 1.21.11 | 2026-01-11 |  | LicenseRef-All-Rights-Reserved |
| Simple Spears | simple-spears | sì | 0 |  | 1.21.10 | 2025-11-05 |  | LicenseRef-All-Rights-Reserved |
| TorchMaster | torchmaster | sì | 0 |  | 1.21.10 | 2026-09-22 |  | MIT |
| When Dungeons Arise: Seven Seas | when-dungeons-arise-seven-seas | sì | 0 |  | 1.21.10 | 2025-10-24 |  | LicenseRef-All-Rights-Reserved |

## PORT (ha 26.x) (7)

| Mod | Slug | Esplicito | Dip. | GL | Ultima MC | Aggiornato | Versione 26.4 / nota | Licenza |
|---|---|---|---|---|---|---|---|---|
| Create: Dragons Plus | create-dragons-plus | no | 3 | 2 | 26.1.2 | 2026-11-18 |  | LGPL-3.0-or-later |
| oωo (owo-lib) | owo-lib | no | 2 | 1 | 26.2 | 2026-11-18 |  | MIT |
| Chef's Delight - Farmer's Delight Villagers | chefs-delight | sì | 0 |  | 26.3 | 2026-11-09 |  | MIT |
| Create: Enchantment Industry | create-enchantment-industry | sì | 0 |  | 26.1.2 | 2026-11-18 |  | LGPL-3.0-or-later |
| Create: Ultimate Factory | create-ultimate-factory | sì | 0 |  | 26.2 | 2026-09-28 |  | LicenseRef-All-Rights-Reserved |
| NoisiumForked | noisiumforked | sì | 0 |  | 26.2 | 2026-05-30 |  | LGPL-3.0-only |
| Rustic Delight | rustic-delight | sì | 0 |  | 26.3 | 2026-09-17 |  | MIT |

## ATTESA (NeoForge 26.x) (165)

| Mod | Slug | Esplicito | Dip. | GL | Ultima MC | Aggiornato | Versione 26.4 / nota | Licenza |
|---|---|---|---|---|---|---|---|---|
| YUNG's API | yungs-api | no | 12 |  | 26.1.2 | 2026-09-16 | 26.1.2-NeoForge-6.1.3 | LGPL-3.0-only |
| Applied Energistics 2 | ae2 | sì | 6 |  | 26.3 | 2026-12-08 | 26.1.15-beta | LicenseRef-Multiple |
| Bookshelf | bookshelf-lib | no | 6 |  | 26.3 | 2026-09-29 | 26.3.0.4 | LGPL-2.1-only |
| Moonlight Lib | moonlight | no | 5 |  | 26.1.2 | 2026-12-13 | 26.1.2-4.4.5 | LicenseRef-LGPL-with-additional-dependency-clause |
| Puzzles Lib | puzzles-lib | no | 5 |  | 26.3 | 2026-11-25 | 26.3.19 | MPL-2.0 |
| Iceberg | iceberg | no | 4 |  | 26.3 | 2026-12-09 | 1.4.3.2 | CC-BY-NC-ND-4.0 |
| McJtyLib | mcjtylib | no | 4 | 3 | 26.3 | 2026-12-10 | 26.3-11.0.6 | MIT |
| Rhino | rhino | no | 4 |  | 26.1.2 | 2026-07-19 | 2101.2.8-build.91+Rhino-1.21 | MPL-2.0 |
| Sophisticated Core | sophisticated-core | no | 4 |  | 26.3 | 2026-12-10 | 26.2-1.5.46.2537 | LicenseRef-All-Rights-Reserved |
| KubeJS | kubejs | sì | 3 |  | 26.1.2 | 2026-12-11 | 26.1.2-8.0.9+neoforge | LGPL-3.0-only |
| RFTools Base | rftools-base | sì | 3 |  | 26.3 | 2026-12-10 | 26.3-9.0.4 | MIT |
| Cucumber Library | cucumber | no | 3 | 1 | 26.1.2 | 2026-11-05 | 9.0.8 | MIT |
| Lithostitched | lithostitched | no | 3 |  | 26.4 | 2026-12-08 | 2.0.8-neoforge-26.3 | MIT |
| CC: Tweaked | cc-tweaked | sì | 2 | 9 | 26.3 | 2026-11-19 | 1.122.0 | LicenseRef-CCPL |
| Iron's Lib | irons-lib | sì | 2 |  | 26.1.2 | 2026-11-18 | 26.1.2-2.4.0 | LicenseRef-All-Rights-Reserved |
| Refined Storage | refined-storage | sì | 2 |  | 26.1.2 | 2026-06-07 | 3.2.1 | MIT |
| Supplementaries | supplementaries | sì | 2 |  | 26.1.2 | 2026-12-11 | 26.1.2-4.0.4 | LicenseRef-Supplementaries-Team-License |
| Biolith | biolith | no | 2 |  | 26.4 | 2026-11-11 | 3.8.0-beta.2 | LGPL-3.0-only |
| Placebo | placebo | no | 2 |  | 26.1.2 | 2026-10-13 | 26.1.2-10.0.2 | MIT |
| Prism | prism-lib | no | 2 |  | 26.3 | 2026-09-22 | 1.1.3 | CC-BY-NC-ND-4.0 |
| Titanium | titanium | no | 2 |  | 26.1.2 | 2026-12-14 | 26.1.2-4.0.19 | MIT |
| FLIB | flib | sì | 1 |  | 26.1.2 | 2026-09-07 | 26.1.2-0.2.11 | LicenseRef-All-Rights-Reserved |
| Immersive Aircraft | immersive-aircraft | sì | 1 |  | 26.2 | 2026-10-18 | 1.7.0+26.2 | GPL-3.0-only |
| Mystical Agriculture | mystical-agriculture | sì | 1 |  | 26.1.2 | 2026-12-07 | 9.0.12 | MIT |
| Occultism | occultism | sì | 1 |  | 26.3 | 2026-12-14 | 26.3-neoforge-1.272.1 | MIT |
| ShatterLib / OctoLib | shatterbyte-lib | sì | 1 |  | 26.3 | 2026-12-05 | 0.7.0.2+26.1.2 | LicenseRef-All-Rights-Reserved |
| Sophisticated Backpacks | sophisticated-backpacks | sì | 1 |  | 26.3 | 2026-12-11 | 26.3-3.26.29.2294 | LicenseRef-All-Rights-Reserved |
| Sophisticated Storage | sophisticated-storage | sì | 1 |  | 26.3 | 2026-12-11 | 26.2-1.5.139.2276 | LicenseRef-All-Rights-Reserved |
| XNet | xnet | sì | 1 |  | 26.3 | 2026-12-07 | 26.3-10.0.4 | MIT |
| Amendments | amendments | no | 1 |  | 26.1.2 | 2026-12-09 | 26.1.2-3.1.1 | LicenseRef-Supplementaries-Team-License-1.1 |
| Better Library | better-library | no | 1 |  | 26.3 | 2026-10-25 | 2.1.3 | MIT |
| CodxLib | codxlib | no | 1 |  | 26.3 | 2026-11-03 | 1.6.1+neoforge-26.3 | CC-BY-NC-ND-4.0 |
| CoroUtil | coroutil | no | 1 |  | 26.2 | 2026-11-03 | 26.2-1.3.8 | LicenseRef-All-Rights-Reserved |
| Cristel Lib | cristel-lib | no | 1 |  | 26.3 | 2026-09-19 | neoforge-26.3-3.1.13 | CC-BY-NC-ND-4.0 |
| Fragmentum | fragmentum | no | 1 |  | 26.1.2 | 2026-12-06 | 4.1.0 | LicenseRef-Obscuria-Ecosystem |
| Glodium | glodium | no | 1 |  | 26.1.2 | 2026-08-08 | 26.1-1.2-neoforge | MIT |
| Hybrid API [HAPI] | hybrid-api | no | 1 |  | 26.3 | 2026-12-05 | mc26.3-1.2.1-neoforge | MIT |
| libIPN | libipn | no | 1 |  | 26.3 | 2026-09-27 | neoforge-26.1.2-6.9.0 | AGPL-3.0-or-later |
| Library Ferret | library-ferret | no | 1 |  | 26.2 | 2026-10-12 | 5.0.1 | LicenseRef-All-Rights-Reserved |
| Patchouli | patchouli | no | 1 |  | 26.1.2 | 2026-07-10 | 26.1-94-beta | CC-BY-NC-SA-3.0 |
| UnionLib | unionlib | no | 1 |  | 26.2 | 2026-09-06 | 26.2-13.3-NeoForge | LicenseRef-All-Rights-Reserved |
| Valhelsia Core | valhelsia-core | no | 1 |  | 26.2 | 2026-11-23 | 1.1.7 | LicenseRef-Custom |
| AdoraBuild: Structures | adorabuild-structures | sì | 0 |  | 26.3 | 2026-10-15 | 2.12 | LicenseRef-All-Rights-Reserved |
| AdvancedAE | advancedae | sì | 0 |  | 26.1.2 | 2026-08-08 | 26.1.7 | LGPL-3.0-or-later |
| Advancement Plaques | advancement-plaques | sì | 0 |  | 26.3 | 2026-09-22 | 1.7.3 | CC-BY-NC-ND-4.0 |
| AI Improvements: Performance Tuning | ai-improvements | sì | 0 |  | 26.3 | 2026-10-03 | 0.5.5 | LicenseRef-All-Rights-Reserved |
| Alex's Mobs Continued | alexs-mobs-continued | sì | 0 |  | 26.3 | 2026-11-07 | 2.3.0+26.3-neoforge | GPL-3.0-only |
| Alternate Current | alternate-current | sì | 0 |  | 26.4 | 2026-12-08 | neoforge-mc26.3-1.9.0 | MIT |
| AppleSkin | appleskin | sì | 0 |  | 26.3 | 2026-09-17 | 3.0.10+mc26.3 | Unlicense |
| Applied Energistics 2 Wireless Terminals | applied-energistics-2-wireless-terminals | sì | 0 |  | 26.3 | 2026-12-13 | 26.1.4-beta | MIT |
| Aquaculture 2 | aquaculture | sì | 0 |  | 26.3 | 2026-11-15 | 2.11.3 | LicenseRef-All-Rights-Reserved |
| Armor of the Ages | armor-of-the-ages | sì | 0 |  | 26.3 | 2026-10-19 | 1.8.0 | MIT |
| Artifacts | artifacts | sì | 0 |  | 26.1.2 | 2026-11-23 | 15.1.3 | MIT |
| AttributeFix | attributefix | sì | 0 |  | 26.3 | 2026-09-25 | 26.3.0.1 | LGPL-2.1-only |
| Pufferfish's Attributes | attributes | sì | 0 |  | 26.3 | 2026-11-23 | 0.8.4 | LGPL-3.0-only |
| Awesome Dungeon Ocean | awesome-dungeon-edition-ocean | sì | 0 |  | 26.2 | 2026-10-12 | 4.0.1 | LicenseRef-All-Rights-Reserved |
| Battle Towers | battle-towers | sì | 0 |  | 26.2 | 2026-09-09 | 1.3.0+mod | GPL-2.0-or-later |
| Better Advancements | better-advancements | sì | 0 |  | 26.3 | 2026-10-23 | 0.6.0.81 | LicenseRef-Dont-Be-a-Jerk |
| Better Combat | better-combat | sì | 0 |  | 26.3 | 2026-09-17 | 3.2.2+26.3-neoforge | LicenseRef-All-Rights-Reserved |
| BetterF3 | betterf3 | sì | 0 |  | 26.3 | 2026-10-04 | 20.0.0 | MIT |
| Bloxy's Structures | bloxys-structures | sì | 0 |  | 26.2 | 2026-11-12 | 1.18 | MIT |
| Bronze | bronze | sì | 0 |  | 26.1.2 | 2026-10-24 | 2.3.0+26.1.x | GPL-3.0-only |
| Comforts | comforts | sì | 0 |  | 26.2 | 2026-06-22 | 16.0.0+26.2 | LGPL-3.0-or-later |
| Create: Flight Control | create-flight-control | sì | 0 | 43 | 26.3 | 2026-11-20 | 0.8.4b | LicenseRef-All-Rights-Reserved |
| ChoiceTheorem's Overhauled Village | ct-overhaul-village | sì | 0 |  | 26.3 | 2026-11-08 | 4.2.2b | CC-BY-NC-ND-4.0 |
| Cut Through | cut-through | sì | 0 |  | 26.3 | 2026-09-23 | 26.3.0 | MPL-2.0 |
| Effortless Building | effortless-building | sì | 0 |  | 26.3 | 2026-10-10 | 4.3 | LGPL-3.0-only |
| Enchantment Descriptions | enchantment-descriptions | sì | 0 |  | 26.3 | 2026-09-27 | 26.3.0.2 | LGPL-2.1-only |
| Ender IO | enderio | sì | 0 |  | 26.1.2 | 2026-11-15 | v9.0.7-alpha | Unlicense |
| Epic Knights: Shields Armor and Weapons | epic-knights-shields-armor-and-weapons | sì | 0 |  | 26.3 | 2026-12-12 | 10.19 | LicenseRef-All-Rights-Reserved |
| Explorer's Compass | explorers-compass | sì | 0 |  | 26.3 | 2026-10-04 | 26.3-3.3.2-neoforge | CC-BY-NC-SA-4.0 |
| Explorify | explorify | sì | 0 |  | 26.3 | 2026-11-08 | v1.6.6 | LicenseRef-All-Rights-Reserved |
| Extended AE | extended-ae | sì | 0 |  | 26.1.2 | 2026-08-08 | 26.1-1.0.3-neoforge | LGPL-3.0-or-later |
| Falling Leaves (NeoForge/Forge) | fallingleavesforge | sì | 0 |  | 26.3 | 2026-10-17 | 26.3-3.1.1-beta | LGPL-3.0-only |
| FastFurnace | fastfurnace | sì | 0 |  | 26.1.2 | 2026-06-19 | 26.1.2-10.0.0 | LicenseRef-All-Rights-Reserved |
| FastSuite | fastsuite | sì | 0 |  | 26.1.2 | 2026-06-19 | 26.1.2-7.0.0 | LicenseRef-All-Rights-Reserved |
| Forbidden and Arcanus  | forbidden-arcanus | sì | 0 |  | 26.2 | 2026-11-23 | 2.8.0 | LicenseRef-All-Rights-Reserved |
| FramedBlocks | framedblocks | sì | 0 |  | 26.1.2 | 2026-10-11 | 11.4.0 | LGPL-3.0-only |
| Functional Storage | functional-storage | sì | 0 |  | 26.1.2 | 2026-11-29 | 26.1-1.6.6 | MIT |
| Get It Together, Drops! | get-it-together-drops | sì | 0 |  | 26.3 | 2026-10-03 | v1.5.2 | MIT |
| Guard Villagers | guard-villagers | sì | 0 |  | 26.3 | 2026-12-05 | 5.0.1 | LicenseRef-Custom |
| Hopo Better Mineshaft | hopo-better-mineshaft | sì | 0 |  | 26.3 | 2026-09-29 | 1.3.8 | LGPL-3.0-or-later |
| Hopo Better Ruined Portals | hopo-better-ruined-portals | sì | 0 |  | 26.3 | 2026-09-29 | 1.5.2 | LGPL-3.0-only |
| Hopo Better Underwater Ruins | hopo-better-underwater-ruins | sì | 0 |  | 26.3 | 2026-09-29 | 1.2.9 | LGPL-3.0-or-later |
| Immersive Armors | immersive-armors | sì | 0 |  | 26.3 | 2026-11-28 | 1.8.3+26.3 | GPL-3.0-only |
| Immersive Machinery | immersive-machinery | sì | 0 |  | 26.2 | 2026-10-10 | 0.2.3+26.2 | GPL-3.0-or-later |
| Improved Village Placement | improved-village-placement | sì | 0 |  | 26.2 | 2026-07-10 | 1.2.0-neoforge-26.2 | MIT |
| Incendium Legacy | incendium | sì | 0 |  | 26.3 | 2026-10-12 | 5.5.4+26.3 | LicenseRef-Stardust-Labs-License |
| Industrial Foregoing | industrial-foregoing | sì | 0 |  | 26.1.2 | 2026-12-14 | 26.1.2-3.7.3 | MIT |
| Inventory Profiles Next | inventory-profiles-next | sì | 0 |  | 26.3 | 2026-09-27 | neoforge-26.3-2.3.8 | AGPL-3.0-or-later |
| Iron Furnaces | iron-furnaces | sì | 0 |  | 26.1.2 | 2026-06-25 | 4.4.2 | Apache-2.0 |
| Iron Jetpacks | iron-jetpacks | sì | 0 |  | 26.1.2 | 2026-12-08 | 9.0.4 | MIT |
| Item Borders | item-borders | sì | 0 |  | 26.3 | 2026-09-22 | 1.3.3 | CC-BY-NC-ND-4.0 |
| Item Highlighter | item-highlighter | sì | 0 |  | 26.3 | 2026-09-22 | 1.2.3 | CC-BY-NC-ND-4.0 |
| Jade Addons (Neo/Forge) | jade-addons-forge | sì | 0 |  | 26.1.2 | 2026-10-04 | 26.0.2+neoforge | LicenseRef-All-Rights-Reserved |
| Just Enough Effect Descriptions (JEED) | just-enough-effect-descriptions-jeed | sì | 0 |  | 26.1.2 | 2026-11-13 | 26.1.2-2.5.3 | LicenseRef-All-Rights-Reserved |
| Just Enough Resources (JER) | just-enough-resources-jer | sì | 0 |  | 26.3 | 2026-11-05 | 1.11.0.64 | LicenseRef-Dont-Be-a-Jerk |
| Just Enough Breeding (JEBr) | justenoughbreeding | sì | 0 |  | 26.3 | 2026-10-10 | 3.4.1 | MIT |
| Leaves Be Gone | leaves-be-gone | sì | 0 |  | 26.3 | 2026-09-26 | 26.3.0 | MPL-2.0 |
| Legendary Tooltips | legendary-tooltips | sì | 0 |  | 26.3 | 2026-09-22 | 1.6.3 | CC-BY-NC-ND-4.0 |
| LootJS: KubeJS Addon | lootjs | sì | 0 |  | 26.1.2 | 2026-08-03 | 26.1.2-4.0.0+neoforge | LGPL-3.0-only |
| Macaw's Bridges | macaws-bridges | sì | 0 |  | 26.3 | 2026-09-29 | 3.1.2 | LicenseRef-All-Rights-Reserved |
| Macaw's Doors | macaws-doors | sì | 0 |  | 26.3 | 2026-09-29 | 1.1.5 | MIT |
| Macaw's Fences and Walls | macaws-fences-and-walls | sì | 0 |  | 26.3 | 2026-09-29 | 1.2.1 | MIT |
| Macaw's Furniture | macaws-furniture | sì | 0 |  | 26.3 | 2026-09-29 | 3.4.2 | LicenseRef-All-Rights-Reserved |
| Macaw's Lights and Lamps | macaws-lights-and-lamps | sì | 0 |  | 26.3 | 2026-09-29 | 1.1.5 | LicenseRef-All-Rights-Reserved |
| Macaw's Paintings | macaws-paintings | sì | 0 |  | 26.3 | 2026-09-29 | 1.1.0 | LicenseRef-All-Rights-Reserved |
| Macaw's Paths and Pavings | macaws-paths-and-pavings | sì | 0 |  | 26.3 | 2026-09-29 | 1.1.1 | MIT |
| Macaw's Roofs | macaws-roofs | sì | 0 |  | 26.3 | 2026-09-29 | 2.3.2 | LicenseRef-All-Rights-Reserved |
| Macaw's Stairs | macaws-stairs | sì | 0 |  | 26.3 | 2026-09-29 | 1.0.2 | LicenseRef-All-Rights-Reserved |
| Macaw's Trapdoors | macaws-trapdoors | sì | 0 |  | 26.3 | 2026-09-29 | 1.1.5 | MIT |
| Macaw's Windows | macaws-windows | sì | 0 |  | 26.3 | 2026-11-14 | 2.4.3 | LicenseRef-All-Rights-Reserved |
| Medieval Buildings [End Edition] | medieval-buildings-end-edition | sì | 0 |  | 26.1.2 | 2026-06-16 | 1.2.1 | LicenseRef-All-Rights-Reserved |
| Medieval Buildings [Nether Edition] | medieval-buildings-nether-edition | sì | 0 |  | 26.1.2 | 2026-04-20 | 1.2.1 | LicenseRef-All-Rights-Reserved |
| ME Requester | merequester | sì | 0 |  | 26.1.2 | 2026-11-20 | 26.1.2-1.5.2+neoforge | LGPL-3.0-only |
| MNS - Moog's Nether Structures | mns-moogs-nether-structures | sì | 0 |  | 26.3 | 2026-12-11 | 3.2.1 | LGPL-3.0-only |
| ModernFix | modernfix | sì | 0 |  | 26.1.2 | 2026-11-28 | 5.27.27+mc26.1.2 | LGPL-3.0-only |
| Mutant Monsters | mutant-monsters | sì | 0 |  | 26.3 | 2026-12-06 | 26.1.4 | AGPL-3.0-only |
| Mystical Agradditions | mystical-agradditions | sì | 0 |  | 26.1.2 | 2026-12-08 | 9.0.5 | MIT |
| Naturalist | naturalist | sì | 0 | 1 | 26.3 | 2026-10-22 | 2.0.7+26.2-neoforge | LicenseRef-Custom |
| Nature's Compass | natures-compass | sì | 0 |  | 26.3 | 2026-10-04 | 26.3-3.3.1-neoforge | CC-BY-NC-SA-4.0 |
| Nullscape | nullscape | sì | 0 |  | 26.3 | 2026-09-28 | 2.0.1+26.3 | LicenseRef-Stardust-Labs-License |
| Nyf's Spiders | nyfs-spiders | sì | 0 |  | 26.1 | 2026-09-29 | 3.0.1 | LGPL-2.1-only |
| Open Parties and Claims | open-parties-and-claims | sì | 0 |  | 26.3 | 2026-11-30 | neoforge-26.3-0.34.1 | LGPL-3.0-only |
| Oritech | oritech | sì | 0 |  | 26.1.2 | 2026-12-09 | 2.0.0-exp17 | CC-BY-4.0 |
| Overflowing Bars | overflowing-bars | sì | 0 |  | 26.3 | 2026-09-26 | 26.3.0 | MPL-2.0 |
| Pick Up Notifier | pick-up-notifier | sì | 0 |  | 26.3 | 2026-09-23 | 26.3.0 | MPL-2.0 |
| Powah! | powah | sì | 0 |  | 26.3 | 2026-11-11 | 9.0.0-alpha-neoforge | LGPL-3.0-only |
| Primity | primity | sì | 0 |  | 26.3 | 2026-11-14 | 0.3.0-beta.2+26.3-neoforge | LicenseRef-Tonis-MMC-License |
| Re:Avaritia | re-avaritia | sì | 0 |  | 26.3 | 2026-12-07 | 1.4.5+neoforge-26.3 | MIT |
| Refined Storage - Curios Integration | refined-storage-curios-integration | sì | 0 |  | 26.1.2 | 2026-04-26 | 2.0.1 | MIT |
| Repurposed Structures - Neoforge/Forge | repurposed-structures-forge | sì | 0 |  | 26.3 | 2026-12-12 | 7.8.6+26.3-neoforge | LGPL-3.0-only |
| RFTools Utility | rftools-utility | sì | 0 |  | 26.3 | 2026-12-10 | 26.3-10.0.3 | MIT |
| Simple Storage Network | simple-storage-network | sì | 0 |  | 26.1.2 | 2026-08-23 | 26.1.2-1.13.2 | LicenseRef-All-Rights-Reserved |
| Pufferfish's Skills | skills | sì | 0 |  | 26.3 | 2026-10-08 | 0.19.2 | LicenseRef-Custom |
| Sophisticated Backpacks Create Integration | sophisticated-backpacks-create-integration | sì | 0 |  | 26.3 | 2026-10-30 | 26.3-0.1.10.199 | LicenseRef-All-Rights-Reserved |
| Sophisticated Storage Create Integration | sophisticated-storage-create-integration | sì | 0 |  | 26.2 | 2026-11-30 | 26.1.2-0.1.16.189 | LicenseRef-All-Rights-Reserved |
| Sparse Structures | sparsestructures | sì | 0 |  | 26.3 | 2026-10-03 | 3.1.5 | MIT |
| Storage Drawers | storagedrawers | sì | 0 |  | 26.3 | 2026-10-11 | 26.3.0.2+neoforge | MIT |
| Structory | structory | sì | 0 |  | 26.3 | 2026-09-24 | 1.3.18+26.3 | LicenseRef-Stardust-Labs-License |
| Subtle Effects | subtle-effects | sì | 0 |  | 26.3 | 2026-12-04 | 1.15.3 | LicenseRef-All-Rights-Reserved |
| Summoning Rituals | summoningrituals | sì | 0 |  | 26.1.2 | 2026-12-05 | 26.1.2-3.15.1+neoforge | LicenseRef-All-Rights-Reserved |
| Super Factory Manager | super-factory-manager | sì | 0 |  | 26.1.2 | 2026-07-04 | 4.34.0 | MPL-2.0 |
| Tectonic | tectonic | sì | 0 |  | 26.3 | 2026-12-09 | 3.1.0+beta3-neoforge-26.3 | MIT |
| Terralith | terralith | sì | 0 |  | 26.3 | 2026-09-27 | 2.6.5+26.3 | LicenseRef-Stardust-Labs-License |
| The Bumblezone - NeoForge/Forge | the-bumblezone | sì | 0 | 1 | 26.1.2 | 2026-12-01 | 7.19.9+26.1.2-neoforge | LicenseRef-All-Rights-Reserved |
| The Lost Castle | the-lost-castle | sì | 0 |  | 26.1.2 | 2026-05-10 | 2.1.1 | LGPL-3.0-only |
| The Undergarden | the-undergarden | sì | 0 |  | 26.1.2 | 2026-08-24 | 0.9.8 | MIT |
| Towns and Towers | towns-and-towers | sì | 0 |  | 26.3 | 2026-10-27 | 1.13.13 | CC-BY-NC-SA-4.0 |
| Traveler's Titles | travelers-titles | sì | 0 |  | 26.1.2 | 2026-06-24 | 26.1.2-NeoForge-6.1.0 | LGPL-3.0-only |
| Vic's Point Blank | vics-point-blank | sì | 0 | 3 | 26.1.2 | 2026-09-11 | 2.2.0 | LicenseRef-All-Rights-Reserved |
| Visuality: Reforged | visuality-forge | sì | 0 |  | 26.3 | 2026-11-18 | 3.0.0 | MIT |
| Xaero's Minimap & World Map - Waystones Compatibility | xaeros-minimap-world-map-waystones-compatibility-forge | sì | 0 |  | 26.1.2 | 2026-04-24 | 2.1.0 | LicenseRef-All-Rights-Reserved |
| YUNG's Better Desert Temples | yungs-better-desert-temples | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-5.1.1 | LGPL-3.0-only |
| YUNG's Better Dungeons | yungs-better-dungeons | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-6.1.1 | LGPL-3.0-only |
| YUNG's Better End Island | yungs-better-end-island | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-4.1.0 | LGPL-3.0-only |
| YUNG's Better Jungle Temples | yungs-better-jungle-temples | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-4.1.1 | LGPL-3.0-only |
| YUNG's Better Mineshafts | yungs-better-mineshafts | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-6.1.1 | LGPL-3.0-only |
| YUNG's Better Nether Fortresses | yungs-better-nether-fortresses | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-4.1.1 | LGPL-3.0-only |
| YUNG's Better Ocean Monuments | yungs-better-ocean-monuments | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-5.1.1 | LGPL-3.0-only |
| YUNG's Better Strongholds | yungs-better-strongholds | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-6.1.1 | LGPL-3.0-only |
| YUNG's Better Witch Huts | yungs-better-witch-huts | sì | 0 |  | 26.1.2 | 2026-09-10 | 26.1.2-NeoForge-5.1.1 | LGPL-3.0-only |
| YUNG's Bridges | yungs-bridges | sì | 0 |  | 26.1.2 | 2026-06-24 | 26.1.2-NeoForge-6.1.0 | LGPL-3.0-only |
| YUNG's Extras | yungs-extras | sì | 0 |  | 26.1.2 | 2026-06-24 | 26.1.2-NeoForge-6.1.0 | LGPL-3.0-only |
| Better Advanced Tooltips | better-advanced-tooltips | no | 0 |  | 26.3 | 2026-10-12 | 2603.1.1-build.13 | MIT |

## SOLO-FABRIC (1)

| Mod | Slug | Esplicito | Dip. | GL | Ultima MC | Aggiornato | Versione 26.4 / nota | Licenza |
|---|---|---|---|---|---|---|---|---|
| Enderscape | enderscape | sì | 0 |  | 26.4 | 2026-12-09 | 3.0.7+mc26.4 | LicenseRef-Enderscape-Mod-License |

## MANUALE (5)

| Mod | Slug | Esplicito | Dip. | GL | Ultima MC | Aggiornato | Versione 26.4 / nota | Licenza |
|---|---|---|---|---|---|---|---|---|
| ftb-library | ftb-library | sì | 3 |  | ? |  |  | see FTB maven |
| ftb-teams | ftb-teams | sì | 1 |  | ? |  |  | see FTB maven |
| Antique Atlas | antique-atlas | sì | 0 |  | ? |  |  | GPL-3.0-only |
| ftb-quests | ftb-quests | sì | 0 |  | ? |  |  | see FTB maven |
| ftb-xmod-compat | ftb-xmod-compat | sì | 0 |  | ? |  |  | see FTB maven |

## BUMP (104)

| Mod | Slug | Esplicito | Dip. | GL | Ultima MC | Aggiornato | Versione 26.4 / nota | Licenza |
|---|---|---|---|---|---|---|---|---|
| Architectury API | architectury-api | sì | 31 |  | 26.4 | 2026-12-14 | 23.2.3+neoforge | LGPL-3.0-only |
| Geckolib | geckolib | no | 23 |  | 26.4 | 2026-12-10 | 5.6-alpha-1 | MIT |
| Curios API | curios | no | 17 |  | 26.4 | 2026-12-14 | 18.0.0-beta.2+26.4 | LGPL-3.0-or-later |
| Balm | balm | no | 10 |  | 26.4 | 2026-12-11 | 26.4.0.3+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| Cloth Config API | cloth-config | no | 8 |  | 26.4 | 2026-12-13 | 26.4.173+neoforge | LGPL-3.0-only |
| GuideME | guideme | no | 8 | 4 | 26.4 | 2026-12-12 | 26.4.1-alpha | LicenseRef-Multiple-OSS-Licenses |
| SuperMartijn642's Config Lib | supermartijn642s-config-lib | no | 8 |  | 26.4 | 2026-12-08 | 1.1.8-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| SuperMartijn642's Core Lib | supermartijn642s-core-lib | no | 8 |  | 26.4 | 2026-12-13 | 1.1.28-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Prickle | prickle | no | 6 |  | 26.4 | 2026-12-10 | 26.4.0.1 | LGPL-2.1-only |
| Resourceful Lib | resourceful-lib | no | 5 | 1 | 26.4 | 2026-12-12 | 7.0.0 | MIT |
| Just Enough Items (JEI) | jei | sì | 4 |  | 26.4 | 2026-12-14 | 32.4.0.8 | MIT |
| Fusion (Connected Textures) | fusion-connected-textures | no | 4 |  | 26.4 | 2026-12-14 | 1.3.17-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Fzzy Config | fzzy-config | no | 4 |  | 26.4 | 2026-12-09 | 0.7.7+26.4+neoforge | LicenseRef-TDL-M |
| Resourceful Config | resourceful-config | no | 4 |  | 26.4 | 2026-12-10 | 7.0.0 | MIT |
| YetAnotherConfigLib (YACL) | yacl | no | 4 |  | 26.4 | 2026-12-09 | 3.9.12+26.4-neoforge | LGPL-3.0-or-later |
| GlitchCore | glitchcore | no | 3 |  | 26.4 | 2026-12-13 | 26.3.0.0.6 | LicenseRef-All-Rights-Reserved |
| Modonomicon | modonomicon | no | 3 |  | 26.4 | 2026-12-14 | 26.4-2.28.0 | MIT AND CC-BY-4.0 |
| Moog's Structure Lib (moogs_structures) | moogs-structure-lib | no | 3 |  | 26.4 | 2026-12-10 | 4.1.1-neoforge-26.4 | LGPL-3.0-only |
| Formations (Structure Library) | formations | sì | 2 |  | 26.4 | 2026-12-08 | 1.0.4-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Jade 🔍 | jade | sì | 2 |  | 26.4 | 2026-12-09 | 26.4.1+neoforge | CC-BY-NC-SA-4.0 |
| Rechiseled | rechiseled | sì | 2 |  | 26.4 | 2026-12-14 | 1.3.0-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Waystones | waystones | sì | 2 |  | 26.4 | 2026-12-08 | 26.4.0.1+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| Athena | athena-ctm | no | 2 |  | 26.4 | 2026-12-14 | 4.9.0 | MIT |
| Integrated API | integrated-api | no | 2 |  | 26.4 | 2026-12-13 | 1.10.1 | AGPL-3.0-only |
| SmartBrainLib | smartbrainlib | no | 2 |  | 26.4 | 2026-12-10 | 2.0.3 | MPL-2.0 |
| [ETF] Entity Texture Features | entitytexturefeatures | sì | 1 |  | 26.4 | 2026-12-09 | 7.2.9-neoforge-26.4 | LGPL-3.0-only |
| GraveStone Mod | gravestone-mod | sì | 1 |  | 26.4 | 2026-12-08 | neoforge-1.0.42+26.4 | LicenseRef-All-Rights-Reserved |
| Mouse Tweaks | mouse-tweaks | sì | 1 |  | 26.4 | 2026-12-10 | 26.4-2.32-neoforge | BSD-3-Clause |
| Tom's Simple Storage Mod | toms-storage | sì | 1 |  | 26.4 | 2026-12-12 | 26.4-2.13.0 | MIT |
| Xaero's World Map | xaeros-world-map | sì | 1 | 3 | 26.4 | 2026-12-13 | neoforge-26.4-1.47.6 | LicenseRef-All-Rights-Reserved |
| Almanac | almanac | no | 1 |  | 26.4 | 2026-12-08 | 1.26.11.1 | LGPL-3.0-only |
| AzureLib | azurelib | no | 1 |  | 26.4 | 2026-12-08 | 4.1.12 | MIT |
| Collective | collective | no | 1 |  | 26.4 | 2026-12-14 | 26.4.0-8.98-fabric+forge+neo | LicenseRef-All-Rights-Reserved |
| CreativeCore | creativecore | no | 1 |  | 26.4 | 2026-12-14 | 2.14.26 | LGPL-3.0-only |
| JamLib | jamlib | no | 1 |  | 26.4 | 2026-12-09 | 2.3.3+26.4.x | MIT |
| Searchables | searchables | no | 1 |  | 26.4 | 2026-12-10 | 1.0.1 | MIT |
| TerraBlender | terrablender | no | 1 |  | 26.4 | 2026-12-12 | 26.3.0.0.10 | LGPL-3.0-only |
| 3D Skin Layers | 3dskinlayers | sì | 0 |  | 26.4 | 2026-12-09 | 1.12.0 | LicenseRef-tr7zw-Protective-License |
| Advanced Netherite | advanced-netherite | sì | 0 |  | 26.4 | 2026-12-13 | neoforge-2.4.5-mc26.4 | LicenseRef-Custom |
| AmbientSounds | ambientsounds | sì | 0 |  | 26.4 | 2026-12-11 | 6.3.12 | LGPL-3.0-only |
| BadOptimizations | badoptimizations | sì | 0 |  | 26.4 | 2026-12-08 | 3.0.2 | ISC |
| Biomes O' Plenty | biomes-o-plenty | sì | 0 |  | 26.4 | 2026-12-13 | 26.3.0.0.31 | LicenseRef-All-Rights-Reserved |
| Building Wands | building-wands | sì | 0 |  | 26.4 | 2026-12-10 | 3.3.5_release_neoforge_26.4 | Apache-2.0 |
| Chat Heads | chat-heads | sì | 0 |  | 26.4 | 2026-12-09 | 1.3.4 | MPL-2.0 |
| Chunk Loaders | chunk-loaders | sì | 0 |  | 26.4 | 2026-12-08 | 1.2.9-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Chunky | chunky | sì | 0 |  | 26.4 | 2026-12-12 | 1.5.120 | GPL-3.0-only |
| Clumps | clumps | sì | 0 |  | 26.4 | 2026-12-09 | 26.4.1 | MIT |
| Connected Glass | connected-glass | sì | 0 |  | 26.4 | 2026-12-08 | 1.1.14-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Construction Sticks | construction-sticks | sì | 0 |  | 26.4 | 2026-12-09 | 6.0.0 | MIT |
| Controlling | controlling | sì | 0 |  | 26.4 | 2026-12-10 | 26.4.3 | MIT |
| Cooking for Blockheads | cooking-for-blockheads | sì | 0 |  | 26.4 | 2026-12-08 | 26.4.0.1+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| Crafting Tweaks | crafting-tweaks | sì | 0 |  | 26.4 | 2026-12-08 | 26.4.0.1+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| Crash Assistant | crash-assistant | sì | 0 | 1 | 26.4 | 2026-12-10 | 1.11.15 | LicenseRef-LicenseRef-KostromDan-MML-1.1.3 |
| Default Options | default-options | sì | 0 |  | 26.4 | 2026-12-08 | 26.4.0.1+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| Double Doors | double-doors | sì | 0 |  | 26.4 | 2026-12-11 | 26.4.0-7.5-fabric+forge+neo | LicenseRef-All-Rights-Reserved |
| Dungeons and Taverns | dungeons-and-taverns | sì | 0 |  | 26.4 | 2026-11-18 | 6.2.0+mod | LicenseRef-All-Rights-Reserved |
| Dungeons and Taverns Ancient City Overhaul | dungeons-and-taverns-ancient-city-overhaul | sì | 0 |  | 26.4 | 2026-12-09 | 4.1+mod | LicenseRef-All-Rights-Reserved |
| Dungeons and Taverns Ocean Monument Overhaul | dungeons-and-taverns-ocean-monument-overhaul | sì | 0 |  | 26.4 | 2026-09-17 | 2.3+mod | LicenseRef-All-Rights-Reserved |
| Dungeons and Taverns Pillager Outpost Overhaul | dungeons-and-taverns-pillager-outpost-overhaul | sì | 0 |  | 26.4 | 2026-09-19 | 3.4.2+mod | LicenseRef-All-Rights-Reserved |
| Dungeons and Taverns Stronghold Overhaul | dungeons-and-taverns-stronghold-overhaul | sì | 0 |  | 26.4 | 2026-12-09 | 3.1+mod | LicenseRef-All-Rights-Reserved |
| Dungeons and Taverns Woodland Mansion Overhaul | dungeons-and-taverns-woodland-mansion-overhaul | sì | 0 |  | 26.4 | 2026-09-19 | 2.2.1+mod | LicenseRef-All-Rights-Reserved |
| Durability Tooltip | durability-tooltip | sì | 0 |  | 26.4 | 2026-12-08 | 1.2.0-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Dynamic FPS | dynamic-fps | sì | 0 |  | 26.4 | 2026-12-13 | 3.11.12 | MIT |
| Ecologics | ecologics | sì | 0 |  | 26.4 | 2026-12-14 | 2.8.1-NeoFab | LicenseRef-Multiple |
| [EMF] Entity Model Features | entity-model-features | sì | 0 |  | 26.4 | 2026-12-09 | 3.3.16-neoforge-26.4 | LGPL-3.0-only |
| Entity Culling | entityculling | sì | 0 |  | 26.4 | 2026-12-08 | 1.12.3 | LicenseRef-tr7zw-Protective-License |
| FallingTree | fallingtree | sì | 0 |  | 26.4 | 2026-12-10 | 26.4-26.4.0.2 | LGPL-3.0-only |
| Farming for Blockheads | farming-for-blockheads | sì | 0 |  | 26.4 | 2026-12-08 | 26.4.0.1+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| FerriteCore | ferrite-core | sì | 0 |  | 26.4 | 2026-03-24 | 9.0.0-neoforge | MIT |
| Formations Nether | formations-nether | sì | 0 |  | 26.4 | 2026-09-11 | 1.0.5b-mc1.21+ | LicenseRef-All-Rights-Reserved |
| Formations Overworld | formations-overworld | sì | 0 |  | 26.4 | 2026-09-16 | 1.0.5c-mc1.21+ | LicenseRef-All-Rights-Reserved |
| Friends&Foes (Forge/NeoForge) | friends-and-foes-forge | sì | 0 |  | 26.4 | 2026-12-09 | neoforge-5.0.7+mc26.4 | CC-BY-NC-ND-4.0 |
| Item Collectors | item-collectors | sì | 0 |  | 26.4 | 2026-12-08 | 1.1.12-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Just Enough Professions (JEP) | just-enough-professions-jep | sì | 0 |  | 26.4 | 2026-12-09 | 14.0.0 | MIT |
| Just Hammers | just-hammers | sì | 0 |  | 26.4 | 2026-12-11 | 26.4.0.1 | GPL-3.0-only |
| KleeSlabs | kleeslabs | sì | 0 |  | 26.4 | 2026-12-08 | 26.4.0.1+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| Ksyxis | ksyxis | sì | 0 |  | 26.4 | 2026-10-08 | 1.4.6 | MIT |
| Lithium | lithium | sì | 0 |  | 26.4 | 2026-12-08 | mc26.4-0.27.0-neoforge | LGPL-3.0-only |
| Let Me Despawn | lmd | sì | 0 |  | 26.4 | 2026-12-08 | 1.26.11.1 | LGPL-3.0-only |
| Lootr | lootr | sì | 0 |  | 26.4 | 2026-12-13 | 1.26.43.126 | LicenseRef-All-Rights-Reserved |
| MES - Moog's End Structures | mes-moogs-end-structures | sì | 0 |  | 26.4 | 2026-12-09 | 2.2.1 | LGPL-3.0-only |
| MVS - Moog's Voyager Structures | moogs-voyager-structures | sì | 0 |  | 26.4 | 2026-12-09 | 5.2.1 | MIT |
| More Culling | moreculling | sì | 0 |  | 26.4 | 2026-12-09 | 1.10.0-beta.1 | GPL-3.0-only |
| NetherPortalFix | netherportalfix | sì | 0 |  | 26.4 | 2026-12-08 | 26.4.0.1+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| No Chat Reports | no-chat-reports | sì | 0 |  | 26.4 | 2026-12-13 | NeoForge-MC26.4-v2.22.0 | WTFPL |
| Not Enough Animations | not-enough-animations | sì | 0 |  | 26.4 | 2026-12-09 | 1.12.8 | LicenseRef-tr7zw-Protective-License |
| Packet Fixer | packet-fixer | sì | 0 |  | 26.4 | 2026-12-09 | 3.3.7 | MIT |
| Particle Core | particle-core | sì | 0 |  | 26.4 | 2026-12-09 | 0.3.3+26.4+neoforge | MIT |
| Ping Wheel | ping-wheel | sì | 0 |  | 26.4 | 2026-12-10 | 1.12.1 | MIT |
| RightClickHarvest | rightclickharvest | sì | 0 |  | 26.4 | 2026-12-09 | 4.7.2+26.4.x | MIT |
| Serene Seasons | serene-seasons | sì | 0 |  | 26.4 | 2026-12-13 | 26.1.2.0.13 | LicenseRef-All-Rights-Reserved |
| Shulker Box Tooltip | shulkerboxtooltip | sì | 0 |  | 26.4 | 2026-12-11 | 5.4.4+26.4-neoforge | MIT |
| Simple Magnets | simple-magnets | sì | 0 |  | 26.4 | 2026-12-14 | 1.1.12.2-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| Simple Voice Chat | simple-voice-chat | sì | 0 |  | 26.4 | 2026-12-12 | neoforge-2.6.28+26.4 | LicenseRef-All-Rights-Reserved |
| Sound Physics Remastered | sound-physics-remastered | sì | 0 |  | 26.4 | 2026-12-10 | neoforge-1.5.4+26.4 | GPL-3.0-only |
| spark | spark | sì | 0 |  | 26.4 | 2026-12-10 | 1.10.201-neoforge | GPL-3.0-only |
| Structure Layout Optimizer | structure-layout-optimizer | sì | 0 |  | 26.4 | 2026-12-10 | 1.1.6+26.4-neoforge | MIT |
| Tough As Nails | tough-as-nails | sì | 0 |  | 26.4 | 2026-12-13 | 21.11.0.13 | LicenseRef-All-Rights-Reserved |
| Trash Cans | trash-cans | sì | 0 |  | 26.4 | 2026-12-08 | 1.1.2-neoforge-mc26.4 | LicenseRef-All-Rights-Reserved |
| TrashSlot | trashslot | sì | 0 |  | 26.4 | 2026-12-08 | 26.4.0.1+neoforge-26.4 | LicenseRef-All-Rights-Reserved |
| Trek | trek | sì | 0 |  | 26.4 | 2026-12-14 | B0.6.2.2+mod | MIT |
| Xaero's Minimap | xaeros-minimap | sì | 0 |  | 26.4 | 2026-12-13 | neoforge-26.4-26.6.5 | LicenseRef-All-Rights-Reserved |
| Kotlin for Forge | kotlin-for-forge | no | 0 |  | 26.4 | 2026-12-10 | 6.6.0 | LGPL-2.1-only |
| MezzConfig | mezzconfig | no | 0 |  | 26.4 | 2026-12-14 | 0.7.4 | MIT |

## RIMUOVERE (2)

| Mod | Slug | Esplicito | Dip. | GL | Ultima MC | Aggiornato | Versione 26.4 / nota | Licenza |
|---|---|---|---|---|---|---|---|---|
| VulkanModNeoForge | vulkanmodneoforge | sì | 0 |  | 1.21.3 | 2026-06-29 | 26.4 ha Vulkan nativo | LGPL-3.0-only |
| Forgified Fabric API | forgified-fabric-api | no | 0 |  | 26.2 | 2026-10-23 | serviva a VulkanMod; tenere solo se altri la richiedono | Apache-2.0 |

---

## Risultati Wave 1 (2026-12-14)

### Piattaforma 26.4 verificata (`port/platform/`)
- **JDK 25 portable**: Temurin `jdk-25.0.5.1+2` (SHA-256 verificato) in `_build/jdk25` (git-ignored).
- **Coordinate**: `net.neoforged:neoforge:26.4.0.32-beta`, `neoform:26.4-1`, `loader/earlydisplay:13.0.0`, `moddev-gradle:2.0.150`, **Gradle `9.9.4`** (`8.14.3` fallisce su JDK 25 con class file major version 69).
- **Server dedicato vuoto (0 mod)**: **PASS** (`Done (4.180s)!` sulla porta `25569`).
- **Client vuoto (0 mod)**: **PASS** — confermato backend Vulkan nativo di Mojang: `Using graphics backend Vulkan, using drivers: 1.4.357 NVIDIA 621.47`, `NVIDIA GeForce RTX 3070`, `lwjgl-sdl` al posto di GLFW. (Solo `EARLYDISPLAY` usa una finestra GL 3.3 transitoria prima dell'avvio Vulkan.)
- **Lock separato**: `port/modlist.26.4.lock.json` inizializzato.

### Mod portati e compilati (`_build/port-26-jars/`, git-ignored)
| Jar | Licenza | Esito | Note |
|---|---|---|---|
| `oalgocraft-client-1.0.0-mc26.4.jar` | proprio | **PASS** | 0 errori, 0 warning, 0 chiamate GL dirette (`GuiGraphicsExtractor` / `GuiPipeline.TEXTURED`). `LoadingLogoTextureMixin` rimosso nella copia 26.4 (`VanillaTextureProvider2d`). |
| `oalgocraft-core-1.0.0-mc26.4.jar` | proprio | **PASS** | 0 errori, **20/20 test JUnit passati** (`AgeRulesTest` 15/15, `StructureRulesTest` 5/5). Guardie temporanee documentate per FTB Quests/Architectury, Accessories, Curios `IItemHandler` e `AgeCommands.writeRecipes`. |
| `Mekanism-26.4-10.8.0.homebaked.jar` (+ Additions, Generators, Tools) | MIT | **PASS** | Compilati direttamente dal branch ufficiale `26.4` di `mekanism/Mekanism` (0 patch, 0 GL). |
| `torchmaster-neoforge-26.4-26.4.0-port.jar` | MIT | **PASS** | Portato dal branch `mc/1.21.9` con 12 API update puliti (`port/patches/torchmaster/`). |

### Mod analizzati ma non ancora compilabili / bloccati da licenza (`port/PORT_TRIAGE.md` e `port/patches/<slug>/README.md`)
- **Errori API / porting grande**: `farmers-delight` (MIT, 100+ errori su `26.1`: `net.neoforged.neoforge.items` rimosso, renderer/eventi/recipe book cambiati), `noisiumforked` (LGPL-3.0, 8 errori su `dev/26.2`: refactor MC 26.4 su worldgen), `nourished` (MIT, 420 file su 1.21.1), `kubejs` (LGPL-3.0, 913 file su 26.1.2), `rhino` (MPL-2.0, 315 file).
- **Dipendenze/tooling mancanti**: `mousetweaks-x-accessories-fix` (MIT, attende `accessories`), `rustic-delight` (CC0-1.0, attende `farmers-delight`), `owo-lib` (MIT, `neo-loom` + `forgified-fabric-api` non ancora su 26.4), `modelfix` (GPL-3.0, Architectury Loom + pipeline modelli Vulkan).
- **Bloccati per licenza (non portati né redistribuiti)**: `ftb-library` / `ftb-teams` / `ftb-quests` / `ftb-xmod-compat` (ARR, fermi a 26.1.2 su `maven.ftb.dev`), `skills` (`pufmat/skillsmod`, ARR sul branch `26.3`), `almostunified` (ARR), `create-ultimate-factory` (ARR), `create` (codice MIT, asset ARR, 114 GL), `enderscape` (codice MIT, asset ARR), `tfmg-community-edition` (`MIT-NON-AI`), `l_enders-cataclysm` (`CC-BY-NC-ND-4.0`).

La pack 1.21.1 resta completamente invariata.

### Risultati Wave 2 (2026-12-14)
| Mod | Licenza | Esito | Note |
|---|---|---|---|
| `noisiumforked` | LGPL-3.0-only | **PASS (build + server)** | `noisium-neoforge-26.4-2.8.5+mc26.4-neoforge.jar` (`17.6 KB`, 0 errori). Portati `ChainedBlockSourceMixin` (`SequenceRule.compile`), `NoiseChunkGeneratorMixin` / `LithiumNoiseChunkGeneratorMixin` (`ChunkTerrainBuilder.fillChunk`/`setBlock`). Rimossi mixin obsoleti. Smoke-test server: `Done (3.278s)!`, 0 errori mixin. Patch: `port/patches/noisiumforked/changes.patch.txt`. |
| `farmers-delight` | MIT | **Parziale (WIP upstream)** | 16 file migrati (`advancements` split + `BasketInvWrapper`/`CookingPotItemHandler` su `ResourceHandler<ItemResource>`). Branch `26.1` (`22fe987`) ancora incompleto con 1.000+ errori. Patch: `port/patches/farmers-delight/changes.patch.txt`. |
| `nourished` | MIT | **Parziale (bloccato su `MariesLib`)** | Toolchain 26.4 + 92 file `ResourceLocation` -> `Identifier` migrati. **Hard blocker**: dipende da `MariesLib` (`LGPL-3.0`, 1.21.1-only, 708 file su 7 moduli, importato da 264/415 file). 810 errori residui. Patch: `port/patches/nourished/changes.patch.txt`. |

### Risultati Wave 3 + Revisione `scassaballe` (2026-12-14)
- **BUMP Modrinth (`port/BUMP_REPORT.md`, `port/modlist.26.4.lock.json`)**: **108/108** jar NeoForge 26.4 scaricati e verificati SHA-512 (**+4** nuovi client-only: `sodium`, `sodium-extra`, `reeses-sodium-options`, `immediatelyfast`).
  - **Server dedicato 26.4 boot test**: **PASS** (`Done (9.377s)!`, 54.3s) con **74 jar insieme** (**69 `BUMP`** server-side + **5 portati**: `Mekanism*` ×4 e `noisiumforked`).
  - **Quarantenati (18)**: `just-hammers` (manca `nanitelibrary`), `oalgocraft-core` (`curios` `[18.0,)` -> fixato in `[18.0.0-beta,)`), `torchmaster` (`CommandTorchmaster` lambda vs `PermissionProviderCheck`), 5 mod con `NoClassDefFoundError: IContainerFactory` su `.32-beta`, 10 mod worldgen con deadlock `createReferences` (`formations*` ×3, `dungeons-and-taverns*` ×6, `trek`).
- **8 nuovi jar open-source compilati** in `_build/port-26-jars/` (**16 totali** + **108 `BUMP`** = **124 jar MC 26.4**):
  - `appliedenergistics2-26.4.0-homebaked.jar` (`LGPL-3.0`, branch `26.4`, 0 patch)
  - `Bookshelf-neoforge-MC26.4-26.4.0.0.jar` (`LGPL-2.1-only`, 0 GL)
  - `AttributeFix-neoforge-MC26.4-26.4.0.0.jar` (`LGPL-2.1-only`, 0 Java edit)
  - `EnchantmentDescriptions-neoforge-MC26.4-26.4.0.0.jar` (`LGPL-2.1-only`, 0 Java edit)
  - `getittogetherdrops-neoforge-26.4-1.4.jar` (`MIT`, fix 1 riga `SERVER` -> `SYNCED`)
  - `ritchiesprojectilelib-neoforge-26.4-2.1.2+mc26.4-neoforge.jar` (`MIT`, 0 GL)
  - `CerbonsAPI-NeoForge-26.4-1.5.0+mc26.4-neoforge.jar` (`LGPL-3.0-only`, 0 GL)
  - `Atlas-Lib-26.4-1.1.14.jar` (`LGPL-2.1-only`, 0 GL)
- **Fix `scassaballe` applicati (`port/REVIEW_SCASSABALLE.md`)**:
  - `oalgocraft-core`: cache `hiddenStacks` in `AgeJeiPlugin` (ripristino item JEI all'avanzamento di Age), `CoreEvents` (guardia `Integer.parseInt`, `CustomName` componente MC 26.x, `hasAllRelics` single-pass bitmask), `neoforge.mods.toml` (`curios [18.0.0-beta,)`).
  - `oalgocraft-client`: `TitleScreenMixin` (pan via UV offset zero overdraw Vulkan + `START_NANOS`), `TitleButtonMixin` (singolo `Minecraft.getInstance()`, `isHovered() || isFocused()`).
  - `port/platform/`: flag Java 25 LTS verificati su Temurin `25.0.5.1+2-LTS` (`-XX:+UseCompactObjectHeaders`, `-XX:+UseStringDeduplication`, `-XX:+DisableExplicitGC`, `-Dneoforge.readTimeout=300`, `-Dfile.encoding=UTF-8`, supporto `-AotCache`), fix `run-client.ps1` (`client-harness/build.gradle` via `-Poalgo.maxMemGB` / `-Poalgo.username` al posto di `JAVA_TOOL_OPTIONS` / `--args`).
- **Scartati/rinviati**: `hybrid-api` (ARR nonostante Modrinth indicasse MIT), `playeranimator` (94/102 compilati, 20 errori mixin client), `trimmed` (rewrite `BakedModel`/`KeyResolvers`), `yungs-api` (90 errori worldgen), `formicapi`/`azimuth-api` (dipendono da Create), `common-storage-lib`/`platform`/`dragonlib` (Architectury Loom / Vulkan rewrite).

### Risultati Wave 4 + Revisione `scassaballe-w4` (2026-12-14)
- **Test di integrazione server dedicato MC 26.4 (`port/INTEGRATION_TEST_W4.md`)**: **PASS** (`Done (1.724s)!`, 59.1s, `rc=0`) con **81 jar insieme** (**69 `BUMP`** + **12 portati**: `oalgocraft-core`, `torchmaster`, `Mekanism*` ×4, `noisiumforked`, `ae2`, `attributefix`, `enchantment-descriptions`, `get-it-together-drops`, `cerbons-api`).
  - Flag **Java 25 LTS** verificati dal vivo: `-XX:+UseCompactObjectHeaders`, `-XX:+UseStringDeduplication`, `-XX:+DisableExplicitGC`, `-XX:MaxGCPauseMillis=100`.
  - Comandi live verificati: `/oalgocraft age get` (`ages.json` 16 età, 534 item, 27 dimensioni, 0 fallback), `torchmaster torchdump`, `list`, `stop`.
- **Fix applicati**:
  - `torchmaster`: `CommandTorchmaster` (`PermissionCheck.Require`), `MixinTitleScreen` (`SharedConstants.getCurrentVersion().name()`), salvato `port/patches/torchmaster/changes.patch.txt` (17 file, UTF-8, percorsi relativi).
  - `oalgocraft-core`: `AgeCommands` (`PermissionProviderCheck` + `IntegerArgument`), **20/20** test JUnit passati.
  - Puliti BOM UTF-8 e intestazioni assolute Windows residui in `port/patches/noisiumforked/changes.patch.txt` e `port/patches/farmers-delight/changes.patch.txt`.
- **6 nuovi jar open-source compilati** (**22 jar propri/portati totali** in `_build/port-26-jars/`, **0** chiamate OpenGL/GLFW/GlStateManager in bytecode su tutti i 22 jar + **108 `BUMP`** = **130 jar MC 26.4 pronti**):
  - `player-animation-lib-neoforge-26.4-2.0.2+mc26.4-neoforge.jar` (`MIT`, 102/102 file, mixin client migrati a `SubmitNodeCollector`)
  - `charmofundying-neoforge-9.1.0+26.4.jar` (`LGPL-3.0-or-later`, 19/19 file, `ICurioRenderer.register`)
  - `better-advanced-tooltips-2604.1.1-local.1797281639.jar` (`MIT`, 9 classi)
  - `puffish_attributes-0.8.3-26.4-neoforge.jar` (`LGPL-3.0-only`, 27 classi)
  - `justenoughbreeding-neoforge-26.4-3.4.1.jar` (`MIT`, 72 classi)
  - `armoroftheages-neoforge-26.4-1.8.0.jar` (`MIT`, 91 classi)
- **Da sistemare / rinviati (`port/REVIEW_SCASSABALLE_W4.md`)**:
  - 3 jar Wave 3 quarantenati al boot server: `Atlas-Lib` (`FuelHandler` senza `@SubscribeEvent`), `rpl` (`ServerEntityMixin` `InjectionError`), `Bookshelf` (`PermissionLevel` vs `PermissionProviderCheck`).
  - Test runtime server/client dei 6 nuovi jar Wave 4 non ancora eseguito.
  - Bloccati su rewrite API: `applied-mekanistics` (Mekanism `10.8` + AE2 `26.4`), `effortless-building`; `macaws-doors`/`macaws-fences-and-walls` fermi a `1.20.4` su GitHub.

### Risultati Wave 5 + Repo/CI, Java 26+ & Merge JAR (2026-12-14)
- **Repo & CI (`port/REPO_CI_AUDIT.md`)**: PR #10 **6/6 CI PASS** e `MERGEABLE`. Rimosso worktree stantio `C:\Users\SHC\Desktop\bebbe-ci` e 5 branch locali uniti (`ci-config`, `pass4-*`, `pass5-*`, `pass6-*`, `pr-9`).
- **6 nuovi jar bloccanti PR-ready compilati** (**28 jar propri/portati totali** in `_build/port-26-jars/`, **0** hit OpenGL/OpenGLES/GLFW/`GlStateManager`/`blaze3d/opengl` su tutti i 28 + **108 `BUMP`** = **136 jar MC 26.4 pronti**):
  - `ftb-library-neoforge-26.4.0.1.jar` (516 classi), `ftb-teams-neoforge-26.4.0.5.jar` (176 classi)
  - `puffish_skills-0.19.2-26.4-neoforge.jar` (329 classi), `almostunified-neoforge-26.4-0.0.0.jar` (150 classi)
  - `hapi-neoforge-26.4-1.2.1.jar` (164 classi), `rhino-2101.2.8-local.1797283071.jar` (982 KB)
  - In corso/rinviati: `kubejs` (ridotto da **429 → 385** errori su 913 file), `ftb-quests`/`ftb-xmod-compat` (fermi a `1.21.11/dev` senza branch `26.x`).
- **Fix Wave 3 + server integration test 88/90 jar (`port/INTEGRATION_TEST_W5.md`)**: fixati `atlas-lib`, `rpl`, `bookshelf-lib`. Server PASS (**`Done (21.780s)!`**, `rc=0`) con **88 jar insieme** (`69 BUMP + 19 portati`). Quarantenati `puffish_attributes` (`AnvilMenuMixin`) e `justenoughbreeding` (ricette JSON 1.21).
- **Ottimizzazioni mod (`port/MOD_OPTIMIZATIONS.md`)**: `torchmaster torchdump` (`identifier()`), `cerbons-api` `openExtendedMenu` (`writeClientSideData`), `noisiumforked` (rimossi tutti gli `@Overwrite` → 2 `@Redirect`, `17.6 KB → 14.5 KB`).
- **Java 26+ & AOT Cache (`port/JAVA26_REPORT.md`)**: Temurin `26.0.2.1+1` portable in `_build/jdk26` (SHA-256 verificato). Su 81 jar:
  - JDK 25 + G1 + COH: wall `117.67s`, MC `Done` `5.944s`
  - JDK 26 + G1 + COH: wall **`84.88s` (−27.9%)**, MC `Done` **`1.863s` (−68.7%)**
  - JDK 26 + G1 + COH + AOT Cache (`171.6 MB`): wall **`67.05s` (−43.0%)**, MC `Done` **`1.478s` (−75.1%)**
  - JDK 26 + ZGC + COH: wall `66.90s`, Private `486.3 MB`. *(Jar compilati target 25: `sponge-mixin` si ferma a `JAVA_25`.)*
- **Merge JAR per categoria (`port/tools/merge_mod_jars.py`, `port/JAR_MERGE_BENCHMARK.md`)**:
  - Bundle costruiti in `_build/port-26-merged/`: `Mekanism-Bundle-26.4.jar` (4→1), `Moogs-Bundle-26.4.jar` (3→1), `Xaero-Bundle-26.4.jar` (2→1, **−14.0%**).
  - Benchmark 7 jar → 2 bundle: `EarlyServiceDiscovery` `74 → 69`, MC `Done` **`1.835s → 0.954s` (−48.0%)**, wall **`44.317s → 36.781s` (−17.0%)**, RSS **`1413.6 MB → 1182.3 MB` (−231.3 MB / −16.4%)**, 5.267 advancement identici.
- **QA (`port/REVIEW_SCASSABALLE_W5.md`)**: riesportate le 3 patch appiattite (`skills`, `hybrid-api`, `almostunified`) con newline reali e normalizzati gli EOL di `torchmaster`/`cerbons-api`.

### TechOptimizer (MC 26.4 client optimization mod)
- Aggiunto in `port/mods-src/techoptimizer/` il mod client-only **TechOptimizer** (`techoptimizer-1.0.0-mc26.4.jar`, NeoForge MC 26.4, Java 25): **39/39** unit test passati, **0** chiamate OpenGL/GLFW/`GlStateManager` (rendering Vulkan-compatibile, `LOGIC TICK != VISUAL UPDATE`).
- Fix post-audit: `RenderStateCache` per evitare flicker su LOD1–LOD3, interpolazione fluida delle animazioni, bypass occlusion culling per multiblock AABB, eviction chunk/blocchi su unload/rimozione, e telemetria FPS per render-frame.

### Aggiornamento Wave 4 — Porting `better-library` e `farmers-delight` (2026-12-14)
- **2 nuovi jar open-source compilati per MC 26.4 / NeoForge `26.4.0.32-beta`** (**30 jar propri/portati totali**, inclusi i 28 di Wave 5, **0** chiamate OpenGL/GLFW/GlStateManager):
  - `better_lib-neoforge-26.4-2.1.3.jar` (`MIT`, da `Reggarfgod/Better_Lib` branch `Multi-Ver` @ `0390813`): portate 31 file (`Gradle 9.6.0`, `ModDevGradle 2.0.150`, `GatherDataEvent` `event.addProvider`/`event.registries()`, `GuiGraphicsExtractor`/`extractRenderState`, `TextureProvider`, `Math.clamp`, visibilità widget). Patch: `port/patches/better-library/changes.patch.txt`.
  - `FarmersDelight-26.4-1.3.3-fix8.jar` (`MIT`, da `BuaichiZY/FarmersDelight_26_Neo.ver` branch `26.2` @ `0066398`): portati 90 file (`ModDevGradle 2.0.150`, `JEI 32.4.0.8`, `ResourceHandlerRecipeInput` + `ItemStacksResourceHandler`, `GuiGraphicsExtractor`/`RegisterHudLayersEvent`, worldgen, blocchi/item/loot/mixin; escluse integrazioni opzionali `crafttweaker`/`emi`/`data`). Superato dal port Wave 31 (`FarmersDelight-26.4-1.3.0`), la patch in `port/patches/farmers-delight/` è quella di Wave 31.

### Risultati Wave 6 + Liste Extra 1 & 2 (2026-12-14)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **178 jar** (**52** propri/portati in `_build/port-26-jars/` + **108** `BUMP` base + **18** nuovi `BUMP` in `_build/port-26-extra-bump/`).
- **Filtro Liste Extra (`port/extra-pack/`)**:
  - Lista 1 (`INPUT_MODLIST.txt`, 469 jar 1.21.1) + Lista 2 (`INPUT_MODLIST_2_1201.txt`, 324 jar 1.20.1 Forge) → **545 mod unici puliti** (`clean_mods.json`, `FILTERED_TRIAGE.md`, `LIST2_TRIAGE.md`).
  - Rimossi **55** mod horror / zombie / gore / infezioni / parassiti / abbandonati / `lost_city` / fallout / post-apocalittici + **14** duplicati / shim OpenGL obsoleti (`iris`, `oculus`, `embeddium`, ecc.).
- **Età 1–16 & Quest FTB (`port/extra-pack/`)**: **544/544** namespace mappati (`ages_26_4_overrides.json`, **0 unmapped**), **29** quest opzionali EN/IT (`quests_26_4_additions.json`, `AGES_AND_QUESTS_PLAN.md`, 0 soft-lock).
- **Nuovi jar Wave 6 compilati (0 GL/GLFW)**: `puzzleslib` (`26.4.1`), `cutthrough`, `leavesbegone`, `overflowingbars`, `ae2wtlib`, `AI-Improvements`, `appleskin`, `BetterAdvancements`, `BetterF3`, `Aquaculture`, `immersive_aircraft`, `improved-village-placement`, `sparsestructures`, `ct-overhaul-village`, `naturescompass`, `explorerscompass`, `Powah`, `visuality`, `fallingleaves`, `battle-towers`, `alternate_current`, `modular-routers`, `carryon`, `sophisticatedcore` (871 classi).
- **Fix & Test JDK 26 (`port/INTEGRATION_TEST_W6.md`)**:
  - Test server 96 jar su JDK 26 (`26.0.2.1+1`): **92/96 PASS** (`Done (26.155s)!`), fixati `puffish_attributes` e `justenoughbreeding`.
  - Successivamente fixati e verificati live su JDK 26 (`Done (3.717s)!`, `rc=0`) tutti e 4 i bloccanti Wave 5: `ftb-library`, `ftb-teams`, `puffish_skills`, `almostunified`.
- **11 Bundle JAR per categoria** (`_build/port-26-merged/`, `split_packages: 0`): `AE2-Suite`, `Compass-Suite`, `Darkhax-Suite`, `FTB-Core-Suite`, `Fuzs-Suite`, `Mekanism-Suite`, `Moogs-Suite`, `Performance-Bundle`, `Puffish-Suite`, `QoL-Bundle`, `Xaero-Suite`.
- **QA Patch**: **77/77** `changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF puliti, percorsi relativi.

### Risultati Wave 7 (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **183 jar** (**57** propri/portati + **108** `BUMP` base + **18** `BUMP` extra).
- **Test integrazione server JDK 26 + Bundle JAR + AOT Cache (`port/INTEGRATION_TEST_W7_JDK26.md`)**: **PASS** (`rc=0`) con **101 jar insieme** (**7/9 suite mergiate live**: `Mekanism-Suite`, `Darkhax-Suite`, `FTB-Core-Suite`, `Fuzs-Suite`, `Puffish-Suite`, `Moogs-Suite`, `Xaero-Suite` + `ae2`, `almostunified`, `puffish_skills`, `ftb_teams`, `servercore`, `easy_mob_farm`, `modularrouters`, `oalgocraft-core`, `torchmaster`, **7.646 advancement**).
  - No-AOT: Wall `99.625s`, MC `Done (15.043s)!`
  - **AOT (`190.6 MB`):** Wall **`96.877s` (−2.8%)**, MC **`Done (11.699s)!` (−22.2%)**.
  - Quarantenati (10 + swap `AE2-Suite`→`ae2`): `improved_village_placement`/`ctov` (manca `lithostitched`), `alternate_current` (`ServerLevelMixin`), `pipez`/`easy-villagers` (`IContainerFactory`), `immersive_aircraft`/`ae2wtlib` (`ClientRegistries` in `RegisterEvent`), `Aquaculture`/`battle-towers`/`Compass-Suite` (schema registry/advancement pre-26.4), `carryon` (`PermissionProviderCheck`).
- **5 nuovi jar compilati (0 GL/GLFW)**:
  - `sophisticatedbackpacks-26.4-3.26.29.-SNAPSHOT.jar` (409 classi)
  - `sophisticatedstorage-26.4-1.5.140.-SNAPSHOT.jar` (479 classi)
  - `pickupnotifier-v26.4.0-mc26.4.x+neoforge.jar` (35 classi)
  - `mutantmonsters-v26.4.0-mc26.4.x+neoforge.jar` (194 classi)
  - `StorageDrawers-neoforge-26.4.0.2.jar` (385 classi)
- **Suite JAR aggiornate** (`_build/port-26-merged/`, `split_packages: 0`):
  - **NUOVA `Sophisticated-Suite-26.4.jar`** (3→1, **1.759 classi**, 0 warning).
  - **RICOSTRUITA `Fuzs-Suite-26.4.jar`** (6→1, **980 classi**).
- **Patch salvate pronte a riprendere**: `libipn`, `inventory-profiles-next`, `simplebackups`, `immersive-optimization`, `repurposed-structures-forge`, `immersive-armors`, `immersive-machinery`, `re-avaritia`, `open-parties-and-claims`.

### Risultati Wave 8 — Boot Finale JDK 26 + AOT (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **190 jar** (**64** propri/portati + **108** `BUMP` base + **18** `BUMP` extra).
- **Test di integrazione server JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W8_JDK26.md`)**: **PASS (`rc=0`)** con **106 / 112 jar** (**9 / 10 suite mergiate live**: `Mekanism-Suite`, `AE2-Suite`, `Darkhax-Suite`, `FTB-Core-Suite`, `Fuzs-Suite` [6 mod], `Compass-Suite`, `Puffish-Suite`, `Moogs-Suite`, `Xaero-Suite` + `carryon`, `immersive_aircraft`, `SimpleBackups`, `immersive_armors`, `immersive_machinery`, `Powah`, `StorageDrawers`, `modular-routers`, `almostunified`, `servercore`, `easy_mob_farm`, `oalgocraft-core`, `torchmaster`).
  - No AOT (fresh world): Wall-to-`Done` **`48.010s`**, MC `Done` **`6.518s`**, RSS `4547.2 MB`.
  - **AOT Run (`185.3 MB`, warm world):** Wall-to-`Done` **`39.282s` (−18.2%)**, MC `Done` **`0.885s`**, RSS `4511.7 MB`.
- **Fixati e ricostruiti (0 GL/GLFW)**: `carryon`, `ae2wtlib` (+ rebuild `AE2-Suite-26.4.jar`, 1.913 classi), `immersive-aircraft`, `alternate-current`, `natures-compass` + `explorers-compass` (+ rebuild `Compass-Suite-26.4.jar`), `aquaculture`, `battle-towers`.
- **7 nuovi jar compilati (0 GL/GLFW)**: `SimpleBackups-26.4.1`, `immersive_optimization`, `repurposed_structures`, `immersive_armors`, `immersive_machinery`, `libIPN` (327 classi, Kotlin `2.4.20`), `InventoryProfilesNext` (771 classi).
- **Quarantenati (6 / 112)**: `Aquaculture`/`battle-towers` (datapack `min`/`max`/`all_of`), `Sophisticated-Suite` (`BackpackPlayerArgumentType`), `immersive_optimization` (`BoolArgumentType`), `alternate_current` (`StringArgumentType.word()`), `repurposed_structures` (deadlock `createReferences`).

### Risultati Wave 9 — AE2, Mekanism, Tech Suites & QoL/Perf (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **204 jar** (**76** propri/portati in `_build/port-26-jars/` + **108** `BUMP` base + **20** `BUMP` extra in `_build/port-26-extra-bump/`).
- **2 nuovi `BUMP` ufficiali scaricati & verificati SHA-512 (0 GL/GLFW)**:
  - `inventoryessentials-neoforge-26.4-26.4.0.1.jar`
  - `justzoom_neoforge_3.1.1_MC_26.4.jar`
- **11 nuovi jar portati e compilati da sorgente (JDK 25, Gradle `9.9.4`, MDG `2.0.150`, NeoForge `26.4.0.32-beta`, 0 GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl`)**:
  - **AE2 Addons (5)**: `aeinfinitybooster-neoforge-1.0.0.jar`, `Glodium-26.4-1.2-neoforge.jar`, `AppliedFlux-26.4-1.1.0-neoforge.jar`, `megacells-0.0.0.jar`, `merequester-neoforge-26.4-1.5.2.jar`.
  - **Mekanism Addons (2)**: `morenucleosynthesizerrecipes-1.0.0.jar`, `mekanismcurios-26.4-1.2.2.jar`.
  - **Tech Suites (2)**: `Cucumber-26.4-9.0.8.jar` (pubblicato anche in `mavenLocal()`), `ExtendedCrafting-26.4-8.0.3.jar`.
  - **QoL (2)**: `sit-neoforge-26.4-1.4.jar`, `xptome-neoforge-26.4-2.5.2.jar`.
- **Merge test `AE2-Suite-26.4.candidate.jar`**: 7 jar uniti (`ae2`, `ae2wtlib`, `aeinfinitybooster`, `appflux`, `glodium`, `megacells`, `merequester`, `10.45 MB`, **2.191 classi**, **0 split packages**, 0 warning). `AE2-Suite-26.4.jar` originale invariato.
- **Bloccanti documentati in `port/patches/<slug>/README.md`**: `extended-ae`, `ae2networkanalyzer`, `mystical-agriculture`, `mystical-agradditions`, `titanium`, `industrial-foregoing`, `flux-networks`, `building-gadgets2`, `compact-machines`, `mekanism-unleashed`, `mekagenjei`, `mekanistic-routers`, `compact-mekanism-machines-plus`, `mekanism-weapons`, `more-mekanism-processing`, `mekanism-lasers`, `mekanism-turrets`, `mekapumps`, `mekmm`, `mekanism-more-machine`.
- **QA Patch**: **88/88** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.

### Risultati Wave 10 — Worldgen, McJty/RFTools/XNet, UI/Decor & Fix Quarantena W8 (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **227 jar** (**90** propri/portati in `_build/port-26-jars/` + **108** `BUMP` base + **29** `BUMP`/datapack extra in `_build/port-26-extra-bump/`).
- **14 nuovi jar portati e compilati da sorgente (JDK 25, Gradle `9.9.4`, MDG `2.0.150`, NeoForge `26.4.0.32-beta`, 0/0/0/0/0 GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl`)**:
  - **McJty / RFTools / Tech (7)**: `mcjtylib-26.4-11.0.6.jar` (406 cls, `mavenLocal()`), `rftoolsbase-26.4-9.0.4.jar` (194 cls, `mavenLocal()`), `xnet-26.4-10.0.4.jar` (190 cls), `rftoolsbuilder-26.4-10.0.3.jar` (255 cls), `rftoolsutility-26.4-10.0.3.jar` (318 cls), `FramedBlocks-12.0.0.jar` (**2.353 cls**, 0 errori / 0 modifiche da upstream `26.4`), `IronJetpacks-26.4-9.0.4.jar` (51 cls).
  - **Worldgen / Biome Lib (3)**: `apollib-1.1.6-neoforge-26.4.jar` (17 cls), `lithostitched-2.0.8+beta1-neoforge-26.4.jar` (388 cls — sblocca `improved_village_placement` e `ctov`), `biolith-neoforge-3.8.0-beta.2+26.3.99cccd3.jar` (102 cls).
  - **UI / QoL / Decor (4)**: `comforts-neoforge-16.0.0+26.4.jar` (68 cls), `khazodacore-neoforge-1.0.4+26.4.jar` (43 cls, `mavenLocal()`), `bronze-neoforge-2.3.0+26.4.jar` (32 cls), `mcw-paths-neoforge-26.4-1.1.1.jar` (11 cls).
- **9 nuovi jar pure-datapack scaricati & verificati SHA-512 (0 `.class`, 0/0/0 GL → `_build/port-26-extra-bump/`)**: `incendium`, `nullscape`, `structory`, `explorify`, `hopo-better-mineshaft`, `hopo-better-ruined-portals`, `hopo-better-underwater-ruins`, `towns-and-towers` (richiede `cristellib >= 3.1.13`), `mns-moogs-nether-structures`.
- **Fix quarantena Wave 8 (5/6 fixati, ricompilati 0 GL/GLFW e verificati su JDK 26 — `Done (8.833s)!`, `rc=0`)**:
  - `Sophisticated-Suite` (`sophisticatedbackpacks` + rebuild `Sophisticated-Suite-26.4.jar`, 3→1, 0 split pkgs)
  - `immersive_optimization` (`BooleanArgument`/`StringArgument`)
  - `alternate_current` (`StringArgument`, `Commands.hasPermission`)
  - `Aquaculture` (93 chiavi loot table → `type`, rimossi 8 advancement orfani)
  - `battle-towers` (`type` uniform/loot table, `entity_type`)
  - `repurposed_structures`: diagnosticato e documentato in `port/patches/repurposed-structures-forge/README.md` (`ChunkGenerator.createReferences` `IllegalStateException` su NeoForge `26.4.0.32-beta`).
- **QA Patch**: **97/97** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.
- **Google Drive (`ludovicoenator@gmail.com`)**: cartella `OalgoCraft-26.4-Jars` (`https://drive.google.com/drive/folders/1gi4HkYCKOFced6Ahj64qtVBNUGlArfaj`) sincronizzata con tutti i jar MC 26.4.

### Risultati Wave 11 — Nuove Suite + Boot Finale Solo JDK 26 & AOT (2026-12-15)
- **Nuove suite mergiate (0 split packages, 0 collisioni → `_build/port-26-merged/` e Drive `02-merged-suites`)**:
  - `McJty-Suite-26.4.jar` (5 mod: `mcjtylib`, `rftoolsbase`, `rftoolsbuilder`, `rftoolsutility`, `xnet`, `4.41 MB`).
  - `Cucumber-Suite-26.4.jar` (3 mod: `Cucumber`, `ExtendedCrafting`, `IronJetpacks`, `1.08 MB`).
- **Test integrazione server solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W11_JDK26.md`)**: **PASS (`rc=0`)** con **126 jar / 145 `modId` unici** (**+20 jar** rispetto a Wave 8, **8.462 advancement** vs 7.739, **10/12 suite** attive inclusa `Sophisticated-Suite` ricostruita, tutti i 4 fix di Wave 8 verdi: `immersive_optimization`, `alternate_current`, `Aquaculture`, `battle-towers` + `mcjtylib` e 14 nuovi jar W9/W10).
  - Cold boot (fresh world): Wall-to-`Done` **`65.025s`**, MC `Done` **`9.510s`**, Total `68.118s`, RSS **`3498.9 MB`**.
  - AOT Train (`w11_jdk26.aot` = `197.1 MB`): Wall-to-`Done` `71.313s`, MC `Done` `2.466s`, Total `94.828s`, RSS `3266.4 MB`.
  - **AOT Run (warm world):** Wall-to-`Done` **`51.162s` (−21.3%)**, MC `Done` **`1.172s`**, Total **`54.302s`**, RSS **`3963.0 MB`**.
- **Comandi verificati** (cold & AOT): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **`AE2-Suite-26.4.candidate.jar` NON promossa** (mantenuta la `AE2-Suite-26.4.jar` di Wave 8): 4 nuovi addon (`megacells`, `appflux`, `merequester`, `aeinfinitybooster`) usano `"recipe"` invece di `"recipes"` in `minecraft:recipe_unlocked`.
- **Google Drive (`ludovicoenator@gmail.com`)**: `02-merged-suites` ora **20** file (**247 file unici totali**: 90 `01-ported-jars`, 20 `02-merged-suites`, 108 `03-bump-official`, 29 `04-bump-extra`).

### Risultati Wave 12 — Rifinitura Finale, Suite Addon→Master & Boot JDK 26 + AOT (2026-12-15)
- **Suite Master aggiornate/nuove (`_build/port-26-merged/`, 0 split packages)**:
  - **`AE2-Suite-26.4.jar` PROMOSSA (7 mod, 2.191 classi)**: `ae2`, `ae2wtlib`, `aeinfinitybooster`, `appflux`, `glodium`, `megacells`, `merequester` (183 `minecraft:recipe_unlocked` convertiti a `"recipes": [...]`, `bad_recipe_key = 0`; `.candidate.jar` rimossa).
  - **`Immersive-Suite-26.4.jar` NUOVA (4 mod, 411 classi)**: `immersive_aircraft`, `immersive_armors`, `immersive_machinery`, `immersive_optimization`.
  - **`Moogs-Suite-26.4.jar` espansa (3→4 mod, 193 classi)**: aggiunta `MoogsNetherStructures`.
  - **`Mekanism-Suite-26.4.jar` (6 mod, 3.610 classi)**: `mekanismcurios` range fixato + 55 ricette `morenucleosynthesizerrecipes` convertite allo schema Mekanism 10.8 26.4.
  - **`McJty-Suite-26.4.jar` (5 mod, 1.363 classi)**: 16 guard `dist.isClient()` aggiunti su `MENU_SCREEN` + range `rftoolsbuilder`.
  - **`Cucumber-Suite-26.4.jar` (3 mod, 359 classi)**: riscritto `RecipeManagerMixin` di `Cucumber` per MC 26.4 + range `IronJetpacks`.
- **Test integrazione finale solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W12_JDK26.md`)**: **PASS (`rc=0`)** con **130 jar** (**142** entry FML, **10/13 suite master attive**, **8.746 advancement** [+284 vs W11, +1.007 vs W8]).
  - Cold boot (fresh world): Wall-to-`Done` **`57.068s`**, MC `Done` **`7.738s`**, Total `61.608s`, RSS **`4657.3 / 4690.7 MB`**.
  - AOT Train (`w12_jdk26.aot` = `198.4 MB`): Wall-to-`Done` `67.554s`, MC `Done` `2.952s`, Total `89.832s`, RSS `3680.3 / 3689.9 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`46.891s` (−10.18s / −17.8%)**, MC `Done` **`1.168s`**, Total **`51.293s`**, RSS **`4613.1 / 4711.2 MB`**.
- **Nuovi verdi W12**: `Immersive-Suite` (4), `Moogs-Suite` (4 incl. `mns`), `AE2-Suite` (7 mod), `morenucleosynthesizerrecipes`, `rftoolsbase`, `rftoolsbuilder`, `comforts`, `mcw-paths`.
- **Comandi verificati** (cold & AOT): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **QA Patch**: **97/97** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.
- **Google Drive (`ludovicoenator@gmail.com`)**: `OalgoCraft-26.4-Jars` (`https://drive.google.com/drive/folders/1gi4HkYCKOFced6Ahj64qtVBNUGlArfaj`) sincronizzata (**247 file unici**: 90 `01-ported-jars`, 20 `02-merged-suites`, 108 `03-bump-official`, 29 `04-bump-extra`).

### Risultati Wave 13 — 12/13 Suite Master Verdi su JDK 26 + AOT (2026-12-15)
- **Test integrazione solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W13_JDK26.md`)**: **PASS (`rc=0`)** con **129 jar / 160 `modId` unici / 12 su 13 suite master attive** (**+5 mod** rispetto a W12: `rftoolsutility`, `xnet`, `cucumber`, `extendedcrafting`, `ironjetpacks`; **8.850 advancement** [+104 vs W12, +1.111 vs W8]).
  - **Suite verdi (12/13):** **`McJty-Suite-26.4.jar` (5 mod)**, **`Cucumber-Suite-26.4.jar` (3 mod)**, `AE2-Suite-26.4.jar` (7 mod), `Immersive-Suite-26.4.jar` (4 mod), `Moogs-Suite-26.4.jar` (4 mod), `Sophisticated-Suite-26.4.jar` (3 mod), `Fuzs-Suite-26.4.jar` (6 mod), `Darkhax-Suite`, `FTB-Core-Suite`, `Compass-Suite`, `Puffish-Suite`, `Xaero-Suite`.
  - Cold boot (fresh world): Wall-to-`Done` **`49.486s`**, MC `Done` **`8.585s`**, Total `52.521s`, RSS **`3993.6 MB`**.
  - AOT Train (`w13_jdk26.aot` = `200.1 MB`): Wall-to-`Done` `58.956s`, MC `Done` `2.602s`, Total `80.749s`, RSS `3296.7 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`46.377s`** (−0.51s vs W12 anche con +5 mod!), MC `Done` **`1.682s`**, Total **`49.405s`**, RSS **`3951.7 MB`**.
- **Comandi verificati** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **Residui isolati (3)**: `mekanismcurios` (`MekanismItemContainerMixin` `@Shadow stack`; gli altri 5 mod di `Mekanism-Suite` sono verdi), `bronze` (`bronze:trowel/*` tag `No key items` + advancement), `biolith` (`BiolithCommands` `string()`).
- **Google Drive (`ludovicoenator@gmail.com`)**: aggiornate `McJty-Suite`, `Cucumber-Suite`, `Mekanism-Suite` e gli 8 jar ricompilati in-place (**247 file unici**, 0 duplicati).

### Risultati Wave 14 — **13/13 Suite Master Verdi** + EnderIO / Primity / Artifacts / Occultism (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **232 jar** (**94** propri/portati in `_build/port-26-jars/` + **108** `BUMP` base + **30** `BUMP`/datapack extra in `_build/port-26-extra-bump/`).
- **Nuovi jar MC 26.4 (tutti 0/0/0 GL/GLFW/`GlStateManager`)**:
  - `endercore-1.0.0.0-port-26.4+51b5c4ad37.jar` (181 cls) + **`enderio-1.0.0.0-port-26.4+51b5c4ad37.jar`** (**1.192 cls**, `port/26.4` + `EIOJadePlugin`)
  - **`primity-0.3.0-beta.2+26.4-neoforge.jar`** (GitLab `main`, `build`+`test` verdi)
  - `artifacts-neoforge-15.1.3.jar` (368 cls; *quarantenato a runtime per `expandability` embedded `[26.3,26.4)`*)
  - `occultism-26.4-neoforge-1.272.1.jar` (upstream SHA-512 OK; *richiede `modonomicon >= 2.28.1`, presente `2.28.0`*)
- **Fix definitivi**: `mekanismcurios` (riscritti tutti gli 11 mixin vs Mekanism 10.8 26.4 → **`Mekanism-Suite-26.4.jar` 6 mod VERDE!**), `bronze` (70 JSON fixati), `biolith` (`StringArgument`).
- **Test integrazione finale solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W14_JDK26.md`)**: **PASS (`rc=0`)** con **128 jar / 163 `modId` unici / ALL 13 su 13 suite master verdi** (**9.858 advancement**, +1.008 vs W13, +2.119 vs W8; **83** compression chain).
  - Cold boot (fresh world): Wall-to-`Done` **`90.684s`**, MC `Done` **`11.302s`**, RSS **`3577.1 / 3682.8 MB`**.
  - AOT Train (`w14_jdk26.aot` = `203.3 MB`): Wall-to-`Done` `93.485s`, MC `Done` `2.491s`, RSS `3085.4 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`73.634s` (−18.8%)**, MC `Done` **`1.430s`**, Total `77.913s`, RSS **`3175.8 MB` (−401.3 MB!)**.
- **Comandi verificati** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **QA Patch**: **101/101** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.
- **Google Drive (`ludovicoenator@gmail.com`)**: `OalgoCraft-26.4-Jars` (`https://drive.google.com/drive/folders/1gi4HkYCKOFced6Ahj64qtVBNUGlArfaj`) sincronizzata (**252 file unici**: 94 `01-ported-jars`, 20 `02-merged-suites`, 108 `03-bump-official`, 30 `04-bump-extra`).

### Risultati Wave 15 — Occultism, Modonomicon 2.28.1, Bronze & Biolith Verdi (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **233 jar** (**94** propri/portati + **108** `BUMP` base + **31** `BUMP`/datapack extra incl. `modonomicon-26.4-neoforge-2.28.1.jar`).
- **Test integrazione finale solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W15_JDK26.md`)**: **PASS (`rc=0`)** con **131 jar / 167 `modId` unici / 13 su 13 suite master originali verdi** (**10.818 advancement** [+960 vs W14, +3.079 vs W8], **92** compression chain).
  - **Nuovi verdi W15 (+4 mod):** **`modonomicon 2.28.1`**, **`occultism 1.272.1`**, **`bronze 2.3.0+26.4`**, **`biolith 3.8.0-beta.2+26.3.99cccd3`**.
  - Cold boot (fresh world): Wall-to-`Done` **`88.170s`**, MC `Done` **`13.023s`**, Total `91.347s`, RSS **`3483.5 MB`**.
  - AOT Train (`w15_jdk26.aot` = `205.5 MB`): Wall-to-`Done` `98.047s`, MC `Done` `3.834s`, RSS `3057.3 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`85.769s`**, MC `Done` **`1.755s`**, Total **`88.858s`**, RSS **`3671.7 MB`**.
- **Comandi verificati** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **Isolati (2):** `artifacts` (`expandability` JarInJar mixin crash: `FallLocation`/`setInWater`); `EnderIO-Suite-26.4.jar` (doppia registrazione `enderio:engine_soul` quando mergeata — tenuti i sub-jar `endercore` + `enderio` entrambi verdi, non caricata la suite rotta su Drive).
- **Google Drive (`ludovicoenator@gmail.com`)**: `04-bump-extra` ora **31** file (+`modonomicon-26.4-neoforge-2.28.1.jar`), **253 file unici totali**, 0 duplicati.

### Risultati Wave 16 — YUNG's, Iceberg, Titanium/IF/FS, Mystical, ExtendedAE, CristelLib & Effortless Building (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **254 jar** (**115** propri/portati [+21!] + **108** `BUMP` base + **31** `BUMP`/datapack extra).
- **Nuovi suite master creati (`_build/port-26-merged/`, tutti 0/0/0 GL/GLFW/`GlStateManager`, 0 split packages)**:
  - **`Yungs-Suite-26.4.jar` (7 mod, 400 classi)**: `yungs-api`, `witch-huts`, `nether-fortresses`, `jungle-temples`, `ocean-monuments`, `strongholds`, `desert-temples`.
  - **`Titanium-Suite-26.4.jar` (3 mod, 1.141 classi)**: `titanium` (139→0), `functional-storage` (179→0), `industrial-foregoing` (417→0).
  - **`Iceberg-Suite-26.4.jar` (6 mod, 176 classi)**: `iceberg`, `prism-lib`, `item-highlighter`, `item-borders`, `legendary-tooltips`, `advancement-plaques`.
  - **`Mystical-Suite-26.4.jar` (2 mod, 326 classi)**: `mystical-agriculture`, `mystical-agradditions`.
  - **`AE2-Suite-26.4.candidate.jar` (8 mod, 2.581 classi)**: aggiunto `extended-ae` agli altri 7 mod AE2 (incluso `megacells`).
- **Altri nuovi/fixati W16 (0/0/0 GL/GLFW)**: `cristellib-neoforge-26.4-3.1.13.jar`, `effortlessbuilding-neoforge-26.4-4.3.jar` (43→0), `artifacts-neoforge-15.1.3.jar` (rimosso `FallLocationMixin`/`EntityMixin` da `expandability` JarInJar).
- **Test integrazione finale solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W16_JDK26.md`)**: **PASS (`rc=0`)** con **134 jar / 14 su 17 suite master attive** (+8 mod vs W15: **`Iceberg-Suite` [6]**, **`cristellib`**, **`effortlessbuilding`** con integrazione AE2!).
  - Cold boot (fresh world): Wall-to-`Done` **`103.134s`**, MC `Done` **`11.169s`**, RSS **`3394.5 MB`**.
  - AOT Train (`w16_jdk26.aot` = `206.6 MB`): Wall-to-`Done` `105.847s`, MC `Done` `2.775s`, RSS `3755.4 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`84.025s` (−18.5% vs cold, −1.74s vs W15!)**, MC `Done` **`1.435s`**, RSS **`3224.9 MB` (−446.8 MB vs W15!)**.
- **Comandi verificati** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **Follow-up rapidi (fix da 1 riga per Wave 17)**: `AE2-Suite.candidate` (`EAEConfig.tapeWhitelist is null`), `Titanium-Suite` (`functionalstorage` `[26.4,)`, `titanium` `4.0.19`), `Mystical-Suite` (`mysticalagradditions` `[26.4,)`), `Yungs-Suite` (`betterdeserttemples` `ServerLevel.<init>`), `artifacts` (`expandability` `setInWater`), `t_and_t` (deadlock spawn).
- **QA Patch**: **115/115** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.

### Risultati Waves 17–20 — Macaw's 11/11, YUNG's 12/12, KubeJS, CC:Tweaked, OPAC, Re:Avaritia, Naturalist, SubtleEffects & GuardVillagers (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **278 jar** (**139** propri/portati [+24!] + **108** `BUMP` base + **31** `BUMP`/datapack extra).
- **Nuovi/ricostruiti suite master (`_build/port-26-merged/`, tutti 0/0/0/0/0 GL/GLES/GLFW/`GlStateManager`/`blaze3d.opengl`, 0 split packages)**:
  - **`Macaws-Suite-26.4.jar` (11/11 mod, 27.908 entry, 268 classi)**: tutti gli 11 mod `macaws-*` decompilati/portati (solo LAN privata).
  - **`Yungs-Suite-26.4.jar` (12/12 mod, 618 classi)**: aggiunti `yungs-bridges`, `better-dungeons`, `better-mineshafts`, `better-end-island`, `yungs-extras`.
  - **`AE2-Suite-26.4.candidate.jar` (8 mod, 2.581 classi)**: fixato `EAEConfig.tapeWhitelist` su `extended-ae` (rimangono 47 advancement `extendedae:recipes/misc/*`).
  - **`Titanium-Suite-26.4.jar` (3 mod, 1.141 classi)** + **`Mystical-Suite-26.4.jar` (2 mod, 326 classi)**: version range fixati.
- **Nuovi jar MC 26.4 compilati (tutti 0/0/0/0/0 GL/GLES/GLFW/GSM/B3D)**:
  - **`kubejs-neoforge-26.4-8.0.6.jar`** (`429 → 0`, 1.096 classi)
  - **`cc-tweaked-26.4-forge-1.122.0.jar`** (910 classi, native SDL + RenderPearl via `fabric-loom 1.20.2`!)
  - **`open-parties-and-claims-neoforge-26.4-0.34.1.jar`** (1.075 classi)
  - **`Re-Avaritia-neoforge-26.4-1.4.4-release.jar`** (`324 → 0`, 865 classi)
  - **`naturalist-neoforge-26.4-2.0.7.jar`** (`546 → 0`, 539 classi, solo LAN privata)
  - **`SubtleEffects-neoforge-26.4-1.15.3.jar`** (`84 → 0`, 499 classi)
  - **`guardvillagers-5.0.2-26.4.jar`** (72 classi), **`codecui-26.4-1.4.12-neoforge.jar`** (`mavenLocal()`, 124 classi), **`valhelsia_core-neoforge-26.4-1.1.7.jar`** (76 classi, solo LAN privata), **`artifacts-neoforge-15.1.3.jar`**.
- **Mega Boot Finale Solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W18_JDK26.md`)**: **PASS (`rc=0`)** con **129 jar / 14 su 18 suite master / `10.854` advancement** (+36 vs W16!).
  - **Nuovi verdi W17–20**: **`guardvillagers`**, **`codecui`**, **`naturalist`**.
  - Cold boot (fresh world): Wall-to-`Done` **`109.426s`**, MC `Done` **`8.076s`**, Total `114.695s`, RSS **`3375.8 MB`** (Peak `3739.4 MB`).
  - AOT Train (`w18_jdk26.aot` = `207.6 MB`): Wall-to-`Done` `108.126s`, MC `Done` `2.649s`, RSS `3123.0 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`86.302s` (−21.1%!)**, MC `Done` **`1.504s`**, Total **`91.469s`**, RSS **`3095.6 MB`** (Peak **`3533.9 MB`**).
- **Comandi verificati** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **QA Patch**: **123/123** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.
- *(Nota: nessun codice decompilato o jar di terze parti committato su GitHub; solo note tecniche e patch pulite.)*

### Risultati Wave 21 — **`200 modId` unici / `15/18` Suite Verdi / `11.558` Advancement** (2026-12-15)
- **Fix applicati (11/11, tutti 0/0/0/0/0 GL/GLES/GLFW/`GlStateManager`/`blaze3d.opengl`, 0 split packages)**:
  - **`AE2-Suite-26.4.jar` (8 mod, 2.581 classi) PROMOSSA & LIVE**: convertiti tutti i 47 advancement `extendedae` (`"recipe"` → `"recipes": [...]`, `bad_recipe_key=0`; `.candidate.jar` eliminata).
  - **`Macaws-Suite-26.4.jar` (11/11 mod, 269 classi) LIVE**: estratto `MacawsFurnituresClient` con guard `FMLEnvironment.getDist().isClient()`.
  - **`valhelsia_core-neoforge-26.4-1.1.7.jar` LIVE**: `ThrownPotionMixin` `dowseFire` → `douseFire`.
  - **`Yungs-Suite-26.4.jar` (12/12 mod, 618 classi)**: fixati `ServerLevelMixin` & `EndergeticExpansionMixins` (`ServerLevel.<init>`).
  - **`Titanium-Suite-26.4.jar` (3 mod, 1.141 classi)**: rimosso doppio `builder.add(LEVEL)` in `OreFluid` & `TitaniumFluid`.
  - **`Mystical-Suite-26.4.jar` (2 mod, 326 classi)**: migrati 7 `worldgen/configured_feature` → `worldgen/feature`.
  - Fixati anche `cc-tweaked`, `open-parties-and-claims` (97 `.requires(...)` → `Commands.hasPermission`), `Re-Avaritia` (19 `neoforge:compound`), `kubejs` (`DyeColorMixin`), `SubtleEffects` (`EntityAccessor`), `artifacts` (`PlayerMixin`).
- **Mega Boot Solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W21_JDK26.md`)**: **PASS (`rc=0`)** con **148 jar / 200 `modId` unici (+2 lib) / `15/18` suite master / `11.558` advancement** (+704 vs W18, +3.819 vs W8!), **93** compression chain.
  - Cold boot (fresh world): Wall-to-`Done` **`114.346s`**, MC `Done` **`7.660s`**, Total `120.972s`, RSS **`3892.8 MB`**.
  - AOT Train (`w21_jdk26.aot` = `209.7 MB`): Wall-to-`Done` `126.634s`, MC `Done` `3.010s`, RSS `3797.2 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`102.774s`** (**−10.1% vs cold, −18.8% vs train**), MC `Done` **`1.482s`**, Total **`109.125s`**, RSS **`3488.8 MB`** (**−404.0 MB vs cold!**).
- **Comandi verificati** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **QA Patch**: **123/123** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.

### Risultati Wave 22 — **Benchmark JDK 26 + AOT su `drake666` (`52.798s` / `153` jar / `205 modId`) + tutti i 9 follow-up avanzati** (2026-12-15)
- **Fix applicati (tutti 0/0/0/0/0 GL/GLES/GLFW/`GlStateManager`/`blaze3d.opengl`, 0 split packages)**:
  - **`Yungs-Suite-26.4.jar` (12 mod):** retargettati tutti e 7 i mixin `DisableVanilla*Mixin` (`betterdeserttemples`, `betterjungletemples`, `bettermineshafts`, `betterfortresses`, `betteroceanmonuments`, `betterstrongholds`, `betterwitchhuts`) su `StructureSet.tryGenerateStructure` — **tutti e 7 superati in runtime** (avanza a 52 errori datapack pre-26.4 in `RegistryDataLoader`).
  - **`Titanium-Suite-26.4.jar` (3 mod):** convertiti **286 advancement** `minecraft:recipe_unlocked` (`"recipe"` → `"recipes": [...]` in `industrial-foregoing` [212] e `functional-storage` [74], `bad_recipe_key=0`) — **tutti superati** (avanza a 9 ricette `industrialforegoing:fluid_extractor/*`).
  - **`Mystical-Suite-26.4.jar` (2 mod):** guard `neoforge:item_exists` su `enderio:copper_alloy_ingot` + fix `CropHasMaterialCondition` CCE — **CCE superato** (avanza a 2 ricette: `neoforge:item_exists` non registrato + tag `mysticalagradditions:neutronium_ingot` unbound).
  - **`cc-tweaked`:** `CommandComputerCraft.java:87` wrappato con `ServerOnlyCustomSuggestion` — superato (avanza a `HelpingArgumentBuilder$$Lambda`).
  - **`open-parties-and-claims`:** `OpacSuggestionUtil` (`ServerOnlyCustomSuggestion`) su tutte le 38 chiamate `.suggests(...)` in 19 file — `PermissionProviderCheck` e `InvitePartyCommand$$Lambda` superati (avanza a `SuggestionBox`).
  - **`Re-Avaritia`:** guard `neoforge:item_exists` su `eio_creative_power.json` (avanza a 2 ricette).
  - **`kubejs`:** `RecipeManagerMixin` aggiornato — superato (avanza a `ChatFormattingMixin`).
  - **`SubtleEffects`:** `CommonLivingEntityMixin.cancelFlyIntoWallClientSound` retargettato — superato (avanza a `StonecutterMenu$2Mixin`).
  - **`artifacts`:** JarInJar `expandability-neoforge-16.0.0.jar` ripatchato (`minecraft = "[26.4,)"`) — check versione superato (avanza a `swimming.LivingEntityMixin`).
- **Fix deadlock worldgen (`Selecting global world spawn...`):** `server.properties` con `view-distance=6, simulation-distance=4, spawn-protection=0, use-native-transport=false` elimina completamente `Requested chunk unavailable during world generation` (**153 jar verdi**, **205 `modId` unici** + 2 library jar, **15/18 suite master**, **11.558 advancement**, **93** compression chain).
- **Benchmark finale JDK 26 + AOT Cache su **`drake666`** (Ryzen 7 9700X, `-Xmx5G`, 153 jar, `port/INTEGRATION_TEST_W22_JDK26.md`)**: **PASS (`rc=0`)**:
  - Cold (no AOT, fresh world): Wall-to-`Done` **`62.675s`**, MC `Done` **`3.945s`**, Total `65.305s`, RSS **`2939.1 MB`** (Peak `3242.1 MB`).
  - AOT Train (`w22_jdk26.aot` = `216.2 MB`): Wall-to-`Done` `61.542s`, MC `Done` `0.951s`, Total `74.836s`, RSS `3557.7 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`52.798s`** (**−15.8% vs cold, −14.2% vs train, ~1.95× più veloce di W21 su NERV!**), MC `Done` **`0.506s`** (**−87.2% vs cold!**), Total **`55.422s`**, RSS **`3744.0 MB`** (Peak `4784.0 MB`).
- **Comandi verificati su `drake666`** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **QA Patch**: **123/123** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.

### Risultati Wave 23 — **`159/163` jar / `212 modId` unici / `16/18` Suite Verdi / `11.825` Advancement** (2026-12-15)
- **Fix alla radice (tutti `0/0/0/0/0` GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl`, `0` split packages)**:
  - **`Mystical-Suite-26.4.jar` (2 mod) LIVE (`16/18`!):** `neoforge:registered` + guard `item.isBound()` in `LazyIngredient.java`.
  - **`artifacts-neoforge-15.1.3.jar` LIVE:** rimosso `swimming.LivingEntityMixin` da `expandability-neoforge-16.0.0.jar` (`META-INF/jarjar/`).
  - **`SubtleEffects-neoforge-26.4-1.15.3.jar` LIVE:** retargettato `StonecutterMenu$2Mixin.spawnParticles` (rimossi i 2 `float` finali).
  - **`Re-Avaritia-neoforge-26.4-1.4.4-release.jar` LIVE:** `neoforge:registered` su `eio_creative_power` + `mekanism:energy` scalare `long`.
  - **`cc-tweaked-26.4-forge-1.122.0.jar` LIVE:** `HelpingArgumentBuilder.getRequirement()` su `PermissionProviderCheck` + `StringArgument.string()`.
  - **`open-parties-and-claims-neoforge-26.4-0.34.1.jar` LIVE:** 17 file comando convertiti a `StringArgument` / `IntegerArgument` (`SerializableArgument`).
  - **`Yungs-Suite-26.4.jar` (12 mod):** aggiunto `routeMapCodecField` in `yungs-api` + convertiti 46 JSON pre-26.4 negli 8 mod `yungs-*` — **tutti e 52 i vecchi errori `RegistryDataLoader` superati!** (avanza a 62 `worldgen/feature` unbound in `yungsbridges` e `yungsextras`).
  - **`Titanium-Suite-26.4.jar` (3 mod):** `FluidExtractorRecipe.CODEC` su `FluidStackTemplate.CODEC` + 9 JSON `fluid_extractor/*` — **tutti superati!** (resta 1 sola classe: `RewardCommand.class` con `StringArgumentType`).
  - **`kubejs-neoforge-26.4-8.0.6.jar`:** `ChatFormattingMixin` superato (avanza a `FallingBlockEntityMixin`).
- **Benchmark finale JDK 26 + AOT Cache su **`drake666`** (Ryzen 7 9700X, `-Xmx5G`, 159 jar, `port/INTEGRATION_TEST_W23_JDK26.md`)**: **PASS (`rc=0`)**:
  - **159/163 jar (+6 vs W22) / 212 `modId` unici (+7!) + 2 lib / 16/18 suite master / 11.825 advancement (+267!) / 134 compression chain (+41!)**.
  - Cold (no AOT, fresh world): Wall-to-`Done` **`58.924s`**, MC `Done` **`3.857s`**, Total `61.756s`, RSS **`3140.3 MB`**.
  - AOT Train (`w23_jdk26.aot` = `225.1 MB`): Wall-to-`Done` `64.291s`, MC `Done` `1.602s`, Total `79.509s`, RSS `3452.5 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`55.265s`** (**−6.2% vs cold, −14.0% vs train**), MC `Done` **`0.574s`** (**−85.1% vs cold!**), Total **`57.884s`**, RSS **`3807.0 MB`** (Peak `4945.1 MB`).
- **Comandi verificati su `drake666`** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **QA Patch**: **123/123** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.

### Risultati Wave 24 — Tutti i 3 blocker W23 superati (`0` errori `worldgen/feature`, `0` Brigadier grezzi, `4` mixin `kubejs` riparati) (2026-12-15)
- **Fix applicati (tutti `0/0/0/0/0` GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl`, `0` split packages)**:
  - **`Titanium-Suite-26.4.jar`:** `RewardCommand.java` convertito a `StringArgument.word()` (`0` Brigadier `*ArgumentType` grezzi nella suite) — **superato!** Resta solo **1 lambda `.suggests(...)`** in `RewardCommand.java` (`CustomSuggestion.castOrThrow`).
  - **`Yungs-Suite-26.4.jar`:** migrati **23** `yungs-bridges` + **62** `yungs-extras` da `worldgen/configured_feature` a `worldgen/feature` appiattito (`459/459` JSON validi, `0` token pre-26.4) — **tutti i 62 `worldgen/feature` superati!** Restano solo **10 advancement JSON** (`"player": [...]` / `"entity": [...]` array invece di oggetti singoli).
  - **`kubejs-neoforge-26.4-8.0.6.jar`:** audit di tutti i 69 mixin common/server + fix di 4 mixin (`FallingBlockEntityMixin`, `ReloadableServerResourcesMixin`, `SimpleJsonResourceReloadListenerMixin`, `WorldLoaderMixin`) — `FallingBlockEntityMixin` **superato!** Resta **1 descriptor mismatch** in `ReloadableServerResourcesMixin.kjs$init`.
- **Benchmark JDK 26 + AOT esclusivo su `drake666` (`port/INTEGRATION_TEST_W24_JDK26.md`)**: **PASS (`rc=0`)** con **159/163 jar / 212 `modId` unici (+2 lib) / 16/18 suite master / 11.825 advancement / 134 compression chain**:
  - Cold (no AOT, fresh world, `level-seed=2026`): Wall-to-`Done` **`60.370s`**, MC `Done` **`3.330s`**, Total `63.040s`, RSS **`3078.6 MB`**.
  - AOT Train (`w24_jdk26.aot` = `225.3 MB`): Wall-to-`Done` `60.980s`, MC `Done` `1.013s`, Total `77.147s`, RSS `3121.6 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`55.555s`** (**−8.0% vs cold**), MC `Done` **`0.867s`** (**−74.0%**), Total **`58.316s`**, RSS **`3583.7 MB`**.
- **Comandi verificati su `drake666`**: `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`), `POSTCHECK_JAVA_PIDS=0`.
- **QA Patch**: **123/123** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows.

### Risultati Wave 25 + Wave 26 Mega-Swarm — **`162` jar LIVE / `217 modId` unici / `17/18` Suite Verdi / `12.085` Advancement** + **`ftb-quests` & `refined-storage` compilati!** (2026-12-15)
- **Wave 25 — `Titanium-Suite-26.4.jar` (3 mod) PROMOSSA A LIVE (`17/18`!):**
  - Wrap di tutte e 4 le lambda `.suggests(...)` in `RewardCommand.java` e `RewardGrantCommand.java` con `ServerOnlyCustomSuggestion`.
  - `Yungs-Suite`: tutti e 10 i JSON advancement migrati allo schema MC 26.4 (superati in `RegistryDataLoader`; resta 1 sola classe `EndIslandCommand.class` con `BoolArgumentType`).
  - `kubejs`: `ReloadableServerResourcesMixin.kjs$init` fixato + audit di tutti i 55 `@Inject` (`0` errori; `BATIcons` risolto aggiungendo `better-advanced-tooltips`; resta 1 riga `PermissionProviderCheck` in `KubeJSCommands`).
  - Benchmark JDK 26 + AOT esclusivo su `drake666` (`port/INTEGRATION_TEST_W25_JDK26.md`): **160/163 jar / 215 `modId` unici / 17/18 suite / 12.085 advancement (+260!) / 135 compression chain**; Warm AOT **`54.862s`** (**−10.0%** vs cold `60.960s`, MC `Done` **`0.573s`** / **−83.8%**).
- **Wave 26 Mega-Swarm (18 worker paralleli) — 6 nuovi jar MC 26.4 compilati (tutti `0/0/0/0/0` GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl`)**:
  - **`ftb-quests-neoforge-26.4.0.10.jar`** (`1.693.171` B, pubblicato su `mavenLocal()` — **#1 pack blocker compilato!**)
  - **`refinedstorage-neoforge-3.2.1-26.4.jar`** (`4.511.094` B, **1.538 classi**, 448 → 0 errori!)
  - **`AE2NetworkAnalyzer-26.4-1.0.1-neoforge.jar`** (`1.686.818` B, 71 → 0 errori, native RenderPearl; **espansa `AE2-Suite-26.4.jar` a 9 mod**, `2.639` classi, `0` split packages)
  - **`bettercombat-neoforge-3.2.2+26.4.jar`** (`1.044.696` B, 164 classi)
  - **`tectonic-3.0.1-neoforge-26.4.jar`** (`280.159` B, 32 classi)
  - **`ToastControl-26.4-10.0.0.jar`** (`21.039` B, 5 classi — **LIVE!**)
  - **Progressi parziali salvati come patch pulite:** `moonlight` (tutti e 18 gli AT fixati, `createMinecraftArtifacts` OK), `registrate` (50 errori rimasti), `super-factory-manager` (247 → 71 errori, `0/0/0/0/0` GL), `immersive-vehicles` (234 → 155 errori, `0/0/0/0/0` GL), `the-undergarden` (30 file, `0/0/0/0/0` GL), `nourished` (49 file, `0/0/0/0/0` GL, `Marieslib` compilato), `flux-networks` (50 file, MDG 2.0.150), `oritech` (deps OK, `0/0/0/0/0` GL), `platform` (MDG 2.0.150 + AT).
- **Benchmark finale JDK 26 + AOT esclusivo su `drake666` (`port/INTEGRATION_TEST_W26_JDK26.md`)**: **PASS (`rc=0`)** con **`162` jar / `217` `modId` unici (+2 lib) / `17/18` suite master / `12.085` advancement / `135` compression chain** (**+`better-advanced-tooltips` e `ToastControl` nuovi verdi!**):
  - Cold (fresh world, `level-seed=2026`): Wall-to-`Done` **`58.926s`**, MC `Done` **`3.487s`**, Total `61.596s`, RSS `3730.8 MB`.
  - AOT Train (`w26_jdk26.aot` = `226.6 MB`): Wall-to-`Done` `62.494s`, MC `Done` `0.986s`, Total `76.656s`, RSS `3133.5 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`55.833s`** (**−5.2% vs cold, −10.7% vs train**), MC `Done` **`0.655s`** (**−81.2%!**), Total `58.417s`, RSS `3719.2 MB`.
- **Follow-up rapidi W27 (7 micro-fix da 1 riga ciascuno):** `kubejs` (`KubeJSCommands` `PermissionProviderCheck`), `Yungs-Suite` (`EndIslandCommand.class` `BoolArgumentType`), `AE2NetworkAnalyzer` (guard client-dist su `AEAnalyser.guiRegister`), `refinedstorage` (`"recipe"`→`"recipes"` + tag `#refinedstorage:controller`), `tectonic` (`WorldCarverMixin`), `ftb-quests` (`>= 2604.0` version match), `bettercombat` (`player_animation_library` vs `playeranimator`).
- **QA Patch**: **134/134** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows (`BAD=0`, `CRLF=0`).

### Risultati Wave 27 — **`kubejs`, `rhino`, `refined-storage` & `AE2-Suite` (9 mod) LIVE (`165/168` jar, `221 modId`, `12.197` advancement)** + **`Registrate`, `SFM`, `Immersive-Vehicles`, `mekanism-unleashed`, `mekagenjei` compilati!** (2026-12-15)
- **Nuovi LIVE GREEN (`rc=0` su `drake666`, `port/INTEGRATION_TEST_W27_JDK26.md`):**
  - **`kubejs-neoforge-26.4-8.0.6.jar` + `rhino`** (fix `KubeJSCommands` + 3 file comando su `PermissionProviderCheck` / `SuggestionProviders.serverOnly` / `StringArgument`).
  - **`refinedstorage-neoforge-3.2.1-26.4.jar`** (`1.538` classi, 84 advancement `"recipe"`→`"recipes"` + tag `#refinedstorage:controller`).
  - **`AE2-Suite-26.4.jar` (9 mod incl. `ae2netanalyser`!)** (`AEAnalyserClient` isolato su `Dist.CLIENT`; 1 fix JSON `analyser.json` verificato su `drake666`).
- **Altri 5 nuovi jar MC 26.4 compilati (tutti `0/0/0/0/0` GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl`):**
  - **`Registrate-MC26.4-1.6.0+nknown.jar`** (`50 → 0` errori, pubblicato su `mavenLocal()` — **fondamenta #1 di Create!**)
  - **`Super Factory Manager (SFM)-MC26.4-4.34.0-slim.jar`** (`1.246` classi, `342 → 0` errori!)
  - **`Immersive-Vehicles-26.4-24.0.0.jar`** (`749` classi, `155 → 0` errori, native RenderPearl, solo LAN privata — zero leak in `port/patches/`)
  - **`mekanism_unleashed-0.3.4.jar`** (`12 → 0` errori), **`mekagenjei-1.2.jar`** (`70 → 0` errori)
  - **`ftb-quests-neoforge-2604.0.10.jar`** (version bump `2604.0.10`, `mavenLocal()`, sostituisce `26.4.0.10`)
- **Progressi parziali salvati come patch pulite:** `flux-networks` (**466 → 128 errori, −72.5%, 17 GLFW → 0!**), `moonlight` (**`RegSupplier` vs `sealed interface Holder` risolto, 746 → 496 errori!**), `the-undergarden` (`1.531 → 1.356`), `farmers-delight` (`16 → 33` file).
- **Benchmark JDK 26 + AOT esclusivo su `drake666` (`165` jar / `221 modId` / `17/18` suite / `12.197` advancement [+112!] / `135` compression chain):**
  - Cold (fresh world, `level-seed=2026`): Wall-to-`Done` **`64.623s`**, MC `Done` **`3.733s`**, RSS `3246.6 MB`.
  - AOT Train (`w27_jdk26.aot` = `235.1 MB`): Wall-to-`Done` `64.106s`, MC `Done` `1.130s`, RSS `3121.2 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`56.780s`** (**−12.1% vs cold**), MC `Done` **`0.622s`** (**−83.3%!**), Total `59.517s`, RSS **`3285.6 MB`**.
- **Follow-up rapidi W28:** `Yungs-Suite` (`yungsapi` `NoiseChunkAccessor` `cellHeight`), `ftb-quests` (4 `BoolArgumentType`), `tectonic` (`TectonicNeoforge:55` `NoSuchElementException`), `ae2netanalyser` (persist `analyser.json` `"recipes"`), `better-combat` (richiede ZigyTheBird `player_animation_library`, non KosmX `playeranimator`).
- **QA Patch**: **138/138** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows (`BAD=0`, `CRLF=0`).

### Risultati Wave 28 — **`18/18` SUITE MASTER LIVE GREEN!! (`166` jar / `233 modId` unici / `12.207` advancement)** + **`FarmersDelight`, `Alex's Mobs`, `Flywheel`, `FluxNetworks`, `JER`, `Applied-Mekanistics`, `MekanisticRouters`, `ModelFix` compilati!** (2026-12-15)
- **Traguardo storico `18/18` suite master LIVE (`rc=0` su `drake666`, `port/INTEGRATION_TEST_W28_JDK26.md`):**
  - **`Yungs-Suite-26.4.jar` (12/12 mod) PROMOSSA A LIVE!** (`NoiseChunkAccessor` sostituito con MC 26.4 `noiseChunk.volume()`).
  - **`AE2-Suite-26.4.jar` (9/9 mod, source jar non patchato!) LIVE!** (`analyser.json` fixato alla sorgente).
  - **`Mekanism-Suite-26.4.jar` (6/6 mod) verde mantenuta** (build 8-mod isolata su `mekanism_unleashed` `MixinDigiMiner`).
- **+8 nuovi jar MC 26.4 compilati (tutti `0/0/0/0/0` GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl`):**
  - **`alexsmobs-2.2.3-neoforge+26.4-SNAPSHOT.jar`** (`27.6 MB`, `691 → 0` errori, guard Stonecutter `>=26.4`!)
  - **`FarmersDelight-26.4-1.3.0.jar`** (`256` classi, `1.000+ → 0` errori!)
  - **`flywheel-neoforge-1.0.7-mc26.4.jar`** (`315` classi, `mavenLocal()`, Vulkan-safe `OFF`-backend — **2ª lib core di Create!**)
  - **`FluxNetworks-26.4-8.1.0-SNAPSHOT.jar`** (`466 → 0` errori!)
  - **`mekanisticrouters-1.2.0.jar`** (Mekanism 10.8 Transfer API + Modular Routers 26.4!)
  - **`Applied-Mekanistics-1.6.0+26.4.jar`** (AE2 26.4 + Mekanism 10.8 `ChemicalResource`!)
  - **`JustEnoughResources-NeoForge-26.4-1.10.1.local.jar`** (`129` file, `0` errori!)
  - **`modelfix-neoforge-26.4-26.4-1.12.jar`** (`11` file, `0` errori!)
- **Progressi parziali salvati come patch pulite:** `the-undergarden` (**1.356 → 502 errori, −63%!**), `moonlight` (**496 → 244 errori, −50.8%!**), `oritech` (**`FluidContent`/`Tuple`/`BlockPos`/`Mth.clamp`/`RenderPipelines` tutti a 0 errori!**), `ponder` (`27` file, `0` GL), `more-mekanism-processing` (`0` GL).
- **Benchmark JDK 26 + AOT esclusivo su `drake666` (`166` jar / `233 modId` unici [+12!] + 2 lib / `18/18` suite / `12.207` advancement [+10!] / `135` compression chain):**
  - Cold (fresh world, `level-seed=2026`): Wall-to-`Done` **`66.364s`**, MC `Done` **`4.127s`**, RSS `3228.8 MB`.
  - AOT Train (`w28_jdk26.aot` = `237.2 MB`): Wall-to-`Done` `66.355s`, MC `Done` `1.098s`, RSS `3341.0 MB`.
  - **Warm AOT Run (`r2`):** Wall-to-`Done` **`58.981s`** (**−11.1% vs cold**), MC `Done` **`0.604s`** (**−85.4%!**), Total `61.664s`, RSS **`3109.9 MB`**.
- **Follow-up rapidi W29 (6 micro-fix):** `ftb-quests` (`EditModeCommand$$Lambda` `PermissionProviderCheck`), `SFM` (`Dist.CLIENT` su `SFMMenuScreens.register`), `FluxNetworks` (`.setId(...)`), `tectonic` (`pack is null` :48), `Immersive-Vehicles` (`"item"`→`"id"` + `"minecraft:chain"`), `mekanism_unleashed` (`MixinDigiMiner` `@Shadow getDelay()I`).
- **QA Patch**: **141/141** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows (`BAD=0`, `CRLF=0`).

### Risultati Wave 29 — **`ftb-quests`, 8-mod `Mekanism-Suite` & `Immersive-Vehicles` LIVE (`168` jar / `237 modId` unici / `12.229` adv)** + **`The_Undergarden`, `Oritech`, `Ponder`/`Catnip`, `Moonlight :common`, `MoreMekanismProcessing` compilati + `Create` scaffolded!** (2026-12-15)
- **Nuovi LIVE GREEN (`rc=0` su `drake666`, `port/INTEGRATION_TEST_W29_JDK26.md`):**
  - **`ftb-quests-neoforge-2604.0.10.jar`** (`13` `.requires(...)` → `Commands.hasPermission`).
  - **`Mekanism-Suite-26.4.jar` (8/8 mod!, +`mekanism_unleashed`, +`mekagenjei`)** (`MixinDigiMiner` fixato su Mekanism 10.8!).
  - **`Immersive-Vehicles-26.4-24.0.0.jar` (`mts`, `749` classi, RenderPearl, solo LAN privata)** (tutti i 47 `data/mts/**/*.json` fixati!).
- **+6 nuovi jar MC 26.4 compilati (tutti `0/0/0/0/0` GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl`):**
  - **`The_Undergarden-26.4-0.9.9.jar`** (`45.59 MB`, `496` classi, **`1.531 → 0` errori!**)
  - **`oritech-2.0.0-exp18.jar`** (`11.67 MB`, `751` classi, **`503 → 0` errori!**)
  - **`ponder-neoforge-1.0.99999+mc26.4.jar`** (`178` classi, `mavenLocal()` — **3ª e ultima lib core di Create!**)
  - **`catnip-neoforge-1.0.99999+mc26.4.jar`** (`373` classi, `mavenLocal()`)
  - **`moonlight-26.1.2-4.4.3-common.jar`** (`:common` **`746 → 0` errori!**, `1.76 MB`, `mavenLocal()`)
  - **`MoreMekanismProcessing-26.4-6.8.jar`** (`80` slurry JSON Mekanism 10.8!)
- **`create` core (`2.016` file) scaffolded su MDG `2.0.150` / NF `26.4.0.32-beta` / JDK 25** (`createMinecraftArtifacts` GREEN, cablato su `Registrate` + `Flywheel` in `mavenLocal()`, `0` riferimenti GL/GLFW/`GlStateManager` attivi!).
- **Progressi parziali salvati:** `platform` (`1.000+ → 446` errori, tutti i 25 `@ExpectPlatform` rimossi), `trimmed` (`266 → 148`), `building-gadgets2` (MDG 2.0.150 scaffolded), `mekanism-weapons` / `mekanism-lasers` / `compact-mekanism-machines-plus` (`createMinecraftArtifacts` GREEN, `0` GL).
- **Benchmark JDK 26 + AOT esclusivo su `drake666` (`168` jar / `237 modId` unici [+4!] + 2 lib / `18/18` suite / `12.229` advancement [+22!] / `135` compression chain):**
  - Cold (fresh world, `level-seed=2026`): Wall-to-`Done` **`66.297s`**, MC `Done` **`4.912s`**, RSS `3396.2 MB`.
  - AOT Train (`w29_jdk26.aot` = `239.6 MB`): Wall-to-`Done` `65.128s`, MC `Done` `1.066s`, RSS `3356.3 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`61.328s`** (**−7.5% vs cold**), MC `Done` **`0.836s`** (**−83.0%!**), Total `64.009s`, RSS `3574.7 MB`.
- **QA Patch**: **144/144** `port/patches/*/changes.patch.txt` verificati UTF-8 no BOM, `NUL=False`, LF, 0 percorsi assoluti Windows (`BAD=0`, `CRLF=0`).

### Audit completo 324 jar, fix swarm (`C1`–`C5`, `E1`–`E2`, `N1`–`N21`) e validazione client/server (2026-12-18)
- **Report consolidato:** [`port/AUDIT_324_MODS.md`](../port/AUDIT_324_MODS.md) (consolida e deduplica `port/AUDIT_BATCH_1.md`–`8.md` con copertura **324/324** jar unici, `0` duplicati, `0` mancanti, `0` jar firmati, `0` `modId` esterni duplicati, più i moduli sorgente repo-only `oalgocraft-client` e `techoptimizer`). Il pack **1.21.1** (`kubejs/` e `config/` tracciati in git) resta invariato.
- **39/39 patcher riproducibili (`port/tools/patch_*.py`):** tutti verificati con `--check` (`RC=0`, `58.0s` totali, Python 3.12, idempotenti, preservano `ZipEntry.STORED` + CRC32 + size sui JiJ interni):
  - **1** base (`patch_neoforge_26_4_32.py`, 324 jar scansionati), **8** batch patcher M1–M8 (`patch_worldgen_26_4.py`, `patch_suites_26_4.py`, `patch_libs_26_4.py`, `patch_worldgen_extra_26_4.py`, `patch_tech_26_4.py`, `patch_magic_26_4.py`, `patch_food_decor_26_4.py`, `patch_client_qol_26_4.py`), **30** swarm patcher (`patch_swarm_*.py`), più `verify_pack_audit.py` e `verify_world_create.py` (con attesa post-JEI `--jei-timeout 60`, `--settle-world 20` default e ricontrollo log/crash-report post-shutdown).
- **Principali fix applicati (`C1`–`C5`, `E1`–`E2`, `N1`–`N21`):**
  - **Iniziali (`C1`–`C5`, `E1`–`E2`):** `supplementaries` `CompatSodiumFluidRendererMixin` (`C1`), `comforts` JiJ `spectrelib` rimozione `FriendlyByteBuf.writeMap` (`C2`), `mysterious_mountain_lib` `TradeWithVillagerInvoker` + `OalgoItemSetPredicate` (`C3`), `StreamCodec.unit` `equals`/`hashCode` su 6 mod (`C4`), `Immersive-Vehicles` null-player guard in shutdown (`C5`), `jegn` 5 animazioni GeckoLib (`E1`), `pointblank` `createDirectories` (`E2`).
  - **Infrastruttura:** `Registrate` `OneTimeEventReceiver` (dispatch per-registry + flush sincronizzato per-owner), migrazione **12.766** loot table su **87** jar (`patch_swarm_loot_26_4.py`), guardia `FMLEnvironment.getDist().isClient()` in `ImmediatelyFastMixinPlugin` per il drop 324/324 verbatim su server dedicato.
  - **Runtime & JEI (`N1`–`N21`):** `oritech` registry `oritech:augments` (`N1`), `tacz` JiJ `simplebedrockmodel` `ServerOnlyCustomSuggestion` (`N2`), `createoreexcavation` `getOutput()` (`N3`), `Mantle` `OPTIONAL_STACK_NBT` + 123 tag `forge:`->`c:` in `TinkersConstruct` (`N4`), guardie `ClientPayloadContext.player()` su `Immersive-Suite` e 3 carrier `l2serial` (`N5`), `Mantle`/`TinkersConstruct` `MaterialRecipePattern` (`N6`), `Immersive-Vehicles` `IdentityHashMap` pre-ID (`N8`), `marieslib` `ConcurrentHashMap` (`N12`/`N18`), `CreateRecipeHelper.getIngredients` (`2.653` errori fan JEI -> `0`) + 10/10 errori `PluginCaller` (`N13`), fix sistemico `static Minecraft.getInstance()` (**386** `GETSTATIC` riscritti su 24 jar esterni + 6 JiJ, 69 classi, `N16`), `aether` `SkyrootBucketWrapper` (`N17`), `Yungs-Suite` + `Zeta` (`OalgoWorldGenRegionMixin`) per `204x` `DevUtil` unsafe read (`N19`), fix pure-JSON su 4 libri Patchouli in `goety`/`pneumaticcraft`/`Titanium-Suite` (`N20`), ripristino SPI Lucene 10.1 (`Lucene101PostingsFormat`, `StandardTokenizerFactory`) in `ars_nouveau` (`N21`), icone 16x16 `worn_notebook`/`rune` e clamp `count` stufati in `letsdo-meadow`.
- **`oalgocraft-core` (`port/mods-src/oalgocraft-core/`):** `211.042` B, `163` entry (`65` JSON worldgen 26.4), **18** mixin comuni + **9** mixin client (`OalgoMixinPlugin`, `FallbackItemDefinitionPack`, `RecipeManagerMixin`, `LegacyDataMapBridge`, `N7` `LegacySuggestionAdapter`, `N9` `ClientPacketListenerMixin`, `N10` `GenericPacketSplitterMixin`, `N11` `ConfigureMainRenderTargetEventMixin` + `ClientHooksMixin`, `N14` `InputConstantsMixin` + `InputKeyGuard`, `N15` `IFluidExtensionMixin`), **51/51** unit test Gradle/JUnit **PASS** (`SHA-256`: `a36cedd45ff3597706e67b4f2a5c406698a8f6cb4737b04c2e264bb963b78f8b`).
- **Risultati verifiche (`#6` baseline: `4 FATAL`, `11 ERROR` [7 reali], `9.565 WARN`; pre-M1: `1.543 ERROR`, `88.448 WARN`):**
  - **Run 10 client (Vulkan, `727.2s`):** **PASS (`RC=0`)** — mondo 3D giocabile (`blocks.png 16384x8192x4`), **`0 FATAL`**, **`0` nuovi crash** (`16` totali), `0` NPE, `0` CME, `0` errori JEI (`2.697 -> 0`), **`255 WARN` (`-97,3%`)**, shutdown pulito con salvataggio di tutte le 15 dimensioni (solo `204` `N19` + `4` `N20` + `1` `N21` `stderr`, poi risolti in Run 11).
  - **Run 11a client parziale (`--settle-world 30`):** **`0 FATAL`**, **`0` nuovi crash**, **`N19 = 0`**, **`ItemStackTemplate: 2 -> 0`**, `OalgoWorldGenRegionMixin` applicato senza errori, **`248 WARN` (`-97,4%`)**; screenshot scattato `11,3s` prima della fine di `PlayerLoggedInEvent` (`70,7s`).
  - **Run 11 server dedicato (`drake666`, 324/324 verbatim):** **PASS (`rc=0`)** — parità SHA-256 `324/324`, boot `175,8s` (`Done (10.907s)!`), **`0 FATAL`**, **`0 ERROR`**, **`139 WARN`**, `0` crash report, 0 hit sui 9 mixin client, tutte le 6 dimensioni `oalgocraft:age07..age16` create e salvate, `stop` pulito in `17,5s`.
  - **Stato onesto Run 11 client:** il replay completo su `drake666` (`F:\oalgo_cli_test\`, già preparato e validato in `--dry-run`) è stato rimandato perché sull'host restavano `4,2 / 31,1 GB` di RAM libera per un carico di lavoro esterno attivo; `N20` (audit 3.518 entry Patchouli), `N21` (round-trip Lucene Java 25) e le icone `worn_notebook`/`rune` (JSON + PIL) sono verificati staticamente/via test unitari in attesa del prossimo avvio live del giocatore.
- **Sync 1:1 completato:** tutti i `324/324` jar allineati tra `%LOCALAPPDATA%\OalgoCraft\_client\game\mods`, bucket Cloudflare R2 `mod` (`227` caricati, `97` invariati; `324/324` oggetti flat single-part con ETag MD5 e dimensione identici, `0` multipart, `0` mancanti/extra) e mirror locale (`225` copiati, `99` invariati; `324/324` SHA-256 identici, `part-01`..`part-10` `<= 39` jar/parte, `0` duplicati/obsoleti; `138` copie extra/obsolete salvate in backup non distruttivo).

#### Follow-up Run 11–13: verifiche live e fix `N22`–`N26` (2026-12-18)
- **Run 11 client (host remoto, `8.397` righe, `RC=1`):** verificati live **`N19 = 0`** (`DevUtil` = `0`, `OalgoWorldGenRegionMixin` pulito), **`N20 = 0`** (tutti i **13** libri Patchouli compilati senza errori), **`N21 = 0`** (`Documentation loaded in 109ms`), **`ItemStackTemplate = 0`** (`letsdo-meadow`) e `PlayerLoggedInEvent` completo (`22.391` advancement). Emersi due crash al tick 21 (`N22` client tick, `N23` server tick) e il fratello `N23b` tramite scansione sui 324 jar (`4 FATAL`, `9 ERROR`, `272 WARN`).
- **Run 12 client (host remoto, `8.609` righe, `472s`, `RC=1`):** verificati live **`N22 = 0`**, **`N23 = 0`**, **`N23b = 0`**, **`0` crash client** e **`0` altri errori reali** oltre a `N24`–`N26` (`3 FATAL`, `10 ERROR`, `307 WARN`, `1` crash server).
- **Nuovi fix (`N22`–`N26`, totale `44/44` patcher = `1` base + `8` batch + `35` swarm):**
  - **`N22` (`patch_swarm_run12_subtleeffects_26_4.py`):** `SubtleEffects` — protetti entrambi i call-site dinamici di `Math.clamp` (`SplashEmitter.<init>` e `ParticleSpawnUtil.spawnHeatedWaterParticles`) quando `min > max`.
  - **`N23` (`patch_swarm_run12_mowziesmobs_26_4.py`):** `mowziesmobs` — null-guard su `StructureManager.getStructureAt` (`@Nullable` in MC 26.4) in `ServerEventHandler.onSpawnPlacementCheck:819`.
  - **`N23b` (`patch_swarm_run12_alexscaves_26_4.py`):** `alexscaves` — null-guard `oalgo$safeGetPieces` su tutti e 3 i call-site di `StructureStart.getPieces()` in `MobWanderThroughStructureGoal`.
  - **`N24` (`oalgocraft-core`, `TemptRangeAttributeCompat`):** listener comune sul mod bus a `EventPriority.LOWEST` su `EntityAttributeModificationEvent` che aggiunge `Attributes.TEMPT_RANGE` (default `10.0`, non sincronizzato lato client) dove mancante, saltando `EntityTypes.PLAYER` e `EntityTypes.ARMOR_STAND` e preservando i valori esistenti (protegge `Quark` `VillagersFollowEmeraldsModule`, tutti i `118` chiamanti `TemptGoal`, `26` sottoclassi e `TemptingSensor`).
  - **`N25` (`patch_swarm_run13_blueprint_26_4.py`):** `blueprint` — `LevelDataReceiver` (`CopyOnWriteArrayList`, registrazione sincronizzata, snapshot immutabile `List.copyOf`, `oalgo$ensurePopulated`) + `ServerLevelMixin` (`volatile levelData` lock-free fast path e crescita lazy copy-on-write sincronizzata), risolvendo tutte le `11` feature/placement di `environmental`.
  - **`N26` (`patch_swarm_run13_iv_26_4.py`):** `Immersive-Vehicles` — pre-popolamento in `BuilderEntityExisting.<clinit>` delle 3 factory built-in (`EntityPlayerGun`, `EntityPlacedPart`, `EntityVehicleF_Physics`) via `LambdaMetafactory`.
- **`oalgocraft-core` aggiornato:** `212.291` B, `164` entry (`18` mixin comuni + `9` client invariati), **`53/53`** unit test Gradle/JUnit **PASS** (il boot live del mod bus ha registrato `minecraft:tempt_range` su `57` entity type), `SHA-256`: `e76d24a06317c54211b686ab45deb1539dd48ba8ef81608c9393b9b7a159dd6d`.
- **Stato onesto di verifica (`N24`–`N26`):** nessun ulteriore avvio live di Minecraft su richiesta dell'utente; `N24`–`N26` sono verificati staticamente e tramite unit/runtime test Java 25 (`ClassFile.verify -Xverify:all`, `53/53` test NeoForge JUnit, test concorrente a 8 thread su `blueprint`, `0` errori). La conferma live di `N24`–`N26` e dell'icona `ars_nouveau:worn_notebook` (slot 3 hotbar) è rimandata al prossimo avvio del giocatore.
- **Delta sync 6 jar completato (`324/324` parità):** sincronizzati i `6` jar modificati (`SubtleEffects`, `mowziesmobs`, `alexscaves`, `oalgocraft-core`, `blueprint`, `Immersive-Vehicles`; `122,81 MB`, `318` invariati) verso bucket Cloudflare R2 `mod` e mirror locale con parità `324/324` verificata (`0` mismatch MD5/SHA-256/dimensione, `0` duplicati/multipart), e sweep completo `44/44` patcher `PASS` (`83,7s`; dettagli e latenti in [`port/AUDIT_324_MODS.md`](../port/AUDIT_324_MODS.md), inclusi i 4 comandi debug op-only di `twilightforest`).

#### Follow-up Wave 2–4: ABI `40 -> 0`, ottimizzazioni, fix `N27`–`N30` e Run 13b–14 (2026-12-18)
- **Verifica ABI pack-wide (`142.747` classi su `324` jar esterni + `183` JiJ, `5.416` link `@Mixin`):** **`40 -> 0`** rotture `CRITICAL` MC/NF/FML (`-100%`), **`11 -> 0`** rotture cross-mod/same-jar non protette (`-100%`), **`+0`** nuovi problemi introdotti (`5.203 -> 5.152` righe grezze, `0` file mixin mancanti). I riferimenti legacy Mekanism chemical in `pipez` (`26`) e `trashcans` (`17`) sono protetti dietro `oalgo$hasLegacyMekApi()` (restano pienamente attivi tubi/cestini item/fluid/energy/universal; per i gas si usano i Pressurized Tube di Mekanism); i `30` riferimenti GeckoLib 4 in `journeymap` sono già protetti via reflection.
- **`52/52` patcher riproducibili (`1` base + `8` batch + `43` swarm, `+8` nuovi) + `apply_26_4_perf_configs.py`:** tutti **`RC=0`** nello sweep completo (`91,45s`). Nuovi patcher in `port/tools/`:
  - **`patch_swarm_w2_abi_core_26_4.py` (`12` jar + `1` verifica):** `FluidTintSource.colorAsStack`, 4 `OalgoMenuProviderWrapper` (`easy-villagers`, `pipez`, `BuildingWands`, `supermartijn642corelib`), `OalgoNullStreamCodec`, guardie `oalgo$hasLegacyMekApi()` (`pipez`/`trashcans`), `Mekanism-Suite` `onDamageBlock`, `fzzy_config` `keyOrNull`, `architectury` overload `BlockAndLightGetter`, `FramedBlocks` Catnip, `kotlinforforge!kfflib` `rotateAround` (`STORED`).
  - **`patch_swarm_w2_abi_compat_26_4.py` (`13` jar, `31` classi):** port GUI MC 26.4 completo di `comforts!spectrelib` (`15` classi, `21` siti ABI, `STORED`), guardia automatica stencil `tacz`, fallback tint `aether` per DH, `JER` `LootTableHelper`, `twilightforest` 4 comandi op-only + cache `FieryBlock`, `Immersive-Vehicles` 2 `MTSERROR -> INFO`, 3 guardie latenti `IPayloadContext.player()` (`journeymap!common-networking`, `Darkhax-Suite`, `GlitchCore`), `ExtremeReactors2` rimozione 2 SPI obsoleti, `supplementaries`, `SubtleEffects!mixinconstraints`, `kubejs` `LivingEntityKJS`.
  - **`patch_swarm_w2_data_glm_26_4.py` (`9` jar, `48` JSON):** migrazione `12` GLM (`garnished` 9, `repurposed_structures` 1, `Immersive-Suite` 1, `balm` 1; chiave dispatch interna `"type"`; `alexsmobs` verificato valido) e **`19/19`** WARN Patchouli risolvibili (`20 -> 1`, inclusi `pneumaticcraft`, `McJty-Suite`, `irons_spellbooks`, `Titanium-Suite`, `modular-routers`).
  - **`patch_swarm_w2_quark_adv_26_4.py` (`Quark`):** spostato `@At` di `ServerAdvancementManagerMixin` su `Stream.forEach` (`AFTER`, prima di `aload_3`) e corretto il filtro invertito di `AutomaticRecipeUnlockModule.removeRecipeAdvancements` (`26.292 -> 3.520` advancement server / `22.391 -> 923` client; **`PlayerLoggedInEvent` `76,1s -> 2,95s`**, ~`26x` più veloce).
  - **`patch_swarm_w2_perf_26_4.py` (`13` jar, `18` classi):** ottimizzazioni hot-path bytecode (`occultism`, `letsdo-herbalbrews`, `letsdo-farm_and_charm`, `nourished`, `Iceberg-Suite`, `jegn`, `Re-Avaritia`, `artifacts`, `bettercombat`, `Create Encased`, `ars_nouveau`, `cataclysm_spellbooks`, `oritech`) + fix ABI cloth-config 26.4 in `artifacts`.
  - **`N27`–`N28` (`patch_swarm_w4_jer_entities_26_4.py`):** `irons_spellbooks` `SyncedSpellData` (ID entità lazy con `oalgo$safeGetId`) ed `environmental` `DynamicInventory` (`HashSet` -> `Set` su `IdentityHashMap` per `Slabfish`), risolvendo tutti i `14` errori pre-ID in `jeresources:mob`.
  - **`N29` (`patch_swarm_w4_dh_race_26_4.py`):** `DistantHorizons` `DhClientServerLevel` — `10` call-site `this.clientside` instradati su `9` helper `oalgo$*` null-safe (`47/47` JiJ `STORED` intatti).
  - **`N30` (`patch_swarm_w4_ars_nav_26_4.py`):** `ars_nouveau` `MinecoloniesAdvancedPathNavigate.createPathFinder` -> `super.createPathFinder` (fix spawn `Starbuncle` e `AmethystGolem`; `0` fratelli su `320` jar).
  - **`apply_26_4_perf_configs.py`:** configurazioni perf runtime idempotenti sotto `_client/game/config/` (`DistantHorizons.toml`, `entityculling.json`, `servercore/config.yml`, `immersive_optimization.json`, rimozione duplicato `nourished/locks.json`), senza toccare `config/` in git.
- **Unit test Gradle (`101/101` PASS, Gradle `9.9.4` / JDK `25`):**
  - `oalgocraft-core-1.0.0-mc26.4.jar` (`216.042` B, `165` entry, `SHA-256`: `3a749aabb854f0c6046114e6a832b744ee3e7720826f6abcd438c06d3428880e`): ottimizzazioni hot-path (`AgeState` cache `UUID -> Integer`, `CoreEvents` hook ciclo di vita e dedup `AgeStatePayload`, `QuestAgeProgression` throttle 30s + `mtime`/`size`, costanti `Component` condivise, lookup `AgeRules.ageById` O(1) e tag lazy in `ItemAges.compute`, `StructureGateEvents`, `FallbackItemDefinitionPack`), **`57/57` PASS** (`14` suite; `18` mixin comuni + `9` client invariati).
  - `techoptimizer-1.0.0-mc26.4.jar` *(solo repo, non copiato in `mods/`; `130.588` B, `91` entry)*: mappe primitive fastutil, percorsi hot-path zero-`Optional`, invalidazione O(entry-per-chunk) e snapshot telemetria differito, **`44/44` PASS** (`9` suite).
- **Verifiche live client (host di test remoto 16 GB / GTX 1060, Vulkan):**
  - **Run 13b (`RC=0`, `1.058,9s`, `9.564` righe):** terreno 3D bamboo verificato, **`0 FATAL`**, `0` crash, `277 WARN` (`-97,1%`), `PlayerLoggedInEvent` **`3,3s`**, verificati live `N24` (`721` entity type), `N25=0`, `N26=0`, `MTSERROR=0`, `Quark` `26.292 -> 3.520` advancement; emersi `N27`–`N30`.
  - **Run 14 (`RC=0`, `1.025,8s`, `8.386` righe):** **`0 FATAL`**, **`0` crash**, **`0` `ERROR` reali** (`10` totali: `3` esterni offline + `7` avvisi timer plugin JEI), **`270 WARN` (`-97,2%`)**, `0 NPE`, `0 CME`, `0 C5`, `0 MTSERROR`, `N27`–`N30 = 0`, **`PlayerLoggedInEvent` `2,95s`**, `blocks.png-atlas 16384x8192x4`, `3.520` advancement server / `923` client, e icona 2D `ars_nouveau:worn_notebook` nello slot 3 hotbar **verificata visivamente** (`mag=0, blk=0`).
- **Delta sync 51 jar completato (`324/324` parità, `1.584.863.337` B):** sincronizzati i `51` jar modificati (`447,06 MB` / `447.055.345` B, `273` invariati) verso bucket Cloudflare R2 `mod` (`13,4s`, `0` retry) e mirror locale a 10 parti (`3,1s`) con parità esatta `324/324` verificata (`0` multipart, `0` duplicati/obsoleti, `0` mismatch). Dettagli completi e tabella aggiornata in [`port/AUDIT_324_MODS.md`](../port/AUDIT_324_MODS.md).

#### Follow-up Run 15: disconnessione all'ingresso, crash e texture dei mob, fix `N31`–`N37` (2026-12-18)
- **`patch_swarm_run15_mobs_26_4.py` (`22` jar):** un solo patcher idempotente, `--check` restituisce `1` sui jar non corretti.
  - **`N31` (`irons_spellbooks`, `ftb-quests`):** `SpellArgument` e `ChangeProgressArgument` senza `equals`/`hashCode`; il client veniva disconnesso entrando in un mondo.
  - **`N32` (`environmental`, `upgrade_aquatic`):** `AtlasManager.getAtlasOrThrow` vuole l'id della definizione dell'atlas, non quello della texture; crash appena uno slabfish o un glow squid era visibile.
  - **`N33` (`geckolib`):** rimossi `addGeckolibData`/`hasGeckolibData` da `EntityRenderStateMixin` e `BlockEntityRenderStateMixin`: usavano una mappa privata mentre le letture passano da `getDataMap()`, che molte mod sostituiscono (`NullPointerException`).
  - **`N34` (`9` jar, `343` file):** GeckoLib 5.6 carica solo `assets/<ns>/geckolib/{models,animations}`; copiati lì i vecchi `geo/` e `animations/`, con un nome che mantiene l'id richiesto dalla mod.
  - **`N35` (`10` jar, `31` percorsi):** texture vanilla spostate in 26.4. Quattro mob di `ars_nouveau` usano ora una texture predefinita esistente: le varianti colorate di Drygmy, Wixie e Whirlisprig mostrano il colore predefinito.
  - **`N36` (`mowziesmobs`):** `ItemLayer` passava un'entità `null` a `updateForNonLiving` (crash con il Ferrous Wroughtnaut).
  - **`N37` (`goety`, `66` punti in `64` classi):** `hurtServer` chiamava `super.hurtOrSimulate`, che richiama `hurtServer`: ricorsione infinita al primo danno. Ora chiama `super.hurtServer`.
- **Ancora aperti:** quadrato marrone sopra la testa e maschere fuori posto degli Umvuthana (`mowziesmobs`); altri usi di `getAtlasOrThrow` con l'id della texture (`catnip`/Create, `nuggets`, `journeymap`, `Re-Avaritia`, `kubejs`), mai visti andare in crash.
- I jar corretti non sono ancora nel bucket R2: finché non si applica il patcher e si sincronizza, il launcher scarica le versioni vecchie.
#### Follow-up P1–P2l, Run B10 e Clean Run C (2026-12-18 / 2026-12-19)
- **Nuovi patcher idempotenti (`30` script `port/tools/patch_swarm_p*.py` rispetto a `main` `bfc8c6bc`; `patch_swarm_polish_26_4.py` era già su `main`):** aggiunte le fasi `p1` (ottimizzazione peso `-112.436.167` B / `-107,23 MiB` / `-7,09%` su `110` jar aggiornati rispetto alla baseline R2 `1.584.863.337` B, sicurezza blocchi, atlanti), `p2`–`p2i` (fix menu/blocchi/entità `Create`, `Tinkers`, `PneumaticCraft`, `Powah`, `Sophisticated`, `McJty`, `SFM`, `NTGL`, `Goety`, `Supplementaries`), `p2j` (`Undergarden` `SmogParticle` `SpriteSet`, `oalgocraft-core` `6` parent vanilla rimossi in 26.4 + `cube_top` `down:#side`, `Fuzs` `ThrowableBlock` null-owner), `p2k` (`NTGL` null-guard `DeathFxRenderer` + canonicalizzazione `-0.0f` su `Mth.approach` per `IllegalArgumentException: 0.0 > -0.0` in Java 25; `12` jar risanati per `iCCP` corrotti, `.png.mcmeta`, `amendments` `TextureSlots$Resolver 596->0`, atlanti `artifacts`/`ntgl`, e lang `item.quark.hollow_*` + `block.quark.hollow_cherry_log` `it_it`) e `p2l` (`patch_swarm_p2l_assets_26_4.py` per `ModelDiscovery 7 -> 4` su `upgrade_aquatic`, `AE2-Suite` e shim `template_bed.json` in `oalgocraft-core`; `patch_swarm_p2l_bc_grave_26_4.py` per dedup attachment `bettercombat` da `40 pkt/s` e cache lazy `SkullModel` in `gravestone` `GravestoneRenderer`).
- **Fix `oalgocraft-core` e `playtest-mod`:** in `oalgocraft-core` (`ChunkHolderMixin`, `ServerChunkCacheMixin`, `EntityMixin`) risolto il freeze di broadcast subchunk dovuto a rientranza MC 26.4 + NeoForge (`ShieldProjectorTileEntity.getData()` -> `BlockEntity.syncData()` -> `ServerChunkCache.blockChanged()` durante `ChunkHolder.broadcastChanges`, che ripopolava `changedBlocksPerSection[i]` prima dell'azzeramento finale di `hasChangedSections` e `chunkHoldersToBroadcast`) e soppresso `Entity.syncData` su entità già rimosse (`isRemoved()`). In `playtest-mod` (`PlaytestRunner`, `PlaytestState`, `PlaytestClientHooks`, `PlaytestHarnessTest`) aggiunta diagnostica `client_be_sync` per chunk e allineato `INSPECT_AND_QUEUE_MENUS` all'ordine di `ServerPlayerGameMode.useItemOn` (`state.useItemOn(ItemStack.EMPTY, ...)` prima di `state.useWithoutItem(...)`).
- **Configurazione UI, popup e parità mob:** aggiornato `apply_26_4_perf_configs.py` (`immersive_optimization.enableEntities = false`, `servercore` `activation-range` e `breeding-cap` `false`, `entityculling.tickCulling = false`, `simulationDistance: 8`, `mipmapLevels: 3`, `syncChunkWrites: false`). Pulizia del menu di pausa (occhiali Create su riga 2, ingranaggio Supplementaries e bubble onboarding Quark disattivati), disattivazione del promemoria `IV` (`mtsconfig.json` `performModCompatFunctions.value = false`), default `JourneyMap` via `defaultoptions/extra/` (solo minimappa `Xaero` attiva) e `particle_core_config.toml` (`asynchronousTicking = false`) sono gestiti nella PR `#33` (`pack-config`).
- **Verifica live (host di test remoto 16 GB / GTX 1060):**
  - **`Run B10` (`PLAYTEST_COMPLETE`):** **`0` freeze post-`5182` su `61/61` batch**, **`entities 1.767/1.767` (`1.661` pass / `0` fail / `106` skip)**, **`dimensions 14/14` (`0` fail)**, `blocks 6.097/14/59` (`11` timeout `menu_screen_timeout` a 35t e sole **`3` eccezioni** `supplementaries` `cannon`/`notice_board`/`safe`, dimostrate 100% solo-harness per salto di `useItemOn` e corrette in `PlaytestRunner`), `ModelDiscovery 7 -> 4`, `TextureSlots$Resolver 0`, `IV 0`, `EMF 0`, `FATAL 0`, `0` crash.
  - **`Clean Run C` (`324/324` jar puliti, 25 flag JVM di produzione, senza `_oalgocraft-playtest.jar`):** **`0` `FATAL`**, **`0` crash**, **`SimpleBackups` `0` a `t=0`**, `blocks.png-atlas 8192x8192x3`, `items.png-atlas 4096x4096x0`, `ModelDiscovery 4`, `TextureSlots$Resolver 0`, `IV 0`, `EMF 0`, `Unknown entity attachment 0`, `commit_used` stabile (`20,51–20,62 GB`, picco `20,63 GB`, escludendo il picco `32,17 GB` di `B10` legato al churn rapido dello sweep); verificati visivamente Title, HUD (solo `Xaero`), Inventario e Pause Menu. Emersi `5` errori `ThreadingDetector` da `particle_core` `asyncParticleTicking` (3 classi di particelle), risolti con `asynchronousTicking = false` nella PR `#33`.
- **Residui non bloccanti:** `pneumaticcraft:patchouli/electrostatic_compressor.png` corrotto upstream (`bad_crc_IDAT`), `2` PNG assenti (`mcwwindows:window_bar`, `buzzier_bees:glazed_ham`), `12` ref `MaterialBaker` (`14` righe totali), `29` `ModelManager` senza PNG, `4` `ModelDiscovery` mod/builtin, `shield_trim.png` (`16x16 < 64px`), warning vanilla `end_of_frame`, `2` guard `isSpectator()` mancanti upstream solo in modalità Spettatore (`supplementaries` `NoticeBoardBlockTile` e `LunchBoxBlockTile`), e sync finale dei `110` jar aggiornati (`1.000.923.628` B / `954,56 MiB`) su mirror/R2.

#### Follow-up P2m–P2n, ripristino TACZ, rimozione COH e `OalgoRunB16` (2026-12-19)
- **Nuovi patcher idempotenti (`9` script `p2m`–`p2n`, per `39` nuovi patcher totali rispetto a `main` `bfc8c6bc`):**
  - **`patch_swarm_p2m_tacz_26_4.py` (ripristino completo `TACZ`):** `6` classi patchate + `OalgoLazyTabList` + `28` JSON datapack migrati a MC 26.4; ripristina l'export di tutti i **`4.418` file** del gunpack (`GetJarResources` bypassa il rifiuto delle directory in NeoForge 26.4 `JarFileContents.findFile`), rende lazy `TabConfig.DEFAULT_TABS` e le icone di `TabConfig$Deserializer` tramite `ItemStackTemplate.CODEC` (evitando `Components not bound yet` durante il reload), abilita Gson 2.15.0 `Strictness.LENIENT` su `4` call site (`189/1.868` JSON con commenti `//` o virgole finali) e migra `28` advancement/loot-injector -> dal vivo **`70` armi, `111` accessori, `0` tab vuoti (`ItemStackListFactory=0`)**.
  - **`patch_swarm_p2m_gameplay_26_4.py` (`5` jar):** attiva automaticamente il datapack `basic_templates` di `Compact Machines` (`alwaysActive = true`, tutti gli **`8` template stanza** + ricette e advancement), elimina lo spam in chat al login di `jegn` (`GunEvents.sendAvailableCommands`), corregge `waystones` `village_ocean.json` (`always_spawn_this_many: 1 -> 0`, `RepurposedStructures=0`), risolve il ciclo di feature `neapolitan` `strawberry_fields.json` e fa inline di `Identifier` in `TrashCansJEIPlugin.getPluginUid` (`supermartijn642corelib=0`).
  - **`patch_swarm_p2m_assets_p3_26_4.py` (`10` jar):** risolve il duplicato `AtlasManager` `minecraft:entity/chest/normal` (`1 -> 0`, alias `oalgocraft:entity/chest_normal` in `oalgocraft-core` `blocks.json` + `artifacts` `mimic_spawn_egg.json`), porta `ModelDiscovery` da `4 -> 1` (`alexscaves` orfano `spawn_egg_.json` rimosso, aggiunti `irons_spellbooks` `template_open_spell_book_model.json` con texture di default per `MaterialBaker 2 -> 1` e `cataclysm_spellbooks` `affinity_ring_sand.json`), ricomprime senza perdita `pneumaticcraft` `electrostatic_compressor.png`, rimuove `5` `.png.mcmeta` orfani, corregge gli slot `#base` in `refinedstorage` (`DiskDriveItemModel`/`DiskInterfaceItemModel`) e ordina i keyframe GeckoLib di `irons_spellbooks` (`5 -> 0`).
  - **`patch_swarm_p2m_models_26_4.py` (`14` jar):** rimuove gli orfani `mcwwindows:window_bar` e `buzzier_bees:glazed_ham`, ripara `particle`/`parent`/definizioni item mancanti (`FluxNetworks`, `create_connected`, `ars_nouveau`, `malum`, `atmospheric`, `environmental`, `upgrade_aquatic`, `FarmersDelight`, `delightful`, `ExtremeReactors2`), aggiorna `8` geo armi di `ntgl` a `format_version` `1.21.20` (`GeckoLib=0`) e aggiunge le guardie `isSpectator()` a `supplementaries` `NoticeBoardBlockTile` e `LunchBoxBlockTile`.
  - **`patch_swarm_p2n_ars_variants_26_4.py` (`ars_nouveau`):** collega tutte le `12` varianti cromatiche PNG già presenti nel jar per `DrygmyModel`, `WixieModel` e `WhirlisprigModel` tramite `DataTicket` GeckoLib + `Map.of(...)` in cache (superando il fallback al colore predefinito di `N35`).
  - **`patch_swarm_p2n_atlas_get_26_4.py` (`4` jar, `7` siti):** corregge i crash `AtlasManager.get(SpriteId)` / `SpriteGetter.get(SpriteId)` (`Invalid atlas texture id`) su `arseng`, `citadel`, `FarmersDelight` (`ModAtlases`, `4` siti) e `amendments` (`SIGN_SHEET` -> `blocks.png`).
  - **`patch_swarm_p2n_occultism_26_4.py` (`occultism`):** protegge le chiamate `StacksResourceHandler.extract` da risorse vuote (`minecraft:air [0]`) in `SacrificialBowlBlock.useItemOn` (`6` bowl), `GoldenSacrificialBowlBlockEntity.stopRitual` e `GreedyFamiliarEntity.mobInteract`.
  - **`patch_swarm_p2n_menus_26_4.py` (`4` jar, `6` classi `MenuProvider`):** implementa l'override NeoForge 26.4 `MenuProvider.writeClientSideData` su `expandeddelight` (`JuicerBlockEntity`), `FarmersDelight` (`CookingPotBlockEntity`), `minersdelight` (`CopperPotBlockEntity`) e `FluxNetworks` (`TileFluxDevice`, `ItemFluxConfigurator$Provider`, `ItemAdminConfigurator$Provider`), eliminando tutti i `4` `NullPointerException` lato client su `ExtendedMenuSupplier`.
  - **`patch_swarm_p2n_tcon_empty_26_4.py` (`TinkersConstruct`):** corregge `EmptyFluidHandlerItem.getResource(int)` (restituisce `FluidResource.EMPTY` invece di lanciare `IndexOutOfBoundsException`), aggiunge le guardie di indice in `ProxyItemTank` e sostituisce tutti i `9` fallback `EmptyResourceHandler.instance()` in `MultitankFuelModule`.
- **Rimozione `-XX:+UseCompactObjectHeaders`:** rimosso da `port/tools/test_client_launch.py` (`L126`, `L138`), `port/platform/client-harness/build.gradle` (`L23`) e `port/platform/run-server.ps1` (`L34`) dopo l'analisi `hs_err` di un `EXCEPTION_ACCESS_VIOLATION` su `G1 Conc#1` (Temurin `25.0.5.1+2-LTS`, `oopDesc::size_given_klass` sulla protection zone `0x16000008` in lettura a metà di un `HashMap$Node` con JEP 519 attivo).
- **Aggiornamento `playtest-mod` e `oalgocraft-core`:** in `playtest-mod` (`12/12` test JUnit verdi) aggiunti `MENU_TIMEOUT_MIN_MS = 3000L`, `INITIAL_CLIENT_TICKS_REQUIRED = 10`, `consumeClientCloseScreenRequest()` atomico, posizionamento su posatoio arena e watchdog `PAUSE_SCREEN_DISMISS_TICKS = 5`; in `oalgocraft-core` sincronizzato `assets/minecraft/atlases/blocks.json` (`oalgocraft:entity/chest_normal`).
- **Verifica live `OalgoRunB16` (`PLAYTEST_COMPLETE rc=0`, host di test remoto 16 GB / GTX 1060, senza `-XX:+UseCompactObjectHeaders`):** **`7.772` passati / `0` fallimenti reali di mod** (`1` solo `menu_screen_timeout` solo-harness sul forziere chiuso `aether:treasure_chest`) / `165` skip su `7.938` target (**`blocks 6.097 / 0 reali / 59`**, **`entities 1.661 / 0 / 106`**, **`dimensions 14 / 0 / 0`**), `CRASH_REPORTS=0`, `DEBUG_REPORTS=0`, `HS_ERR=0`, `FATAL=0`, chiusura pulita `Clearing ModLoader`, `TACZ` `4.418` file + `JEI` `70` armi / `111` accessori / `ItemStackListFactory=0`, `Compact Machines=0`, `JEG=0`, `AtlasManager=0`, `ModelDiscovery=1` (`minecraft:builtin/entity`), `MaterialBaker=1` (`railways:block/empty`), `ModelManager=18`, `GeckoLib=0`, `TextureSlots=0`, `trashcans=0`, `RepurposedStructures=0`, `ThreadingDetector=0`, `EMF=0`, `IV=0`. Roster aggiornato in `port/AUDIT_324_MODS.md` (`324/324` jar, `1.472.102.684` B, `121` jar modificati rispetto alla baseline R2 `1.584.863.337` B, `-112.760.653` B / `-107,54 MiB` / `-7,11%`; `37` jar di delta rispetto a Wave 8 R2 `1.472.427.170` B).

#### Follow-up P2y: crash di Productive Bees con api nei barattoli e nell'ambra (2026-12-19)
- **Sintomo:** stessa eccezione del crash JEI risolto da `patch_swarm_p2t_jei_dh_fixes_26_4.py` (`IllegalStateException: Tried to access entity ID before ID assignment`, da `ItemModelResolver.updateForLiving` ← `LivingEntityRenderer.extractRenderState` ← `EntityRenderDispatcher.extractEntity`), ma dagli altri `3` punti in cui `productivebees` disegna entità: barattolo con un'ape come oggetto (`JarBlockItemRenderer.extractArgument`), barattolo piazzato (`JarBlockEntityRenderer.extractRenderState`) e blocco d'ambra con un'entità (`AmberBlockEntityRenderer.extractRenderState`).
- **Causa:** in MC 26.4 `Entity.id` parte da `0` e `getId()` lancia finché resta `0`; queste entità sono create con `EntityType.create(...)` / `BeeCage.getEntityFromStack` e mai aggiunte a un livello. `p2t` corregge solo `BeeRenderer` (ingredienti JEI).
- **`patch_swarm_p2y_pb_entity_ids_26_4.py` (`productivebees-26.4-13.13.0.jar`):** aggiunge `cy/jdkdigital/productivebees/client/render/block/OalgoEntityIds` (`ensureId` assegna un ID negativo unico da `-1073741824` in giù, lontano da `0`, dagli ID positivi del server, da `-1` di `BaseSpawner` e delle api JEI di `p2t`, e dal range `-2, -3, …` di `patch_swarm_p2g_pnc_26_4.py`; `extract` chiama `ensureId` e poi `extractEntity`) e ridirige a `OalgoEntityIds.extract` le `3` chiamate a `EntityRenderDispatcher.extractEntity`. Non tocca `BeeRenderer`, quindi `p2t` e `p2y` si applicano in qualsiasi ordine. Idempotente, `--check` restituisce `1` su un jar non corretto.
- **Verifica:** su una copia del jar di produzione `p2y` da solo (`4` problemi, poi `0`; il secondo `--apply` non cambia nulla), `p2t` poi `p2y` e `p2y` poi `p2t` (entrambi i `--check` a `0` in tutti e due gli ordini); le `5` classi (`OalgoEntityIds`, `BeeRenderer` e i `3` renderer) passano il verificatore HotSpot in entrambi gli ordini; `ensureId` su uno stub di `Entity` con la semantica 26.4. Non provato in gioco con un barattolo o un blocco d'ambra pieni. Il jar corretto non è ancora nel bucket R2.

#### Follow-up P2z: crash del mantello sviluppatore di Quark (2026-12-19)
- **Sintomo:** disegnando un giocatore che Quark considera sviluppatore e che non ha un mantello Mojang (per esempio un giocatore offline di nome `Dev`, il nome predefinito di `scripts/launch_client.py`), il client va in crash con `NullPointerException` su `PlayerSkin.cape().texturePath()` in `CapeLayer.submit:58` (inventario in sopravvivenza, terza persona, altri giocatori in multiplayer).
- **Causa:** in MC 26.4 `CapeLayer.submit` chiama `skin.cape()` due volte, prima per il controllo `!= null` e poi per la texture. `org/violetmoon/quark/mixin/mixins/client/CapeLayerMixin.quark$useDevCape` (`@ModifyExpressionValue` con `ordinal = 0`) sostituisce il mantello sviluppatore solo nella prima chiamata quando `ContributorRewardHandler.getTier(nome) >= 99` (`contributors.properties` di Quark, per nome: contiene `Dev=99`), quindi il controllo passa e il disegno riceve `null`.
- **`patch_swarm_p2z_quark_dev_cape_26_4.py` (`Quark-26.4-4.1-490.jar`):** toglie `ordinal = 0` da quell'`@At`, così il modificatore vale per entrambe le chiamate; cambia solo l'annotazione, non il codice del metodo. Idempotente, `--check` restituisce `1` su un jar non corretto.
- **Verifica:** `--check`/`--apply`/`--check`/`--apply` su una copia del jar di produzione (`1` problema, poi `0`; due esecuzioni danno lo stesso SHA-256; cambia solo `CapeLayerMixin.class`); client di produzione offline come `Dev` con il jar corretto: terza persona per oltre `10` s e inventario aperto senza crash, chiusura pulita, mentre prima lo stesso percorso andava in crash al primo frame. Il mantello stesso non è stato visto (centro dello schermo coperto durante il test). Il jar corretto non è ancora nel bucket R2.

#### Follow-up P3a: nomi degli oggetti-blocco di Quark (2026-12-19)
- **Sintomo:** gli oggetti-blocco di Quark (`767` su `825` oggetti) mostrano la chiave grezza invece del nome, per esempio `item.quark.stripped_cherry_post` invece di "Stripped Cherry Post".
- **Causa:** da MC 1.21.2 il nome di un oggetto è `item.<ns>.<id>` a meno che le sue `Item.Properties` chiamino `useBlockDescriptionPrefix()`, come fa il vanilla per ogni oggetto-blocco; `org/violetmoon/zeta/registry/ZetaRegistry.createItemBlock(Block)` di `Zeta` crea `new Item.Properties().setId(...)` senza, e i file lang di Quark nominano solo i blocchi (`block.quark.*`).
- **`patch_swarm_p3a_zeta_block_item_names_26_4.py` (`Zeta-26.4-1.1-41.jar`):** aggiunge `.useBlockDescriptionPrefix()` subito dopo quel `setId(...)` (restituisce le stesse `Properties`, stack e frame invariati). Idempotente, `--check` restituisce `1` su un jar non corretto.
- **Verifica:** tutti i `767` oggetti-blocco hanno un nome `block.quark.*` in `en_us`, nessuno ha un testo `item.quark.*` diverso, `it_it` non ha oggetti-blocco con solo `item.quark.*`; ogni oggetto non-blocco registrato di Quark ha già un nome `item.quark.*`. `--check`/`--apply`/`--check`/`--apply` su una copia del jar di produzione (`1` problema, poi `0`; due esecuzioni danno lo stesso SHA-256; cambia solo `ZetaRegistry.class`). Non verificati a occhio i nomi in gioco.
