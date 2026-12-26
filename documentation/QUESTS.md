# Quest authoring

Quest sources are the sixteen JSON files in `quests/content/age_01.json` through `age_16.json` (**427** main Age quests), generated from `scripts/gen_quests.py`. The generated runtime files are JSON5 in `config/ftbquests/quests/chapters/` (**32** chapters: 16 Age + 16 Codex, **1,385** emitted quests total) and `config/ftbquests/quests/lang/{en_us,it_it}/oalgocraft.json5`.

Each Age chapter (`01_primitive` .. `16_singularity`) has a hexagon entry quest (which also grants that Age's **bilingual GuideME Age book** `age_01`–`age_16`), a planar left-to-right tree of Age-specific mandatory and optional quests with balanced non-mirror rewards and full EN/IT titles, subtitles, descriptions, and task labels, an Age boss (`gear` shape), and an octagon chapter seal (`aNN_complete`, `hide_dependency_lines: true`). Finishing the seal advances the whole team to the next Age via FTB Teams and `config/oalgocraft/age_unlock_quests.json`.

To regenerate quest content:

1. Edit `scripts/gen_quests.py` (or `quests/content/age_NN.json` when inspecting content).
2. Run `python scripts/gen_quests.py` to regenerate the 16 Age chapters, 16 consolidated Codex chapters, `chapter_groups.json5`, `data.json5`, EN/IT lang files, and `config/oalgocraft/age_unlock_quests.json`.
3. Run `python scripts/check_quest_content.py --strict-warnings` to verify IDs, dependencies, reachability, Age assignments, and text safety.
4. Run `python scripts/check_age_books.py` to validate all 16 bilingual GuideME Age books (`232` EN/IT pages under `kubejs/assets/oalgocraft/guides/oalgocraft/age_01..16`).
5. Run `python scripts/gen_docs.py` to refresh `documentation/AGES.md`.

All relic tasks are non-consuming so players retain relics for the Age 16 Singularity seal.

## The Codex (consolidated optional compendiums)

Alongside the 16 ungrouped Age chapters, `scripts/gen_codex.py` maintains **6,199** source quests in `quests/codex/` and emits **16 curated optional chapters** organized into **4 collapsible Chapter Groups** (instead of 167 fragmented per-mod chapters):

| Group | Chapters | Content |
|---|---|---|
| Mod Compendium | 8 themed Era chapters | Curated craftable highlights ranked for gameplay relevance |
| Resources & Materials | 2 chapters (Ages 1–8, 9–16) | Essential ores, ingots, gems, and alloys |
| Bestiary | 2 chapters (Ages 1–8, 9–16) | All 41 bosses (`gear` shape) and iconic hostile creatures |
| Exploration & Atlas | 4 chapters (Atlas I–II, Landmarks I–II) | Curated biomes and major dungeons/structures |

Each Age section inside a Codex chapter starts with an Age-gated `hexagon` anchor depending on `aNN_start`, laying out optional quests in neat horizontal shelves with `spacing = 2.0` and hidden fan-out lines (`0` overlaps, `0` crossings). Every Codex quest provides valid MC 26.4 IDs cross-checked against `ci/registry/`, EN/IT titles, subtitles, descriptions, task titles, and scaled XP rewards.

To rebuild raw Codex data from a fresh server dump:

1. Run `/oalgocraft dump` on a test server and copy `_server/oalgocraft_dump/*` into `_build/registry/`.
2. Run `python scripts/lang_names.py`.
3. Run `python scripts/gen_codex.py` to rebuild and validate `quests/codex/codex_NN.json`.
4. Run `python scripts/gen_quests.py` to emit the consolidated Codex and Age chapters together.
