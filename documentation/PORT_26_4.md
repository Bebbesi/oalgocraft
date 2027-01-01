# Porting di OalgoCraft a Minecraft 26.4 (Vulkan nativo) — COMPLETATO (`v1.0.26` LIVE)

> **Stato:** **COMPLETATO & LIVE IN PRODUZIONE (`v1.0.26`, 2026-12-26)** — **0** mod in attesa, **0** bloccanti aperti, **0** `ERROR`/`FATAL` sul server dedicato live (baseline QA `v1.0.22`: `20.000 TPS`, `1.886 ms/t`).
>
> **Catalogo autorevole live MC 26.4:** [`documentation/MODLIST_26_4.md`](MODLIST_26_4.md) (`130` JAR client / `120` JAR server nel baseline `v1.0.22`, `542` `modId` live unici + `kotlinforforge-6.6.0-all.jar`, `79` suite multi-mod incluse `30` suite v5).
> *(Nota: [`documentation/MODLIST.md`](MODLIST.md) resta generato automaticamente dal lock storico MC 1.21.1 `scripts/modlist.lock.json` tramite `scripts/gen_docs.py`.)*

## Obiettivo e vincoli (stato finale `v1.0.26`)

- **Piattaforma di produzione:** Minecraft **`26.4`**, NeoForge **`26.4.0.32-beta`** (`loader/earlydisplay 13.0.0`, `moddev-gradle 2.0.150`, Gradle `9.4.1` CI / `9.9.4` wrapper), **Java `25.0.5.1 LTS`** (`-XX:AOTMode=off` sui profili launcher; `-XX:+UseCompactObjectHeaders` rimosso dopo analisi `hs_err` G1GC su Java 25).
- **Rendering Vulkan nativo:** backend **Vulkan nativo di Mojang** (`lwjgl-sdl`) + **Iris Vulkan** (`iris-neoforge-1.12.5+mc26.4.1.jar`, shader **OFF** di default). Tutti i JAR propri e portati hanno `0` chiamate dirette OpenGL/GLFW/`GlStateManager`. `VulkanModNeoForge` e `Forgified Fabric API` sono stati rimossi.
- **Roster consolidato (baseline `v1.0.22`, aggiornamenti patch `v1.0.23`–`v1.0.26`):**
  - **Client:** **`130` JAR** (`1852.4 MiB` — `128` in `client-v4-modlist.txt` + `iris-neoforge-1.12.5+mc26.4.1.jar` + `oalgocraft-client-1.0.0-mc26.4.jar`), **`541` `modId` live** (`539` core + `iris` + `oalgocraft_client`) + `kotlinforforge-6.6.0-all.jar`. Riduzione da `207 -> 130` JAR (`-77` JAR) tramite fusione deterministica v5 (`port/tools/fuse_v5_suites_26_4.py`).
  - **Server dedicato:** **`120` JAR** (`1720.2 MiB` — `119` JAR condivisi + `gpucraft-2.0.5.jar` server-only), **`507` `modId` live** + `kotlinforforge-6.6.0-all.jar`. Riduzione da `202 -> 120` JAR (`-82` JAR) con rimozione verificata via bytecode di tutti i mod strettamente client-only (`11` JAR client-only esclusi dal server).
  - **Suite multi-mod:** **`79` suite multi-mod** attive (`30` suite v5 con `0` split package e `@EventBusSubscriber` scoped).
  - **Tooling riproducibile (`v1.0.26`):** **`772` script `patch_*.py`** in `port/tools/` (`793` file `.py` totali, `0` errori `py_compile`), **`659` script unici attivi (`794` entry)** registrati in `port/jar-patches.json`, **`113` script legacy** in `old` (`0` non registrati, `0` warning/errori CI) e **`324` cartelle** in `port/patches/`.
- **Novità principali su MC 26.4:**
  - `DistantHorizonsSeedGen` (`SeedGen 0.9.1`, portato per MC 26.4 / DH 3.4.1 Vulkan, PR `#332`–`#336`, `#360`, `#371`, `#383`, `#389`).
  - `Better-Leaves` (resource pack Motschen's Better Leaves 9.6 attivo di default, PR `#331`, `#338`, `#350`).
  - `Terratonic` (integrazione pulita Tectonic + Terralith con rimozione dei file colliding, PR `#282`, `#292`).
  - `gpucraft-2.0.5.jar` (accelerazione CUDA server-side per worldgen MC 26.4).
- **Rimozioni intenzionali rispetto a 1.21.1:**
  - `Tough As Nails` (+ `Tough as Mekanism`, PR `#278`).
  - Suite mappe `Xaero` (`xaeros-minimap`, `xaeros-world-map`, `xaero-train-map`, compat Waystones — sostituita da `JourneyMap` + `Antique Atlas`).
  - `VulkanModNeoForge` e `Forgified Fabric API` (superati da Vulkan nativo di MC 26.4).
  - Ecosistema `Create Aeronautics` / `Sable` (fermo a 1.21.1 — sostituito da `Valkyrien Skies 2` + `VS Eureka` in `VS2-Suite-26.4.jar`).
- **QA live 4-rig & Zero-Warn:** validato su **4 rig client** (`kay` RTX 5090, `asus-rog` RTX 5080, `flyinguwu` GTX 1060 6 GB, `nerv` RTX 3070 8 GB) e sul **server dedicato live** (`20.000 TPS`, `1.886 ms/t` Overworld, `Done 9.876s`, `0` `ERROR`/`FATAL`, `RSS 7.62 GB`), con **Zero-Warn Blitz** completo (`#380`–`#389`).

## Contenuti propri portati (`4/4` LIVE)

| Componente | Sorgente repo | Stato `v1.0.22` | Note principali |
|---|---|---|---|
| `oalgocraft-core-1.0.0-mc26.4.jar` | `port/mods-src/oalgocraft-core/` | **LIVE (Both)** | 16 Età, `AgeJeiPlugin`, `StructureGateEvents`, `TemptRangeAttributeCompat`, `FallbackItemDefinitionPack`, 6 mixin RAM/boot (`#354`), release server stop (`#347`), `57/57` test JUnit PASS. |
| `oalgocraft-client-1.0.0-mc26.4.jar` | `port/mods-src/oalgocraft-client/` | **LIVE (Client)** | Vulkan nativo (`GuiGraphicsExtractor`), tab Creative unificati per 36+ famiglie di mod (`#203`/`#280`/`#296`/`#298`/`#315`), eliminazione 4x rebuild Creative tab (`#299`/`#375`), cap mip=2 `blocks` atlas ~1.1 GiB VRAM (`#373`). |
| `kubejs/`, `config/`, `defaultconfigs/`, `resourcepacks/` | root repo | **LIVE (Both)** | 23 TOML config MC 26.4 sincronizzati (`#384`), overhaul FTB Quests EN/IT (`#249`), `Better-Leaves` resource pack (`#331`/`#338`), 16 Età & loot/recipe unificati. |
| `gpucraft-2.0.5.jar` | build server-only | **LIVE (Server)** | Accelerazione CUDA server-side per generazione chunk/rumore MC 26.4 (`server-only`, escluso dal client). |

## Riepilogo: triage iniziale (2026-12-14) vs stato finale (`v1.0.22`)

### Prima — Snapshot triage originale (2026-12-14, 567 righe)

| Categoria iniziale | Righe | Descrizione originale |
|---|---:|---|
| `PORT (fermo a 1.21.1)` | 257 | Mod fermi a MC 1.21.1 da portare |
| `PORT (ha 1.21.x)` | 26 | Mod aggiornati a 1.21.x da portare a 26.4 |
| `PORT (ha 26.x)` | 7 | Mod su 26.1–26.3 da portare a 26.4 |
| `ATTESA (NeoForge 26.x)` | 165 | Mod attivi su 26.x in attesa di release 26.4 |
| `SOLO-FABRIC` | 1 | `enderscape` (solo Fabric) |
| `MANUALE` | 5 | Suite FTB (`4`) + `Antique Atlas` |
| `BUMP` | 104 | Mod già rilasciati per NeoForge 26.4 |
| `RIMUOVERE` | 2 | `VulkanModNeoForge` + `Forgified Fabric API` |
| **Totale triage iniziale** | **567** | **461 in coda (`PORT`/`ATTESA`/`MANUALE`/`SOLO-FABRIC`) + 104 `BUMP` + 2 `RIMUOVERE`** |

### Dopo — Disposizione finale delle 567 righe originali (`v1.0.22`, 2026-12-23)

| Stato finale `v1.0.22` | Righe | Quota | Descrizione |
|---|---:|---:|---|
| **`FATTO — LIVE`** | **318** | 56.1% | Portati, compilati, patchati e live nel pack `v1.0.22` (incl. `5/5` `MANUALE`, `PORT` e `ATTESA`) |
| **`BUMP 26.4 — LIVE`** | **98** | 17.3% | Mod `BUMP` ufficiali 26.4 live nel pack (inclusi `kotlinforforge` e JiJ `mezz_config`) |
| **`RIMOSSO`** | **14** | 2.5% | Rimossi intenzionalmente (`VulkanMod`, `Forgified Fabric API`, `Tough As Nails`, suite `Xaero`, filtro horror/zombie) |
| **`NON INCLUSO / SOSTITUITO`** | **137** | 24.2% | Esclusi o sostituiti da equivalenti 26.4 (es. `Create Aeronautics`/`Sable` -> `VS2-Suite`, `ModernFix` -> `FerriteCore`+`oalgocraft-core`, `Accessories` -> `Curios-Suite`) |
| **`IN ATTESA / PENDENTI`** | **0** | **0.0%** | **Tutte le 567 righe del triage originale sono chiuse** |
| **Totale righe riconciliate** | **567** | **100.0%** | **416** live dal triage originale (`414` `[[mods]]` + `kotlinforforge` + JiJ `mezz_config`) + **128** nuovi `[[mods]]` 26.4 -> **`542` `modId` live unici** (+ `kotlinforforge`) in [`MODLIST_26_4.md`](MODLIST_26_4.md) |

## Bloccanti del pack (`0` aperti — tutti risolti)

| Mod | Ruolo nel pack | Stato iniziale (2026-12-14) | Stato finale `v1.0.22` | JAR / Suite live |
|---|---|---|---|---|
| FTB Quests (`ftbquests`) | Tutte le quest e le 16 Età | `MANUALE` (ARR, bloccante #1) | **FATTO — LIVE** | `FTB-Suite-26.4.jar` |
| FTB Library (`ftblibrary`) | Base suite FTB | `MANUALE` (ARR) | **FATTO — LIVE** | `FTB-Suite-26.4.jar` |
| FTB Teams (`ftbteams`) | Team & progressione condivisa | `MANUALE` (ARR) | **FATTO — LIVE** | `FTB-Suite-26.4.jar` |
| FTB XMod Compat (`ftbxmodcompat`) | Compatibilità JEI / KubeJS / FTB | `MANUALE` (ARR) | **FATTO — LIVE** | `FTB-Suite-26.4.jar` |
| KubeJS (`kubejs`) | Script di progressione e ricette | `PORT` (913 file, 429 errori) | **FATTO — LIVE** | `KubeJS-Suite-26.4.jar` |
| Rhino (`rhino`) | Motore JS di KubeJS | `PORT` (315 file) | **FATTO — LIVE** | `KubeJS-Suite-26.4.jar` |
| Architectury API (`architectury`) | Dipendenza di 31 mod | `BUMP` | **BUMP 26.4 — LIVE** | `SharedLibs-Suite-26.4.jar` |
| Curios API (`curios`) | Slot equipaggiamento & reliquie | `BUMP` | **BUMP 26.4 — LIVE** | `Curios-Suite-26.4.jar` |
| Just Enough Items (`jei`) | Ricette, Age gating (`AgeJeiPlugin`) | `BUMP` | **BUMP 26.4 — LIVE** | `JEI-Suite-26.4.jar` |
| Pufferfish's Skills (`puffish_skills`) | Albero abilità e progressione | `ATTESA` (ARR) | **FATTO — LIVE** | `Puffish-Suite-26.4.jar` |
| Almost Unified (`almostunified`) | Unificazione lingotti/ricette | `PORT` (ARR) | **FATTO — LIVE** | `AlmostReliable-Suite-26.4.jar` |
| Nourished (`nourished`) | Meccaniche nutrizione (+ `marieslib`) | `PORT` (bloccato su `MariesLib`) | **FATTO — LIVE** | `Nourished-Suite-26.4.jar` |
| Accessories (`accessories`) | Compat slot opzionale 1.21.1 | `PORT` (richiedeva `owo-lib`) | **NON INCLUSO / SOSTITUITO** | Sostituito integralmente da `Curios-Suite-26.4.jar` |


## Triage originale: `PORT (fermo a 1.21.1)` (257 — FATTO — LIVE: 134, NON INCLUSO: 116, RIMOSSO: 7)

| Mod | Slug | Stato `v1.0.22` | JAR / Suite live | Dettaglio / Nota |
|---|---|---|---|---|
| Create | `create` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create` (6.0.11, Both) |
| Sable | `sable` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Mekanism | `mekanism` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekanism` (10.8.0, Both) |
| Farmer's Delight | `farmers-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `farmersdelight` (1.3.0, Both) |
| Blueprint | `blueprint` | **FATTO — LIVE** | `Abnormals-Suite-26.4.jar` | `blueprint` (8.2.6, Both) |
| DragonLib | `dragonlib` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `dragonlib` (3.0.29, Both) |
| Create Aeronautics | `create-aeronautics` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| [Let's Do] Foundation | `lets-do-foundation` | **FATTO — LIVE** | `LetsDo-Suite-26.4.jar` | `foundation` (1.1.0, Both) |
| Mechanicals Lib | `mechanicals-lib` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `mechanicals` (1.0.6+26.4, Both) |
| Ritchie's Projectile Library | `rpl` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `ritchiesprojectilelib` (2.1.2+mc26.4-neoforge, Both) |
| Ars Nouveau | `ars-nouveau` | **FATTO — LIVE** | `ArsNouveau-Suite-26.4.jar` | `ars_nouveau` (5.14.0, Both) |
| Botany Pots | `botany-pots` | **FATTO — LIVE** | `Darkhax-Suite-26.4.jar` | `botanypots` (26.4.0.0, Both) |
| Create Big Cannons | `create-big-cannons` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| CodeChicken Lib | `codechicken-lib` | **FATTO — LIVE** | `Draconic-Suite-26.4.jar` | `codechickenlib` (4.6.1.1, Both) |
| Strut Your Stuff (Struts) | `strut-your-stuff` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Zeta | `zeta` | **FATTO — LIVE** | `Quark-Suite-26.4.jar` | `zeta` (1.1-41, Both) |
| The Aether | `aether` | **FATTO — LIVE** | `Aether-Suite-26.4.jar` | `aether` (1.5.10, Both) |
| Almost Unified | `almostunified` | **FATTO — LIVE** | `AlmostReliable-Suite-26.4.jar` | `almostunified` (26.4-0.0.0, Both) |
| Create: Copycats+ | `copycats` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `copycats` (3.0.11+mc.26.4-neoforge, Both) |
| Create: Connected | `create-connected` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_connected` (1.3.4-mc1.21.1, Both) |
| Create Encased | `create-encased` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createcasing` (1.10.1-fix1, Both) |
| Create: Garnished | `create-garnished` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `garnished` (2.1.9.2, Both) |
| Create: Power Loader | `create-power-loader` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_power_loader` (2.0.5-mc1.21.1, Both) |
| Create Crafts & Additions | `createaddition` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createaddition` (1.7.3, Both) |
| Immersive Engineering | `immersiveengineering` | **FATTO — LIVE** | `ImmersiveEngineering-Suite-26.4.jar` | `immersiveengineering` (12.4.3-194, Both) |
| Iron's Spells 'n Spellbooks | `irons-spells-n-spellbooks` | **FATTO — LIVE** | `IronsSpellbooks-Suite-26.4.jar` | `irons_spellbooks` (26.4-3.16.4, Both) |
| Create: Linear Bearing | `linear-bearing` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Mekanism Generators | `mekanism-generators` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekanismgenerators` (10.8.0, Both) |
| Create: TFMG Community Edition | `tfmg-community-edition` | **NON INCLUSO** | — | NON INCLUSO — licenza `MIT-NON-AI`, fermo a 1.21.1; sostituito da Create Diesel Generators + Immersive Engineering |
| Ace's Spell Utils | `aces-spell-utils` | **FATTO — LIVE** | `IronsSpellbooks-Suite-26.4.jar` | `aces_spell_utils` (26.4-1.2.7.5, Both) |
| Atlas Lib | `atlas-lib` | **FATTO — LIVE** | `SharedLibs-Suite-26.4.jar` | `atlaslib` (26.4-1.1.14, Both) |
| Azimuth API | `azimuth-api` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Brandons Core | `brandons-core` | **FATTO — LIVE** | `Draconic-Suite-26.4.jar` | `brandonscore` (3.2.1.9999, Both) |
| Common Storage Lib | `common-storage-lib` | **FATTO — LIVE** | `AdAstra-Suite-26.4.jar` | `common_storage_lib` (0.0.10, Both) |
| Create: Deployer API | `deployer` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| FormicAPI | `formicapi` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Lionfish-API | `lionfish-api` | **FATTO — LIVE** | `Cataclysm-Suite-26.4.jar` | `lionfishapi` (3.1, Both) |
| MariesLib | `marieslib` | **FATTO — LIVE** | `Nourished-Suite-26.4.jar` | `marieslib` (0.1.2-beta.3, Both) |
| Mysterious Mountain Lib | `mmlib` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `mysterious_mountain_lib` (1.3.16-1.21.1, Both) |
| [NTGL] NukaTeam's Gun Lib | `ntgl` | **FATTO — LIVE** | `ntgl-26.4-3.1.8.jar` | `ntgl` (3.1.8, Both) |
| Platform | `platform` | **FATTO — LIVE** | `SharedLibs-Suite-26.4.jar` | `platform` (1.4.0.2640.1, Both) |
| Quark | `quark` | **FATTO — LIVE** | `Quark-Suite-26.4.jar` | `quark` (4.1-490-SNAPSHOT, Both) |
| Simply Tooltips | `simply-tooltips` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Ad Astra | `ad-astra` | **FATTO — LIVE** | `AdAstra-Suite-26.4.jar` | `ad_astra` (1.16.26, Both) |
| Advanced Peripherals | `advancedperipherals` | **FATTO — LIVE** | `CC-Suite-26.4.jar` | `advancedperipherals` (0.7.62b+26.4, Both) |
| Create Aeronautics: Dyeable Components | `aeronautics-dyeable-components` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| AU: Immersive Engineering | `almost-unified-ie` | **FATTO — LIVE** | `ImmersiveEngineering-Suite-26.4.jar` | `almostunified_ie` (1.0.1-mc26.4, Both) |
| Another Furniture | `another-furniture` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Applied Mekanistics | `applied-mekanistics` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `appmek` (1.6.0+26.4, Both) |
| Aquaculture Delight | `aquaculture-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `aquaculturedelight` (1.2.0, Both) |
| Aquamirae | `aquamirae` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Ars Additions | `ars-additions` | **FATTO — LIVE** | `ArsNouveau-Suite-26.4.jar` | `ars_additions` (26.4-21.3.0, Both) |
| Ars Énergistique | `ars-energistique` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `arseng` (2.1.1-beta, Both) |
| Ars Ocultas | `ars-ocultas` | **FATTO — LIVE** | `ArsNouveau-Suite-26.4.jar` | `ars_ocultas` (2.6.2, Both) |
| Atmospheric | `atmospheric` | **FATTO — LIVE** | `Abnormals-Suite-26.4.jar` | `atmospheric` (7.1.1, Both) |
| Autumnity | `autumnity` | **FATTO — LIVE** | `Abnormals-Suite-26.4.jar` | `autumnity` (6.1.1, Both) |
| Create: Bells & Whistles | `bellsandwhistles` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `bellsandwhistles` (0.4.7-1.21.1, Both) |
| Create: Blocks & Bogies | `blocks-bogies` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_bb` (1.0.8, Both) |
| Born in Chaos | `borninchaos` | **RIMOSSO** | — | RIMOSSO — escluso dal filtro temi horror/gore 26.4 |
| Bosses of Mass Destruction Forge | `bosses-of-mass-destruction-forge` | **FATTO — LIVE** | `BOMD-Suite-26.4.jar` | `bosses_of_mass_destruction` (1.3.3+26.4, Both) |
| Botany Pots Tiers | `botany-pots-tiers` | **FATTO — LIVE** | `Darkhax-Suite-26.4.jar` | `botanypotstiers` (26.4.0, Both) |
| Botany Trees | `botany-trees` | **FATTO — LIVE** | `Darkhax-Suite-26.4.jar` | `botanytrees` (26.4.0, Both) |
| Brewin' And Chewin' | `brewin-and-chewin` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Buzzier Bees | `buzzier-bees` | **FATTO — LIVE** | `Abnormals-Suite-26.4.jar` | `buzzier_bees` (7.0.1, Both) |
| Cataclysm: Spellbooks | `cataclysm-spellbooks` | **FATTO — LIVE** | `IronsSpellbooks-Suite-26.4.jar` | `cataclysm_spellbooks` (26.4-1.1.11, Both) |
| CC:C Bridge | `cccbridge` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `cccbridge` (1.7.3, Both) |
| Create: Gunsmithing | `cgs` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Charm of Undying | `charm-of-undying` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `charmofundying` (9.1.0+26.4, Both) |
| Chemica | `chemica` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Chipped | `chipped` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Cluttered | `cluttered` | **FATTO — LIVE** | `cluttered-26.4.jar` | `cluttered` (3.0.3+26.4, Both) |
| Copycats+ aeronautics weight | `copycats-plus-aeronautics-weight` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Corn Delight | `corn-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `corn_delight` (1.1.8-1.21.1, Both) |
| Create: Access Denied | `create-access-denied` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_access_denied` (0.0.4+c6.0.10.mc26.4, Both) |
| Create: Additional Logistics | `create-additional-logistics` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Aeronautics and Connected Fluid Vessel Compatability | `create-aeronautics-and-connected-fluid-vessel-compatability` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics: Automated Logistics | `create-aeronautics-automated-logistics` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Climbable Ropes for Create Aeronautics | `create-aeronautics-climbable-rope` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Dyeable Ropes for Create Aeronautics | `create-aeronautics-dyeable-ropes` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics: Encased Fluid Pipes | `create-aeronautics-encased-fluid-pipes` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics: Gadgets & Gizmos | `create-aeronautics-gadgets-and-gizmos` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics: Mekanism Compatibility | `create-aeronautics-mekanism-compatibility` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics Physics Gantry | `create-aeronautics-physics-gantry` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics: Rechiseled Compatibility | `create-aeronautics-rechiseled-compatibility` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics: Throwable Rope Connector | `create-aeronautics-throwable-rope-connector` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics: Toolgun | `create-aeronautics-toolgun` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics: Transmission & Linkage | `create-aeronautics-transmission-linkage` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Aeronautics x Curios API Compat | `create-aeronautics-x-curios-api-compat` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create: Aeroworks | `create-aeroworks` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create: Ballast | `create-ballast` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create: Better Motors | `create-better-motors` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Big Cannons: Going Ballistic | `create-big-cannons-going-ballistic` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Bionics | `create-bionics` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createbionics` (2.5.3, Both) |
| Create: Bits 'n' Bobs | `create-bits-n-bobs` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Central Kitchen | `create-central-kitchen` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_central_kitchen` (2.6.2b+26.4, Both) |
| Create Cobblestone | `create-cobblestone` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Compatible Storage | `create-compatible-storage` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Configured | `create-configured` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Connected: Encased | `create-connected-encased` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Contraption Terminals | `create-contraption-terminals` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Copycat Casing | `create-copycat-casing` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create : CROWNS | `create-crowns` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Deco | `create-deco` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createdeco` (2.1.4, Both) |
| Create: Design n' Decor | `create-design-n-decor` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Diesel Generators | `create-diesel-generators` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createdieselgenerators` (1.21.1-1.3.16, Both) |
| Create: Dreams & Desires | `create-dreams-and-desires` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `dndesires` (2.3a-BETA, Both) |
| Create: Electro Energetics | `create-electro-energetics` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Enchantable Machinery | `create-enchantable-machinery` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Ender Gateway | `create-ender-gateway` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Ender Transmission | `create-ender-transmission` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Factory Controller | `create-factory-controller` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Food | `create-food` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createfood` (3.2.0+26.4, Both) |
| Create: Framed | `create-framed` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Integrated Farming | `create-integrated-farming` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Jetpack | `create-jetpack` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Mechanical Botany | `create-mechanical-botany` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Mechanical Chicken | `create-mechanical-chicken` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Mechanical Extruder | `create-mechanical-extruder` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_mechanical_extruder` (1.7.0+26.4, Both) |
| Create Mechanical Spawner | `create-mechanical-spawner` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Metallurgy | `create-metallurgy` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Misc and Things | `create-misc-and-things` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Mixed Casing | `create-mixed-casing` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Mobile Packages | `create-mobile-packages` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: More Girder | `create-more-girder` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create More: Package Couriers | `create-more-package-couriers` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create More Seats | `create-more-seats` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: New Age | `create-new-age` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_new_age` (1.2.1+mc26.4, Both) |
| Create Ore Excavation | `create-ore-excavation` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createoreexcavation` (1.6.8, Both) |
| Create: Pantographs & Wires | `create-pantographs-and-wires` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Photomovement | `create-photomovement` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Prismatic Shine | `create-prismatic-shine` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Propulsion: Simulated | `create-propulsion-simulated` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create: Radars | `create-radars` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Railways Navigator | `create-railways-navigator` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createrailwaysnavigator` (0.10.1-beta+mc26.4, Both) |
| Create Ratatouille | `create-ratatouille` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Realism | `create-realism` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Redstone Link GUI | `create-redstone-link-gui` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Remote Terminal | `create-remote-terminal` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Security Program | `create-security-program` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Shuffle Filter | `create-shuffle-filter` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createshufflefilter` (2.0.5+mc26.4, Both) |
| Create Sifting | `create-sifting` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createsifter` (2.2.0+26.4, Both) |
| Create Simulated Additions | `create-simulated-additions` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Smart Bounds | `create-smart-bounds` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `smart_bounds` (1.1.0-26.4, Both) |
| Create: Solar Powered | `create-solar-powered` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Solarpunk | `create-solar-punk` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Station Essentials | `create-station-essentials` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Steam 'n' Rails Neoforge | `create-steam-n-rails-1.21.1` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `railways` (0.3.0-beta.2+neoforge-mc26.4-local, Both) |
| Create: Steam Powered | `create-steam-powered` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Stock Bridge | `create-stock-bridge` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `createstockbridge` (0.2.0+mc26.4, Both) |
| Create: Threaded Trains | `create-threaded-trains` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createthreadedtrains` (1.0.0-26.4, Both) |
| Create: Track Map (UNOFFICIAL FORK) | `create-track-map-unofficial-fork` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Trading floor | `create-trading-floor` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `trading_floor` (3.0.16, Both) |
| Create Train Lights | `create-train-lights` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Train Parts | `create-train-parts` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_train_parts` (0.7.1, Both) |
| Create: Train Perspective | `create-train-perspective` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Train Utilities (Create Train Doors) | `create-trainutilities` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Turbines | `create-turbines` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Tweaked Controllers | `create-tweaked-controllers` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Utilities (Unofficial Port) | `create-utilities-unofficial-port` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createutilities` (0.3.7, Both) |
| Create: Vintage | `create-vintage-unofficial-port` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Atomic | `createatomic` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: FluidLogistics | `createfluidlogistic` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: LazyTick | `createlazytick` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createlazytick` (2.7.36-26.4, Both) |
| Create Nuclear | `createnuclear` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `createnuclear` (2.0.2, Both) |
| Creeper Overhaul | `creeper-overhaul` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Curious Armor Stands | `curious-armor-stands` | **FATTO — LIVE** | `Curios-Suite-26.4.jar` | `curiousarmorstands` (8.0.0, Both) |
| Deep Aether | `deep-aether` | **FATTO — LIVE** | `Aether-Suite-26.4.jar` | `deep_aether` (26.4-1.1.5.1, Both) |
| Draconic Evolution | `draconic-evolution` | **FATTO — LIVE** | `Draconic-Suite-26.4.jar` | `draconicevolution` (3.1.4.9999, Both) |
| Create: Dragons Plus — Aeronautics Coloring Compat | `dragons-plus-dyeable-components-compat` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Dramatic Doors | `dramatic-doors` | **FATTO — LIVE** | `dramaticdoors-26.4.jar` | `dramaticdoors` (26.4-3.3.2, Both) |
| Eidolon:Repraised | `eidolonrepraised` | **FATTO — LIVE** | `eidolon_repraised-26.4.jar` | `eidolon_repraised` (0.5.0.9, Both) |
| Enderman Overhaul | `enderman-overhaul` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| End's Delight | `ends-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `ends_delight` (2.6.1+neoforge.1.21.1, Both) |
| Environmental | `environmental` | **FATTO — LIVE** | `Abnormals-Suite-26.4.jar` | `environmental` (5.1.0, Both) |
| Eternal Starlight | `eternal-starlight` | **FATTO — LIVE** | `eternalstarlight-26.4.jar` | `eternal_starlight` (0.9.2, Both) |
| Expanded Delight | `expanded-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `expandeddelight` (0.1.4, Both) |
| Explore Ruins: The Aether - Dungeons & Structures | `explore-ruins-aether` | **FATTO — LIVE** | `Aether-Suite-26.4.jar` | `explore_ruins_aether` (1.0.0, Both) |
| Create: Extended Wrenches | `extended-wrenches` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `extendedwrenches` (1.2.4+mc26.4, Both) |
| Create: Extra Gauges | `extra-gauges` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `extra_gauges` (2.4.0, Both) |
| Fruits Delight | `fruits-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `fruitsdelight` (1.2.14+2, Both) |
| Create: Garnished Additions | `garnished-additions` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Goety - The Dark Arts | `goety` | **FATTO — LIVE** | `goety-3.2.3.jar` | `goety` (3.2.3, Both) |
| Gravestone and Sable Compatibility Patch | `gravestone-and-sable-compatibility-patch` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Handcrafted | `handcrafted` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Hexerei | `hexerei` | **FATTO — LIVE** | `hexerei-26.4.jar` | `hexerei` (0.5.0.1, Both) |
| Hybrid Aquatic | `hybrid-aquatic` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Create: Hypertubes | `hypertube` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_hypertube` (0.6.1, Both) |
| Integrated Dungeons Arise | `integrated-dungeons-arise` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `integrated_dungeons_arise` (2.1.3+26.4, Both) |
| Create: Interiors | `interiors` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `interiors` (0.6.1+mc26.4, Both) |
| Iron's Spells: Incantation | `irons-spells-incantation` | **FATTO — LIVE** | `IronsSpellbooks-Suite-26.4.jar` | `voicespells` (0.10.6, Both) |
| IronSable (Create Aeronautics) | `ironsable` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Jade Sable Compat | `jade-sable-compat` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Just Enough Mekanism Multiblocks | `just-enough-mekanism-multiblocks` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `jei_mekanism_multiblocks` (26.4-7.23, Both) |
| KubeJS Create | `kubejs-create` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| KubeJS Mekanism | `kubejs-mekanism` | **NON INCLUSO** | — | NON INCLUSO — addon Mekanism 1.21.1 non incluso; 19 mod Mekanism live in `Mekanism-Suite-26.4.jar` |
| KubeJSable | `kubejsable` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Legendary Monsters | `legendary-monsters` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| [Let's Do] Beachparty | `lets-do-beachparty` | **FATTO — LIVE** | `LetsDo-Suite-26.4.jar` | `beachparty` (2.1.7, Both) |
| [Let's Do] BloomingNature | `lets-do-bloomingnature` | **FATTO — LIVE** | `LetsDo-Suite-26.4.jar` | `bloomingnature` (1.1.15, Both) |
| [Let's Do] Farm & Charm | `lets-do-farm-charm` | **FATTO — LIVE** | `LetsDo-Suite-26.4.jar` | `farm_and_charm` (1.1.31, Both) |
| [Let's Do] HerbalBrews | `lets-do-herbalbrews` | **FATTO — LIVE** | `LetsDo-Suite-26.4.jar` | `herbalbrews` (1.1.4, Both) |
| [Let's Do] Meadow | `lets-do-meadow` | **FATTO — LIVE** | `LetsDo-Suite-26.4.jar` | `meadow` (1.4.12, Both) |
| [Let's Do] Vinery | `lets-do-vinery` | **FATTO — LIVE** | `LetsDo-Suite-26.4.jar` | `vinery` (1.5.6, Both) |
| [Let's Do] WilderNature | `lets-do-wildernature` | **FATTO — LIVE** | `LetsDo-Suite-26.4.jar` | `wildernature` (1.1.8, Both) |
| Linear Bearings Fix | `linear-bearings-fix` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Malum | `malum` | **FATTO — LIVE** | `Malum-Suite-26.4.jar` | `malum` (1.8.2, Both) |
| MekaGenJei (Mekanism Generator addon) | `mekagenjei-mekanism-generator-addon` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekagenjei` (1.2, Both) |
| MekaJadeUpgrades (Mekanism addon) | `mekajadeupgrades-mekanism-addon` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekajadeupgrade` (1.5-26.4, Both) |
| Mekanism: Ad Astra Ores | `mekanism-ad-astra-ores` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekanismaaa` (1.1.0, Both) |
| Mekanism Additions | `mekanism-additions` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekanismadditions` (10.8.0, Both) |
| Mekanism Curios | `mekanism-curios` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekanismcurios` (1.2.2, Both) |
| Mekanism: Ponders | `mekanism-ponders` | **NON INCLUSO** | — | NON INCLUSO — addon Mekanism 1.21.1 non incluso; 19 mod Mekanism live in `Mekanism-Suite-26.4.jar` |
| Mekanism Tools | `mekanism-tools` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekanismtools` (10.8.0, Both) |
| Mekanism Extra | `mekanism_extra` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `mekanism_extras` (26.4-1.3.0, Both) |
| Miner's Delight | `miners-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `minersdelight` (1.4.5, Both) |
| More Mekanism Processing | `more-mekanism-processing` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `moremekanismprocessing` (6.8, Both) |
| Mowzie's Mobs | `mowzies-mobs` | **FATTO — LIVE** | `mowziesmobs-26.4-1.8.2.jar` | `mowziesmobs` (1.8.2, Both) |
| My Nether's Delight | `my-nethers-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `mynethersdelight` (1.10.4.1, Both) |
| Nature's Aura | `natures-aura` | **FATTO — LIVE** | `NaturesAura-Suite-26.4.jar` | `naturesaura` (41.10, Both) |
| Neapolitan | `neapolitan` | **FATTO — LIVE** | `Abnormals-Suite-26.4.jar` | `neapolitan` (6.1.0, Both) |
| No Tree Punching Remastered | `no-tree-punching-remastered` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `notreepunchingremastered` (1.2, Both) |
| Nourished | `nourished` | **FATTO — LIVE** | `Nourished-Suite-26.4.jar` | `nourished` (0.2.7-beta.5, Both) |
| Create: Numismatics | `numismatics` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `numismatics` (1.1.0+26.4, Both) |
| Ocean's Delight | `oceans-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `oceansdelight` (1.0.4, Both) |
| PneumaticCraft: Repressurized | `pneumaticcraft-repressurized` | **FATTO — LIVE** | `pneumaticcraft-repressurized-8.2.25+mc26.4.jar` | `pneumaticcraft` (8.2.25, Both) |
| Polymorph | `polymorph` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `polymorph` (1.2.0+26.4, Both) |
| Create: Power Grid | `power-grid` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Pretty In Pink | `pretty-in-pink` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `pretty_in_pink` (1.2.1+mc26.4, Both) |
| Productive Bees | `productivebees` | **FATTO — LIVE** | `productivebees-26.4-13.13.0.jar` | `productivebees` (26.4-13.13.0, Both) |
| Rechiseled: Create | `rechiseled-create` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Refined Storage - Mekanism Integration | `refined-storage-mekanism-integration` | **FATTO — LIVE** | `RefinedStorage-Suite-26.4.jar` | `refinedstorage_mekanism_integration` (1.2.0-26.4, Both) |
| Relics | `relics-mod` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Rotten Creatures | `rottencreatures` | **RIMOSSO** | — | RIMOSSO — escluso dal filtro temi zombie/horror 26.4 |
| Create: Steel armor blocks | `sab` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Sable & Immersive Engineering Compat | `sable-immersive-engineering-compat` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Sable Power Loader Compat | `sable-power-loader-compat` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Sable: Weighted | `sable-weighted` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Sable: Physics Compat | `sablecompat` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Simple Flint Tools | `simple-flint-tools` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `simple_flint_tools` (1.1.0+26.4, Both) |
| Simply Swords | `simply-swords` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Aeronautics: simulated copycats | `simulated-copycats` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Create Slice & Dice | `slice-and-dice` | **FATTO — LIVE** | `KotlinAddons-Suite-26.4.jar` | `sliceanddice` (4.3.4, Both) |
| Species | `species` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Spelunkery | `spelunkery` | **FATTO — LIVE** | `Supplementaries-Suite-26.4.jar` | `spelunkery` (0.4.5+26.4, Both) |
| Supplementaries Squared | `supplementaries-squared` | **FATTO — LIVE** | `Supplementaries-Suite-26.4.jar` | `suppsquared` (26.4-1.2.18, Both) |
| The Hordes | `the-hordes` | **RIMOSSO** | — | RIMOSSO — escluso dal filtro temi infezioni/orde 26.4 |
| Tips | `tips` | **FATTO — LIVE** | `Darkhax-Suite-26.4.jar` | `tipsmod` (26.4.0.0, Both) |
| Tough as Mekanism | `tough-as-mekanism` | **RIMOSSO** | — | RIMOSSO — addon di Tough As Nails, rimosso con TAN (PR #278) |
| Twigs | `twigs` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Upgrade Aquatic | `upgrade-aquatic` | **FATTO — LIVE** | `Abnormals-Suite-26.4.jar` | `upgrade_aquatic` (7.0.4, Both) |
| Waystones: Sable (Create Aeronautics Addon) | `waystones-sable` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| Doctor Who: Weeping Angels | `weeping-angels` | **RIMOSSO** | — | RIMOSSO — escluso dal filtro temi horror 26.4 |
| When Dungeons Arise | `when-dungeons-arise` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `dungeons_arise` (2.1.68+26.4, Both) |
| Xaero Train Map | `xaero-train-map` | **RIMOSSO** | — | RIMOSSO — compat Xaero rimossa con la suite Xaero |
| XNet Gases | `xnet-gases` | **FATTO — LIVE** | `McJty-Suite-26.4.jar` | `xnetgases` (6.0.2-26.4, Both) |
| Zombie Awareness | `zombie-awareness` | **RIMOSSO** | — | RIMOSSO — escluso dal filtro temi zombie/horror 26.4 |
| Integrated Patches | `integrated-patches` | **NON INCLUSO** | — | NON INCLUSO — patch compat 1.21.1 superata dai patcher 26.4 |

## Triage originale: `PORT (ha 1.21.x)` (26 — FATTO — LIVE: 18, NON INCLUSO: 8)

| Mod | Slug | Stato `v1.0.22` | JAR / Suite live | Dettaglio / Nota |
|---|---|---|---|---|
| playerAnimator | `playeranimator` | **FATTO — LIVE** | `IronsSpellbooks-Suite-26.4.jar` | `playeranimator` (2.0.2+mc26.4-neoforge, Both) |
| Lodestone | `lodestonelib` | **FATTO — LIVE** | `Malum-Suite-26.4.jar` | `lodestone` (1.8.2, Both) |
| Accessories | `accessories` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Curios API (`Curios-Suite-26.4.jar`); owo-lib non richiesto |
| CERBON's API | `cerbons-api` | **FATTO — LIVE** | `BOMD-Suite-26.4.jar` | `cerbons_api` (1.5.0, Both) |
| Trimmed | `trimmed` | **FATTO — LIVE** | `VisualsQoL-Shared-Suite-26.4.jar` | `trimmed` (4.0.1+mc26.4-neoforge, Both) |
| Additional Structures | `additional-structures` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `additionalstructures` (8.1.1+26.4, Both) |
| Aether Villages | `aether-villages` | **FATTO — LIVE** | `Aether-Suite-26.4.jar` | `aether_villages` (1.0.8, Both) |
| Bosses'Rise | `bossesrise` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Create: Filters Anywhere | `create-filters-anywhere` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create: Meta Logistics | `create-meta-logistics` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Create Stuff 'N Additions | `create-stuff-additions` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Critters and Companions | `critters-and-companions` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Deeper and Darker | `deeperdarker` | **FATTO — LIVE** | `deeperdarker-neoforge-26.4-1.4.1.jar` | `deeperdarker` (1.4.1, Both) |
| Create: Direct Chute | `direct-chute` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `direct_chute` (1.1.2-26.4, Both) |
| Galosphere | `galosphere` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| L_Ender's Cataclysm | `l_enders-cataclysm` | **FATTO — LIVE** | `Cataclysm-Suite-26.4.jar` | `cataclysm` (3.33, Both) |
| Luki's Crazy Chambers | `lukis-crazy-chambers` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `mr_lukis_crazychambers` (1.0.3+26.4, Both) |
| Luki's Grand Capitals | `lukis-grand-capitals` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `mr_lukis_grandcapitals` (1.1.3+26.4, Both) |
| Luki's Strongholds | `lukis-strongholds` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `mr_lukis_strongholds` (1.0+26.4, Both) |
| Luki's Woodland Mansions | `lukis-woodland-mansions` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `mr_lukis_woodlandmansions` (1.0+26.4, Both) |
| Model Gap Fix | `modelfix` | **FATTO — LIVE** | `ClientQoL-Suite-26.4.jar` | `modelfix` (26.4-1.12, Client) |
| MouseTweaks x Accessories Fix | `mousetweaks-x-accessories-fix` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Curios API (`Curios-Suite-26.4.jar`); owo-lib non richiesto |
| Philips Ruins | `philips-ruins` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `philipsruins` (2.2+26.4, Both) |
| Simple Spears | `simple-spears` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `spearsmod` (1.7.1+26.4, Both) |
| TorchMaster | `torchmaster` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `torchmaster` (26.4.0-port, Both) |
| When Dungeons Arise: Seven Seas | `when-dungeons-arise-seven-seas` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `dungeons_arise_seven_seas` (1.0.4+26.4, Both) |

## Triage originale: `PORT (ha 26.x)` (7 — FATTO — LIVE: 5, NON INCLUSO: 2)

| Mod | Slug | Stato `v1.0.22` | JAR / Suite live | Dettaglio / Nota |
|---|---|---|---|---|
| Create: Dragons Plus | `create-dragons-plus` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_dragons_plus` (1.11.9, Both) |
| oωo (owo-lib) | `owo-lib` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Curios API (`Curios-Suite-26.4.jar`); owo-lib non richiesto |
| Chef's Delight - Farmer's Delight Villagers | `chefs-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `chefsdelight` (1.0.6, Both) |
| Create: Enchantment Industry | `create-enchantment-industry` | **FATTO — LIVE** | `Create-Suite-26.4.jar` | `create_enchantment_industry` (2.5.4b, Both) |
| Create: Ultimate Factory | `create-ultimate-factory` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| NoisiumForked | `noisiumforked` | **FATTO — LIVE** | `PerfUtils-Suite-26.4.jar` | `noisium` (2.8.5+mc26.4-neoforge, Both) |
| Rustic Delight | `rustic-delight` | **FATTO — LIVE** | `FarmersDelight-Suite-26.4.jar` | `rusticdelight` (1.7.1, Both) |

## Triage originale: `ATTESA (NeoForge 26.x)` (165 — FATTO — LIVE: 156, NON INCLUSO: 7, RIMOSSO: 2)

| Mod | Slug | Stato `v1.0.22` | JAR / Suite live | Dettaglio / Nota |
|---|---|---|---|---|
| YUNG's API | `yungs-api` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `yungsapi` (26.4-NeoForge-6.1.3, Both) |
| Applied Energistics 2 | `ae2` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `ae2` (26.4.0-homebaked, Both) |
| Bookshelf | `bookshelf-lib` | **FATTO — LIVE** | `Darkhax-Suite-26.4.jar` | `bookshelf` (26.4.0.0, Both) |
| Moonlight Lib | `moonlight` | **FATTO — LIVE** | `Supplementaries-Suite-26.4.jar` | `moonlight` (26.1.2-4.4.3, Both) |
| Puzzles Lib | `puzzles-lib` | **FATTO — LIVE** | `Fuzs-Suite-26.4.jar` | `puzzleslib` (26.4.1, Both) |
| Iceberg | `iceberg` | **FATTO — LIVE** | `Iceberg-Suite-26.4.jar` | `iceberg` (1.4.3.2, Both) |
| McJtyLib | `mcjtylib` | **FATTO — LIVE** | `McJty-Suite-26.4.jar` | `mcjtylib` (26.4-11.0.6, Both) |
| Rhino | `rhino` | **FATTO — LIVE** | `KubeJS-Suite-26.4.jar` | `rhino` (2101.2.8-local.1797283071, Both) |
| Sophisticated Core | `sophisticated-core` | **FATTO — LIVE** | `Sophisticated-Suite-26.4.jar` | `sophisticatedcore` (1.5.48, Both) |
| KubeJS | `kubejs` | **FATTO — LIVE** | `KubeJS-Suite-26.4.jar` | `kubejs` (26.4-8.0.6, Both) |
| RFTools Base | `rftools-base` | **FATTO — LIVE** | `McJty-Suite-26.4.jar` | `rftoolsbase` (26.4-11.0.6, Both) |
| Cucumber Library | `cucumber` | **FATTO — LIVE** | `Cucumber-Suite-26.4.jar` | `cucumber` (9.0.8, Both) |
| Lithostitched | `lithostitched` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `lithostitched` (2.0.8+beta1, Both) |
| CC: Tweaked | `cc-tweaked` | **FATTO — LIVE** | `CC-Suite-26.4.jar` | `computercraft` (1.122.0, Both) |
| Iron's Lib | `irons-lib` | **FATTO — LIVE** | `IronsSpellbooks-Suite-26.4.jar` | `irons_lib` (26.4-2.4.0, Both) |
| Refined Storage | `refined-storage` | **FATTO — LIVE** | `RefinedStorage-Suite-26.4.jar` | `refinedstorage` (3.2.1-26.4, Both) |
| Supplementaries | `supplementaries` | **FATTO — LIVE** | `Supplementaries-Suite-26.4.jar` | `supplementaries` (26.1.2-4.0.3, Both) |
| Biolith | `biolith` | **FATTO — LIVE** | `Quark-Suite-26.4.jar` | `biolith` (3.8.0-beta.2+26.3.99cccd3, Both) |
| Placebo | `placebo` | **FATTO — LIVE** | `Placebo-Suite-26.4.jar` | `placebo` (10.0.3, Both) |
| Prism | `prism-lib` | **FATTO — LIVE** | `Iceberg-Suite-26.4.jar` | `prism` (1.1.3, Both) |
| Titanium | `titanium` | **FATTO — LIVE** | `Titanium-Suite-26.4.jar` | `titanium` (4.0.19, Both) |
| FLIB | `flib` | **FATTO — LIVE** | `StorageNetwork-Suite-26.4.jar` | `flib` (0.2.11+26.4, Both) |
| Immersive Aircraft | `immersive-aircraft` | **FATTO — LIVE** | `Immersive-Suite-26.4.jar` | `immersive_aircraft` (26.4-SNAPSHOT, Both) |
| Mystical Agriculture | `mystical-agriculture` | **FATTO — LIVE** | `Mystical-Suite-26.4.jar` | `mysticalagriculture` (9.0.12, Both) |
| Occultism | `occultism` | **FATTO — LIVE** | `Occultism-Suite-26.4.jar` | `occultism` (1.272.1, Both) |
| ShatterLib / OctoLib | `shatterbyte-lib` | **FATTO — LIVE** | `Mekanism-Suite-26.4.jar` | `shatterlib` (0.7.0-beta.7+26.4, Both) |
| Sophisticated Backpacks | `sophisticated-backpacks` | **FATTO — LIVE** | `Sophisticated-Suite-26.4.jar` | `sophisticatedbackpacks` (3.26.29, Both) |
| Sophisticated Storage | `sophisticated-storage` | **FATTO — LIVE** | `Sophisticated-Suite-26.4.jar` | `sophisticatedstorage` (1.5.140, Both) |
| XNet | `xnet` | **FATTO — LIVE** | `McJty-Suite-26.4.jar` | `xnet` (26.4-11.0.6, Both) |
| Amendments | `amendments` | **FATTO — LIVE** | `Supplementaries-Suite-26.4.jar` | `amendments` (26.1.2-3.1.1, Both) |
| Better Library | `better-library` | **FATTO — LIVE** | `better_lib-neoforge-26.4-2.1.3.jar` | `better_lib` (2.1.3, Both) |
| CodxLib | `codxlib` | **FATTO — LIVE** | `AlexsMobs-Suite-26.4.jar` | `codxlib` (1.6.1, Both) |
| CoroUtil | `coroutil` | **RIMOSSO** | — | RIMOSSO — dipendenza di Zombie Awareness, non necessaria su 26.4 |
| Cristel Lib | `cristel-lib` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `cristellib` (3.1.13, Both) |
| Fragmentum | `fragmentum` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale 26.4 (fermo a 1.21.x o non necessario nel pack v1.0.22) |
| Glodium | `glodium` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `glodium` (26.4-1.2-neoforge, Both) |
| Hybrid API [HAPI] | `hybrid-api` | **FATTO — LIVE** | `KotlinAddons-Suite-26.4.jar` | `hapi` (1.2.1, Both) |
| libIPN | `libipn` | **FATTO — LIVE** | `libIPN-neoforge-26.4-6.10.0.jar` | `libipn` (6.10.0, Client) |
| Library Ferret | `library-ferret` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `libraryferret` (5.0.1, Both) |
| Patchouli | `patchouli` | **FATTO — LIVE** | `NaturesAura-Suite-26.4.jar` | `patchouli` (26.4-94, Both) |
| UnionLib | `unionlib` | **FATTO — LIVE** | `AntiqueAtlas-Suite-26.4.jar` | `unionlib` (26.4-13.3-NeoForge, Both) |
| Valhelsia Core | `valhelsia-core` | **FATTO — LIVE** | `ForbiddenArcanus-Suite-26.4.jar` | `valhelsia_core` (1.1.7, Both) |
| AdoraBuild: Structures | `adorabuild-structures` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `adorabuild_structures` (2.12.0+26.4, Both) |
| AdvancedAE | `advancedae` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `advanced_ae` (26.4.0, Both) |
| Advancement Plaques | `advancement-plaques` | **FATTO — LIVE** | `Iceberg-Suite-26.4.jar` | `advancementplaques` (1.7.3, Both) |
| AI Improvements: Performance Tuning | `ai-improvements` | **FATTO — LIVE** | `PerfUtils-Suite-26.4.jar` | `aiimprovements` (0.5.5, Both) |
| Alex's Mobs Continued | `alexs-mobs-continued` | **FATTO — LIVE** | `AlexsMobs-Suite-26.4.jar` | `alexsmobs` (2.2.3, Both) |
| Alternate Current | `alternate-current` | **FATTO — LIVE** | `PerfUtils-Suite-26.4.jar` | `alternate_current` (1.9.0, Both) |
| AppleSkin | `appleskin` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `appleskin` (3.0.10+mc26.4, Both) |
| Applied Energistics 2 Wireless Terminals | `applied-energistics-2-wireless-terminals` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `ae2wtlib` (260.0.0-SNAPSHOT, Both) |
| Aquaculture 2 | `aquaculture` | **FATTO — LIVE** | `Aquaculture-26.4-2.10.2.jar` | `aquaculture` (2.10.2, Both) |
| Armor of the Ages | `armor-of-the-ages` | **FATTO — LIVE** | `armoroftheages-neoforge-26.4-1.8.0.jar` | `armoroftheages` (1.8.0, Both) |
| Artifacts | `artifacts` | **FATTO — LIVE** | `Curios-Suite-26.4.jar` | `artifacts` (15.1.3, Both) |
| AttributeFix | `attributefix` | **FATTO — LIVE** | `Darkhax-Suite-26.4.jar` | `attributefix` (26.4.0.0, Both) |
| Pufferfish's Attributes | `attributes` | **FATTO — LIVE** | `Puffish-Suite-26.4.jar` | `puffish_attributes` (0.8.3, Both) |
| Awesome Dungeon Ocean | `awesome-dungeon-edition-ocean` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `awesomedungeonocean` (4.0.1+26.4, Both) |
| Battle Towers | `battle-towers` | **NON INCLUSO** | — | NON INCLUSO — escluso dal roster finale v1.0.22 (coperto da `Worldgen-Suite-26.4.jar` / `DungeonsAndTaverns-Suite-26.4.jar`) |
| Better Advancements | `better-advancements` | **FATTO — LIVE** | `ClientQoL-Suite-26.4.jar` | `betteradvancements` (0.6.0.82, Client) |
| Better Combat | `better-combat` | **FATTO — LIVE** | `BetterCombat-Suite-26.4.jar` | `bettercombat` (3.2.2, Both) |
| BetterF3 | `betterf3` | **FATTO — LIVE** | `ClientQoL-Suite-26.4.jar` | `betterf3` (20.0.0, Client) |
| Bloxy's Structures | `bloxys-structures` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `bloxysstructures` (1.18, Both) |
| Bronze | `bronze` | **FATTO — LIVE** | `Bronze-Suite-26.4.jar` | `bronze` (2.3.0+26.4, Both) |
| Comforts | `comforts` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `comforts` (16.0.0+26.4, Both) |
| Create: Flight Control | `create-flight-control` | **NON INCLUSO** | — | NON INCLUSO — sostituito da Valkyrien Skies 2 + VS Eureka (`VS2-Suite-26.4.jar`) |
| ChoiceTheorem's Overhauled Village | `ct-overhaul-village` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `ctov` (4.2.2b, Both) |
| Cut Through | `cut-through` | **FATTO — LIVE** | `Fuzs-Suite-26.4.jar` | `cutthrough` (26.4.0, Both) |
| Effortless Building | `effortless-building` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `effortlessbuilding` (4.3, Both) |
| Enchantment Descriptions | `enchantment-descriptions` | **FATTO — LIVE** | `Darkhax-Suite-26.4.jar` | `enchdesc` (26.4.0.0, Both) |
| Ender IO | `enderio` | **FATTO — LIVE** | `EnderIO-Suite-26.4.jar` | `enderio` (1.0.0.0-port-26.4+51b5c4ad37, Both) |
| Epic Knights: Shields Armor and Weapons | `epic-knights-shields-armor-and-weapons` | **FATTO — LIVE** | `epic-knights-26.4.jar` | `magistuarmory` (10.19, Both) |
| Explorer's Compass | `explorers-compass` | **FATTO — LIVE** | `Compass-Suite-26.4.jar` | `explorerscompass` (26.4-3.3.0-neoforge, Both) |
| Explorify | `explorify` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `explorify` (1.6.6, Both) |
| Extended AE | `extended-ae` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `extendedae` (26.4-1.1.2-neoforge, Both) |
| Falling Leaves (NeoForge/Forge) | `fallingleavesforge` | **FATTO — LIVE** | `ClientQoL-Suite-26.4.jar` | `fallingleaves` (1.0.0-Snapshot, Client) |
| FastFurnace | `fastfurnace` | **FATTO — LIVE** | `Placebo-Suite-26.4.jar` | `fastfurnace` (10.0.0+26.4, Both) |
| FastSuite | `fastsuite` | **FATTO — LIVE** | `Placebo-Suite-26.4.jar` | `fastsuite` (7.0.0+26.4, Both) |
| Forbidden and Arcanus | `forbidden-arcanus` | **FATTO — LIVE** | `ForbiddenArcanus-Suite-26.4.jar` | `forbidden_arcanus` (2.8.0, Both) |
| FramedBlocks | `framedblocks` | **FATTO — LIVE** | `FramedBlocks-12.0.0.jar` | `framedblocks` (12.0.0, Both) |
| Functional Storage | `functional-storage` | **FATTO — LIVE** | `Titanium-Suite-26.4.jar` | `functionalstorage` (4.0.19, Both) |
| Get It Together, Drops! | `get-it-together-drops` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `getittogetherdrops` (3.0.10+mc26.4, Both) |
| Guard Villagers | `guard-villagers` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `guardvillagers` (5.0.2, Both) |
| Hopo Better Mineshaft | `hopo-better-mineshaft` | **NON INCLUSO** | — | NON INCLUSO — coperto da YUNG's Better Mineshafts (`Yungs-Suite-26.4.jar`); Ruined Portals & Underwater Ruins live in `Worldgen-Suite-26.4.jar` |
| Hopo Better Ruined Portals | `hopo-better-ruined-portals` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `hoporp` (1.5.2, Both) |
| Hopo Better Underwater Ruins | `hopo-better-underwater-ruins` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `hopour` (1.2.9, Both) |
| Immersive Armors | `immersive-armors` | **FATTO — LIVE** | `Immersive-Suite-26.4.jar` | `immersive_armors` (1.8.3+26.3, Both) |
| Immersive Machinery | `immersive-machinery` | **FATTO — LIVE** | `Immersive-Suite-26.4.jar` | `immersive_machinery` (26.4-SNAPSHOT, Both) |
| Improved Village Placement | `improved-village-placement` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `improved_village_placement` (1.1.0, Both) |
| Incendium Legacy | `incendium` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `incendium` (5.5.4+26.3, Both) |
| Industrial Foregoing | `industrial-foregoing` | **FATTO — LIVE** | `Titanium-Suite-26.4.jar` | `industrialforegoing` (26.4-3.7, Both) |
| Inventory Profiles Next | `inventory-profiles-next` | **FATTO — LIVE** | `InventoryProfilesNext-neoforge-26.4-2.3.9.jar` | `inventoryprofilesnext` (2.3.9, Client) |
| Iron Furnaces | `iron-furnaces` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `ironfurnaces` (4.4.2+26.4, Both) |
| Iron Jetpacks | `iron-jetpacks` | **FATTO — LIVE** | `Cucumber-Suite-26.4.jar` | `ironjetpacks` (9.0.4, Both) |
| Item Borders | `item-borders` | **FATTO — LIVE** | `Iceberg-Suite-26.4.jar` | `itemborders` (1.3.3, Both) |
| Item Highlighter | `item-highlighter` | **FATTO — LIVE** | `Iceberg-Suite-26.4.jar` | `highlighter` (1.2.3, Both) |
| Jade Addons (Neo/Forge) | `jade-addons-forge` | **NON INCLUSO** | — | NON INCLUSO — integrazioni coperte direttamente da `Jade 26.4.1` + `MekaJadeUpgrades` |
| Just Enough Effect Descriptions (JEED) | `just-enough-effect-descriptions-jeed` | **FATTO — LIVE** | `JEI-Suite-26.4.jar` | `jeed` (26.4-2.5.3, Both) |
| Just Enough Resources (JER) | `just-enough-resources-jer` | **FATTO — LIVE** | `JEI-Suite-26.4.jar` | `jeresources` (1.10.1.local, Both) |
| Just Enough Breeding (JEBr) | `justenoughbreeding` | **FATTO — LIVE** | `JEI-Suite-26.4.jar` | `justenoughbreeding` (3.4.1, Both) |
| Leaves Be Gone | `leaves-be-gone` | **FATTO — LIVE** | `Fuzs-Suite-26.4.jar` | `leavesbegone` (26.4.0, Both) |
| Legendary Tooltips | `legendary-tooltips` | **FATTO — LIVE** | `Iceberg-Suite-26.4.jar` | `legendarytooltips` (1.6.3, Both) |
| LootJS: KubeJS Addon | `lootjs` | **FATTO — LIVE** | `KubeJS-Suite-26.4.jar` | `lootjs` (26.4-4.0.0, Both) |
| Macaw's Bridges | `macaws-bridges` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwbridges` (3.1.2, Both) |
| Macaw's Doors | `macaws-doors` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwdoors` (1.1.5, Both) |
| Macaw's Fences and Walls | `macaws-fences-and-walls` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwfences` (1.2.1, Both) |
| Macaw's Furniture | `macaws-furniture` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwfurnitures` (3.4.2, Both) |
| Macaw's Lights and Lamps | `macaws-lights-and-lamps` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwlights` (1.1.5, Both) |
| Macaw's Paintings | `macaws-paintings` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwpaintings` (1.1.0, Both) |
| Macaw's Paths and Pavings | `macaws-paths-and-pavings` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwpaths` (1.1.1, Both) |
| Macaw's Roofs | `macaws-roofs` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwroofs` (2.3.2, Both) |
| Macaw's Stairs | `macaws-stairs` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwstairs` (1.0.2, Both) |
| Macaw's Trapdoors | `macaws-trapdoors` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwtrpdoors` (1.1.5, Both) |
| Macaw's Windows | `macaws-windows` | **FATTO — LIVE** | `Macaws-Suite-26.4.jar` | `mcwwindows` (2.4.3, Both) |
| Medieval Buildings [End Edition] | `medieval-buildings-end-edition` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `medieval_end` (1.2.1+26.4, Both) |
| Medieval Buildings [Nether Edition] | `medieval-buildings-nether-edition` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `medieval_nether` (1.2.1+26.4, Both) |
| ME Requester | `merequester` | **FATTO — LIVE** | `AE2-Suite-26.4.jar` | `merequester` (26.4-1.5.2, Both) |
| MNS - Moog's Nether Structures | `mns-moogs-nether-structures` | **FATTO — LIVE** | `Moogs-Suite-26.4.jar` | `mns` (3.2.1, Both) |
| ModernFix | `modernfix` | **NON INCLUSO** | — | NON INCLUSO — sostituito da FerriteCore + Lithium + oalgocraft-core (PR #329/#354/#357) |
| Mutant Monsters | `mutant-monsters` | **FATTO — LIVE** | `Fuzs-Suite-26.4.jar` | `mutantmonsters` (26.4.0, Both) |
| Mystical Agradditions | `mystical-agradditions` | **FATTO — LIVE** | `Mystical-Suite-26.4.jar` | `mysticalagradditions` (9.0.5, Both) |
| Naturalist | `naturalist` | **FATTO — LIVE** | `naturalist-neoforge-26.4-2.0.7.jar` | `naturalist` (2.0.7, Both) |
| Nature's Compass | `natures-compass` | **FATTO — LIVE** | `Compass-Suite-26.4.jar` | `naturescompass` (26.4-3.3.0-neoforge, Both) |
| Nullscape | `nullscape` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `nullscape` (2.0.1+26.3, Both) |
| Nyf's Spiders | `nyfs-spiders` | **FATTO — LIVE** | `QoL-Bundle-26.4.jar` | `nyfsspiders` (3.0.1, Both) |
| Open Parties and Claims | `open-parties-and-claims` | **FATTO — LIVE** | `open-parties-and-claims-neoforge-26.4-0.34.1.jar` | `openpartiesandclaims` (0.34.1, Both) |
| Oritech | `oritech` | **FATTO — LIVE** | `oritech-2.0.0-exp18.jar` | `oritech` (2.0.0-exp18, Both) |
| Overflowing Bars | `overflowing-bars` | **FATTO — LIVE** | `Fuzs-Suite-26.4.jar` | `overflowingbars` (26.4.0, Both) |
| Pick Up Notifier | `pick-up-notifier` | **FATTO — LIVE** | `Fuzs-Suite-26.4.jar` | `pickupnotifier` (26.4.0, Both) |
| Powah! | `powah` | **FATTO — LIVE** | `Powah-26.4.0-alpha.jar` | `powah` (26.4.0-alpha, Both) |
| Primity | `primity` | **FATTO — LIVE** | `KotlinAddons-Suite-26.4.jar` | `primity` (0.3.0-beta.2+26.4-neoforge, Both) |
| Re:Avaritia | `re-avaritia` | **FATTO — LIVE** | `Re-Avaritia-neoforge-26.4-1.4.4-release.jar` | `avaritia` (1.4.4, Both) |
| Refined Storage - Curios Integration | `refined-storage-curios-integration` | **FATTO — LIVE** | `RefinedStorage-Suite-26.4.jar` | `refinedstorage_curios_integration` (2.0.1-26.4, Both) |
| Repurposed Structures - Neoforge/Forge | `repurposed-structures-forge` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `repurposed_structures` (7.8.5+26.4-neoforge, Both) |
| RFTools Utility | `rftools-utility` | **FATTO — LIVE** | `McJty-Suite-26.4.jar` | `rftoolsutility` (26.4-11.0.6, Both) |
| Simple Storage Network | `simple-storage-network` | **FATTO — LIVE** | `StorageNetwork-Suite-26.4.jar` | `storagenetwork` (1.13.2+26.4, Both) |
| Pufferfish's Skills | `skills` | **FATTO — LIVE** | `Puffish-Suite-26.4.jar` | `puffish_skills` (0.19.2, Both) |
| Sophisticated Backpacks Create Integration | `sophisticated-backpacks-create-integration` | **FATTO — LIVE** | `Sophisticated-Suite-26.4.jar` | `sophisticatedbackpackscreateintegration` (0.1.10.199+26.4, Both) |
| Sophisticated Storage Create Integration | `sophisticated-storage-create-integration` | **NON INCLUSO** | — | NON INCLUSO — addon Create 1.21.1 non portato; 46 mod Create/addon live in `Create-Suite-26.4.jar` |
| Sparse Structures | `sparsestructures` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `sparsestructures` (3.1.5, Both) |
| Storage Drawers | `storagedrawers` | **FATTO — LIVE** | `Storage-Addons-Suite-26.4.jar` | `storagedrawers` (26.4.0.2, Both) |
| Structory | `structory` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `structory` (1.3.18+26.3, Both) |
| Subtle Effects | `subtle-effects` | **FATTO — LIVE** | `Fzzy-Effects-Suite-26.4.jar` | `subtle_effects` (1.15.3, Both) |
| Summoning Rituals | `summoningrituals` | **FATTO — LIVE** | `AlmostReliable-Suite-26.4.jar` | `summoningrituals` (26.4-3.15.1, Both) |
| Super Factory Manager | `super-factory-manager` | **FATTO — LIVE** | `Super Factory Manager (SFM)-MC26.4-4.34.0.jar` | `sfm` (4.34.0, Both) |
| Tectonic | `tectonic` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `tectonic` (3.0.1, Both) |
| Terralith | `terralith` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `terralith` (2.6.5+26.4, Both) |
| The Bumblezone - NeoForge/Forge | `the-bumblezone` | **FATTO — LIVE** | `the_bumblezone-26.4.jar` | `the_bumblezone` (7.19.9+26.4-neoforge, Both) |
| The Lost Castle | `the-lost-castle` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `tlc` (2.1.1, Both) |
| The Undergarden | `the-undergarden` | **FATTO — LIVE** | `The_Undergarden-26.4-0.9.9.jar` | `undergarden` (0.9.9, Both) |
| Towns and Towers | `towns-and-towers` | **FATTO — LIVE** | `Worldgen-Suite-26.4.jar` | `t_and_t` (1.13.13, Both) |
| Traveler's Titles | `travelers-titles` | **FATTO — LIVE** | `ClientQoL-Suite-26.4.jar` | `travelerstitles` (26.4-NeoForge-6.1.0, Client) |
| Vic's Point Blank | `vics-point-blank` | **FATTO — LIVE** | `pointblank-neoforge-26.4-2.2.0.jar` | `pointblank` (2.2.0, Both) |
| Visuality: Reforged | `visuality-forge` | **FATTO — LIVE** | `VisualsQoL-Shared-Suite-26.4.jar` | `visuality` (3.0.0, Both) |
| Xaero's Minimap & World Map - Waystones Compatibility | `xaeros-minimap-world-map-waystones-compatibility-forge` | **RIMOSSO** | — | RIMOSSO — compat Xaero rimossa con la suite Xaero |
| YUNG's Better Desert Temples | `yungs-better-desert-temples` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `betterdeserttemples` (26.4-NeoForge-5.1.1, Both) |
| YUNG's Better Dungeons | `yungs-better-dungeons` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `betterdungeons` (26.4-NeoForge-6.1.1, Both) |
| YUNG's Better End Island | `yungs-better-end-island` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `betterendisland` (26.4-NeoForge-4.1.0, Both) |
| YUNG's Better Jungle Temples | `yungs-better-jungle-temples` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `betterjungletemples` (26.4-NeoForge-4.1.1, Both) |
| YUNG's Better Mineshafts | `yungs-better-mineshafts` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `bettermineshafts` (26.4-NeoForge-6.1.1, Both) |
| YUNG's Better Nether Fortresses | `yungs-better-nether-fortresses` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `betterfortresses` (26.4-NeoForge-4.1.1, Both) |
| YUNG's Better Ocean Monuments | `yungs-better-ocean-monuments` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `betteroceanmonuments` (26.4-NeoForge-5.1.1, Both) |
| YUNG's Better Strongholds | `yungs-better-strongholds` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `betterstrongholds` (26.4-NeoForge-6.1.1, Both) |
| YUNG's Better Witch Huts | `yungs-better-witch-huts` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `betterwitchhuts` (26.4-NeoForge-5.1.1, Both) |
| YUNG's Bridges | `yungs-bridges` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `yungsbridges` (26.4-NeoForge-6.1.0, Both) |
| YUNG's Extras | `yungs-extras` | **FATTO — LIVE** | `Yungs-Suite-26.4.jar` | `yungsextras` (26.4-NeoForge-6.1.0, Both) |
| Better Advanced Tooltips | `better-advanced-tooltips` | **FATTO — LIVE** | `KubeJS-Suite-26.4.jar` | `betteradvancedtooltips` (2604.1.1-local.1797492811, Both) |

## Triage originale: `SOLO-FABRIC` (1 — NON INCLUSO: 1)

| Mod | Slug | Stato `v1.0.22` | JAR / Suite live | Dettaglio / Nota |
|---|---|---|---|---|
| Enderscape | `enderscape` | **NON INCLUSO** | — | NON INCLUSO — solo Fabric upstream (asset ARR); End coperto da Nullscape + Better End Island + Medieval End |

## Triage originale: `MANUALE` (5 — FATTO — LIVE: 5)

| Mod | Slug | Stato `v1.0.22` | JAR / Suite live | Dettaglio / Nota |
|---|---|---|---|---|
| ftb-library | `ftb-library` | **FATTO — LIVE** | `FTB-Suite-26.4.jar` | `ftblibrary` (26.4.0.1, Both) |
| ftb-teams | `ftb-teams` | **FATTO — LIVE** | `FTB-Suite-26.4.jar` | `ftbteams` (26.4.0.5, Both) |
| Antique Atlas | `antique-atlas` | **FATTO — LIVE** | `AntiqueAtlas-Suite-26.4.jar` | `antiqueatlas` (26.4-8.0.1, Both) |
| ftb-quests | `ftb-quests` | **FATTO — LIVE** | `FTB-Suite-26.4.jar` | `ftbquests` (2604.0.10, Both) |
| ftb-xmod-compat | `ftb-xmod-compat` | **FATTO — LIVE** | `FTB-Suite-26.4.jar` | `ftbxmodcompat` (26.4.0, Both) |

## Triage originale: `BUMP` (104 — BUMP 26.4 — LIVE: 97, BUMP 26.4 — LIVE (JiJ): 1, NON INCLUSO: 3, RIMOSSO: 3)

| Mod | Slug | Stato `v1.0.22` | JAR / Suite live | Dettaglio / Nota |
|---|---|---|---|---|
| Architectury API | `architectury-api` | **BUMP 26.4 — LIVE** | `SharedLibs-Suite-26.4.jar` | `architectury` (23.2.3, Both) |
| Geckolib | `geckolib` | **BUMP 26.4 — LIVE** | `GeckoLib-Suite-26.4.jar` | `geckolib` (5.6-alpha-1, Both) |
| Curios API | `curios` | **BUMP 26.4 — LIVE** | `Curios-Suite-26.4.jar` | `curios` (18.0.0-beta.2+26.4, Both) |
| Balm | `balm` | **BUMP 26.4 — LIVE** | `Balm-Suite-26.4.jar` | `balm` (26.4.0.3, Both) |
| Cloth Config API | `cloth-config` | **BUMP 26.4 — LIVE** | `SharedLibs-Suite-26.4.jar` | `cloth_config` (26.4.173, Both) |
| GuideME | `guideme` | **BUMP 26.4 — LIVE** | `AE2-Suite-26.4.jar` | `guideme` (26.4.1-alpha, Both) |
| SuperMartijn642's Config Lib | `supermartijn642s-config-lib` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `supermartijn642configlib` (1.1.8, Both) |
| SuperMartijn642's Core Lib | `supermartijn642s-core-lib` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `supermartijn642corelib` (1.1.28.1, Both) |
| Prickle | `prickle` | **BUMP 26.4 — LIVE** | `Darkhax-Suite-26.4.jar` | `prickle` (26.4.0.1, Both) |
| Resourceful Lib | `resourceful-lib` | **BUMP 26.4 — LIVE** | `AdAstra-Suite-26.4.jar` | `resourcefullib` (7.0.0, Both) |
| Just Enough Items (JEI) | `jei` | **BUMP 26.4 — LIVE** | `JEI-Suite-26.4.jar` | `jei` (32.4.0.8, Both) |
| Fusion (Connected Textures) | `fusion-connected-textures` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `fusion` (1.3.17, Both) |
| Fzzy Config | `fzzy-config` | **BUMP 26.4 — LIVE** | `Fzzy-Effects-Suite-26.4.jar` | `fzzy_config` (0.7.7+26.4+neoforge, Both) |
| Resourceful Config | `resourceful-config` | **BUMP 26.4 — LIVE** | `AdAstra-Suite-26.4.jar` | `resourcefulconfig` (7.0.0, Both) |
| YetAnotherConfigLib (YACL) | `yacl` | **BUMP 26.4 — LIVE** | `SharedLibs-Suite-26.4.jar` | `yet_another_config_lib_v3` (3.9.12+26.4-neoforge, Both) |
| GlitchCore | `glitchcore` | **BUMP 26.4 — LIVE** | `GlitchCore-Suite-26.4.jar` | `glitchcore` (26.3.0.0.6, Both) |
| Modonomicon | `modonomicon` | **BUMP 26.4 — LIVE** | `Occultism-Suite-26.4.jar` | `modonomicon` (2.28.1, Both) |
| Moog's Structure Lib (moogs_structures) | `moogs-structure-lib` | **BUMP 26.4 — LIVE** | `Moogs-Suite-26.4.jar` | `moogs_structures` (4.1.1, Both) |
| Formations (Structure Library) | `formations` | **BUMP 26.4 — LIVE** | `Worldgen-Suite-26.4.jar` | `formations` (1.0.4, Both) |
| Jade 🔍 | `jade` | **BUMP 26.4 — LIVE** | `Jade-mc26.4-NeoForge-26.4.1.jar` | `jade` (26.4.1+neoforge, Both) |
| Rechiseled | `rechiseled` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `rechiseled` (1.3.0, Both) |
| Waystones | `waystones` | **BUMP 26.4 — LIVE** | `Balm-Suite-26.4.jar` | `waystones` (26.4.0.1, Both) |
| Athena | `athena-ctm` | **BUMP 26.4 — LIVE** | `AdAstra-Suite-26.4.jar` | `athena` (4.9.0, Both) |
| Integrated API | `integrated-api` | **BUMP 26.4 — LIVE** | `Worldgen-Suite-26.4.jar` | `integrated_api` (1.10.1, Both) |
| SmartBrainLib | `smartbrainlib` | **BUMP 26.4 — LIVE** | `GeckoLib-Suite-26.4.jar` | `smartbrainlib` (2.0.3, Both) |
| [ETF] Entity Texture Features | `entitytexturefeatures` | **BUMP 26.4 — LIVE** | `ETF-EMF-Suite-26.4.jar` | `entity_texture_features` (7.2.9, Client) |
| GraveStone Mod | `gravestone-mod` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `gravestone` (1.0.42+26.4, Both) |
| Mouse Tweaks | `mouse-tweaks` | **BUMP 26.4 — LIVE** | `ClientQoL-Suite-26.4.jar` | `mousetweaks` (2.32, Client) |
| Tom's Simple Storage Mod | `toms-storage` | **BUMP 26.4 — LIVE** | `Storage-Addons-Suite-26.4.jar` | `toms_storage` (2.13.0, Both) |
| Xaero's World Map | `xaeros-world-map` | **RIMOSSO** | — | RIMOSSO — sostituito da JourneyMap + Antique Atlas su MC 26.4 |
| Almanac | `almanac` | **BUMP 26.4 — LIVE** | `Almanac-Suite-26.4.jar` | `almanac` (1.26.11.1, Both) |
| AzureLib | `azurelib` | **BUMP 26.4 — LIVE** | `IronsSpellbooks-Suite-26.4.jar` | `azurelib` (4.1.12, Both) |
| Collective | `collective` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `collective` (8.98, Both) |
| CreativeCore | `creativecore` | **BUMP 26.4 — LIVE** | `AmbientSounds-Suite-26.4.jar` | `creativecore` (2.14.26, Client) |
| JamLib | `jamlib` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `jamlib` (2.3.3+26.4.x, Both) |
| Searchables | `searchables` | **BUMP 26.4 — LIVE** | `ClientQoL-Suite-26.4.jar` | `searchables` (1.0.1, Client) |
| TerraBlender | `terrablender` | **BUMP 26.4 — LIVE** | `GlitchCore-Suite-26.4.jar` | `terrablender` (26.3.0.0.10, Both) |
| 3D Skin Layers | `3dskinlayers` | **BUMP 26.4 — LIVE** | `TR7ZW-Suite-26.4.jar` | `skinlayers3d` (1.12.0, Client) |
| Advanced Netherite | `advanced-netherite` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `advancednetherite` (2.4.5, Both) |
| AmbientSounds | `ambientsounds` | **BUMP 26.4 — LIVE** | `AmbientSounds-Suite-26.4.jar` | `ambientsounds` (6.3.12, Client) |
| BadOptimizations | `badoptimizations` | **BUMP 26.4 — LIVE** | `ClientQoL-Suite-26.4.jar` | `badoptimizations` (3.0.2, Client) |
| Biomes O' Plenty | `biomes-o-plenty` | **BUMP 26.4 — LIVE** | `GlitchCore-Suite-26.4.jar` | `biomesoplenty` (26.3.0.0.31, Both) |
| Building Wands | `building-wands` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `wands` (3.3.5, Both) |
| Chat Heads | `chat-heads` | **BUMP 26.4 — LIVE** | `ClientQoL-Suite-26.4.jar` | `chat_heads` (1.3.4, Client) |
| Chunk Loaders | `chunk-loaders` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `chunkloaders` (1.2.9, Both) |
| Chunky | `chunky` | **BUMP 26.4 — LIVE** | `PerfUtils-Suite-26.4.jar` | `chunky` (1.5.120, Both) |
| Clumps | `clumps` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `clumps` (26.4.1, Both) |
| Connected Glass | `connected-glass` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `connectedglass` (1.1.14, Both) |
| Construction Sticks | `construction-sticks` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `constructionstick` (3.0.10+mc26.4, Both) |
| Controlling | `controlling` | **BUMP 26.4 — LIVE** | `ClientQoL-Suite-26.4.jar` | `controlling` (26.4.3, Client) |
| Cooking for Blockheads | `cooking-for-blockheads` | **BUMP 26.4 — LIVE** | `Balm-Suite-26.4.jar` | `cookingforblockheads` (26.4.0.1, Both) |
| Crafting Tweaks | `crafting-tweaks` | **BUMP 26.4 — LIVE** | `Balm-Suite-26.4.jar` | `craftingtweaks` (26.4.0.1, Both) |
| Crash Assistant | `crash-assistant` | **BUMP 26.4 — LIVE** | `CrashAssistant-neoforge-26.4-1.11.15.jar` | `crash_assistant` (1.11.15, Both) |
| Default Options | `default-options` | **BUMP 26.4 — LIVE** | `Balm-Suite-26.4.jar` | `defaultoptions` (26.4.0.1, Both) |
| Double Doors | `double-doors` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `doubledoors` (7.5, Both) |
| Dungeons and Taverns | `dungeons-and-taverns` | **BUMP 26.4 — LIVE** | `DungeonsAndTaverns-Suite-26.4.jar` | `mr_dungeons_andtaverns` (6.2.0, Both) |
| Dungeons and Taverns Ancient City Overhaul | `dungeons-and-taverns-ancient-city-overhaul` | **BUMP 26.4 — LIVE** | `DungeonsAndTaverns-Suite-26.4.jar` | `mr_dungeons_andtavernsancientcityoverhaul` (4.1, Both) |
| Dungeons and Taverns Ocean Monument Overhaul | `dungeons-and-taverns-ocean-monument-overhaul` | **NON INCLUSO** | — | NON INCLUSO — modulo opzionale escluso; core + Ancient City + Woodland Mansion live in `DungeonsAndTaverns-Suite-26.4.jar` |
| Dungeons and Taverns Pillager Outpost Overhaul | `dungeons-and-taverns-pillager-outpost-overhaul` | **NON INCLUSO** | — | NON INCLUSO — modulo opzionale escluso; core + Ancient City + Woodland Mansion live in `DungeonsAndTaverns-Suite-26.4.jar` |
| Dungeons and Taverns Stronghold Overhaul | `dungeons-and-taverns-stronghold-overhaul` | **NON INCLUSO** | — | NON INCLUSO — modulo opzionale escluso; core + Ancient City + Woodland Mansion live in `DungeonsAndTaverns-Suite-26.4.jar` |
| Dungeons and Taverns Woodland Mansion Overhaul | `dungeons-and-taverns-woodland-mansion-overhaul` | **BUMP 26.4 — LIVE** | `DungeonsAndTaverns-Suite-26.4.jar` | `mr_dungeons_andtavernswoodlandmansionoverhaul` (2.2.1, Both) |
| Durability Tooltip | `durability-tooltip` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `durabilitytooltip` (1.2.0, Both) |
| Dynamic FPS | `dynamic-fps` | **BUMP 26.4 — LIVE** | `ClientQoL-Suite-26.4.jar` | `dynamic_fps` (3.11.12, Client) |
| Ecologics | `ecologics` | **BUMP 26.4 — LIVE** | `Ecologics-NeoFab-26.4-2.8.1.jar` | `ecologics` (2.8.1, Both) |
| [EMF] Entity Model Features | `entity-model-features` | **BUMP 26.4 — LIVE** | `ETF-EMF-Suite-26.4.jar` | `entity_model_features` (3.3.16, Client) |
| Entity Culling | `entityculling` | **BUMP 26.4 — LIVE** | `TR7ZW-Suite-26.4.jar` | `entityculling` (1.12.3, Client) |
| FallingTree | `fallingtree` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `fallingtree` (25, Both) |
| Farming for Blockheads | `farming-for-blockheads` | **BUMP 26.4 — LIVE** | `Balm-Suite-26.4.jar` | `farmingforblockheads` (26.4.0.1, Both) |
| FerriteCore | `ferrite-core` | **BUMP 26.4 — LIVE** | `ferritecore-9.0.0-neoforge.jar` | `ferritecore` (9.0.0, Both) |
| Formations Nether | `formations-nether` | **BUMP 26.4 — LIVE** | `Worldgen-Suite-26.4.jar` | `formationsnether` (1.0.5+b, Both) |
| Formations Overworld | `formations-overworld` | **BUMP 26.4 — LIVE** | `Worldgen-Suite-26.4.jar` | `formationsoverworld` (1.0.5+c, Both) |
| Friends&Foes (Forge/NeoForge) | `friends-and-foes-forge` | **BUMP 26.4 — LIVE** | `friendsandfoes-neoforge-5.0.7+mc26.4.jar` | `friendsandfoes` (5.0.7, Both) |
| Item Collectors | `item-collectors` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `itemcollectors` (1.1.12, Both) |
| Just Enough Professions (JEP) | `just-enough-professions-jep` | **BUMP 26.4 — LIVE** | `JEI-Suite-26.4.jar` | `justenoughprofessions` (14.0.0, Both) |
| Just Hammers | `just-hammers` | **BUMP 26.4 — LIVE** | `JustHammers-Suite-26.4.jar` | `justhammers` (26.4.0.1, Both) |
| KleeSlabs | `kleeslabs` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `kleeslabs` (26.4.0.1, Both) |
| Ksyxis | `ksyxis` | **BUMP 26.4 — LIVE** | `PerfUtils-Suite-26.4.jar` | `ksyxis` (1.4.6, Both) |
| Lithium | `lithium` | **BUMP 26.4 — LIVE** | `lithium-neoforge-0.27.0+mc26.4.jar` | `lithium` (0.27.0, Both) |
| Let Me Despawn | `lmd` | **BUMP 26.4 — LIVE** | `Almanac-Suite-26.4.jar` | `letmedespawn` (1.26.11.1, Both) |
| Lootr | `lootr` | **BUMP 26.4 — LIVE** | `lootr-neoforge-26.4-1.26.43.126.jar` | `lootr` (1.26.43.126, Both) |
| MES - Moog's End Structures | `mes-moogs-end-structures` | **BUMP 26.4 — LIVE** | `Moogs-Suite-26.4.jar` | `mes` (2.2.1, Both) |
| MVS - Moog's Voyager Structures | `moogs-voyager-structures` | **BUMP 26.4 — LIVE** | `Moogs-Suite-26.4.jar` | `mvs` (5.2.1, Both) |
| More Culling | `moreculling` | **BUMP 26.4 — LIVE** | `moreculling-neoforge-26.4-1.10.0-beta.1.jar` | `moreculling` (1.10.0-beta.1, Client) |
| NetherPortalFix | `netherportalfix` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `netherportalfix` (26.4.0.1, Both) |
| No Chat Reports | `no-chat-reports` | **BUMP 26.4 — LIVE** | `VisualsQoL-Shared-Suite-26.4.jar` | `nochatreports` (26.4-v2.22.0, Both) |
| Not Enough Animations | `not-enough-animations` | **BUMP 26.4 — LIVE** | `TR7ZW-Suite-26.4.jar` | `notenoughanimations` (1.12.8, Client) |
| Packet Fixer | `packet-fixer` | **BUMP 26.4 — LIVE** | `PerfUtils-Suite-26.4.jar` | `packetfixer` (3.3.7, Both) |
| Particle Core | `particle-core` | **BUMP 26.4 — LIVE** | `ClientQoL-Suite-26.4.jar` | `particle_core` (0.3.3+26.4+neoforge, Client) |
| Ping Wheel | `ping-wheel` | **BUMP 26.4 — LIVE** | `VisualsQoL-Shared-Suite-26.4.jar` | `pingwheel` (1.12.1, Both) |
| RightClickHarvest | `rightclickharvest` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `rightclickharvest` (4.7.2+26.4.x, Both) |
| Serene Seasons | `serene-seasons` | **BUMP 26.4 — LIVE** | `GlitchCore-Suite-26.4.jar` | `sereneseasons` (26.1.2.0.13, Both) |
| Shulker Box Tooltip | `shulkerboxtooltip` | **BUMP 26.4 — LIVE** | `VisualsQoL-Shared-Suite-26.4.jar` | `shulkerboxtooltip` (5.4.4+26.4, Both) |
| Simple Magnets | `simple-magnets` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `simplemagnets` (1.1.12.2, Both) |
| Simple Voice Chat | `simple-voice-chat` | **BUMP 26.4 — LIVE** | `VoiceChat-Suite-26.4.jar` | `voicechat` (2.6.28+26.4, Both) |
| Sound Physics Remastered | `sound-physics-remastered` | **BUMP 26.4 — LIVE** | `VoiceChat-Suite-26.4.jar` | `sound_physics_remastered` (1.5.4+26.4, Both) |
| spark | `spark` | **BUMP 26.4 — LIVE** | `spark-1.10.201-neoforge.jar` | `spark` (1.10.201, Both) |
| Structure Layout Optimizer | `structure-layout-optimizer` | **BUMP 26.4 — LIVE** | `Worldgen-Suite-26.4.jar` | `structure_layout_optimizer` (1.1.6+26.4-neoforge, Both) |
| Tough As Nails | `tough-as-nails` | **RIMOSSO** | — | RIMOSSO — rimosso intenzionalmente dal pack 26.4 (PR #278) |
| Trash Cans | `trash-cans` | **BUMP 26.4 — LIVE** | `SuperMartijn642-Suite-26.4.jar` | `trashcans` (1.1.2, Both) |
| TrashSlot | `trashslot` | **BUMP 26.4 — LIVE** | `QoL-Bundle-26.4.jar` | `trashslot` (26.4.0.1, Both) |
| Trek | `trek` | **BUMP 26.4 — LIVE** | `Worldgen-Suite-26.4.jar` | `mr_trek` (1-B0.6.2.2, Both) |
| Xaero's Minimap | `xaeros-minimap` | **RIMOSSO** | — | RIMOSSO — sostituito da JourneyMap + Antique Atlas su MC 26.4 |
| Kotlin for Forge | `kotlin-for-forge` | **BUMP 26.4 — LIVE** | `kotlinforforge-6.6.0-all.jar` | `kotlinforforge-6.6.0-all` (6.6.0 (language provider), Both) |
| MezzConfig | `mezzconfig` | **BUMP 26.4 — LIVE (JiJ)** | `JEI-Suite-26.4.jar` | mezz_config (JiJ embedded) |

## Triage originale: `RIMUOVERE` (2 — RIMOSSO: 2)

| Mod | Slug | Stato `v1.0.22` | JAR / Suite live | Dettaglio / Nota |
|---|---|---|---|---|
| VulkanModNeoForge | `vulkanmodneoforge` | **RIMOSSO** | — | RIMOSSO — MC 26.4 usa Vulkan nativo di Mojang + Iris Vulkan |
| Forgified Fabric API | `forgified-fabric-api` | **RIMOSSO** | — | RIMOSSO — dipendenza legacy di VulkanMod, non necessaria su MC 26.4 |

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
- **Repo & CI (`port/REPO_CI_AUDIT.md`)**: PR #10 **6/6 CI PASS** e `MERGEABLE`. Rimosso worktree stantio ``bebbe-ci` (worktree locale stantio)` e 5 branch locali uniti (`ci-config`, `pass4-*`, `pass5-*`, `pass6-*`, `pr-9`).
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
- **Google Drive**: cartella `OalgoCraft-26.4-Jars` (`https://drive.google.com/drive/folders/1gi4HkYCKOFced6Ahj64qtVBNUGlArfaj`) sincronizzata con tutti i jar MC 26.4.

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
- **Google Drive**: `02-merged-suites` ora **20** file (**247 file unici totali**: 90 `01-ported-jars`, 20 `02-merged-suites`, 108 `03-bump-official`, 29 `04-bump-extra`).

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
- **Google Drive**: `OalgoCraft-26.4-Jars` (`https://drive.google.com/drive/folders/1gi4HkYCKOFced6Ahj64qtVBNUGlArfaj`) sincronizzata (**247 file unici**: 90 `01-ported-jars`, 20 `02-merged-suites`, 108 `03-bump-official`, 29 `04-bump-extra`).

### Risultati Wave 13 — 12/13 Suite Master Verdi su JDK 26 + AOT (2026-12-15)
- **Test integrazione solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W13_JDK26.md`)**: **PASS (`rc=0`)** con **129 jar / 160 `modId` unici / 12 su 13 suite master attive** (**+5 mod** rispetto a W12: `rftoolsutility`, `xnet`, `cucumber`, `extendedcrafting`, `ironjetpacks`; **8.850 advancement** [+104 vs W12, +1.111 vs W8]).
  - **Suite verdi (12/13):** **`McJty-Suite-26.4.jar` (5 mod)**, **`Cucumber-Suite-26.4.jar` (3 mod)**, `AE2-Suite-26.4.jar` (7 mod), `Immersive-Suite-26.4.jar` (4 mod), `Moogs-Suite-26.4.jar` (4 mod), `Sophisticated-Suite-26.4.jar` (3 mod), `Fuzs-Suite-26.4.jar` (6 mod), `Darkhax-Suite`, `FTB-Core-Suite`, `Compass-Suite`, `Puffish-Suite`, `Xaero-Suite`.
  - Cold boot (fresh world): Wall-to-`Done` **`49.486s`**, MC `Done` **`8.585s`**, Total `52.521s`, RSS **`3993.6 MB`**.
  - AOT Train (`w13_jdk26.aot` = `200.1 MB`): Wall-to-`Done` `58.956s`, MC `Done` `2.602s`, Total `80.749s`, RSS `3296.7 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`46.377s`** (−0.51s vs W12 anche con +5 mod!), MC `Done` **`1.682s`**, Total **`49.405s`**, RSS **`3951.7 MB`**.
- **Comandi verificati** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **Residui isolati (3)**: `mekanismcurios` (`MekanismItemContainerMixin` `@Shadow stack`; gli altri 5 mod di `Mekanism-Suite` sono verdi), `bronze` (`bronze:trowel/*` tag `No key items` + advancement), `biolith` (`BiolithCommands` `string()`).
- **Google Drive**: aggiornate `McJty-Suite`, `Cucumber-Suite`, `Mekanism-Suite` e gli 8 jar ricompilati in-place (**247 file unici**, 0 duplicati).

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
- **Google Drive**: `OalgoCraft-26.4-Jars` (`https://drive.google.com/drive/folders/1gi4HkYCKOFced6Ahj64qtVBNUGlArfaj`) sincronizzata (**252 file unici**: 94 `01-ported-jars`, 20 `02-merged-suites`, 108 `03-bump-official`, 30 `04-bump-extra`).

### Risultati Wave 15 — Occultism, Modonomicon 2.28.1, Bronze & Biolith Verdi (2026-12-15)
- **Totale jar MC 26.4 pronti in locale (git-ignored)**: **233 jar** (**94** propri/portati + **108** `BUMP` base + **31** `BUMP`/datapack extra incl. `modonomicon-26.4-neoforge-2.28.1.jar`).
- **Test integrazione finale solo JDK 26 + AOT Cache (`port/INTEGRATION_TEST_W15_JDK26.md`)**: **PASS (`rc=0`)** con **131 jar / 167 `modId` unici / 13 su 13 suite master originali verdi** (**10.818 advancement** [+960 vs W14, +3.079 vs W8], **92** compression chain).
  - **Nuovi verdi W15 (+4 mod):** **`modonomicon 2.28.1`**, **`occultism 1.272.1`**, **`bronze 2.3.0+26.4`**, **`biolith 3.8.0-beta.2+26.3.99cccd3`**.
  - Cold boot (fresh world): Wall-to-`Done` **`88.170s`**, MC `Done` **`13.023s`**, Total `91.347s`, RSS **`3483.5 MB`**.
  - AOT Train (`w15_jdk26.aot` = `205.5 MB`): Wall-to-`Done` `98.047s`, MC `Done` `3.834s`, RSS `3057.3 MB`.
  - **Warm AOT Run:** Wall-to-`Done` **`85.769s`**, MC `Done` **`1.755s`**, Total **`88.858s`**, RSS **`3671.7 MB`**.
- **Comandi verificati** (cold, AOT train, AOT run): `oalgocraft age get`, `list`, `torchmaster torchdump`, `stop` (`rc=0`).
- **Isolati (2):** `artifacts` (`expandability` JarInJar mixin crash: `FallLocation`/`setInWater`); `EnderIO-Suite-26.4.jar` (doppia registrazione `enderio:engine_soul` quando mergeata — tenuti i sub-jar `endercore` + `enderio` entrambi verdi, non caricata la suite rotta su Drive).
- **Google Drive**: `04-bump-extra` ora **31** file (+`modonomicon-26.4-neoforge-2.28.1.jar`), **253 file unici totali**, 0 duplicati.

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
### Risultati Waves 30–32 & Release `v1.0.16`–`v1.0.21` (2026-12-19 / 2026-12-22, PR `#202`–`#339`)
- **UI & Creative Tabs (`#203`, `#280`, `#296`, `#298`, `#304`, `#307`, `#315`, `#285`):** unificate tutte le **36+ famiglie multi-tab** (`Create`, `Immersive Engineering`, `AE2`, `Industrial Foregoing`, `LetsDo`, `For Blockheads`, `Immersive Aircraft+Vehicles`, `TaCZ`, `Botany Pots`, ecc.) sotto tab padre con sub-tab laterali scorrevoli in `oalgocraft-client`; nascoste le facciate AE2 via `shouldDisplay` preservando `AE2 JEIPlugin`.
- **Nuovi contenuti & rimozioni di design:**
  - **`DistantHorizonsSeedGen` (`SeedGen 0.9.1`)** portato a MC 26.4 / NeoForge 26.4 / DH 3.4.1 Vulkan (`#332`, `#334` Brigadier `SerializableArgument`, `#335` `PermissionProviderCheck`, `#336` `TreeGrower` + `ConcurrentHashMap`).
  - **`Better-Leaves`** (Motschen's Better Leaves 9.6) integrato e attivo di default (`#331`, `#338`).
  - **Rimozione `Tough As Nails`** da config, quest e `GlitchCore-Suite` (`#278`); sostituzione definitiva della suite `Xaero` con `JourneyMap` + `Antique Atlas`.
  - **Fix `Terratonic` (`#282`, `#292`):** rimossi i 3 file root collidenti di `Terralith` preservando le density function così che `Tectonic Terratonic` vinca sempre.
  - **Overhaul FTB Quests & Codex (`#249`):** layout, ricompense e localizzazione EN/IT completi su tutte le 16 Età (incl. mapping `Ceramics` `#208` e namespace `v1.0.16` `#209`).
- **Rendering Vulkan, Iris & Stabilità MP (`#210`–`#339`):** shader `Bumblezone` convertiti a Vulkan SPIR-V (`#224`), fix Iris/Bliss (`#284`, `#318`, `#326`), `Create` Ponder 3D & Schematics (`#297`, `#306`, `#337`, `#340`), `Compact Machines` (`#305`, `#308`, `#339`), eliminazione siti `IncompatibleClassChangeError` (`#242`) e `NoiseColumn.getBlock` null deref (`#243`), fix `ArsNouveau` / `AdAstra` / `Goety` / `ProductiveBees` / `JEED` / `ArPhEx` (`#290`–`#333`).

### Risultati Wave 1 — Zero-Bug Sweep pack-wide (2026-12-22, PR `#341`–`#353`, `#358`, `#365`, `#368`)
- **Guardie `ItemAccess.forStack` pack-wide (`0` siti residui):** protetti tutti i call-site contro `ItemStack.EMPTY`/`null` su `Create` (`21` siti, `#343`), Wave 1B-1/2/3/4 (`#344`, `#351` `139` siti su 9 JAR + `ICBlockTags`, `#352` 7 JAR + model/tag WARN, `#358` ultimi 5 JAR promossi).
- **Ripristino `BlockEntity.getUpdateTag(HolderGetter$Provider)` (`19` JAR):** `Ars Nouveau` (`#346`), Batch 2 (`5` JAR, `#348`), Batch 1 (`13` JAR, `#349`).
- **Fix CTD & Leak critici:**
  - `Screen` double-blur CTD risolto su `5` JAR + texture mancanti `Better-Leaves` (`#350`).
  - Deadlock worldgen in `Immersive Engineering` blockstate loot condition risolto (`#341`).
  - Eliminati **5 leak di `ClientLevel`** al cambio mondo (`#345`) e rilasciato il server integrato allo stop (`#347`).
  - Wave 1C/1D/1E zero-warnings sweep (`#353`, `#365` `IceAndFire`/`IE`/`AE2`, `#368` log-storm root causes).

### Risultati Wave 2 — Ottimizzazioni Java, RAM, VRAM & GC (2026-12-22, PR `#328`, `#329`, `#354`–`#367`, `#373`, `#375`)
- **RAM & Heap:**
  - `FerriteCore` + `VS2` blockstate interning e deduplica occlusion shapes (`~560–750 MB` RAM risparmiati, `#329`) + pruning post-bake `ModelBakery` e lazy `AttributeInstance` (`#357`).
  - Compaction `VS2` `VsiBlockState`/map e lazy-loading asset `TaCZ` / `GeckoLib` / `AzureLib` (`~430–475 MB` RAM + boot più rapido, `#355`).
  - **`oalgocraft-core`**: `6` nuovi mixin di ottimizzazione RAM e boot-time MC 26.4 (`#354`).
- **VRAM & Atlanti:** dimezzamento atlanti client (`#356`) e cap `blocks` atlas a `mip=2` con zero padding `mip=0` (**`~1.1 GiB` VRAM risparmiati**, `#373`).
- **CPU, Thread & GC Churn:**
  - **`VS2` Krunch skip** su dimensioni senza navi (`#366`): elimina **`44.5K` JNI threads / 20s** e **`1.8–4.3 GiB/s` di Eden churn**.
  - **Eliminazione 4x rebuild tab Creative** all'ingresso nel mondo (`#299`, `#375`).
  - **JVM G1GC / Netty / Thread pools (`#328`, `#361`):** eliminato Remark/IHOP thrashing, limitata RAM diretta Netty e thread pool `VS2`/`DragonLib`.
  - **Mod-specific hot paths:** `Moonlight`/`Balm`/`Ars Nouveau` startup + rilascio texture `TitleScreen` (`#359`), `DH` `ChunkUpdateQueueManager` busy-spin & `SeedGen` perf (`#360`), `Fusion` connecting-texture & `ETF`/`EMF` indexing O(1) (`#362`), `Create` JEI plugin & `RuntimeDataGenerator` (`#363`), `crimson_curse` player-NBT & `tick.mcfunction` storms (`#364`), `JEI-Suite` startup e memoria ingredienti (`#367`).

### Risultati Fusione v5 (`30` Suite) & Release `v1.0.22` (2026-12-22 / 2026-12-23, PR `#369`–`#379`)
- **Fusione deterministica v5 (`port/tools/fuse_v5_suites_26_4.py`, `#369`):**
  - Consolidati **`30` spec v5** (`29` suite fuse + `1` refresh JiJ `Registrate` su `FarmersDelight-Suite`), portando il pack da **`207 -> 130` JAR client (`-77` JAR)** e da **`202 -> 120` JAR server (`-82` JAR)** con rimozione verificata via bytecode dei JAR strettamente client-only dal server dedicato (`0` split package, `@EventBusSubscriber` scoped automaticamente, `META-INF/accesstransformer.cfg` e AT secondari preservati).
  - Fix di stabilizzazione v5: deduplica `KubeJSPlugins.load` su suite multi-mod (`#370`), widening `SeedGen TreeGrower` (`#371`), guard duplicati `Mekanism CreativeTabDeferredRegister` (`#372`), `better-advanced-tooltips` spostato in `KubeJS-Suite` + datapack `atmosphere:weather_condition` (`#374`), iterazione single-pass `HolderSet` in `JEI` (`#377`), bump release **`v1.0.22`** (`#378`), propagazione virtual `ModelData` su `Create` shaft/cogwheel (`#379`).

### Risultati Zero-Warn Blitz (`#380`–`#389`) & Verifica Finale 4-Rig / Server Live (2026-12-23)
- **Zero-Warn Blitz (10 PR consecutive):**
  - `#380` (`JEI AnvilRecipeMaker` filtro `isEnchantable`), `#381` (`Supplementaries` `antique_ink`/`RoadSign` + `Hexerei-client.toml`), `#382` (`OalgoFusionBakeCache` deadlock rientrante `ModelBaker.compute`), `#383` (`DH` startup/snow + `SeedGen` server mixin + `ChunkAccess` post-processing), `#384` (sync **23** schemi config TOML MC 26.4 per `ConfigTracker`), `#385` (Track 3 `pack.mcmeta` `PackFormat` 26.4, `Easy Mob Farm` debug WARN, refmap morti & compat opzionali), `#386` (Track 5 `Create`/`Quark`/`Draconic`/`GlitchCore`), `#387` (Track 8 `macabre` renderer, `AE2 ScreenStyle`, `builtin/entity`, `Sophisticated`), `#388` (Track 2 `Blueprint` + patcher schema `.nbt` legacy — **`23.996/23.996` `.nbt` verificati via MC 26.4 `NbtIo.readCompressed`, `FAIL=0`**), `#389` (`SeedGen` `NeoForgePlatform.dynamicRegistries` -> `WORLD_REGISTRIES` per MP `Bumblezone`).
- **Verifica di produzione `v1.0.22` (4 rig client + server dedicato live):**

| Ambiente | Hardware / Profilo | Roster JAR | Esito & Metriche live |
|---|---|---|---|
| **Server dedicato live** | Dedicated Server (`MC 26.4`, Java `25.0.5.1 LTS`) | **120** JAR (`119` shared + `gpucraft-2.0.5.jar`) | **PASS** — **`20.000 TPS`**, **`1.886 ms/t`** Overworld, `Done 9.876s`, **`0` `ERROR`/`FATAL`**, `RSS 7.62 GB` |
| **Client `kay`** | RTX 5090 (Vulkan + Iris, shaders OFF default) | **130** JAR (`128` + `iris` + `oalgocraft-client`) | **PASS** — boot pulito, ingresso MP & rendering Vulkan verificati |
| **Client `asus-rog`** | RTX 5080 (Vulkan + Iris) | **130** JAR | **PASS** — boot pulito, ingresso MP & rendering Vulkan verificati |
| **Client `nerv`** | RTX 3070 8 GB (Vulkan + Iris) | **130** JAR | **PASS** — boot pulito, VRAM sotto budget grazie a cap mip=2 (`#373`) |
| **Client `flyinguwu`** | GTX 1060 6 GB (Vulkan + Iris) | **130** JAR | **PASS** — entry-level 6 GB VRAM verificato senza OOM né crash |

## Aggiornamenti post-lancio `v1.0.23`–`v1.0.26` (2026-12-26)

| Release | Commit / Tag | Sintesi tecnica |
|---|---|---|
| **`v1.0.23`** | `f82b255e` (`2026-12-26`) | Fix **Distant Horizons `3.4.1` + SeedGen `0.9.1` + Bliss-Vulkan** (fast-path cache fetch, stop cascata `CHUNKS_ONLY`, clear sticky regenerate `#963`); protezione deadlock worldgen off-thread `ServerLevel.getCurrentDifficultyAt` in `oalgocraft-core` + `Quark-Suite` (`#1008`); fix sync `RegistryAccess` `ZeroCore` e `Spelunkery`. |
| **`v1.0.24`** | `eb32d796` (`2026-12-26`) | Fix stabilità & perf **Wave 6** (`#984`–`#1006`: launcher, KubeJS, `Better-Leaves`, Sodium `VertexBufferWriter` su IceAndFire + shader `WATER_SUN_SPECULAR`, JEI startup/runtime); audit completo **FTB Quests 16 Età** (`#1010`); **16 libri GuideME bilingue EN/IT** (`#1011`); fix `AetherTitleScreen` + registrazione `patch_aether_titlescreen_modsbutton_26_4.py` (`#1012`/`#1013`) e `patch_w6_iaf_bliss_iris_26_4.py` (`#1018`); preload Vulkan `CubeMap` in `oalgocraft-client` (`#1017`). |
| **`v1.0.25`** | `79e64273` (`2026-12-26`) | Rifinitura di tutti i **16 libri GuideME** bilingue (`#1035`, `232` pagine EN/`_it_it`: `0` chiavi quest interne, `0` `modid:id` grezzi in prosa, `0` conflitti YAML `item_ids:` duplicati per locale) + 6 check di regressione stretti in `scripts/check_age_books.py`. |
| **`v1.0.26`** | `c14cc7b0` (`2026-12-26`) | Ciclo giorno/notte asimmetrico (**15 min giorno / 5 min notte**) in `oalgocraft-core` (`#1054`); rollout R2 della protezione deadlock `#1008` (`oalgocraft-core` + `Quark-Suite`) e del fix `oalgocraft-client` Vulkan `CubeMap` `#1017`; bump launcher `1.0.26` (`#1067`). |

### Matrice build standalone `port/mods-src/` (JDK `25.0.5.1` + Gradle `9.4.1`)

> Nota: `gradle-wrapper.jar` è ignorato da `*.jar` nel repository; in CI invocare Gradle `9.4.1` di sistema (`gradle :jar :test --no-daemon --console=plain`).

| Modulo (`port/mods-src/*`) | Esito standalone CI | Suite / Test JUnit | JAR prodotto | Note |
|---|---|---:|---|---|
| `oalgocraft-core` | **PASS** | `63` / `280` (`0` fail/skip) | `oalgocraft-core-1.0.0-mc26.4.jar` | API JEI da `maven.blamejared.com` + `downloadAssets` |
| `oalgocraft-client` | **PASS** | `15` / `63` (`0` fail/skip) | `oalgocraft-client-1.0.0-mc26.4.jar` | Solo Maven Central + NeoForged |
| `oalgomind` | **PASS** | `8` / `75` (`0` fail/skip) | `_oalgomind-1.0.0-mc26.4.jar` | `downloadAssets`; wrapper dichiara `8.14.3` ma passa con `9.4.1` |
| `scalablelux` | **PASS** | `1` / `2` (`0` fail/skip) | `ScalableLux-NeoForge-26.4.jar` | Solo Maven Central + NeoForged (nessun `gradlew`) |
| `techoptimizer` | **PASS** | `9` / `45` (`0` fail/skip) | `techoptimizer-1.0.0-mc26.4.jar` | `mavenLocal()` + `mavenCentral()` + `downloadAssets` |
| `create-control` | **PASS** | `5` / `24` (`0` fail/skip) | `create-control-1.0.0-mc26.4.jar` | `/control_create`; compila con stub di Create (`src/createStubs`); teleport Sable-aware; provato su server dedicato e nel pack completo |
| `fastworkbench` | **SKIP (non standalone)** | `0` / `0` | `FastWorkbench-NeoForge-26.4.jar` | Richiede `Placebo-Suite-26.4.jar` esterno via `-PplaceboJar` / `OALGO_PLACEBO_JAR` |

### Stato registro patcher (`port/jar-patches.json` & `port/tools/`)

- Script `port/tools/patch_*.py`: **`772`** (`793` file `.py` totali in `port/tools/`, **`0`** errori `py_compile`).
- `python port/tools/jar_patches.py check`: **`659` script unici registrati (`794` entry)**, **`113` script legacy in `old`**, **`0` script mancanti**, **`0` errori** (`0` warning in `scripts/ci_checks.py`).
- `patch_w6_iaf_bliss_iris_26_4.py` (`IceAndFire-Suite-26.4.jar`), `patch_aether_titlescreen_modsbutton_26_4.py` (`Aether-Suite-26.4.jar`) e `patch_quark_forgotten_worldgen_deadlock_26_4.py` (`Quark-Suite-26.4.jar`) risultano tutti registrati e attivi.


## Bundle Create 6.0.11 + Aeronautics 1.3.3 + Sable 2.0.7 + 43 Addons (Draft, 2026-12-27)

- Aggiunti manifest, catalogo triage (463/463), report compatibilita, report ottimizzazioni Java 25/RenderPearl e guida/template di porting in [port/docs/CREATE_AERONAUTICS_ADDONS_26_4.md](../port/docs/CREATE_AERONAUTICS_ADDONS_26_4.md) e [port/docs/UNIFIED_ADDONS_MANIFEST.md](../port/docs/UNIFIED_ADDONS_MANIFEST.md).
- Nessun .jar committato (archivio esterno CRC-verificato: create-aeronautics-addons-26.4-jars.zip, 102,580,126 B, SHA-256 101dfe37afb926c6cb525467164895a3fb024435829e94594f47e45d0a21cbf8).
- Verifica E2E **58/58 mod**: server dedicato Done 13.8s (EXIT=0), client Vulkan RTX 3070 Ti in-world 23.8s (EXIT=0, MaterialBaker|ModelManager=0, ModelDiscovery=0, missing .ogg=0, addon warnings=0).

## Inv View (oalgocraft-core) + MezzConfig GUI (`0.6.7`) + OalgoMind Interchangeable Schematics (2027-01-01)

- **Inv View (MC 26.4 / NeoForge port in `oalgocraft-core`):** Implementati `/view inv <player>` (alias `/inv`, `/invsee`, `/invview`), `/view echest <player>` (alias `/echest`) e `/view curios <player>` (via `CuriosCompat`) con supporto player online e offline (`<world>/playerdata/<uuid>.dat` via `TagValueInput`/`TagValueOutput` + `ItemStackWithSlot.CODEC` + `EntityEquipment.CODEC` con salvataggio atomico), lock anti-conflitto (`InventoryLockManager`) e test JUnit 5 (`InvViewLogicTest`).
- **MezzConfig GUI (`mezz_config_gui-26.4-neoforge-mc26.4-0.6.7.jar`):** Integrata la build ufficiale MC 26.4 / NeoForge (MIT, `867,310` B, Java 25 classfile `<= 69`) compatibile con `mezz_config-26.4-neoforge-0.7.4.jar` già presente in `JEI-Suite-26.4.jar` (`[0.6.6,0.7)`), registrata in `port/modlist.26.4.lock.json`.
- **OalgoMind (`_oalgomind-1.0.0-mc26.4.jar`):** Supporto materiali intercambiabili in `CompanionSchematicStudio` (`classifyMaterialFamily`, `areMaterialsInterchangeable`, sostituzione automatica con fallback strutturale), fix `companion.teleport` (cancella task attivi prima del teletrasporto con fallback diretto) e `companion.place` (auto-selezione blocco solido e chiusura fluidi adiacenti).

