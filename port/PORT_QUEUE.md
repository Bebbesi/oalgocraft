# Coda di porting MC 26.4 — COMPLETATA (`v1.0.26` LIVE)

> **Stato:** **CODA VUOTA — `0` mod pendenti, `0` bloccanti aperti** (`v1.0.26`, 2026-12-26).
>
> Riferimenti autorevoli:
> - Riepilogo completo, 567 righe riconciliate e cronologia Waves 1–32 / Zero-Warn Blitz: [`documentation/PORT_26_4.md`](../documentation/PORT_26_4.md)
> - Catalogo live MC 26.4 (`130` JAR client / `120` JAR server, `542` `modId` live unici): [`documentation/MODLIST_26_4.md`](../documentation/MODLIST_26_4.md)
> - Analisi licenze e triage finale: [`PORT_TRIAGE.md`](PORT_TRIAGE.md)

## Riepilogo finale della coda

| Metrica | Stato iniziale (2026-12-14) | Stato finale (`v1.0.22`, 2026-12-23) |
|---|---:|---:|
| Righe totali nel triage originale | 567 | **567 riconciliate (`0` pendenti)** |
| Mod portati / consolidati (`FATTO — LIVE`) | 0 | **318** |
| Mod `BUMP` ufficiali 26.4 (`BUMP 26.4 — LIVE`) | 104 | **98** |
| Rimossi intenzionalmente (`RIMOSSO`) | 2 | **14** (`VulkanMod`, `Forgified Fabric API`, `Tough As Nails`, suite `Xaero`, filtro horror) |
| Esclusi o sostituiti (`NON INCLUSO / SOSTITUITO`) | 0 | **137** (es. `Create Aeronautics`/`Sable` -> `VS2-Suite`, `ModernFix` -> `FerriteCore`+`oalgocraft-core`, `Accessories` -> `Curios-Suite`) |
| Nuovi `[[mods]]` aggiunti su MC 26.4 | 0 | **+128** (`SeedGen`, `Iris Vulkan`, `VS2`, `GPUCraft`, ecc.) |
| **Totale `modId` live nel pack `v1.0.22`** | — | **`542` `modId` unici** (`541` client / `507` server) + `kotlinforforge` |
| **JAR in produzione (`v5` fused)** | — | **`130` client / `120` server (`131` unici, `79` suite multi-mod)** |

## Esito per tier di priorità

### Tier 0 — Piattaforma & Contenuti propri (`4/4` COMPLETATI)
- **Piattaforma:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25.0.5.1 LTS`, Vulkan nativo + Iris Vulkan (shader OFF default).
- **`oalgocraft-core-1.0.0-mc26.4.jar`:** **LIVE** (`57/57` unit test JUnit PASS, 16 Età, `TemptRangeAttributeCompat`, 6 mixin RAM/boot `#354`, release server stop `#347`).
- **`oalgocraft-client-1.0.0-mc26.4.jar`:** **LIVE** (Vulkan nativo, 36+ famiglie Creative tabs unificate, cap mip=2 `blocks` atlas ~1.1 GiB VRAM `#373`).
- **`kubejs/`, `config/`, `defaultconfigs/`, `resourcepacks/`:** **LIVE** (23 TOML config sincronizzati `#384`, FTB Quests overhaul EN/IT `#249`, `Better-Leaves` `#331`/`#338`).
- **`gpucraft-2.0.5.jar`:** **LIVE (server-only)** (CUDA server-side worldgen acceleration).

### Tier 1 — Bloccanti del pack (`12/12` LIVE, `1` sostituito)
| Mod | Esito finale | Suite live `v1.0.22` |
|---|---|---|
| `ftb-library`, `ftb-teams`, `ftb-quests`, `ftb-xmod-compat` | **FATTO — LIVE** | `FTB-Suite-26.4.jar` |
| `kubejs`, `rhino`, `lootjs` | **FATTO — LIVE** | `KubeJS-Suite-26.4.jar` |
| `architectury-api` | **BUMP 26.4 — LIVE** | `SharedLibs-Suite-26.4.jar` |
| `curios` | **BUMP 26.4 — LIVE** | `Curios-Suite-26.4.jar` |
| `jei` (+ `jeed`, `jeresources`, `justenoughbreeding`, `justenoughprofessions`, JiJ `mezz_config`) | **LIVE** | `JEI-Suite-26.4.jar` |
| `puffish_skills`, `puffish_attributes` | **FATTO — LIVE** | `Puffish-Suite-26.4.jar` |
| `almostunified` | **FATTO — LIVE** | `AlmostReliable-Suite-26.4.jar` |
| `nourished`, `marieslib` | **FATTO — LIVE** | `Nourished-Suite-26.4.jar` |
| `accessories` (+ `mousetweaks-x-accessories-fix`, `owo-lib`) | **NON INCLUSO / SOSTITUITO** | Sostituito da `Curios-Suite-26.4.jar` |

### Tier 2 — Ecosistemi Tech, Magia & Worldgen (COMPLETATI)
- **Create (`Create-Suite-26.4.jar`, `46` mod + `Registrate` JiJ):** `create`, `flywheel`, `ponder`, `catnip`, `railways`, `copycats`, `createaddition`, `createdieselgenerators`, `create_new_age`, `createoreexcavation`, `garnished`, `dndesires`, `numismatics`, `create_hypertube`, `createnuclear`, `createrailwaysnavigator`, `ritchiesprojectilelib`, ecc.
- **AE2 (`AE2-Suite-26.4.jar`, `30` mod):** `ae2`, `ae2wtlib`, `extendedae`, `megacells`, `appflux`, `appmek`, `arseng`, `advanced_ae`, `merequester`, `ae2netanalyser`, `guideme`, ecc.
- **Mekanism (`Mekanism-Suite-26.4.jar`, `19` mod):** `mekanism` (+ Additions/Generators/Tools), `mekanism_extras`, `mekanism_unleashed`, `mekanisticrouters`, `moremekanismprocessing`, `mekanismcurios`, `mekaweapons`, `shatterlib`, ecc.
- **Immersive Engineering (`ImmersiveEngineering-Suite-26.4.jar`, `15` mod)**, **Farmers Delight (`FarmersDelight-Suite-26.4.jar`, `24` mod)**, **Worldgen (`Worldgen-Suite-26.4.jar`, `40` mod)**, **YUNG's (`Yungs-Suite-26.4.jar`, `12` mod)**, **Macaw's (`Macaws-Suite-26.4.jar`, `11` mod)**, **EnderIO**, **Refined Storage**, **Titanium / Industrial Foregoing / Functional Storage**, **McJty / RFTools / XNet**, **Mystical Agriculture**, **Draconic Evolution**, **Oritech**, **Flux Networks**, **Super Factory Manager**, **CC:Tweaked**, **Ars Nouveau**, **Iron's Spellbooks**, **Occultism**, **Malum**, **Forbidden & Arcanus**, **Goety**, **Aether**, **Twilight Forest**, **Undergarden**, **Bumblezone**, **Alex's Mobs / Caves**, **Ice & Fire**, **Cataclysm**, **VS2 + VS Eureka**, **TaCZ** & **Point Blank**: **tutti LIVE**.

### Tier 3 — Ottimizzazioni, Suite Fusion v5 & Zero-Warn Blitz (COMPLETATI)
- **Wave 1 Zero-Bug Sweep (`#341`–`#368`):** `ItemAccess.forStack` (`0` siti non protetti), `BlockEntity.getUpdateTag` (`19` JAR), `Screen` double-blur CTD, `IE` loot deadlock, `5` client-level leak, `Server` stop release.
- **Wave 2 Deep Java Optimizations (`#328`–`#375`):** `-1.1 GiB` VRAM atlanti (`mip=2`), `-1.0+ GB` RAM (`FerriteCore` + `VS2` + `TaCZ`/`GeckoLib`/`AzureLib` + `oalgocraft-core`), eliminazione Krunch JNI storm su dimensioni senza navi (`#366`), eliminazione 4x Creative tab rebuild (`#375`).
- **v5 30-Suite Fusion (`#369`–`#379`):** `207 -> 130` JAR client, `202 -> 120` JAR server (`11` client-only JAR rimossi dal server).
- **Zero-Warn Blitz (`#380`–`#389`):** `23` TOML config sincronizzati, `23.996/23.996` `.nbt` strutturali verificati (`FAIL=0`), `0` `ERROR`/`FATAL` sul server live (`20.000 TPS`, `1.886 ms/t`, `Done 9.876s`, `RSS 7.62 GB`) e 4-rig client QA verde.
- **Post-lancio `v1.0.23`–`v1.0.26`:** DH `3.4.1`/SeedGen `0.9.1`/Bliss-Vulkan (`#963`), deadlock guard `ServerLevel.getCurrentDifficultyAt` (`#1008`), 16 libri GuideME EN/IT (`#1011`, `#1035`), preload Vulkan `CubeMap` (`#1017`), ciclo giorno/notte 15m/5m (`#1054`), **`772`** `patch_*.py` (`659` unici registrati / `113` `old` / `0` warning CI).
