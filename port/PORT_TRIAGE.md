# Porting Triage — Minecraft 26.4 (`v1.0.26` COMPLETATO)

> **Stato:** **TRIAGE CHIUSO (`v1.0.26`, 2026-12-26)** — tutti i bloccanti sono risolti, tutte le 567 righe del triage originale sono riconciliate e il pack è live su client (`130` JAR baseline `v1.0.22`) e server dedicato (`120` JAR, `20.000 TPS`, `0` `ERROR`/`FATAL`).
>
> Riferimenti: [`documentation/PORT_26_4.md`](../documentation/PORT_26_4.md) · [`documentation/MODLIST_26_4.md`](../documentation/MODLIST_26_4.md) · [`PORT_QUEUE.md`](PORT_QUEUE.md)

## Policy di licenza e distribuzione (rispettata al 100%)

- **Mod open-source (MIT / LGPL / GPL / MPL / Apache / BSD / CC0):** sorgenti portati/patchati con patch tracciate in `port/patches/<slug>/` (`324` cartelle) e patcher bytecode/JSON riproducibili in `port/tools/patch_*.py` (`772` script, `659` unici registrati in `port/jar-patches.json`, `113` `old`, `0` non registrati). Nessun JAR di terze parti è committato su GitHub.
- **Mod ARR / Custom / LAN privata (es. suite `FTB`, `Pufferfish's Skills`, `Almost Unified`, `Macaw's`, `Naturalist`, `Valhelsia Core`, `Immersive Vehicles`):** nessun codice decompilato e nessun JAR di terze parti committato nel repository GitHub pubblico; solo note tecniche e patcher puliti per il pack privato.
- **Mod `MIT-NON-AI` (`tfmg-community-edition`):** non portato, escluso dal pack 26.4.

## Esito finale dei bucket di triage

### 1. Bloccanti del pack — **RISOLTI (`0` aperti)**

| Mod | Diagnosi iniziale (2026-12-14) | Risoluzione `v1.0.22` |
|---|---|---|
| `ftb-library` / `ftb-teams` / `ftb-quests` / `ftb-xmod-compat` | FTB Maven fermo a 26.1.2 (ARR) | **LIVE** in `FTB-Suite-26.4.jar` (portati su MC 26.4 + fix `PermissionProviderCheck` & `ChangeProgressArgument`) |
| `kubejs` + `rhino` + `lootjs` | 913 + 315 file, 429 errori API 26.4 | **LIVE** in `KubeJS-Suite-26.4.jar` (+ deduplica `KubeJSPlugins.load` `#370`) |
| `puffish_skills` + `puffish_attributes` | ARR sul branch 26.3 | **LIVE** in `Puffish-Suite-26.4.jar` |
| `almostunified` + `summoningrituals` | ARR / 1.21.1 | **LIVE** in `AlmostReliable-Suite-26.4.jar` |
| `nourished` + `marieslib` | Bloccato su `MariesLib` (708 file 1.21.1) | **LIVE** in `Nourished-Suite-26.4.jar` (+ `ConcurrentHashMap` fix `N12`/`N18`) |
| `create` (+ `Registrate`, `Flywheel`, `Ponder`, `Catnip`) | 2.016 file + 114 chiamate GL 1.21.1 | **LIVE** in `Create-Suite-26.4.jar` (`46` mod, Vulkan-safe, Ponder 3D + Schematics + virtual `ModelData` `#379`) |
| `farmers-delight` (+ 23 addon) | 1.000+ errori su `ResourceHandler` / `GuiGraphicsExtractor` | **LIVE** in `FarmersDelight-Suite-26.4.jar` (`24` mod + `Registrate` JiJ) |
| `accessories` (+ `owo-lib`) | Richiedeva `neo-loom` + `forgified-fabric-api` | **NON INCLUSO / SOSTITUITO** integralmente da `Curios-Suite-26.4.jar` |

### 2. Rimozioni intenzionali (`14` righe dal triage originale)

| Gruppo | Mod | Motivazione |
|---|---|---|
| **Rendering obsoleto** | `vulkanmodneoforge`, `forgified-fabric-api` | MC 26.4 integra **Vulkan nativo** di Mojang + **Iris Vulkan** (`iris-neoforge-1.12.5+mc26.4.1.jar`). |
| **Sopravvivenza / Bilanciamento** | `tough-as-nails`, `tough-as-mekanism` | Rimossi intenzionalmente da config, quest e `GlitchCore-Suite` (PR `#278`). |
| **Mappe duplicate** | `xaeros-minimap`, `xaeros-world-map`, `xaero-train-map`, `xaeros-minimap-world-map-waystones-compatibility-forge` | Sostituiti da `JourneyMap` + `Antique Atlas` (`AntiqueAtlas-Suite-26.4.jar`). |
| **Filtro temi horror/zombie** | `borninchaos`, `rottencreatures`, `the-hordes`, `zombie-awareness`, `weeping-angels`, `coroutil` | Esclusi durante la curatela del roster 26.4. |

### 3. Sostituzioni architetturali & Esclusioni (`137` righe dal triage originale)

- **Fisica / Aeronavi (`~38` mod `Create Aeronautics` / `Sable`):** fermi a 1.21.1 -> sostituiti da **`Valkyrien Skies 2` + `VS Eureka`** (`VS2-Suite-26.4.jar`) con ottimizzazione Krunch skip su dimensioni senza navi (`#366`).
- **Performance (`modernfix`):** non necessario su MC 26.4 -> sostituito da **`FerriteCore`** (`#329`, `#357`), **`Lithium`**, **`Noisium`**, **`ImmediatelyFast`**, **`Sodium-Suite`** e **`oalgocraft-core`** (`#354`).
- **`enderscape` (`SOLO-FABRIC`):** rimasto solo Fabric con asset ARR -> dimensione End coperta da **`Nullscape`**, **`YUNG's Better End Island`**, **`Medieval Buildings [End Edition]`**, **`MES - Moog's End Structures`**.
- **Addon secondari 1.21.1 di Create / Mekanism / decor / mob:** esclusi dal roster finale v1.0.22; le funzionalità principali sono coperte dalle suite live (`Create-Suite` 46 mod, `AE2-Suite` 30 mod, `Worldgen-Suite` 40 mod, `QoL-Bundle` 30 mod, `FarmersDelight-Suite` 24 mod, `Mekanism-Suite` 19 mod).

### 4. Sintesi numerica finale (`v1.0.22`)

| Voce | Valore |
|---|---:|
| Righe triage originale riconciliate | **567 / 567** (`0` pendenti) |
| Live dal triage originale (`FATTO` + `BUMP`) | **416** (`318` portati/consolidati + `98` bump) |
| Rimossi / Non inclusi dal triage originale | **151** (`14` rimossi + `137` non inclusi/sostituiti) |
| Mod live unici in `v1.0.22` (`MODLIST_26_4.md`) | **`542` `modId`** (`541` client / `507` server) + `kotlinforforge` |
| JAR live (`v5` fused) | **`130` client / `120` server (`131` unici, `79` suite multi-mod)** |
| Patcher idempotenti (`port/tools/patch_*.py`) | **`772`** (`659` unici registrati / `113` `old` / `0` non registrati; `23.996/23.996` `.nbt` validati) |
