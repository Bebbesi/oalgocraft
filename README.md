# OalgoCraft

> [!CAUTION]
> **PRIVATE LAN PACK — NOT PUBLIC, NOT FOR DISTRIBUTION**
>
> **This modpack is NOT public and will NOT be made public.** It is created solely for a private group of friends to play together on LAN. It is **not distributed** and **will not be distributed** anywhere.
>
> **AVVISO — PACK PRIVATO PER LAN, NON PUBBLICO E NON DISTRIBUITO**
>
> *Questo modpack **non è pubblico e non sarà pubblico**: è realizzato esclusivamente per un gruppo privato di amici per giocarci insieme in LAN e **non è né sarà distribuito**.*

OalgoCraft **v1.0.73** is a Minecraft **26.4** (**NeoForge 26.4.0.32-beta**, **Java 25 LTS**, **native Vulkan**) modpack built around sixteen Age chapters, **16 bilingual (EN/IT) GuideME Age books**, an asymmetric **15-minute day / 5-minute night** Overworld cycle, **47 Age-mapped dimensions**, and server-side item access rules. The pack runs live with **159** client JARs (synced via Cloudflare R2) and **142** live server JARs (incl. `create-aeronautics-bundled-26.4-1.3.2.jar`, `sable-neoforge-26.4-2.0.7.jar`, `FastWorkbench-NeoForge-26.4.jar`, `latexcraft-1.0.0.jar`, `nuclearcraftneohaul-26.4.jar`, `celestech-26.4.jar`, `xenoflux`, `create-low-heated`, `create-control`, `fbxskins-1.3.0.jar`, **14 curated MC 26.4 performance mods**, and server-only `gpucraft-2.0.6.jar`) built around **30+ fused suites** (`664` top-level / `757+` total mod IDs; see [MODLIST_26_4.md](documentation/MODLIST_26_4.md)).

## Install the client

1. **Recommended — OalgoCraft Launcher (`OalgoCraft-Setup.exe`):** installs Minecraft **26.4**, **NeoForge 26.4.0.32-beta**, **Java 25 LTS**, all **159** client JARs (synced automatically from Cloudflare R2; `Iris` present, `Radiante` absent), pack configs, `OalgoCraft-UI`, Motschen's Better Leaves 9.6, and the `OalgoCraft-Bliss-Vulkan` shader pack. Supports **Main** and **Development** release channels, **Potato Mode** (low-VRAM/low-end profile), tuned G1GC flags (`-XX:InitiatingHeapOccupancyPercent=65`, `-XX:MaxHeapFreeRatio=60`, `-XX:AOTMode=off`; `-XX:+UseCompactObjectHeaders` omitted on G1GC and enabled only for ZGC/Shenandoah), and a memory slider (**8 GB** default for multiplayer, **10 GB** recommended for singleplayer).
2. **Offline / third-party launchers (Prism, MultiMC, official launcher):** install Java 25 LTS, Minecraft **26.4**, and **NeoForge 26.4.0.32-beta** in a fresh instance, extract `modpack.zip` (configs, `defaultconfigs/`, `kubejs/`, quests, 16 GuideME books, `resourcepacks/`, `shaderpacks/`) together with the matching `v1.0.73` client JARs into the instance's game directory, add `-XX:AOTMode=off`, and allocate **8 GB** RAM (**10 GB** for singleplayer, with at least 2 GB of extra system RAM). See [INSTALL.md](documentation/INSTALL.md).
3. **Shaders:** `OalgoCraft-Bliss-Vulkan` (including custom `world0_Latex_Dimension/` twilight shaders and Studio LabPBR 1.3 calibration) ships pre-configured in `config/iris.properties` and is **OFF by default** for fast startup and 6 GB VRAM compatibility. Toggle shaders in-game with **`F8`** (or Video Settings → Shader Packs); Pufferfish's Skills keeps **`K`**.

For a dedicated server, run the **OalgoCraft Server UI** (**`OalgoCraft.Server.exe`** WebView2 app, `Start OalgoCraft Server.bat`, or `./start-server.sh` on Linux/headless): it installs NeoForge, pairs with **GPUCraft `v2.0.6`** (server-only CUDA worldgen acceleration & live TPS/MSPT telemetry) and **Krypton Reno `RecastXZ 3`** native Windows x86_64 compression, manages the **142** live server JARs (all 18 client-only JAR prefixes stripped automatically), and provides a 1:1 mirrored **Web Server Panel** (LAN & Tailscale access with password/read-only mode), Watchdog, RCON controls, Spark profiler, and live Mod Search. See [SERVER.md](documentation/SERVER.md).

## OalgoCraft Launcher

Run **`OalgoCraft-Setup.exe`** (or [Start OalgoCraft Launcher.bat](<Start OalgoCraft Launcher.bat>) from a local checkout) to open the Windows launcher. It manages the `_client` installation, syncs updates from GitHub Releases and Cloudflare R2, supports Microsoft and offline sign-in, and verifies or restores local pack files. See [launcher/README.md](launcher/README.md) for requirements and behavior.

## The Ages

The player begins in Age 1, Primitive. Each Age has an FTB Quests chapter with mandatory and optional quests. The final quest depends on all mandatory quests for that chapter; completing it advances the player's server-side Age. FTB team progress advances online teammates, and the login check reconciles players who were offline when their team finished. Age 16's chapter unlocks the Singularity encounter, which requires the catalyst, all sixteen relics, and the Age 16 arena.

The 16 Age chapters (**672** main quests in `quests/content/`), **16 bilingual (EN/IT) chaptered GuideME Age books** (`age_01`–`age_16`, granted by each Age's starting quest), and the **Codex** (collapsible chapter groups) guide progression from Primitive survival to endgame technology. See [Quest authoring](documentation/QUESTS.md). Ages 1–4 end with mandatory combat trials (100 Zombies, 100 Skeletons, 30 Drowned, 10 Endermen), Ages 5–15 end with mandatory boss quests (Frostmaw, Wither, Wilden Chimera, Ferrous Wroughtnaut, Forgotten Guardian, Ender Dragon, Warden, Starlight Golem, Unbound Afrit, Chaos Guardian, Ignis — plus optional The Harbinger in Age 15), and Age 16 includes the optional "The Singularity" fight (a 4,000 HP Ender Guardian) summoned by the catalyst. Six custom dimensions (`oalgocraft:age07`, `age09`, `age13`, `age14`, `age15`, and `age16`) pair with **41** modded/vanilla dimensions (including `latexcraft:latex_dimension` and `nuclearcraftneohaul:nuclear_wasteland` — **47 mapped dimensions** total) across the 16 Ages; see [DIMENSIONS.md](documentation/DIMENSIONS.md).

## Progression, worldgen, and visual systems

- `config/oalgocraft/ages.json` is the central progression map (**16 Ages**, **1,446** exact item rules, **394** patterns, **150** tags, **567** namespaces, **47** mapped dimensions, and **10** structures). Unmapped items fall back to Age 16.
- **Asymmetric day/night cycle (`config/oalgocraft/day_night_cycle.json`):** `oalgocraft-core` keeps the 24,000-tick Overworld period while running daytime at `2/3x` (**15 real minutes**) and nighttime at `2.0x` (**5 real minutes**) — a 20-minute cycle (`DayNightCycleConfig` / `DayNightCycleController`, PR `#1054`).
- **Utility commands & HUD:** `/back`, `/unstuck`, `/control_create`, `/latexdim`, and the **NameTag 6-Theme HUD** alongside **JourneyMap** (`M` fullscreen map, `Alt+N` waypoint), **Antique Atlas**, **Nourished**, Gravestone, ComputerCraft (Age 11), and Nyf's Spiders.
- The core mod stores player Age in the server scoreboard objective `oalgo_age`, syncs it to the client, gates pickup/use/attack/block breaking/dimension travel, checks crafting output, blocks direct container clicks on locked stacks, ejects locked inventory stacks, masks names and tooltips, and hides future-age items in JEI.
- KubeJS adds 224 tools, weapons, and armor pieces, material items, Age relics, attunements, a guide, the final catalyst with original pixel art textures, Create unbreakable/bedrock drill tags, and the **16 bilingual GuideME Age books** (`kubejs/assets/oalgocraft/guides/`).
- **Worldgen & Visuals:** **Terratonic + Biomes O' Plenty** Overworld worldgen, **LatexCraft** 10-biome custom dimension (240 structures, 10 bosses, vaulted caves, LabPBR 1.3), **Distant Horizons 3.4.1 + SeedGen 0.9.1** Vulkan LODs, **OalgoCraft-UI** and **Motschen's Better Leaves 9.6** (bundled and enabled by default), **39 unified multi-tab Creative mod families** with left sub-tabs, unified **`fbxskins-1.3.0.jar`**, and optional `OalgoCraft-Bliss-Vulkan` shaders (`F8`).
- **Classes:** Six classes (Warrior, Ranger, Mage, Rogue, Cleric, Artisan) with skill trees from Pufferfish's Skills (`K`); every finished Age grants 2 class points. See [CLASSES.md](documentation/CLASSES.md).
- **Client branding & performance:** `oalgocraft-client` renders the OalgoCraft title screen, plays the startup `PEGI18` Ogg audio once per launch, preloads the `CubeMap` texture before opening the Vulkan `RenderPass` (`#1017`), releases its `38.26 MB` of title textures once leaving the menu, and ships **Potato Mode** plus **14 curated MC 26.4 performance mods** (`ModernFix-mVUS`, `Does It Tick?`, `Gnetum`, `Cerulean`, `Ixeris`, `RRLS`, `Fast Item Frames`, `Fast Paintings`, `RSLS`, `Sodium Leaf Culling`, `Async Logger`, `Put a Plug In It`, `Neruina`, and `Krypton Reno`).

## Documentation and maintaining the pack

- [PORT_26_4.md](documentation/PORT_26_4.md): Minecraft 26.4 / NeoForge 26.4.0.32-beta port status and suite architecture.
- [PROGRESS.md](documentation/PROGRESS.md): Current **v1.0.73** build status, completed milestones, and remaining open items.
- [PERFORMANCE.md](documentation/PERFORMANCE.md): JVM tuning, GC flags, VRAM/atlas budgets, **v1.0.73** 14-mod performance bundle, and verified A/B benchmarks.
- [SERVER.md](documentation/SERVER.md): Dedicated server setup, WebView2 `OalgoCraft.Server.exe` + mirrored Web UI, GPUCraft `v2.0.6`, `RecastXZ 3`, RCON, Watchdog, and Linux startup.
- [INSTALL.md](documentation/INSTALL.md): Detailed client installation, JVM arguments, shader toggle, Potato Mode, and keybinds.
- [DIMENSIONS.md](documentation/DIMENSIONS.md): All **47** Age-mapped dimensions and the 6 custom `oalgocraft` realms.
- [CHANGELOG.md](documentation/CHANGELOG.md): Full release and engineering history through **v1.0.73**.
- [MODLIST_26_4.md](documentation/MODLIST_26_4.md): MC 26.4 fused suite & `modId` catalog (**v1.0.73** delta + v1.0.22 snapshot).
- Authoring references: [ADDING_ITEMS.md](documentation/ADDING_ITEMS.md), [QUESTS.md](documentation/QUESTS.md), [CLASSES.md](documentation/CLASSES.md), [GEAR.md](documentation/GEAR.md), [UNIFICATION.md](documentation/UNIFICATION.md), [ITEM_RESTRICTIONS.md](documentation/ITEM_RESTRICTIONS.md), [JAR_PATCHES.md](documentation/JAR_PATCHES.md), and [BRIDGE_RECIPES.md](documentation/BRIDGE_RECIPES.md).
- Static & CI validators: run `python scripts/ci_checks.py`, `python scripts/ci_coverage.py`, `python scripts/validate_ages.py`, `python scripts/check_gear.py`, `python scripts/check_quest_content.py`, `python scripts/check_age_books.py`, `python scripts/check_dimensions.py`, and `python scripts/agents.py validate`.
- Build the active MC 26.4 / Java 25 modules (`10` modules in `port/mods-src/`, incl. `oalgocraft-core`, `oalgocraft-client`, `latexcraft`, `create-control`, `create-low-heated`, `fastworkbench`; `modsrc/` keeps legacy 1.21.1 sources). `python scripts/package.py` assembles a fresh install archive without modifying source mod folders.

## Testing status and limits

### v1.0.73 Verification (2026-12-30)

- **GitHub Actions CI (`main @ 44ad3fda9`):** All required checks **GREEN** (`ci_checks.py`: `0` problems, `test_testing_scripts.py`: `28/28 OK`, `996` active JAR patches registered in `port/jar-patches.json`).
- **Live Dedicated Server (`142/142` JARs, `0` client-only, ZGC, Java 25 LTS):** Boots cleanly (`Done (8.700s)!`), `Compression will use RecastXZ 3 (Windows x86_64)`, **`20.0 TPS`**, **`FATAL=0` · `ERROR=0` · `MIXIN=0`**, with Create bedrock-drill protection (`v1.0.72` parity) active.
- **Client A/B Benchmark (RTX 5090, `141` vs `159` JARs, identical world template):**
  - Boot → Menu: `73.04s` → **`65.11s`** (**-10.9%**) · World Load: `52.93s` → **`41.01s`** (**-22.5%**)
  - Normal (Shaders OFF): `158.8` → **`307.8` FPS (+93.8%)**, MSPT `16.32` → **`13.13 ms` (-19.5%)**
  - Bliss Vulkan (`F8` ON): `77.2` → **`114.2` FPS (+47.9%)**, MSPT `13.38` → **`8.42 ms` (-37.1%)**
  - `/latexdim` Bliss + Better-Leaves: `52.6` → **`57.2` FPS (+8.7%)**, Heap **`-312 MiB`** (`-691 MiB` post-`F8` reload), `0` crashes, `0` Vulkan/GL errors, `10/10` visual HUD/foliage screenshots verified clean.

### v1.0.22 Baseline Verification (2026-12-23 — 4-Rig NVIDIA NOCA QA & Live Dedicated Server)

Verified across four client rigs (RTX 5090 desktop, RTX 5080 desktop, RTX 3070 8 GB desktop, and GTX 1060 6 GB laptop) connected to the LAN dedicated server:

- **Dedicated server:** Boots cleanly (`Done 9.876s`) with **120** fused server JARs and **36** loaded dimensions, holding **20.000 TPS** (`1.886 ms/t` Overworld tick time).
- **Client & 30-Suite JAR Fusion:** **130** fused client JARs (**539** mod IDs across **30** fused suites) boot cleanly on Java 25 LTS + NeoForge `26.4.0.32-beta` Vulkan with shaders OFF by default (`OalgoCraft-Bliss-Vulkan` toggleable via `F8`).
- **Deep Java, GC & VRAM Optimization (Wave 2, `#354`–`#382`):**
  - `oalgocraft-core` 6 mixins (BakedQuad/model dedup, Lazy/Soft DFU, `BlockStateBase$Cache` dedup, `Identifier`/`Climate.Parameter`/`AttributeSupplier` interning, `ClassInfo.cache` cleanup, auto-stream OGG `>=256 KiB`).
  - VS2 `OalgoCompactBlockStateMap` + `OalgoKrunchIdleSkip` (`-97%` allocation churn on ship-free dimensions) and lazy loading for GeckoLib, AzureLib, and TaCZ.
  - Atlas & VRAM capping: `blocks.png` `8192x8192x2` (mip=2), `items` `4096x4096`, `particles` `4096x1024`, `gui` `2048x2048`, zero mip=0 stitcher padding, `-340 MiB` non-atlas VRAM, and `TitleScreenMixin` releasing `38.26 MB` of title textures.
  - FerriteCore post-bake `ModelBakery` pruning, Moonlight/Balm/Ars Nouveau/JEI/Fusion/DH/SeedGen startup optimizations, tuned G1GC (`-XX:+UseCompactObjectHeaders -XX:AOTMode=off`), and Creative tab 4x rebuild elimination (`#375`).
- **Zero-Warn Blitz & Bug Sweeps (`#341`–`#389`):** Eliminated `BlockEntity.getUpdateTag` and `ItemAccess.forStack` empty-stack crashes, IE worldgen deadlock (`#341`), 5 mods leaking old `ClientLevel` instances (`#345`), stopped integrated server retention (`#347`), Compact Machines double-blur CTD & exit-teleport (`#339`), Macabre Blood Moon overworld bleed (`#286`), 23 drifted `config/*.toml` schemas (`#384`), and startup/runtime log warning storms across Blueprint/legacy NBT, DH/SeedGen, Create/Quark/Draconic/GlitchCore, Supplementaries/Hexerei, AE2/Macabre/Sophisticated, and JEI.

### Historical Progression & Gameplay Verification (2026-12-12 Passes 1–5)

End-to-end progression and rule tests run against dedicated server + client + singleplayer:

- **Item, crafting, Curios, and automation locks:** Locked items given early are ejected onto the ground with `Age: -32768` (never despawn) and masked as `???` in containers and crafting outputs; Curios slots eject locked items; JEI dynamically hides future-Age items; Crafter/Deployer/dispenser interactions respect player pickup and armor ejection rules.
- **16-Age progression, FTB party sync & final ritual (`scripts/progression_test.py`, `scripts/team_test.py`):** Completing all chapters in dependency order raises `oalgo_age` once per chapter from 1 to 16, grants 2 class points per Age, reconciles offline teammates on login, and unlocks the Age 16 Singularity ritual (4,000 HP Ender Guardian dropping a non-despawning Singularity Core).
- **Dimensions, bosses & spawn gate (`scripts/feature_test.py`):** Dimension travel gating (Nether at Age 6, all custom dimensions at Age 16, attunement sigils), natural hostile spawn gating by Age, force-loaded chunk ticking with server empty, and `/locate` verification of boss structures.
- **Keybinds & resource unification:** Curated Default Options keybindings (`scripts/keybinds.py check`) resolve in-world key collisions; Almost Unified consolidates **96** material tags (**181** items folded into lowest-Age targets; `scripts/gen_unify.py --check`).

### Known behaviour and not yet tested

- **First-join JEI index:** Joining a server or loading a world builds the JEI index asynchronously; startup is much faster in `v1.0.22` (`#367`/`#377`/`#380`), though brief client stutter on first join is still normal.
- **Admin quest completion:** Quests completed via FTB Quests' admin command `change_progress` apply the Age increase on next login; normal gameplay completion updates immediately.
- **Summoned mobs vs natural spawn gate:** The Age spawn gate applies to natural spawns. Mobs explicitly spawned by mod events/spawners/structures (such as Born in Chaos maggots from dying zombies or baby spiders; toggleable via gamerules `maggotsAppearance` and `babySpiderSpawn`) are not blocked.
- **Not yet exhaustively playtested in survival:** A full unassisted survival playthrough through all 16 Ages, late-game boss balance tuning, claiming every quest reward from the book, full AE2/RS autocrafting and Chemica/Power Grid/TFMG production lines, individual class skills in live combat, voice casting with a microphone, and a full Italian-locale playthrough.
