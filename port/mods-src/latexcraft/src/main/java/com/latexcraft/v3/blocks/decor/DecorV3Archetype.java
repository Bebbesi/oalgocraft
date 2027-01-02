package com.latexcraft.v3.blocks.decor;

import java.util.List;
import java.util.Objects;

/**
 * Pure-Java, bootstrap-free specification catalog for all 42 LatexCraft v3 sculpted 3D decorative,
 * Fanatic Temple, Containment Lab, and Dungeon/Aquatic props.
 *
 * <p>Stores exact block IDs ({@code v3_decor_*}), categories, implementation kinds, state mode
 * counts, luminance curves, comparator signals, water/fluid-logging flags, and north-facing
 * pixel-space {@link DecorBoxBounds} VoxelShapes.
 */
public enum DecorV3Archetype {

    // =========================================================================
    // A. FANATIC TEMPLE & RITUAL PROPS (15)
    // =========================================================================

    OBSIDIAN_BRAZIER_BLACK(
            "v3_decor_obsidian_brazier_black",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 13, 0,
            false, false, true,
            ParticleTheme.VOID_FLAME,
            List.of(
                    new DecorBoxBounds(2.5, 0.0, 2.5, 13.5, 4.0, 13.5),
                    new DecorBoxBounds(1.5, 4.0, 1.5, 14.5, 11.5, 14.5),
                    new DecorBoxBounds(3.5, 11.5, 3.5, 12.5, 15.5, 12.5)
            )
    ),
    OBSIDIAN_BRAZIER_CRIMSON(
            "v3_decor_obsidian_brazier_crimson",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 15, 0,
            false, false, true,
            ParticleTheme.CRIMSON_FLAME,
            List.of(
                    new DecorBoxBounds(2.5, 0.0, 2.5, 13.5, 4.0, 13.5),
                    new DecorBoxBounds(1.5, 4.0, 1.5, 14.5, 11.5, 14.5),
                    new DecorBoxBounds(3.5, 11.5, 3.5, 12.5, 15.5, 12.5)
            )
    ),
    OBSIDIAN_BRAZIER_CYAN(
            "v3_decor_obsidian_brazier_cyan",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 14, 0,
            false, false, true,
            ParticleTheme.CYAN_FLAME,
            List.of(
                    new DecorBoxBounds(2.5, 0.0, 2.5, 13.5, 4.0, 13.5),
                    new DecorBoxBounds(1.5, 4.0, 1.5, 14.5, 11.5, 14.5),
                    new DecorBoxBounds(3.5, 11.5, 3.5, 12.5, 15.5, 12.5)
            )
    ),
    FANATIC_BANNER_TOTEM(
            "v3_decor_fanatic_banner_totem",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 8, 3,
            false, false, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(3.0, 0.0, 3.0, 13.0, 3.0, 13.0),
                    new DecorBoxBounds(6.0, 3.0, 6.0, 10.0, 15.5, 10.0),
                    new DecorBoxBounds(2.0, 4.0, 5.0, 14.0, 14.5, 11.0)
            )
    ),
    EMISSIVE_RUNE_PEDESTAL(
            "v3_decor_emissive_rune_pedestal",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 14, 5,
            false, false, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(1.5, 0.0, 1.5, 14.5, 3.5, 14.5),
                    new DecorBoxBounds(3.5, 3.5, 3.5, 12.5, 11.5, 12.5),
                    new DecorBoxBounds(2.0, 11.5, 2.0, 14.0, 15.0, 14.0)
            )
    ),
    CHAIN_CENSER(
            "v3_decor_chain_censer",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 11, 0,
            false, false, true,
            ParticleTheme.INCENSE_SMOKE,
            List.of(
                    new DecorBoxBounds(6.5, 10.0, 6.5, 9.5, 16.0, 9.5),
                    new DecorBoxBounds(3.5, 2.0, 3.5, 12.5, 10.0, 12.5)
            )
    ),
    ROSE_WINDOW(
            "v3_decor_rose_window",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 8, 4,
            false, false, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(0.0, 0.0, 5.5, 16.0, 16.0, 10.5)
            )
    ),
    FANATIC_EFFIGY_STATUE(
            "v3_decor_fanatic_effigy_statue",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 7, 2,
            false, false, false,
            ParticleTheme.VOID_FLAME,
            List.of(
                    new DecorBoxBounds(2.0, 0.0, 2.0, 14.0, 3.5, 14.0),
                    new DecorBoxBounds(3.5, 3.5, 4.0, 12.5, 11.5, 12.0),
                    new DecorBoxBounds(4.5, 11.5, 4.5, 11.5, 16.0, 11.5)
            )
    ),
    RITUAL_OFFERING_BASIN(
            "v3_decor_ritual_offering_basin",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 12, 3,
            false, false, false,
            ParticleTheme.MOLTEN_EMBER,
            List.of(
                    new DecorBoxBounds(3.0, 0.0, 3.0, 13.0, 6.0, 13.0),
                    new DecorBoxBounds(1.0, 6.0, 1.0, 15.0, 13.0, 15.0)
            )
    ),
    CONDUIT_OBELISK(
            "v3_decor_conduit_obelisk",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 15, 6,
            false, false, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(2.0, 0.0, 2.0, 14.0, 3.0, 14.0),
                    new DecorBoxBounds(3.5, 3.0, 3.5, 12.5, 12.0, 12.5),
                    new DecorBoxBounds(5.0, 12.0, 5.0, 11.0, 16.0, 11.0)
            )
    ),
    WALL_SCONCE_MOLTEN(
            "v3_decor_wall_sconce_molten",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 15, 0,
            true, false, true,
            ParticleTheme.MOLTEN_EMBER,
            List.of(
                    new DecorBoxBounds(4.5, 2.0, 12.5, 11.5, 14.0, 16.0),
                    new DecorBoxBounds(5.0, 5.0, 6.5, 11.0, 13.5, 12.5)
            )
    ),
    WALL_SCONCE_BIOLUM(
            "v3_decor_wall_sconce_biolum",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 14, 4,
            true, false, false,
            ParticleTheme.JELLY_BIOLUM,
            List.of(
                    new DecorBoxBounds(4.5, 2.0, 12.5, 11.5, 14.0, 16.0),
                    new DecorBoxBounds(5.0, 5.0, 6.5, 11.0, 13.5, 12.5)
            )
    ),
    SUSPENDED_CAGE_LANTERN(
            "v3_decor_suspended_cage_lantern",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 15, 7,
            false, false, false,
            ParticleTheme.CRIMSON_FLAME,
            List.of(
                    new DecorBoxBounds(6.5, 12.0, 6.5, 9.5, 16.0, 9.5),
                    new DecorBoxBounds(3.0, 1.5, 3.0, 13.0, 12.0, 13.0)
            )
    ),
    ORNATE_TEMPLE_LECTERN(
            "v3_decor_ornate_temple_lectern",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 7, 2,
            false, false, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(2.0, 0.0, 2.0, 14.0, 3.0, 14.0),
                    new DecorBoxBounds(5.0, 3.0, 5.0, 11.0, 10.5, 11.0),
                    new DecorBoxBounds(1.5, 10.5, 2.0, 14.5, 15.5, 14.0)
            )
    ),
    VELVET_ALTAR_CARPET(
            "v3_decor_velvet_altar_carpet",
            DecorV3Category.FANATIC_TEMPLE,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 4, 0,
            false, true, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(0.0, 0.0, 0.0, 16.0, 1.5, 16.0)
            )
    ),

    // =========================================================================
    // B. CONTAINMENT LAB & INDUSTRIAL PROPS (15)
    // =========================================================================

    PRESSURIZED_PIPE(
            "v3_decor_pressurized_pipe",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.CONNECTING_PIPE,
            2, 1, 7, 3,
            false, false, false,
            ParticleTheme.NONE,
            List.of(
                    new DecorBoxBounds(4.0, 4.0, 4.0, 12.0, 12.0, 12.0)
            )
    ),
    PRESSURIZED_PIPE_STRAIGHT(
            "v3_decor_pressurized_pipe_straight",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 5, 2,
            false, false, false,
            ParticleTheme.NONE,
            List.of(
                    new DecorBoxBounds(4.0, 4.0, 0.0, 12.0, 12.0, 16.0)
            )
    ),
    PRESSURIZED_PIPE_ELBOW(
            "v3_decor_pressurized_pipe_elbow",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 5, 2,
            false, false, false,
            ParticleTheme.NONE,
            List.of(
                    new DecorBoxBounds(4.0, 4.0, 0.0, 12.0, 12.0, 12.0),
                    new DecorBoxBounds(4.0, 4.0, 4.0, 16.0, 12.0, 12.0)
            )
    ),
    PRESSURIZED_PIPE_VALVE(
            "v3_decor_pressurized_pipe_valve",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 8, 3,
            false, false, false,
            ParticleTheme.SPECIMEN_BUBBLE,
            List.of(
                    new DecorBoxBounds(4.0, 4.0, 0.0, 12.0, 12.0, 16.0),
                    new DecorBoxBounds(3.0, 11.5, 3.0, 13.0, 15.5, 13.0)
            )
    ),
    BULKHEAD_DOOR(
            "v3_decor_bulkhead_door",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.BULKHEAD_DOOR,
            2, 0, 0, 0,
            false, false, false,
            ParticleTheme.NONE,
            List.of(
                    new DecorBoxBounds(0.0, 0.0, 12.0, 16.0, 16.0, 16.0)
            )
    ),
    INDUSTRIAL_FLOOR_GRATE(
            "v3_decor_industrial_floor_grate",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 8, 0,
            false, false, false,
            ParticleTheme.TELEMETRY_PULSE,
            List.of(
                    new DecorBoxBounds(0.0, 0.0, 0.0, 16.0, 4.0, 16.0)
            )
    ),
    SPECIMEN_TUBE(
            "v3_decor_specimen_tube",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 14, 8,
            false, false, false,
            ParticleTheme.SPECIMEN_BUBBLE,
            List.of(
                    new DecorBoxBounds(2.0, 0.0, 2.0, 14.0, 3.0, 14.0),
                    new DecorBoxBounds(3.0, 3.0, 3.0, 13.0, 13.5, 13.0),
                    new DecorBoxBounds(2.0, 13.5, 2.0, 14.0, 16.0, 14.0)
            )
    ),
    CONTROL_CONSOLE(
            "v3_decor_control_console",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 10, 2,
            false, false, false,
            ParticleTheme.TELEMETRY_PULSE,
            List.of(
                    new DecorBoxBounds(0.5, 0.0, 1.5, 15.5, 10.5, 14.5),
                    new DecorBoxBounds(1.0, 10.5, 6.0, 15.0, 15.5, 14.5)
            )
    ),
    HAZARD_BEACON(
            "v3_decor_hazard_beacon",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 15, 3,
            false, false, false,
            ParticleTheme.HAZARD_SPARK,
            List.of(
                    new DecorBoxBounds(2.5, 0.0, 2.5, 13.5, 4.5, 13.5),
                    new DecorBoxBounds(4.0, 4.5, 4.0, 12.0, 13.5, 12.0)
            )
    ),
    PRESSURE_GAUGE_PANEL(
            "v3_decor_pressure_gauge_panel",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 7, 2,
            true, false, false,
            ParticleTheme.NONE,
            List.of(
                    new DecorBoxBounds(1.5, 1.5, 11.5, 14.5, 14.5, 16.0)
            )
    ),
    HANGING_HOOK_RACK(
            "v3_decor_hanging_hook_rack",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 0, 2, 0,
            false, false, false,
            ParticleTheme.NONE,
            List.of(
                    new DecorBoxBounds(0.5, 11.5, 5.0, 15.5, 16.0, 11.0),
                    new DecorBoxBounds(1.5, 4.0, 6.5, 14.5, 11.5, 9.5)
            )
    ),
    STEEL_STRUT(
            "v3_decor_steel_strut",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 0, 0, 0,
            false, false, false,
            ParticleTheme.NONE,
            List.of(
                    new DecorBoxBounds(3.0, 0.0, 3.0, 13.0, 16.0, 13.0)
            )
    ),
    VENT_FAN_LOUVER(
            "v3_decor_vent_fan_louver",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 5, 0,
            true, false, false,
            ParticleTheme.VENT_AIRFLOW,
            List.of(
                    new DecorBoxBounds(0.5, 0.5, 10.0, 15.5, 15.5, 16.0)
            )
    ),
    FLUID_MANIFOLD_HUB(
            "v3_decor_fluid_manifold_hub",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 10, 2,
            false, false, false,
            ParticleTheme.SPECIMEN_BUBBLE,
            List.of(
                    new DecorBoxBounds(2.0, 0.0, 2.0, 14.0, 3.0, 14.0),
                    new DecorBoxBounds(2.5, 3.0, 2.5, 13.5, 12.5, 13.5),
                    new DecorBoxBounds(4.5, 12.5, 4.5, 11.5, 16.0, 11.5)
            )
    ),
    EMERGENCY_SHUTOFF_LEVER(
            "v3_decor_emergency_shutoff_lever",
            DecorV3Category.CONTAINMENT_LAB,
            BlockKind.SHUTOFF_LEVER,
            2, 0, 11, 4,
            true, false, false,
            ParticleTheme.HAZARD_SPARK,
            List.of(
                    new DecorBoxBounds(3.0, 2.0, 10.0, 13.0, 14.0, 16.0),
                    new DecorBoxBounds(4.5, 4.0, 5.0, 11.5, 11.0, 10.0)
            )
    ),

    // =========================================================================
    // C. DUNGEON, CAVERN & AQUATIC PROPS (12)
    // =========================================================================

    JELLY_LANTERN(
            "v3_decor_jelly_lantern",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.AQUATIC_FLUIDLOGGED,
            2, 1, 15, 9,
            false, false, false,
            ParticleTheme.JELLY_BIOLUM,
            List.of(
                    new DecorBoxBounds(3.0, 7.0, 3.0, 13.0, 15.0, 13.0),
                    new DecorBoxBounds(4.5, 1.0, 4.5, 11.5, 7.0, 11.5)
            )
    ),
    ABYSSAL_SONAR_BUOY(
            "v3_decor_abyssal_sonar_buoy",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.AQUATIC_FLUIDLOGGED,
            3, 1, 13, 5,
            false, false, false,
            ParticleTheme.SONAR_PING,
            List.of(
                    new DecorBoxBounds(3.0, 0.0, 3.0, 13.0, 11.0, 13.0),
                    new DecorBoxBounds(6.0, 11.0, 6.0, 10.0, 16.0, 10.0)
            )
    ),
    SUNKEN_ANCHOR_PILLAR(
            "v3_decor_sunken_anchor_pillar",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.AQUATIC_FLUIDLOGGED,
            2, 1, 4, 0,
            false, false, false,
            ParticleTheme.JELLY_BIOLUM,
            List.of(
                    new DecorBoxBounds(1.5, 0.0, 4.5, 14.5, 6.0, 11.5),
                    new DecorBoxBounds(5.5, 6.0, 5.5, 10.5, 16.0, 10.5)
            )
    ),
    CRYSTAL_RESONANCE_BELL(
            "v3_decor_crystal_resonance_bell",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 14, 6,
            false, false, false,
            ParticleTheme.RESONANCE_CHIME,
            List.of(
                    new DecorBoxBounds(1.5, 0.0, 5.0, 14.5, 15.5, 11.0),
                    new DecorBoxBounds(4.0, 3.5, 4.0, 12.0, 12.5, 12.0)
            )
    ),
    MOLTEN_CRUCIBLE_VAT(
            "v3_decor_molten_crucible_vat",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 14, 8,
            false, false, false,
            ParticleTheme.MOLTEN_EMBER,
            List.of(
                    new DecorBoxBounds(2.0, 0.0, 2.0, 14.0, 3.0, 14.0),
                    new DecorBoxBounds(1.0, 3.0, 1.0, 15.0, 14.5, 15.0)
            )
    ),
    PETRIFIED_TENDRIL_ARCH(
            "v3_decor_petrified_tendril_arch",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 10, 5,
            false, false, false,
            ParticleTheme.VOID_FLAME,
            List.of(
                    new DecorBoxBounds(0.0, 0.0, 4.0, 4.0, 14.0, 12.0),
                    new DecorBoxBounds(12.0, 0.0, 4.0, 16.0, 14.0, 12.0),
                    new DecorBoxBounds(0.0, 11.5, 4.0, 16.0, 16.0, 12.0)
            )
    ),
    ANCIENT_SEAL_MONOLITH(
            "v3_decor_ancient_seal_monolith",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 15, 5,
            false, false, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(1.5, 0.0, 2.5, 14.5, 3.0, 13.5),
                    new DecorBoxBounds(2.5, 3.0, 4.0, 13.5, 16.0, 12.0)
            )
    ),
    BOSS_TROPHY_PLINTH(
            "v3_decor_boss_trophy_plinth",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 11, 3,
            false, false, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(1.0, 0.0, 1.0, 15.0, 3.5, 15.0),
                    new DecorBoxBounds(2.5, 3.5, 2.5, 13.5, 12.5, 13.5),
                    new DecorBoxBounds(1.0, 12.5, 1.0, 15.0, 16.0, 15.0)
            )
    ),
    BONE_RUBBER_CHANDELIER(
            "v3_decor_bone_rubber_chandelier",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 15, 7,
            false, false, false,
            ParticleTheme.CRIMSON_FLAME,
            List.of(
                    new DecorBoxBounds(6.0, 11.0, 6.0, 10.0, 16.0, 10.0),
                    new DecorBoxBounds(1.0, 3.0, 1.0, 15.0, 11.0, 15.0)
            )
    ),
    TIDE_BRAZIER(
            "v3_decor_tide_brazier",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.AQUATIC_FLUIDLOGGED,
            2, 1, 15, 8,
            false, false, false,
            ParticleTheme.JELLY_BIOLUM,
            List.of(
                    new DecorBoxBounds(2.5, 0.0, 2.5, 13.5, 4.5, 13.5),
                    new DecorBoxBounds(1.5, 4.5, 1.5, 14.5, 12.5, 14.5),
                    new DecorBoxBounds(3.5, 12.5, 3.5, 12.5, 15.5, 12.5)
            )
    ),
    CRACKED_VAULT_LOCKBOX(
            "v3_decor_cracked_vault_lockbox",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.SCULPTED_WATERLOGGED,
            2, 1, 10, 4,
            false, false, false,
            ParticleTheme.RUNE_MOTE,
            List.of(
                    new DecorBoxBounds(1.5, 0.0, 2.5, 14.5, 11.5, 13.5)
            )
    ),
    ILLUMINATED_WAYSTONE(
            "v3_decor_illuminated_waystone",
            DecorV3Category.DUNGEON_AQUATIC,
            BlockKind.SCULPTED_WATERLOGGED,
            3, 1, 14, 6,
            false, false, false,
            ParticleTheme.WAYSTONE_AURA,
            List.of(
                    new DecorBoxBounds(2.0, 0.0, 2.0, 14.0, 3.5, 14.0),
                    new DecorBoxBounds(3.5, 3.5, 3.5, 12.5, 16.0, 12.5)
            )
    );

    /** Specialized block implementation backing each archetype. */
    public enum BlockKind {
        SCULPTED_WATERLOGGED,
        AQUATIC_FLUIDLOGGED,
        CONNECTING_PIPE,
        BULKHEAD_DOOR,
        SHUTOFF_LEVER
    }

    /** Zero-GC ambient particle theme for client-side {@code animateTick}. */
    public enum ParticleTheme {
        NONE,
        VOID_FLAME,
        CRIMSON_FLAME,
        CYAN_FLAME,
        INCENSE_SMOKE,
        RUNE_MOTE,
        SPECIMEN_BUBBLE,
        TELEMETRY_PULSE,
        HAZARD_SPARK,
        VENT_AIRFLOW,
        MOLTEN_EMBER,
        JELLY_BIOLUM,
        SONAR_PING,
        RESONANCE_CHIME,
        WAYSTONE_AURA
    }

    private final String id;
    private final DecorV3Category category;
    private final BlockKind blockKind;
    private final int modeCount;
    private final int defaultMode;
    private final int peakLight;
    private final int dimLight;
    private final boolean preferWallFacing;
    private final boolean walkableNoCollision;
    private final boolean waterDousesFlame;
    private final ParticleTheme particleTheme;
    private final List<DecorBoxBounds> northBoxes;

    DecorV3Archetype(
            String id,
            DecorV3Category category,
            BlockKind blockKind,
            int modeCount,
            int defaultMode,
            int peakLight,
            int dimLight,
            boolean preferWallFacing,
            boolean walkableNoCollision,
            boolean waterDousesFlame,
            ParticleTheme particleTheme,
            List<DecorBoxBounds> northBoxes
    ) {
        this.id = Objects.requireNonNull(id, "id must not be null");
        this.category = Objects.requireNonNull(category, "category must not be null");
        this.blockKind = Objects.requireNonNull(blockKind, "blockKind must not be null");
        this.modeCount = modeCount;
        this.defaultMode = defaultMode;
        this.peakLight = peakLight;
        this.dimLight = dimLight;
        this.preferWallFacing = preferWallFacing;
        this.walkableNoCollision = walkableNoCollision;
        this.waterDousesFlame = waterDousesFlame;
        this.particleTheme = Objects.requireNonNull(particleTheme, "particleTheme must not be null");
        this.northBoxes = List.copyOf(Objects.requireNonNull(northBoxes, "northBoxes must not be null"));
    }

    public String id() {
        return id;
    }

    public DecorV3Category category() {
        return category;
    }

    public BlockKind blockKind() {
        return blockKind;
    }

    public int modeCount() {
        return modeCount;
    }

    public int defaultMode() {
        return defaultMode;
    }

    public int peakLight() {
        return peakLight;
    }

    public int dimLight() {
        return dimLight;
    }

    public boolean preferWallFacing() {
        return preferWallFacing;
    }

    public boolean walkableNoCollision() {
        return walkableNoCollision;
    }

    public boolean waterDousesFlame() {
        return waterDousesFlame;
    }

    public ParticleTheme particleTheme() {
        return particleTheme;
    }

    public List<DecorBoxBounds> northBoxes() {
        return northBoxes;
    }

    /** Deterministic mode step cycling cleanly in {@code [0, modeCount)}. */
    public int nextMode(int currentMode) {
        return Math.floorMod(currentMode + 1, modeCount);
    }

    /** Deterministic luminance for any state mode {@code 0..2}. */
    public int computeLightLevel(int mode) {
        int clamped = Math.floorMod(mode, modeCount);
        if (modeCount <= 2) {
            return clamped == 1 ? peakLight : dimLight;
        }
        return switch (clamped) {
            case 0 -> dimLight;
            case 1 -> (dimLight + peakLight + 1) / 2;
            default -> peakLight;
        };
    }

    /** Deterministic redstone comparator output ({@code 0..15}) for any state mode. */
    public int computeComparatorSignal(int mode) {
        int clamped = Math.floorMod(mode, modeCount);
        if (modeCount <= 2) {
            return clamped == 1 ? 15 : 0;
        }
        return switch (clamped) {
            case 0 -> 0;
            case 1 -> 8;
            default -> 15;
        };
    }
}
