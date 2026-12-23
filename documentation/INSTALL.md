# Installing and launching OalgoCraft

## Requirements

- Minecraft Java Edition **26.4**, **NeoForge 26.4.0.32-beta**, and **Java 25 LTS** (required by Minecraft 26.4). The port is complete and live in **v1.0.22** ([PORT_26_4.md](PORT_26_4.md)).
- **JVM flags:** Use `-XX:+UseCompactObjectHeaders` (saves ~0.5 GB heap on Java 25) and `-XX:AOTMode=off` alongside the tuned G1GC settings ([PERFORMANCE.md](PERFORMANCE.md)). The OalgoCraft Launcher applies all recommended JVM flags automatically; in third-party launchers, add at least `-XX:+UseCompactObjectHeaders -XX:AOTMode=off` manually.
- **Memory:** **8 GB** (`-Xmx8G`) to join a multiplayer server, **10 GB** (`-Xmx10G`) for singleplayer (integrated server runs in the same process). The PC needs at least 2 GB of extra system RAM beyond the heap (10 GB total for `-Xmx8G`, 12 GB total for `-Xmx10G`).
- **Disk space:** ~3 GB free for the client instance, fused mod suites, shader/resource packs, and Distant Horizons LOD cache.

## Client: OalgoCraft Launcher (recommended)

1. Download and run **`OalgoCraft-Setup.exe`** (from the private GitHub release).
2. Sign in with your Microsoft account (or offline account when configured for LAN) and choose your install folder.
3. Click **Play**: on first run the launcher installs Minecraft **26.4**, **NeoForge 26.4.0.32-beta**, **Java 25 LTS**, all **130** fused client JARs (**539** mod IDs across **30** fused suites) from Cloudflare R2, plus `config/`, `kubejs/`, Motschen's Better Leaves 9.6, and `OalgoCraft-Bliss-Vulkan` shaders.
4. Memory defaults to **8 GB** on the launcher's slider (up to system RAM minus 2 GB); raise it to **10 GB** if playing singleplayer.

See [../launcher/README.md](../launcher/README.md) for launcher troubleshooting, cache cleanup, and self-update details.

## Client: Prism Launcher / MultiMC (offline archive)

1. *Add Instance* → Minecraft **26.4** → loader **NeoForge 26.4.0.32-beta**.
2. *Edit* → *Settings* → *Java*: set Maximum memory to `8192` MB (`10240` MB for singleplayer), select a **Java 25 LTS** installation, and add `-XX:+UseCompactObjectHeaders -XX:AOTMode=off` to the JVM arguments.
3. *Open folder*. Extract **`OalgoCraft-v1.0.22-v5-all.zip`** into the instance's `minecraft/` (`.minecraft/`) directory so that `mods/`, `config/`, `defaultconfigs/`, `kubejs/`, `resourcepacks/`, and `shaderpacks/` sit directly inside it. All mods (including Antique Atlas and JourneyMap) are already bundled inside the 130 fused JARs — no manual mod downloads are required.
4. Start the instance.

## Client: official Minecraft launcher (offline archive)

1. Run the NeoForge `26.4.0.32-beta` installer (https://neoforged.net) → *Install client*.
2. Create an *Installation* using version `neoforge-26.4.0.32-beta`, pick a dedicated *Game directory* (for example `%APPDATA%\.minecraft-oalgocraft`), point *Java executable* at **Java 25 LTS**, and set `-Xmx8G -XX:+UseCompactObjectHeaders -XX:AOTMode=off` (`-Xmx10G` for singleplayer) under *More options* → *JVM arguments*.
3. Extract **`OalgoCraft-v1.0.22-v5-all.zip`** into that game directory and start.

## Shaders (`OalgoCraft-Bliss-Vulkan`)

- Shaders ship **OFF by default** in `v1.0.22` (`config/iris.properties`: `enableShaders=false`, `shaderPack=OalgoCraft-Bliss-Vulkan`) for fast startup and smooth performance on 6 GB VRAM GPUs.
- Press **`K`** in-game (or open *Options → Video Settings → Shader Packs*) to toggle `OalgoCraft-Bliss-Vulkan` on or off at any time.

## What to expect on the first launch

- On the title screen you will hear the OalgoCraft startup sound (`PEGI18`) once per launch, with the custom OalgoCraft logo, animated background, and menu layout. Once you leave the title screen, its `38.26 MB` of textures are automatically released from VRAM.
- In a world: open the **FTB Quests** book (top-left inventory button or item) and begin the *Primitive Age* chapter (plus the optional *Codex*).
- **Maps:** **JourneyMap** provides the minimap and fullscreen map (`Alt+J` toggles the fullscreen map, `Ctrl+N` creates a waypoint), alongside **Antique Atlas** for early exploration.
- **Nutrition:** Open the **Nourished** Diet screen with **`J`** (or Command Center with **`Ctrl+M`**) to track Dairy, Fruit, Grain, Protein, and Vegetable balance.
- **Visuals & LODs:** **Motschen's Better Leaves 9.6** is enabled by default, Overworld generation uses **Terratonic + Biomes O' Plenty**, and **Distant Horizons 3.4.1 + SeedGen 0.9.1** stream Vulkan LOD terrain.
- On the first join to a server or world load, JEI finishes indexing recipes asynchronously; brief stutter during the first seconds is normal.

## Keybinds

Many mods default to overlapping keys (`R`, `V`, `G`, `H`, `J`, `N`…), so the pack ships curated defaults via Default Options (`config/defaultoptions/keybindings.txt`). On a fresh instance no two in-world gameplay actions collide. Keys that only act inside a GUI, vehicle, or with a specific item/armor equipped may still share a key with an in-world action. Notable bindings:

| Action | Key |
|---|---|
| Iris toggle shaders | `K` |
| JourneyMap fullscreen map / create waypoint | `Alt+J` / `Ctrl+N` |
| Nourished Diet screen / Command Center | `J` / `Ctrl+M` |
| Iron's Spellbooks spell wheel | `Alt+R` (Point Blank keeps `R` for reload) |
| Simple Voice Chat menu | `Alt+V` (Iron's Spellbooks keeps `V` for casting) |
| Open Parties and Claims party screen | `Alt+G` (Curios keeps `G`) |
| Mekanism HUD toggle | `Alt+H` (Accessories keeps `H`) |
| Immersive Engineering magnet | `Alt+S` (`S` is walk backwards) |
| Quark: variant selector / lock rotation / change hotbar | `Ctrl+R` / `Alt+K` / `Alt+Z` |
| Jetpacks (both jetpack mods) | engine `Alt+E` / `Ctrl+G`, hover `Alt+O` / `Ctrl+H`, throttle `Alt+,` `Alt+.` |
| MekaSuit head/chest/legs/feet modes | unbound: use the Module Tweaker (`\`) |

The full list is maintained in `scripts/keybinds.py`. Default Options does not overwrite an existing `options.txt`; to apply the curated bindings to an existing install run `python scripts/keybinds.py apply <path to options.txt>`.

## Multiplayer

Players connect to the dedicated server using the same `v1.0.22` client build. Age rules, progression, and item restrictions are synced automatically from the server. For dedicated server setup (`OalgoCraft.Server.exe`, **120** server JARs, Linux headless script), see [SERVER.md](SERVER.md).

## Updating

- **OalgoCraft Launcher:** Updates automatically from GitHub Releases and Cloudflare R2 before launch while keeping `saves/` and `options.txt`.
- **Manual / offline installs:** Replace `mods/`, `kubejs/`, `config/`, and `resourcepacks/` from the new `OalgoCraft-v1.0.22-v5-all.zip`, keeping `saves/` and `options.txt`. Check [CHANGELOG.md](CHANGELOG.md) for progression or config changes.
