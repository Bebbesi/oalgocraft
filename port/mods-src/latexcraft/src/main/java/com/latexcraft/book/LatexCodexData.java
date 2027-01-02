package com.latexcraft.book;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/**
 * Pure-Java content catalog for The Latex Codex ({@code latexcraft:latex_codex}) — Codex V4 Omega
 * Masterwork Edition: 26 chapters (18 Classic Volume I + 8 Omega V4 Volume II), 78 double-page
 * spreads (156 pages), and 20 real crafting grids matching the mod's JSON recipes verbatim.
 *
 * <p>Zero Minecraft client references — safe for dedicated servers and headless JUnit tests.
 */
public final class LatexCodexData {

    /** Classic Volume I chapter count (Chapters I–XVIII, 9-left / 9-right bookmark spine). */
    public static final int CLASSIC_CHAPTER_COUNT = 18;

    /** Maximum chapter rows displayed per interactive Table of Contents tab page. */
    public static final int TOC_MAX_ROWS_PER_PAGE = 9;

    /** Chapter metadata rendered as a left-edge bookmark tab and clickable TOC entry. */
    public record Chapter(
            String id,
            String iconItemId,
            int accentRgb,
            String titleKey,
            String subtitleKey,
            int firstSpreadIndex
    ) {}

    /** Verbatim 3×3 crafting recipe grid rendered with live ItemStacks and hover tooltips. */
    public record RecipeGrid(
            List<String> slots9,
            String resultItemId,
            int resultCount,
            String labelKey
    ) {
        public RecipeGrid {
            if (slots9 == null || slots9.size() != 9) {
                throw new IllegalArgumentException("RecipeGrid requires exactly 9 slots");
            }
            if (resultItemId == null || resultItemId.isBlank()) {
                throw new IllegalArgumentException("RecipeGrid requires a non-blank resultItemId");
            }
            if (resultCount < 1) {
                throw new IllegalArgumentException("RecipeGrid resultCount must be >= 1");
            }
            slots9 = Collections.unmodifiableList(new ArrayList<>(slots9));
        }
    }

    /** Single rendered page inside an open double-page spread. */
    public record PageSpec(
            String titleKey,
            String bodyKey,
            RecipeGrid recipe,
            List<String> showcaseItems,
            String tipKey,
            boolean interactiveToc
    ) {
        public PageSpec {
            showcaseItems = showcaseItems == null ? List.of() : List.copyOf(showcaseItems);
        }
    }

    /** Double-page spread (left page + right page). */
    public record Spread(
            int index,
            String chapterId,
            PageSpec left,
            PageSpec right
    ) {}

    private static final String EMPTY = "";

    private static final List<Chapter> CHAPTERS = List.of(
            new Chapter("intro",        "latexcraft:latex_codex",                  0xD63E88, "codex.latexcraft.ch.intro.title",        "codex.latexcraft.ch.intro.sub",        0),
            new Chapter("extraction",   "latexcraft:vulcanizer",                   0x64DCF5, "codex.latexcraft.ch.extraction.title",   "codex.latexcraft.ch.extraction.sub",   2),
            new Chapter("wearables",    "latexcraft:latex_harness",                0xB088FF, "codex.latexcraft.ch.wearables.title",    "codex.latexcraft.ch.wearables.sub",    4),
            new Chapter("arsenal",      "latexcraft:rubber_rope_launcher",         0xFF6262, "codex.latexcraft.ch.arsenal.title",      "codex.latexcraft.ch.arsenal.sub",      6),
            new Chapter("apparatus",    "latexcraft:latex_vacbed",                 0xFFB84D, "codex.latexcraft.ch.apparatus.title",    "codex.latexcraft.ch.apparatus.sub",    8),
            new Chapter("prison",       "latexcraft:padded_cell_wall",             0x5EE69C, "codex.latexcraft.ch.prison.title",       "codex.latexcraft.ch.prison.sub",       11),
            new Chapter("dimension",    "latexcraft:vulcanized_portal_frame",      0xE882FF, "codex.latexcraft.ch.dimension.title",    "codex.latexcraft.ch.dimension.sub",    12),
            new Chapter("boss",         "latexcraft:processed_latex_orb",          0xFFE27A, "codex.latexcraft.ch.boss.title",         "codex.latexcraft.ch.boss.sub",         18),
            new Chapter("architecture",  "latexcraft:rose_neon_tube",               0xFF52B8, "codex.latexcraft.ch.architecture.title",  "codex.latexcraft.ch.architecture.sub",  20),
            new Chapter("caverns",       "latexcraft:containment_monitor_terminal", 0x46E6C8, "codex.latexcraft.ch.caverns.title",       "codex.latexcraft.ch.caverns.sub",       23),
            new Chapter("abyssal_fauna", "latexcraft:latex_manta_ray_spawn_egg",    0x36D9F5, "codex.latexcraft.ch.abyssal_fauna.title", "codex.latexcraft.ch.abyssal_fauna.sub", 27),
            new Chapter("sovereigns",    "latexcraft:sovereign_abyssal_crown",      0xF5B841, "codex.latexcraft.ch.sovereigns.title",    "codex.latexcraft.ch.sovereigns.sub",    29),
            new Chapter("megadungeons",            "latexcraft:architect_prime_core",      0xE056FD, "codex.latexcraft.ch.megadungeons.title",            "codex.latexcraft.ch.megadungeons.sub",            32),
            new Chapter("relics_and_decor",                  "latexcraft:crimson_seraph_halo",         0xFF477E, "codex.latexcraft.ch.relics_and_decor.title",                  "codex.latexcraft.ch.relics_and_decor.sub",                  34),
            new Chapter("living_world_and_relics",           "latexcraft:obsidian_sovereign_throne",   0x52F2A8, "codex.latexcraft.ch.living_world_and_relics.title",           "codex.latexcraft.ch.living_world_and_relics.sub",           37),
            new Chapter("apex_sovereigns_and_alchemy",       "latexcraft:sovereign_summon_altar",      0xFF9F43, "codex.latexcraft.ch.apex_sovereigns_and_alchemy.title",       "codex.latexcraft.ch.apex_sovereigns_and_alchemy.sub",       40),
            new Chapter("primordial_sovereigns_and_monuments","latexcraft:archon_eclipse_halo",         0x38E8FF, "codex.latexcraft.ch.primordial_sovereigns_and_monuments.title","codex.latexcraft.ch.primordial_sovereigns_and_monuments.sub",43),
            new Chapter("centennial_arsenal_and_gallery",    "latexcraft:archon_eclipse_scythe",       0xFF6BE6, "codex.latexcraft.ch.centennial_arsenal_and_gallery.title",    "codex.latexcraft.ch.centennial_arsenal_and_gallery.sub",    52),
            // Volume II — Codex V4 Omega Expansion (Chapters XIX–XXVI, symmetric 4-left / 4-right bookmark spine)
            new Chapter("omega_dimension",                   "latexcraft:molten_latex_bucket",                  0xFF4B2B, "codex.latexcraft.ch.omega_dimension.title",                   "codex.latexcraft.ch.omega_dimension.sub",                   60),
            new Chapter("omega_ores_minerals",               "latexcraft:aether_elastomer_ingot",               0x34E8B8, "codex.latexcraft.ch.omega_ores_minerals.title",               "codex.latexcraft.ch.omega_ores_minerals.sub",               62),
            new Chapter("omega_machines",                    "latexcraft:industrial_vulcanizer",                0xF5A623, "codex.latexcraft.ch.omega_machines.title",                    "codex.latexcraft.ch.omega_machines.sub",                    65),
            new Chapter("omega_fauna",                       "latexcraft:v3_luminous_manta_ray_spawn_egg",      0x2BE4FF, "codex.latexcraft.ch.omega_fauna.title",                       "codex.latexcraft.ch.omega_fauna.sub",                       67),
            new Chapter("omega_weapons_gear",                "latexcraft:v3_omega_boss_locator_compass",        0xFF427A, "codex.latexcraft.ch.omega_weapons_gear.title",                "codex.latexcraft.ch.omega_weapons_gear.sub",                70),
            new Chapter("omega_bosses_arenas",               "latexcraft:v3_obsidian_leviathan_heart",          0xFFB830, "codex.latexcraft.ch.omega_bosses_arenas.title",               "codex.latexcraft.ch.omega_bosses_arenas.sub",               72),
            new Chapter("omega_fbx_goo",                     "latexcraft:tactical_gas_mask",                    0xC864FF, "codex.latexcraft.ch.omega_fbx_goo.title",                     "codex.latexcraft.ch.omega_fbx_goo.sub",                     75),
            new Chapter("omega_atlas_craft",                 "latexcraft:v3_decor_crystal_resonance_bell",      0x5AE69C, "codex.latexcraft.ch.omega_atlas_craft.title",                 "codex.latexcraft.ch.omega_atlas_craft.sub",                 77)
    );

    // 20 exact recipes matching src/main/resources/data/latexcraft/recipe/*.json
    private static final RecipeGrid REC_LATEX_TAP = new RecipeGrid(
            List.of(
                    EMPTY,                   "minecraft:iron_ingot",  "minecraft:iron_ingot",
                    "minecraft:iron_nugget", "minecraft:iron_ingot",  "minecraft:oak_planks",
                    EMPTY,                   EMPTY,                   "minecraft:oak_planks"
            ),
            "latexcraft:latex_tap", 1, "codex.latexcraft.rec.latex_tap"
    );

    private static final RecipeGrid REC_LATEX_VAT = new RecipeGrid(
            List.of(
                    "minecraft:iron_ingot", EMPTY,                    "minecraft:iron_ingot",
                    "minecraft:iron_ingot", EMPTY,                    "minecraft:iron_ingot",
                    "minecraft:iron_ingot", "minecraft:copper_ingot", "minecraft:iron_ingot"
            ),
            "latexcraft:latex_vat", 1, "codex.latexcraft.rec.latex_vat"
    );

    private static final RecipeGrid REC_VULCANIZER = new RecipeGrid(
            List.of(
                    "minecraft:iron_ingot", "minecraft:bucket",       "minecraft:iron_ingot",
                    "minecraft:redstone",   "minecraft:furnace",      "minecraft:redstone",
                    "minecraft:iron_ingot", "minecraft:copper_ingot", "minecraft:iron_ingot"
            ),
            "latexcraft:vulcanizer", 1, "codex.latexcraft.rec.vulcanizer"
    );

    private static final RecipeGrid REC_CATSUIT_CHEST = new RecipeGrid(
            List.of(
                    "latexcraft:latex_sheet", EMPTY,                    "latexcraft:latex_sheet",
                    "latexcraft:latex_sheet", "latexcraft:latex_strap", "latexcraft:latex_sheet",
                    "latexcraft:latex_sheet", "latexcraft:latex_sheet", "latexcraft:latex_sheet"
            ),
            "latexcraft:latex_catsuit_chest", 1, "codex.latexcraft.rec.catsuit_chest"
    );

    private static final RecipeGrid REC_HARNESS = new RecipeGrid(
            List.of(
                    "latexcraft:latex_strap", EMPTY,                   "latexcraft:latex_strap",
                    EMPTY,                    "latexcraft:steel_ring", EMPTY,
                    "latexcraft:latex_strap", "latexcraft:latex_strap","latexcraft:latex_strap"
            ),
            "latexcraft:latex_harness", 1, "codex.latexcraft.rec.harness"
    );

    private static final RecipeGrid REC_GAS_MASK = new RecipeGrid(
            List.of(
                    "latexcraft:latex_sheet",      "latexcraft:latex_sheet",      "latexcraft:latex_sheet",
                    "minecraft:tinted_glass",      "latexcraft:vulcanized_rubber","minecraft:tinted_glass",
                    "latexcraft:filter_cartridge", "latexcraft:steel_ring",       "latexcraft:filter_cartridge"
            ),
            "latexcraft:gas_mask", 1, "codex.latexcraft.rec.gas_mask"
    );

    private static final RecipeGrid REC_ROPE_LAUNCHER = new RecipeGrid(
            List.of(
                    "latexcraft:rubber_steel_ingot", "latexcraft:rubber_steel_ingot", "latexcraft:latex_strap",
                    "latexcraft:latex_leash",        "latexcraft:vulcanized_rubber",  "latexcraft:vulcanized_rubber",
                    "latexcraft:rubber_steel_ingot", EMPTY,                           "latexcraft:latex_strap"
            ),
            "latexcraft:rubber_rope_launcher", 1, "codex.latexcraft.rec.rope_launcher"
    );

    private static final RecipeGrid REC_CHAIN_BOLAS = new RecipeGrid(
            List.of(
                    "latexcraft:latex_goo_ball",     EMPTY,                   "latexcraft:latex_goo_ball",
                    EMPTY,                           "latexcraft:steel_ring", EMPTY,
                    "latexcraft:rubber_steel_ingot", "minecraft:iron_chain",  "latexcraft:rubber_steel_ingot"
            ),
            "latexcraft:chain_bolas", 1, "codex.latexcraft.rec.chain_bolas"
    );

    private static final RecipeGrid REC_VACBED = new RecipeGrid(
            List.of(
                    "latexcraft:latex_sheet",        "latexcraft:black_latex_block", "latexcraft:latex_sheet",
                    "latexcraft:vulcanized_rubber",  "latexcraft:padded_latex_block","latexcraft:vulcanized_rubber",
                    "latexcraft:rubber_steel_ingot", "latexcraft:vulcanized_rubber", "latexcraft:rubber_steel_ingot"
            ),
            "latexcraft:latex_vacbed", 1, "codex.latexcraft.rec.vacbed"
    );

    private static final RecipeGrid REC_ST_ANDREWS_CROSS = new RecipeGrid(
            List.of(
                    "latexcraft:steel_ring",         EMPTY,                           "latexcraft:latex_strap",
                    "latexcraft:rubber_steel_ingot", "latexcraft:black_latex_block",  "latexcraft:rubber_steel_ingot",
                    "latexcraft:latex_strap",        EMPTY,                           "latexcraft:steel_ring"
            ),
            "latexcraft:st_andrews_cross", 1, "codex.latexcraft.rec.st_andrews_cross"
    );

    private static final RecipeGrid REC_TANK_SMALL = new RecipeGrid(
            List.of(
                    "latexcraft:rubber_steel_ingot", "minecraft:glass",              "latexcraft:rubber_steel_ingot",
                    "minecraft:glass",               "latexcraft:latex_vat",         "minecraft:glass",
                    "latexcraft:rubber_steel_ingot", "latexcraft:vulcanized_rubber", "latexcraft:rubber_steel_ingot"
            ),
            "latexcraft:latex_tank_small", 1, "codex.latexcraft.rec.tank_small"
    );

    private static final RecipeGrid REC_SHOWER = new RecipeGrid(
            List.of(
                    "latexcraft:rubber_steel_ingot", "latexcraft:rubber_steel_ingot", "latexcraft:rubber_steel_grate",
                    "latexcraft:rubber_steel_ingot", "latexcraft:latex_tap",          EMPTY,
                    "latexcraft:rubber_steel_ingot", "latexcraft:vulcanized_rubber",  EMPTY
            ),
            "latexcraft:latex_shower", 1, "codex.latexcraft.rec.shower"
    );

    private static final RecipeGrid REC_PET_BOWL = new RecipeGrid(
            List.of(
                    EMPTY,                           EMPTY,                          EMPTY,
                    "latexcraft:rubber_steel_ingot", EMPTY,                          "latexcraft:rubber_steel_ingot",
                    "latexcraft:rubber_steel_ingot", "latexcraft:vulcanized_rubber", "latexcraft:rubber_steel_ingot"
            ),
            "latexcraft:pet_bowl", 1, "codex.latexcraft.rec.pet_bowl"
    );

    private static final RecipeGrid REC_PORTAL_FRAME = new RecipeGrid(
            List.of(
                    "minecraft:obsidian",           "latexcraft:vulcanized_rubber",  "minecraft:obsidian",
                    "latexcraft:vulcanized_rubber", "latexcraft:rubber_steel_block", "latexcraft:vulcanized_rubber",
                    "minecraft:obsidian",           "latexcraft:vulcanized_rubber",  "minecraft:obsidian"
            ),
            "latexcraft:vulcanized_portal_frame", 4, "codex.latexcraft.rec.portal_frame"
    );

    private static final RecipeGrid REC_ROSE_CRYSTAL_SPIRE = new RecipeGrid(
            List.of(
                    EMPTY,                            "minecraft:glowstone_dust",         EMPTY,
                    "latexcraft:crimson_resin_stone", "latexcraft:obsidian_latex_crystal","latexcraft:crimson_resin_stone",
                    EMPTY,                            "latexcraft:crimson_resin_stone",   EMPTY
            ),
            "latexcraft:rose_crystal_spire", 2, "codex.latexcraft.rec.rose_crystal_spire"
    );

    private static final RecipeGrid REC_ROSE_LIGHT_STRIP = new RecipeGrid(
            List.of(
                    "latexcraft:rubber_steel_ingot", "latexcraft:rose_crystal_spire", "latexcraft:rubber_steel_ingot",
                    "latexcraft:containment_glass",  "latexcraft:rose_crystal_spire", "latexcraft:containment_glass",
                    "latexcraft:rubber_steel_ingot", "latexcraft:vulcanized_rubber",  "latexcraft:rubber_steel_ingot"
            ),
            "latexcraft:cell_light_strip", 6, "codex.latexcraft.rec.rose_light_strip"
    );

    private static final RecipeGrid REC_ROSE_NEON_TUBE = new RecipeGrid(
            List.of(
                    EMPTY,                "latexcraft:rubber_steel_ingot", EMPTY,
                    "minecraft:pink_dye", "latexcraft:cell_light_strip",   "minecraft:pink_dye",
                    EMPTY,                "latexcraft:rubber_steel_ingot", EMPTY
            ),
            "latexcraft:rose_neon_tube", 4, "codex.latexcraft.rec.rose_neon_tube"
    );

    private static final RecipeGrid REC_SPECIMEN_JAR = new RecipeGrid(
            List.of(
                    EMPTY,                          "latexcraft:rubber_steel_ingot",     EMPTY,
                    "latexcraft:containment_glass", "latexcraft:obsidian_latex_crystal", "latexcraft:containment_glass",
                    EMPTY,                          "latexcraft:rubber_steel_ingot",     EMPTY
            ),
            "latexcraft:latex_specimen_jar", 2, "codex.latexcraft.rec.specimen_jar"
    );

    private static final RecipeGrid REC_PRESSURIZED_PIPE = new RecipeGrid(
            List.of(
                    "latexcraft:rubber_steel_ingot", "latexcraft:steel_ring", "latexcraft:rubber_steel_ingot",
                    "latexcraft:black_latex_block",  EMPTY,                   "latexcraft:black_latex_block",
                    "latexcraft:rubber_steel_ingot", "latexcraft:steel_ring", "latexcraft:rubber_steel_ingot"
            ),
            "latexcraft:pressurized_latex_pipe", 6, "codex.latexcraft.rec.pressurized_pipe"
    );

    private static final RecipeGrid REC_MONITOR_TERMINAL = new RecipeGrid(
            List.of(
                    "latexcraft:rubber_steel_ingot", "latexcraft:containment_glass",      "latexcraft:rubber_steel_ingot",
                    "minecraft:redstone",            "latexcraft:cell_light_strip",       "minecraft:redstone",
                    "latexcraft:rubber_steel_ingot", "latexcraft:reinforced_prison_wall", "latexcraft:rubber_steel_ingot"
            ),
            "latexcraft:containment_monitor_terminal", 1, "codex.latexcraft.rec.monitor_terminal"
    );

    private static final List<Spread> SPREADS = List.of(
            // Spread 0 — Ch. I: Welcome + Interactive Index
            new Spread(0, "intro",
                    new PageSpec(
                            "codex.latexcraft.s0.l.title",
                            "codex.latexcraft.s0.l.body",
                            null,
                            List.of("latexcraft:latex_codex", "minecraft:book", "minecraft:black_dye", "minecraft:iron_nugget", "latexcraft:raw_latex_bottle"),
                            "codex.latexcraft.s0.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s0.r.title",
                            "codex.latexcraft.s0.r.body",
                            null,
                            List.of(),
                            "codex.latexcraft.s0.r.tip",
                            true
                    )
            ),
            // Spread 1 — Ch. I: Core Materials + Optional Integrations
            new Spread(1, "intro",
                    new PageSpec(
                            "codex.latexcraft.s1.l.title",
                            "codex.latexcraft.s1.l.body",
                            null,
                            List.of("latexcraft:raw_latex_bottle", "latexcraft:latex_sheet", "latexcraft:vulcanized_rubber", "latexcraft:rubber_steel_ingot", "latexcraft:latex_goo_ball", "latexcraft:steel_ring"),
                            "codex.latexcraft.s1.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s1.r.title",
                            "codex.latexcraft.s1.r.body",
                            null,
                            List.of("latexcraft:gas_mask", "latexcraft:latex_collar", "latexcraft:vulcanizer", "latexcraft:latex_leash"),
                            "codex.latexcraft.s1.r.tip",
                            false
                    )
            ),
            // Spread 2 — Ch. II: Tap + Vat
            new Spread(2, "extraction",
                    new PageSpec(
                            "codex.latexcraft.s2.l.title",
                            "codex.latexcraft.s2.l.body",
                            REC_LATEX_TAP,
                            List.of(),
                            "codex.latexcraft.s2.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s2.r.title",
                            "codex.latexcraft.s2.r.body",
                            REC_LATEX_VAT,
                            List.of(),
                            "codex.latexcraft.s2.r.tip",
                            false
                    )
            ),
            // Spread 3 — Ch. II: Vulcanizer + Animated Fluids
            new Spread(3, "extraction",
                    new PageSpec(
                            "codex.latexcraft.s3.l.title",
                            "codex.latexcraft.s3.l.body",
                            REC_VULCANIZER,
                            List.of(),
                            "codex.latexcraft.s3.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s3.r.title",
                            "codex.latexcraft.s3.r.body",
                            null,
                            List.of("latexcraft:liquid_latex_bucket", "latexcraft:black_liquid_latex_bucket", "latexcraft:white_liquid_latex_bucket", "latexcraft:liquid_goo_bucket"),
                            "codex.latexcraft.s3.r.tip",
                            false
                    )
            ),
            // Spread 4 — Ch. III: Catsuit + Harness
            new Spread(4, "wearables",
                    new PageSpec(
                            "codex.latexcraft.s4.l.title",
                            "codex.latexcraft.s4.l.body",
                            REC_CATSUIT_CHEST,
                            List.of(),
                            "codex.latexcraft.s4.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s4.r.title",
                            "codex.latexcraft.s4.r.body",
                            REC_HARNESS,
                            List.of(),
                            "codex.latexcraft.s4.r.tip",
                            false
                    )
            ),
            // Spread 5 — Ch. III: Gas Masks + Collars/Leash/Exosuit
            new Spread(5, "wearables",
                    new PageSpec(
                            "codex.latexcraft.s5.l.title",
                            "codex.latexcraft.s5.l.body",
                            REC_GAS_MASK,
                            List.of(),
                            "codex.latexcraft.s5.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s5.r.title",
                            "codex.latexcraft.s5.r.body",
                            null,
                            List.of("latexcraft:latex_collar", "latexcraft:reinforced_collar", "latexcraft:latex_leash", "latexcraft:rubber_steel_helmet", "latexcraft:rubber_steel_chestplate", "latexcraft:rubber_steel_boots"),
                            "codex.latexcraft.s5.r.tip",
                            false
                    )
            ),
            // Spread 6 — Ch. IV: Rope Launcher + Chain Bolas
            new Spread(6, "arsenal",
                    new PageSpec(
                            "codex.latexcraft.s6.l.title",
                            "codex.latexcraft.s6.l.body",
                            REC_ROPE_LAUNCHER,
                            List.of(),
                            "codex.latexcraft.s6.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s6.r.title",
                            "codex.latexcraft.s6.r.body",
                            REC_CHAIN_BOLAS,
                            List.of(),
                            "codex.latexcraft.s6.r.tip",
                            false
                    )
            ),
            // Spread 7 — Ch. IV: Melee + Traps/Sprayer
            new Spread(7, "arsenal",
                    new PageSpec(
                            "codex.latexcraft.s7.l.title",
                            "codex.latexcraft.s7.l.body",
                            null,
                            List.of("latexcraft:rubber_steel_baton", "latexcraft:rubber_steel_maul", "latexcraft:latex_whip", "latexcraft:rubber_steel_blade", "latexcraft:cult_goo_glaive"),
                            "codex.latexcraft.s7.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s7.r.title",
                            "codex.latexcraft.s7.r.body",
                            null,
                            List.of("latexcraft:goo_sprayer", "latexcraft:latex_goo_trap", "latexcraft:pressure_goo_mine", "latexcraft:solid_goo_block", "latexcraft:tether_post"),
                            "codex.latexcraft.s7.r.tip",
                            false
                    )
            ),
            // Spread 8 — Ch. V: Vacbed + St. Andrew's Cross
            new Spread(8, "apparatus",
                    new PageSpec(
                            "codex.latexcraft.s8.l.title",
                            "codex.latexcraft.s8.l.body",
                            REC_VACBED,
                            List.of(),
                            "codex.latexcraft.s8.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s8.r.title",
                            "codex.latexcraft.s8.r.body",
                            REC_ST_ANDREWS_CROSS,
                            List.of(),
                            "codex.latexcraft.s8.r.tip",
                            false
                    )
            ),
            // Spread 9 — Ch. V: Multi-Block Small Tank + All 4 Multi-Block Cylindrical Tiers
            new Spread(9, "apparatus",
                    new PageSpec(
                            "codex.latexcraft.s9.l.title",
                            "codex.latexcraft.s9.l.body",
                            REC_TANK_SMALL,
                            List.of(),
                            "codex.latexcraft.s9.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s9.r.title",
                            "codex.latexcraft.s9.r.body",
                            null,
                            List.of("latexcraft:latex_tank_small", "latexcraft:latex_tank_medium", "latexcraft:latex_tank_large", "latexcraft:latex_tank_giant"),
                            "codex.latexcraft.s9.r.tip",
                            false
                    )
            ),
            // Spread 10 — Ch. V: Shower + Pet Bowl
            new Spread(10, "apparatus",
                    new PageSpec(
                            "codex.latexcraft.s10.l.title",
                            "codex.latexcraft.s10.l.body",
                            REC_SHOWER,
                            List.of(),
                            "codex.latexcraft.s10.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s10.r.title",
                            "codex.latexcraft.s10.r.body",
                            REC_PET_BOWL,
                            List.of(),
                            "codex.latexcraft.s10.r.tip",
                            false
                    )
            ),
            // Spread 11 — Ch. VI: Padded Cells + Prison Kit
            new Spread(11, "prison",
                    new PageSpec(
                            "codex.latexcraft.s11.l.title",
                            "codex.latexcraft.s11.l.body",
                            null,
                            List.of("latexcraft:padded_cell_wall", "latexcraft:padded_cell_floor", "latexcraft:padded_cell_door", "latexcraft:padded_latex_block", "latexcraft:cell_light_strip"),
                            "codex.latexcraft.s11.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s11.r.title",
                            "codex.latexcraft.s11.r.body",
                            null,
                            List.of("latexcraft:latex_prison_bars", "latexcraft:rubber_prison_bars", "latexcraft:steel_prison_bars", "latexcraft:reinforced_prison_wall", "latexcraft:containment_glass", "latexcraft:caution_trim_block"),
                            "codex.latexcraft.s11.r.tip",
                            false
                    )
            ),
            // Spread 12 — Ch. VII: Portal Frame + Rosy Sunset Sky & Night Goo-Orb Rain
            new Spread(12, "dimension",
                    new PageSpec(
                            "codex.latexcraft.s12.l.title",
                            "codex.latexcraft.s12.l.body",
                            REC_PORTAL_FRAME,
                            List.of(),
                            "codex.latexcraft.s12.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s12.r.title",
                            "codex.latexcraft.s12.r.body",
                            null,
                            List.of("latexcraft:vulcanized_portal_frame", "latexcraft:tactical_gas_mask", "latexcraft:rubber_steel_chestplate", "latexcraft:liquid_goo_bucket", "latexcraft:rose_crystal_spire"),
                            "codex.latexcraft.s12.r.tip",
                            false
                    )
            ),
            // Spread 13 — Ch. VII: The 6 Surreal Biomes (Part I & Part II)
            new Spread(13, "dimension",
                    new PageSpec(
                            "codex.latexcraft.s13.l.title",
                            "codex.latexcraft.s13.l.body",
                            null,
                            List.of("latexcraft:glossy_obsidian_turf", "latexcraft:dim_rubber_grass", "latexcraft:latex_basin_mud", "latexcraft:vulcanized_basalt", "latexcraft:rubber_waste_rock", "latexcraft:rubber_boulder"),
                            "codex.latexcraft.s13.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s13.r.title",
                            "codex.latexcraft.s13.r.body",
                            null,
                            List.of("latexcraft:crimson_resin_stone", "latexcraft:metallic_rubber_shale", "latexcraft:citadel_slate_block", "latexcraft:obsidian_latex_crystal", "latexcraft:rose_crystal_spire", "latexcraft:containment_spire_cap"),
                            "codex.latexcraft.s13.r.tip",
                            false
                    )
            ),
            // Spread 14 — Ch. VII: 4 Giant & Surreal Trees + Flora & Rose Crystals
            new Spread(14, "dimension",
                    new PageSpec(
                            "codex.latexcraft.s14.l.title",
                            "codex.latexcraft.s14.l.body",
                            null,
                            List.of("latexcraft:chrome_latex_log", "latexcraft:chrome_latex_leaves", "latexcraft:crimson_resin_log", "latexcraft:crimson_resin_leaves", "latexcraft:hanging_goo_tendril", "latexcraft:latex_tree_log"),
                            "codex.latexcraft.s14.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s14.r.title",
                            "codex.latexcraft.s14.r.body",
                            null,
                            List.of("latexcraft:rose_crystal_spire", "latexcraft:resin_lotus", "latexcraft:glowing_resin_bush", "latexcraft:giant_latex_mushroom_cap", "latexcraft:metallic_fern", "latexcraft:rubber_bush"),
                            "codex.latexcraft.s14.r.tip",
                            false
                    )
            ),
            // Spread 15 — Ch. VII: Predators Pack A + Predators Pack B
            new Spread(15, "dimension",
                    new PageSpec(
                            "codex.latexcraft.s15.l.title",
                            "codex.latexcraft.s15.l.body",
                            null,
                            List.of("latexcraft:latex_prowler_spawn_egg", "latexcraft:rubber_weaver_spawn_egg", "latexcraft:goo_swooper_spawn_egg", "latexcraft:goo_slime_stalker_spawn_egg", "latexcraft:latex_drone_spawn_egg"),
                            "codex.latexcraft.s15.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s15.r.title",
                            "codex.latexcraft.s15.r.body",
                            null,
                            List.of("latexcraft:vulcanized_juggernaut_spawn_egg", "latexcraft:spire_sentinel_spawn_egg", "latexcraft:abyssal_goo_hound_spawn_egg", "latexcraft:latex_cultist_spawn_egg", "latexcraft:cult_goo_glaive"),
                            "codex.latexcraft.s15.r.tip",
                            false
                    )
            ),
            // Spread 16 — Ch. VII: 3 Monumental Fortresses + 5 New Dimension Landmarks
            new Spread(16, "dimension",
                    new PageSpec(
                            "codex.latexcraft.s16.l.title",
                            "codex.latexcraft.s16.l.body",
                            null,
                            List.of("latexcraft:reinforced_prison_wall", "latexcraft:steel_prison_bars", "latexcraft:leviathan_altar", "latexcraft:citadel_slate_block", "latexcraft:drain_grate"),
                            "codex.latexcraft.s16.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s16.r.title",
                            "codex.latexcraft.s16.r.body",
                            null,
                            List.of("latexcraft:industrial_catwalk", "latexcraft:containment_glass", "latexcraft:crimson_resin_stone", "latexcraft:resin_lotus", "latexcraft:cell_light_strip"),
                            "codex.latexcraft.s16.r.tip",
                            false
                    )
            ),
            // Spread 17 — Ch. VII: Biome Material Crafting + Rose Crystal Lighting
            new Spread(17, "dimension",
                    new PageSpec(
                            "codex.latexcraft.s17.l.title",
                            "codex.latexcraft.s17.l.body",
                            REC_ROSE_CRYSTAL_SPIRE,
                            List.of(),
                            "codex.latexcraft.s17.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s17.r.title",
                            "codex.latexcraft.s17.r.body",
                            REC_ROSE_LIGHT_STRIP,
                            List.of(),
                            "codex.latexcraft.s17.r.tip",
                            false
                    )
            ),
            // Spread 18 — Ch. VIII: Leviathan Altar & Boss + Victory Drops & Guardians
            new Spread(18, "boss",
                    new PageSpec(
                            "codex.latexcraft.s18.l.title",
                            "codex.latexcraft.s18.l.body",
                            null,
                            List.of("latexcraft:leviathan_altar", "latexcraft:latex_leviathan_spawn_egg", "latexcraft:citadel_slate_block", "latexcraft:solid_goo_block"),
                            "codex.latexcraft.s18.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s18.r.title",
                            "codex.latexcraft.s18.r.body",
                            null,
                            List.of("latexcraft:latex_tree_seeds", "latexcraft:processed_latex_orb", "latexcraft:goo_slime_stalker_spawn_egg", "latexcraft:latex_drone_spawn_egg", "latexcraft:latex_cultist_spawn_egg"),
                            "codex.latexcraft.s18.r.tip",
                            false
                    )
            ),
            // Spread 19 — Ch. VIII: The Latex Tree (30× Sap) + Status Effects & 51 Studio Audio SFX
            new Spread(19, "boss",
                    new PageSpec(
                            "codex.latexcraft.s19.l.title",
                            "codex.latexcraft.s19.l.body",
                            null,
                            List.of("latexcraft:latex_tree_seeds", "latexcraft:latex_tree_sapling", "latexcraft:latex_tree_log", "latexcraft:latex_tree_leaves", "latexcraft:processed_latex_orb"),
                            "codex.latexcraft.s19.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s19.r.title",
                            "codex.latexcraft.s19.r.body",
                            null,
                            List.of("latexcraft:black_liquid_latex_bucket", "latexcraft:white_liquid_latex_bucket", "latexcraft:latex_shower", "latexcraft:rubber_cage", "latexcraft:rubber_stake"),
                            "codex.latexcraft.s19.r.tip",
                            false
                    )
            ),
            // Spread 20 — Ch. IX: Basalt & Citadel Masonry + Glossy Panels & Surreal Timber
            new Spread(20, "architecture",
                    new PageSpec(
                            "codex.latexcraft.s20.l.title",
                            "codex.latexcraft.s20.l.body",
                            null,
                            List.of(
                                    "latexcraft:polished_vulcanized_basalt",
                                    "latexcraft:vulcanized_basalt_bricks",
                                    "latexcraft:chiseled_vulcanized_basalt",
                                    "latexcraft:vulcanized_basalt_pillar",
                                    "latexcraft:citadel_slate_tiles",
                                    "latexcraft:vulcanized_basalt_wall"
                            ),
                            "codex.latexcraft.s20.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s20.r.title",
                            "codex.latexcraft.s20.r.body",
                            null,
                            List.of(
                                    "latexcraft:ribbed_black_latex_panel",
                                    "latexcraft:quilted_obsidian_latex",
                                    "latexcraft:crimson_latex_panel",
                                    "latexcraft:amethyst_latex_panel",
                                    "latexcraft:chrome_latex_planks",
                                    "latexcraft:crimson_resin_planks"
                            ),
                            "codex.latexcraft.s20.r.tip",
                            false
                    )
            ),
            // Spread 21 — Ch. IX: Neon Tube Lighting + Specimen Jars & Containment Glass
            new Spread(21, "architecture",
                    new PageSpec(
                            "codex.latexcraft.s21.l.title",
                            "codex.latexcraft.s21.l.body",
                            REC_ROSE_NEON_TUBE,
                            List.of(),
                            "codex.latexcraft.s21.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s21.r.title",
                            "codex.latexcraft.s21.r.body",
                            REC_SPECIMEN_JAR,
                            List.of(),
                            "codex.latexcraft.s21.r.tip",
                            false
                    )
            ),
            // Spread 22 — Ch. IX: Pressurized Pipes & Valve Wheels + Lab Terminals & Steelwork
            new Spread(22, "architecture",
                    new PageSpec(
                            "codex.latexcraft.s22.l.title",
                            "codex.latexcraft.s22.l.body",
                            REC_PRESSURIZED_PIPE,
                            List.of(),
                            "codex.latexcraft.s22.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s22.r.title",
                            "codex.latexcraft.s22.r.body",
                            REC_MONITOR_TERMINAL,
                            List.of(),
                            "codex.latexcraft.s22.r.tip",
                            false
                    )
            ),
            // Spread 23 — Ch. X: 12 New Geology & Crystals + 14 Exotic Flora & Mega-Trees
            new Spread(23, "caverns",
                    new PageSpec(
                            "codex.latexcraft.s23.l.title",
                            "codex.latexcraft.s23.l.body",
                            null,
                            List.of(
                                    "latexcraft:vulcanized_basalt",
                                    "latexcraft:citadel_slate_block",
                                    "latexcraft:crimson_resin_stone",
                                    "latexcraft:metallic_rubber_shale",
                                    "latexcraft:obsidian_latex_crystal",
                                    "latexcraft:rose_crystal_spire"
                            ),
                            "codex.latexcraft.s23.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s23.r.title",
                            "codex.latexcraft.s23.r.body",
                            null,
                            List.of(
                                    "latexcraft:chrome_latex_log",
                                    "latexcraft:crimson_resin_log",
                                    "latexcraft:giant_latex_mushroom_cap",
                                    "latexcraft:glowing_resin_bush",
                                    "latexcraft:resin_lotus",
                                    "latexcraft:hanging_goo_tendril"
                            ),
                            "codex.latexcraft.s23.r.tip",
                            false
                    )
            ),
            // Spread 24 — Ch. X: Cave Super Overhaul Vaults + Cavern Pools & Oases
            new Spread(24, "caverns",
                    new PageSpec(
                            "codex.latexcraft.s24.l.title",
                            "codex.latexcraft.s24.l.body",
                            null,
                            List.of(
                                    "latexcraft:hanging_goo_tendril",
                                    "latexcraft:vulcanized_basalt_pillar",
                                    "latexcraft:rose_crystal_spire",
                                    "latexcraft:black_latex_mushroom",
                                    "latexcraft:obsidian_latex_crystal",
                                    "latexcraft:rubber_boulder"
                            ),
                            "codex.latexcraft.s24.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s24.r.title",
                            "codex.latexcraft.s24.r.body",
                            null,
                            List.of(
                                    "latexcraft:liquid_goo_bucket",
                                    "latexcraft:white_liquid_latex_bucket",
                                    "latexcraft:giant_latex_mushroom_cap",
                                    "latexcraft:glowing_resin_bush",
                                    "latexcraft:dim_rubber_grass",
                                    "latexcraft:metallic_fern"
                            ),
                            "codex.latexcraft.s24.r.tip",
                            false
                    )
            ),
            // Spread 25 — Ch. X: 4 Surface Monuments + 4 Industrial Outposts
            new Spread(25, "caverns",
                    new PageSpec(
                            "codex.latexcraft.s25.l.title",
                            "codex.latexcraft.s25.l.body",
                            null,
                            List.of(
                                    "latexcraft:tinted_containment_glass",
                                    "latexcraft:crimson_resin_planks",
                                    "latexcraft:amethyst_latex_panel",
                                    "latexcraft:quilted_obsidian_latex",
                                    "latexcraft:violet_neon_tube",
                                    "latexcraft:latex_specimen_jar"
                            ),
                            "codex.latexcraft.s25.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s25.r.title",
                            "codex.latexcraft.s25.r.body",
                            null,
                            List.of(
                                    "latexcraft:vulcanized_basalt_bricks",
                                    "latexcraft:hazard_striped_concrete",
                                    "latexcraft:pressurized_latex_pipe",
                                    "latexcraft:latex_valve_wheel",
                                    "latexcraft:industrial_steel_railing",
                                    "latexcraft:containment_monitor_terminal"
                            ),
                            "codex.latexcraft.s25.r.tip",
                            false
                    )
            ),
            // Spread 26 — Ch. X: 2 Subterranean Cavern Sanctums + Deep Cavern Expedition Kit
            new Spread(26, "caverns",
                    new PageSpec(
                            "codex.latexcraft.s26.l.title",
                            "codex.latexcraft.s26.l.body",
                            null,
                            List.of(
                                    "latexcraft:ribbed_black_latex_panel",
                                    "latexcraft:pressurized_latex_pipe",
                                    "latexcraft:cyan_neon_tube",
                                    "latexcraft:rose_neon_tube",
                                    "latexcraft:leviathan_altar",
                                    "latexcraft:latex_tank_medium"
                            ),
                            "codex.latexcraft.s26.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s26.r.title",
                            "codex.latexcraft.s26.r.body",
                            null,
                            List.of(
                                    "latexcraft:tactical_gas_mask",
                                    "latexcraft:rubber_steel_chestplate",
                                    "latexcraft:latex_harness",
                                    "latexcraft:cyan_neon_tube",
                                    "latexcraft:rubber_rope_launcher",
                                    "latexcraft:latex_codex"
                            ),
                            "codex.latexcraft.s26.r.tip",
                            false
                    )
            ),
            // Spread 27 — Ch. XI: 4 Aquatic Latex Species + 4 Deep Cave Horrors (Y < 56)
            new Spread(27, "abyssal_fauna",
                    new PageSpec(
                            "codex.latexcraft.s27.l.title",
                            "codex.latexcraft.s27.l.body",
                            null,
                            List.of(
                                    "latexcraft:latex_manta_ray_spawn_egg",
                                    "latexcraft:goo_jellyfish_spawn_egg",
                                    "latexcraft:obsidian_eel_serpent_spawn_egg",
                                    "latexcraft:pearlescent_nautilus_spawn_egg"
                            ),
                            "codex.latexcraft.s27.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s27.r.title",
                            "codex.latexcraft.s27.r.body",
                            null,
                            List.of(
                                    "latexcraft:stalactite_lurker_spawn_egg",
                                    "latexcraft:crystal_golem_crawler_spawn_egg",
                                    "latexcraft:cavern_spore_stalker_spawn_egg",
                                    "latexcraft:basalt_burrower_spawn_egg"
                            ),
                            "codex.latexcraft.s27.r.tip",
                            false
                    )
            ),
            // Spread 28 — Ch. XI: 3 Tentacle Horrors + 10-Biome Habitats & Rare Drops
            new Spread(28, "abyssal_fauna",
                    new PageSpec(
                            "codex.latexcraft.s28.l.title",
                            "codex.latexcraft.s28.l.body",
                            null,
                            List.of(
                                    "latexcraft:latex_tendril_horror_spawn_egg",
                                    "latexcraft:velvet_lasher_polyp_spawn_egg",
                                    "latexcraft:abyssal_kraken_spawn_spawn_egg",
                                    "latexcraft:hanging_goo_tendril",
                                    "latexcraft:rose_crystal_spire",
                                    "latexcraft:obsidian_latex_crystal"
                            ),
                            "codex.latexcraft.s28.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s28.r.title",
                            "codex.latexcraft.s28.r.body",
                            null,
                            List.of(
                                    "latexcraft:amethyst_latex_geode_core",
                                    "latexcraft:crimson_crystal_cluster",
                                    "latexcraft:dripping_latex_stalactite",
                                    "latexcraft:bioluminescent_shelf_fungus",
                                    "latexcraft:resin_lotus",
                                    "latexcraft:processed_latex_orb"
                            ),
                            "codex.latexcraft.s28.r.tip",
                            false
                    )
            ),
            // Spread 29 — Ch. XII: Abyssal Tentacle Sovereign + Cavern Brood Mother
            new Spread(29, "sovereigns",
                    new PageSpec(
                            "codex.latexcraft.s29.l.title",
                            "codex.latexcraft.s29.l.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_tentacle_sovereign_spawn_egg",
                                    "latexcraft:sovereign_abyssal_crown",
                                    "latexcraft:rose_crystal_spire",
                                    "latexcraft:processed_latex_orb"
                            ),
                            "codex.latexcraft.s29.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s29.r.title",
                            "codex.latexcraft.s29.r.body",
                            null,
                            List.of(
                                    "latexcraft:cavern_brood_mother_spawn_egg",
                                    "latexcraft:broodmother_crystal_heart",
                                    "latexcraft:amethyst_latex_geode_core",
                                    "latexcraft:crimson_crystal_cluster"
                            ),
                            "codex.latexcraft.s29.r.tip",
                            false
                    )
            ),
            // Spread 30 — Ch. XII: Chrome Architect Warden + Crimson Seraph Hydra
            new Spread(30, "sovereigns",
                    new PageSpec(
                            "codex.latexcraft.s30.l.title",
                            "codex.latexcraft.s30.l.body",
                            null,
                            List.of(
                                    "latexcraft:chrome_architect_warden_spawn_egg",
                                    "latexcraft:architect_prime_core",
                                    "latexcraft:cyan_neon_tube",
                                    "latexcraft:rubber_steel_ingot"
                            ),
                            "codex.latexcraft.s30.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s30.r.title",
                            "codex.latexcraft.s30.r.body",
                            null,
                            List.of(
                                    "latexcraft:crimson_seraph_hydra_spawn_egg",
                                    "latexcraft:crimson_seraph_halo",
                                    "latexcraft:crimson_resin_stone",
                                    "latexcraft:obsidian_latex_crystal"
                            ),
                            "codex.latexcraft.s30.r.tip",
                            false
                    )
            ),
            // Spread 31 — Ch. XII: 4 Epic Foil Boss Trophies + Heroic Fanfare Buffs & Tactics
            new Spread(31, "sovereigns",
                    new PageSpec(
                            "codex.latexcraft.s31.l.title",
                            "codex.latexcraft.s31.l.body",
                            null,
                            List.of(
                                    "latexcraft:sovereign_abyssal_crown",
                                    "latexcraft:broodmother_crystal_heart",
                                    "latexcraft:architect_prime_core",
                                    "latexcraft:crimson_seraph_halo"
                            ),
                            "codex.latexcraft.s31.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s31.r.title",
                            "codex.latexcraft.s31.r.body",
                            null,
                            List.of(
                                    "latexcraft:architect_prime_core",
                                    "latexcraft:crimson_seraph_halo",
                                    "latexcraft:tactical_gas_mask",
                                    "latexcraft:rubber_steel_chestplate",
                                    "latexcraft:cult_goo_glaive",
                                    "latexcraft:latex_shower"
                            ),
                            "codex.latexcraft.s31.r.tip",
                            false
                    )
            ),
            // Spread 32 — Ch. XIII: 4 Sovereign Boss Mega-Dungeons + 2 Colossal Vault Complexes
            new Spread(32, "megadungeons",
                    new PageSpec(
                            "codex.latexcraft.s32.l.title",
                            "codex.latexcraft.s32.l.body",
                            null,
                            List.of(
                                    "latexcraft:sovereign_abyssal_crown",
                                    "latexcraft:broodmother_crystal_heart",
                                    "latexcraft:architect_prime_core",
                                    "latexcraft:crimson_seraph_halo",
                                    "latexcraft:vulcanized_basalt_bricks",
                                    "latexcraft:crimson_latex_panel"
                            ),
                            "codex.latexcraft.s32.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s32.r.title",
                            "codex.latexcraft.s32.r.body",
                            null,
                            List.of(
                                    "latexcraft:pressurized_latex_pipe",
                                    "latexcraft:latex_valve_wheel",
                                    "latexcraft:latex_tank_giant",
                                    "latexcraft:hazard_striped_concrete",
                                    "latexcraft:containment_monitor_terminal",
                                    "latexcraft:cyan_neon_tube"
                            ),
                            "codex.latexcraft.s32.r.tip",
                            false
                    )
            ),
            // Spread 33 — Ch. XIII: 26 Random Variety Landmarks (Surface + 5 Deep Cavern Sites)
            new Spread(33, "megadungeons",
                    new PageSpec(
                            "codex.latexcraft.s33.l.title",
                            "codex.latexcraft.s33.l.body",
                            null,
                            List.of(
                                    "latexcraft:chrome_latex_planks",
                                    "latexcraft:tinted_containment_glass",
                                    "latexcraft:amethyst_latex_panel",
                                    "latexcraft:rose_neon_tube",
                                    "latexcraft:latex_specimen_jar",
                                    "latexcraft:industrial_steel_railing"
                            ),
                            "codex.latexcraft.s33.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s33.r.title",
                            "codex.latexcraft.s33.r.body",
                            null,
                            List.of(
                                    "latexcraft:amethyst_latex_geode_core",
                                    "latexcraft:dripping_latex_stalactite",
                                    "latexcraft:cracked_goo_vent",
                                    "latexcraft:cured_resin_amber_block",
                                    "latexcraft:violet_neon_tube",
                                    "latexcraft:vulcanized_basalt_pillar"
                            ),
                            "codex.latexcraft.s33.r.tip",
                            false
                    )
            ),
            // Spread 34 — Ch. XIV: 4 Signature Boss Weapons + 5 Sculpted 3D Boss Trophy Pedestals
            new Spread(34, "relics_and_decor",
                    new PageSpec(
                            "codex.latexcraft.s34.l.title",
                            "codex.latexcraft.s34.l.body",
                            null,
                            List.of(
                                    "latexcraft:sovereign_abyssal_whip",
                                    "latexcraft:broodmother_crystal_fang",
                                    "latexcraft:architect_arc_lance",
                                    "latexcraft:seraph_crimson_glaive",
                                    "latexcraft:cult_goo_glaive",
                                    "latexcraft:latex_whip"
                            ),
                            "codex.latexcraft.s34.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s34.r.title",
                            "codex.latexcraft.s34.r.body",
                            null,
                            List.of(
                                    "latexcraft:obsidian_relic_pedestal",
                                    "latexcraft:sovereign_crown_pedestal",
                                    "latexcraft:broodmother_heart_pedestal",
                                    "latexcraft:architect_core_pedestal",
                                    "latexcraft:seraph_halo_pedestal",
                                    "latexcraft:rose_neon_tube"
                            ),
                            "codex.latexcraft.s34.r.tip",
                            false
                    )
            ),
            // Spread 35 — Ch. XIV: 16 Gothic & Lab 3D Decor Blocks + 8 Aquatic Flora & Waterlogged Reefs
            new Spread(35, "relics_and_decor",
                    new PageSpec(
                            "codex.latexcraft.s35.l.title",
                            "codex.latexcraft.s35.l.body",
                            null,
                            List.of(
                                    "latexcraft:rose_stained_glass_window",
                                    "latexcraft:obsidian_gargoyle_statue",
                                    "latexcraft:latex_crystal_chandelier",
                                    "latexcraft:bubbling_specimen_tube",
                                    "latexcraft:latex_holo_projector",
                                    "latexcraft:obsidian_sovereign_throne"
                            ),
                            "codex.latexcraft.s35.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s35.r.title",
                            "codex.latexcraft.s35.r.body",
                            null,
                            List.of(
                                    "latexcraft:glowing_latex_coral_fan",
                                    "latexcraft:bioluminescent_sea_anemone",
                                    "latexcraft:floating_lotus_lantern",
                                    "latexcraft:luminous_amber_stalagmite",
                                    "latexcraft:crimson_crystal_cluster",
                                    "latexcraft:dripping_latex_stalactite"
                            ),
                            "codex.latexcraft.s35.r.tip",
                            false
                    )
            ),
            // Spread 36 — Ch. XIV: 8 New Villages & Scenic Wonders + 4 Deep Cave Ruins (64/64 Atlas)
            new Spread(36, "relics_and_decor",
                    new PageSpec(
                            "codex.latexcraft.s36.l.title",
                            "codex.latexcraft.s36.l.body",
                            null,
                            List.of(
                                    "latexcraft:vulcanized_basalt_bricks",
                                    "latexcraft:chrome_latex_planks",
                                    "latexcraft:amethyst_latex_panel",
                                    "latexcraft:crimson_resin_planks",
                                    "latexcraft:industrial_steel_railing",
                                    "latexcraft:rose_crystal_spire"
                            ),
                            "codex.latexcraft.s36.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s36.r.title",
                            "codex.latexcraft.s36.r.body",
                            null,
                            List.of(
                                    "latexcraft:vulcanized_basalt_pillar",
                                    "latexcraft:pressurized_latex_pipe",
                                    "latexcraft:hazard_striped_concrete",
                                    "latexcraft:cracked_goo_vent",
                                    "latexcraft:hanging_goo_tendril",
                                    "latexcraft:latex_codex"
                            ),
                            "codex.latexcraft.s36.r.tip",
                            false
                    )
            ),
            // Spread 37 — Ch. XV: 6 Living Ambient Wildlife Species + 4 Passive Boss Relic Charms
            new Spread(37, "living_world_and_relics",
                    new PageSpec(
                            "codex.latexcraft.s37.l.title",
                            "codex.latexcraft.s37.l.body",
                            null,
                            List.of(
                                    "latexcraft:velvet_glow_moth_spawn_egg",
                                    "latexcraft:chrome_hummingbird_spawn_egg",
                                    "latexcraft:rubber_slime_pup_spawn_egg",
                                    "latexcraft:amethyst_crystal_beetle_spawn_egg",
                                    "latexcraft:luminous_koi_swimmer_spawn_egg",
                                    "latexcraft:cavern_crystal_wisp_spawn_egg"
                            ),
                            "codex.latexcraft.s37.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s37.r.title",
                            "codex.latexcraft.s37.r.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_tide_amulet",
                                    "latexcraft:broodmother_chitin_sigil",
                                    "latexcraft:architect_kinetic_capacitor",
                                    "latexcraft:seraph_radiant_signet",
                                    "latexcraft:sovereign_abyssal_crown",
                                    "latexcraft:crimson_seraph_halo"
                            ),
                            "codex.latexcraft.s37.r.tip",
                            false
                    )
            ),
            // Spread 38 — Ch. XV: Structure Compass, Resonance Obelisk & Music + Interactive Furniture & Statues
            new Spread(38, "living_world_and_relics",
                    new PageSpec(
                            "codex.latexcraft.s38.l.title",
                            "codex.latexcraft.s38.l.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_structure_compass",
                                    "latexcraft:obsidian_resonance_obelisk",
                                    "latexcraft:resonance_return_shard",
                                    "latexcraft:luminous_crystal_lantern_post",
                                    "latexcraft:glowing_resin_geode_bud",
                                    "latexcraft:vulcanized_portal_frame"
                            ),
                            "codex.latexcraft.s38.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s38.r.title",
                            "codex.latexcraft.s38.r.body",
                            null,
                            List.of(
                                    "latexcraft:velvet_lounge_sofa",
                                    "latexcraft:obsidian_sovereign_throne",
                                    "latexcraft:velvet_banner_pillar",
                                    "latexcraft:chrome_eagle_banner",
                                    "latexcraft:abyssal_tentacle_fountain",
                                    "latexcraft:crystal_resonance_bell"
                            ),
                            "codex.latexcraft.s38.r.tip",
                            false
                    )
            ),
            // Spread 39 — Ch. XV: 8 Sanctuaries & Industrial Complexes + 4 Aquatic/Cave Wonders (76/76 Atlas)
            new Spread(39, "living_world_and_relics",
                    new PageSpec(
                            "codex.latexcraft.s39.l.title",
                            "codex.latexcraft.s39.l.body",
                            null,
                            List.of(
                                    "latexcraft:iridescent_obsidian_pillar",
                                    "latexcraft:cracked_rose_quartz_basalt",
                                    "latexcraft:luminous_crystal_lantern_post",
                                    "latexcraft:velvet_moss_carpet",
                                    "latexcraft:crimson_hanging_lantern_vine",
                                    "latexcraft:obsidian_crystal_step_stone"
                            ),
                            "codex.latexcraft.s39.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s39.r.title",
                            "codex.latexcraft.s39.r.body",
                            null,
                            List.of(
                                    "latexcraft:bioluminescent_lily_pad",
                                    "latexcraft:glowing_resin_geode_bud",
                                    "latexcraft:glowing_latex_coral_fan",
                                    "latexcraft:bioluminescent_sea_anemone",
                                    "latexcraft:floating_lotus_lantern",
                                    "latexcraft:abyssal_structure_compass"
                            ),
                            "codex.latexcraft.s39.r.tip",
                            false
                    )
            ),
            // Spread 40 — Ch. XVI: Bosses V & VI (Empress & Colossus) + Replayable Boss Summon Altar & 6 Catalysts
            new Spread(40, "apex_sovereigns_and_alchemy",
                    new PageSpec(
                            "codex.latexcraft.s40.l.title",
                            "codex.latexcraft.s40.l.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_obsidian_empress_spawn_egg",
                                    "latexcraft:vulcanized_titan_colossus_spawn_egg",
                                    "latexcraft:empress_obsidian_diadem",
                                    "latexcraft:colossus_vulcan_heart",
                                    "latexcraft:empress_diadem_pedestal",
                                    "latexcraft:colossus_heart_pedestal"
                            ),
                            "codex.latexcraft.s40.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s40.r.title",
                            "codex.latexcraft.s40.r.body",
                            null,
                            List.of(
                                    "latexcraft:sovereign_summon_altar",
                                    "latexcraft:abyssal_sovereign_idol",
                                    "latexcraft:broodmother_egg_catalyst",
                                    "latexcraft:architect_override_key",
                                    "latexcraft:seraph_crimson_chalice",
                                    "latexcraft:empress_obsidian_seal"
                            ),
                            "codex.latexcraft.s40.r.tip",
                            false
                    )
            ),
            // Spread 41 — Ch. XVI: Sovereign Abyssal Armor Set + 6 Latex Elixirs & Delicacies
            new Spread(41, "apex_sovereigns_and_alchemy",
                    new PageSpec(
                            "codex.latexcraft.s41.l.title",
                            "codex.latexcraft.s41.l.body",
                            null,
                            List.of(
                                    "latexcraft:sovereign_abyssal_helmet",
                                    "latexcraft:sovereign_abyssal_chestplate",
                                    "latexcraft:sovereign_abyssal_leggings",
                                    "latexcraft:sovereign_abyssal_boots",
                                    "latexcraft:colossus_vulcan_core",
                                    "latexcraft:empress_obsidian_diadem"
                            ),
                            "codex.latexcraft.s41.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s41.r.title",
                            "codex.latexcraft.s41.r.body",
                            null,
                            List.of(
                                    "latexcraft:elixir_velvet_swiftness",
                                    "latexcraft:elixir_abyssal_depths",
                                    "latexcraft:elixir_obsidian_aegis",
                                    "latexcraft:elixir_seraph_levitation",
                                    "latexcraft:candied_resin_amber",
                                    "latexcraft:luminous_lotus_tea"
                            ),
                            "codex.latexcraft.s41.r.tip",
                            false
                    )
            ),
            // Spread 42 — Ch. XVI: 4 New Predators & 10 Grand Architectural Blocks + 2 Boss Mega-Dungeons (88/88 Atlas)
            new Spread(42, "apex_sovereigns_and_alchemy",
                    new PageSpec(
                            "codex.latexcraft.s42.l.title",
                            "codex.latexcraft.s42.l.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_angler_leviathan_spawn_egg",
                                    "latexcraft:coral_mimic_crab_spawn_egg",
                                    "latexcraft:obsidian_sky_wyvern_spawn_egg",
                                    "latexcraft:amethyst_mimic_sentinel_spawn_egg",
                                    "latexcraft:gilded_obsidian_bricks",
                                    "latexcraft:obsidian_brazier_obelisk"
                            ),
                            "codex.latexcraft.s42.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s42.r.title",
                            "codex.latexcraft.s42.r.body",
                            null,
                            List.of(
                                    "latexcraft:gilded_obsidian_pillar",
                                    "latexcraft:chiseled_sovereign_basalt",
                                    "latexcraft:rose_crystal_mosaic_tile",
                                    "latexcraft:cyan_circuit_panel_block",
                                    "latexcraft:glowing_goo_glass_tank_block",
                                    "latexcraft:sculpted_rose_urn"
                            ),
                            "codex.latexcraft.s42.r.tip",
                            false
                    )
            ),
            // Spread 43 — Ch. XVII: Boss VII (Abyssal Trench Behemoth & Mega #9) + Boss VIII (Prismatic Geode Matriarch & Mega #10)
            new Spread(43, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s43.l.title",
                            "codex.latexcraft.s43.l.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_trench_behemoth_spawn_egg",
                                    "latexcraft:behemoth_abyssal_fang",
                                    "latexcraft:behemoth_fang_pedestal",
                                    "latexcraft:behemoth_trench_conch",
                                    "latexcraft:abyssal_tube_worm_colony",
                                    "latexcraft:giant_crystal_anemone"
                            ),
                            "codex.latexcraft.s43.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s43.r.title",
                            "codex.latexcraft.s43.r.body",
                            null,
                            List.of(
                                    "latexcraft:prismatic_geode_matriarch_spawn_egg",
                                    "latexcraft:matriarch_prismatic_crown",
                                    "latexcraft:matriarch_crown_pedestal",
                                    "latexcraft:matriarch_prism_core",
                                    "latexcraft:cracked_amethyst_basalt",
                                    "latexcraft:iridescent_obsidian_pillar_rock"
                            ),
                            "codex.latexcraft.s43.r.tip",
                            false
                    )
            ),
            // Spread 44 — Ch. XVII: 4 New V6 Creatures & 8-Boss Pantheon + 12 Natural Flora/Geology & 6 Biome Features
            new Spread(44, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s44.l.title",
                            "codex.latexcraft.s44.l.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_seahorse_drake_spawn_egg",
                                    "latexcraft:obsidian_cave_centipede_spawn_egg",
                                    "latexcraft:velvet_tentacle_mimic_spawn_egg",
                                    "latexcraft:crystal_mantis_stalker_spawn_egg",
                                    "latexcraft:abyssal_trench_behemoth_spawn_egg",
                                    "latexcraft:prismatic_geode_matriarch_spawn_egg"
                            ),
                            "codex.latexcraft.s44.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s44.r.title",
                            "codex.latexcraft.s44.r.body",
                            null,
                            List.of(
                                    "latexcraft:mossy_rubber_slate",
                                    "latexcraft:glowing_mycelium_turf",
                                    "latexcraft:pearlescent_river_pebbles",
                                    "latexcraft:weeping_rose_willow_vines",
                                    "latexcraft:velvet_orchid_cluster",
                                    "latexcraft:luminous_jelly_cap_mushroom"
                            ),
                            "codex.latexcraft.s44.r.tip",
                            false
                    )
            ),
            // Spread 45 — Ch. XVII: 5 Centennial Surface Wonders (#91–#95) + 5 Abyss/Cave Wonders & 100/100 Atlas (#96–#100)
            new Spread(45, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s45.l.title",
                            "codex.latexcraft.s45.l.body",
                            null,
                            List.of(
                                    "latexcraft:bioluminescent_tall_fern",
                                    "latexcraft:crimson_resin_sapling_cluster",
                                    "latexcraft:gilded_obsidian_bricks",
                                    "latexcraft:rose_crystal_mosaic_tile",
                                    "latexcraft:velvet_curtain_drape",
                                    "latexcraft:obsidian_brazier_obelisk"
                            ),
                            "codex.latexcraft.s45.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s45.r.title",
                            "codex.latexcraft.s45.r.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_structure_compass",
                                    "latexcraft:resonance_return_shard",
                                    "latexcraft:cyan_circuit_panel_block",
                                    "latexcraft:glowing_goo_glass_tank_block",
                                    "latexcraft:chiseled_sovereign_basalt",
                                    "latexcraft:sculpted_rose_urn"
                            ),
                            "codex.latexcraft.s45.r.tip",
                            false
                    )
            ),
            // Spread 46 — Ch. XVII: 6 New V7 Creatures (49 Living Species) + 4 Exotic Flora/Trees & 8 Worldgen Features
            new Spread(46, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s48.l.title",
                            "codex.latexcraft.s48.l.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_ribbon_leviathan_spawn_egg",
                                    "latexcraft:cavern_obsidian_beetle_titan_spawn_egg",
                                    "latexcraft:bioluminescent_cave_axolotl_spawn_egg",
                                    "latexcraft:crimson_tendril_weaver_spawn_egg",
                                    "latexcraft:velvet_manta_glider_spawn_egg",
                                    "latexcraft:prismatic_crystal_wraith_spawn_egg"
                            ),
                            "codex.latexcraft.s48.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s48.r.title",
                            "codex.latexcraft.s48.r.body",
                            null,
                            List.of(
                                    "latexcraft:amethyst_bark_log",
                                    "latexcraft:amethyst_crystal_leaves",
                                    "latexcraft:glowing_banyan_roots",
                                    "latexcraft:hydrothermal_vent_chimney",
                                    "latexcraft:abyssal_tube_worm_colony",
                                    "latexcraft:luminous_jelly_cap_mushroom"
                            ),
                            "codex.latexcraft.s48.r.tip",
                            false
                    )
            ),
            // Spread 47 — Ch. XVII: Mega #11 Velvet Imperial Palace & 5 Sky Wonders + 6 Deep Sites (112/112 Monuments)
            new Spread(47, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s49.l.title",
                            "codex.latexcraft.s49.l.body",
                            null,
                            List.of(
                                    "latexcraft:velvet_canopy_bed",
                                    "latexcraft:chrome_jukebox_console",
                                    "latexcraft:obsidian_fireplace_hearth",
                                    "latexcraft:crystal_prism_lamp",
                                    "latexcraft:sovereign_summon_altar",
                                    "latexcraft:bioluminescent_hanging_lantern"
                            ),
                            "codex.latexcraft.s49.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s49.r.title",
                            "codex.latexcraft.s49.r.body",
                            null,
                            List.of(
                                    "latexcraft:latex_fountain_basin",
                                    "latexcraft:gilded_bookshelf_archive",
                                    "latexcraft:chrome_observation_monitor",
                                    "latexcraft:chrome_airlock_door",
                                    "latexcraft:behemoth_fang_pedestal",
                                    "latexcraft:matriarch_crown_pedestal"
                            ),
                            "codex.latexcraft.s49.r.tip",
                            false
                    )
            ),
            // Spread 48 — Ch. XVII: Bosses IX & X (Apotheosis) + 2 Rideable Mounts & 4 V8 Creatures (55 Species)
            new Spread(48, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s52.l.title",
                            "codex.latexcraft.s52.l.body",
                            null,
                            List.of(
                                    "latexcraft:obsidian_eclipse_archon_spawn_egg",
                                    "latexcraft:velvet_abyss_hydra_queen_spawn_egg",
                                    "latexcraft:archon_eclipse_halo",
                                    "latexcraft:hydra_velvet_crown",
                                    "latexcraft:archon_halo_pedestal",
                                    "latexcraft:hydra_crown_pedestal"
                            ),
                            "codex.latexcraft.s52.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s52.r.title",
                            "codex.latexcraft.s52.r.body",
                            null,
                            List.of(
                                    "latexcraft:obsidian_velvet_steed_spawn_egg",
                                    "latexcraft:abyssal_manta_mount_spawn_egg",
                                    "latexcraft:velvet_bridle_whistle",
                                    "latexcraft:abyssal_manta_lure",
                                    "latexcraft:amethyst_crystal_fox_spawn_egg",
                                    "latexcraft:obsidian_lantern_owl_spawn_egg"
                            ),
                            "codex.latexcraft.s52.r.tip",
                            false
                    )
            ),
            // Spread 49 — Ch. XVII: 8 V8 Flora/Rocks & Worldgen + 13 Mega-Dungeons & 125/125 Atlas (32 Sets)
            new Spread(49, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s53.l.title",
                            "codex.latexcraft.s53.l.body",
                            null,
                            List.of(
                                    "latexcraft:velvet_mossy_obsidian",
                                    "latexcraft:rose_quartz_veined_slate",
                                    "latexcraft:amethyst_geode_bricks",
                                    "latexcraft:glowing_spore_blossom_hanging",
                                    "latexcraft:abyssal_sea_fan_tall",
                                    "latexcraft:crystal_reed_stalk"
                            ),
                            "codex.latexcraft.s53.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s53.r.title",
                            "codex.latexcraft.s53.r.body",
                            null,
                            List.of(
                                    "latexcraft:obsidian_crystal_cluster_tall",
                                    "latexcraft:crimson_velvet_cap_fungus",
                                    "latexcraft:archon_eclipse_seal",
                                    "latexcraft:hydra_abyss_chalice",
                                    "latexcraft:crimson_cavern_serpent_spawn_egg",
                                    "latexcraft:pearlescent_jelly_leviathan_spawn_egg"
                            ),
                            "codex.latexcraft.s53.r.tip",
                            false
                    )
            ),
            // Spread 50 — Ch. XVII: 12 Biomes (2 Deep Underground Cavern Biomes) + 4 Cavern Mobs (61 Living Species)
            new Spread(50, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s56.l.title",
                            "codex.latexcraft.s56.l.body",
                            null,
                            List.of(
                                    "latexcraft:amethyst_geode_bricks",
                                    "latexcraft:glowing_spore_blossom_hanging",
                                    "latexcraft:obsidian_crystal_cluster_tall",
                                    "latexcraft:hydrothermal_vent_chimney",
                                    "latexcraft:music_disc_crystal_caverns",
                                    "latexcraft:music_disc_abyssal_depths"
                            ),
                            "codex.latexcraft.s56.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s56.r.title",
                            "codex.latexcraft.s56.r.body",
                            null,
                            List.of(
                                    "latexcraft:crimson_cavern_serpent_spawn_egg",
                                    "latexcraft:pearlescent_jelly_leviathan_spawn_egg",
                                    "latexcraft:obsidian_cave_centipede_spawn_egg",
                                    "latexcraft:coral_mimic_crab_spawn_egg",
                                    "latexcraft:bioluminescent_cave_axolotl_spawn_egg",
                                    "latexcraft:obsidian_gargoyle_statue"
                            ),
                            "codex.latexcraft.s56.r.tip",
                            false
                    )
            ),
            // Spread 51 — Ch. XVII: Mega #14 Geode Basilica & Mega #15 Sovereign Colosseum + 13 Wonders (140/140 Atlas)
            new Spread(51, "primordial_sovereigns_and_monuments",
                    new PageSpec(
                            "codex.latexcraft.s57.l.title",
                            "codex.latexcraft.s57.l.body",
                            null,
                            List.of(
                                    "latexcraft:sovereign_summon_altar",
                                    "latexcraft:obsidian_pipe_organ",
                                    "latexcraft:amethyst_crystal_anvil",
                                    "latexcraft:velvet_alchemy_cauldron",
                                    "latexcraft:latex_resonance_beacon",
                                    "latexcraft:obsidian_portal_waystone"
                            ),
                            "codex.latexcraft.s57.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s57.r.title",
                            "codex.latexcraft.s57.r.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_structure_compass",
                                    "latexcraft:velvet_bridle_whistle",
                                    "latexcraft:abyssal_manta_lure",
                                    "latexcraft:archon_halo_pedestal",
                                    "latexcraft:hydra_crown_pedestal",
                                    "latexcraft:obsidian_sovereign_throne"
                            ),
                            "codex.latexcraft.s57.r.tip",
                            false
                    )
            ),
            // Spread 52 — Ch. XVIII: Boss V & VI Weapons/Charms + Sovereign Abyssal Toolset
            new Spread(52, "centennial_arsenal_and_gallery",
                    new PageSpec(
                            "codex.latexcraft.s46.l.title",
                            "codex.latexcraft.s46.l.body",
                            null,
                            List.of(
                                    "latexcraft:empress_obsidian_scepter",
                                    "latexcraft:colossus_vulcan_hammer",
                                    "latexcraft:empress_velvet_veil_charm",
                                    "latexcraft:colossus_magma_core_charm",
                                    "latexcraft:sovereign_abyssal_whip",
                                    "latexcraft:seraph_crimson_glaive"
                            ),
                            "codex.latexcraft.s46.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s46.r.title",
                            "codex.latexcraft.s46.r.body",
                            null,
                            List.of(
                                    "latexcraft:sovereign_abyssal_pickaxe",
                                    "latexcraft:sovereign_abyssal_axe",
                                    "latexcraft:sovereign_abyssal_shovel",
                                    "latexcraft:sovereign_abyssal_hoe",
                                    "latexcraft:sovereign_crystal_bow",
                                    "latexcraft:sovereign_abyssal_chestplate"
                            ),
                            "codex.latexcraft.s46.r.tip",
                            false
                    )
            ),
            // Spread 53 — Ch. XVIII: 8 Original Latex Dimension Paintings + 8 Interactive Royal & Lab Decor Blocks
            new Spread(53, "centennial_arsenal_and_gallery",
                    new PageSpec(
                            "codex.latexcraft.s47.l.title",
                            "codex.latexcraft.s47.l.body",
                            null,
                            List.of(
                                    "minecraft:painting",
                                    "latexcraft:rose_stained_glass_window",
                                    "latexcraft:violet_stained_glass_window",
                                    "latexcraft:hanging_velvet_drape_arch",
                                    "latexcraft:gilded_bookshelf_archive",
                                    "latexcraft:velvet_banner_pillar"
                            ),
                            "codex.latexcraft.s47.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s47.r.title",
                            "codex.latexcraft.s47.r.body",
                            null,
                            List.of(
                                    "latexcraft:velvet_canopy_bed",
                                    "latexcraft:chrome_jukebox_console",
                                    "latexcraft:obsidian_fireplace_hearth",
                                    "latexcraft:crystal_prism_lamp",
                                    "latexcraft:latex_fountain_basin",
                                    "latexcraft:chrome_observation_monitor"
                            ),
                            "codex.latexcraft.s47.r.tip",
                            false
                    )
            ),
            // Spread 54 — Ch. XVIII: Complete 8/8 Boss Weapons & 8/8 Boss Charms + 4 Playable Music Discs
            new Spread(54, "centennial_arsenal_and_gallery",
                    new PageSpec(
                            "codex.latexcraft.s50.l.title",
                            "codex.latexcraft.s50.l.body",
                            null,
                            List.of(
                                    "latexcraft:behemoth_abyssal_trident",
                                    "latexcraft:matriarch_prismatic_staff",
                                    "latexcraft:behemoth_hadal_gill_charm",
                                    "latexcraft:matriarch_prism_focus_charm",
                                    "latexcraft:empress_obsidian_scepter",
                                    "latexcraft:colossus_vulcan_hammer"
                            ),
                            "codex.latexcraft.s50.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s50.r.title",
                            "codex.latexcraft.s50.r.body",
                            null,
                            List.of(
                                    "latexcraft:music_disc_velvet_twilight",
                                    "latexcraft:music_disc_abyssal_depths",
                                    "latexcraft:music_disc_obsidian_citadel",
                                    "latexcraft:music_disc_boss_sovereigns",
                                    "latexcraft:chrome_jukebox_console",
                                    "minecraft:jukebox"
                            ),
                            "codex.latexcraft.s50.r.tip",
                            false
                    )
            ),
            // Spread 55 — Ch. XVIII: 4 Interactive Functional Machines + 12 Architectural Family Pieces & 83 Advancements
            new Spread(55, "centennial_arsenal_and_gallery",
                    new PageSpec(
                            "codex.latexcraft.s51.l.title",
                            "codex.latexcraft.s51.l.body",
                            null,
                            List.of(
                                    "latexcraft:latex_resonance_beacon",
                                    "latexcraft:amethyst_crystal_anvil",
                                    "latexcraft:obsidian_portal_waystone",
                                    "latexcraft:velvet_alchemy_cauldron",
                                    "latexcraft:resonance_return_shard",
                                    "latexcraft:processed_latex_orb"
                            ),
                            "codex.latexcraft.s51.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s51.r.title",
                            "codex.latexcraft.s51.r.body",
                            null,
                            List.of(
                                    "latexcraft:gilded_obsidian_stairs",
                                    "latexcraft:gilded_obsidian_door",
                                    "latexcraft:gilded_obsidian_trapdoor",
                                    "latexcraft:velvet_obsidian_stairs",
                                    "latexcraft:amethyst_crystal_wall",
                                    "latexcraft:bioluminescent_hanging_lantern"
                            ),
                            "codex.latexcraft.s51.r.tip",
                            false
                    )
            ),
            // Spread 56 — Ch. XVIII: Supreme 10/10 Boss Weapons & Charms + 6 Music Discs & 12 Original Paintings
            new Spread(56, "centennial_arsenal_and_gallery",
                    new PageSpec(
                            "codex.latexcraft.s54.l.title",
                            "codex.latexcraft.s54.l.body",
                            null,
                            List.of(
                                    "latexcraft:archon_eclipse_scythe",
                                    "latexcraft:hydra_velvet_glaive",
                                    "latexcraft:archon_eclipse_charm",
                                    "latexcraft:hydra_regeneration_charm",
                                    "latexcraft:behemoth_abyssal_trident",
                                    "latexcraft:matriarch_prismatic_staff"
                            ),
                            "codex.latexcraft.s54.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s54.r.title",
                            "codex.latexcraft.s54.r.body",
                            null,
                            List.of(
                                    "latexcraft:music_disc_crystal_caverns",
                                    "latexcraft:music_disc_eclipse_pantheon",
                                    "latexcraft:music_disc_velvet_twilight",
                                    "latexcraft:music_disc_boss_sovereigns",
                                    "minecraft:painting",
                                    "latexcraft:chrome_jukebox_console"
                            ),
                            "codex.latexcraft.s54.r.tip",
                            false
                    )
            ),
            // Spread 57 — Ch. XVIII: 10 Luxury Decor Blocks & Pipe Organ + 93 Apotheosis Goals & Tech Compatibility
            new Spread(57, "centennial_arsenal_and_gallery",
                    new PageSpec(
                            "codex.latexcraft.s55.l.title",
                            "codex.latexcraft.s55.l.body",
                            null,
                            List.of(
                                    "latexcraft:obsidian_pipe_organ",
                                    "latexcraft:velvet_royal_rug_carpet",
                                    "latexcraft:amethyst_crystal_globe",
                                    "latexcraft:gilded_wall_sconce",
                                    "latexcraft:bioluminescent_bonsai_pot",
                                    "latexcraft:velvet_cushion_ottoman"
                            ),
                            "codex.latexcraft.s55.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s55.r.title",
                            "codex.latexcraft.s55.r.body",
                            null,
                            List.of(
                                    "latexcraft:chrome_specimen_display_case",
                                    "latexcraft:obsidian_arched_window_frame",
                                    "latexcraft:chrome_control_console_desk",
                                    "latexcraft:rose_quartz_pedestal_table",
                                    "latexcraft:vulcanizer",
                                    "latexcraft:processed_latex_orb"
                            ),
                            "codex.latexcraft.s55.r.tip",
                            false
                    )
            ),
            // Spread 58 — Ch. XVIII: Celestial Shooting Stars & Goo-Rain FX + 10 Grand Lighting & Royal Decor
            new Spread(58, "centennial_arsenal_and_gallery",
                    new PageSpec(
                            "codex.latexcraft.s58.l.title",
                            "codex.latexcraft.s58.l.body",
                            null,
                            List.of(
                                    "latexcraft:obsidian_crystal_cluster_tall",
                                    "latexcraft:glowing_spore_blossom_hanging",
                                    "latexcraft:crimson_velvet_cap_fungus",
                                    "latexcraft:bioluminescent_hanging_lantern",
                                    "latexcraft:liquid_goo_bucket",
                                    "latexcraft:rose_crystal_spire"
                            ),
                            "codex.latexcraft.s58.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s58.r.title",
                            "codex.latexcraft.s58.r.body",
                            null,
                            List.of(
                                    "latexcraft:latex_crystal_chandelier",
                                    "latexcraft:rose_stained_glass_window",
                                    "latexcraft:violet_stained_glass_window",
                                    "latexcraft:amethyst_crystal_globe",
                                    "latexcraft:gilded_wall_sconce",
                                    "latexcraft:velvet_royal_rug_carpet"
                            ),
                            "codex.latexcraft.s58.r.tip",
                            false
                    )
            ),
            // Spread 59 — Ch. XVIII: 10/10 Supreme Boss Pantheon + 100/100 Definitive Masterwork Advancements
            new Spread(59, "centennial_arsenal_and_gallery",
                    new PageSpec(
                            "codex.latexcraft.s59.l.title",
                            "codex.latexcraft.s59.l.body",
                            null,
                            List.of(
                                    "latexcraft:archon_eclipse_scythe",
                                    "latexcraft:hydra_velvet_glaive",
                                    "latexcraft:behemoth_abyssal_trident",
                                    "latexcraft:matriarch_prismatic_staff",
                                    "latexcraft:empress_obsidian_scepter",
                                    "latexcraft:colossus_vulcan_hammer"
                            ),
                            "codex.latexcraft.s59.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s59.r.title",
                            "codex.latexcraft.s59.r.body",
                            null,
                            List.of(
                                    "latexcraft:archon_eclipse_halo",
                                    "latexcraft:hydra_velvet_crown",
                                    "latexcraft:behemoth_abyssal_fang",
                                    "latexcraft:matriarch_prismatic_crown",
                                    "latexcraft:sovereign_abyssal_crown",
                                    "latexcraft:latex_codex"
                            ),
                            "codex.latexcraft.s59.r.tip",
                            false
                    )
            ),
            // =================================================================
            // Volume II — Codex V4 Omega Chapters (Chapters XIX–XXVI, Spreads 60–77)
            // =================================================================
            // Spread 60 — Ch. XIX: 62-Biome Dimension Atlas + Deep -64..320 Caverns
            new Spread(60, "omega_dimension",
                    new PageSpec(
                            "codex.latexcraft.s60.l.title",
                            "codex.latexcraft.s60.l.body",
                            null,
                            List.of(
                                    "latexcraft:banyan_rubber_log",
                                    "latexcraft:weeping_white_latex_log",
                                    "latexcraft:v3_geo_spire_emissive_obsidian_needle",
                                    "latexcraft:v3_flora_aqua_neon_kelp",
                                    "latexcraft:v3_geo_gem_prismatic_cluster_large",
                                    "latexcraft:v3_geo_rock_molten_veined"
                            ),
                            "codex.latexcraft.s60.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s60.r.title",
                            "codex.latexcraft.s60.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_geo_spire_rubber_stalactite",
                                    "latexcraft:v3_geo_spire_rubber_stalagmite",
                                    "latexcraft:v3_flora_fungi_cave_umbrella",
                                    "latexcraft:v3_geo_rock_abyssal_stone",
                                    "latexcraft:v3_geo_gem_vulcanite_cluster_large",
                                    "latexcraft:v3_geo_spire_thermal_chimney_vent"
                            ),
                            "codex.latexcraft.s60.r.tip",
                            false
                    )
            ),
            // Spread 61 — Ch. XIX: Molten Black Latex Lava + Fluidity Overhaul & Heat Armor
            new Spread(61, "omega_dimension",
                    new PageSpec(
                            "codex.latexcraft.s61.l.title",
                            "codex.latexcraft.s61.l.body",
                            null,
                            List.of(
                                    "latexcraft:molten_latex_bucket",
                                    "latexcraft:vulcanized_basalt",
                                    "latexcraft:crimson_resin_stone",
                                    "latexcraft:v3_geo_rock_molten_veined",
                                    "latexcraft:v3_geo_spire_molten_vein_spike",
                                    "latexcraft:molten_latex_foundry"
                            ),
                            "codex.latexcraft.s61.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s61.r.title",
                            "codex.latexcraft.s61.r.body",
                            null,
                            List.of(
                                    "latexcraft:black_liquid_latex_bucket",
                                    "latexcraft:white_liquid_latex_bucket",
                                    "latexcraft:liquid_goo_bucket",
                                    "latexcraft:molten_latex_bucket",
                                    "latexcraft:rubber_steel_chestplate",
                                    "latexcraft:sovereign_abyssal_chestplate"
                            ),
                            "codex.latexcraft.s61.r.tip",
                            false
                    )
            ),
            // Spread 62 — Ch. XX: 26 Dimension Vanilla & Tech Ores + Tag Parity & Centrifuge
            new Spread(62, "omega_ores_minerals",
                    new PageSpec(
                            "codex.latexcraft.s62.l.title",
                            "codex.latexcraft.s62.l.body",
                            null,
                            List.of(
                                    "latexcraft:vulcanized_iron_ore",
                                    "latexcraft:vulcanized_copper_ore",
                                    "latexcraft:vulcanized_gold_ore",
                                    "latexcraft:abyssal_diamond_ore",
                                    "latexcraft:abyssal_emerald_ore",
                                    "latexcraft:abyssal_platinum_ore"
                            ),
                            "codex.latexcraft.s62.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s62.r.title",
                            "codex.latexcraft.s62.r.body",
                            null,
                            List.of(
                                    "latexcraft:vulcanized_zinc_ore",
                                    "latexcraft:vulcanized_aluminum_ore",
                                    "latexcraft:vulcanized_nickel_ore",
                                    "latexcraft:abyssal_silver_ore",
                                    "latexcraft:vulcanized_redstone_ore",
                                    "latexcraft:abyssal_lapis_ore"
                            ),
                            "codex.latexcraft.s62.r.tip",
                            false
                    )
            ),
            // Spread 63 — Ch. XX: 6 Core LatexCraft Minerals + 6 Deep & Apex Minerals
            new Spread(63, "omega_ores_minerals",
                    new PageSpec(
                            "codex.latexcraft.s63.l.title",
                            "codex.latexcraft.s63.l.body",
                            null,
                            List.of(
                                    "latexcraft:vulcanite_ingot",
                                    "latexcraft:carbon_black_dust",
                                    "latexcraft:elastium_ingot",
                                    "latexcraft:chrome_ferrite_ingot",
                                    "latexcraft:cinnabar_crystal",
                                    "latexcraft:phosphor_crystal"
                            ),
                            "codex.latexcraft.s63.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s63.r.title",
                            "codex.latexcraft.s63.r.body",
                            null,
                            List.of(
                                    "latexcraft:abyssal_latexite_ingot",
                                    "latexcraft:polished_obsidian_quartz",
                                    "latexcraft:silicone_beryl_crystal",
                                    "latexcraft:ferro_polymer_ingot",
                                    "latexcraft:prismatic_amber_gem",
                                    "latexcraft:aether_elastomer_ingot"
                            ),
                            "codex.latexcraft.s63.r.tip",
                            false
                    )
            ),
            // Spread 64 — Ch. XX: 24 Vulcanized/Abyssal Mineral Strata + Refined Plates & Sheets
            new Spread(64, "omega_ores_minerals",
                    new PageSpec(
                            "codex.latexcraft.s64.l.title",
                            "codex.latexcraft.s64.l.body",
                            null,
                            List.of(
                                    "latexcraft:vulcanized_vulcanite_ore",
                                    "latexcraft:vulcanized_elastium_ore",
                                    "latexcraft:vulcanized_cinnabar_resin_ore",
                                    "latexcraft:abyssal_latexite_ore",
                                    "latexcraft:abyssal_prismatic_amber_ore",
                                    "latexcraft:abyssal_aether_elastomer_ore"
                            ),
                            "codex.latexcraft.s64.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s64.r.title",
                            "codex.latexcraft.s64.r.body",
                            null,
                            List.of(
                                    "latexcraft:elastium_sheet",
                                    "latexcraft:chrome_ferrite_plate",
                                    "latexcraft:ferro_polymer_plate",
                                    "latexcraft:refined_silicone",
                                    "latexcraft:molten_foundry_obsidian_rubber_ingot",
                                    "latexcraft:steel_laminator_boss_armor_lining"
                            ),
                            "codex.latexcraft.s64.r.tip",
                            false
                    )
            ),
            // Spread 65 — Ch. XXI: Industrial Vulcanizer & Extruder + Molten Foundry & Laminator
            new Spread(65, "omega_machines",
                    new PageSpec(
                            "codex.latexcraft.s65.l.title",
                            "codex.latexcraft.s65.l.body",
                            null,
                            List.of(
                                    "latexcraft:industrial_vulcanizer",
                                    "latexcraft:polymer_extruder",
                                    "latexcraft:vulcanizer_hardened_core",
                                    "latexcraft:vulcanizer_elastomer_plate",
                                    "latexcraft:polymer_extruder_weapon_chassis",
                                    "latexcraft:polymer_extruder_armor_plate"
                            ),
                            "codex.latexcraft.s65.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s65.r.title",
                            "codex.latexcraft.s65.r.body",
                            null,
                            List.of(
                                    "latexcraft:molten_latex_foundry",
                                    "latexcraft:steel_rubber_laminator",
                                    "latexcraft:molten_foundry_steel_ingot",
                                    "latexcraft:molten_foundry_structural_beam",
                                    "latexcraft:steel_laminator_armored_plate",
                                    "latexcraft:steel_laminator_ballistic_mesh"
                            ),
                            "codex.latexcraft.s65.r.tip",
                            false
                    )
            ),
            // Spread 66 — Ch. XXI: Centrifuge & Curing Autoclave + Synthesizer, Infuser & Condenser
            new Spread(66, "omega_machines",
                    new PageSpec(
                            "codex.latexcraft.s66.l.title",
                            "codex.latexcraft.s66.l.body",
                            null,
                            List.of(
                                    "latexcraft:polymer_centrifuge",
                                    "latexcraft:curing_autoclave",
                                    "latexcraft:vulcanite_dust",
                                    "latexcraft:ferro_polymer_dust",
                                    "latexcraft:aether_elastomer_dust",
                                    "latexcraft:steel_laminator_hydraulic_seal"
                            ),
                            "codex.latexcraft.s66.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s66.r.title",
                            "codex.latexcraft.s66.r.body",
                            null,
                            List.of(
                                    "latexcraft:bio_resin_synthesizer",
                                    "latexcraft:latex_steel_infuser",
                                    "latexcraft:vacuum_latex_condenser",
                                    "latexcraft:bio_synthesizer_neon_core",
                                    "latexcraft:infusion_chamber_relic_matrix",
                                    "latexcraft:vacuum_condenser_rubber_pearl"
                            ),
                            "codex.latexcraft.s66.r.tip",
                            false
                    )
            ),
            // Spread 67 — Ch. XXII: Bioluminescent Reefs (8) + Benthic & Predators (7) = 15 Aquatic
            new Spread(67, "omega_fauna",
                    new PageSpec(
                            "codex.latexcraft.s67.l.title",
                            "codex.latexcraft.s67.l.body",
                            null,
                            List.of(
                                    "latexcraft:v3_opalescent_koi_shoal_spawn_egg",
                                    "latexcraft:v3_luminous_manta_ray_spawn_egg",
                                    "latexcraft:v3_neon_jellyfish_drifter_spawn_egg",
                                    "latexcraft:v3_phantom_comb_jelly_spawn_egg",
                                    "latexcraft:v3_crystal_reef_seahorse_spawn_egg",
                                    "latexcraft:v3_phosphor_nautilus_spawn_egg"
                            ),
                            "codex.latexcraft.s67.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s67.r.title",
                            "codex.latexcraft.s67.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_rubber_shell_crab_spawn_egg",
                                    "latexcraft:v3_trench_lantern_squid_spawn_egg",
                                    "latexcraft:v3_glowing_sea_dragon_spawn_egg",
                                    "latexcraft:v3_abyssal_angler_eel_spawn_egg",
                                    "latexcraft:v3_biolum_latex_shark_spawn_egg",
                                    "latexcraft:v3_radiant_sea_serpent_spawn_egg"
                            ),
                            "codex.latexcraft.s67.r.tip",
                            false
                    )
            ),
            // Spread 68 — Ch. XXII: Lush & Volcanic Wildlife (8) + Crystal & Cavern Mobs (6)
            new Spread(68, "omega_fauna",
                    new PageSpec(
                            "codex.latexcraft.s68.l.title",
                            "codex.latexcraft.s68.l.body",
                            null,
                            List.of(
                                    "latexcraft:v3_canopy_latex_glider_spawn_egg",
                                    "latexcraft:v3_velvet_stalker_lynx_spawn_egg",
                                    "latexcraft:v3_amber_sap_beetle_spawn_egg",
                                    "latexcraft:v3_molten_latex_strider_spawn_egg",
                                    "latexcraft:v3_obsidian_spire_golem_spawn_egg",
                                    "latexcraft:v3_cinder_ember_wisp_spawn_egg"
                            ),
                            "codex.latexcraft.s68.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s68.r.title",
                            "codex.latexcraft.s68.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_prismatic_crystal_stag_spawn_egg",
                                    "latexcraft:v3_ferro_polymer_sentinel_spawn_egg",
                                    "latexcraft:v3_chrome_drone_automaton_spawn_egg",
                                    "latexcraft:v3_cavern_echo_stalker_spawn_egg",
                                    "latexcraft:v3_goo_mimic_chest_spawn_egg",
                                    "latexcraft:v3_subterranean_drill_worm_spawn_egg"
                            ),
                            "codex.latexcraft.s68.r.tip",
                            false
                    )
            ),
            // Spread 69 — Ch. XXII: The 4 Fanatic Orders + Aquatic & Mob Reagents
            new Spread(69, "omega_fauna",
                    new PageSpec(
                            "codex.latexcraft.s69.l.title",
                            "codex.latexcraft.s69.l.body",
                            null,
                            List.of(
                                    "latexcraft:v3_fanatic_acolyte_spawn_egg",
                                    "latexcraft:v3_fanatic_flagellant_spawn_egg",
                                    "latexcraft:v3_fanatic_cenobite_warden_spawn_egg",
                                    "latexcraft:v3_fanatic_chorister_spawn_egg",
                                    "latexcraft:v3_fanatic_cloth",
                                    "latexcraft:v3_decor_fanatic_banner_totem"
                            ),
                            "codex.latexcraft.s69.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s69.r.title",
                            "codex.latexcraft.s69.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_luminous_manta_membrane",
                                    "latexcraft:v3_biolum_latex_shark_scale",
                                    "latexcraft:v3_radiant_sea_serpent_core",
                                    "latexcraft:v3_phosphor_nautilus_shell",
                                    "latexcraft:v3_glowing_sea_dragon_amber_droplet",
                                    "latexcraft:v3_cinder_ember_wisp_dust"
                            ),
                            "codex.latexcraft.s69.r.tip",
                            false
                    )
            ),
            // Spread 70 — Ch. XXIII: 5 Heavy 3D Melee Weapons + 5 Ranged & Conduit Arms
            new Spread(70, "omega_weapons_gear",
                    new PageSpec(
                            "codex.latexcraft.s70.l.title",
                            "codex.latexcraft.s70.l.body",
                            null,
                            List.of(
                                    "latexcraft:v3_molten_latex_flail",
                                    "latexcraft:v3_rubber_steel_greatsword",
                                    "latexcraft:v3_fanatic_censer_scythe",
                                    "latexcraft:v3_elastic_shock_hammer",
                                    "latexcraft:v3_pressurized_latex_sawblade",
                                    "latexcraft:polymer_extruder_weapon_chassis"
                            ),
                            "codex.latexcraft.s70.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s70.r.title",
                            "codex.latexcraft.s70.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_vulcanized_rail_harpoon",
                                    "latexcraft:v3_chrome_polymer_crossbow",
                                    "latexcraft:v3_tendril_grapple_whip",
                                    "latexcraft:v3_molten_core_staff",
                                    "latexcraft:v3_abyssal_biolum_trident",
                                    "latexcraft:infusion_chamber_weapon_blank"
                            ),
                            "codex.latexcraft.s70.r.tip",
                            false
                    )
            ),
            // Spread 71 — Ch. XXIII: 6 Boss-Tier Apex Arms + Shields, Grappling Hook & Boss Compass
            new Spread(71, "omega_weapons_gear",
                    new PageSpec(
                            "codex.latexcraft.s71.l.title",
                            "codex.latexcraft.s71.l.body",
                            null,
                            List.of(
                                    "latexcraft:v3_leviathan_magma_cleaver",
                                    "latexcraft:v3_inquisitor_judgment_halberd",
                                    "latexcraft:v3_kraken_abyssal_scepter",
                                    "latexcraft:v3_juggernaut_pilebunker_gauntlet",
                                    "latexcraft:v3_seraph_prismatic_lance",
                                    "latexcraft:v3_goomother_hive_blade"
                            ),
                            "codex.latexcraft.s71.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s71.r.title",
                            "codex.latexcraft.s71.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_ferro_polymer_riot_shield",
                                    "latexcraft:v3_prismatic_barrier_aegis",
                                    "latexcraft:v3_elastomer_grappling_hook",
                                    "latexcraft:v3_omega_boss_locator_compass",
                                    "latexcraft:elastium_ingot",
                                    "latexcraft:aether_elastomer_ingot"
                            ),
                            "codex.latexcraft.s71.r.tip",
                            false
                    )
            ),
            // Spread 72 — Ch. XXIV: Giant Bosses I–IV (Leviathan, Inquisitor, Kraken, Juggernaut)
            new Spread(72, "omega_bosses_arenas",
                    new PageSpec(
                            "codex.latexcraft.s72.l.title",
                            "codex.latexcraft.s72.l.body",
                            null,
                            List.of(
                                    "latexcraft:v3_obsidian_leviathan_spawn_egg",
                                    "latexcraft:v3_leviathan_summon_altar",
                                    "latexcraft:v3_obsidian_leviathan_heart",
                                    "latexcraft:v3_arch_inquisitor_spawn_egg",
                                    "latexcraft:v3_inquisitor_summon_altar",
                                    "latexcraft:v3_inquisitor_seal_relic"
                            ),
                            "codex.latexcraft.s72.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s72.r.title",
                            "codex.latexcraft.s72.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_abyssal_kraken_empress_spawn_egg",
                                    "latexcraft:v3_kraken_summon_altar",
                                    "latexcraft:v3_kraken_abyssal_pearl",
                                    "latexcraft:v3_ferro_juggernaut_spawn_egg",
                                    "latexcraft:v3_juggernaut_summon_altar",
                                    "latexcraft:v3_juggernaut_reactor_core"
                            ),
                            "codex.latexcraft.s72.r.tip",
                            false
                    )
            ),
            // Spread 73 — Ch. XXIV: Giant Bosses V–VI (Seraph, Goo-Mother) + 6 Mega-Arenas & Ward Seals
            new Spread(73, "omega_bosses_arenas",
                    new PageSpec(
                            "codex.latexcraft.s73.l.title",
                            "codex.latexcraft.s73.l.body",
                            null,
                            List.of(
                                    "latexcraft:v3_prismatic_seraph_spawn_egg",
                                    "latexcraft:v3_seraph_summon_altar",
                                    "latexcraft:v3_seraph_prism_crown",
                                    "latexcraft:v3_primordial_goomother_spawn_egg",
                                    "latexcraft:v3_goomother_summon_altar",
                                    "latexcraft:v3_goomother_brood_core"
                            ),
                            "codex.latexcraft.s73.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s73.r.title",
                            "codex.latexcraft.s73.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_struct_arena_sealed_trim",
                                    "latexcraft:v3_struct_caldera_arena_pillar",
                                    "latexcraft:v3_struct_abyssal_sanctuary_pillar",
                                    "latexcraft:v3_decor_boss_trophy_plinth",
                                    "latexcraft:v3_omega_boss_locator_compass",
                                    "latexcraft:v3_decor_ancient_seal_monolith"
                            ),
                            "codex.latexcraft.s73.r.tip",
                            false
                    )
            ),
            // Spread 74 — Ch. XXIV: 3 Colossal Fanatic Cathedrals + 3 Megastructures & 6 Underground Dungeons
            new Spread(74, "omega_bosses_arenas",
                    new PageSpec(
                            "codex.latexcraft.s74.l.title",
                            "codex.latexcraft.s74.l.body",
                            null,
                            List.of(
                                    "latexcraft:v3_struct_carved_fanatic_relief_bricks",
                                    "latexcraft:v3_struct_fluted_temple_column",
                                    "latexcraft:v3_struct_gothic_arch_trim",
                                    "latexcraft:v3_decor_rose_window",
                                    "latexcraft:v3_decor_fanatic_effigy_statue",
                                    "latexcraft:v3_decor_ornate_temple_lectern"
                            ),
                            "codex.latexcraft.s74.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s74.r.title",
                            "codex.latexcraft.s74.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_struct_ribbed_bulkhead",
                                    "latexcraft:v3_struct_sunken_phosphor_bricks",
                                    "latexcraft:v3_struct_obsidian_latex_fortress_brick",
                                    "latexcraft:v3_decor_bulkhead_door",
                                    "latexcraft:v3_decor_cracked_vault_lockbox",
                                    "latexcraft:v3_decor_illuminated_waystone"
                            ),
                            "codex.latexcraft.s74.r.tip",
                            false
                    )
            ),
            // Spread 75 — Ch. XXV: Multi-Profile FBX Outfits (Callie DEFAULT & Zae humanoid_slim) + Tuning
            new Spread(75, "omega_fbx_goo",
                    new PageSpec(
                            "codex.latexcraft.s75.l.title",
                            "codex.latexcraft.s75.l.body",
                            null,
                            List.of(
                                    "latexcraft:latex_catsuit_chest",
                                    "latexcraft:latex_catsuit_leggings",
                                    "latexcraft:latex_gloves",
                                    "latexcraft:latex_boots",
                                    "latexcraft:latex_heels",
                                    "latexcraft:latex_harness"
                            ),
                            "codex.latexcraft.s75.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s75.r.title",
                            "codex.latexcraft.s75.r.body",
                            null,
                            List.of(
                                    "latexcraft:gas_mask",
                                    "latexcraft:tactical_gas_mask",
                                    "latexcraft:latex_collar",
                                    "latexcraft:reinforced_collar",
                                    "latexcraft:rubber_steel_helmet",
                                    "latexcraft:rubber_steel_chestplate"
                            ),
                            "codex.latexcraft.s75.r.tip",
                            false
                    )
            ),
            // Spread 76 — Ch. XXV: Dual Goo Coating System (FBX + Vanilla) + 4 Visual Goo Variants
            new Spread(76, "omega_fbx_goo",
                    new PageSpec(
                            "codex.latexcraft.s76.l.title",
                            "codex.latexcraft.s76.l.body",
                            null,
                            List.of(
                                    "latexcraft:goo_sprayer",
                                    "latexcraft:latex_goo_ball",
                                    "latexcraft:black_liquid_latex_bucket",
                                    "latexcraft:white_liquid_latex_bucket",
                                    "latexcraft:liquid_goo_bucket",
                                    "latexcraft:molten_latex_bucket"
                            ),
                            "codex.latexcraft.s76.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s76.r.title",
                            "codex.latexcraft.s76.r.body",
                            null,
                            List.of(
                                    "latexcraft:latex_shower",
                                    "latexcraft:bio_synthesizer_gel",
                                    "latexcraft:v3_flora_vine_dripping_black",
                                    "latexcraft:v3_flora_vine_white_silk",
                                    "latexcraft:v3_flora_vine_glowing_spore",
                                    "latexcraft:v3_decor_specimen_tube"
                            ),
                            "codex.latexcraft.s76.r.tip",
                            false
                    )
            ),
            // Spread 77 — Ch. XXVI: 40 Trees, Flora & Arch Kit + 206 CristelLib Atlas, Audio & Shaders
            new Spread(77, "omega_atlas_craft",
                    new PageSpec(
                            "codex.latexcraft.s77.l.title",
                            "codex.latexcraft.s77.l.body",
                            null,
                            List.of(
                                    "latexcraft:banyan_rubber_planks",
                                    "latexcraft:crystal_blossom_leaves",
                                    "latexcraft:v3_flora_fungi_cyan_lantern",
                                    "latexcraft:v3_struct_vulcanized_ashlar_bricks",
                                    "latexcraft:v3_decor_obsidian_brazier_crimson",
                                    "latexcraft:v3_decor_jelly_lantern"
                            ),
                            "codex.latexcraft.s77.l.tip",
                            false
                    ),
                    new PageSpec(
                            "codex.latexcraft.s77.r.title",
                            "codex.latexcraft.s77.r.body",
                            null,
                            List.of(
                                    "latexcraft:v3_decor_crystal_resonance_bell",
                                    "latexcraft:v3_decor_conduit_obelisk",
                                    "latexcraft:v3_decor_control_console",
                                    "latexcraft:v3_decor_abyssal_sonar_buoy",
                                    "latexcraft:v3_omega_boss_locator_compass",
                                    "latexcraft:latex_codex"
                            ),
                            "codex.latexcraft.s77.r.tip",
                            false
                    )
            )
    );

    private LatexCodexData() {}

    public static List<Chapter> chapters() {
        return CHAPTERS;
    }

    public static List<Spread> spreads() {
        return SPREADS;
    }

    public static int spreadCount() {
        return SPREADS.size();
    }

    public static int clampSpread(int index) {
        if (SPREADS.isEmpty()) {
            return 0;
        }
        return Math.max(0, Math.min(SPREADS.size() - 1, index));
    }

    public static int nextSpread(int current) {
        return clampSpread(current + 1);
    }

    public static int prevSpread(int current) {
        return clampSpread(current - 1);
    }

    public static Chapter chapterById(String chapterId) {
        for (Chapter ch : CHAPTERS) {
            if (ch.id().equals(chapterId)) {
                return ch;
            }
        }
        return CHAPTERS.getFirst();
    }

    public static Chapter chapterForSpread(int spreadIndex) {
        Spread s = SPREADS.get(clampSpread(spreadIndex));
        return chapterById(s.chapterId());
    }

    public static int chapterNumber(Chapter chapter) {
        int idx = CHAPTERS.indexOf(chapter);
        return idx < 0 ? 1 : (idx + 1);
    }

    /** Returns total dual-spine bookmark volumes (Volume I: Ch. I–XVIII, Volume II Omega: Ch. XIX–XXVI). */
    public static int volumeCount() {
        return CHAPTERS.size() > CLASSIC_CHAPTER_COUNT ? 2 : 1;
    }

    public static int clampVolume(int volume) {
        return Math.max(0, Math.min(volumeCount() - 1, volume));
    }

    public static int volumeForChapterIndex(int chapterIndex) {
        return chapterIndex < CLASSIC_CHAPTER_COUNT ? 0 : 1;
    }

    public static int volumeForChapter(Chapter chapter) {
        int idx = CHAPTERS.indexOf(chapter);
        return volumeForChapterIndex(Math.max(0, idx));
    }

    /** Returns the ordered chapters belonging to the given bookmark spine volume (0 = I–XVIII, 1 = XIX–XXVI). */
    public static List<Chapter> chaptersInVolume(int volume) {
        int clamped = clampVolume(volume);
        if (clamped == 0) {
            return CHAPTERS.subList(0, Math.min(CLASSIC_CHAPTER_COUNT, CHAPTERS.size()));
        }
        return CHAPTERS.subList(Math.min(CLASSIC_CHAPTER_COUNT, CHAPTERS.size()), CHAPTERS.size());
    }

    /** Returns the left-spine tab count for a volume (9 for Vol. I 9L/9R; 4 for Vol. II 4L/4R). */
    public static int leftTabCountForVolume(int volume) {
        int count = chaptersInVolume(volume).size();
        return (count + 1) / 2;
    }

    /** Returns total paginated Table of Contents pages (each showing at most {@link #TOC_MAX_ROWS_PER_PAGE} rows). */
    public static int tocPageCount() {
        if (CHAPTERS.isEmpty()) {
            return 1;
        }
        return (CHAPTERS.size() + TOC_MAX_ROWS_PER_PAGE - 1) / TOC_MAX_ROWS_PER_PAGE;
    }

    public static int clampTocPage(int tocPage) {
        return Math.max(0, Math.min(tocPageCount() - 1, tocPage));
    }

    public static int tocPageForChapterIndex(int chapterIndex) {
        return clampTocPage(Math.max(0, chapterIndex) / TOC_MAX_ROWS_PER_PAGE);
    }

    /** Returns the chapters displayed on the given 0-based Table of Contents page. */
    public static List<Chapter> chaptersForTocPage(int tocPage) {
        int clamped = clampTocPage(tocPage);
        int start = clamped * TOC_MAX_ROWS_PER_PAGE;
        int end = Math.min(CHAPTERS.size(), start + TOC_MAX_ROWS_PER_PAGE);
        return CHAPTERS.subList(start, end);
    }

    /** Returns every non-empty item ID referenced by tabs, recipes, or showcase strips. */
    public static Set<String> allReferencedItemIds() {
        Set<String> ids = new LinkedHashSet<>();
        for (Chapter ch : CHAPTERS) {
            ids.add(ch.iconItemId());
        }
        for (Spread sp : SPREADS) {
            for (PageSpec page : List.of(sp.left(), sp.right())) {
                if (page.recipe() != null) {
                    ids.add(page.recipe().resultItemId());
                    for (String slot : page.recipe().slots9()) {
                        if (slot != null && !slot.isBlank()) {
                            ids.add(slot);
                        }
                    }
                }
                for (String s : page.showcaseItems()) {
                    if (s != null && !s.isBlank()) {
                        ids.add(s);
                    }
                }
            }
        }
        return Collections.unmodifiableSet(ids);
    }

    /** Returns every translation key referenced across all chapters, recipes, and pages. */
    public static Set<String> allTranslationKeys() {
        Set<String> keys = new LinkedHashSet<>();
        for (Chapter ch : CHAPTERS) {
            keys.add(ch.titleKey());
            keys.add(ch.subtitleKey());
        }
        for (Spread sp : SPREADS) {
            for (PageSpec page : List.of(sp.left(), sp.right())) {
                keys.add(page.titleKey());
                keys.add(page.bodyKey());
                if (page.tipKey() != null && !page.tipKey().isBlank()) {
                    keys.add(page.tipKey());
                }
                if (page.recipe() != null) {
                    keys.add(page.recipe().labelKey());
                }
            }
        }
        return Collections.unmodifiableSet(keys);
    }
}
