# Resource unification (Almost Unified)

Many mods in the pack add the same material: eleven steel ingots, six iron dusts, five silver ingots. Almost Unified
picks one **target item** for each tag. Recipes, loot and JEI then use the target:

- Recipe outputs become the target item.
- Recipe inputs accept the whole tag, so items from other mods stay usable, also in existing worlds.
- Duplicate recipes, which are identical after unification, are removed.
- Loot tables (ore drops, mob drops, chests) give the target item.
- JEI no longer lists the replaced items.

Mods: Almost Unified 1.4.2 and its Immersive Engineering add-on 1.0.1. With the add-on, IE's own machines also give the
target items, including mineral deposits, Arc Furnace recycling and slag.

## The configuration is generated

`python scripts/gen_unify.py --dump <dump folder>` writes these files:
- `config/almostunified/placeholders.json`
- `config/almostunified/unification/materials.json` (metals)
- `config/almostunified/unification/minerals.json` (mineral dusts)

The input is a `/oalgocraft dump` of the pack: the item tags and item Ages. Don't edit these files by hand. Change the
lists in the script and run it again.

**Why it is generated: the Age lock.** Items of one tag can unlock in different Ages. Silver is an example: Eidolon
Age 7, Immersive Engineering Age 8, Occultism Age 13. If the target were a later item, a recipe the player can already
use would output an item that player can't hold yet. So every tag gets an explicit `priority_overrides` entry, chosen
like this:
1. the member with the **lowest Age**;
2. among those, an item that the Age quests or KubeJS name (bronze is `mekanism:ingot_bronze`, steel is
   `immersiveengineering:ingot_steel`, the signature items of Ages 4 and 6);
3. then the mod order in the script.

A recipe output can therefore only move to the same Age or an earlier one. `gen_unify.py --check` fails otherwise.

**What is unified.**
- Metals: ingots, nuggets, raw materials, storage blocks, raw storage blocks, dusts, plates, rods and gears.
- Minerals: dusts only (coal, charcoal, diamond, emerald, lapis, quartz, obsidian, sulfur, saltpeter, salt, fluorite,
  amethyst).
- In all: 120 tags. 265 items are folded into their target *(2026-12-14 baseline; current `gen_unify.py --check` on the MC 26.4 registry snapshot unifies **119 tags / 220 folded items**)*.

**Left alone, on purpose.**
- Ores. Ore blocks exist in the world and world generation unification is off. Spelunkery's stone variants and the
  Create/Meadow ore overrides stay as they are.
- Gems: mostly vanilla, and Goety's magic emerald shares the emerald tag.
- Wires: Power Grid places its `powergrid:wire` item in the world to connect machines.
- Items that only share a tag with a material (`IGNORED_ITEMS`):
  - Spelunkery magnetite (tagged as raw iron);
  - Big Cannons steel and bronze scrap;
  - TFMG rebar;
  - Epic Knights' steel plate (an armour part);
  - Oritech biosteel;
  - a decorative chiseled gold block.
- Create Metallurgy casting recipes (`IGNORED_RECIPE_TYPES`):
  - Unified, all 51 of them failed to load ("No key tag"), because their result must be a tag.
  - They keep their tag results. A casting table can still give, for example, `createnuclear:lead_ingot`, which still
    works in every recipe that takes lead.

## Checks

| Check | Result (2026-12-14, test server) |
|---|---|
| Targets Almost Unified chose vs `gen_unify.py` (its `[AutoHiding]` log) | 265 = 265, identical |
| Recipes | 62,263 -> 61,996 in the dump; 276 duplicates removed (8 of them Oritech machine recipes, which the dump does not list) |
| Outputs changed to the target | 541, none to a later Age |
| Recipes that stopped loading with Almost Unified | 0 (51 before the casting exclusion) |
| Removed recipes whose output no other recipe makes | 0 |
| Removed duplicates that were really different recipes (`check_duplicates`, members compared after mapping to targets) | 0 of 152 groups: 144 from the dump, the 8 Oritech grinder/pulverizer groups from their JSON (same input, output, count and time) |
| Loot (`loot spawn ... mine` with an iron pickaxe) | IE lead ore -> `eidolon_repraised:raw_lead`, Occultism silver ore -> `eidolon_repraised:raw_silver`, Mekanism tin ore -> `bronze:raw_tin` |
| JEI hiding on the client | 120 tags hidden (`logs/almostunified/almostunified.log` in singleplayer) |
| Almost Unified's own load time | 1.7 s per data load (its `overview.txt`) |
| Recipes that still output a replaced item | 25: Create Metallurgy casting, and 2 More Mekanism Processing niter recipes |
| New ERROR lines (server) | 4: Almost Unified reports Forbidden Arcanus' Stella Arcanum ore in two stone-variant tags. Harmless: ores are not unified |

`python scripts/gen_unify.py --compare _build/au_off_dump _build/au_on_dump --duplicates <server>/logs/almostunified/debug/duplicates.txt`
reruns the recipe and duplicate checks; the duplicates file is written with `"dump_duplicates": true` in
`config/almostunified/debug.json`. The two dumps
and boot logs come from `python scripts/au_measure.py off|on`; for `off`, take the two `almostunified*` jars out of
`_server/mods` first.

**Quests.** The Codex had 114 optional quests (101 Resources, 13 Workshop) asking for an item that no recipe or loot
gives any more, such as "Gather: Tin Ingot (Mekanism)". `python scripts/gen_codex.py --unify` removed them. The 205
quests that depended on them now depend on the target item's quest, or on their chapter entry. Icons and ingredient
lists name the target. The other quest keys are unchanged, so saved progress stays. The Codex had 7,056 quests at the time of that 2026-12-14 pass (as of `v1.0.26`, `quests/codex/` holds **6,199** source quests and `config/ftbquests/` emits **1,385** consolidated quests across 32 chapters).
A full Codex rebuild from a dump taken with Almost Unified skips the replaced items by itself: they carry the
`almostunified:hide` tag. The Age chapters needed no change.

## Memory: no measurable gain

Almost Unified doesn't remove items or blocks from the registries, so registry memory doesn't change. Item stacks,
block states and models make up most of the heap (see PERFORMANCE.md).

| Run | Live heap | Heap histogram | RSS | Start | JEI |
|---|---|---|---|---|---|
| Server, without | 3,444 MB | 3.42 GB | | 212 s | |
| Server, with | 3,455 MB | 3.42 GB | | 192 s | |
| Client 1, without | 6,985 MB | 6.67 GB | 12,582 MB | 365 s | 29.1 s |
| Client 2, without | 6,934 MB | 6.69 GB | 12,610 MB | 330 s | 30.4 s |
| Client 1, with | 6,781 MB | 6.71 GB | 12,647 MB | 329 s | 28.6 s |
| Client 2, with | 6,889 MB | 6.68 GB | 12,580 MB | 402 s | 35.1 s |
| Client 3, with | 6,976 MB | | 12,622 MB | 339 s | 28.8 s |
| Client 4, with | 6,667 MB | | 12,605 MB | 297 s | 30.2 s |
| Client 5, with | 6,963 MB | | 12,631 MB | 313 s | 30.0 s |

How the client was measured (`scripts/au_client_measure.py`):
- singleplayer, a fresh copy of the `RamBench` world, `-Xmx8G` with the launcher's flags;
- the values were read 60 s after JEI started, following two `jcmd GC.run`;
- one sample per run.

What the numbers say:
- Averages: live heap 6,960 MB without and 6,855 MB with; RSS 12,596 MB without and 12,617 MB with.
- The runs with the mod spread from 6,667 to 6,976 MB, across the runs without it, so the difference is within the
  noise.
- Start and JEI times vary from run to run by more than any effect of the mod.
- The gain is gameplay: one item per material, 276 fewer duplicate recipes, 265 fewer entries in JEI.

**Merging the jars was not done.**
- NeoForge's Jar-in-Jar already loads only one version of each bundled library. The scan of all 571 jars found 9 mods
  that are shipped both standalone and inside another jar, and every one of them loads once.
- No library is left over: every library in `mods/` is required by a mod.
- Every NeoForge jar has its own metadata, mixin configuration and module name, so a merged jar would not load
  reliably.
- A merged jar would no longer match the hash lock (`modlist.lock.json`), and most licenses forbid redistributing
  modified jars.
- The open zip files cost a few tens of MB at most.

As PERFORMANCE.md says, only removing mods lowers the memory floor.

## Seen during testing

One client start crashed while loading, in Create: Connected: "Duplicate client extensions registration for
create_connected:brass_chute".
- It happened in 1 of 6 starts with Almost Unified and in 0 of 2 starts without it.
- Almost Unified appears in that crash report only in the mod list, in none of the stack frames.
- The same start, repeated, and four more starts worked.
- The cause is unknown; it was not seen before this pass.
