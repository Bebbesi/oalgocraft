# Installing and launching OalgoCraft

## Requirements

- Minecraft Java Edition **26.4**, **NeoForge 26.4.0.32-beta**, and **Java 25 LTS** (required by Minecraft 26.4). Current live release: **`v1.0.73`** ([PORT_26_4.md](PORT_26_4.md)).
- **JVM flags:** Always pass `-XX:AOTMode=off` alongside the tuned G1GC settings ([PERFORMANCE.md](PERFORMANCE.md)). Do **not** add `-XX:+UseCompactObjectHeaders` with G1GC (it is intentionally omitted on G1 to avoid a Temurin `25.0.5.1+2-LTS` concurrent-mark `nKlass` segfault; the launcher enables it only for ZGC/Shenandoah). The OalgoCraft Launcher applies all recommended JVM flags automatically.
- **Memory:** **8 GB** (`-Xmx8G`) to join a multiplayer server, **10 GB** (`-Xmx10G`) for singleplayer (integrated server runs in the same process). The PC needs at least 2 GB of extra system RAM beyond the heap (10 GB total for `-Xmx8G`, 12 GB total for `-Xmx10G`).
- **Disk space:** ~3.5 GB free for the client instance, fused mod suites, shader/resource packs, and Distant Horizons LOD cache.

## Client: OalgoCraft Launcher (recommended)

1. Download and run **`OalgoCraft-Setup.exe`** (from the private GitHub latest release, currently **`v1.0.73`**).
2. Sign in with your Microsoft account (or offline account when configured for LAN), choose your install folder, select your update channel (**Main** or **Development**), and optionally toggle **Potato Mode** for low-VRAM/low-end PCs.
3. Click **Play**: on first run the launcher installs Minecraft **26.4**, **NeoForge 26.4.0.32-beta**, **Java 25 LTS**, all **159** client JARs (including the `v1.0.73` 14-mod performance bundle; `Iris` present, `Radiante` absent) from Cloudflare R2, plus `config/`, `kubejs/` (including the 16 bilingual GuideME Age books), `OalgoCraft-UI`, Motschen's Better Leaves 9.6, and `OalgoCraft-Bliss-Vulkan` shaders.
4. Memory defaults to **8 GB** on the launcher's slider (up to system RAM minus 2 GB); raise it to **10 GB** if playing singleplayer.

See [../launcher/README.md](../launcher/README.md) for launcher troubleshooting, cache cleanup, and self-update details.

## Client: Prism Launcher / MultiMC (manual / offline)

1. *Add Instance* → Minecraft **26.4** → loader **NeoForge 26.4.0.32-beta**.
2. *Edit* → *Settings* → *Java*: set Maximum memory to `8192` MB (`10240` MB for singleplayer), select a **Java 25 LTS** installation, and add `-XX:AOTMode=off` (plus the G1GC flags from [PERFORMANCE.md](PERFORMANCE.md)) to the JVM arguments.
3. *Open folder*. Extract **`modpack.zip`** from the latest GitHub Release (`v1.0.73`) into the instance's `minecraft/` (`.minecraft/`) directory so that `config/`, `defaultconfigs/`, `kubejs/`, `resourcepacks/`, and `shaderpacks/` sit directly inside it, and copy the matching **159** client JARs into `mods/` (`modpack.zip` contains no JARs).
4. Start the instance.

## Client: official Minecraft launcher (manual / offline)

1. Run the NeoForge `26.4.0.32-beta` installer (https://neoforged.net) → *Install client*.
2. Create an *Installation* using version `neoforge-26.4.0.32-beta`, pick a dedicated *Game directory* (for example `%APPDATA%\.minecraft-oalgocraft`), point *Java executable* at **Java 25 LTS**, and set `-Xmx8G -XX:AOTMode=off` (`-Xmx10G` for singleplayer) under *More options* → *JVM arguments*.
3. Extract **`modpack.zip`** into that game directory, copy the matching client JARs into `mods/`, and start.

## Shaders (`OalgoCraft-Bliss-Vulkan`)

- Shaders ship **OFF by default** (`config/iris.properties`: `enableShaders=false`, `shaderPack=OalgoCraft-Bliss-Vulkan`) for fast startup and smooth performance on 6 GB VRAM GPUs.
- Press **`F8`** in-game (or open *Options → Video Settings → Shader Packs*) to toggle `OalgoCraft-Bliss-Vulkan` on or off at any time (`K` is reserved for Pufferfish's Skills).

## What to expect on the first launch

- On the title screen you will hear the OalgoCraft startup sound (`PEGI18`) once per launch, with the custom OalgoCraft logo, animated background, and menu layout. Once you leave the title screen, its `38.26 MB` of textures are automatically released from VRAM.
- In a world: open the **FTB Quests** book (top-left inventory button or item) and begin the *Primitive Age* chapter (plus the optional *Codex*). Each Age's starting quest grants its **bilingual (EN/IT) GuideME Age book** (`age_01`–`age_16`).
- **Day/night cycle:** The Overworld runs an asymmetric **15-minute day / 5-minute night** cycle (`config/oalgocraft/day_night_cycle.json`).
- **Maps:** **JourneyMap** provides the minimap and fullscreen map (`M` opens the fullscreen map, `Alt+N` creates a waypoint), alongside **Antique Atlas** for early exploration.
- **Nutrition:** Open the **Nourished** Diet screen with **`J`** (or Command Center with **`Alt+J`**) to track Dairy, Fruit, Grain, Protein, and Vegetable balance.
- **Visuals & LODs:** **`OalgoCraft-UI`** and **Motschen's Better Leaves 9.6** are enabled by default, Overworld generation uses **Terratonic + Biomes O' Plenty**, and **Distant Horizons 3.4.1 + SeedGen 0.9.1** stream Vulkan LOD terrain.
- On the first join to a server or world load, JEI finishes indexing recipes asynchronously; brief stutter during the first seconds is normal.

## Keybinds

The mods register about 750 keys, many of them on the same letters, so the pack ships its own layout. A key that always works has no second everyday action. Keys that need a certain item, gun or vehicle may share one: every gun mod reloads on `R`. You can change everything in **Options → Controls → Key Binds**.

| Always active | Key |
|---|---|
| World map / new waypoint / waypoint list | `M` / `Alt+N` / `Alt+M` |
| Minimap on or off | `F10` |
| Backpack | `B` |
| Skills | `K` |
| Diet screen / Command Center | `J` / `Alt+J` |
| Curios | `Alt+U` |
| Zoom (hold, scroll to adjust) | `Z` |
| Cast the selected Iron's Spellbooks spell / spell wheel | `X` / `Alt+R` |
| Vein mining (FTB Ultimine, hold) | `` ` `` |
| Talk (hold) / voice chat menu / mute microphone | `Caps Lock` / `V` / `F9` |
| Voice Spells: speak a spell (hold) | `Alt+V` |
| Parties and claims | `'` |
| Shaders on or off | `F8` |
| Avatars | `F6` |

| With the right item, gun or vehicle | Key |
|---|---|
| Menu of what you hold (Building Gadgets, Ars Nouveau spells, Goety focuses, Draconic tools) | `G` |
| Guns: reload / fire mode / scope or ammo | `R` / `,` / `.` |
| Guns: attachments / unload / melee / interact | `I` / `U` / `H` / `O` |
| Ars Nouveau spell book | `O` |
| Quiver (hold) | `H` |
| Mekanism item mode / Module Tweaker | `N` / `\` |
| Mekanism HUD | `Alt+H` |
| Dragon: breath / strike / down | `R` / `C` / `Ctrl` |
| Iron Jetpacks: engine / throttle | `Alt+E` / `Alt+,` `Alt+.` |
| Immersive Engineering magnet / Simple Magnets | `Alt+S` / `Alt+I` |
| Quark: variant selector / lock rotation / change hotbar | `Alt+T` / `Alt+K` / `Alt+Z` |
| Effortless Building: menu / undo / redo | `Right Ctrl` / `Alt+[` / `Alt+]` |

Keys that are rarely needed, or that a button or right click also does, are unbound.

**If you changed any key, updates never touch your keys.** The launcher moves you to a new layout only when all your keys are still exactly as a release of the pack shipped them. To switch anyway, use **Reset Keys** in the same screen.

The layout is in `scripts/keybinds.py`, whose first lines explain how to change it. `python scripts/keybinds.py apply <path to options.txt>` does the launcher's move by hand, with the same protection.

## Multiplayer

Players connect to the dedicated server using the same client build (`v1.0.39`). Age rules, progression, and item restrictions are synced automatically from the server. For dedicated server setup (`OalgoCraft.Server.exe` UI, **124** live server JARs, GPUCraft `v2.0.6`, Linux headless script), see [SERVER.md](SERVER.md).

## Updating

- **OalgoCraft Launcher:** Updates automatically from GitHub Releases and Cloudflare R2 before launch while keeping `saves/` and `options.txt`.
- **Manual / offline installs:** Replace `kubejs/`, `config/`, and `resourcepacks/` from the new `modpack.zip` (and sync any updated JARs in `mods/`), keeping `saves/` and `options.txt`. Check [CHANGELOG.md](CHANGELOG.md) for progression or config changes.
