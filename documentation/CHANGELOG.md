# Changelog

## v1.0.73 — 2026-12-30 (14-Mod MC 26.4 / Java 25 Performance Bundle)

- Added **14 curated MC 26.4 / Java 25 performance & stability mods** (`18` JARs total — `159` client R2 JARs / `142` live server JARs, PR `#1361`):
  - **Dual (Client + Server):** `ModernFix-mVUS` (surgical zero-overlap `config/modernfix-mixins.properties`), `Does It Tick?` + `Chunk Activity Tracker` (Create/Sable/boss whitelist), `Cerulean`, `Fast Paintings`, `Fast Item Frames` (ported to `puzzleslib 26.4.1`), `Async Logger`, `Put a Plug In It`, `Neruina` + `Configurable` (ported to `26.4.0.32-beta`), and `Krypton Reno` + `SpringLotus` (ported to `26.4.0.32-beta` with native Windows x86_64 `RecastXZ 3` compression).
  - **Client-Only (excluded from dedicated servers via `scripts/package.py`):** `Gnetum` (Vulkan HUD distribution), `Ixeris` (SDL3 off-thread input), `RRLS` (ported to `26.4.0.32-beta`), `RSLS`, `Sodium Leaf Culling` (`HOLLOW`) + `Sodium Options API`.
- Verified A/B on RTX 5090 (**+93.8%** Normal FPS, **+47.9%** Bliss Vulkan FPS, **-37.1%** MSPT, **-691 MiB** Heap, Boot **-10.9%**, World Load **-22.5%**) and live ZGC dedicated server (`Done 8.700s`, `20.0 TPS`, `0` errors).

## v1.0.72 — 2026-12-30 (Create Drills Bedrock Fix)

- Fixed Create mechanical drills breaking bedrock and unbreakable blocks (PR `#1356`): added Primity negative-hardness guard (`KotlinAddons-Suite-26.4.jar`), Create `isBreakable` negative-hardness guard (`Create-Suite-26.4.jar`), and `kubejs/data/create/tags/block/non_breakable.json`.

## v1.0.71 — 2026-12-30 (LatexCraft Hardening & Audit Wave)

- Completed full LatexCraft plant (`part=single|bottom|middle|top`), shader waving (`shaders/block.properties`), flush grate/catwalk/door, LabPBR basalt crack overlay, and `240/240` NBT structure audit (`--strict` PASS, PR `#1355`).
- Added AntiqueAtlas `xenoflux:vio_caldera` biome mapping and renamed server UI `WATCHDOG PC` / `INFO PC`.

## v1.0.70 — 2026-12-30 (Web Server UI Parity, XenoFlux & Create Low-Heated)

- Added 1:1 desktop-mirrored Web Server panel (LAN / Tailscale access, password & read-only controls) to WebView2 `OalgoCraft.Server.exe` (PR `#1354`).
- Integrated **XenoFlux**, **Create Low-Heated** (`port/mods-src/create-low-heated`), and collaborator fix wave (`#1325`–`#1345`).

## v1.0.40–v1.0.69 — 2026-12-27 to 2026-12-30

- Ported and integrated **LatexCraft** (10-biome dimension `latexcraft:latex_dimension`, vaulted caves, 10 bosses, 240 structures, Studio LabPBR 1.3, Bliss Vulkan `world0_Latex_Dimension/` shaders, custom audio), **NuclearCraft: Neohaul**, **Celestech**, **Create Control** (`/control_create`), and unified **`fbxskins-1.3.0.jar`**.
- Added **Potato Mode** (`OPT-11`), **Main / Development** launcher update channels (`v1.0.68`), **NameTag 6-Theme HUD**, `/back`, `/unstuck`, and WebView2 `OalgoCraft.Server.exe` migration.
- Expanded `ages.json` to **1,446** item rules, **567** namespaces, **47** mapped dimensions, and **672** main Age quests.

## OalgoCraft 1.21.1 development handoff — 2026-12-12

- Selected Minecraft 1.21.1 with NeoForge 21.1.268 and assembled the existing 411-mod instance.
- Added the 16 Age item/dimension map, validator, and server-authoritative core progression mod with FTB Teams quest completion integration.
- Added six custom datapack dimensions, Age travel attunements, and the Age 16 catalyst-gated Ender Guardian encounter.
- Added 16 FTB Quests chapters with 327 quests (now 338), mandatory/optional branches, 15 Age unlock links, and English/Italian quest text.
- Added 224 custom gear items, 11 custom base materials, and 24 progression items, with 259 generated item icons and 32 armor layer textures.
- Added the custom OalgoCraft title screen, original layered background and logo, and one-time startup audio using the provided MP3 converted to Ogg.
- Confirmed ComputerCraft, Nourished, Xaero's Minimap/World Map, Gravestone, and Nyf's Spiders are in the selected mod set.
- Added offline checks for dependencies, Age coverage, dimensions, gear, and quests, plus a release archive builder that leaves the source `mods/` directory unchanged.
- Verified Java compilation and JAR packaging for both custom mods. Static checks pass.

## Testing pass — 2026-12-12

- Fixed: `AbstractContainerMenuMixin` crashed the server (`@Shadow` without refmap); now uses a cast.
- Fixed: KubeJS startup error from a repair ingredient registered too early; repair items are now tags filled by
  `oalgocraft_repair_tags.js`.
- Fixed: FTB Quests dropped every dependency (long list) and failed to read the lang file; the generator writes hex
  string lists and a wrapped SNBT compound.
- Added: a mandatory boss quest for every Age (338 quests); bosses picked from mods available in that Age.
- Fixed: JEI re-showed locked items; hidden items are now tracked per item.
- Fixed: `oalgocraft check` rejected namespaced ids; added `/oalgocraft dump`.
- Fixed: Ages of gravestone, lootr and nourished (Age 1), two recipes using items from a later Age, `ender_eye` ids.
- Fixed: clients timed out while JEI built its index on join; `oalgocraft-core` gives keep-alive a 120 s grace,
  and the server package sets `-Dneoforge.readTimeout=120` and `allow-flight=true`.
- Fixed: the attunement sigil read the height of unloaded chunks as the void and dropped players; it now loads the
  arrival chunk and builds a landing pad only over a real void column (in testing there was always terrain, so the
  pad itself was never needed).
- Fixed: stacks the Age lock drops (ejected or crafted) could despawn after 5 minutes; they now never despawn and skip
  the toss event, so no other mod can cancel the drop and lose them.
- Added: curated default keybinds (34 moves, `scripts/keybinds.py`, applied through Default Options).
- Changed: JEI tooltip search needs the `#` prefix (faster index build, less memory).
- Added: biome names for the 11 custom biomes (English and Italian).
- Title screen: the vanilla logo and splash no longer draw over the OalgoCraft logo; icon buttons keep their icons.
- Startup sound: unregistered client-only sound event (the registry is synced from the server) at full volume.
- Documentation: INSTALL, SERVER, ITEM_RESTRICTIONS; measured memory requirements.

## Testing pass 2 — 2026-12-12

- Fixed: the dedicated server's watchdog killed it during a login: the first chunks after a start or `/reload` stall
  the server for 30–80 s (Biolith indexing biome features). `server.properties` now ships `max-tick-time=180000`.
- Fixed: clients were still kicked with "Timed out" when JEI took 2.2 minutes on join. The core mod's keep-alive grace
  default and the server's `-Dneoforge.readTimeout` are now 300 s; two clients then stayed connected through 2.3 and
  2.5-minute builds.
- Fixed: the client log grew by 20 GLFW "Invalid key -1" errors a second: Effortless Building polls its radial-menu
  key every tick and the curated defaults left it unbound. It now defaults to Right Ctrl (`scripts/keybinds.py`);
  0 errors afterwards.
- Fixed: 867 JEI "broken recipe" errors (Iron's Spellbooks Arcane Anvil): Cataclysm Spellbooks' Technomancy Upgrade
  Orb points at an upgrade-orb type the mod doesn't ship; added `technomancy_power` in `kubejs/data`. 0 afterwards.
- Fixed: Open Parties and Claims was set to Argonauts guilds and Prometheus permissions, neither installed, so claims
  used OPAC's own parties instead of the FTB party; it now uses `ftb_teams` and `permission_api`.
- Fixed: Hexerei willow vines loot table (old shears condition), the Create Deco placard recipe (invalid ingredient)
  and Malum's grim talc milling recipe (pre-Create 6 output format), as overrides in `kubejs/data`.
- Changed: summoning the final boss no longer prints "Summoned new The Singularity" in chat.
- Added: `/oalgocraft dump` also writes item, block, entity, dimension and biome id lists.
- Test tools: `scripts/progression_test.py` (all 16 chapters over RCON), `scripts/team_test.py`,
  `scripts/audit_log.py` (groups log errors and sorts out the harmless ones); `launch_client.py` gives each client a
  private config copy (two instances sharing `config/` made Quark rewrite its config in a loop), records the real
  game PID and takes `--game-dir` and `--jvm-arg`; the window helpers only touch the client they launched.
- Verified in game: Age progression through all 16 chapters, the catalyst ritual and final boss, a new world created
  from the menu, two players sharing Age in an FTB party with login catch-up, and automation against the lock (see
  the README).

## Testing pass 3 (second PC) — 2026-12-12

- Rebuilt the pack on a second Windows PC from official downloads only and re-ran the offline checks, the unit tests
  and every in-game test of pass 2 there; the results match pass 2.
- Fixed: a player who died after finishing the Age of Singularity chapter could not use the Singularity Catalyst
  ("Complete the Age of Singularity chapter before using this catalyst.") until they logged out and back in. The
  unlock flag lived in the player's persistent data, which NeoForge doesn't copy to the respawned player; the core
  mod now copies it on `PlayerEvent.Clone`. Reproduced before the fix (unlock, die, respawn: refused) and checked
  after it (same steps: the catalyst goes on to the arena check).
- Verified: summoning the final boss shows only "The Singularity guardian has awakened." in chat.
- Fixed: `scripts/package.py` packed the Python bytecode caches (`scripts/__pycache__`) that running the scripts leaves
  behind; it now skips them.

## Pass 4: content, classes, performance and new mods — 2026-12-12

All in-game checks below ran on the second PC (dedicated server plus the production client).

- Added: the **Codex**, 7,049 optional quests in 162 chapters (one chapter group per Age) generated from the game's
  registries and recipes by `scripts/gen_codex.py`: crafting chains per mod, resources, a bestiary, an atlas of
  biomes and landmark structures, all in English and Italian. Verified: the chapter groups sync to the client and
  render in the quest book (English checked in game, Italian not).
- Added: **classes**. Six classes with skill trees from Pufferfish's Skills (`scripts/gen_classes.py`, see
  [CLASSES.md](CLASSES.md)); every finished Age grants 2 class points. Verified: points go 1, 3, 5 ... 33 over the
  16 chapters, `puffish_skills` admin commands add and reset points, and the skills screen opens with the tree.
- Added quality-of-life and performance mods: Almanac, Alternate Current, Attributes, Create Smart Bounds,
  Enchantment Descriptions, Explorer's Compass, Nature's Compass, Leaves Be Gone, Let Me Despawn, Overflowing Bars,
  Particle Core, Ping Wheel and Pufferfish's Skills.
- Added: **Chemica** 0.7.1 and **Create: Power Grid** 0.6.2, and replaced Create: The Factory Must Grow 1.2.0 with
  **TFMG Community Edition** 1.3.3a, its maintained fork (Chemica needs it, as does Create: High Technology).
  Chemica and Power Grid are Age 9, TFMG stays Age 8. Verified: the server and the client boot, the client joins,
  and the registry dump has the 352 new items; the recipe and log errors are the same as before the swap except as
  fixed below.
- Fixed: Chemica replaces 11 of Create's ore-crushing recipes (iron, gold, copper, redstone, emerald, lead, nickel
  ...) in the old 1.20 format, which Create 6 can't parse, so those ores could no longer be crushed at all; its
  caustic soda mixing recipe uses a fluid ingredient type NeoForge 21.1 doesn't have. `scripts/fix_chemica_recipes.py`
  writes the 12 recipes again in `kubejs/data` (Create's own recipe plus Chemica's by-product). Checked: the 12 parse
  errors are gone after a restart; the remaining recipe errors are the same 75 as before the new mods.
- Changed: Power Grid's circuit solver uses its Java backend. The native one ships no Windows library and logged an
  `UnsatisfiedLinkError` at every start before falling back to Java anyway.
- Added: **natural spawn gate**. A hostile mob from a mod whose Age is above the highest Age of the players within
  128 blocks no longer spawns naturally (`gate_natural_monster_spawns` in `ages.json`, on by default; vanilla and
  unmapped mods count as Age 1). `/oalgocraft spawncheck <entity> <player>` shows the decision. Verified at Age 1
  and Age 10 with six entity types, and by a census of every natural spawn for 2 minutes at night: at Age 1, 2 of 71
  hostile spawns were from a later Age, both Born in Chaos mobs that the mod itself spawns as "summoned" (maggots
  from dying zombies, baby spiders), which the gate leaves alone; at Age 16, 26 of 72 were.
- Fixed: The Hordes' `pauseEventServer = true` cancelled the whole world tick while no player was online (clock,
  entities, force-loaded chunks, block entities), not only the day cycle and hordes its description names. It is
  `false` now; hordes still follow player play time (`hordeEventByPlayerTime`), so nothing attacks an empty server.
  Verified: with nobody online the world clock runs and a force-loaded chunk ticks its entities (60 ticks of item
  age in 60 game ticks).
- Changed, from the mob study: the Age 12 Gatekeeper quest asks for the disc the Gatekeeper drops; the Age 16 kill
  quest only counts the guardian named "The Singularity" (an unnamed Ender Guardian no longer completes it);
  Deeper and Darker's Otherside is Age 11; ender pearls are Age 4 and glowstone dust Age 5; new worlds and the test
  server use `difficulty=normal`. Verified on the server: both quest tasks, and the item Ages with `oalgocraft check`.
- Performance: the core mod looks Ages up in a flat array and scans inventories every 4 ticks, staggered per player;
  server JVM profiles, storage settings and the GPU evaluation were measured with `scripts/bench_server.py`,
  `profile_server.py` and JFR. See [PERFORMANCE.md](PERFORMANCE.md) and [GPU_EVALUATION.md](GPU_EVALUATION.md).
- Test tools: `scripts/feature_test.py` (lock, classes, spawn gate, force-loading), a scroll op in
  `click_window.py`, `drop_mods.py` no longer re-resolves every mod (it used `fetch_mods.py resolve`, which picks the
  newest version of everything) and only unlocks the mods it drops.

## Pass 5: UI, Curios, Mekanism, crash fixes — 2026-12-13

Tested on the second PC (dedicated server + one production client) unless marked otherwise.

- **Look and feel.** Tooltip borders are coloured by the item's Age (Legendary Tooltips frame definitions generated by
  `scripts/gen_ui_theme.py` from the registry: 34 definitions over 46,129 items); the quest book uses a warm dark/gold
  FTB Quests theme with a tinted background and dependency colour per Age, and every Age chapter has its own icon.
  New resource pack `resourcepacks/OalgoCraft-UI` (on by default for new instances): buttons, sliders, text fields and
  JEI buttons in the title screen's dark/gold style, JEI accent colours, and an OalgoCraft wordmark for the
  loading screen. The client mod now lets resource packs replace that loading logo (vanilla only reads it from its own
  jar). Tip titles use the pack's gold. Duplicate tooltip mods are off (Simply Tooltips' renderer, Quark's food and
  shulker tooltips, Legendary Tooltips' shine). The NeoForge loading window is dark (`FML_EARLY_WINDOW_DARK`).
  Verified: Age 1 tooltip border colours by pixel; the quest book opens with the theme.
- **Curios.** The Age lock now also ejects locked items from Curios slots (verified: Engineer's Goggles, Age 8, put in
  the head slot at Age 1 are dropped on the ground in about 50 ms, the slot is left empty, and a positive control at
  Age 16 shows the check would catch a duplicate). Backtanks and jetpacks are wearable on the back slot. Added:
  Charm of Undying, Curious Armor Stands, Refined Storage Curios integration, Mouse Tweaks x Accessories fix,
  Accessories 1.1.0-beta.54. Artifacts' Accessories compat is off so artifacts are not wearable twice.
- **Mekanism add-ons** (all native NeoForge 1.21.1; nothing needed porting): KubeJS Mekanism, Just Enough Mekanism
  Multiblocks, MekaGen JEI, Meka Jade Upgrades, Mekanism Ponders, Refined Storage Mekanism integration, XNet Gases,
  More Mekanism Processing, Mekanism Ad Astra Ores, Mekanism Curios, Tough As Mekanism, Mekanism Extras. Ages: Extras
  Age 12, Ad Astra ores Age 11, the rest Age 10; More Mekanism Processing's desh/ostrum/calorite/titanium chains Age 11
  and draconium Age 14 (matching the mods those metals come from). Tough As Mekanism gets the English and Italian
  names its jar is missing (it ships `en_US.json`, which 1.21 ignores).
- **Bridges** (`kubejs/data/oalgocraft/recipe/bridge/`, see [BRIDGE_RECIPES.md](BRIDGE_RECIPES.md)): 7 Rotary
  Condensentrator recipes take TFMG ethylene and six Chemica fluids into Mekanism, 8 Create mixing recipes turn
  Mekanism fluids back into TFMG/Chemica ones; all 1:1 and never above the machine's or inputs' Age
  (`scripts/check_bridge_recipes.py`). They load with no parse errors.
- **Spelunkery** on 1.21 never applied its overrides (the files are in a folder the 1.21 code doesn't read, 111
  "No value present" warnings at every boot): its crushing/splashing recipes and the stone-variant zinc ore loot are
  now real data in `kubejs/data`, merged with Chemica's and Create Crafts & Additions' by-products. Verified on the
  server: 20 `spelunkery:crushing` recipes load and crushing a diamond ore gives rough diamonds. The warnings still
  print and are harmless. Not done: Spelunkery's stone-variant iron/coal/zinc ore *generation*, which Let's Do
  Meadow's and Create's worldgen files override.
- **Crash fixes:** Species' Springling egg crashed the server when a lower half had no upper half (core mixin).
  Garnished, Undergarden and Marie's Lib JEI plugins threw on every client start (core client mixins: Garnished
  registered its categories twice, Undergarden's Infusing category was declared for one of its two recipe classes so
  it showed no recipes, Marie's Lib registered a ghost-ingredient handler JEI forbids).
- **Memory:** the server minimum is now `-Xmx8G` (6 GB ran out with four clients joining at once); heap samples showed
  no leak. The launcher passes the tuned G1 flags to the client. ModernFix dynamic resources is on (verified: the
  client joins and renders the whole 35,000-block test grid).
- **From the mod research** (`RICERCA_MOD_PERFORMANCE_ETA`): added **Bronze** (tin ore and bronze; tin is Age 3 and
  the rest Age 4, so the Bronze Age gear, made from `#c:ingots/bronze`, now has a mined source instead of only
  Mekanism's Age 10 machines), **Create: Bionics** (Create-built robots, Age 11) and **Nature's Aura** (nature magic,
  Age 13); all three boot with no new errors and their Ages are verified in the server's dump. Not added:
  MineColonies (its 1.21.1 NeoForge files are on CurseForge only, not on Modrinth), and the report's conditional
  performance mods (ServerCore, Alternate Current, C2ME), since no profile showed the problems they address. The five
  progression blockers the report lists (Evoker on Easy, Gatekeeper quest, Bumblezone pearl, Otherside key, Aether
  glowstone) were already fixed in pass 4; their current Ages were rechecked.
- Added **Iron's Spells: Incantation** (voice casting for Iron's Spells, Age 7). Its speech library failed to load
  on Windows (`UnsatisfiedLinkError: libvosk`): the library is packed inside a nested jar where the native loader
  can't find it. The OalgoCraft client mod now unpacks it to `natives/vosk/` at start and points the loader there.
  Verified: the client logs "Vosk natives for win32-x86-64 ready" and "Vosk model loaded". Italian translation of
  its 491 interface strings; the spoken spell words stay English, because only an English speech model exists for it.
- Nourished: the food-group panel on screen was too large. It is now 60% of the size, its bars are narrower, and a
  group only shows while it is below 35% (Nourished warns at 30%). The Diet screen keeps its size, since a smaller
  scale cut off its text.
- The loading screen shows the OalgoCraft logo again after a resource reload (F3+T), not only at start.
- Age lock: Accessories has its own equipment slots next to Curios' (Aether rings, pendants, gloves and capes,
  Artifacts, the backpack slot) and the lock did not scan them. It does now. Verified in play: an Age 1 player
  wearing an Aether Iron Ring (Age 5) in `aether:ring_slot` had it removed and dropped at their feet, with the
  "sealed by your Age" message, and could not pick it up again.
- Bridge recipes: the 8 Create mixer bridges out of Mekanism (brine, chlorine, ethene, hydrofluoric acid, hydrogen,
  oxygen, steam, sulfuric acid) were run on the test server with `scripts/bridge_mixer_test.py`. Each converted
  250 mB at a time, 1:1, into the TFMG or Chemica fluid. The earlier test rig failed because its motor ran at
  16 RPM: a Mechanical Mixer needs about 30 RPM or more.
- Release archives rebuilt: 450 mod jars for the client, 402 for the server.
- Quests: the Codex was regenerated for the new mods: **7,517 quests** in total (338 Age + 7,179 Codex), every quest
  with a task, a valid icon and English and Italian titles. Verified: the server loads 17 chapter groups, 181
  chapters and 7,517 quests.
- Fixed: `kubejs/data` file names must be lower-case or KubeJS refuses to start; the bridge checker now fails on any.
- Test tools: `itask.py` scheduled its one-off tasks at 23:59 and leftovers re-fired then, starting extra clients; tasks
  now start in the past and delete themselves. `feature_test.py` has a Curios check.

## Structure Age gate — 2026-12-13

Structures now open with the Ages, per player, so a Stone Age player no longer runs into pirate ships.

- **Map.** `config/oalgocraft/ages.json` has a new `structures` section (ids, glob patterns, tags, namespaces,
  `fallback_age`, and three switches). It covers all 1,552 structures in the pack (none fall back to the default):
  76 namespace rules, 67 ids and 40 patterns. A structure's effective Age is the later of its own Age and the Age of
  the dimension it generates in. Ages, by effective Age: vanilla Overworld structures (villages, outposts, temples,
  ocean ruins, mineshafts), wells, ruins and most scenery mods 1; woodland mansions and YUNG's dungeons and temples
  2; ocean monuments and trial chambers 3; most DungeonsArise 4; Aether and Mowzie's 5; every ship (Seven Seas
  and any `*pirate*`/`*ship*`/`*galleon*`… id), strongholds and the Nether 6; magic towers 7; the End and its mods
  10; ancient cities, the Deeper Darker and the Moon 11; the other Ad Astra planets and Eternal Starlight 12;
  Cataclysm and Goety 15. Each Age's line in [AGES.md](AGES.md) lists what opens there. Boss structures stay open at their boss's Age (21 anchors, checked by the validator).
- **Enforced in `oalgocraft-core`**, for players in survival or adventure (creative players and spectators are
  exempt). (1) `/locate`, eyes of ender, explorer and treasure maps, cartographer trades and dolphins can't find a
  structure from a later Age than the nearest player within 24 blocks; Explorer's Compass leaves those structures
  out of its list and its search. (2) A player inside a piece of a locked structure is moved back to their last safe
  spot, or just outside the structure, with "This place is sealed until the *Age*". (3) Opening, breaking or placing
  blocks and using entities (item frames, armor stands, minecarts) inside a locked structure is refused. Structures
  still generate as before, so nothing changes in chunks that already exist, and Lootr keeps each player's loot until
  they can open it.
- New commands: `/oalgocraft structure check <id>`; `structure here <player>` and `structure inspect <player>` (op).
  `/oalgocraft dump` also writes `structure_ages.tsv` (structure, Age, rule, dimensions).
- Tooling: `scripts/structure_ages.py` mirrors the resolver. `validate_ages.py` now also fails on uncovered structure
  namespaces, boss structures locked past their boss Age, ships below Age 3, and Codex landmark quests set before
  their structure opens. `gen_codex.py --reage-landmarks` moved 602 of 871 landmark quests to the Age their structure
  opens (the Codex had Seven Seas ships at Age 2). Chapters, quest lang files and AGES.md were regenerated.
- **Verified** on the dedicated server with one production client (player Dev, survival), on
  `dungeons_arise_seven_seas:small_yacht` (Age 6):
  - `/locate` run as Dev at Age 1 finds nothing, while villages are still found. At Age 6 it gives the yacht at
    -4208, 240. The yeti hideout (a boss anchor, Age 4) is not found at Age 1 and is found at Age 4. From the
    console, with no player near, the yacht, a frigate and the yeti hideout are all found. The pirate ships `dungeons_arise_seven_seas:pirate_junk`
    and `aquamirae:pirate_ship` (both Age 6) are not found at Age 1 and are found at Age 6.
  - Dev inside the yacht at Age 6 stays put. Set to Age 1 while inside, Dev is moved 2 blocks outside within a
    second; teleported onto the deck at Age 1, Dev is moved back out within 2 s.
  - Right-clicking a chest inside a yacht piece, from outside it, at Age 1: the chest does not open, the chat shows
    the sealed message, its contents are untouched, and the server's open-chest statistic stays at 0. Same click at
    Age 6: the chest opens and the statistic goes to 1.
  - The server log reports the section loaded (`structures: 67 ids, 40 patterns, 0 tags, 76 namespaces`), with no
    mixin warnings. `StructureRulesTest` (5 tests, including one on the shipped config) passes.
- **Not verified:** the Explorer's Compass list and search (its hook can't be seen in the test client), eyes of
  ender, maps, trades, dolphins (same code path as `/locate`, not clicked through), and breaking or placing blocks
  and using entities inside a locked structure (same check as opening a chest).
- **Limits:** explosions, pistons, hoppers and mobs can still reach into a locked structure; mobs that wander out
  are not stopped. A structure search with no player within 24 blocks is not filtered. Other mods' own structure
  finders are not covered. Some structures are registered but never placed (DungeonsArise illager forts and ships,
  `minecraft:end_city`); the Age 2 Evoker quest still mentions illager forts.

## Pass 6: crash triage — 2026-12-13

All 11 crash reports of the two test PCs were re-read. Already fixed or caused by old server settings: the Species
egg, the KubeJS startup error, the two out-of-memory/watchdog reports (servers started with 4-6 GB and the 60 s
watchdog; the archives ship 8 GB and 180 s). Recorded here for the first time:

- Epic Knights pavise: a pavise placed without its item (`/setblock`, structures, other mods) has no shield id and
  saving it threw a NullPointerException in the server tick. Core mixin `PaviseBlockEntityMixin` saves an empty id.
- Let's Do hanging signs (Blooming Nature, Vinery, Meadow, Beachparty) under Lithium: Lithium asks a block entity
  for its type inside the constructor, before these signs have set it. `config/lithium.properties` turns
  `mixin.minimal_nonvanilla.world.block_entity_ticking.support_cache` off. Re-tested: a baobab hanging sign with an
  item entity inside it no longer crashes the server.
- Hybrid Aquatic suspicious sand and gravel were not valid for `minecraft:brushable_block` ("Invalid block entity").
  `BlockEntityTypeFixes` adds them.

New in this pass:

- Copycats+ `copycats:wrapped_copycat` (an internal block with no item) crashed the server as soon as anything
  looked at its block entity: first "Invalid block entity create:copycat", then a NullPointerException in Copycats+'
  own migration code, then "Invalid block entity copycats:copycat". `BlockEntityTypeFixes` now makes the block valid
  for both types and the new mixin `CopycatsMigrationManagerMixin` gives the block entity its level before the
  migration reads it. Verified on the test server: a world saved with that block and a hopper under it (which
  crashed the server twice) now loads and ticks, and the block can be placed, read and removed by command.
- The client crashed while loading when its window had no size ("Window 0x0 size out of bounds", from Malum's
  render target). The client mod's new `RenderTargetMixin` clamps render targets to 1x1. Verified only this far: on
  the PC where it crashed, the client now reaches the title screen. The window size at that moment was not
  measured, and the game was not played afterwards on that PC.
- The pavise and Springling egg mixins no longer stop the game from loading if a mod update renames the method they
  hook (`require = 0`). Not tested against a renamed method.
- `scripts/block_grid_sweep.py`: places every block id of the pack in a grid on the test server and stops when the
  server stops answering or writes a crash report. This is the sweep that found the crashes above; it was only a
  temporary file before.
- Sweep re-run with all of the above on the second PC: 35,632 block ids placed, this time including the 1,700 or so
  blocks that have no item (the earlier run skipped them). The server kept answering through every save, wrote no
  crash report, and ran at 20 TPS (about 17 ms per tick) with the grid loaded. 11 ids were refused: 10 are blocks
  two mods disable (EnderIO, Forbidden Arcanus), and `sfm:test_barrel_tank` (a Super Factory Manager test block
  with no item) answers with a command error without harming the server.
- New terrain generated with Chunky on the same server, no crash: 5,929 chunks in the Overworld, and 1,521 each in
  the Nether, the End and the Aether. Other dimensions and the planets were not swept.

## Pass 7: remaining checks — 2026-12-13

- Rotary bridges: the 7 Mekanism Rotary Condensentrator recipes (Chemica brine, chlorine, hydrofluoric acid, liquid
  hydrogen, oxygen and steam, TFMG ethylene, each into the Mekanism chemical) were run on the test server with the
  new `scripts/bridge_rotary_test.py`: 7/7 converted fluid into the chemical (about 120 mB in 6 s each). Mekanism's
  own tag-based recipes could match the same fluids, so this proves the conversion works in the pack, not that our
  JSON was the recipe used.
- Accessories cosmetic slots: an Age 5 Aether Iron Ring in the cosmetic ring slot of an Age 1 survival player was
  removed on join and dropped at the player's feet; the inventory stayed empty. (In creative it stays, as designed.)
- New terrain without crashes in 16 more dimensions (729 chunks each with Chunky): Undergarden, Otherside,
  Eternal Starlight, Bumblezone, Adventure Realm, the Moon, Mars, Venus, Mercury, Glacio and the six OalgoCraft Age
  dimensions.
- A client flew over every layer of the every-block grid. First run: the client crashed on Super Factory Manager's
  `sfm:test_barrel_tank`, a developer block with no item that SFM registers with the wrong block entity type
  ("Invalid block entity"; commands on it failed on the server too). NeoForge refuses to add the block to that type,
  so the new core mixin `SfmTestBarrelTankBlockMixin` gives that block no block entity. Second run: the client
  crossed all four layers with no crash, and `setblock`/`data get` on the block work.
- `BlockEntityTypeFixes` can no longer stop the game from loading: a block NeoForge refuses is logged and skipped.
- OalgoCraft Launcher: the automatic 8/10 GB rule was replaced by the memory slider from the main branch (8 GB default).

## Pass 8: Create addons and RAM — 2026-12-13

Create addons (exact versions locked with the new `fetch_mods.py pin`; all from Modrinth, hashes checked):
- Create Aeronautics 1.3.3 with Sable 2.0.6, 15 compat jars and 18 Aeronautics addons (Propulsion, Aeroworks,
  Flight Control, Gadgets and Gizmos, ropes, toolgun, gantry, linear bearing, ...).
- Energy and nuclear: Create Atomic 1.3.2 (reactor, steam turbine), New Age 1.2.0, Electro Energetics 1.1.4,
  CROWNS 2.2.5 (beta), Solarpunk, Solar Powered, Photomovement, Pantographs & Wires (beta). Turbines 1.3.233.
  Engines: Steam Powered 3.2.1, Better Motors 4.0.0.
- Decoration: Design n' Decor, Create Framed, Create Encased + Connected Encased, Bits 'n' Bobs, More Girder,
  Rechiseled: Create, Mixed Casing, Copycat Casing, Prismatic Shine, Pretty In Pink, Extended Wrenches.
- Sodium 0.8.15 -> 0.8.13, Sodium Extra 0.9.7 -> 0.9.5, Reese's Sodium Options 2.2.9 -> 2.2.6: Sodium 0.8.15
  refuses the Veil 4.3.2 that Sable bundles (game does not start; sable issue #1709).
- Not added: TransFE 1.2.0 (crashes when its converter ticks: TFMG Community Edition lacks the method it calls),
  Ars Sable compat (a required dependency does not resolve on Modrinth).
- Tested on the test server and a client: both start; all 4,206 new block ids placed next to a client and ticked
  3 minutes with no crash.
- Fixed: the server hung for good on `stop` ("Saving worlds") with a Create Propulsion RCS thruster loaded (it
  reloaded chunks while they were unloading). New core mixin `PropulsionRcsThrusterUnloadMixin`; with thrusters
  loaded `stop` now takes 17 s.
- Airship test (structures assembled with `/sable assemble connected`, watched from a client): an oak platform falls
  and floats on the sea, a levitite platform stays at y 150, a platform with a creative motor and an andesite
  propeller climbs from y 150 to about y 301 and hovers there (motor at -256 RPM; at +256 RPM it pushes the ship down).
- Fixed: a client that teleported away from TFMG engines crashed ("Cannot set property engine_state ... void_air",
  tfmg:turbine_engine; an existing TFMG bug). New core mixin `TfmgEngineBlockStatesMixin`; three round trips between
  the engines and the airship afterwards, no crash.
- The Crash Assistant warning about missing AzureLib classes is a false alarm: three mixin WARN lines for optional
  AzureLib classes, no error.
- Not tested: building an airship by hand (physics assembler, steering), reactors and generators in use, recipes of
  the new mods.

RAM pass 2 (after the Create addons; applied, NOT yet measured on the test PC):
- Blocks atlas: 309 Train Utilities / Tracksta platform-sign textures downscaled to 64x64 (kubejs/assets) and 7 more
  filter rules for sprites only code loads; simulated result 16384x8192 -> 8192x8192.
- Client JVM: -XX:G1PeriodicGCInterval=60000 so idle heap goes back to Windows in menus (launcher and test scripts);
  launch_client.py now uses the players' GC flags (--plain-jvm for the old behaviour), -Xms 1G like the launcher.
- Sable ship tracking range 320 -> 160 blocks, Electro Energetics wire sync 16 -> 8 chunks, Power Grid full sync every
  400 ticks instead of 100, without doubles.

Create addons, second batch (58 mods: trains, logistics, food, Big Cannons addons, performance):
- Trains: Blocks & Bogies, Train Utilities, Station Essentials, Train Lights, Create Configured, Realism, Security,
  Ender Gateway, More Seats, Hypertubes, Train Perspective and Xaero Train Map (client), Threaded Trains and Track
  Map (server).
- Logistics: Additional Logistics, Mobile Packages, Package Couriers, FluidLogistics, Extra Gauges, Factory
  Controller, Access Denied, Remote Terminal, Direct Chute, Stock Bridge, Contraption Terminals, Meta Logistics,
  Ender Transmission, Sophisticated Storage/Backpacks integration, Compatible Storage, Ultimate Factory, Trading
  Floor, Mechanical Spawner and Chicken, Cobblestone, Vintage, Metallurgy, Shuffle Filter, Filters Anywhere,
  Redstone Link GUI, Tweaked Controllers, Stuff 'N Additions, Utilities, Numismatics. KubeJS Create added (Vintage
  needs it).
- Food: Slice & Dice, Ratatouille, Integrated Farming, Create Food, Garnished Additions, Mechanical Botany.
- Big Cannons and weapons: Create Radars, Going Ballistic, Steel Armor Blocks, Gunsmithing. Performance:
  CreateLazyTick, CreateBetterFps 1.1.5 (1.1.6 needs Sodium 0.8.14+, which Sable cannot use).
- Not added: Tramways (its Railways Navigator version check fails), CBC Firepower Components (declared incompatible
  by Radars), Create Factory Logistics (mixin conflict with FluidLogistics), CBC Advanced Technologies (needs a
  separate crash-fix mod).
- Tested: server and client start; all 2,979 new block ids placed next to a client and ticked 3 minutes, no crash.
- Seen once, not explained yet: one client start took 1,110 s (other starts with the same mods: about 220 s).

RAM (plan from a 6-analyst team; measured on the test server at the shipped 8 GB):
- New core mixin `PalettedContainerPackCapMixin`: a chunk section that uses the global palette (22 bits with this
  mod set) no longer allocates a 2^22-entry temporary palette on every save. This allocation caused the 8 GB
  OutOfMemoryError of 2026-12-13 19:51. Flying over the 35,632-block grid: peak heap 6.8 GB (was 7.9 of 8.0 GB, and
  one run ran out of memory), no humongous allocations in gc.log, no crash.
- G1 gives memory back: `MinHeapFreeRatio=20`, `MaxHeapFreeRatio=40` (server profile, client flags, launcher). Idle
  after the flight the server shrank its heap 58 times. The server writes `gc.log`.
- Client: blocks atlas filter (16384x16384 -> 16384x8192 even with the 66 new mods), boss music streamed instead of
  kept decoded in memory, JEI tooltip search off (ingredient filter 6.2 s -> 0.7 s; `#tooltip` search is gone),
  default render/simulation distance 8/6 for new installs, Xaero map region cache 150, KubeJS web server off.
  Client memory in the world 12.3 GB vs 13.0 GB before (one sample each, same mods).
- Server: spark background profiler off, ModernFix climate parameter deduplication on.
- Not measured: the boss music saving, the Xaero cache, the climate deduplication.

## Pass 9: Pipez out, Antique Atlas in, RAM pass 3 — 2026-12-14

- Removed Pipez and Mekanism Pipez Fix: dropped from the lock and both mod folders, Age rule removed, and 11 Codex
  quests (Pipez items) taken out of `quests/codex` with their dependency links.
- Mekanism unchanged: 10.7.19.85 with Generators, Tools, Additions and its add-ons.
- Added Antique Atlas 8.0.1 for NeoForge (a native NeoForge jar from CurseForge) with UnionLib 12.0.18 from Modrinth.
  - Atlas items are Age 1.
  - The jar is not on Modrinth. It is a `"manual": true` lock entry: `fetch_mods.py download` and
    `server_loader.py` check its hash and ask for it instead of downloading it. See the README.
  - The Modrinth "Antique Atlas 4" needs Sinytra Connector and Forgified Fabric API on NeoForge, so it was not used.
- Old Sodium 0.8.15 / Sodium Extra 0.9.7 / Reese's Sodium Options 2.2.9 jars were still in `mods/` after the
  downgrade. Two Sodium versions stop the game ("Error while resolving modules"). Moved to `_build/removed-mods`.
- RAM pass 3 (client, measured in a world under load; table in PERFORMANCE.md):
  - New flag `-XX:SoftRefLRUPolicyMSPerMB=10` in the launcher and `launch_client.py`: live heap 7.76 -> 6.91 GB.
  - At the 8 GB launcher default the process uses 12.5 GB, with no OutOfMemoryError.
  - ModernFix `deduplicate_location`, `clear_mixin_classinfo` and `dynamic_entity_renderers`, plus FerriteCore
    `compactFastMap` and `useSmallThreadingDetector`, were tried and not kept: −110 MB for about 3 minutes of extra
    startup.
  - Halving the client's RAM is not possible with this mod set. The floor is about 11 GB (6.6 GB live heap plus 4.4 GB
    native), so only removing mods can lower it further.

## Pass 10: resource unification — 2026-12-14

- Added Almost Unified 1.4.2 and AU: Immersive Engineering 1.0.1 (beta), from Modrinth, hash-locked. Details and
  measurements: [UNIFICATION.md](UNIFICATION.md).
  - 120 material tags (metals in every form, mineral dusts) have one target item; 265 duplicate items are folded in.
  - Loot unification is on; world generation unification is off.
- The configuration is generated by the new `scripts/gen_unify.py`:
  - every target is its tag's lowest-Age item, so no recipe or loot gives an item from a later Age;
  - `--compare` checks the recipes with and without the mod.
- Server, with the mod: 276 duplicate recipes removed, all checked to be the same recipe, and 541 outputs moved to the
  target, none to a later Age. No recipe was lost. Ore loot gives the target (tested on lead, silver and tin ores).
- Fixed before shipping: Almost Unified broke all 51 Create Metallurgy casting recipes (their result must be a tag).
  That recipe type is now excluded.
- Codex: 114 optional quests for replaced items removed (`gen_codex.py --unify`), their 205 dependants rewired; 7,056
  quests. The Age chapters were unchanged: their bronze and steel items are the targets.
- Memory: no measurable change.
  - Server live heap 3,444 -> 3,455 MB.
  - Client, 2 runs without and 5 with: live heap 6,960 -> 6,855 MB, RSS 12,596 -> 12,617 MB. Both are within the
    run-to-run noise.
- Merging the mod jars was examined and not done:
  - Jar-in-Jar already loads each library once, and no library is left over.
  - Merged jars would break the hash lock, the mods' licenses and loading itself.
- New measurement scripts: `scripts/au_measure.py` (server) and `scripts/au_client_measure.py` (client).
- Seen once, not explained: a crash in Create: Connected while loading ("Duplicate client extensions registration for
  create_connected:brass_chute"). It happened in 1 of 6 starts with Almost Unified, 0 of 2 without. Almost Unified is
  not in the stack; the repeated start and four more worked.

## Pass 11: Java 25 support (RAM pass 4) — 2026-12-14

- The pack now runs on Java 21 or newer. On Java 25 or newer the OalgoCraft Launcher, `launch_client.py`,
  `setup_test_server.py` and `server_loader.py` add `-XX:+UseCompactObjectHeaders` (8-byte object headers). Java 21
  refuses that flag, so it is added only after reading the Java version: the launcher reads the JDK's `release` file
  (or asks `java` when there is none), the scripts use `jvm_flags.java_major()`. `server_loader.py` also rewrites its
  own `user_jvm_args.txt` when the server moves between Java 21 and 25, and only warns about a file you wrote
  yourself. The server zip and the OalgoCraft Server app stay on Java 21 without the flag.
- Measured (PERFORMANCE.md, RAM pass 4): client objects about 0.5 GB less (−8 %), server live heap 3,455 → 3,164 MB,
  client RSS about 0.32 GB lower at 8G. Under load at 8G 2 Full GCs instead of 5; at 7G 18–21 instead of 297. 7G
  is still too tight, so the default heap stays 8 GB. Two of eight Java 25 client starts were slow (551 and 582 s
  instead of about 290 s), cause unknown.
- Checked on Java 25: the 16-Age progression test, `feature_test.py`, the block sweep (42,474 ids), chunk generation,
  Sable airships (falling, levitite and propeller platforms, `jenga`) and the client log (no new errors). The core mod builds on JDK 25 with Java 21 bytecode.
- `au_client_measure.py --teleports N`: the client load test with a temporary datapack and the GC log, plus
  `--jvm-arg`, and JAVA_HOME/`OALGO_EXTRA_JVM` in `au_measure.py`, to compare JDKs.

## Minecraft 26.4 Port & Launcher Releases (v1.0.0–v1.0.21) — 2026-12-15 to 2026-12-22

- **MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 LTS port (Waves 29–32):** Ported the full pack onto Minecraft 26.4 with native Vulkan rendering, `OalgoCraft-Bliss-Vulkan` SPIR-V shaders, and initial suite consolidation.
- **Launchers & R2 sync (`v1.0.1`–`v1.0.21`):** Shipped `OalgoCraft-Setup.exe` (self-installing Windows client launcher with Cloudflare R2 mod sync, self-update, disk maintenance, and access gate) and `OalgoCraft.Server.exe` (dedicated server manager with Watchdog, customizable RCON restart announcements `#255`/`#259`, and live Mod Search `#287`).
- **Worldgen, maps & progression UX:**
  - Replaced Xaero maps with **JourneyMap + Antique Atlas** (bundled in the suites) and removed **Tough As Nails** from configs, quests, and GlitchCore-Suite (`#278`).
  - Configured **Terratonic + Biomes O' Plenty** Overworld worldgen, removing colliding root Terralith overworld definitions (`#282`, `#292`).
  - Scoped Macabre Blood Moon announcements to `macabre:the_pit` (`#286`) and fixed Macabre Vulkan sky-renderer texture upload crashes (`#281`, `#294`).
  - Overhauled FTB Quests & Codex layout, rewards, and EN/IT localization (`#249`, `#256`), and unified **36** multi-tab mod families under parent Creative tabs with left sub-tabs (`#280`, `#296`, `#298`, `#315`).
- **v1.0.17–v1.0.21 stabilization (`#237`–`#298`):** Resolved pack-wide MC 26.4 ABI/Screen/renderer breaks, dedicated-server client-event guards, `FeatureReservoir` server deadlock, missingno item textures/models, Bliss Vulkan exposure/cloud-rain rendering (`#268`), and 30+ entity/block-entity crashes (`#271`, `#275`).

## v1.0.22 Pre-Release Port Polish & Visuals — 2026-12-23

- **Distant Horizons 3.4.1 + SeedGen 0.9.1 (`#332`, `#334`, `#335`, `#336`):** Ported SeedGen 0.9.1 to MC 26.4 / NeoForge 26.4 / DH 3.4.1 Vulkan, fixed `SerializableArgument` and `PermissionProviderCheck`, and added DH lazy dimension init (`#314`) and disconnect-spam fixes (`#325`).
- **Motschen's Better Leaves 9.6 (`#331`, `#338`):** Bundled Better Leaves 9.6, enabled it by default, and removed the invalid 1.21.1 `giant_leaves` loader override.
- **Shaders OFF by default (`#312`, `#326`):** Set `enableShaders=false` in `config/iris.properties` (`OalgoCraft-Bliss-Vulkan` remains pre-selected and toggleable via `K`) and fixed Bliss Vulkan Iris options, DH varyings, and Fast Leaves.
- **Create Ponder 3D, Schematics & Compact Machines (`#305`, `#306`, `#308`, `#337`, `#339`, `#340`):** Fixed Ponder 3D / Schematics rendering and upgraded legacy BlockState NBT schema; fixed Compact Machines MC 26.4 reflection, screen double-blur CTD, and exit-teleport.
- **Early RAM & config pass (`#328`, `#329`):** Interned VS2 physics blockstates and deduplicated MC 26.4 `BlockState` occlusion shapes in FerriteCore (`~560–750 MB` saved) alongside tighter G1GC/FerriteCore/ImmediatelyFast/DH/JourneyMap/SoundPhysics defaults.

## v1.0.22 — Deep Java Optimization, 30-Suite JAR Fusion & Zero-Warn Blitz (`#341`–`#389`) — 2026-12-23

- **Wave 1 Zero-Bug Sweep (`#341`–`#353`, `#358`, `#365`, `#368`):**
  - Fixed `BlockEntity.getUpdateTag` MC 26.4 serialization across 41+ block entities and guarded every remaining pack-wide `ItemAccess.forStack` empty-stack call site (`0` unguarded sites remaining).
  - Fixed Ars Nouveau GeckoLib `PerBoneRender` offsets and `ShockedEffect`, double-blur screen CTDs, and runtime issues across IE, IceAndFire, AE2, and Create suites.
- **Wave 2 Deep Java, GC & VRAM Optimizations (`#354`–`#367`, `#373`, `#377`, `#379`, `#382`):**
  - **`oalgocraft-core` 6 mixins (`#354`):** `BakedQuad`/model deduplication, Lazy/Soft DFU, `BlockStateBase$Cache` deduplication, `Identifier`/`Climate.Parameter`/`AttributeSupplier` interning, `ClassInfo.cache` cleanup, and auto-streaming OGG audio `>=256 KiB`.
  - **VS2 & asset lazy loading (`#355`, `#366`):** `OalgoCompactBlockStateMap` + `OalgoKrunchIdleSkip` (`-97%` allocation churn, eliminating 44.5K JNI threads/20s and `1.8–4.3 GiB/s` Eden churn on ship-free dimensions), plus lazy loading for TaCZ, GeckoLib, and AzureLib (`~430–475 MB` RAM saved).
  - **FerriteCore (`#357`):** Post-bake `ModelBakery` unbaked tree pruning, lazy `AttributeInstance` maps, and face-slice deduplication.
  - **Atlas & VRAM budget (`#356`, `#373`):** Halved client texture atlases (`blocks.png` `8192x8192x2` capped at `mip=2` with zero `mip=0` stitcher padding, `items 4096x4096`, `particles 4096x1024`, `gui 2048x2048`), saving `~1.1 GiB` atlas VRAM and `-340 MiB` non-atlas VRAM.
  - **Startup, tick & GC optimizations:** Moonlight `BlocksColorInternal`/bounded `DynamicResourcesProvider`, Balm `loadedPrimaryModIds()`, Ars Nouveau lazy Lucene search, and `TitleScreenMixin` releasing `38.26 MB` of title textures (`#359`); DH busy-spin/shutdown and SeedGen churn (`#360`, `#371`); G1GC Remark/IHOP tuning with `-XX:AOTMode=off` and bounded Netty/VS2/DragonLib thread pools (`#361`); Fusion lock-free `OalgoFusionBakeCache` & ETF/EMF O(1) indexing (`#362`, `#382`); Create JEI/RuntimeDataGenerator/virtual `ModelData` (`#363`, `#379`); `crimson_curse` player-NBT and `tick.mcfunction` storm elimination (`#364`); JEI startup speed and recipe/ingredient memory (`#367`, `#377`, `#380`).
- **Worldgen, Leak & Creative Tab Fixes:** Stopped IE blockstate loot condition from deadlocking worldgen (`#341`), stopped 5 mods from leaking old `ClientLevel` instances (`#345`), released the stopped integrated server on world exit (`#347`), eliminated 4x Creative tab rebuilds on world entry (`#375`), and guarded Mekanism `CreativeTabDeferredRegister` when configs are unloaded (`#372`).
- **30-Suite Addon-to-Parent JAR Fusion (`#369`, `#370`, `#374`, `#378`):** Deterministic v5 addon-to-parent JAR fusion consolidated `207 -> 130` client JARs (**539** mod IDs across **30** fused suites) and `202 -> 120` server JARs (16 client-only JARs stripped from server), deduplicated `KubeJSPlugins.load` on multi-mod suites, fixed `pack.mcmeta > 64` and missing weather datapacks, and bumped the launcher to **`v1.0.22`**.
- **Zero-Warn Blitz (`#380`–`#389`):**
  - Restored JEI `AnvilRecipeMaker` `isEnchantable` filter and 1x `setChanged` (`#380`), eliminated Supplementaries `antique_ink`/RoadSign errors and `Hexerei-client.toml` warn (`#381`), and fixed `OalgoFusionBakeCache` re-entrant bake deadlock (`#382`).
  - Eliminated DH/SeedGen startup, snow, server-mixin, `getChunkSource` NPE, `ChunkAccess` post-processing, and MP Bumblezone `RegistryDataLoader` errors (`#383`, `#389`).
  - Synced 23 drifted MC 26.4 `config/*.toml` schemas to eliminate `ConfigTracker` warnings (`#384`).
  - Resolved Track 3 (`pack.mcmeta` `PackFormat`, Easy Mob Farm debug warn, dead mixin refmaps `#385`), Track 5 (Create, Quark, Draconic, GlitchCore suites `#386`), Track 8 (Macabre renderer, AE2 `ScreenStyle`, `builtin/entity`, Sophisticated fallback `#387`), and Track 2 (Blueprint & legacy structure `.nbt` schema patcher `#388`).
- **NVIDIA NOCA 4-Rig QA & Live Server Verification:** Verified across `kay` (RTX 5090), `asus-rog`, `flyinguwu` (GTX 1060 6 GB), `nerv` (RTX 3070), and `drake` dedicated server (**20.000 TPS**, **1.886 ms/t** Overworld, `Done 9.876s`, **36** loaded dimensions).

## v1.0.23 — Distant Horizons 3.4.1 / SeedGen Fixes, G1GC #674 & Launcher Hardening — 2026-12-26

- **Distant Horizons `3.4.1` + SeedGen `0.9.1` + Bliss-Vulkan DH fixes (`#955`, `#959`–`#963`):** Eliminated coarse LOD cubes and sped up multiplayer LOD downloads, tuned DH defaults with disabled-by-default `config/seedgen.json` and idempotent launcher migration (`DistantHorizonsConfigMigration`), gated remaining unconditional SeedGen mixins, guarded DH zoom priority/season tint/Vulkan fallback, and fixed 4 P0 + 2 P1 DH shader defects in `OalgoCraft-Bliss-Vulkan`.
- **Worldgen difficulty deadlock & Wave 3–4 suite fixes (`#745`, `#918`–`#952`, `#1008`):** Prevented off-thread `ServerLevel.getCurrentDifficultyAt()` deadlocks during worldgen alongside Quark/ZeroCore/Spelunkery fixes, guarded orphan pending BlockEntities, repaired 299 structure NBTs, and guarded SophisticatedCore shutdown NPEs.
- **JVM & launchers (`#674`, `#753`, `#755`, `#984`):** Raised G1GC `InitiatingHeapOccupancyPercent` `50 -> 65` and `MaxHeapFreeRatio` `55 -> 60`, unclamped `ParallelGCThreads` on `<=8` logical CPUs, added `-Dmax.bg.threads=2`/`1`, built/tested the installer in CI, and hardened `launcher/` and `serverlauncher/` file-lock cleanup, SHA-256 verification, Watchdog, RCON, and stop handling.

## v1.0.24 — Wave-6 JEI/Suite Fixes, 16-Age Quest Audit & 16 GuideME Books — 2026-12-26

- **Wave-6 stabilization & JEI performance (`#985`–`#1006`, `#1012`, `#1013`, `#1017`):** Optimized Create, Create Dragons Plus, Tinkers, Malum, Occultism, JEED, and JER JEI plugins (`Starting JEI` `-14.2%`, Render-thread `Sending Runtime` `8.9x` faster); fixed Titanium/KubeJS off-thread tooltip races, mob `NonNullList.clear()` crashes, MoreCulling/SoundPhysics/JourneyMap/VS2/Blueprint/DH/worldgen defects, `AetherTitleScreen` `ModsButton`, and Vulkan `CubeMap` preload (`CubeMapPreloadMixin`).
- **16-Age quest & Codex audit (`#1010`):** Audited all 427 main Age quests (`1,385` emitted `.json5` quests, `6,199` Codex source quests), fixed `minecraft:ominous_bottle` Age 1 softlock, recipe/dependency/IT grammar defects, and added `guideme:guide` rewards to `a01_start`–`a16_start`.
- **16 bilingual chaptered GuideME Age books (`#1011`):** Added `age_01`–`age_16` (`116` EN + `116` IT = `232` pages) with custom icons and JSX boolean compliance.
- **Release (`#1018`):** Registered `patch_w6_iaf_bliss_iris_26_4.py` in `port/jar-patches.json` and bumped launcher to `1.0.24`.

## v1.0.25 — GuideME Age Books Polish & Strict Validator — 2026-12-26

- **GuideME polish & regression checks (`#1035`):** Updated `230/232` EN + `_it_it` pages across all 16 Age books to eliminate `1,607` raw internal quest keys, `231` raw `modid:id` strings in prose, `22` dev-jargon strings, `104` EN + `104` IT duplicate `item_ids:` `UniqueIndex` warnings, and `2,045` stray backtick spans; added 6 strict checks to `scripts/check_age_books.py` (`0` problems).
- **Release (`#1052`):** Bumped launcher to `1.0.25`.

## v1.0.26 — Asymmetric Day/Night Cycle & Live Deadlock Fix Distribution — 2026-12-26

- **Asymmetric day/night cycle (`#1054`):** Added `DayNightCycleConfig` and `DayNightCycleController` in `oalgocraft-core` for a **15-minute day / 5-minute night** Overworld cycle configured by `config/oalgocraft/day_night_cycle.json`.
- **Published worldgen deadlock & Vulkan `CubeMap` builds:** Distributed rebuilt `oalgocraft-core` (`ServerLevelDifficultyDeadlockMixin`), patched `Quark-Suite` (`patch_quark_forgotten_worldgen_deadlock_26_4.py`, `CHECK_OK 1/1`), and rebuilt `oalgocraft-client` (`CubeMapPreloadMixin`).
- **Release (`#1067`):** Bumped launcher to `1.0.26`. Verified CI `6/6` green, `check_age_books.py` `16 age(s), 0 problem(s)`, `ci_checks.py` `0 problem(s)`, `ci_coverage.py` `10719/10719`, and live dedicated server boot `Done (5.417s)!` with `0` ERRORs.

## Not verified in-game

See the README's *Testing status and limits*: a full unassisted survival playthrough through all 16 Ages, late-game boss balance tuning, claiming all quest rewards directly from the quest book, full AE2/RS autocrafting and Chemica/Power Grid/TFMG production lines, individual class skills in combat, voice casting with a microphone, and a full Italian-locale playthrough.
