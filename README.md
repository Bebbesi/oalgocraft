# OalgoCraft

> [!CAUTION]
> **PRIVATE LAN PACK — NOT PUBLIC, NOT FOR DISTRIBUTION**
>
> **This modpack is NOT public and will NOT be made public.** It is created solely for a private group of friends to play together on LAN. It is **not distributed** and **will not be distributed** anywhere.
>
> **AVVISO — PACK PRIVATO PER LAN, NON PUBBLICO E NON DISTRIBUITO**
>
> *Questo modpack **non è pubblico e non sarà pubblico**: è realizzato esclusivamente per un gruppo privato di amici per giocarci insieme in LAN e **non è né sarà distribuito**.*

OalgoCraft is a Minecraft 26.4 NeoForge pack built around sixteen Age chapters, survival and technology progression, exploration dimensions, and server-side item access rules.

## Install the client

1. Install Java 25 (required by Minecraft 26.4, see [INSTALL.md](documentation/INSTALL.md)) and Minecraft **26.4** with **NeoForge 26.4.0.32-beta** in your launcher. The port to 26.4 is in progress: [PORT_26_4.md](documentation/PORT_26_4.md) lists which mods are ready.
2. Create a fresh instance for that game and loader version, then close the launcher.
3. Extract `OalgoCraft-26.4-client.zip` into the instance's game directory so that `mods`, `config`, and `kubejs` sit directly inside it. Use a clean instance to avoid conflicting old configs.
4. Give the instance 8 GB of memory (10 GB for singleplayer) and start it. The PC needs about 2 GB of RAM more than
   that. The OalgoCraft Launcher has a memory slider (8 GB by default); use 10 GB for singleplayer. Details: [INSTALL.md](documentation/INSTALL.md).

For a dedicated server run `Start OalgoCraft Server.bat` from a clone of this repository: it opens OalgoCraft Server, a GPUcraft-based manager that installs NeoForge, the server-side mods and the pack files into `_dedicated/` and runs the server (headless or on Linux: `./start-server.sh`). Or use `OalgoCraft-26.4-server.zip` (server-side jars only, with tested `server.properties` and `user_jvm_args.txt` defaults). See [SERVER.md](documentation/SERVER.md).

## OalgoCraft Launcher

Run [Start OalgoCraft Launcher.bat](<Start OalgoCraft Launcher.bat>) to open the minimal Windows launcher. It starts the prepared `_client` installation, supports Microsoft and offline sign-in with one active account, and can check or restore local pack files. See [launcher/README.md](launcher/README.md) for requirements and behavior.

## The Ages

The player begins in Age 1, Primitive. Each Age has an FTB Quests chapter with mandatory and optional quests. The final quest depends on all mandatory quests for that chapter; completing it advances the player's server-side Age. FTB team progress advances online teammates, and the login check reconciles players who were offline when their team finished. Age 16's chapter unlocks the Singularity encounter, which requires the catalyst, all sixteen relics, and the Age 16 arena.

The 16 Age chapters contain **418 quests**. Next to them, the **Codex** adds 7,056 optional quests in 165 chapters, one chapter group per Age (7,474 quests in all), generated from the game's own registries: crafting quests that follow each mod's recipe tree, resources, a bestiary, an atlas of biomes and landmark structures. See [Quest authoring](documentation/QUESTS.md). Every Age ends with a mandatory boss quest (Ravager, Evoker, Elder Guardian, Yeti, Frostmaw, Wither, Wilden Chimera, Ferrous Wroughtnaut, Overgrown Colossus, Ender Dragon, Warden, Gatekeeper, Night Lich, Chaos Guardian, Ignis) and Age 16 ends with "The Singularity" (a 4000 HP Ender Guardian) summoned by the catalyst. The six custom dimensions are `oalgocraft:age07`, `age09`, `age13`, `age14`, `age15`, and `age16`; other Ages use dimensions supplied by the included mods.

## Progression systems

- `config/oalgocraft/ages.json` is the central item and dimension age map. Unmapped items use the configured Age 16 fallback.
- The core mod stores player Age in the server scoreboard objective `oalgo_age`, syncs it to the client, gates pickup/use/attack/block breaking/dimension travel, checks crafting output, blocks direct container clicks on locked stacks, ejects locked inventory stacks, masks names and tooltips, and hides future-age items in JEI.
- KubeJS adds 224 tools, weapons, and armor pieces, material items, Age relics, attunements, a guide, and the final catalyst. Textures are original pixel art generated from local templates.
- ComputerCraft is assigned to Age 11. Nourished is included with its nutrition HUD and five food groups enabled. Xaero's maps, Gravestone, and Nyf's Spiders are also in the mod selection.
- Classes: six classes (Warrior, Ranger, Mage, Rogue, Cleric, Artisan) with skill trees from Pufferfish's Skills; every finished Age grants 2 class points. See [CLASSES.md](documentation/CLASSES.md).
- The client mod draws the OalgoCraft title screen and plays the supplied `PEGI18.mp3` audio after conversion to Minecraft's supported Ogg format, once per client process.

## Maintaining the pack

- Read [Adding items and Age rules](documentation/ADDING_ITEMS.md) before assigning new items.
- Read [Quest authoring](documentation/QUESTS.md) before editing chapter content.
- [GEAR.md](documentation/GEAR.md) records item counts, tier design, and the KubeJS API checks.
- [CHANGELOG.md](documentation/CHANGELOG.md) records the current implementation.
- [UNIFICATION.md](documentation/UNIFICATION.md): Almost Unified gives every material one item. Its config is
  generated by `python scripts/gen_unify.py`, which keeps targets at the lowest Age. Rerun it, and
  `gen_codex.py --unify`, after adding a mod with new ingots, dusts or plates.
- Run `python scripts/validate_ages.py`, `python scripts/check_gear.py`, `python scripts/check_quest_content.py`, `python scripts/check_dimensions.py`, and `python scripts/check_deps.py mods` for offline checks.
- `python scripts/fetch_mods.py download` fetches and hash-checks every jar in `scripts/modlist.lock.json`. On a fresh
  Windows install Python can fail with `CERTIFICATE_VERIFY_FAILED` for `cdn.modrinth.com` until Windows has fetched
  that site's intermediate CA once; opening the site once (browser or `Invoke-WebRequest`) fixes it.
  Lock entries marked `"manual": true` are not on Modrinth and are never downloaded: put the jar into `mods/` by hand
  (the hash is still checked). Today that is only **Antique Atlas 8.0.1** (`Antique Atlas-1.21.1-8.0.1-NeoForge.jar`,
  from its CurseForge page); `fetch_mods.py download` stops with `MANUAL JAR MISSING` until it is there.
- Build the Java modules from `modsrc/oalgocraft-core` and `modsrc/oalgocraft-client`. `python scripts/package.py` assembles a fresh install archive without writing to the source `mods/` folder.

## Testing status and limits

Tested on 2026-12-12 with a dedicated server (offline mode, RCON) and the production NeoForge client from the official
installer, 411 jars, joining over the network. The whole setup was then rebuilt on a second Windows PC from official
downloads only (mods, NeoForge, Gradle, Minecraft) and the in-game tests below were run again there, with the same
results except where noted. Verified in-game:

- Server and client boot without KubeJS or OalgoCraft errors; 16 Ages, 267 item rules, 33 patterns, 8 tags, 205
  namespaces and 27 dimensions load, and the client receives the rules from the server.
- Title screen: OalgoCraft logo, background and buttons; the PEGI18 sound plays once per launch (log line).
- Item lock: a Diamond Pickaxe (Age 5) and a Bronze Sword (Age 4) given at Age 1 are ejected onto the ground (not
  deleted) and can't be picked back up; at Age 5 they stay. In a chest, a locked item shows **???** with "Requires the
  Iron Age", can't be taken, while an unlocked torch from the same chest can. JEI shows 104 pages at Age 1 and 853 at
  Age 16, updating live. Ejected stacks are marked never to despawn (`Age: -32768`).
- Crafting lock: at Age 1 a Cutting Board (Stone Age) appears as **???** in the crafting table result, but click,
  shift-click and Q all leave it there with the ingredients in the grid; at Age 2 the same craft works.
- Dimensions: the Nether is refused at Age 1 and allowed at Age 6; all six custom dimensions are reachable at Age 16;
  the attunement sigil carries the player to the Fractured Realm and back and lands them on solid ground.
- Quests: chapters, dependencies and translations load (776 objects, 1402 strings). Completing the Bronze Age
  prerequisites and handing in the relic raised the player from Age 4 to 5. The Age persisted across a server
  restart, and the login catch-up re-applied the Age from completed quests. The quest book opens in game with English
  titles and locked quests marked "Locked: uncompleted dependencies".
- All 16 boss entities used by the quests spawn; the final boss spawns with 4000 HP. Each mandatory boss can be reached
  at its own Age: their summon items and dimensions unlock by then, and `/locate` on the test world found every boss
  structure (Yeti hideout, Frostmaw, Wroughtnaut chamber, Colossus temple, ancient city, Lich tower, Starlight portal
  ruins with the Gatekeeper, Ignis' burning arena); Draconic Evolution's Chaos Island generated in the End at
  (10000, 0) alongside Nullscape and Enderscape. Overworld structures can be several kilometres away (the Colossus
  temple was 10.5 km out).
- Nutrition screen (J) and HUD with Fruits, Vegetables, Proteins, Grains, Dairy; Xaero's minimap and World Map (M);
  Jade; a death produced a Gravestone obituary and a death marker.
- Keybinds: on a fresh instance Default Options applied all 124 curated defaults and no two in-world actions share a
  key (`scripts/keybinds.py check`); in-game messages show the new keys ("Press ALT + V").
- Singleplayer: with 10 GB the integrated server opened the test world, JEI built in 30 s, and the player's Age was
  restored ("You have entered the Iron Age"). A new world made from the menu (Create World screen, Survival, Normal)
  was created in about 2 minutes and spawned the player in a forest with the starting quest book, the nutrition,
  thirst and mana HUDs and the minimap; the Age rules and quest unlocks loaded and JEI hid the 44,991 items locked at
  Age 1. The first chunks stall the integrated server for about 80 s (see below). On the second PC the same steps
  took about 30 s, with a 12 s stall.
- All 16 Ages in order (`scripts/progression_test.py`): every quest of every chapter was completed in dependency
  order, with the final quest of each chapter completed the way a player does it, by carrying its relic. The Age was
  checked after each of the 338 quests: it rose exactly once per chapter, at the final quest, from 1 to 16.
- Final ritual: the Singularity Catalyst is refused outside the Singularity arena and in the arena with 0 or 15
  relics; with all 16 it consumes the catalyst and the relics and summons the guardian (4,000 HP). Killed, it dropped
  a Singularity Core that never despawns, and the team's boss-victory quest completed. The player sees only "The
  Singularity guardian has awakened." A player who dies after finishing the last chapter can still use the catalyst
  after respawning (this was broken until the third pass; see below).
- Two players in one FTB party (dedicated server, two clients): the party was created from chat and the second
  player invited. When one member handed in the Primitive relic, both went from Age 1 to 2 at once, each with the
  "You have entered the Stone Age" message. With the second member logged out, the first finished the next chapter
  (Age 3) while the absent member's stored Age stayed 2; on logging back in the absent member was raised to the
  team's highest completed chapter.
- Fourth pass (second PC, `scripts/feature_test.py` with a client online): class points are added and reset and the
  skills screen opens; the natural spawn gate refuses later-Age hostile mobs near an Age 1 player and lets them spawn
  near a player of their Age; a force-loaded chunk ticks its entities with the player online and, since The Hordes'
  pause was turned off, also with nobody online. The Codex chapter groups and the 16 Age chapters render in the quest
  book, and every chapter grants 2 class points (1 to 33 over the progression test). Chemica, Power Grid and TFMG
  Community Edition boot on the server and the client, which joins.
- Automation: a vanilla Crafter (Age 1) crafted a Diamond Block (Age 5), and Create Deployers (Age 8) placed
  Cobblestone and Andesite Casing (Ages 2 and 8) for an Age 1 player. The Age 1 player still couldn't pick the
  Diamond Block up, and a Diamond Chestplate put on them by a dispenser was ejected on the next tick (kept, never
  despawns). See *Known limits* in [ITEM_RESTRICTIONS.md](documentation/ITEM_RESTRICTIONS.md).
- Fifth pass (second PC, 446 jars, then 449 with Bronze, Create: Bionics and Nature's Aura, and 450 with Iron's Spells: Incantation): a locked item put in a Curios slot (Engineer's Goggles in the head slot at Age 1)
  is dropped on the ground and the slot left empty; tooltip borders take the item's Age colour; the quest book opens
  with the OalgoCraft theme; the Mekanism add-ons, the bridge recipes and the Spelunkery data load with no new
  errors (20 Spelunkery crushing recipes; crushing a diamond ore gives rough diamonds); JEI loads every plugin with no
  errors (starting JEI took 20–23 s with one client); Incantation's speech library and English model load on the client (voice casting itself was not tried: the test PC has no microphone); the food-group panel only appears when a group runs low, at 60% size; the server ran a 35,000-block force-loaded test grid with a
  player in it at about 28 ms a tick, with a flat live heap of 2.4 GB.

Problems found and fixed while testing: server crash from a core mixin, a fatal KubeJS startup error, quest
dependencies and translations not loading, JEI re-showing locked items, clients kicked with "Timed out" during the
first JEI build and with "Flying is not enabled", the sigil dropping players into the void, 14 keybind collisions,
missing biome names, and the title layout. In the second pass: a server watchdog crash during a login (first-chunk
stall plus `/reload`; `max-tick-time` is now 180 s), clients still kicked when JEI took over 2 minutes (the grace is
now 300 s), a client log growing by 20 errors a second (Effortless Building's unbound radial-menu key, now Right
Ctrl), 867 broken JEI recipes (a missing Technomancy upgrade-orb type), three broken data files (Hexerei willow vines
loot, Create Deco placard and Malum grim talc milling recipes), and Open Parties and Claims ignoring FTB parties (it
pointed at two mods that aren't installed). In the third pass, on the second PC: dying after finishing the last
chapter locked the catalyst ("Complete the Age of Singularity chapter") until the player logged out and back in. In
the fourth pass: The Hordes froze the whole world while nobody was online, and Chemica broke 11 of Create's
ore-crushing recipes and one of its own. In the fifth pass: a server crash from a half-placed Species egg, an
out-of-memory crash on a 6 GB heap (the minimum is now 8 GB), three JEI plugins failing at every start, and
Spelunkery's 1.21 port never applying its ore-processing data. Details are in [CHANGELOG.md](documentation/CHANGELOG.md).

Checked and left as they are (log noise, no effect on play): loot tables and recipes of mods that aren't installed or
of blocks those mods don't register (CTOV's Wares warehouses, Railways tracks for other mods, Cataclysm Spellbooks'
disabled items); vanilla plank and wooden tool recipes that No Tree Punching removes on purpose (planks come from
logs with any axe, and the Flint Axe is Age 1); Spelunkery's 111 "No value present" warnings (its overrides are now
shipped as data, see the changelog); ten blocks that EnderIO and Forbidden Arcanus deliberately disable (unfinished
content behind feature flags); 14 Dramatic Doors variants with no recipe; and two mixin overwrite conflicts
(Lithium and ModernFix patch the same methods; Amendments and Iron's Spellbooks the same lectern sync).

Known behaviour to expect:
- The first chunks generated after a start or `/reload` block the server for 30–80 s (Biolith indexing the biome
  features of this many worldgen mods). The dedicated server ships `max-tick-time=180000`; singleplayer only logs it.
- The client used to crash while loading if its window had no size (minimised, or the PC's screen locked or
  disconnected). The client mod now prevents the "Window 0x0 size out of bounds" error; on the PC where it happened
  the game reaches the title screen. Playing after such a start is untested.
- On joining, the client builds JEI for 30 s to over 2 minutes and is frozen meanwhile. The player is still in the
  world: in testing a player who joined at night was killed by a zombie before JEI finished.
- Quests completed with FTB Quests' admin command `change_progress` don't raise the Age right away; it is applied at
  the member's next login. Quests completed in play raise it immediately.
- The spawn gate only stops natural spawns. Mobs that a mod spawns itself as "summoned" still appear at any Age:
  Born in Chaos's maggots from dying zombies and its baby spiders were seen near an Age 1 player (gamerules
  `maggotsAppearance` and `babySpiderSpawn` turn them off). Spawners, structures and events are not gated either.

Not tested: playing through the Ages in survival (the progression test completes the prerequisite quests with the
admin command, so their tasks weren't played), boss fights other than killing the final boss with a command, and boss
balance (each 500-damage hit takes about 7 of the guardian's 4,000 HP, so killing it takes minutes of uninterrupted
hits); claiming quest rewards from the quest book, including the Age 16 catalyst reward; locked items in Accessories'
cosmetic slots (its normal slots and Curios slots are tested); AE2 and Refined Storage autocrafting and pipes;
Mekanism machines in play, and the 7 bridge recipes into Mekanism through its Rotary Condensentrator (the 8 Create
mixer bridges out of Mekanism ran on the test server, in a rig built with commands, not with pipes and machines a
player built); Spelunkery's stone-variant ore generation (Let's
Do Meadow and Create override it); voice chat and Incantation's voice casting with a microphone; the release archives installed on a clean PC or with the
OalgoCraft Launcher; a dedicated server on another machine or OS; Chemica, Power Grid and TFMG machines in play
(only their loading and recipes were checked); individual class skills in combat; and the Codex and quest text in
Italian in game.
